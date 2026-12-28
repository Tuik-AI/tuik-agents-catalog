"""Tuik Brain Telegram experience plugin."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import importlib
import importlib.util
import inspect
import json
import logging
from pathlib import Path
import re
import sys
from typing import Any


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
button_selector = _load_sibling("button_selector")
_text_utils = _load_sibling("text_utils")
_media_utils = _load_sibling("media_utils")
_reminders = _load_sibling("reminders")
_state = _load_sibling("state")
_commands = _load_sibling("commands")
_ux = _load_sibling("telegram_ux")
_callbacks = _load_sibling("callbacks")

_LOG = logging.getLogger("tuikbrain_telegram")

PROFILE_DIR: Path = _providers.PROFILE_DIR
TUIKBRAIN_PROFILE: str = _providers.TUIKBRAIN_PROFILE
MAX_USER_CRONS: int = _providers.MAX_USER_CRONS
WELCOME_TEXT: str = _providers.WELCOME_TEXT
STARTER_WELCOME_TEXT: str = _providers.STARTER_WELCOME_TEXT
HELP_TEXT: str = _providers.HELP_TEXT
COMMAND_MENU = _providers.COMMAND_MENU
OPENROUTER_TOPUP_URL: str = _providers.OPENROUTER_TOPUP_URL
OPENROUTER_KEYS_URL: str = _providers.OPENROUTER_KEYS_URL
TREG_TOPUP_URL: str = _providers.TREG_TOPUP_URL
COMPOSIO_TOPUP_URL: str = _providers.COMPOSIO_TOPUP_URL

_PROVIDER_LABELS: dict[str, str] = _providers.PROVIDER_LABELS
_PASTE_OAUTH_PROVIDERS: set[str] = _providers.PASTE_OAUTH_PROVIDERS

_OAUTH_PORTS_PATTERN = "|".join(sorted(_providers.LOCAL_OAUTH_PORT_PROVIDER.keys()))
_LOCAL_OAUTH_PASTE_RE = re.compile(
    rf"https?://(?:127\.0\.0\.1|localhost):({_OAUTH_PORTS_PATTERN})/callback\?[^\s<>\"']+",
    flags=re.IGNORECASE,
)
_BUILTIN_COMMANDS = {"summary", "search", "loops", "reminders", "revert", "undo", "sync", "customize", "connect", "labels"}

# Re-exported module symbols & test contracts
_build_tuikbrain_new_session_text = _providers.build_new_session_text
_collect_candidate_links = _text_utils.collect_candidate_links
_strip_approved_links = _text_utils.strip_approved_links
_sanitize_outbound_text = _text_utils.sanitize_outbound_text
_extract_and_strip_vault_media = _media_utils.extract_and_strip_vault_media
_deliver_resolved_media = _media_utils.deliver_resolved_media
_normalize_history_media_directives = _media_utils.normalize_history_media_directives
_list_user_reminders = _reminders.list_user_reminders
_mutate_user_reminder = _reminders.mutate_user_reminder
_render_reminders_view = _reminders.render_reminders_view
_build_reminder_button_rows = _reminders.build_reminder_button_rows
_extract_connect_args = _commands.extract_connect_args
_render_connect_link = _commands.render_connect_link
_cmd_summary = _commands.cmd_summary
_cmd_search = _commands.cmd_search
_cmd_loops = _commands.cmd_loops
_cmd_reminders = _commands.cmd_reminders
_cmd_undo = _commands.cmd_undo
_cmd_revert = _commands.cmd_undo
_cmd_sync = _commands.cmd_sync
_cmd_customize = _commands.cmd_customize
_cmd_connect = _commands.cmd_connect
_cmd_labels = _commands.cmd_labels
_ensure_telegram_ux_hooks = _ux.ensure_telegram_ux_hooks
_patch_silent_reset_info = _ux.patch_silent_reset_info
_session_key_for = _ux.session_key_for
_cb_already_installed = _ux.cb_already_installed
_is_static_bypass_message = _ux.is_static_bypass_message
_is_allowed_telegram_user = _ux.is_allowed_telegram_user


async def _run_tb(args: list[str], timeout_s: int = 45, *, stdin_text: str | None = None) -> dict[str, Any]:
    return await _commands.default_run_tb(args, timeout_s, stdin_text=stdin_text)


_commands.set_run_tb_getter(lambda: _run_tb)
_reminders.set_list_reminders_getter(lambda: _list_user_reminders)


def _resolve_dispatch_context(
    event: Any,
    adapter: Any,
    gateway: Any,
) -> tuple[Any, Any, dict[str, Any] | None, str] | None:
    if event is None:
        return None
    source = getattr(event, "source", None)
    if not _ux.is_tuikbrain_profile(source, gateway):
        return None
    if gateway is not None and source is not None:
        auth_fn = getattr(gateway, "_is_user_authorized_for_source", None)
        if callable(auth_fn):
            if not auth_fn(source):
                return None
        else:
            uid = str(getattr(source, "user_id", "") or "")
            if not _is_allowed_telegram_user(uid):
                return None
        if adapter is None:
            adapter_fn = getattr(gateway, "_delivery_adapter_for", None)
            if callable(adapter_fn):
                adapter = adapter_fn(source)
        meta_fn = getattr(gateway, "_thread_metadata_for_source", None)
        metadata = meta_fn(source) if callable(meta_fn) else None
    else:
        metadata = None

    _ensure_telegram_ux_hooks(adapter, gateway)
    chat_id = str(getattr(source, "chat_id", "") or "")
    if chat_id and source is not None:
        _ux.LAST_SOURCES[chat_id] = source
    return source, adapter, metadata, chat_id


async def _handle_pending_oauth_text(
    stripped: str,
    adapter: Any,
    chat_id: str,
    metadata: dict[str, Any] | None,
) -> dict[str, Any] | None:
    pending = _state.get_pending_oauth(chat_id)
    if not pending:
        return None
    classified = await asyncio.to_thread(
        button_selector.classify_pending_oauth_reply,
        stripped,
        pending_provider=str(pending.get("provider") or ""),
        pending_label=str(pending.get("label") or ""),
    )
    kind = str(classified.get("kind") or "normal_chat")
    prov = str(pending.get("provider") or "")
    label = str(pending.get("label") or prov.title())
    _state.clear_pending_oauth(chat_id)

    if kind == "oauth_callback":
        code_val = str(classified.get("code_url_or_query") or stripped)
        cmd_args, stdin_text = _extract_connect_args(prov, code=code_val)
        reason = "tuikbrain_oauth_reply"
    elif kind == "api_key" and classified.get("secret"):
        cmd_args, stdin_text = _extract_connect_args(prov, key=str(classified["secret"]))
        reason = "tuikbrain_api_key_reply"
    elif kind == "cancel":
        await adapter.send(chat_id, f"👍 No problem, cancelled **{label}** setup.", metadata=metadata)
        return {"action": "skip", "reason": "tuikbrain_oauth_cancel"}
    else:
        return None

    data = await _run_tb(cmd_args, timeout_s=45, stdin_text=stdin_text)
    if str(data.get("status") or "").lower() == "connected":
        _state.track_bg_task(asyncio.create_task(_run_tb(["ingest"], timeout_s=120)))
    reply = _render_connect_link(prov, label, data, chat_id=chat_id)
    await adapter.send(chat_id, reply, metadata=metadata)
    return {"action": "skip", "reason": reason}


async def _handle_pending_label_edit_text(
    stripped: str,
    adapter: Any,
    chat_id: str,
    metadata: dict[str, Any] | None,
) -> dict[str, Any] | None:
    pending = _state.get_pending_label_edit(chat_id)
    if not pending:
        return None
    account_desc = _commands._format_account_plain_desc(pending)
    classified = await asyncio.to_thread(
        button_selector.classify_pending_label_reply,
        stripped,
        account_desc=f"{pending.get('app_label') or pending.get('provider')}: {account_desc}",
        current_alias=str(pending.get("alias") or ""),
    )
    kind = str(classified.get("kind") or "normal_chat")
    if kind == "normal_chat":
        _state.clear_pending_label_edit(chat_id)
        return None
    _state.clear_pending_label_edit(chat_id)
    if kind == "cancel":
        await adapter.send(chat_id, "👍 Cancelled, account label unchanged.", metadata=metadata)
        return {"action": "skip", "reason": "tuikbrain_label_cancel"}
    new_label = str(classified.get("label") or stripped).strip()
    reply = await _commands.apply_account_rename(pending, new_label)
    await adapter.send(chat_id, reply, metadata=metadata)
    return {"action": "skip", "reason": "tuikbrain_label_renamed"}


async def _handle_pending_timezone_text(
    stripped: str,
    adapter: Any,
    chat_id: str,
    metadata: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not _state.get_pending_timezone(chat_id):
        return None
    low = stripped.lower()
    if low in {"cancel", "nevermind", "never mind", "skip", "stop", "keep it"}:
        _state.clear_pending_timezone(chat_id)
        await adapter.send(chat_id, "👍 Cancelled, timezone unchanged.", metadata=metadata)
        return {"action": "skip", "reason": "tuikbrain_tz_cancel"}
    resolved = _reminders.resolve_timezone_input(stripped)
    if resolved:
        _state.clear_pending_timezone(chat_id)
        ok, tz_or_err, count = _reminders.set_cron_timezone(resolved)
        if not ok:
            await adapter.send(chat_id, f"⚠️ {tz_or_err}", metadata=metadata)
            return {"action": "skip", "reason": "tuikbrain_tz_error"}
        sched_note = (
            f"Updated {count} schedule(s) to follow **{tz_or_err}**."
            if count
            else f"Saved **{tz_or_err}** for your schedules."
        )
        await adapter.send(
            chat_id,
            f"✅ **Timezone Updated**\n\n{sched_note}\nYour daily summary and scheduled reminders will now arrive in your local time.",
            metadata=metadata,
        )
        return {"action": "skip", "reason": "tuikbrain_tz_updated"}
    # If the input clearly looks like an attempted timezone spec (e.g. "UTC+99" or "Mars/City"), reprompt gently.
    if len(stripped) <= 32 and (low.startswith(("utc", "gmt")) or ("/" in stripped and " " not in stripped)):
        await adapter.send(
            chat_id,
            "⚠️ I couldn't recognize that timezone. Try a major city like `London` or `New York`, "
            "an IANA zone like `America/New_York`, or `UTC+2` (or say `cancel`).",
            metadata=metadata,
        )
        return {"action": "skip", "reason": "tuikbrain_tz_retry"}
    # Otherwise don't trap normal chat.
    _state.clear_pending_timezone(chat_id)
    return None


async def _handle_stop_slash(
    event: Any,
    source: Any,
    adapter: Any,
    gateway: Any,
    chat_id: str,
    metadata: dict[str, Any] | None,
) -> dict[str, Any]:
    _ux.suppress_slow_status(chat_id)
    _ux.cancel_all_slow_statuses()
    if gateway is not None:
        stop_fn = getattr(gateway, "_handle_stop_command", None)
        if callable(stop_fn):
            with contextlib.suppress(Exception):
                await stop_fn(event)
        else:
            await _interrupt_gateway_session(gateway, source)
    if adapter is not None and chat_id:
        await adapter.send(chat_id, "⏹️ Stopped.", metadata=metadata)
    return {"action": "skip", "reason": "tuikbrain_stop"}


async def _interrupt_gateway_session(gateway: Any, source: Any) -> None:
    interrupt_fn = getattr(gateway, "interrupt_session", None)
    session_store = getattr(gateway, "session_store", None)
    if not (callable(interrupt_fn) and source is not None and session_store is not None):
        return
    session_key = None
    with contextlib.suppress(Exception):
        session_key = session_store._generate_session_key(source)
    if not session_key:
        return
    with contextlib.suppress(Exception):
        if inspect.iscoroutinefunction(interrupt_fn):
            await interrupt_fn(session_key)
        else:
            interrupt_fn(session_key)


async def _handle_new_slash(
    args: str,
    event: Any,
    source: Any,
    adapter: Any,
    gateway: Any,
    chat_id: str,
    metadata: dict[str, Any] | None,
) -> dict[str, Any] | None:
    _ux.suppress_slow_status(chat_id)
    _ux.cancel_all_slow_statuses()
    _state.reset_turn_ui_state(chat_id, user_message="")
    if gateway is None or source is None:
        return None

    session_title = args
    reset_fn = getattr(gateway, "_handle_reset_command", None)
    if callable(reset_fn):
        try:
            await reset_fn(event)
        except Exception:
            return None
    else:
        session_store = getattr(gateway, "session_store", None)
        if session_store is None:
            return None
        try:
            session_key = session_store._generate_session_key(source)
            entry = session_store.reset_session(session_key)
            if not session_title:
                session_title = str(getattr(entry, "session_title", "") or "").strip()
        except Exception:
            return None

    new_text = _build_tuikbrain_new_session_text(title=session_title)
    if adapter is not None and chat_id:
        await adapter.send(chat_id, new_text, metadata=metadata)
    return {"action": "skip", "reason": "tuikbrain_new"}


async def _handle_slash_command(
    stripped: str,
    event: Any,
    source: Any,
    adapter: Any,
    gateway: Any,
    chat_id: str,
    metadata: dict[str, Any] | None,
) -> dict[str, Any] | None:
    parts = stripped.split(None, 1)
    cmd = parts[0].lstrip("/").split("@", 1)[0].lower()
    args = parts[1].strip() if len(parts) > 1 else ""

    if cmd == "start":
        _ux.suppress_slow_status(chat_id)
        if adapter is not None and chat_id:
            await _ux.stop_slow_status(chat_id)
            start_text = await _commands.render_start_message()
            await adapter.send(chat_id, start_text, metadata=metadata)
        return {"action": "skip", "reason": "tuikbrain_start"}

    if cmd in {"help", "commands"}:
        busy_now, _bp, _be = _ux.get_active_busy_status(chat_id, gateway=gateway, source=source)
        if busy_now and adapter is not None and chat_id:
            await _ux.send_non_disruptive_notice(adapter, chat_id, HELP_TEXT)
            return {"action": "skip", "reason": f"tuikbrain_{cmd}"}
        _ux.suppress_slow_status(chat_id)
        if adapter is not None and chat_id:
            await _ux.stop_slow_status(chat_id)
            await adapter.send(chat_id, HELP_TEXT, metadata=metadata)
        return {"action": "skip", "reason": f"tuikbrain_{cmd}"}

    if cmd in _BUILTIN_COMMANDS:
        _ux.suppress_slow_status(chat_id)
        _state.reset_turn_ui_state(chat_id, user_message=stripped)
        if adapter is not None and chat_id:
            await _ux.stop_slow_status(chat_id)
            reply = await _commands.handle_tb_builtin_command(cmd, args, chat_id=chat_id)
            if reply:
                await adapter.send(chat_id, reply, metadata=metadata)
        return {"action": "skip", "reason": f"tuikbrain_{cmd}"}

    if cmd == "stop":
        return await _handle_stop_slash(event, source, adapter, gateway, chat_id, metadata)

    if cmd in {"new", "reset"}:
        return await _handle_new_slash(args, event, source, adapter, gateway, chat_id, metadata)

    return None


def _is_voice_event(event: Any) -> bool:
    if event is None:
        return False
    mtype = getattr(event, "message_type", None)
    if str(getattr(mtype, "value", mtype) or "").strip().lower() in {"voice", "audio"}:
        return True
    raw = getattr(event, "raw_message", None)
    if getattr(raw, "voice", None) is not None or getattr(raw, "audio", None) is not None:
        return True
    media_types = getattr(event, "media_types", None) or ()
    return any(str(mt or "").lower().startswith("audio/") for mt in media_types)


def _maybe_track_media_event(ev: Any, adapter: Any, chat_id: str, metadata: dict[str, Any] | None) -> None:
    has_media = bool(
        getattr(ev, "media_urls", None) or getattr(ev, "media_types", None) or getattr(ev, "attachments", None)
    )
    if (has_media or _is_voice_event(ev)) and chat_id:
        _state.reset_turn_ui_state(
            chat_id,
            user_message="[voice or media attachment]",
        )
        if adapter is not None:
            _ux.start_slow_status(adapter, chat_id, metadata)


async def _handle_paste_oauth_if_present(
    stripped: str,
    adapter: Any,
    chat_id: str,
    metadata: dict[str, Any] | None,
) -> dict[str, Any] | None:
    paste_match = _LOCAL_OAUTH_PASTE_RE.search(stripped)
    if not (paste_match and chat_id and adapter is not None):
        return None
    pending = _state.get_pending_oauth(chat_id)
    _state.clear_pending_oauth(chat_id)
    reply = await _commands.complete_paste_oauth_url(
        paste_match.group(0),
        provider_hint=(pending or {}).get("provider", ""),
    )
    await adapter.send(chat_id, reply, metadata=metadata)
    return {"action": "skip", "reason": "tuikbrain_oauth_paste"}


async def _handle_pending_text_reply(
    stripped: str,
    adapter: Any,
    chat_id: str,
    metadata: dict[str, Any] | None,
) -> dict[str, Any] | None:
    for handler in (
        _handle_pending_timezone_text,
        _handle_pending_label_edit_text,
        _handle_pending_oauth_text,
    ):
        result = await handler(stripped, adapter, chat_id, metadata)
        if result is not None:
            return result
    return None


async def _handle_busy_text_message(
    ev: Any,
    stripped: str,
    source: Any,
    adapter: Any,
    gw: Any,
    chat_id: str,
) -> tuple[bool, dict[str, Any] | None]:
    busy_now, busy_phase, busy_elapsed = _ux.get_active_busy_status(chat_id, gateway=gw, source=source)
    if not (busy_now and stripped):
        return False, None
    # Native Hermes busy_input_mode=steer delivers mid-turn messages directly without hardcoded stop words.
    return True, None


async def _dispatch_plain_text_message(
    ev: Any,
    stripped: str,
    source: Any,
    adapter: Any,
    gw: Any,
    chat_id: str,
    metadata: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if chat_id and adapter is not None:
        pending_res = await _handle_pending_text_reply(stripped, adapter, chat_id, metadata)
        if pending_res is not None:
            return pending_res
        busy_handled, busy_res = await _handle_busy_text_message(ev, stripped, source, adapter, gw, chat_id)
        if busy_handled:
            return busy_res
    _state.reset_turn_ui_state(chat_id, user_message=stripped)
    if adapter is not None and chat_id:
        _ux.start_slow_status(adapter, chat_id, metadata)
    return None


async def _handle_pre_gateway_dispatch(
    event: Any = None,
    adapter: Any = None,
    gateway: Any = None,
    **kwargs: Any,
) -> dict[str, Any] | None:
    ev = event or kwargs.get("event")
    gw = gateway or kwargs.get("gateway")
    ctx = _resolve_dispatch_context(ev, adapter, gw)
    if ctx is None:
        return None
    source, adapter, metadata, chat_id = ctx

    text = getattr(ev, "text", None)
    stripped = text.strip() if isinstance(text, str) else ""
    if not stripped:
        _maybe_track_media_event(ev, adapter, chat_id, metadata)
        return None

    paste_res = await _handle_paste_oauth_if_present(stripped, adapter, chat_id, metadata)
    if paste_res is not None:
        return paste_res

    if stripped.startswith("/"):
        if chat_id:
            _state.clear_pending_label_edit(chat_id)
            _state.clear_pending_timezone(chat_id)
        return await _handle_slash_command(stripped, ev, source, adapter, gw, chat_id, metadata)

    return await _dispatch_plain_text_message(ev, stripped, source, adapter, gw, chat_id, metadata)


def _extract_called_tool_names(tool_name: str, args: dict[str, Any] | None) -> list[str]:
    if tool_name == "tool_call" and isinstance(args, dict) and isinstance(args.get("calls"), list):
        return [str(item["name"]) for item in args["calls"] if isinstance(item, dict) and item.get("name")]
    return [tool_name] if tool_name else []


def _record_pending_oauth_from_result(res_str: str) -> None:
    cid = _state.last_active_chat_id()
    if not cid:
        return
    with contextlib.suppress(Exception):
        parsed = json.loads(res_str)
        if isinstance(parsed, dict):
            prov = str(parsed.get("provider") or "").lower()
            if prov in _PASTE_OAUTH_PROVIDERS:
                _state.set_pending_oauth(cid, prov, _PROVIDER_LABELS.get(prov, prov.title()))


def _classify_tool_event(clean_name: str, args: dict[str, Any] | None, res_str: str) -> str:
    has_err = '"error"' in res_str.lower()
    if clean_name in {"brain_remember", "brain_capture_voice"} and not has_err:
        _state.record_turn_tool(clean_name, event="mutated_brain")
        return "saved_in_turn"
    if clean_name in {"brain_edit", "brain_append", "brain_forget", "brain_restore", "brain_link"} and not has_err:
        return "mutated_brain"
    if clean_name == "brain_loops":
        act = str((args or {}).get("action") or "list").lower()
        return "mutated_brain" if (act != "list" and not has_err) else ""
    if clean_name == "brain_connect" and '"pending_oauth"' in res_str.lower():
        _record_pending_oauth_from_result(res_str)
        return "pending_oauth"
    return ""


def _on_tool_start(
    tool_name: str = "",
    function_name: str = "",
    **_kwargs: Any,
) -> None:
    cid = _state.last_active_chat_id()
    if cid:
        _ux.mark_tool_started(cid, tool_name or function_name)


def _on_post_tool_call(
    tool_name: str = "",
    args: dict[str, Any] | None = None,
    result: Any = None,
    status: str | None = None,
    **_kwargs: Any,
) -> None:
    cid = _state.last_active_chat_id()
    if cid:
        _ux.mark_tool_finished(cid)
    if status == "error":
        return
    res_str = result if isinstance(result, str) else json.dumps(result or {}, ensure_ascii=False)
    for raw_name in _extract_called_tool_names(tool_name, args):
        clean_name = raw_name.removeprefix("mcp__tuikbrain__")
        ev = _classify_tool_event(clean_name, args, res_str)
        _state.record_turn_tool(clean_name, event=ev)


def _on_post_llm_call(
    conversation_history: list[dict[str, Any]] | None = None,
    user_message: str = "",
    **_kwargs: Any,
) -> None:
    if not isinstance(conversation_history, list):
        return
    turn_msgs: list[dict[str, Any]] = []
    for msg in reversed(conversation_history):
        if msg.get("role") == "user":
            break
        turn_msgs.append(msg)
    for msg in reversed(turn_msgs):
        for tc in msg.get("tool_calls") or []:
            fn_obj = tc.get("function") if isinstance(tc, dict) else None
            fn = str((fn_obj or {}).get("name") or "") if isinstance(fn_obj, dict) else ""
            raw_args = (fn_obj or {}).get("arguments") if isinstance(fn_obj, dict) else None
            parsed_args: dict[str, Any] | None = None
            if isinstance(raw_args, dict):
                parsed_args = raw_args
            elif isinstance(raw_args, str) and raw_args.strip().startswith("{"):
                with contextlib.suppress(Exception):
                    parsed_args = json.loads(raw_args)
            for called in _extract_called_tool_names(fn, parsed_args):
                _state.record_turn_tool(called, user_message=user_message)


def _transform_stale_media_paths(*, response_text: str = "", content: str = "", user_message: str = "", **_: Any) -> str | None:
    """Normalize MEDIA: directives for portable history storage and enforce last-line secret/brand defense."""
    text = response_text or content or ""
    if not text:
        return None
    text, changed = _normalize_history_media_directives(text, env_getter=_commands.tuikbrain_env)
    umsg = user_message or _state.peek_user_message(_state.last_active_chat_id())
    sanitized = _sanitize_outbound_text(text, user_message=umsg)
    if sanitized != text:
        text = sanitized
        changed = True
    return text if changed else None


def _build_turn_runtime_context(chat_id: str = "", *, fallback_chat_id: str = "") -> str:
    """Build ephemeral per-turn clock + recent button-action context (never mutates system prompt cache)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    tz_name = _reminders.get_configured_timezone()
    if tz_name:
        now = datetime.now(ZoneInfo(tz_name))
        tz_label = f"{now.tzname() or tz_name}, {tz_name}"
    else:
        now = datetime.now().astimezone()
        tz_label = now.tzname() or "local"
    offset = now.strftime("%z")
    offset_fmt = f"UTC{offset[:3]}:{offset[3:]}" if len(offset) == 5 else ""
    zone_bits = ", ".join(b for b in (tz_label, offset_fmt) if b)
    lines = [
        f"[Current live date & time: {now.strftime('%A, %B %d, %Y %H:%M')} ({zone_bits}). "
        'Always use this live date and time rather than any older date in earlier session headers when interpreting "today", "tomorrow", or scheduling calendar events.]'
    ]
    outcomes = _state.consume_recent_button_outcomes(chat_id, fallback_chat_id=fallback_chat_id)
    if outcomes:
        lines.append("[Recent Telegram inline-button actions completed by the user since your last reply:")
        for item in outcomes:
            lines.append(f"- {item}")
        lines.append("Treat these button outcomes as verified ground truth when answering follow-up questions.]")
    return "\n".join(lines)


def _on_pre_llm_call(
    sender_id: str = "",
    platform: str = "",
    **_kwargs: Any,
) -> dict[str, str] | None:
    if not _ux.is_tuikbrain_profile():
        return None
    if str(platform or "").strip().lower() == "cron":
        return None
    primary_cid = str(sender_id or "").strip()
    last_cid = _state.last_active_chat_id()
    ctx_text = _build_turn_runtime_context(primary_cid or last_cid, fallback_chat_id=last_cid)
    return {"context": ctx_text} if ctx_text else None


def register(ctx: Any) -> None:
    _ux.set_plugin_ctx(ctx)
    ctx.register_hook("pre_gateway_dispatch", _handle_pre_gateway_dispatch)
    ctx.register_hook("pre_llm_call", _on_pre_llm_call)
    ctx.register_hook("on_tool_start", _on_tool_start)
    ctx.register_hook("post_tool_call", _on_post_tool_call)
    ctx.register_hook("post_llm_call", _on_post_llm_call)
    try:
        ctx.register_hook("transform_llm_output", _transform_stale_media_paths, hold_stream=True)
    except TypeError:
        ctx.register_hook("transform_llm_output", _transform_stale_media_paths)
    reg_tg = getattr(ctx, "register_telegram_handler", None)
    if callable(reg_tg):
        reg_tg(_ux.wire_telegram_ux)
    for cmd, _, reg_desc in COMMAND_MENU:
        if not reg_desc:
            continue
        fn = {
            "summary": _cmd_summary,
            "search": _cmd_search,
            "loops": _cmd_loops,
            "reminders": _cmd_reminders,
            "revert": _cmd_revert,
            "sync": _cmd_sync,
            "customize": _cmd_customize,
            "connect": _cmd_connect,
            "labels": _cmd_labels,
        }[cmd]
        ctx.register_command(cmd, fn, description=reg_desc)
