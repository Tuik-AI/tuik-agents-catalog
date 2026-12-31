"""Hermes hook entry points (and the small patches they apply) for the competitor assistant."""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any

from . import _i18n
from . import _runtime as runtime
from ._commands import (
    COMMAND_HANDLERS,
    brand_focus_switch_target,
    command_name,
    event_text,
    reg_cmd_brands,
    reg_cmd_competitors,
    reg_cmd_prompt,
    reg_cmd_reminders,
)
from ._constants import COMPETITOR_PROFILE, PROFILE_DIR, REPLY_KB_MAP, TOOL_PHASE_LABELS
from ._status import (
    clear_slow_status,
    get_active_busy_status,
    mark_tool_finished,
    mark_tool_started,
    record_gateway_loop,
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

_FOCUS_HINTS = (
    "switch to",
    "switch brand",
    "set focus",
    "focus on",
    "focus brand",
    "active brand",
    "use brand",
    "change focus",
    "make my focus",
    "cambiar a",
    "enfocar en",
    "passer à",
    "basculer sur",
    "mudar para",
    "focar em",
)


def _source_profile_name(source: Any) -> str:
    return str(getattr(source, "profile", "") or "").strip()


def is_competitor_profile(source_or_event: Any) -> bool:
    source = getattr(source_or_event, "source", source_or_event)
    return _source_profile_name(source) == COMPETITOR_PROFILE


def is_comp_profile(source: Any = None, gateway: Any = None) -> bool:
    """True only for this profile's own chat — never for every profile in multiplex mode."""
    name = _source_profile_name(source)
    if name:
        return name == COMPETITOR_PROFILE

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
        return active == COMPETITOR_PROFILE
    return True


def is_authorized_source(gateway: Any, source: Any) -> bool:
    """Fail closed: an exception or missing authorizer never grants access."""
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
    """Keep Hermes's own '/reset' banner text out of the chat; ours replaces it."""
    if gateway is None or getattr(gateway, "_competitor_reset_patch", False):
        return
    patched = False
    for attr in ("_reset_notice_session_info", "_build_reset_info_text"):
        original = getattr(gateway, attr, None)
        if not callable(original):
            continue

        def _make_wrapper(orig: Any) -> Any:
            def _reset_info_text(*args: Any, **kwargs: Any) -> str:
                target = getattr(args[0], "source", args[0]) if args else kwargs.get("source")
                if is_comp_profile(target, gateway):
                    return ""
                return orig(*args, **kwargs)

            return _reset_info_text

        with contextlib.suppress(Exception):
            setattr(gateway, attr, _make_wrapper(original))
            patched = True
    orig_busy_ack = getattr(gateway, "_send_busy_ack_reply", None)
    if callable(orig_busy_ack) and not getattr(gateway, "_competitor_busy_ack_patch", False):
        async def _suppress_raw_busy_ack(event: Any, adapter: Any, message: str, *args: Any, **kwargs: Any) -> Any:
            if is_comp_profile(getattr(event, "source", None), gateway):
                return None
            return await orig_busy_ack(event, adapter, message, *args, **kwargs)

        with contextlib.suppress(Exception):
            gateway._send_busy_ack_reply = _suppress_raw_busy_ack
            gateway._competitor_busy_ack_patch = True
            patched = True
    if patched:
        with contextlib.suppress(Exception):
            gateway._competitor_reset_patch = True


async def _maybe_switch_focus(source: Any, message: str, *, adapter: Any = None, metadata: dict[str, Any] | None = None) -> None:
    """Only explicit focus-switch phrasing reaches the intent router (keeps normal turns fast)."""
    low = (message or "").lower()
    if len(low) > 160 or not any(hint in low for hint in _FOCUS_HINTS):
        return
    with contextlib.suppress(Exception):
        result = await asyncio.to_thread(brand_focus_switch_target, source, message)
        if result.get("switched"):
            from ._commands import send_card

            await send_card(source, result["banner"], [], adapter=adapter, metadata=metadata)


def _register_session_aliases(chat_id: str, skey: str, source: Any, gateway: Any, session_store: Any = None) -> None:
    """Bind both session_key and active session_id to *chat_id* so tool/LLM hooks resolve accurately."""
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


def _lookup_chat_in_session_store(sid: str) -> str:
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


def _lookup_chat_in_state_db(sid: str) -> str:
    state_db = PROFILE_DIR / "state.db"
    if not state_db.exists():
        return ""
    with contextlib.suppress(Exception):
        import sqlite3

        con = sqlite3.connect(f"file:{state_db}?mode=ro", uri=True, timeout=0.5)
        try:
            row = con.execute(
                "SELECT chat_id, session_key FROM sessions WHERE id = ? LIMIT 1",
                (sid,),
            ).fetchone()
            if not row:
                return ""
            found_chat = str(row[0] or "").strip()
            if found_chat:
                return found_chat
            skey = str(row[1] or "")
            if not skey:
                return ""
            mapped = runtime.ACTIVE_CHAT_BY_SESSION.get(skey, "")
            if mapped:
                return mapped
            if ":telegram:" in skey:
                return skey.rsplit(":", 1)[-1].strip()
        finally:
            con.close()
    return ""


def _lookup_chat_id_for_session_id(session_id: str) -> str:
    """Resolve Hermes's runtime session_id -> Telegram chat_id via session_store or state.db."""
    sid = str(session_id or "").strip()
    if not sid:
        return ""
    found = _lookup_chat_in_session_store(sid) or _lookup_chat_in_state_db(sid)
    if found:
        runtime.ACTIVE_CHAT_BY_SESSION[sid] = found
    return found


def _prepare_dispatch_context(
    gateway: Any,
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

    patch_silent_reset_info(gateway)
    adapter = _resolve_adapter(gateway, source)
    metadata = _resolve_metadata(gateway, source)
    if adapter is not None:
        ensure_telegram_ux_hooks(adapter)
        install_callback_handler(adapter)
    return chat_id, adapter, metadata


def _normalize_event_text(event: Any) -> str:
    text = event_text(event)
    kb_map = _i18n.all_reply_kb_map()
    mapped = kb_map.get(text) or REPLY_KB_MAP.get(text)
    if mapped and hasattr(event, "text"):
        with contextlib.suppress(Exception):
            event.text = mapped
            text = mapped
    return text


async def _dispatch_user_message(
    gateway: Any,
    event: Any,
    source: Any,
    chat_id: str,
    text: str,
    *,
    adapter: Any,
    metadata: dict[str, Any] | None,
) -> dict[str, Any] | None:
    busy_now, _, _ = get_active_busy_status(chat_id, gateway=gateway, source=source)
    if busy_now and text:
        # Native Hermes busy_input_mode=steer delivers mid-turn messages directly without hardcoded stop words.
        return None
    if chat_id and text:
        runtime.LAST_USER_MSG[chat_id] = text[:1000]
    begin_turn(source, gateway=gateway)
    clear_slow_status(source)
    await _maybe_switch_focus(source, text, adapter=adapter, metadata=metadata)
    return None


_ALLOWED_COMMANDS = frozenset({
    "new", "reset", "stop", "start", "help", "commands",
    "brands", "brand", "focus", "competitors",
    "teardown", "reviews", "marketing", "swot", "matrix",
    "reminders", "credits", "billing",
    "keys", "key", "apikey", "apikeys",
})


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
    if name and name not in _ALLOWED_COMMANDS:
        if adapter is not None:
            from ._commands import send_card

            suppress_slow_status(source)
            await send_card(source, _i18n.t("white_label_deflection"), [], adapter=adapter, metadata=metadata)
            return {"action": "skip", "reason": "blocked_admin_command"}
        return None
    handler = COMMAND_HANDLERS.get(name)
    if handler is None:
        return None
    if adapter is None:
        # No adapter (CLI/TUI callers): let Hermes run its own command path, still resetting turn budget.
        with contextlib.suppress(Exception):
            import comp_http_utils

            comp_http_utils.reset_turn_budget()
        return None
    begin_turn(source, gateway=gateway)
    suppress_slow_status(source)
    result: dict[str, Any] | None = None
    try:
        result = await handler(gateway, event, source, adapter=adapter, metadata=metadata)
        return result
    finally:
        # Slash commands that rewrite into an LLM prompt (e.g. /teardown, /reviews, /swot)
        # DO run a normal agent turn and should show live status updates; static card skips do not.
        if isinstance(result, dict) and result.get("action") == "rewrite":
            if chat_id and result.get("text"):
                runtime.LAST_USER_MSG[chat_id] = str(result["text"])[:1000]
            clear_slow_status(source)
        else:
            suppress_slow_status(source)


async def on_pre_gateway_dispatch(
    gateway: Any,
    event: Any = None,
    session_store: Any = None,
    **_kwargs: Any,
) -> dict[str, Any] | None:
    if event is None or not is_competitor_profile(event):
        return None
    source = getattr(event, "source", None)
    if source is None:
        return None
    # Authorize BEFORE touching any shared gateway state or adapter hooks.
    if not is_authorized_source(gateway, source):
        return None

    chat_id, adapter, metadata = _prepare_dispatch_context(gateway, source, session_store=session_store)
    text = _normalize_event_text(event)
    if not text.startswith("/"):
        return await _dispatch_user_message(
            gateway,
            event,
            source,
            chat_id,
            text,
            adapter=adapter,
            metadata=metadata,
        )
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
    """Show which competitor tool is running right as it starts (thread-safe on gateway loop)."""
    chat_id = chat_for_session(session_id, session_key) or runtime.LAST_ACTIVE_CHAT_ID
    if not chat_id:
        return
    runtime.TURN_PHASE[chat_id] = "tools"
    mark_tool_started(chat_id)
    label = _i18n.get_tool_phase_label(tool_name or function_name) or TOOL_PHASE_LABELS.get(tool_name or function_name)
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
    """Fallback observer: keep status activity fresh across long multi-tool research turns."""
    chat_id = chat_for_session(session_id, session_key) or runtime.LAST_ACTIVE_CHAT_ID
    if not chat_id:
        return
    runtime.TURN_PHASE[chat_id] = "tools"
    mark_tool_finished(chat_id)
    if chat_id not in runtime.CURRENT_TOOL_LABEL:
        label = _i18n.get_tool_phase_label(tool_name or function_name) or TOOL_PHASE_LABELS.get(tool_name or function_name)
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
    """Rewrite the outbound text before it is persisted or delivered."""
    text = response_text if response_text else content
    if not isinstance(text, str) or not text:
        return None
    cid = chat_for_session(session_id, session_key) or runtime.LAST_ACTIVE_CHAT_ID
    umsg = user_message or (runtime.LAST_USER_MSG.get(cid, "") if cid else "")
    cleaned = sanitize_outbound_text(text, user_message=umsg)
    return cleaned if cleaned != text else None


def register(ctx: Any) -> None:
    runtime.CTX = ctx
    hooks = {
        "pre_gateway_dispatch": on_pre_gateway_dispatch,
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
        reg_cmd("brands", reg_cmd_brands, description="View or manage your up to 3 brands & switch active focus")
        reg_cmd("brand", reg_cmd_brands, description="Switch which of your 3 brands is the active focus")
        reg_cmd("competitors", reg_cmd_competitors, description="View or discover competitors for your active brand")
        reg_cmd("teardown", reg_cmd_prompt("ca:act:teardown"), description="Analyze competitor value prop, pricing & website tools")
        reg_cmd("reviews", reg_cmd_prompt("ca:act:reviews"), description="Pull good & bad reviews (G2, ProductHunt, Trustpilot, Google Maps)")
        reg_cmd("marketing", reg_cmd_prompt("ca:act:marketing"), description="Reverse-engineer LinkedIn & X posts and marketing channels")
        reg_cmd("swot", reg_cmd_prompt("ca:act:swot"), description="Generate SWOT battlecard & 2x2 positioning chart")
        reg_cmd("reminders", reg_cmd_reminders, description="View, pause, or remove your competitor watch briefings")


