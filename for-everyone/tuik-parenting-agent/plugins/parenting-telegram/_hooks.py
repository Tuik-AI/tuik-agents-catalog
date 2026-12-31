"""Hermes hook entry points for Parenting Agent (Nina) on Telegram."""

from __future__ import annotations

import contextlib
from typing import Any

from . import _i18n as i18n
from . import _runtime as runtime
from . import _status as _status_mod  # noqa: F401
from ._commands import (
    COMMAND_HANDLERS,
    command_name,
    event_text,
    reg_cmd_family,
    reg_cmd_log,
    reg_cmd_milk,
    reg_cmd_prompt,
    reg_cmd_reminders,
    reg_cmd_solids,
)
from ._constants import PARENTING_PROFILE, PROFILE_DIR, SECRET_RE, TOOL_PHASE_LABELS
from ._status import (
    clear_slow_status,
    get_active_busy_status,
    mark_tool_finished,
    mark_tool_started,
    record_gateway_loop,
    start_slow_status,
    suppress_slow_status,
    touch_status_activity,
    update_status_label,
)
from ._telegram_io import (
    begin_turn,
    chat_id_for,
    ensure_telegram_ux_hooks,
    install_callback_handler,
    session_key_for,
    wire_telegram_ux,
)
from ._text import sanitize_outbound_text


def _source_profile_name(source: Any) -> str:
    return str(getattr(source, "profile", "") or "").strip()


def is_parenting_profile(source_or_event: Any) -> bool:
    source = getattr(source_or_event, "source", source_or_event)
    return _source_profile_name(source) == PARENTING_PROFILE


def is_pa_profile(source: Any = None, gateway: Any = None) -> bool:
    name = _source_profile_name(source)
    if name:
        return name == PARENTING_PROFILE
    multiplex = bool(
        getattr(gateway, "multiplex_profiles", False)
        or getattr(getattr(gateway, "config", None), "multiplex_profiles", False)
    )
    if multiplex:
        return False
    if gateway is None:
        return bool(str(getattr(source, "chat_id", "") or ""))
    active_fn = getattr(gateway, "_active_profile_name", None)
    active = ""
    if callable(active_fn):
        with contextlib.suppress(Exception):
            active = str(active_fn() or "").strip()
    if active:
        return active == PARENTING_PROFILE
    return True


def is_authorized_source(gateway: Any, source: Any) -> bool:
    check = getattr(gateway, "_is_user_authorized_for_source", None)
    if not callable(check):
        return False
    try:
        return bool(check(source))
    except Exception:
        return False


def _resolve_adapter(gateway: Any, source: Any) -> Any:
    adapter_fn = getattr(gateway, "_delivery_adapter_for", None)
    if callable(adapter_fn) and source is not None:
        with contextlib.suppress(Exception):
            resolved = adapter_fn(source)
            if resolved is not None:
                return resolved
    return getattr(source, "adapter", None)


def _resolve_metadata(gateway: Any, source: Any) -> dict[str, Any] | None:
    meta_fn = getattr(gateway, "_thread_metadata_for_source", None)
    if callable(meta_fn) and source is not None:
        with contextlib.suppress(Exception):
            meta = meta_fn(source)
            if isinstance(meta, dict):
                return meta
    return None


def patch_silent_reset_info(gateway: Any) -> None:
    if gateway is None or getattr(gateway, "_parenting_reset_patch", False):
        return
    patched = False
    for attr in ("_reset_notice_session_info", "_build_reset_info_text"):
        original = getattr(gateway, attr, None)
        if not callable(original):
            continue

        def _make_wrapper(orig: Any) -> Any:
            def _reset_info_text(*args: Any, **kwargs: Any) -> str:
                target = getattr(args[0], "source", args[0]) if args else kwargs.get("source")
                if is_pa_profile(target, gateway):
                    return ""
                return orig(*args, **kwargs)

            return _reset_info_text

        with contextlib.suppress(Exception):
            setattr(gateway, attr, _make_wrapper(original))
            patched = True
    orig_busy_ack = getattr(gateway, "_send_busy_ack_reply", None)
    if callable(orig_busy_ack) and not getattr(gateway, "_parenting_busy_ack_patch", False):
        async def _suppress_raw_busy_ack(event: Any, adapter: Any, message: str, *args: Any, **kwargs: Any) -> Any:
            if is_pa_profile(getattr(event, "source", None), gateway):
                return None
            return await orig_busy_ack(event, adapter, message, *args, **kwargs)

        with contextlib.suppress(Exception):
            gateway._send_busy_ack_reply = _suppress_raw_busy_ack
            gateway._parenting_busy_ack_patch = True
            patched = True
    if patched:
        with contextlib.suppress(Exception):
            gateway._parenting_reset_patch = True


def _register_session_aliases(chat_id: str, skey: str, source: Any, gateway: Any, session_store: Any = None) -> None:
    if not chat_id:
        return
    if skey:
        runtime.ACTIVE_CHAT_BY_SESSION[skey] = chat_id
    src_sid = str(getattr(source, "session_id", "") or "").strip()
    if src_sid:
        runtime.ACTIVE_CHAT_BY_SESSION[src_sid] = chat_id
    ss = session_store or getattr(gateway, "session_store", None)
    if ss is None or not skey:
        return
    peek = getattr(ss, "peek_session_id", None)
    if callable(peek):
        with contextlib.suppress(Exception):
            sid = str(peek(skey) or "").strip()
            if sid:
                runtime.ACTIVE_CHAT_BY_SESSION[sid] = chat_id
                return
    lookup = getattr(ss, "lookup_by_session_key", None)
    if callable(lookup):
        with contextlib.suppress(Exception):
            entry = lookup(skey)
            sid = str(getattr(entry, "session_id", "") or "").strip()
            if sid:
                runtime.ACTIVE_CHAT_BY_SESSION[sid] = chat_id


def _lookup_chat_id_in_store(sid: str) -> str:
    gw = runtime.LAST_GATEWAY
    ss = getattr(gw, "session_store", None) if gw is not None else None
    lookup = getattr(ss, "lookup_by_session_id", None) if ss is not None else None
    if not callable(lookup):
        return ""
    with contextlib.suppress(Exception):
        entry = lookup(sid)
        if entry is None:
            return ""
        origin_chat = str(getattr(getattr(entry, "origin", None), "chat_id", "") or "").strip()
        if origin_chat:
            return origin_chat
        entry_key = str(getattr(entry, "session_key", "") or "").strip()
        if entry_key:
            return runtime.ACTIVE_CHAT_BY_SESSION.get(entry_key, "")
    return ""


def _lookup_chat_id_in_state_db(sid: str) -> str:
    state_db = PROFILE_DIR / "state.db"
    if not state_db.exists():
        return ""
    with contextlib.suppress(Exception):
        import sqlite3

        con = sqlite3.connect(f"file:{state_db}?mode=ro", uri=True, timeout=0.5)
        try:
            row = con.execute("SELECT chat_id, session_key FROM sessions WHERE id = ? LIMIT 1", (sid,)).fetchone()
            if not row:
                return ""
            found_chat = str(row[0] or "").strip()
            if not found_chat and row[1]:
                skey = str(row[1])
                found_chat = runtime.ACTIVE_CHAT_BY_SESSION.get(skey, "")
                if not found_chat and ":telegram:" in skey:
                    found_chat = skey.rsplit(":", 1)[-1].strip()
            return found_chat
        finally:
            con.close()
    return ""


def _lookup_chat_id_for_session_id(session_id: str) -> str:
    sid = str(session_id or "").strip()
    if not sid:
        return ""
    found = _lookup_chat_id_in_store(sid) or _lookup_chat_id_in_state_db(sid)
    if found:
        runtime.ACTIVE_CHAT_BY_SESSION[sid] = found
    return found


def _prepare_dispatch_context(
    gateway: Any,
    event: Any,
    source: Any,
    session_store: Any = None,
) -> tuple[str, Any, dict[str, Any] | None]:
    record_gateway_loop()
    runtime.LAST_GATEWAY = gateway
    chat_id = chat_id_for(source)
    skey = session_key_for(source, gateway=gateway)
    runtime.LAST_ACTIVE_CHAT_ID = chat_id or runtime.LAST_ACTIVE_CHAT_ID
    if chat_id:
        runtime.LAST_SOURCES[chat_id] = source
        runtime.LAST_SESSION_KEYS[chat_id] = skey
        _register_session_aliases(chat_id, skey, source, gateway, session_store=session_store)
        tg_lang = i18n.extract_telegram_lang(event)
        if tg_lang:
            runtime.CHAT_LANG_HINT[chat_id] = tg_lang

    patch_silent_reset_info(gateway)
    adapter = _resolve_adapter(gateway, source)
    metadata = _resolve_metadata(gateway, source)
    if adapter is not None:
        ensure_telegram_ux_hooks(adapter)
        install_callback_handler(adapter)
    return chat_id, adapter, metadata


def _remember_user_msg(chat_id: str, text: str) -> None:
    if chat_id and text:
        runtime.LAST_USER_MSG[chat_id] = SECRET_RE.sub("«redacted-secret»", text)[:1000]


async def _dispatch_user_message(
    gateway: Any,
    source: Any,
    chat_id: str,
    text: str,
) -> dict[str, Any] | None:
    busy_now, _, _ = get_active_busy_status(chat_id, gateway=gateway, source=source)
    if busy_now and text:
        # Native Hermes busy_input_mode=steer delivers mid-turn messages directly without hardcoded stop words.
        return None
    _remember_user_msg(chat_id, text)
    begin_turn(source, gateway=gateway)
    clear_slow_status(source)
    start_slow_status(source)
    return None


async def _dispatch_slash_command(
    gateway: Any,
    event: Any,
    source: Any,
    chat_id: str,
    *,
    adapter: Any,
    metadata: dict[str, Any] | None,
) -> dict[str, Any] | None:
    name = command_name(event)
    handler = COMMAND_HANDLERS.get(name)
    if handler is None or adapter is None:
        return None

    begin_turn(source, gateway=gateway)
    suppress_slow_status(source)
    result: dict[str, Any] | None = None
    try:
        result = await handler(gateway, event, source, adapter=adapter, metadata=metadata)
        return result
    finally:
        if isinstance(result, dict) and result.get("action") == "rewrite":
            if chat_id and result.get("text"):
                _remember_user_msg(chat_id, str(result["text"]))
            clear_slow_status(source)
            start_slow_status(source)
        else:
            suppress_slow_status(source)


async def on_pre_gateway_dispatch(
    gateway: Any,
    event: Any = None,
    session_store: Any = None,
    **_kwargs: Any,
) -> dict[str, Any] | None:
    if event is None or not is_parenting_profile(event):
        return None
    source = getattr(event, "source", None)
    if source is None:
        return None
    if not is_authorized_source(gateway, source):
        return None

    chat_id, adapter, metadata = _prepare_dispatch_context(gateway, event, source, session_store=session_store)
    text = event_text(event)
    if not text.startswith("/"):
        return await _dispatch_user_message(gateway, source, chat_id, text)
    return await _dispatch_slash_command(gateway, event, source, chat_id, adapter=adapter, metadata=metadata)


def chat_for_session(session_id: str, session_key: str = "") -> str:
    sid = str(session_id or "").strip()
    skey = str(session_key or "").strip()
    if sid and sid in runtime.ACTIVE_CHAT_BY_SESSION:
        return runtime.ACTIVE_CHAT_BY_SESSION[sid]
    if skey and skey in runtime.ACTIVE_CHAT_BY_SESSION:
        return runtime.ACTIVE_CHAT_BY_SESSION[skey]
    if sid:
        resolved = _lookup_chat_id_for_session_id(sid)
        if resolved:
            return resolved
    return ""


def on_tool_start(
    tool_name: str = "",
    function_name: str = "",
    session_id: str = "",
    session_key: str = "",
    **_kwargs: Any,
) -> None:
    chat_id = chat_for_session(session_id, session_key) or runtime.LAST_ACTIVE_CHAT_ID
    if not chat_id:
        return
    runtime.TURN_PHASE[chat_id] = "tools"
    mark_tool_started(chat_id)
    tname = tool_name or function_name
    label = i18n.tool_phase_label(tname, runtime.CHAT_LANG_HINT.get(chat_id, "")) or TOOL_PHASE_LABELS.get(tname)
    if label:
        update_status_label(chat_id, label)
    else:
        touch_status_activity(chat_id)


def on_post_tool_call(
    tool_name: str = "",
    function_name: str = "",
    session_id: str = "",
    session_key: str = "",
    **_kwargs: Any,
) -> None:
    chat_id = chat_for_session(session_id, session_key) or runtime.LAST_ACTIVE_CHAT_ID
    if not chat_id:
        return
    runtime.TURN_PHASE[chat_id] = "tools"
    mark_tool_finished(chat_id)
    if chat_id not in runtime.CURRENT_TOOL_LABEL:
        tname = tool_name or function_name
        label = i18n.tool_phase_label(tname, runtime.CHAT_LANG_HINT.get(chat_id, "")) or TOOL_PHASE_LABELS.get(tname)
        if label:
            update_status_label(chat_id, label)


def on_pre_llm_call(session_id: str = "", session_key: str = "", **_kwargs: Any) -> dict[str, str] | None:
    """Silently inject parent's local clock, family summary, milk stash & BLW counts (profile-isolated)."""
    import parenting_store as store

    skey = str(session_key or "").strip()
    if skey and skey.startswith("agent:") and f":{PARENTING_PROFILE}:" not in skey:
        return None
    if (
        runtime.LAST_GATEWAY is not None
        and not is_pa_profile(gateway=runtime.LAST_GATEWAY)
        and not chat_for_session(session_id, skey)
    ):
        return None
    with contextlib.suppress(Exception):
        line = store.build_silent_context_line()
        if line:
            return {"context": line}
    return None


def on_post_llm_call(session_id: str = "", session_key: str = "", **_kwargs: Any) -> None:
    chat_id = chat_for_session(session_id, session_key) or runtime.LAST_ACTIVE_CHAT_ID
    if chat_id:
        suppress_slow_status(chat_id)


def on_transform_llm_output(
    response_text: str = "",
    content: str = "",
    user_message: str = "",
    session_id: str = "",
    session_key: str = "",
    **_kwargs: Any,
) -> str | None:
    text = response_text if response_text else content
    if not isinstance(text, str) or not text:
        return None
    cid = chat_for_session(session_id, session_key) or runtime.LAST_ACTIVE_CHAT_ID
    umsg = user_message or (runtime.LAST_USER_MSG.get(cid, "") if cid else "")
    lang = runtime.CHAT_LANG_HINT.get(cid, "") if cid else ""
    cleaned = sanitize_outbound_text(text, user_message=umsg, lang=lang)
    return cleaned if cleaned != text else None


def register(ctx: Any) -> None:
    runtime.CTX = ctx
    hooks = {
        "pre_gateway_dispatch": on_pre_gateway_dispatch,
        "pre_llm_call": on_pre_llm_call,
        "on_tool_start": on_tool_start,
        "post_tool_call": on_post_tool_call,
        "post_llm_call": on_post_llm_call,
    }
    for name, fn in hooks.items():
        with contextlib.suppress(Exception):
            ctx.register_hook(name, fn)
    with contextlib.suppress(Exception):
        try:
            ctx.register_hook("transform_llm_output", on_transform_llm_output, hold_stream=True)
        except TypeError:
            ctx.register_hook("transform_llm_output", on_transform_llm_output)

    reg_tg = getattr(ctx, "register_telegram_handler", None)
    if callable(reg_tg):
        reg_tg(wire_telegram_ux)

    reg_cmd = getattr(ctx, "register_command", None)
    if callable(reg_cmd):
        reg_cmd("family", reg_cmd_family, description="View saved notes about your family and kids")
        reg_cmd("log", reg_cmd_log, description="View recent baby/family logs and export handoff or visit-prep PDFs")
        reg_cmd("sleep", reg_cmd_prompt("pa:act:sleep"), description="Get help with sleep, naps, or night wakes")
        reg_cmd("solids", reg_cmd_solids, description="Track BLW foods tried, rejections, safe cuts, and 30-day PDFs")
        reg_cmd("milk", reg_cmd_milk, description="Manage living pumped milk stash, expiry alerts, and 7-day oldest-first PDFs")
        reg_cmd("reminders", reg_cmd_reminders, description="View, pause, or delete your parenting reminders")
