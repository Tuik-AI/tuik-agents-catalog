"""Immediate live Slack status indicator and tool-phase progress updates for Lead Sourcing Agent."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import importlib
import importlib.util
import logging
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any

logger = logging.getLogger("lead_sourcing_guard.status")


def _load_i18n() -> Any:
    if __package__:
        with contextlib.suppress(Exception):
            return importlib.import_module("._i18n", package=__package__)
    tag = hashlib.sha256(str(Path(__file__).resolve().parent).encode("utf-8")).hexdigest()[:12]
    mod_name = f"ls_guard_{tag}_i18n"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, Path(__file__).with_name("_i18n.py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load sibling module _i18n")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_i18n = _load_i18n()

TOOL_PHASE_LABELS: dict[str, str] = {
    "ls_icp_manage": "🎯 Checking your ICP profiles…",
    "ls_people_search": "🔍 Searching matching B2B buyers…",
    "ls_social_search": "📡 Searching X & LinkedIn posts…",
    "ls_company_search": "🏢 Finding matching companies…",
    "ls_company_enrich": "🏢 Enriching company details…",
    "ls_company_signals": "📊 Checking hiring, tech, and funding signals…",
    "ls_enrich_contacts": "📧 Verifying work emails and contacts…",
    "ls_active_list_manage": "📋 Loading your active lead list…",
    "ls_export_csv": "📄 Preparing CSV export…",
    "ls_integrations_status": "🔌 Checking connected CRM, email, and social apps…",
    "ls_connect_integration": "🔗 Generating 1-click sign-in link…",
    "ls_crm_read": "🤝 Reading CRM deals and contacts…",
    "ls_crm_push_leads": "🤝 Syncing leads to your CRM…",
    "ls_sheets_export": "📊 Writing leads to Google Sheets…",
    "ls_docs_create": "📄 Creating brief in Google Docs…",
    "ls_email_outreach": "📧 Drafting or sending outreach email…",
    "ls_social_outreach": "📣 Running social outreach action…",
    "web_search": "🔍 Researching market context…",
    "web_extract": "🌐 Reading company website…",
    "vision_analyze": "🖼️ Reviewing uploaded screenshot…",
    "delegate_task": "📝 Summarizing research results…",
    "cronjob_manage": "⏰ Updating scheduled reminders…",
    "cronjob": "⏰ Updating scheduled reminders…",
    "schedule_cronjob": "⏰ Setting up reminder…",
    "remove_cronjob": "⏰ Removing reminder…",
}

_ACTIVE_TASKS: dict[str, asyncio.Task[Any]] = {}
_ACTIVE_FALLBACK_MSG: dict[str, tuple[Any, Any, str, str, str]] = {}
_DELEGATION_PENDING: set[str] = set()
_DELEGATION_STEPS: tuple[str, ...] = (
    "📝 Summarizing research results…",
    "📊 Organizing leads & key signals…",
    "📋 Preparing your final list…",
)
_CURRENT_PHASE: dict[str, str] = {}
_PHASE_HISTORY: dict[str, list[dict[str, str]]] = {}
_TURN_GEN: dict[str, int] = {}
_TURN_STARTED_AT: dict[str, float] = {}
_LAST_ACTIVITY_AT: dict[str, float] = {}
_IN_FLIGHT_TOOLS: dict[str, int] = {}
_SESSION_TO_KEY: dict[str, str] = {}
_LAST_ACTIVE_KEY: str = ""
_FALLBACK_DELAY_S = 0.5
_IDLE_TIMEOUT_S = 180.0
_TOOL_STALL_TIMEOUT_S = 600.0
_MAX_TOTAL_STATUS_S = 1800.0
_HEARTBEAT_REFRESH_S = 25.0
_TG_TYPING_INTERVAL_S = 4.5


def format_elapsed(seconds: float) -> str:
    sec = max(0, int(seconds))
    if sec < 60:
        return f"{max(1, sec)}s"
    if sec < 3600:
        mins, rem = divmod(sec, 60)
        return f"{mins}m" if rem < 15 else f"{mins}m {rem}s"
    hrs, rem = divmod(sec, 3600)
    return f"{hrs}h {rem // 60}m"


def _format_heartbeat_text(base_phase: str, elapsed_s: float) -> str:
    default_stem = _i18n.t("status_working_stem")
    stem = (base_phase or default_stem).rstrip(".… ").strip() or default_stem
    if elapsed_s < 60.0:
        return _i18n.t("status_hb_short", stem=stem)
    return _i18n.t("status_hb_long", stem=stem, elapsed=format_elapsed(elapsed_s))


def status_key(chat_id: str, thread_ts: str | None = None) -> str:
    return f"{chat_id}:{thread_ts or ''}"


def bind_session(session_id: str, chat_id: str, thread_ts: str | None = None) -> str:
    global _LAST_ACTIVE_KEY
    key = status_key(chat_id, thread_ts)
    if session_id:
        _SESSION_TO_KEY[str(session_id)] = key
    _LAST_ACTIVE_KEY = key
    return key


def key_for_session(session_id: str = "") -> str:
    if session_id and str(session_id) in _SESSION_TO_KEY:
        return _SESSION_TO_KEY[str(session_id)]
    return _LAST_ACTIVE_KEY


async def _set_slack_thread_status(
    adapter: Any,
    chat_id: str,
    thread_ts: str | None,
    status_text: str,
    team_id: str = "",
) -> bool:
    if not adapter or not chat_id or not thread_ts:
        return False
    get_client = getattr(adapter, "_get_client", None)
    if not callable(get_client):
        return False
    try:
        client = get_client(chat_id, team_id=team_id or None)
        setter = (
            getattr(client, "agents_sessions_setStatus", None)
            or getattr(client, "assistant_threads_setStatus", None)
        )
        if not callable(setter):
            return False
        await setter(channel_id=chat_id, thread_ts=str(thread_ts), status=status_text)
        return True
    except Exception:
        return False


async def _push_native_task_card(
    adapter: Any,
    chat_id: str,
    thread_ts: str | None,
    metadata: dict[str, Any] | None,
    tasks: list[dict[str, str]],
) -> bool:
    if not adapter or not tasks:
        return False
    enabled_fn = getattr(adapter, "native_task_cards_enabled", None)
    supported_fn = getattr(adapter, "native_task_card_destination_supported", None)
    send_fn = getattr(adapter, "send_native_task_card_progress", None)
    if not (callable(enabled_fn) and callable(supported_fn) and callable(send_fn)):
        return False
    try:
        if not enabled_fn() or not supported_fn(chat_id, thread_ts, metadata):
            return False
        await send_fn(
            chat_id,
            tasks,
            title=_i18n.t("status_task_card_title"),
            reply_to=thread_ts,
            metadata=metadata,
        )
        return True
    except Exception:
        return False


def _resolve_client(adapter: Any, client: Any, chat_id: str, team_id: str) -> Any:
    if client is not None:
        return client
    get_client = getattr(adapter, "_get_client", None) if adapter is not None else None
    if callable(get_client):
        try:
            return get_client(chat_id, team_id=team_id or None)
        except Exception:
            return None
    return None


def _resolve_telegram_bot(adapter: Any) -> Any:
    if adapter is None:
        return None
    return getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)


def _has_leading_emoji(text: str) -> bool:
    return bool(text) and unicodedata.category(text[0]) == "So"


async def _post_or_update_fallback_msg(
    adapter: Any,
    key: str,
    chat_id: str,
    thread_ts: str | None,
    team_id: str,
    text: str,
    client: Any = None,
) -> None:
    cli = _resolve_client(adapter, client, chat_id, team_id)
    rendered = text if _has_leading_emoji(text) else f"⏳ {text}"
    existing = _ACTIVE_FALLBACK_MSG.get(key)
    if cli is None:
        tg_bot = _resolve_telegram_bot(adapter)
        if tg_bot is None or not hasattr(tg_bot, "send_message"):
            return
        target_chat: Any = int(chat_id) if str(chat_id).lstrip("-").isdigit() else chat_id
        if existing:
            _ad, _old_bot, _cid, ts, _tid = existing
            with contextlib.suppress(Exception):
                await tg_bot.edit_message_text(chat_id=target_chat, message_id=int(ts), text=rendered)
            return
        try:
            msg = await tg_bot.send_message(chat_id=target_chat, text=rendered)
            mid = getattr(msg, "message_id", None)
            if mid:
                _ACTIVE_FALLBACK_MSG[key] = (adapter, tg_bot, chat_id, str(mid), "telegram")
        except Exception as exc:
            logger.debug("Telegram fallback status post failed: %s", exc)
        return

    if existing:
        _ad, _old_cli, _cid, ts, _tid = existing
        with contextlib.suppress(Exception):
            await cli.chat_update(channel=chat_id, ts=ts, text=rendered)
        return

    kwargs: dict[str, Any] = {"channel": chat_id, "text": rendered}
    if thread_ts:
        kwargs["thread_ts"] = str(thread_ts)
    try:
        resp = await cli.chat_postMessage(**kwargs)
        ts = str((resp or {}).get("ts") or "")
        if ts:
            _ACTIVE_FALLBACK_MSG[key] = (adapter, cli, chat_id, ts, team_id)
    except Exception as exc:
        logger.debug("Slack fallback status post failed: %s", exc)


def _advance_phase_history(key: str, current: str) -> list[dict[str, str]]:
    hist = _PHASE_HISTORY.get(key) or []
    for item in hist:
        if item["status"] == "in_progress":
            item["status"] = "complete"
    hist.append({"id": f"step_{len(hist)}", "title": current, "status": "in_progress"})
    _PHASE_HISTORY[key] = hist[-6:]
    return _PHASE_HISTORY[key]


async def _dispatch_phase_update(
    adapter: Any,
    key: str,
    chat_id: str,
    thread_ts: str | None,
    metadata: dict[str, Any] | None,
    team_id: str,
    current: str,
    *,
    native_status_ok: bool,
    native_card_ok: bool,
    fallback_posted: bool,
    client: Any = None,
) -> None:
    history = _advance_phase_history(key, current)
    if native_status_ok:
        await _set_slack_thread_status(adapter, chat_id, thread_ts, current, team_id)
    if native_card_ok:
        await _push_native_task_card(adapter, chat_id, thread_ts, metadata, history)
    elif fallback_posted:
        await _post_or_update_fallback_msg(adapter, key, chat_id, thread_ts, team_id, current, client=client)


async def _maybe_refresh_fallback_or_heartbeat(
    adapter: Any,
    key: str,
    chat_id: str,
    thread_ts: str | None,
    team_id: str,
    current: str,
    *,
    now: float,
    elapsed: float,
    last_heartbeat_at: float,
    native_status_ok: bool,
    native_card_ok: bool,
    fallback_posted: bool,
    client: Any = None,
) -> tuple[bool, float]:
    if not native_card_ok and not fallback_posted and elapsed >= _FALLBACK_DELAY_S:
        await _post_or_update_fallback_msg(
            adapter, key, chat_id, thread_ts, team_id, current, client=client
        )
        return True, now
    if elapsed >= _HEARTBEAT_REFRESH_S and (now - last_heartbeat_at) >= _HEARTBEAT_REFRESH_S:
        hb_text = _format_heartbeat_text(current, elapsed)
        if native_status_ok:
            await _set_slack_thread_status(adapter, chat_id, thread_ts, hb_text, team_id)
        if fallback_posted and not native_card_ok:
            await _post_or_update_fallback_msg(
                adapter, key, chat_id, thread_ts, team_id, hb_text, client=client
            )
        return fallback_posted, now
    return fallback_posted, last_heartbeat_at


async def _maybe_send_tg_typing(
    tg_bot: Any,
    target_chat: Any,
    now: float,
    last_typing_at: float,
) -> float:
    if tg_bot is None or (now - last_typing_at) < _TG_TYPING_INTERVAL_S:
        return last_typing_at
    send_action = getattr(tg_bot, "send_chat_action", None)
    if callable(send_action):
        with contextlib.suppress(Exception):
            await send_action(chat_id=target_chat, action="typing")
    return now


def _is_status_timed_out(elapsed: float, idle_s: float, in_flight: int) -> bool:
    return (
        elapsed > _MAX_TOTAL_STATUS_S
        or (in_flight <= 0 and idle_s > _IDLE_TIMEOUT_S)
        or (in_flight > 0 and idle_s > _TOOL_STALL_TIMEOUT_S)
    )


async def _cleanup_timed_out_status(
    adapter: Any,
    key: str,
    chat_id: str,
    thread_ts: str | None,
    team_id: str,
    native_status_ok: bool,
) -> None:
    fb = _ACTIVE_FALLBACK_MSG.pop(key, None)
    if fb:
        await _delete_fallback_msg(fb)
    if native_status_ok and thread_ts:
        await _set_slack_thread_status(adapter, chat_id, thread_ts, "", team_id)
    _TURN_STARTED_AT.pop(key, None)
    _LAST_ACTIVITY_AT.pop(key, None)
    _IN_FLIGHT_TOOLS.pop(key, None)


async def _run_status_lifecycle(
    adapter: Any,
    key: str,
    chat_id: str,
    thread_ts: str | None,
    metadata: dict[str, Any] | None,
    team_id: str,
    gen: int,
    *,
    client: Any = None,
    immediate_visible: bool = False,
) -> None:
    try:
        initial = _CURRENT_PHASE.get(key) or _i18n.t("status_thinking")
        _PHASE_HISTORY[key] = [{"id": "step_0", "title": initial, "status": "in_progress"}]

        native_status_ok = await _set_slack_thread_status(adapter, chat_id, thread_ts, initial, team_id)
        native_card_ok = await _push_native_task_card(adapter, chat_id, thread_ts, metadata, _PHASE_HISTORY[key])

        fallback_posted = key in _ACTIVE_FALLBACK_MSG
        if immediate_visible and not native_card_ok and not fallback_posted:
            fallback_posted = True
            await _post_or_update_fallback_msg(
                adapter, key, chat_id, thread_ts, team_id, initial, client=client
            )

        last_sent = initial
        started = _TURN_STARTED_AT.get(key) or time.monotonic()
        _TURN_STARTED_AT[key] = started
        _LAST_ACTIVITY_AT.setdefault(key, started)
        _IN_FLIGHT_TOOLS.setdefault(key, 0)
        last_heartbeat_at = started
        last_typing_at = 0.0
        cli = _resolve_client(adapter, client, chat_id, team_id)
        tg_bot = None if cli is not None else _resolve_telegram_bot(adapter)
        target_chat: Any = int(chat_id) if str(chat_id).lstrip("-").isdigit() else chat_id

        while _TURN_GEN.get(key) == gen:
            await asyncio.sleep(0.6)
            if _TURN_GEN.get(key) != gen:
                return
            now = time.monotonic()
            current = _CURRENT_PHASE.get(key) or initial
            elapsed = now - started
            idle_s = now - _LAST_ACTIVITY_AT.get(key, started)
            in_flight = _IN_FLIGHT_TOOLS.get(key, 0)

            if current != last_sent:
                last_sent = current
                last_heartbeat_at = now
                await _dispatch_phase_update(
                    adapter, key, chat_id, thread_ts, metadata, team_id, current,
                    native_status_ok=native_status_ok,
                    native_card_ok=native_card_ok,
                    fallback_posted=fallback_posted,
                    client=client,
                )

            fallback_posted, last_heartbeat_at = await _maybe_refresh_fallback_or_heartbeat(
                adapter, key, chat_id, thread_ts, team_id, current,
                now=now, elapsed=elapsed, last_heartbeat_at=last_heartbeat_at,
                native_status_ok=native_status_ok, native_card_ok=native_card_ok,
                fallback_posted=fallback_posted, client=client,
            )
            last_typing_at = await _maybe_send_tg_typing(tg_bot, target_chat, now, last_typing_at)

            if _is_status_timed_out(elapsed, idle_s, in_flight):
                await _cleanup_timed_out_status(adapter, key, chat_id, thread_ts, team_id, native_status_ok)
                return
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.debug("Slack live status stopped (%s): %s", key, exc)


def start_live_status(
    adapter: Any,
    chat_id: str,
    *,
    thread_ts: str | None = None,
    metadata: dict[str, Any] | None = None,
    team_id: str = "",
    session_id: str = "",
    initial_label: str | None = None,
    client: Any = None,
    immediate_visible: bool = False,
) -> None:
    if (not adapter and not client) or not chat_id:
        return
    resolved_label = initial_label or _i18n.t("status_checking")
    key = bind_session(session_id, chat_id, thread_ts)
    prev = _ACTIVE_TASKS.pop(key, None)
    if prev and not prev.done():
        prev.cancel()
    gen = _TURN_GEN.get(key, 0) + 1
    _TURN_GEN[key] = gen
    now = time.monotonic()
    _TURN_STARTED_AT[key] = now
    _LAST_ACTIVITY_AT[key] = now
    _IN_FLIGHT_TOOLS[key] = 0
    _CURRENT_PHASE[key] = resolved_label
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    task = loop.create_task(
        _run_status_lifecycle(
            adapter,
            key,
            chat_id,
            thread_ts,
            metadata,
            team_id,
            gen,
            client=client,
            immediate_visible=immediate_visible,
        )
    )
    _ACTIVE_TASKS[key] = task
    task.add_done_callback(lambda t: _ACTIVE_TASKS.pop(key, None) if _ACTIVE_TASKS.get(key) is t else None)


async def start_live_status_immediate(
    adapter: Any,
    chat_id: str,
    *,
    thread_ts: str | None = None,
    metadata: dict[str, Any] | None = None,
    team_id: str = "",
    session_id: str = "",
    initial_label: str | None = None,
    client: Any = None,
) -> None:
    if (not adapter and not client) or not chat_id:
        return
    resolved_label = initial_label or _i18n.t("status_working")
    key = bind_session(session_id, chat_id, thread_ts)
    prev = _ACTIVE_TASKS.pop(key, None)
    if prev and not prev.done():
        prev.cancel()
    gen = _TURN_GEN.get(key, 0) + 1
    _TURN_GEN[key] = gen
    now = time.monotonic()
    _TURN_STARTED_AT[key] = now
    _LAST_ACTIVITY_AT[key] = now
    _IN_FLIGHT_TOOLS[key] = 0
    _CURRENT_PHASE[key] = resolved_label
    await _post_or_update_fallback_msg(
        adapter, key, chat_id, thread_ts, team_id, resolved_label, client=client
    )
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    task = loop.create_task(
        _run_status_lifecycle(
            adapter,
            key,
            chat_id,
            thread_ts,
            metadata,
            team_id,
            gen,
            client=client,
            immediate_visible=True,
        )
    )
    _ACTIVE_TASKS[key] = task
    task.add_done_callback(lambda t: _ACTIVE_TASKS.pop(key, None) if _ACTIVE_TASKS.get(key) is t else None)


def update_tool_phase(tool_name: str, *, session_id: str = "", chat_id: str = "", thread_ts: str | None = None) -> None:
    key = status_key(chat_id, thread_ts) if chat_id else key_for_session(session_id)
    if not key:
        return
    now = time.monotonic()
    _LAST_ACTIVITY_AT[key] = now
    _TURN_STARTED_AT.setdefault(key, now)
    _IN_FLIGHT_TOOLS[key] = _IN_FLIGHT_TOOLS.get(key, 0) + 1
    label = _i18n.tool_phase_label(tool_name) or TOOL_PHASE_LABELS.get(tool_name)
    if label:
        _CURRENT_PHASE[key] = label


def mark_tool_finished(*, session_id: str = "", chat_id: str = "", thread_ts: str | None = None) -> None:
    key = status_key(chat_id, thread_ts) if chat_id else key_for_session(session_id)
    if not key:
        return
    _LAST_ACTIVITY_AT[key] = time.monotonic()
    _IN_FLIGHT_TOOLS[key] = max(0, _IN_FLIGHT_TOOLS.get(key, 0) - 1)


def is_gateway_chat_busy(
    gateway: Any,
    source: Any,
    chat_id: str,
    *,
    scope_thread_id: str | None = None,
) -> bool:
    if gateway is None or not chat_id:
        return False
    running = getattr(gateway, "_running_agents", None)
    if not isinstance(running, dict) or not running:
        return False
    prof = str(getattr(source, "profile", "") or "")
    plat = str(getattr(getattr(source, "platform", None), "value", getattr(source, "platform", "")) or "").lower()
    chat_token = f":{chat_id}"
    for skey in list(running.keys()):
        s = str(skey or "")
        if prof and f":{prof}:" not in s:
            continue
        if plat and f":{plat}:" not in s:
            continue
        if not (s.endswith(chat_token) or f"{chat_token}:" in s):
            continue
        if scope_thread_id and not (s.endswith(f":{scope_thread_id}") or f":{scope_thread_id}:" in s):
            continue
        return True
    return False


def get_active_busy_status(
    chat_id: str,
    thread_ts: str | None = None,
    *,
    scope_thread_id: str | None = None,
    gateway: Any = None,
    source: Any = None,
) -> tuple[bool, str, float]:
    if not chat_id:
        return False, "", 0.0
    candidates: list[str] = []
    if scope_thread_id:
        candidates.append(status_key(chat_id, scope_thread_id))
        if thread_ts and str(thread_ts) != str(scope_thread_id):
            candidates.append(status_key(chat_id, thread_ts))
    else:
        candidates.append(status_key(chat_id, thread_ts))
        candidates.append(status_key(chat_id, None))
        if not str(chat_id).startswith(("C", "G")):
            prefix = f"{chat_id}:"
            for store in (_ACTIVE_TASKS, _ACTIVE_FALLBACK_MSG):
                candidates.extend(k for k in list(store.keys()) if k.startswith(prefix))
            candidates.extend(k for k in list(_DELEGATION_PENDING) if k.startswith(prefix))
    now = time.monotonic()
    for key in dict.fromkeys(candidates):
        task = _ACTIVE_TASKS.get(key)
        is_live = (task is not None and not task.done()) or (key in _ACTIVE_FALLBACK_MSG) or (key in _DELEGATION_PENDING)
        if is_live:
            phase = _CURRENT_PHASE.get(key) or _i18n.t("status_working")
            started = _TURN_STARTED_AT.get(key, now)
            return True, phase, max(0.0, now - started)
    if is_gateway_chat_busy(gateway, source, chat_id, scope_thread_id=scope_thread_id):
        fallback_key = status_key(chat_id, scope_thread_id or thread_ts)
        phase = _CURRENT_PHASE.get(fallback_key) or _i18n.t("status_working")
        started = _TURN_STARTED_AT.get(fallback_key, now)
        return True, phase, max(0.0, now - started)
    return False, "", 0.0


async def send_non_disruptive_notice(
    adapter: Any,
    chat_id: str,
    text: str,
    *,
    thread_ts: str | None = None,
    scope_thread_id: str | None = None,
    team_id: str = "",
    client: Any = None,
) -> bool:
    """Post a short status or queue notice directly via Slack/Telegram APIs without stopping the active ⏳ loader."""
    if (not adapter and not client) or not chat_id or not text:
        return False
    cli = _resolve_client(adapter, client, chat_id, team_id)
    if cli is not None:
        kwargs: dict[str, Any] = {"channel": chat_id, "text": text}
        reply_thread = scope_thread_id or thread_ts
        if reply_thread:
            kwargs["thread_ts"] = str(reply_thread)
        try:
            await cli.chat_postMessage(**kwargs)
            return True
        except Exception as exc:
            logger.debug("Non-disruptive Slack notice failed: %s", exc)
            return False
    tg_bot = _resolve_telegram_bot(adapter)
    if tg_bot is not None and hasattr(tg_bot, "send_message"):
        target_chat: Any = int(chat_id) if str(chat_id).lstrip("-").isdigit() else chat_id
        tg_kwargs: dict[str, Any] = {"chat_id": target_chat, "text": text}
        if scope_thread_id and str(scope_thread_id).isdigit():
            tg_kwargs["message_thread_id"] = int(scope_thread_id)
        try:
            await tg_bot.send_message(**tg_kwargs)
            return True
        except Exception as exc:
            logger.debug("Non-disruptive Telegram notice failed: %s", exc)
            return False
    return False


def mark_delegation_pending(
    *, session_id: str = "", chat_id: str = "", thread_ts: str | None = None
) -> None:
    key = status_key(chat_id, thread_ts) if chat_id else key_for_session(session_id)
    if key:
        _DELEGATION_PENDING.add(key)
        _CURRENT_PHASE[key] = _i18n.tool_phase_label("delegate_task") or TOOL_PHASE_LABELS["delegate_task"]


def consume_delegation_pending(chat_id: str, thread_ts: str | None = None) -> bool:
    candidates = [status_key(chat_id, thread_ts)]
    if thread_ts:
        candidates.append(status_key(chat_id, None))
    elif chat_id:
        prefix = f"{chat_id}:"
        candidates.extend(k for k in list(_DELEGATION_PENDING) if k.startswith(prefix))
    for k in candidates:
        if k in _DELEGATION_PENDING:
            _DELEGATION_PENDING.discard(k)
            return True
    return False


async def _delegation_loading_loop(
    adapter: Any,
    key: str,
    chat_id: str,
    thread_ts: str | None,
    metadata: dict[str, Any] | None,
    team_id: str,
    gen: int,
    *,
    tick_s: float = 4.5,
    max_ticks: int = 200,
) -> None:
    """Keep Slack status / Telegram typing + visible loading message alive while a subagent runs."""
    cli = _resolve_client(adapter, None, chat_id, team_id)
    tg_bot = None if cli is not None else _resolve_telegram_bot(adapter)
    target_chat: Any = int(chat_id) if str(chat_id).lstrip("-").isdigit() else chat_id
    started = _TURN_STARTED_AT.get(key) or time.monotonic()
    _TURN_STARTED_AT[key] = started
    steps = _i18n.delegation_steps()
    try:
        native_status_ok = (
            await _set_slack_thread_status(adapter, chat_id, thread_ts, steps[0], team_id)
            if cli is not None
            else False
        )
        step_idx = 0
        for tick in range(max_ticks):
            if _TURN_GEN.get(key) != gen:
                return
            if tg_bot is not None:
                send_action = getattr(tg_bot, "send_chat_action", None)
                if callable(send_action):
                    with contextlib.suppress(Exception):
                        await send_action(chat_id=target_chat, action="typing")
            await asyncio.sleep(tick_s)
            if _TURN_GEN.get(key) != gen:
                return
            if tick % 3 == 2:
                step = steps[step_idx % len(steps)]
                step_idx += 1
                elapsed = time.monotonic() - started
                rendered = _format_heartbeat_text(step, elapsed) if elapsed >= _HEARTBEAT_REFRESH_S else step
                if native_status_ok:
                    await _set_slack_thread_status(adapter, chat_id, thread_ts, rendered, team_id)
                await _post_or_update_fallback_msg(adapter, key, chat_id, thread_ts, team_id, rendered)
        if _TURN_GEN.get(key) == gen:
            fb = _ACTIVE_FALLBACK_MSG.pop(key, None)
            if fb:
                await _delete_fallback_msg(fb)
            if native_status_ok and thread_ts:
                await _set_slack_thread_status(adapter, chat_id, thread_ts, "", team_id)
            _TURN_STARTED_AT.pop(key, None)
            _LAST_ACTIVITY_AT.pop(key, None)
            _IN_FLIGHT_TOOLS.pop(key, None)
    except asyncio.CancelledError:
        return
    except Exception as exc:
        logger.debug("Delegation loading stopped (%s): %s", key, exc)


def keep_delegation_loading(
    adapter: Any,
    chat_id: str,
    *,
    thread_ts: str | None = None,
    metadata: dict[str, Any] | None = None,
    team_id: str = "",
    dispatch_msg_ts: str = "",
) -> None:
    """Adopt the short dispatch reply as the live loading message on Slack or Telegram while a subagent runs."""
    if not adapter or not chat_id:
        return
    key = status_key(chat_id, thread_ts)
    prev = _ACTIVE_TASKS.pop(key, None)
    if prev and not prev.done():
        prev.cancel()
    gen = _TURN_GEN.get(key, 0) + 1
    _TURN_GEN[key] = gen
    now = time.monotonic()
    _TURN_STARTED_AT[key] = now
    _LAST_ACTIVITY_AT[key] = now
    _IN_FLIGHT_TOOLS[key] = 0
    _CURRENT_PHASE[key] = _i18n.delegation_steps()[0]
    if dispatch_msg_ts:
        cli = _resolve_client(adapter, None, chat_id, team_id)
        if cli is not None:
            _ACTIVE_FALLBACK_MSG[key] = (adapter, cli, chat_id, str(dispatch_msg_ts), team_id)
        else:
            tg_bot = _resolve_telegram_bot(adapter)
            if tg_bot is not None:
                _ACTIVE_FALLBACK_MSG[key] = (adapter, tg_bot, chat_id, str(dispatch_msg_ts), "telegram")
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    task = loop.create_task(
        _delegation_loading_loop(adapter, key, chat_id, thread_ts, metadata, team_id, gen)
    )
    _ACTIVE_TASKS[key] = task
    task.add_done_callback(lambda t: _ACTIVE_TASKS.pop(key, None) if _ACTIVE_TASKS.get(key) is t else None)


def _collect_status_keys(chat_id: str, thread_ts: str | None) -> list[str]:
    keys = [status_key(chat_id, thread_ts)]
    if thread_ts:
        keys.append(status_key(chat_id, None))
    elif chat_id:
        prefix = f"{chat_id}:"
        keys.extend(k for k in list(_ACTIVE_FALLBACK_MSG.keys()) if k.startswith(prefix))
        keys.extend(k for k in list(_ACTIVE_TASKS.keys()) if k.startswith(prefix))
        keys.extend(k for k in list(_DELEGATION_PENDING) if k.startswith(prefix))
    return list(dict.fromkeys(keys))


async def _delete_fallback_msg(fb: tuple[Any, Any, str, str, str]) -> None:
    fb_adapter, fb_client, fb_chat, fb_ts, fb_team = fb
    if fb_team == "telegram" or hasattr(fb_client, "delete_message"):
        tg_bot = fb_client if hasattr(fb_client, "delete_message") else _resolve_telegram_bot(fb_adapter)
        if tg_bot is not None:
            target_chat: Any = int(fb_chat) if str(fb_chat).lstrip("-").isdigit() else fb_chat
            with contextlib.suppress(Exception):
                await tg_bot.delete_message(chat_id=target_chat, message_id=int(fb_ts))
        return
    cli = _resolve_client(fb_adapter, fb_client, fb_chat, fb_team)
    if cli is not None:
        with contextlib.suppress(Exception):
            await cli.chat_delete(channel=fb_chat, ts=fb_ts)


async def stop_live_status(
    adapter: Any = None,
    chat_id: str = "",
    *,
    thread_ts: str | None = None,
    metadata: dict[str, Any] | None = None,
    team_id: str = "",
) -> None:
    for key in _collect_status_keys(chat_id, thread_ts):
        _DELEGATION_PENDING.discard(key)
        _TURN_GEN[key] = _TURN_GEN.get(key, 0) + 1
        _CURRENT_PHASE.pop(key, None)
        _PHASE_HISTORY.pop(key, None)
        _TURN_STARTED_AT.pop(key, None)
        _LAST_ACTIVITY_AT.pop(key, None)
        _IN_FLIGHT_TOOLS.pop(key, None)
        task = _ACTIVE_TASKS.pop(key, None)
        if task and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        fb = _ACTIVE_FALLBACK_MSG.pop(key, None)
        if fb:
            await _delete_fallback_msg(fb)

    if adapter and chat_id:
        stop_card = getattr(adapter, "stop_native_task_card_progress", None)
        if callable(stop_card):
            with contextlib.suppress(Exception):
                await stop_card(chat_id, reply_to=thread_ts, metadata=metadata)
        if thread_ts:
            await _set_slack_thread_status(adapter, chat_id, thread_ts, "", team_id)
