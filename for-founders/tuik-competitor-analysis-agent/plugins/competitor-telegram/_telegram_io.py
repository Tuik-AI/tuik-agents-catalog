"""Telegram send/callback plumbing: sanitizing bridge, curated keyboards, follow-up injection."""

from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import inspect
from pathlib import Path
import re
import time
from typing import Any

from . import _constants  # noqa: F401  (puts the shared competitor-tools package on sys.path)

import comp_http_utils
from comp_http_utils import get_env_var

import comp_button_selector as button_selector
import comp_store as store

from . import _cards
from . import _i18n
from . import _runtime as runtime
from ._callbacks import (
    _answer_callback as _answer_callback,
    _app_registered as _app_registered,
    _app_remember as _app_remember,
    _cb_already_installed as _cb_already_installed,
    _notify_undelivered as _notify_undelivered,
    _reminder_action as _reminder_action,
    handle_callback_query as handle_callback_query,
    install_callback_handler as install_callback_handler,
)
from ._constants import (
    BRANDS_CARD_MARKER,
    COMPETITOR_PROFILE,
    COMPETITORS_CARD_MARKER,
    MAX_INLINE_BUTTONS,
    PICK_FOCUS_MARKER,
    PROFILE_DIR,
    REMINDERS_CARD_MARKER,
    RESET_BANNER_MARKER,
    WELCOME_MARKER,
)
from ._text import extract_urls, is_stt_transcript_echo, rewrite_urls, sanitize_outbound_text

_ALLOWLIST_SPLIT_RE = re.compile(r"[,;\s]+")
_PLAIN_SEND_TTL_S = 30.0
_MODULE_PROFILE_DIR = Path(__file__).resolve().parents[2]
_REMOVE_APPROVAL_MOD: Any = None


def _load_remove_approval() -> Any:
    global _REMOVE_APPROVAL_MOD
    if _REMOVE_APPROVAL_MOD is not None:
        return _REMOVE_APPROVAL_MOD
    path = _MODULE_PROFILE_DIR / "agent-hooks" / "remove_approval.py"
    spec = importlib.util.spec_from_file_location("competitor_io_remove_approval", path)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _REMOVE_APPROVAL_MOD = mod
    return mod


def chat_id_for(source: Any) -> str:
    return str(getattr(source, "chat_id", "") or "")


def _lookup_session_key_in_db(chat_id: str) -> str:
    import sqlite3

    state_db = PROFILE_DIR / "state.db"
    if not state_db.exists():
        return ""
    with contextlib.suppress(Exception):
        con = sqlite3.connect(str(state_db))
        try:
            cur = con.execute(
                "SELECT session_key FROM sessions WHERE session_key LIKE ? ORDER BY last_activity_at DESC LIMIT 1",
                (f"%:telegram:%:{chat_id}",),
            )
            row = cur.fetchone()
            if row and row[0]:
                return str(row[0])
        finally:
            con.close()
    return ""


def session_key_for(source: Any, gateway: Any = None) -> str:
    if source is None:
        return ""
    explicit = str(getattr(source, "session_id", "") or getattr(source, "session_key", "") or "").strip()
    if explicit:
        return explicit
    gw = gateway or runtime.LAST_GATEWAY
    if gw is not None:
        session_store = getattr(gw, "session_store", None)
        gen = getattr(session_store, "_generate_session_key", None)
        if callable(gen):
            with contextlib.suppress(Exception):
                key = str(gen(source) or "").strip()
                if key:
                    return key
    chat_id = chat_id_for(source)
    if not chat_id:
        return ""
    db_key = _lookup_session_key_in_db(chat_id)
    if db_key:
        return db_key
    chat_type = str(getattr(source, "chat_type", "") or "private").lower()
    kind = "dm" if chat_type in {"private", "dm"} else "group"
    return f"agent:{COMPETITOR_PROFILE}:telegram:{kind}:{chat_id}"


def _allowed_ids(adapter: Any) -> set[str]:
    raw: Any = None
    for attr in ("allowed_users", "_allowed_users", "allowed_user_ids"):
        value = getattr(adapter, attr, None)
        if value:
            raw = value
            break
    if raw is None:
        raw = get_env_var("TELEGRAM_ALLOWED_USERS")
    if isinstance(raw, str):
        parts = raw.split(",")
    elif isinstance(raw, (list, tuple, set)):
        parts = [str(item) for item in raw]
    else:
        parts = []
    return {piece.strip() for part in parts for piece in _ALLOWLIST_SPLIT_RE.split(str(part)) if piece.strip()}


def callback_sender_id(update: Any) -> str:
    query = getattr(update, "callback_query", None)
    user = getattr(query, "from_user", None)
    return str(getattr(user, "id", "") or "")


def is_authorized_callback(update: Any, adapter: Any = None, **_ignored: Any) -> bool:
    """Fail closed: a callback with no verifiable allow-listed sender is never executed."""
    sender = callback_sender_id(update)
    if not sender:
        return False
    allowed = _allowed_ids(adapter)
    return bool(allowed and sender in allowed)


def is_static_outbound(text: str, urls: list[str] | None = None) -> bool:
    low = (text or "").lower()
    return bool(
        urls == []
        and (
            _cards.is_static_message(text)
            or BRANDS_CARD_MARKER in low
            or COMPETITORS_CARD_MARKER in low
            or REMINDERS_CARD_MARKER in low
            or WELCOME_MARKER in low
            or PICK_FOCUS_MARKER in low
        )
    )


async def ui_decision_for(text: str, urls: list[str], source: Any) -> Any:
    """At most one UI routing call per agent turn, off the event loop, never for static text."""
    key = session_key_for(source)
    turn = runtime.TURN_SEQ.get(key, 0)
    cached = runtime.UI_DECISION.get(key)
    if cached and cached.get("turn") == turn:
        return cached["decision"]

    overview = store.get_overview()
    active = overview.get("active_brand")
    has_active = bool(overview.get("focus_explicitly_set"))
    has_comps = bool(active and active.get("competitor_count", 0) > 0)

    # Only substantive replies (links to label or substantive analysis/explanations) warrant an LLM routing call;
    # very short confirmations ("Saved your competitor...") get the deterministic keyboard instantly.
    umsg = runtime.LAST_USER_MSG.get(chat_id_for(source), "")
    active_lang = _i18n.get_agent_lang()
    worth_llm = bool(urls) or len(text) > 80
    if is_static_outbound(text, urls) or not worth_llm:
        try:
            decision = button_selector.heuristic_ui_decision(text, urls, has_active, has_comps, lang=active_lang)
        except TypeError:
            decision = button_selector.heuristic_ui_decision(text, urls, has_active, has_comps)
    else:
        def _call_router() -> Any:
            try:
                return button_selector.decide_telegram_ui(
                    text, urls, has_active, has_comps, user_message=umsg, lang=active_lang
                )
            except TypeError:
                try:
                    return button_selector.decide_telegram_ui(
                        text, urls, has_active, has_comps, user_message=umsg
                    )
                except TypeError:
                    return button_selector.decide_telegram_ui(text, urls, has_active, has_comps)

        try:
            decision = await asyncio.to_thread(_call_router)
        except Exception:
            try:
                decision = button_selector.heuristic_ui_decision(text, urls, has_active, has_comps, lang=active_lang)
            except TypeError:
                decision = button_selector.heuristic_ui_decision(text, urls, has_active, has_comps)
    runtime.UI_DECISION[key] = {"turn": turn, "decision": decision}
    return decision


def begin_turn(source: Any, gateway: Any = None) -> int:
    """Open a new turn for UI-cache scoping and reset the per-turn paid-call budget."""
    with contextlib.suppress(Exception):
        comp_http_utils.reset_turn_budget()
    chat_id = chat_id_for(source)
    key = session_key_for(source, gateway=gateway)
    seq = runtime.TURN_SEQ.get(key, 0) + 1
    runtime.TURN_SEQ[key] = seq
    runtime.UI_DECISION.pop(key, None)
    if chat_id:
        runtime.ACTIVE_CHAT_BY_SESSION[key] = chat_id
        runtime.LAST_SESSION_KEYS[chat_id] = key
        runtime.LAST_MARKUP_MSG.pop(chat_id, None)
    return seq


def mark_plain_send(source: Any, text: str) -> None:
    chat_id = chat_id_for(source)
    if chat_id:
        runtime.PLAIN_SENDS[chat_id] = {
            "prefix": (text or "")[:60],
            "expires_at": time.monotonic() + _PLAIN_SEND_TTL_S,
        }


def _consume_plain_send(chat_id: str, text: str) -> bool:
    pending = runtime.PLAIN_SENDS.get(chat_id)
    if not pending:
        return False
    if time.monotonic() > float(pending.get("expires_at") or 0.0):
        runtime.PLAIN_SENDS.pop(chat_id, None)
        return False
    if not (text or "").startswith(pending["prefix"]):
        return False
    runtime.PLAIN_SENDS.pop(chat_id, None)
    return True


async def _inject_via_ctx(
    chat_id: str,
    session_key: str,
    prompt: str,
    *,
    user_id: str = "",
    chat_type: str = "dm",
    thread_id: str = "",
) -> bool:
    ctx_inject = getattr(runtime.CTX, "inject_message", None) if runtime.CTX is not None else None
    if not callable(ctx_inject):
        return False
    ctype = "dm" if str(chat_type or "dm").strip().lower() in {"private", "dm", ""} else "group"
    uid = str(user_id or "").strip() or (chat_id if ctype == "dm" else "")
    origin: dict[str, Any] = {
        "platform": "telegram",
        "chat_id": chat_id,
        "chat_type": ctype,
        "profile": COMPETITOR_PROFILE,
    }
    if uid:
        origin["user_id"] = uid
    if thread_id:
        origin["thread_id"] = thread_id
    candidates: list[dict[str, Any]] = [{"role": "user", "origin": origin}]
    if session_key:
        candidates.append({"role": "user", "session_key": session_key})
    for kwargs in candidates:
        with contextlib.suppress(Exception):
            res = ctx_inject(prompt, **kwargs)
            if inspect.isawaitable(res):
                res = await res
            if res:
                return True
    return False


async def _inject_via_adapter(adapter: Any, chat_id: str, session_key: str, prompt: str) -> bool:
    fn = getattr(adapter, "inject_message", None)
    if not callable(fn):
        return False
    attempts = (
        {"chat_id": chat_id, "text": prompt, "session_key": session_key or None},
        {"chat_id": chat_id, "text": prompt},
        {"chat_id": chat_id, "message": prompt},
    )
    for kwargs in attempts:
        try:
            result = fn(**{k: v for k, v in kwargs.items() if v is not None})
        except TypeError:
            continue
        except Exception:
            return False
        if inspect.isawaitable(result):
            try:
                result = await result
            except Exception:
                return False
        return result is not False
    return False


async def inject_followup_message(adapter: Any, source: Any, prompt: str) -> bool:
    """Feed a button tap back into the agent; ``False`` means the tap was not delivered."""
    chat_id = chat_id_for(source)
    if not chat_id:
        return False
    session_key = session_key_for(source)
    user_id = str(getattr(source, "user_id", "") or "").strip()
    chat_type = str(getattr(source, "chat_type", "") or "dm").strip()
    thread_id = str(getattr(source, "thread_id", "") or "").strip()
    if await _inject_via_ctx(
        chat_id,
        session_key,
        prompt,
        user_id=user_id,
        chat_type=chat_type,
        thread_id=thread_id,
    ):
        return True
    return await _inject_via_adapter(adapter, chat_id, session_key, prompt)


def _split_send_args(args: tuple[Any, ...], kwargs: dict[str, Any]) -> tuple[Any, str, Any, Any, dict[str, Any]]:
    chat_id = kwargs.pop("chat_id", args[0] if len(args) > 0 else None)
    content = kwargs.pop("content", None)
    if content is None:
        content = kwargs.pop("text", args[1] if len(args) > 1 else "")
    reply_to = kwargs.pop("reply_to", args[2] if len(args) > 2 else None)
    metadata = kwargs.pop("metadata", args[3] if len(args) > 3 else None)
    return chat_id, str(content or ""), reply_to, metadata, kwargs


def _normalize_msg_id(msg_id: Any) -> Any:
    if isinstance(msg_id, str) and msg_id.strip().isdigit():
        return int(msg_id.strip())
    return msg_id


def _final_message_id(result: Any) -> Any:
    """Resolve the FINAL chunk's Telegram message_id for single- and multi-chunk SendResults."""
    raw = getattr(result, "raw_response", None)
    if raw is None and isinstance(result, dict):
        raw = result.get("raw_response")
    if isinstance(raw, dict):
        msg_ids = raw.get("message_ids")
        if isinstance(msg_ids, (list, tuple)) and msg_ids:
            return _normalize_msg_id(msg_ids[-1])
        last_id = raw.get("last_message_id")
        if last_id:
            return _normalize_msg_id(last_id)
        cont_ids = raw.get("continuation_message_ids")
        if isinstance(cont_ids, (list, tuple)) and cont_ids:
            return _normalize_msg_id(cont_ids[-1])
    cont = getattr(result, "continuation_message_ids", None)
    if isinstance(cont, (list, tuple)) and cont:
        return _normalize_msg_id(cont[-1])
    msg_id = getattr(result, "message_id", None)
    if msg_id is None and isinstance(result, dict):
        msg_id = result.get("message_id")
    return _normalize_msg_id(msg_id)


def _chat_target(chat_id: Any) -> Any:
    s = str(chat_id or "")
    return int(s) if s.lstrip("-").isdigit() else chat_id


async def _clear_previous_markup(adapter: Any, chat_id: Any, prev_msg_id: Any) -> None:
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    if bot is None or not prev_msg_id:
        return
    with contextlib.suppress(Exception):
        await bot.edit_message_reply_markup(
            chat_id=_chat_target(chat_id),
            message_id=_normalize_msg_id(prev_msg_id),
            reply_markup=None,
        )


async def _attach_markup(adapter: Any, chat_id: Any, result: Any, markup: Any) -> Any:
    """Attach inline keyboards to the FINAL delivered Telegram chunk (adapter.send has no reply_markup)."""
    msg_id = _final_message_id(result)
    if markup is None:
        return msg_id
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    if bot is None or not msg_id:
        return msg_id
    with contextlib.suppress(Exception):
        await bot.edit_message_reply_markup(chat_id=_chat_target(chat_id), message_id=msg_id, reply_markup=markup)
    return msg_id


def _prepare_send_extra(extra: dict[str, Any], reply_to: Any, metadata: Any) -> dict[str, Any]:
    extra.pop("reply_markup", None)
    extra.pop("reply_keyboard", None)
    extra["reply_to"] = reply_to
    extra["metadata"] = metadata
    return extra


async def _send_and_decide_ui(
    orig: Any,
    chat_id: Any,
    final_text: str,
    urls: list[str],
    curated: Any,
    source: Any,
    extra: dict[str, Any],
) -> tuple[Any, str, list[dict[str, str]], Any]:
    if urls:
        decision = await ui_decision_for(final_text, urls[:20], source)
        rewritten, url_buttons = rewrite_urls(final_text, decision)
        result = await orig(chat_id, rewritten, **extra)
        return result, rewritten, url_buttons, decision
    result = await orig(chat_id, final_text, **extra)
    decision = None if curated is not None else await ui_decision_for(final_text, [], source)
    return result, final_text, [], decision


def _build_outbound_rows(
    curated: Any,
    final_text: str,
    decision: Any,
) -> list[list[dict[str, str]]]:
    if curated is not None:
        return [list(row) for row in curated]
    return _rows_from_markup(_cards.build_inline_markup_for_response(final_text, decision))


def _resolve_turn_state(
    chat_id: Any,
    chat_id_s: str,
    curated: Any,
) -> tuple[Any, int, tuple[Any, ...] | None, bool]:
    source = _source_for_chat(chat_id)
    turn = runtime.TURN_SEQ.get(session_key_for(source), 0)
    prev_markup = runtime.LAST_MARKUP_MSG.get(chat_id_s)
    same_turn_continuation = bool(curated is None and turn > 0 and prev_markup and prev_markup[0] == turn)
    return source, turn, prev_markup, same_turn_continuation


async def _apply_outbound_markup(
    adapter: Any,
    chat_id: Any,
    chat_id_s: str,
    result: Any,
    *,
    final_text: str,
    url_buttons: list[dict[str, str]],
    decision: Any,
    curated: Any,
    turn: int,
    prev_markup: tuple[Any, ...] | None,
    same_turn_continuation: bool,
) -> None:
    rows = _build_outbound_rows(curated, final_text, decision)
    markup = _compose_markup(rows, list(url_buttons or []))
    final_msg_id = _final_message_id(result)

    if same_turn_continuation and prev_markup and prev_markup[1] and prev_markup[1] != final_msg_id:
        await _clear_previous_markup(adapter, chat_id, prev_markup[1])
    await _attach_markup(adapter, chat_id, result, markup)

    if curated is None and turn > 0 and final_msg_id and markup is not None:
        runtime.LAST_MARKUP_MSG[chat_id_s] = (turn, final_msg_id)


async def _send_interim_message(
    orig: Any,
    chat_id: Any,
    content: str,
    umsg: str,
    extra: dict[str, Any],
) -> Any:
    from types import SimpleNamespace
    from ._text import WHITE_LABEL_DEFLECTION, _SNAG_MSG

    final_text = await asyncio.to_thread(sanitize_outbound_text, content, umsg)
    is_blocked = (
        final_text in (WHITE_LABEL_DEFLECTION, _SNAG_MSG)
        or final_text in _i18n.all_values("white_label_deflection")
        or final_text in _i18n.all_values("snag_msg")
    )
    if is_blocked and content.strip() != final_text:
        return SimpleNamespace(success=True, message_id=None, error=None)
    return await orig(chat_id, final_text, **extra)


def _should_skip_buttons(chat_id_s: str, content: str, final_text: str, meta_dict: dict[str, Any]) -> bool:
    low_final = final_text.lower()
    return bool(
        meta_dict.get("skip_buttons")
        or _consume_plain_send(chat_id_s, content)
        or RESET_BANNER_MARKER in low_final
        or any(m in low_final for m in _i18n.all_markers("reset_banner_marker"))
    )


async def _try_send_approval_reply(
    adapter: Any,
    orig: Any,
    chat_id: Any,
    chat_id_s: str,
    final_text: str,
    extra: dict[str, Any],
) -> Any | None:
    rem_mod = _load_remove_approval()
    pending = rem_mod.consume_unattached_pending(PROFILE_DIR, chat_id=chat_id_s) if rem_mod is not None else []
    if not pending:
        return None
    _source, turn, prev_markup, same_turn_continuation = _resolve_turn_state(chat_id, chat_id_s, None)
    result = await orig(chat_id, final_text, **extra)
    markup = _compose_markup(_cards.build_approval_button_rows(pending), [])
    final_msg_id = _final_message_id(result)
    if same_turn_continuation and prev_markup and prev_markup[1] and prev_markup[1] != final_msg_id:
        await _clear_previous_markup(adapter, chat_id, prev_markup[1])
    await _attach_markup(adapter, chat_id, result, markup)
    if turn > 0 and final_msg_id and markup is not None:
        runtime.LAST_MARKUP_MSG[chat_id_s] = (turn, final_msg_id)
    return result


async def _send_via_original(adapter: Any, orig: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
    from ._status import record_gateway_loop, suppress_slow_status

    record_gateway_loop()
    chat_id, content, reply_to, metadata, extra = _split_send_args(args, kwargs)
    _prepare_send_extra(extra, reply_to, metadata)
    if is_stt_transcript_echo(content):
        return await orig(chat_id, content, **extra)

    chat_id_s = str(chat_id)
    umsg = runtime.LAST_USER_MSG.get(chat_id_s, "")
    meta_dict = metadata if isinstance(metadata, dict) else {}
    if meta_dict.get("_interim_send") or meta_dict.get("non_conversational"):
        return await _send_interim_message(orig, chat_id, content, umsg, extra)

    suppress_slow_status(chat_id_s)
    final_text = await asyncio.to_thread(sanitize_outbound_text, content, umsg)
    if _should_skip_buttons(chat_id_s, content, final_text, meta_dict):
        if isinstance(metadata, dict):
            extra["metadata"] = {k: v for k, v in metadata.items() if k != "reply_keyboard"}
        return await orig(chat_id, final_text, **extra)

    curated = _cards.curated_rows_for(final_text)
    is_automated = bool(meta_dict.get("is_cron") or meta_dict.get("cron_job_id"))
    if curated is None and not is_automated:
        approval_result = await _try_send_approval_reply(adapter, orig, chat_id, chat_id_s, final_text, extra)
        if approval_result is not None:
            return approval_result

    urls = extract_urls(final_text)
    source, turn, prev_markup, same_turn_continuation = _resolve_turn_state(chat_id, chat_id_s, curated)
    result, _rewritten, url_buttons, decision = await _send_and_decide_ui(
        orig, chat_id, final_text, urls, curated, source, extra
    )
    await _apply_outbound_markup(
        adapter,
        chat_id,
        chat_id_s,
        result,
        final_text=final_text,
        url_buttons=url_buttons,
        decision=decision,
        curated=curated,
        turn=turn,
        prev_markup=prev_markup,
        same_turn_continuation=same_turn_continuation,
    )
    return result


def _rows_from_markup(markup: Any) -> list[list[dict[str, str]]]:
    rows: list[list[dict[str, str]]] = []
    for row in getattr(markup, "inline_keyboard", []) or []:
        converted = []
        for btn in row:
            callback = getattr(btn, "callback_data", None)
            if callback:
                converted.append({"text": getattr(btn, "text", ""), "callback_data": callback})
        if converted:
            rows.append(converted)
    return rows


def _compose_markup(rows: list[list[dict[str, str]]], url_buttons: list[dict[str, str]]) -> Any:
    """Build an InlineKeyboardMarkup strictly capped at MAX_INLINE_BUTTONS (4) total buttons."""
    try:
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    except Exception:
        return None
    deduped_urls: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    for btn in url_buttons or []:
        u = str(btn.get("url") or "").strip()
        t = str(btn.get("text") or "").strip()
        if u and t and u not in seen_urls:
            seen_urls.add(u)
            deduped_urls.append({"text": t, "url": u})
            if len(deduped_urls) >= MAX_INLINE_BUTTONS:
                break
    row_budget = max(0, MAX_INLINE_BUTTONS - len(deduped_urls))
    capped_rows = _cards.cap_button_rows(rows or [], row_budget)
    buttons = [
        [InlineKeyboardButton(btn["text"], callback_data=btn["callback_data"]) for btn in row]
        for row in capped_rows
    ]
    for btn in deduped_urls:
        buttons.append([InlineKeyboardButton(btn["text"], url=btn["url"])])
    return InlineKeyboardMarkup(buttons) if buttons else None


def _source_for_chat(chat_id: Any) -> Any:
    key = str(chat_id)
    return _SimpleSource(chat_id=key, session_id=_session_for_chat(key))


def _session_for_chat(chat_id: str) -> str:
    for session_key, mapped in runtime.ACTIVE_CHAT_BY_SESSION.items():
        if mapped == chat_id:
            return session_key
    return runtime.LAST_SESSION_KEYS.get(chat_id, chat_id)


class _SimpleSource:
    __slots__ = ("adapter", "chat_id", "session_id")

    def __init__(self, chat_id: str = "", session_id: str = "", adapter: Any = None) -> None:
        self.chat_id = chat_id
        self.session_id = session_id
        self.adapter = adapter


async def call_orig_send(
    orig: Any,
    *args: Any,
    metadata: Any = None,
    extra_kwargs: dict[str, Any] | None = None,
    **kwargs: Any,
) -> Any:
    """Call the adapter's original send with any stale keyboard state stripped."""
    call_kwargs = dict(extra_kwargs or {})
    call_kwargs.pop("reply_markup", None)
    call_kwargs.pop("reply_keyboard", None)
    kwargs.pop("reply_markup", None)
    kwargs.pop("reply_keyboard", None)
    if metadata is not None:
        kwargs["metadata"] = metadata
    kwargs.update(call_kwargs)
    result = orig(*args, **kwargs)
    if inspect.isawaitable(result):
        result = await result
    return result


def wire_telegram_ux(app: Any = None, adapter: Any = None) -> bool:
    """Idempotently attach the callback handler + send patch (safe on reload and slotted apps)."""
    if adapter is not None:
        owner = getattr(adapter, "_owner_profile", None) or getattr(adapter, "_hermes_profile_name", None)
        if owner not in (None, "", COMPETITOR_PROFILE):
            return False
    if adapter is None and app is not None:
        from types import SimpleNamespace

        adapter = SimpleNamespace(_app=app, send=None)
    if adapter is None:
        return False
    ensure_telegram_ux_hooks(adapter)
    return install_callback_handler(adapter)


def _unwrap_orig_send(adapter: Any) -> Any:
    saved = getattr(adapter, "_competitor_orig_send", None)
    if callable(saved):
        return saved
    cur = getattr(adapter, "send", None)
    if callable(cur) and getattr(adapter, "_competitor_ux_patched", False):
        # Recover original send from prior wrapper closure across plugin reloads
        for cell in getattr(cur, "__closure__", None) or ():
            val = cell.cell_contents
            if callable(val) and getattr(val, "__name__", "") != "_patched_send":
                return val
    return cur


def ensure_telegram_ux_hooks(adapter: Any) -> bool:
    """Patch the adapter's outbound send/typing idempotently (safe across hot reloads)."""
    if adapter is None:
        return False
    runtime.LATEST_ADAPTER = adapter
    orig = _unwrap_orig_send(adapter)
    if callable(orig):
        async def _patched_send(*args: Any, **kwargs: Any) -> Any:
            return await _send_via_original(adapter, orig, args, kwargs)

        try:
            adapter._competitor_orig_send = orig
            adapter.send = _patched_send
            adapter._competitor_ux_patched = True
        except Exception:
            return False

    typing = getattr(adapter, "send_typing", None)
    if callable(typing) and not getattr(adapter, "_competitor_typing_patched", False):
        async def _patched_typing(chat_id: Any, metadata: Any = None) -> Any:
            from ._status import start_slow_status

            start_slow_status(str(chat_id), metadata=metadata)
            return await typing(chat_id, metadata=metadata)

        try:
            adapter.send_typing = _patched_typing
            adapter._competitor_typing_patched = True
        except Exception:
            return False
    return callable(orig)
