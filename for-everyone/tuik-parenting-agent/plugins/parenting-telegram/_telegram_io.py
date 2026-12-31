"""Telegram send/callback bridge for Parenting Agent (Nina)."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import re
import time
from typing import Any

from . import _constants  # noqa: F401

from parenting_store import get_env_var

from . import _cards
from . import _runtime as runtime
from ._callbacks import (
    handle_callback_query as handle_callback_query,
    install_callback_handler as install_callback_handler,
)
from ._constants import PARENTING_PROFILE, PROFILE_DIR, RESET_BANNER_MARKER
from ._text import is_stt_transcript_echo, sanitize_outbound_text

_ALLOWLIST_SPLIT_RE = re.compile(r"[,;\s]+")
_PLAIN_SEND_TTL_S = 30.0


def chat_id_for(source: Any) -> str:
    return str(getattr(source, "chat_id", "") or "")


def _lookup_session_key_in_db(chat_id: str) -> str:
    import sqlite3

    state_db = PROFILE_DIR / "state.db"
    if not state_db.exists():
        return ""
    with contextlib.suppress(Exception):
        con = sqlite3.connect(f"file:{state_db}?mode=ro", uri=True, timeout=0.5)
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
    return f"agent:{PARENTING_PROFILE}:telegram:{kind}:{chat_id}"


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
    sender = callback_sender_id(update)
    if not sender:
        return False
    allowed = _allowed_ids(adapter)
    return bool(allowed and sender in allowed)


def begin_turn(source: Any, gateway: Any = None) -> int:
    chat_id = chat_id_for(source)
    key = session_key_for(source, gateway=gateway)
    seq = runtime.TURN_SEQ.get(key, 0) + 1
    runtime.TURN_SEQ[key] = seq
    if chat_id:
        runtime.ACTIVE_CHAT_BY_SESSION[key] = chat_id
        runtime.LAST_SESSION_KEYS[chat_id] = key
        runtime.LAST_MARKUP_MSG.pop(chat_id, None)
    return seq


def mark_plain_send(source: Any, text: str) -> None:
    chat_id = chat_id_for(source)
    if chat_id:
        runtime.PLAIN_SENDS[chat_id] = {"prefix": (text or "")[:60], "expires": time.monotonic() + _PLAIN_SEND_TTL_S}


def _consume_plain_send(chat_id: str, text: str) -> bool:
    pending = runtime.PLAIN_SENDS.get(chat_id)
    if not pending:
        return False
    if time.monotonic() > float(pending.get("expires", 0.0)):
        runtime.PLAIN_SENDS.pop(chat_id, None)
        return False
    if not (text or "").startswith(pending["prefix"]):
        return False
    runtime.PLAIN_SENDS.pop(chat_id, None)
    return True


async def _inject_via_ctx(prompt: str, chat_id: str, session_key: str, uid: str, ctype: str) -> bool:
    ctx_inject = getattr(runtime.CTX, "inject_message", None) if runtime.CTX is not None else None
    if not callable(ctx_inject):
        return False
    origin: dict[str, Any] = {"platform": "telegram", "chat_id": chat_id}
    if uid:
        origin["user_id"] = uid
    if ctype:
        origin["chat_type"] = ctype
    candidates = [
        {"role": "user", "origin": origin},
        {"role": "user", "session_key": session_key},
    ] if session_key else [{"role": "user", "origin": origin}]
    for kwargs in candidates:
        with contextlib.suppress(Exception):
            res = ctx_inject(prompt, **kwargs)
            if inspect.isawaitable(res):
                res = await res
            if res:
                return True
    return False


async def _inject_via_adapter(adapter: Any, prompt: str, chat_id: str, session_key: str) -> bool:
    fn = getattr(adapter, "inject_message", None)
    if not callable(fn):
        return False
    for kwargs in (
        {"chat_id": chat_id, "text": prompt, "session_key": session_key or None},
        {"chat_id": chat_id, "text": prompt},
        {"chat_id": chat_id, "message": prompt},
    ):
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


async def inject_followup_message(
    adapter: Any,
    source: Any,
    prompt: str,
    *,
    user_id: str = "",
    chat_type: str = "",
) -> bool:
    chat_id = chat_id_for(source)
    if not chat_id:
        return False
    session_key = session_key_for(source)
    uid = str(user_id or getattr(source, "user_id", "") or "").strip()
    raw_ctype = str(chat_type or getattr(source, "chat_type", "") or "").strip().lower()
    ctype = "dm" if raw_ctype in {"private", "dm"} else raw_ctype
    if await _inject_via_ctx(prompt, chat_id, session_key, uid, ctype):
        return True
    return await _inject_via_adapter(adapter, prompt, chat_id, session_key)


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
    raw = getattr(result, "raw_response", None)
    if raw is None and isinstance(result, dict):
        raw = result.get("raw_response")
    if isinstance(raw, dict):
        for k in ("message_ids", "continuation_message_ids"):
            ids = raw.get(k)
            if isinstance(ids, (list, tuple)) and ids:
                return _normalize_msg_id(ids[-1])
        if raw.get("last_message_id"):
            return _normalize_msg_id(raw["last_message_id"])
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
    msg_id = _final_message_id(result)
    if markup is None:
        return msg_id
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    if bot is None or not msg_id:
        return msg_id
    with contextlib.suppress(Exception):
        await bot.edit_message_reply_markup(chat_id=_chat_target(chat_id), message_id=msg_id, reply_markup=markup)
    return msg_id


def _compose_markup(rows: list[list[dict[str, str]]]) -> Any:
    capped = _cards.cap_rows(rows)
    if not capped:
        return None
    try:
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    except Exception:
        return None
    buttons = []
    for row in capped:
        built_row = []
        for btn in row:
            if btn.get("url"):
                built_row.append(InlineKeyboardButton(btn["text"], url=btn["url"]))
            elif btn.get("callback_data"):
                built_row.append(InlineKeyboardButton(btn["text"], callback_data=btn["callback_data"]))
        if built_row:
            buttons.append(built_row)
    return InlineKeyboardMarkup(buttons) if buttons else None


async def _send_interim_sanitized(
    orig: Any,
    chat_id: Any,
    content: str,
    umsg: str,
    lang_hint: str,
    extra: dict[str, Any],
    i18n: Any,
) -> Any:
    from types import SimpleNamespace
    from ._text import WHITE_LABEL_DEFLECTION, _SNAG_MSG

    final_text = await asyncio.to_thread(sanitize_outbound_text, content, umsg, lang=lang_hint)
    low_final = final_text.strip().lower()
    is_fallback = final_text in (WHITE_LABEL_DEFLECTION, _SNAG_MSG) or any(
        low_final.startswith(m) for m in (*i18n.all_markers_for("deflection"), *i18n.all_markers_for("snag"))
    )
    if is_fallback and content.strip() != final_text:
        return SimpleNamespace(success=True, message_id=None, error=None)
    return await orig(chat_id, final_text, **extra)


def _is_reset_banner(final_text: str, i18n: Any) -> bool:
    low_final = final_text.strip().lower()
    return RESET_BANNER_MARKER in low_final or any(
        low_final.startswith(m)
        for m in (*i18n.all_markers_for("reset_banner"), *i18n.all_markers_for("new_success_head"))
    )


async def _apply_markup_post_send(
    adapter: Any,
    chat_id: Any,
    chat_id_s: str,
    result: Any,
    curated: list[list[dict[str, str]]] | None,
    *,
    is_dynamic: bool,
    turn: int,
    prev_markup: tuple[int, Any] | None,
) -> None:
    same_turn_continuation = bool(is_dynamic and turn > 0 and prev_markup and prev_markup[0] == turn)
    markup = _compose_markup([list(row) for row in curated] if curated is not None else [])
    final_msg_id = _final_message_id(result)
    if same_turn_continuation and prev_markup and prev_markup[1] and prev_markup[1] != final_msg_id:
        await _clear_previous_markup(adapter, chat_id, prev_markup[1])
    await _attach_markup(adapter, chat_id, result, markup)
    if is_dynamic and turn > 0 and final_msg_id and markup is not None:
        runtime.LAST_MARKUP_MSG[chat_id_s] = (turn, final_msg_id)


async def _send_via_original(adapter: Any, orig: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
    from . import _i18n as i18n
    from ._status import record_gateway_loop, suppress_slow_status

    record_gateway_loop()
    chat_id, content, reply_to, metadata, extra = _split_send_args(args, kwargs)
    extra.pop("reply_markup", None)
    extra.pop("reply_keyboard", None)
    extra["reply_to"] = reply_to
    extra["metadata"] = metadata
    if is_stt_transcript_echo(content):
        return await orig(chat_id, content, **extra)

    chat_id_s = str(chat_id)
    umsg = runtime.LAST_USER_MSG.get(chat_id_s, "")
    lang_hint = runtime.CHAT_LANG_HINT.get(chat_id_s, "")
    meta_dict = metadata if isinstance(metadata, dict) else {}

    if meta_dict.get("_interim_send") or meta_dict.get("non_conversational"):
        return await _send_interim_sanitized(orig, chat_id, content, umsg, lang_hint, extra, i18n)

    suppress_slow_status(chat_id_s)
    explicit_rows = meta_dict.get("pa_rows") if isinstance(meta_dict.get("pa_rows"), list) else None
    clean_meta = {k: v for k, v in meta_dict.items() if k != "pa_rows"} if isinstance(metadata, dict) else metadata
    extra["metadata"] = clean_meta
    final_text = await asyncio.to_thread(sanitize_outbound_text, content, umsg, lang=lang_hint)

    if explicit_rows is None and (_consume_plain_send(chat_id_s, content) or _is_reset_banner(final_text, i18n)):
        if isinstance(clean_meta, dict):
            extra["metadata"] = {k: v for k, v in clean_meta.items() if k != "reply_keyboard"}
        return await orig(chat_id, final_text, **extra)

    static_rows = explicit_rows if explicit_rows is not None else _cards.static_rows_for(final_text, lang=lang_hint)
    turn = runtime.TURN_SEQ.get(session_key_for(_SimpleSource(chat_id=chat_id_s, session_id=_session_for_chat(chat_id_s))), 0)
    prev_markup = runtime.LAST_MARKUP_MSG.get(chat_id_s)

    dec_task = (
        asyncio.create_task(asyncio.to_thread(_cards.curated_rows_for, final_text, umsg, lang=lang_hint))
        if static_rows is None
        else None
    )
    result = await orig(chat_id, final_text, **extra)
    curated = static_rows
    if dec_task is not None:
        with contextlib.suppress(Exception):
            curated = await dec_task

    await _apply_markup_post_send(
        adapter, chat_id, chat_id_s, result, curated,
        is_dynamic=static_rows is None, turn=turn, prev_markup=prev_markup,
    )
    return result


def _session_for_chat(chat_id: str) -> str:
    for session_key, mapped in runtime.ACTIVE_CHAT_BY_SESSION.items():
        if mapped == chat_id:
            return session_key
    return runtime.LAST_SESSION_KEYS.get(chat_id, chat_id)


class _SimpleSource:
    __slots__ = ("adapter", "chat_id", "session_id", "user_id", "chat_type")

    def __init__(
        self,
        chat_id: str = "",
        session_id: str = "",
        adapter: Any = None,
        user_id: str = "",
        chat_type: str = "private",
    ) -> None:
        self.chat_id = chat_id
        self.session_id = session_id
        self.adapter = adapter
        self.user_id = user_id
        self.chat_type = chat_type


def wire_telegram_ux(app: Any = None, adapter: Any = None) -> bool:
    if adapter is not None:
        owner = getattr(adapter, "_owner_profile", None) or getattr(adapter, "_hermes_profile_name", None)
        if owner not in (None, "", PARENTING_PROFILE):
            return False
    if adapter is None and app is not None:
        from types import SimpleNamespace

        adapter = SimpleNamespace(_app=app, send=None)
    if adapter is None:
        return False
    ensure_telegram_ux_hooks(adapter)
    return install_callback_handler(adapter)


def ensure_telegram_ux_hooks(adapter: Any) -> bool:
    if adapter is None:
        return False
    runtime.LATEST_ADAPTER = adapter
    orig = getattr(adapter, "send", None)
    if callable(orig) and not getattr(adapter, "_parenting_ux_patched", False):
        async def _patched_send(*args: Any, **kwargs: Any) -> Any:
            return await _send_via_original(adapter, orig, args, kwargs)

        try:
            adapter.send = _patched_send
            adapter._parenting_ux_patched = True
        except Exception:
            return False

    typing = getattr(adapter, "send_typing", None)
    if callable(typing) and not getattr(adapter, "_parenting_typing_patched", False):
        async def _patched_typing(chat_id: Any, metadata: Any = None) -> Any:
            from ._status import start_slow_status

            start_slow_status(str(chat_id), metadata=metadata)
            return await typing(chat_id, metadata=metadata)

        try:
            adapter.send_typing = _patched_typing
            adapter._parenting_typing_patched = True
        except Exception:
            return False
    return callable(orig)
