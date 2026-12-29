"""Gateway lifecycle hooks: dispatch, tool phases, LLM output sanitizing."""

from __future__ import annotations

import contextlib
import json
from typing import Any

from li_config import LINKEDIN_PROFILE
from li_copy import HELP_TEXT, WELCOME_TEXT, get_help_text, get_welcome_text
import li_i18n
from li_sessions import patch_silent_reset_info, session_key_for
from li_status import (
    clear_slow_status,
    get_active_busy_status,
    mark_tool_finished,
    mark_tool_started,
    send_non_disruptive_notice,
    start_slow_status,
    suppress_slow_status,
    TOOL_PHASE_LABELS,
)
from li_text import build_new_session_text, sanitize_outbound_text
from li_ux import ensure_telegram_ux_hooks as ensure_ux
import li_state as rt
import store


def _is_linkedin_profile(event: Any) -> bool:
    return getattr(getattr(event, "source", None), "profile", None) == LINKEDIN_PROFILE


async def handle_li_builtin_command(
    cmd: str,
    gateway: Any,
    event: Any,
    adapter: Any,
    source: Any,
    metadata: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if cmd in {"new", "reset"}:
        patch_silent_reset_info(gateway)
        store.clear_presented_draft_gate(chat_id=str(getattr(source, "chat_id", "") or ""))
        reset_fn = getattr(gateway, "_handle_reset_command", None)
        if callable(reset_fn):
            await reset_fn(event)
        key = session_key_for(gateway, source, str(source.chat_id))
        if key:
            rt.LAST_SESSION_KEYS[str(source.chat_id)] = key
            rt.ACTIVE_CHAT_BY_SESSION[key] = str(source.chat_id)
        get_args = getattr(event, "get_command_args", None)
        raw_title = (get_args() if callable(get_args) else "").strip()
        if adapter is not None:
            await adapter.send(
                source.chat_id,
                build_new_session_text(title=raw_title),
                metadata=metadata,
            )
        return {"action": "skip"}
    if cmd == "start":
        store.reset_turn_ui_state(stage="onboarding", user_message="/start")
        if adapter is not None:
            await adapter.send(source.chat_id, get_welcome_text(), metadata=metadata)
        return {"action": "skip"}
    if cmd in {"help", "commands"}:
        if adapter is not None:
            await adapter.send(source.chat_id, get_help_text(), metadata=metadata)
        return {"action": "skip"}
    if cmd == "stop":
        stop_reply: Any = None
        stop_fn = getattr(gateway, "_handle_stop_command", None)
        if callable(stop_fn):
            stop_reply = await stop_fn(event)
        if adapter is not None:
            await clear_slow_status(str(source.chat_id))
            reply_text = ""
            if stop_reply is not None:
                if isinstance(stop_reply, str):
                    reply_text = stop_reply.strip()
                else:
                    reply_text = str(
                        getattr(stop_reply, "text", None) or getattr(stop_reply, "content", None) or ""
                    ).strip()
            await adapter.send(
                source.chat_id,
                reply_text or li_i18n.t("stopped"),
                metadata=metadata,
            )
        return {"action": "skip"}
    return None


def _extract_event_command(event: Any) -> tuple[str, str]:
    get_cmd = getattr(event, "get_command", None)
    cmd = (get_cmd() or "").strip().lower() if callable(get_cmd) else ""
    raw_user_text = str(getattr(event, "text", "") or getattr(event, "content", "") or "").strip()
    if not cmd and raw_user_text.startswith("/") and len(raw_user_text) > 1:
        cmd = raw_user_text[1:].split(None, 1)[0].split("@", 1)[0].strip().lower()
    return cmd, raw_user_text


def _sync_dispatch_routing(gateway: Any, adapter: Any, source: Any, chat_id: str) -> None:
    rt.LAST_CHAT_ID = chat_id
    rt.PHASE_BY_CHAT.pop(chat_id, None)
    rt.ACTIVE_DELEGATION_MSG.pop(chat_id, None)
    if adapter is None:
        return
    ensure_ux(adapter, gateway)
    rt.LAST_SOURCES[chat_id] = source
    key = session_key_for(gateway, source, chat_id)
    if key:
        rt.LAST_SESSION_KEYS[chat_id] = key
        rt.ACTIVE_CHAT_BY_SESSION[key] = chat_id


async def _clear_command_status(chat_id: str) -> None:
    suppress_slow_status(chat_id)
    await clear_slow_status(chat_id)


def _resolve_gateway_io(gateway: Any, source: Any) -> tuple[Any, dict[str, Any] | None]:
    adapter_fn = getattr(gateway, "_delivery_adapter_for", None)
    adapter = adapter_fn(source) if callable(adapter_fn) else None
    meta_fn = getattr(gateway, "_thread_metadata_for_source", None)
    metadata = meta_fn(source) if callable(meta_fn) else None
    return adapter, metadata


async def _handle_busy_dispatch(
    gateway: Any,
    event: Any,
    adapter: Any,
    source: Any,
    metadata: dict[str, Any] | None,
    chat_id: str,
    raw_user_text: str,
) -> tuple[bool, dict[str, Any] | None]:
    busy_now, busy_phase, busy_elapsed = get_active_busy_status(chat_id, gateway=gateway, source=source)
    if not busy_now:
        return False, None
    # Native Hermes busy_input_mode=steer delivers mid-turn messages directly without hardcoded stop words.
    return True, None


async def _maybe_send_busy_help(
    gateway: Any,
    adapter: Any,
    source: Any,
    metadata: dict[str, Any] | None,
    chat_id: str,
) -> dict[str, Any] | None:
    busy_now, _bp, _be = get_active_busy_status(chat_id, gateway=gateway, source=source)
    if busy_now and adapter is not None and await send_non_disruptive_notice(
        adapter, chat_id, get_help_text(), metadata=metadata
    ):
        return {"action": "skip"}
    return None


async def _dispatch_command_or_turn(
    cmd: str,
    raw_user_text: str,
    gateway: Any,
    event: Any,
    adapter: Any,
    source: Any,
    metadata: dict[str, Any] | None,
    chat_id: str,
) -> dict[str, Any] | None:
    _sync_dispatch_routing(gateway, adapter, source, chat_id)

    if cmd in {"credits", "billing", "keys", "key", "apikey", "apikeys"}:
        await _clear_command_status(chat_id)
        return None

    store.reset_turn_ui_state(stage=("onboarding" if cmd in {"style", "start"} else ""), user_message=raw_user_text)
    if cmd in {"new", "reset"}:
        store.clear_presented_draft_gate(chat_id=chat_id)
    if not cmd:
        store.begin_turn_approval_gate(raw_user_text, button_approved=False, source="telegram", chat_id=chat_id)
        if adapter is not None:
            start_slow_status(adapter, chat_id, metadata)
        return None

    await _clear_command_status(chat_id)
    if cmd not in {"new", "reset", "start", "stop", "help", "commands"}:
        return None
    return await handle_li_builtin_command(cmd, gateway, event, adapter, source, metadata)


async def on_pre_gateway_dispatch(gateway: Any, event: Any, **kwargs: Any) -> dict[str, Any] | None:
    if not _is_linkedin_profile(event):
        return None
    source = getattr(event, "source", None)
    if source is None:
        return None

    rt.LAST_GATEWAY = gateway
    patch_silent_reset_info(gateway)

    auth_fn = getattr(gateway, "_is_user_authorized_for_source", None)
    if callable(auth_fn) and not auth_fn(source):
        return None

    adapter, metadata = _resolve_gateway_io(gateway, source)
    chat_id = str(getattr(source, "chat_id", "") or "")
    cmd, raw_user_text = _extract_event_command(event)

    # Native Hermes busy_input_mode=steer delivers mid-turn messages directly without hardcoded stop words.
    if not cmd and raw_user_text:
        handled, busy_res = await _handle_busy_dispatch(
            gateway, event, adapter, source, metadata, chat_id, raw_user_text
        )
        if handled:
            return busy_res

    if cmd in {"help", "commands"}:
        help_res = await _maybe_send_busy_help(gateway, adapter, source, metadata, chat_id)
        if help_res is not None:
            return help_res

    return await _dispatch_command_or_turn(cmd, raw_user_text, gateway, event, adapter, source, metadata, chat_id)


def _extract_called_tool_names(tool_name: str, args: dict[str, Any] | None) -> list[str]:
    names: list[str] = []
    if tool_name == "tool_call" and isinstance(args, dict) and isinstance(args.get("calls"), list):
        for item in args["calls"]:
            if isinstance(item, dict) and item.get("name"):
                names.append(str(item["name"]))
    elif tool_name:
        names.append(tool_name)
    return names


def _result_text(result: Any) -> str:
    return result if isinstance(result, str) else json.dumps(result or {})


def _update_phase(called: list[str], cid: str) -> None:
    if not cid:
        return
    for name in reversed(called):
        phase = li_i18n.get_tool_phase_label(name) or TOOL_PHASE_LABELS.get(name)
        if phase:
            rt.PHASE_BY_CHAT[cid] = phase
            return


def _on_tool_start(
    tool_name: str = "",
    function_name: str = "",
    session_id: str = "",
    **_kwargs: Any,
) -> None:
    cid = rt.ACTIVE_CHAT_BY_SESSION.get(str(session_id or ""), "") or rt.LAST_CHAT_ID
    if not cid:
        return
    mark_tool_started(cid)
    tname = tool_name or function_name
    if tname:
        _update_phase([tname], cid)


def _on_post_tool_call(
    tool_name: str = "",
    args: dict[str, Any] | None = None,
    result: Any = None,
    status: str | None = None,
    session_id: str = "",
    **_kwargs: Any,
) -> None:
    called = _extract_called_tool_names(tool_name, args)
    cid = rt.ACTIVE_CHAT_BY_SESSION.get(str(session_id or ""), "") or rt.LAST_CHAT_ID
    mark_tool_finished(cid)
    _update_phase(called, cid)
    result_text = _result_text(result).lower()

    if "delegate_task" in called and status != "error" and '"error"' not in result_text and "blocked:" not in result_text:
        store.record_turn_ui_event("delegation_dispatched", delegation_pending=True, tool_name="delegate_task")
    if "linkedin_zernio_publish" in called and (status == "error" or "blocked:" in result_text):
        store.record_turn_ui_event("publish_gate_blocked", stage="approval", tool_name="linkedin_zernio_publish")
    if "image_generate" in called and status != "error" and (
        '"success": true' in result_text or ('"error"' not in result_text and '"failed' not in result_text)
    ):
        store.record_turn_ui_event("image_generated", stage="approval", has_image=True, tool_name="image_generate")


def _parse_tool_arguments(raw_args: Any) -> dict[str, Any] | None:
    if isinstance(raw_args, dict):
        return raw_args
    if isinstance(raw_args, str) and raw_args.strip().startswith("{"):
        with contextlib.suppress(ValueError, TypeError):
            parsed = json.loads(raw_args)
            return parsed if isinstance(parsed, dict) else None
    return None


def _current_turn_messages(conversation_history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    turn_messages: list[dict[str, Any]] = []
    for message in reversed(conversation_history):
        if message.get("role") == "user":
            break
        turn_messages.append(message)
    turn_messages.reverse()
    return turn_messages


def _on_post_llm_call(
    conversation_history: list[dict[str, Any]] | None = None,
    session_id: str = "",
    **_kwargs: Any,
) -> None:
    if not isinstance(conversation_history, list):
        return
    cid = rt.ACTIVE_CHAT_BY_SESSION.get(str(session_id or ""), "") or rt.LAST_CHAT_ID
    for message in _current_turn_messages(conversation_history):
        for tool_call in message.get("tool_calls") or []:
            fn_obj = tool_call.get("function") if isinstance(tool_call, dict) else None
            if not isinstance(fn_obj, dict):
                continue
            called = _extract_called_tool_names(str(fn_obj.get("name") or ""), _parse_tool_arguments(fn_obj.get("arguments")))
            _update_phase(called, cid)
            if "image_generate" in called and "image_generate" not in store.get_turn_ui_state().get("tools", []):
                store.record_turn_ui_event("image_called", tool_name="image_generate")


def _on_transform_llm_output(
    response_text: str = "",
    content: str = "",
    user_message: str = "",
    **_kwargs: Any,
) -> str | None:
    text = response_text if response_text else content
    if not isinstance(text, str) or not text:
        return None
    umsg = user_message or str(store.get_turn_ui_state().get("user_message") or "")
    cleaned = sanitize_outbound_text(text, user_message=umsg)
    return cleaned if cleaned != text else None
