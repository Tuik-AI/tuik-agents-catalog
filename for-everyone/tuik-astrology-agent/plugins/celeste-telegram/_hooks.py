"""Hermes hook wiring and plugin registration for Celeste on Telegram."""

from __future__ import annotations

import contextlib
from typing import Any

from . import _i18n as i18n
from . import _runtime as runtime
from . import _status as _status_mod  # noqa: F401
from ._commands import COMMAND_HANDLERS, command_name, event_text, reg_cmd_stub
from ._constants import CELESTE_PROFILE, PROFILE_DIR, SECRET_RE, TOOL_PHASE_LABELS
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


def is_celeste_profile(source_or_event: Any, gateway: Any = None) -> bool:
    source = getattr(source_or_event, "source", source_or_event)
    name = _source_profile_name(source)
    if name:
        return name == CELESTE_PROFILE
    multiplex = bool(
        getattr(gateway, "multiplex_profiles", False)
        or getattr(getattr(gateway, "config", None), "multiplex_profiles", False)
    )
    return not multiplex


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
    if gateway is None or getattr(gateway, "_celeste_reset_patch", False):
        return
    patched = False
    for attr in ("_reset_notice_session_info", "_build_reset_info_text"):
        original = getattr(gateway, attr, None)
        if not callable(original):
            continue

        def _make_wrapper(orig: Any) -> Any:
            def _reset_info_text(*args: Any, **kwargs: Any) -> str:
                target = getattr(args[0], "source", args[0]) if args else kwargs.get("source")
                if is_celeste_profile(target, gateway):
                    return ""
                return orig(*args, **kwargs)

            return _reset_info_text

        with contextlib.suppress(Exception):
            setattr(gateway, attr, _make_wrapper(original))
            patched = True

    orig_busy_ack = getattr(gateway, "_send_busy_ack_reply", None)
    if callable(orig_busy_ack) and not getattr(gateway, "_celeste_busy_ack_patch", False):
        async def _suppress_raw_busy_ack(event: Any, adapter: Any, message: str, *args: Any, **kwargs: Any) -> Any:
            if is_celeste_profile(getattr(event, "source", None), gateway):
                return None
            return await orig_busy_ack(event, adapter, message, *args, **kwargs)

        with contextlib.suppress(Exception):
            gateway._send_busy_ack_reply = _suppress_raw_busy_ack
            gateway._celeste_busy_ack_patch = True
            patched = True
    if patched:
        with contextlib.suppress(Exception):
            gateway._celeste_reset_patch = True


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


def _lookup_chat_id_for_session_id(session_id: str) -> str:
    sid = str(session_id or "").strip()
    if not sid:
        return ""
    state_db = PROFILE_DIR / "state.db"
    if not state_db.exists():
        return ""
    with contextlib.suppress(Exception):
        import sqlite3

        con = sqlite3.connect(f"file:{state_db}?mode=ro", uri=True, timeout=0.5)
        try:
            row = con.execute("SELECT chat_id, session_key FROM sessions WHERE id = ? LIMIT 1", (sid,)).fetchone()
            if row:
                found = str(row[0] or "").strip()
                if not found and row[1] and ":telegram:" in str(row[1]):
                    found = str(row[1]).rsplit(":", 1)[-1].strip()
                if found:
                    runtime.ACTIVE_CHAT_BY_SESSION[sid] = found
                    return found
        finally:
            con.close()
    return ""


def chat_for_session(session_id: str, session_key: str = "") -> str:
    sid = str(session_id or "").strip()
    skey = str(session_key or "").strip()
    if sid and sid in runtime.ACTIVE_CHAT_BY_SESSION:
        return runtime.ACTIVE_CHAT_BY_SESSION[sid]
    if skey and skey in runtime.ACTIVE_CHAT_BY_SESSION:
        return runtime.ACTIVE_CHAT_BY_SESSION[skey]
    if sid:
        return _lookup_chat_id_for_session_id(sid)
    return ""


def _remember_user_msg(chat_id: str, text: str) -> None:
    if chat_id and text:
        runtime.LAST_USER_MSG[chat_id] = SECRET_RE.sub("«redacted-secret»", text)[:1000]


def _prepare_dispatch_context(
    gateway: Any,
    event: Any,
    source: Any,
    text: str,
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
        detected_lang = i18n.detect_chat_lang(text) or i18n.extract_telegram_lang(event)
        if detected_lang:
            runtime.CHAT_LANG_HINT[chat_id] = detected_lang
    patch_silent_reset_info(gateway)
    adapter = _resolve_adapter(gateway, source)
    metadata = _resolve_metadata(gateway, source)
    if adapter is not None:
        ensure_telegram_ux_hooks(adapter)
        install_callback_handler(adapter)
    return chat_id, adapter, metadata


async def _dispatch_slash_command(
    gateway: Any,
    event: Any,
    source: Any,
    chat_id: str,
    *,
    adapter: Any,
    metadata: dict[str, Any] | None,
) -> dict[str, Any] | None:
    handler = COMMAND_HANDLERS.get(command_name(event))
    if handler is None or adapter is None:
        return None
    begin_turn(source, gateway=gateway)
    suppress_slow_status(source)
    result: dict[str, Any] | None = None
    try:
        result = await handler(gateway, event, source, adapter=adapter, metadata=metadata)
        return result
    finally:
        rewritten = str(result.get("text") or "") if isinstance(result, dict) and result.get("action") == "rewrite" else ""
        if rewritten and not rewritten.startswith("/"):
            _remember_user_msg(chat_id, rewritten)
            clear_slow_status(source)
            start_slow_status(source, metadata=metadata)
        else:
            suppress_slow_status(source)


async def on_pre_gateway_dispatch(
    gateway: Any,
    event: Any = None,
    session_store: Any = None,
    **_kwargs: Any,
) -> dict[str, Any] | None:
    if event is None or not is_celeste_profile(event, gateway):
        return None
    source = getattr(event, "source", None)
    if source is None or not is_authorized_source(gateway, source):
        return None

    text = event_text(event)
    chat_id, adapter, metadata = _prepare_dispatch_context(gateway, event, source, text, session_store=session_store)
    if not text.startswith("/"):
        busy_now, _, _ = get_active_busy_status(chat_id, gateway=gateway, source=source)
        if busy_now and text:
            return None
        _remember_user_msg(chat_id, text)
        begin_turn(source, gateway=gateway)
        clear_slow_status(source)
        start_slow_status(source, metadata=metadata)
        return None
    return await _dispatch_slash_command(gateway, event, source, chat_id, adapter=adapter, metadata=metadata)


def on_pre_llm_call(session_id: str = "", session_key: str = "", **_kwargs: Any) -> dict[str, str] | None:
    """Silently inject local clock, owner profile status, and multi-person directory summary."""
    skey = str(session_key or "").strip()
    if skey and skey.startswith("agent:") and f":{CELESTE_PROFILE}:" not in skey:
        return None
    with contextlib.suppress(Exception):
        import astro_store as store

        line = store.build_silent_context_line()
        if line:
            return {"context": line}
    return None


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
    for name, fn in (
        ("pre_gateway_dispatch", on_pre_gateway_dispatch),
        ("pre_llm_call", on_pre_llm_call),
        ("on_tool_start", on_tool_start),
        ("post_tool_call", on_post_tool_call),
        ("post_llm_call", on_post_llm_call),
    ):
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
        cmds = (
            ("start", "Start and open the main menu"),
            ("chart", "Calculate and read a full birth chart with wheel art"),
            ("signs", "Pick any of the 12 zodiac signs for today's forecast"),
            ("today", "See today's sky and your personal transits"),
            ("year", "Full yearly forecast (Solar Return, year theme, eclipses)"),
            ("moon", "Current Moon phase, upcoming lunations, and eclipses"),
            ("synastry", "Compare two charts for compatibility"),
            ("news", "Fresh astrology news and transit updates"),
            ("art", "Create a storybook astrological illustration"),
            ("profiles", "View or manage your saved profiles directory"),
            ("reminders", "Manage scheduled general and personal briefings"),
            ("new", "Start a fresh chat while keeping saved profiles"),
            ("stop", "Pause the current reply"),
            ("help", "See what Astrology Agent can help with"),
        )
        for cmd_name, desc in cmds:
            with contextlib.suppress(Exception):
                reg_cmd(cmd_name, reg_cmd_stub(desc), description=desc)
