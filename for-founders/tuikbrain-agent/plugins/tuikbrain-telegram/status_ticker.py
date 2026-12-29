"""Slow-turn Telegram progress status message ticker with activity-aware persistence."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import importlib
import importlib.util
import logging
from pathlib import Path
import sys
import time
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
_i18n = _load_sibling("_i18n")
_state = _load_sibling("state")

SLOW_TURN_DELAY_S: float = _providers.SLOW_TURN_DELAY_S
_LOG = logging.getLogger("tuikbrain_telegram.status")

_PENDING_STATUS_TASKS: dict[str, asyncio.Task[Any]] = {}
_ACTIVE_STATUS_MSG: dict[str, tuple[Any, int]] = {}
_STATUS_GEN: dict[str, int] = {}
_SKIP_TYPING_UNTIL: dict[str, float] = {}
_STATUS_STARTED_AT: dict[str, float] = {}
_STATUS_LAST_ACTIVITY: dict[str, float] = {}
_IN_FLIGHT_TOOLS: dict[str, int] = {}
_CURRENT_PHASE: dict[str, str] = {}
_POLL_INTERVAL_S = 4.5
_STEP_INTERVAL_S = 8.0
_HEARTBEAT_REFRESH_S = 25.0
_IDLE_TIMEOUT_S = 180.0
_TOOL_STALL_TIMEOUT_S = 600.0
_MAX_TOTAL_STATUS_S = 1800.0

_FALLBACK_STEPS = (
    "⏳ Checking your brain…",
    "🔎 Pulling notes & recent context…",
    "✍️ Putting the answer together…",
)

_TOOL_PHASE_LABELS: dict[str, str] = {
    "brain_search": "🔎 Searching your saved notes…",
    "brain_remember": "🧠 Saving to your Second Brain…",
    "brain_capture_voice": "🎙️ Saving your voice note…",
    "brain_digest": "📋 Summarizing your Second Brain…",
    "brain_ingest": "🔄 Syncing your connected apps…",
    "brain_think": "💡 Connecting insights across your notes…",
    "brain_lookup_contact": "🕵️ Looking up contact details…",
    "brain_enrich": "✨ Enriching contact profile…",
    "brain_enrichment_candidates": "🔎 Checking contacts ready for research…",
    "brain_weekly_review": "📋 Building your weekly review…",
    "brain_dream": "🧩 Organizing & linking recent notes…",
    "brain_connections": "🔌 Checking your connected apps…",
    "brain_connect": "🔗 Preparing your app sign-in…",
    "brain_disconnect": "🔌 Updating your app connection…",
    "brain_rename_account": "🏷️ Updating account label…",
    "brain_loops": "✅ Checking your open follow-ups…",
    "brain_edit": "✏️ Updating your note…",
    "brain_append": "✏️ Adding to your note…",
    "brain_get": "📄 Opening your saved note…",
    "brain_list": "📚 Listing your saved notes…",
    "brain_graph": "🕸️ Tracing connections across your notes…",
    "brain_link": "🔗 Linking notes together…",
    "brain_customize": "🧩 Updating your categories…",
    "brain_undo": "↩️ Undoing your last change…",
    "brain_restore": "♻️ Restoring your note…",
    "brain_email_action": "📧 Preparing your email preview…",
    "brain_calendar_action": "📅 Preparing your calendar update…",
    "brain_crm_action": "🤝 Preparing your HubSpot update…",
    "brain_task_action": "✅ Preparing your ClickUp task update…",
    "brain_slack_action": "💬 Preparing your Slack message…",
    "brain_notion_action": "📝 Preparing your Notion update…",
    "brain_drive_action": "📁 Preparing your Google Drive update…",
    "web_search": "🌐 Searching the web…",
    "web_extract": "🌐 Reading webpage details…",
    "vision_analyze": "👁️ Reading your image…",
    "image_generate": "🎨 Creating your image…",
}


def format_elapsed(seconds: float) -> str:
    sec = max(0, int(seconds))
    if sec < 60:
        return f"{max(1, sec)}s"
    if sec < 3600:
        mins, rem = divmod(sec, 60)
        return f"{mins}m" if rem < 15 else f"{mins}m {rem}s"
    hrs, rem = divmod(sec, 3600)
    return f"{hrs}h {rem // 60}m"


def _format_heartbeat_text(base_phase: str, elapsed_s: float, *, lang: str | None = None) -> str:
    default_stem = _i18n.t("heartbeat_default_stem", lang=lang)
    stem = (base_phase or default_stem).rstrip(".… ").strip() or default_stem
    if elapsed_s < 60.0:
        return _i18n.t("heartbeat_short", lang=lang, stem=stem)
    return _i18n.t("heartbeat_long", lang=lang, stem=stem, elapsed=format_elapsed(elapsed_s))


def mark_tool_started(chat_id: str, tool_name: str = "") -> None:
    cid = str(chat_id or "")
    if not cid:
        return
    now = time.monotonic()
    _STATUS_LAST_ACTIVITY[cid] = now
    _STATUS_STARTED_AT.setdefault(cid, now)
    _IN_FLIGHT_TOOLS[cid] = _IN_FLIGHT_TOOLS.get(cid, 0) + 1
    clean = str(tool_name or "").removeprefix("mcp__tuikbrain__")
    label = _i18n.get_tool_phase_label(clean)
    if label:
        _CURRENT_PHASE[cid] = label


def mark_tool_finished(chat_id: str) -> None:
    cid = str(chat_id or "")
    if not cid:
        return
    _STATUS_LAST_ACTIVITY[cid] = time.monotonic()
    _IN_FLIGHT_TOOLS[cid] = max(0, _IN_FLIGHT_TOOLS.get(cid, 0) - 1)


def touch_activity(chat_id: str) -> None:
    cid = str(chat_id or "")
    if cid:
        _STATUS_LAST_ACTIVITY[cid] = time.monotonic()


def is_gateway_chat_busy(gateway: Any, source: Any, chat_id: str) -> bool:
    if gateway is None or not chat_id:
        return False
    running = getattr(gateway, "_running_agents", None)
    if not isinstance(running, dict) or not running:
        return False
    prof = str(getattr(source, "profile", "") or "")
    chat_token = f":{chat_id}"
    for skey in list(running.keys()):
        s = str(skey or "")
        if prof and f":{prof}:" not in s:
            continue
        if ":telegram:" in s and (s.endswith(chat_token) or f"{chat_token}:" in s):
            return True
    return False


def get_active_busy_status(chat_id: str, *, gateway: Any = None, source: Any = None) -> tuple[bool, str, float]:
    cid = str(chat_id or "")
    if not cid:
        return False, "", 0.0
    now = time.monotonic()
    task = _PENDING_STATUS_TASKS.get(cid)
    is_live = (
        (task is not None and not task.done())
        or (cid in _ACTIVE_STATUS_MSG)
        or is_gateway_chat_busy(gateway, source, cid)
    )
    if not is_live:
        return False, "", 0.0
    phase = _CURRENT_PHASE.get(cid) or _i18n.get_fallback_steps()[0]
    started = _STATUS_STARTED_AT.get(cid, now)
    return True, phase, max(0.0, now - started)


async def send_non_disruptive_notice(adapter: Any, chat_id: str, text: str) -> bool:
    bot = telegram_bot_for(adapter)
    if bot is None or not hasattr(bot, "send_message") or not chat_id or not text:
        return False
    target: Any = int(chat_id) if str(chat_id).lstrip("-").isdigit() else chat_id
    try:
        await bot.send_message(chat_id=target, text=text)
        return True
    except Exception:
        return False


def telegram_bot_for(adapter: Any) -> Any:
    if adapter is None:
        return None
    return (
        getattr(adapter, "_bot", None)
        or getattr(getattr(adapter, "_app", None), "bot", None)
        or getattr(getattr(adapter, "app", None), "bot", None)
    )


def suppress_slow_status(chat_id: str, seconds: float = 6.0) -> None:
    if not chat_id:
        return
    cid = str(chat_id)
    _SKIP_TYPING_UNTIL[cid] = time.monotonic() + seconds
    _STATUS_GEN[cid] = _STATUS_GEN.get(cid, 0) + 1


def _status_stale(chat_id: str, gen: int) -> bool:
    return _STATUS_GEN.get(chat_id) != gen or time.monotonic() < _SKIP_TYPING_UNTIL.get(chat_id, 0.0)


def _cleanup_status_message(chat_id: str, bot: Any, msg_id: int | None, gen: int) -> None:
    if not msg_id:
        return
    cur_active = _ACTIVE_STATUS_MSG.get(chat_id)
    if cur_active and cur_active[1] == msg_id:
        _ACTIVE_STATUS_MSG.pop(chat_id, None)
    if _STATUS_GEN.get(chat_id) != gen or cur_active is not None:
        with contextlib.suppress(Exception):
            _state.track_bg_task(asyncio.create_task(bot.delete_message(chat_id=int(chat_id), message_id=msg_id)))


def _is_ticker_timed_out(chat_id: str, started: float, now: float) -> bool:
    elapsed = now - started
    idle_s = now - _STATUS_LAST_ACTIVITY.get(chat_id, started)
    in_flight = _IN_FLIGHT_TOOLS.get(chat_id, 0)
    return (
        elapsed >= _MAX_TOTAL_STATUS_S
        or (in_flight <= 0 and idle_s >= _IDLE_TIMEOUT_S)
        or (in_flight > 0 and idle_s >= _TOOL_STALL_TIMEOUT_S)
    )


async def _send_typing_action(bot: Any, chat_id: str) -> None:
    send_action = getattr(bot, "send_chat_action", None)
    if callable(send_action):
        with contextlib.suppress(Exception):
            await send_action(chat_id=int(chat_id), action="typing")


def _next_ticker_text(
    chat_id: str,
    current_text: str,
    step_idx: int,
    started: float,
    now: float,
    last_edit_at: float,
    last_heartbeat_at: float,
) -> tuple[str, int, float, float]:
    steps = _i18n.get_fallback_steps()
    phase = _CURRENT_PHASE.get(chat_id)
    if phase and not current_text.startswith(phase.rstrip(".… ")):
        return phase, step_idx, now, now
    if step_idx < len(steps) and not phase and (now - last_edit_at) >= _STEP_INTERVAL_S:
        return steps[step_idx], step_idx + 1, now, now
    elapsed = now - started
    if elapsed >= _HEARTBEAT_REFRESH_S and (now - last_heartbeat_at) >= _HEARTBEAT_REFRESH_S:
        base = phase or steps[min(step_idx - 1, len(steps) - 1)]
        return _format_heartbeat_text(base, elapsed), step_idx, now, now
    return current_text, step_idx, last_edit_at, last_heartbeat_at


async def _send_initial_ticker_message(bot: Any, chat_id: str, gen: int) -> tuple[int | None, str] | None:
    initial_text = _CURRENT_PHASE.get(chat_id) or _i18n.get_fallback_steps()[0]
    sent = await bot.send_message(chat_id=int(chat_id), text=initial_text)
    msg_id = int(getattr(sent, "message_id", 0) or 0) or None
    if _status_stale(chat_id, gen):
        if msg_id:
            with contextlib.suppress(Exception):
                await bot.delete_message(chat_id=int(chat_id), message_id=msg_id)
        return None
    if msg_id:
        _ACTIVE_STATUS_MSG[chat_id] = (bot, msg_id)
    return msg_id, initial_text


async def _poll_status_ticker(
    bot: Any,
    chat_id: str,
    gen: int,
    msg_id: int | None,
    initial_text: str,
    started: float,
) -> None:
    current_text = initial_text
    step_idx = 1
    last_edit_at = time.monotonic()
    last_heartbeat_at = started
    while _STATUS_GEN.get(chat_id) == gen:
        await asyncio.sleep(_POLL_INTERVAL_S)
        if _STATUS_GEN.get(chat_id) != gen:
            return
        now = time.monotonic()
        if _is_ticker_timed_out(chat_id, started, now):
            return
        await _send_typing_action(bot, chat_id)

        next_text, step_idx, last_edit_at, last_heartbeat_at = _next_ticker_text(
            chat_id, current_text, step_idx, started, now, last_edit_at, last_heartbeat_at
        )
        if msg_id and next_text != current_text and _ACTIVE_STATUS_MSG.get(chat_id, (None, None))[1] == msg_id:
            current_text = next_text
            with contextlib.suppress(Exception):
                await bot.edit_message_text(chat_id=int(chat_id), message_id=msg_id, text=current_text)


async def _run_status_ticker(bot: Any, chat_id: str, gen: int) -> None:
    msg_id: int | None = None
    started = _STATUS_STARTED_AT.get(chat_id) or time.monotonic()
    _STATUS_STARTED_AT[chat_id] = started
    _STATUS_LAST_ACTIVITY.setdefault(chat_id, started)
    try:
        await asyncio.sleep(SLOW_TURN_DELAY_S)
        if _status_stale(chat_id, gen):
            return
        initial = await _send_initial_ticker_message(bot, chat_id, gen)
        if initial is None:
            return
        msg_id, initial_text = initial
        await _poll_status_ticker(bot, chat_id, gen, msg_id, initial_text, started)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        _LOG.debug("status ticker stopped (%s): %s", chat_id, type(exc).__name__)
    finally:
        _cleanup_status_message(chat_id, bot, msg_id, gen)


def start_slow_status(adapter: Any, chat_id: str, metadata: dict[str, Any] | None = None) -> None:
    meta = metadata if isinstance(metadata, dict) else {}
    if not chat_id or meta.get("is_cron") or meta.get("cron_job_id") or meta.get("job_id") or meta.get("source") == "cron":
        return
    cid = str(chat_id)
    if time.monotonic() < _SKIP_TYPING_UNTIL.get(cid, 0.0):
        return
    existing = _PENDING_STATUS_TASKS.get(cid)
    if existing is not None and not existing.done():
        return
    if cid in _ACTIVE_STATUS_MSG:
        return
    bot = telegram_bot_for(adapter)
    if not bot:
        return
    now = time.monotonic()
    _STATUS_STARTED_AT[cid] = now
    _STATUS_LAST_ACTIVITY[cid] = now
    _IN_FLIGHT_TOOLS[cid] = 0
    _CURRENT_PHASE.pop(cid, None)
    gen = _STATUS_GEN.get(cid, 0) + 1
    _STATUS_GEN[cid] = gen
    task = asyncio.create_task(_run_status_ticker(bot, cid, gen))
    _PENDING_STATUS_TASKS[cid] = task
    task.add_done_callback(lambda _t: _PENDING_STATUS_TASKS.pop(cid, None) if _PENDING_STATUS_TASKS.get(cid) is _t else None)


async def stop_slow_status(chat_id: str) -> None:
    cid = str(chat_id or "")
    _STATUS_GEN[cid] = _STATUS_GEN.get(cid, 0) + 1
    _STATUS_STARTED_AT.pop(cid, None)
    _STATUS_LAST_ACTIVITY.pop(cid, None)
    _IN_FLIGHT_TOOLS.pop(cid, None)
    _CURRENT_PHASE.pop(cid, None)
    task = _PENDING_STATUS_TASKS.pop(cid, None)
    if task and not task.done():
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task
    active = _ACTIVE_STATUS_MSG.pop(cid, None)
    if active:
        bot, msg_id = active
        with contextlib.suppress(Exception):
            await bot.delete_message(chat_id=int(cid), message_id=msg_id)


def cancel_all_slow_statuses() -> None:
    for chat_id in list(_PENDING_STATUS_TASKS):
        _STATUS_GEN[chat_id] = _STATUS_GEN.get(chat_id, 0) + 1
        _STATUS_STARTED_AT.pop(chat_id, None)
        _STATUS_LAST_ACTIVITY.pop(chat_id, None)
        _IN_FLIGHT_TOOLS.pop(chat_id, None)
        _CURRENT_PHASE.pop(chat_id, None)
        task = _PENDING_STATUS_TASKS.pop(chat_id, None)
        if task and not task.done():
            task.cancel()
    for chat_id in list(_ACTIVE_STATUS_MSG):
        _STATUS_GEN[chat_id] = _STATUS_GEN.get(chat_id, 0) + 1
        bot, msg_id = _ACTIVE_STATUS_MSG.pop(chat_id, (None, 0))
        if bot and msg_id:
            with contextlib.suppress(Exception):
                _state.track_bg_task(asyncio.create_task(bot.delete_message(chat_id=int(chat_id), message_id=msg_id)))
