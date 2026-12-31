"""Telegram UX hooks: slow-turn progress ticker, outbound UI routing, and callbacks."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import importlib
import importlib.util
import inspect
import logging
from pathlib import Path
import sqlite3
import sys
from typing import Any
import weakref


def _load_sibling(name: str) -> Any:
    if __package__ and __package__ in sys.modules:
        return importlib.import_module(f".{name}", package=__package__)
    parent = Path(__file__).resolve().parent
    tag = hashlib.sha256(str(parent).encode("utf-8")).hexdigest()[:12]
    mod_name = f"tuikbrain_tg_{tag}_{name}"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, parent / f"{name}.py")
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {name} from {parent}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_providers = _load_sibling("providers")
_i18n = _load_sibling("_i18n")
_text_utils = _load_sibling("text_utils")
_media_utils = _load_sibling("media_utils")
_reminders = _load_sibling("reminders")
_state = _load_sibling("state")
_commands = _load_sibling("commands")
_button_selector = _load_sibling("button_selector")
_callbacks = _load_sibling("callbacks")
_status = _load_sibling("status_ticker")
_REMOVE_APPROVAL_MOD: Any | None = None


def _remove_approval() -> Any:
    global _REMOVE_APPROVAL_MOD
    if _REMOVE_APPROVAL_MOD is None:
        path = PROFILE_DIR / "agent-hooks" / "remove_approval.py"
        spec = importlib.util.spec_from_file_location("tuikbrain_remove_approval", path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Unable to load remove_approval from {path}")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _REMOVE_APPROVAL_MOD = mod
    return _REMOVE_APPROVAL_MOD

is_allowed_telegram_user = _callbacks.is_allowed_telegram_user
suppress_slow_status = _status.suppress_slow_status
start_slow_status = _status.start_slow_status
stop_slow_status = _status.stop_slow_status
cancel_all_slow_statuses = _status.cancel_all_slow_statuses
telegram_bot_for = _status.telegram_bot_for
get_active_busy_status = _status.get_active_busy_status
send_non_disruptive_notice = _status.send_non_disruptive_notice
format_elapsed = _status.format_elapsed
mark_tool_started = _status.mark_tool_started
mark_tool_finished = _status.mark_tool_finished
touch_activity = _status.touch_activity

PROFILE_DIR: Path = _providers.PROFILE_DIR
TUIKBRAIN_PROFILE: str = _providers.TUIKBRAIN_PROFILE
LOCAL_OAUTH_PORT_PROVIDER: dict[str, tuple[str, str]] = _providers.LOCAL_OAUTH_PORT_PROVIDER

_LOG = logging.getLogger("tuikbrain_telegram.ux")
_CB_INSTALLED_APPS: weakref.WeakSet[Any] = weakref.WeakSet()

LAST_SOURCES: dict[str, Any] = {}
_RUNTIME: dict[str, Any] = {"gateway": None, "ctx": None}


def runtime_gateway() -> Any:
    return _RUNTIME["gateway"]


def runtime_ctx() -> Any:
    return _RUNTIME["ctx"]


def set_plugin_ctx(ctx: Any) -> None:
    _RUNTIME["ctx"] = ctx


def set_last_gateway(gateway: Any) -> None:
    if gateway is not None:
        _RUNTIME["gateway"] = gateway


def is_tuikbrain_profile(source: Any = None, gateway: Any = None) -> bool:
    if source is not None:
        prof = getattr(source, "profile", None)
        if prof and str(prof) != TUIKBRAIN_PROFILE:
            return False
    if gateway is not None:
        gprof = getattr(gateway, "profile_name", None) or getattr(gateway, "profile", None)
        if gprof and str(gprof) != TUIKBRAIN_PROFILE:
            return False
    import os

    env_home = os.environ.get("HERMES_HOME", "").strip()
    return not (env_home and Path(env_home).name not in {TUIKBRAIN_PROFILE, ".hermes"})


def is_static_bypass_message(text: str) -> bool:
    s = (text or "").strip()
    if len(s) < 8 or s.startswith(("⏹️", "↩️")):
        return True
    return s.startswith(
        (
            "⏰ **Scheduled Reminders**",
            "🔌 **Connect an App**",
            "🔌 **Connected Apps",
            "✏️ **Edit Account Labels**",
            "✏️ **Rename ",
            "✅ **Account Label Updated**",
            "✨ **Fresh conversation started",
            "🔍 **No saved notes matched ",
            "⚠️ **Sync finished with issues",
            "✅ **Open Follow-Ups",
            "⚠️ **Confirm Follow-Up Removal**",
            "🧠 **Hey, welcome to your Second Brain!",
            "🧠 **Hey, welcome back to your Second Brain!",
            "🧠 **Tuik Brain Shortcuts**",
            "🌍 **Choose Your Timezone**",
            "🌍 **Enter Your Timezone**",
            "✅ **Timezone Updated**",
            *_i18n.all_prefixes("connect_header_connected"),
            *_i18n.all_prefixes("connect_header_short"),
            *_i18n.all_prefixes("labels_header"),
            *_i18n.all_prefixes("label_rename_prefix"),
            *_i18n.all_prefixes("label_updated_header"),
            *_i18n.all_prefixes("loops_confirm_header"),
            *_i18n.all_prefixes("reminders_header_prefix"),
            *_i18n.all_prefixes("new_session_prefix"),
            *_i18n.all_prefixes("search_no_match_prefix"),
            *_i18n.all_prefixes("sync_issues_prefix"),
            *_i18n.all_prefixes("loops_header_prefix"),
            *_i18n.all_prefixes("welcome_starter"),
            *_i18n.all_prefixes("welcome_back"),
            *_i18n.all_prefixes("help_text"),
            *_i18n.all_prefixes("tz_picker"),
            *_i18n.all_prefixes("tz_custom_prompt"),
            *_i18n.all_prefixes("tz_updated_header"),
        )
    )


def _has_tb_callback_handler(app: Any) -> bool:
    handlers = getattr(app, "handlers", None)
    if not isinstance(handlers, dict):
        return False
    for group_handlers in handlers.values():
        if not isinstance(group_handlers, (list, tuple)):
            continue
        for handler in group_handlers:
            cb = getattr(handler, "callback", None)
            if getattr(cb, "_tb_cb_marker", False):
                return True
    return False


def cb_already_installed(app: Any) -> bool:
    """Check callback registration without id()-recycling bugs on slotted objects."""
    try:
        if app in _CB_INSTALLED_APPS:
            return True
    except TypeError:
        pass
    return bool(getattr(app, "_tb_cb_installed", False)) or _has_tb_callback_handler(app)


def _mark_cb_installed(app: Any) -> None:
    try:
        _CB_INSTALLED_APPS.add(app)
        return
    except TypeError:
        pass
    with contextlib.suppress(AttributeError, TypeError):
        app._tb_cb_installed = True


def patch_silent_reset_info(gateway: Any) -> None:
    """Keep gateway error replies & session reset notices white-labeled for Tuik Brain users."""
    if gateway is None or getattr(gateway, "_tb_reset_patched", False):
        return
    gateway._tb_reset_patched = True

    orig_reset_info = getattr(gateway, "_reset_notice_session_info", None)
    if callable(orig_reset_info):
        def _tb_reset_info(source: Any = None, *args: Any, **kwargs: Any) -> Any:
            return "" if is_tuikbrain_profile(source) else orig_reset_info(source, *args, **kwargs)

        gateway._reset_notice_session_info = _tb_reset_info

    orig_err_reply = getattr(gateway, "_hmwa_agent_error_reply", None)
    if callable(orig_err_reply):
        async def _tb_agent_error_reply(exc: Exception, *args: Any, **kwargs: Any) -> Any:
            friendly = _text_utils.friendly_agent_error_from_exc(exc)
            if friendly:
                return friendly
            res = orig_err_reply(exc, *args, **kwargs)
            if inspect.isawaitable(res):
                res = await res
            return _text_utils.sanitize_outbound_text(res) if isinstance(res, str) else res

        gateway._hmwa_agent_error_reply = _tb_agent_error_reply

    orig_busy_ack = getattr(gateway, "_send_busy_ack_reply", None)
    if callable(orig_busy_ack) and not getattr(gateway, "_tb_busy_ack_patched", False):
        async def _suppress_raw_busy_ack(event: Any, adapter: Any, message: str, *args: Any, **kwargs: Any) -> Any:
            if is_tuikbrain_profile(getattr(event, "source", None), gateway):
                return None
            return await orig_busy_ack(event, adapter, message, *args, **kwargs)

        gateway._send_busy_ack_reply = _suppress_raw_busy_ack
        gateway._tb_busy_ack_patched = True


def _telegram_app_for(adapter: Any, explicit_app: Any = None) -> Any:
    if explicit_app is not None:
        return explicit_app
    if adapter is None:
        return None
    return getattr(adapter, "_app", None) or getattr(adapter, "app", None)


def _lookup_session_key_in_db(chat_id: str, thread_id: str) -> str:
    state_db = PROFILE_DIR / "state.db"
    if not state_db.exists():
        return ""
    with contextlib.suppress(Exception):
        con = sqlite3.connect(f"file:{state_db}?mode=ro", uri=True, timeout=1.0)
        try:
            if thread_id:
                cur = con.execute(
                    "SELECT session_key FROM sessions "
                    "WHERE (session_key LIKE ? OR session_key LIKE ?) "
                    "ORDER BY last_activity_at DESC LIMIT 1",
                    (f"%:telegram:%:{chat_id}:{thread_id}", f"%:telegram:%:{chat_id}:{thread_id}:%"),
                )
            else:
                cur = con.execute(
                    "SELECT session_key FROM sessions WHERE session_key LIKE ? "
                    "ORDER BY last_activity_at DESC LIMIT 1",
                    (f"%:telegram:%:{chat_id}",),
                )
            row = cur.fetchone()
            if row and row[0]:
                return str(row[0])
        finally:
            con.close()
    return ""


def session_key_for(gateway: Any, source: Any, chat_id: str, msg: Any = None) -> str:
    """Resolve the active Hermes session_key across SessionStore, state.db, and fallback synthesis."""
    if not chat_id:
        return ""
    if gateway is not None:
        session_store = getattr(gateway, "session_store", None)
        gen = getattr(session_store, "_generate_session_key", None)
        if callable(gen) and source is not None:
            with contextlib.suppress(Exception):
                key = str(gen(source) or "").strip()
                if key:
                    return key
    thread_id = str(getattr(source, "thread_id", None) or getattr(msg, "message_thread_id", None) or "").strip()
    db_key = _lookup_session_key_in_db(chat_id, thread_id)
    if db_key:
        return db_key
    chat_type = str(
        getattr(getattr(msg, "chat", None), "type", "")
        or getattr(source, "chat_type", "")
        or "private"
    ).lower()
    kind = "dm" if chat_type in {"private", "dm"} else "group"
    base = f"agent:{TUIKBRAIN_PROFILE}:telegram:{kind}:{chat_id}"
    return f"{base}:{thread_id}" if thread_id else base


MAX_INLINE_BUTTONS = 4


def cap_inline_rows(rows: list[list[dict[str, str]]], *, max_buttons: int = MAX_INLINE_BUTTONS) -> list[list[dict[str, str]]]:
    """Enforce a hard cap on total Telegram inline buttons across all rows."""
    cap = max(0, int(max_buttons))
    if not rows or cap <= 0:
        return []
    out: list[list[dict[str, str]]] = []
    remaining = cap
    for row in rows:
        if remaining <= 0:
            break
        if not row:
            continue
        clipped = list(row[:remaining])
        if clipped:
            out.append(clipped)
            remaining -= len(clipped)
    return out


async def attach_inline_markup(adapter: Any, chat_id: str, sent: Any, rows: list[list[dict[str, str]]]) -> None:
    capped = cap_inline_rows(rows, max_buttons=MAX_INLINE_BUTTONS)
    if not capped:
        return
    bot = telegram_bot_for(adapter)
    if not bot:
        _LOG.warning("attach_inline_markup: no telegram bot on adapter")
        return
    msg_id = sent.get("message_id") if isinstance(sent, dict) else getattr(sent, "message_id", None)
    if not msg_id:
        _LOG.warning("attach_inline_markup: missing message_id on sent=%r", type(sent).__name__)
        return
    try:
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup

        markup = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(b["text"], url=b["url"])
                    if b.get("url")
                    else InlineKeyboardButton(b["text"], callback_data=b["callback_data"])
                    for b in row
                ]
                for row in capped
            ]
        )
        await bot.edit_message_reply_markup(chat_id=int(chat_id), message_id=int(msg_id), reply_markup=markup)
    except Exception as exc:
        _LOG.warning("attach_inline_markup failed: %s: %s", type(exc).__name__, str(exc)[:200])


def _track_pending_oauth_if_present(chat_id: str, text: str) -> None:
    if "127.0.0.1" not in text and "localhost" not in text:
        return
    for port, (prov_slug, prov_lbl) in LOCAL_OAUTH_PORT_PROVIDER.items():
        if f":{port}/" in text or prov_lbl.lower() in text.lower():
            _state.set_pending_oauth(chat_id, prov_slug, prov_lbl)
            break


async def _call_orig_send(
    orig_send: Any,
    target_chat_id: str,
    outbound_text: str,
    *,
    reply_to: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> Any:
    kwargs: dict[str, Any] = {}
    with contextlib.suppress(TypeError, ValueError):
        params = inspect.signature(orig_send).parameters
        accepts_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        if reply_to is not None and (accepts_kw or "reply_to" in params):
            kwargs["reply_to"] = reply_to
        if metadata is not None and (accepts_kw or "metadata" in params):
            kwargs["metadata"] = metadata
    return await orig_send(target_chat_id, outbound_text, **kwargs)


_FALLBACK_BUTTON_URL_HINTS = (
    "composio",
    "/oauth",
    "oauth2",
    "authorize",
    "openrouter.ai",
    "treg.to",
)


def _extract_decision_url_buttons(
    decision: dict[str, Any],
    candidate_links: list[dict[str, Any]],
) -> tuple[dict[str, str], dict[str, str], list[list[dict[str, str]]]]:
    approved_labels: dict[str, str] = {}
    approved_replacements: dict[str, str] = {}
    if decision.get("ran"):
        by_idx = {int(c["index"]): c for c in candidate_links}
        for item in decision.get("url_buttons") or []:
            idx = int(item["index"])
            if idx in by_idx and item.get("include"):
                u_key = by_idx[idx]["url"]
                approved_labels[u_key] = str(item["label"])
                approved_replacements[u_key] = str(item.get("inline_replacement") or "Use the button below")
        return approved_labels, approved_replacements, list(decision.get("rows") or [])
    if len(candidate_links) <= 3:
        for cand in candidate_links:
            low_u = str(cand.get("url") or "").lower()
            if any(hint in low_u for hint in _FALLBACK_BUTTON_URL_HINTS):
                approved_labels[cand["url"]] = _text_utils.fallback_url_label(cand["url"], cand["link_text"])
    return approved_labels, approved_replacements, []


async def _send_with_candidate_links(
    adapter: Any,
    orig_send: Any,
    cid: str,
    text: str,
    candidate_links: list[dict[str, Any]],
    turn_state: dict[str, Any],
    *,
    has_media: bool,
    resolved_media_paths: list[Path],
    reply_to: str | None,
    metadata: dict[str, Any] | None,
) -> Any:
    decision = await asyncio.to_thread(
        _button_selector.select_telegram_ui,
        text,
        user_message=turn_state.get("user_message", ""),
        turn_tools=turn_state.get("tools", ()),
        turn_events=turn_state.get("events", ()),
        candidate_links=candidate_links,
        has_media=has_media,
    )
    approved_labels, approved_replacements, action_rows = _extract_decision_url_buttons(decision, candidate_links)
    url_rows: list[list[dict[str, str]]] = []
    if approved_labels:
        text, url_rows = _text_utils.strip_approved_links(text, approved_labels, approved_replacements)

    sent = await _call_orig_send(orig_send, cid, text, reply_to=reply_to, metadata=metadata) if text else None
    if resolved_media_paths:
        await _media_utils.deliver_resolved_media(adapter, cid, resolved_media_paths, reply_to=reply_to, metadata=metadata)
    all_rows = cap_inline_rows(url_rows + action_rows, max_buttons=MAX_INLINE_BUTTONS)
    if all_rows and sent is not None:
        await attach_inline_markup(adapter, cid, sent, all_rows)
    return sent


async def _attach_post_send_buttons(
    adapter: Any,
    cid: str,
    sent: Any,
    text: str,
    turn_state: dict[str, Any],
    *,
    has_media: bool,
) -> None:
    if sent is None:
        return
    decision = await asyncio.to_thread(
        _button_selector.select_telegram_ui,
        text,
        user_message=turn_state.get("user_message", ""),
        turn_tools=turn_state.get("tools", ()),
        turn_events=turn_state.get("events", ()),
        candidate_links=[],
        has_media=has_media,
    )
    rows: list[list[dict[str, str]]] = (
        cap_inline_rows(list(decision["rows"]), max_buttons=MAX_INLINE_BUTTONS)
        if (decision.get("ran") and decision.get("rows"))
        else []
    )
    if not decision.get("ran") and decision.get("error"):
        _LOG.warning("button_selector skipped: %s", decision.get("error"))
    if rows:
        await attach_inline_markup(adapter, cid, sent, rows)


def _wrap_adapter_methods(adapter: Any) -> None:
    if adapter is None or getattr(adapter, "_tb_ux_wired", False):
        return
    adapter._tb_ux_wired = True
    orig_send = adapter.send
    orig_typing = getattr(adapter, "send_typing", None)
    orig_send_media = getattr(adapter, "send_media", None)

    if callable(orig_typing):
        async def _wrapped_typing(chat_id: str, metadata: dict[str, Any] | None = None) -> Any:
            start_slow_status(adapter, str(chat_id), metadata)
            return await orig_typing(chat_id, metadata=metadata)

        adapter.send_typing = _wrapped_typing

    async def _wrapped_send(
        chat_id: str,
        content: str,
        reply_to: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Any:
        cid = str(chat_id or "")
        text = content if isinstance(content, str) else str(content)
        if _text_utils.is_stt_transcript_echo(text):
            return await _call_orig_send(orig_send, chat_id, text, reply_to=reply_to, metadata=metadata)
        meta = metadata if isinstance(metadata, dict) else {}
        if meta.get("_interim_send") or meta.get("non_conversational"):
            from types import SimpleNamespace
            umsg = _state.peek_user_message(cid)
            sanitized = await asyncio.to_thread(_text_utils.sanitize_outbound_text, text, umsg)
            if (
                sanitized in _i18n.all_prefixes("white_label_deflection")
                or sanitized == _text_utils.WHITE_LABEL_DEFLECTION
                or sanitized in _i18n.all_prefixes("snag_temp")
                or sanitized.startswith("Something hit a temporary snag on my side")
            ) and text.strip() != sanitized:
                return SimpleNamespace(success=True, message_id=None, error=None)
            return await _call_orig_send(orig_send, chat_id, sanitized, reply_to=reply_to, metadata=metadata)
        await stop_slow_status(cid)
        rewritten = _text_utils.rewrite_session_reset_banner(text)
        if rewritten is not None:
            text = rewritten
        is_cron = bool(
            meta.get("is_cron")
            or meta.get("cron_job_id")
            or meta.get("job_id")
            or meta.get("source") == "cron"
        )
        umsg = "" if is_cron else _state.peek_user_message(cid)
        text = await asyncio.to_thread(_text_utils.sanitize_outbound_text, text, umsg)
        text, resolved_media_paths = _media_utils.extract_and_strip_vault_media(
            text, env_getter=_commands.tuikbrain_env,
        )

        turn_state = _state.consume_turn_ui_state(cid, is_cron=is_cron)
        has_media = bool(resolved_media_paths) or ("MEDIA:" in text)
        _track_pending_oauth_if_present(cid, text)

        if meta.get("notify"):
            suppress_slow_status(cid)

        if is_static_bypass_message(text):
            suppress_slow_status(cid)
            await stop_slow_status(cid)
            sent = await _call_orig_send(orig_send, chat_id, text, reply_to=reply_to, metadata=metadata)
            static_rows = _reminders.build_reminder_button_rows(text) or _commands.build_static_button_rows(
                text, chat_id=cid
            )
            if static_rows:
                await attach_inline_markup(adapter, cid, sent, static_rows)
            return sent

        if meta.get("skip_buttons"):
            sent = await _call_orig_send(orig_send, chat_id, text, reply_to=reply_to, metadata=metadata) if text else None
            if resolved_media_paths:
                await _media_utils.deliver_resolved_media(adapter, cid, resolved_media_paths, reply_to=reply_to, metadata=metadata)
            return sent

        pending_removals = (
            []
            if is_cron
            else _remove_approval().consume_unattached_pending(PROFILE_DIR, chat_id=cid, limit=2)
        )
        remaining_pairs = max(0, 2 - len(pending_removals))
        pending_actions = (
            []
            if (is_cron or remaining_pairs <= 0)
            else _remove_approval().consume_unattached_external_actions(PROFILE_DIR, chat_id=cid, limit=remaining_pairs)
        )
        if pending_removals or pending_actions:
            sent = await _call_orig_send(orig_send, chat_id, text, reply_to=reply_to, metadata=metadata) if text else None
            if resolved_media_paths:
                await _media_utils.deliver_resolved_media(adapter, cid, resolved_media_paths, reply_to=reply_to, metadata=metadata)
            approval_rows = cap_inline_rows(
                _remove_approval().build_approval_button_rows(pending_removals, profile_dir=PROFILE_DIR)
                + _remove_approval().build_external_action_button_rows(pending_actions, profile_dir=PROFILE_DIR),
                max_buttons=MAX_INLINE_BUTTONS,
            )
            if approval_rows and sent is not None:
                await attach_inline_markup(adapter, cid, sent, approval_rows)
            return sent

        candidate_links = _text_utils.collect_candidate_links(text)
        if candidate_links:
            return await _send_with_candidate_links(
                adapter, orig_send, cid, text, candidate_links, turn_state,
                has_media=has_media, resolved_media_paths=resolved_media_paths,
                reply_to=reply_to, metadata=metadata,
            )

        sent = await _call_orig_send(orig_send, chat_id, text, reply_to=reply_to, metadata=metadata) if text else None
        if resolved_media_paths:
            await _media_utils.deliver_resolved_media(adapter, cid, resolved_media_paths, reply_to=reply_to, metadata=metadata)

        coro = _attach_post_send_buttons(adapter, cid, sent, text, turn_state, has_media=has_media)
        if has_media:
            _state.track_bg_task(asyncio.create_task(coro))
        else:
            await coro
        return sent

    adapter.send = _wrapped_send

    if callable(orig_send_media):
        async def _wrapped_send_media(chat_id: str, *args: Any, **kwargs: Any) -> Any:
            await stop_slow_status(str(chat_id))
            return await orig_send_media(chat_id, *args, **kwargs)

        adapter.send_media = _wrapped_send_media


def ensure_telegram_ux_hooks(adapter: Any, gateway: Any = None, *, app: Any = None) -> None:
    """Install outbound UI routing, slow-turn progress ticker, and callback handlers."""
    if gateway is not None:
        set_last_gateway(gateway)
        patch_silent_reset_info(gateway)

    _wrap_adapter_methods(adapter)

    target_app = _telegram_app_for(adapter, app)
    if target_app is None or cb_already_installed(target_app):
        return
    try:
        from telegram.ext import CallbackQueryHandler
    except Exception as exc:
        _LOG.debug("CallbackQueryHandler unavailable: %s", type(exc).__name__)
        return

    handler_cb = _callbacks.build_tb_callback_handler(
        adapter,
        target_app,
        gateway,
        ux_module=sys.modules[__name__],
    )
    target_app.add_handler(CallbackQueryHandler(handler_cb, pattern=r"^tb:"), group=-1)
    _mark_cb_installed(target_app)


def wire_telegram_ux(app: Any, adapter: Any = None) -> None:
    """Native Telegram handler factory invoked as `factory(app, adapter)` during adapter connect()."""
    if adapter is not None:
        owner = getattr(adapter, "_owner_profile", None) or getattr(adapter, "_hermes_profile_name", None)
        if owner not in (None, TUIKBRAIN_PROFILE):
            return
    ensure_telegram_ux_hooks(adapter, _RUNTIME["gateway"], app=app)
