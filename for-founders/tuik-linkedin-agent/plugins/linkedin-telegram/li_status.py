"""Friendly slow-turn status indicator lifecycle with activity-aware persistence."""

from __future__ import annotations

import asyncio
import contextlib
import time
from typing import Any

from li_config import SLOW_TURN_DELAY_S
import li_i18n
import li_state as rt

_CLEANUP_TASKS: set[asyncio.Task[Any]] = set()

TOOL_PHASE_LABELS = {
    "linkedin_voice_get": "🎨 Loading your writing voice & story bank…",
    "linkedin_voice_save_example": "💾 Saving your writing example…",
    "linkedin_voice_save_profile": "💾 Saving your writing style profile…",
    "linkedin_voice_save_negative_example": "💾 Saving your anti-example…",
    "linkedin_story_bank_get": "🎨 Loading your writing voice & story bank…",
    "linkedin_draft_save": "💾 Saving your LinkedIn draft…",
    "linkedin_search_posts": "🔎 Researching what's landing on LinkedIn…",
    "linkedin_fetch_post": "🔎 Reading that LinkedIn post & context…",
    "linkedin_fetch_comments": "💬 Reviewing the LinkedIn comment thread…",
    "linkedin_fetch_user_posts": "🔎 Studying LinkedIn posts & style…",
    "linkedin_fetch_profile": "🔎 Checking the LinkedIn profile…",
    "web_search": "🔎 Checking live sources & context…",
    "web_extract": "📄 Reading reference link…",
    "vision_analyze": "👁️ Reviewing your image…",
    "delegate_task": "✍️ Writing & shaping your draft in your voice…",
    "linkedin_check_post": "🧹 Polishing hooks, rhythm & natural phrasing…",
    "image_generate": "🎨 Generating your LinkedIn visual…",
    "linkedin_zernio_connect_url": "🔗 Preparing your LinkedIn sign-in link…",
    "linkedin_zernio_publish": "🚀 Preparing your LinkedIn post…",
    "linkedin_zernio_list_posts": "📋 Checking your LinkedIn queue…",
    "linkedin_zernio_analytics": "📊 Pulling your LinkedIn post stats…",
    "cronjob_manage": "⏰ Updating your posting reminder…",
    "cronjob": "⏰ Updating your posting reminder…",
}
STATUS_FALLBACK_STEPS = (
    "✍️ Crafting and polishing your LinkedIn content…",
    "🧹 Refining hooks, flow & natural phrasing…",
    "✨ Finishing your LinkedIn draft…",
)

_POLL_INTERVAL_S = 4.5
_ROTATE_INTERVAL_S = 7.5
_HEARTBEAT_REFRESH_S = 25.0
_IDLE_TIMEOUT_S = 180.0
_TOOL_STALL_TIMEOUT_S = 600.0
_MAX_TOTAL_STATUS_S = 1800.0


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
    default_stem = li_i18n.t("heartbeat_default_stem", lang=lang)
    stem = (base_phase or default_stem).rstrip(".… ").strip() or default_stem
    if "⏳" not in stem:
        stem = f"⏳ {stem}"
    if elapsed_s < 60.0:
        return li_i18n.t("heartbeat_short", lang=lang, stem=stem)
    return li_i18n.t("heartbeat_long", lang=lang, stem=stem, elapsed=format_elapsed(elapsed_s))


def mark_tool_started(chat_id: str) -> None:
    if not chat_id:
        return
    key = str(chat_id)
    now = time.monotonic()
    rt.STATUS_LAST_ACTIVITY[key] = now
    rt.STATUS_STARTED_AT.setdefault(key, now)
    rt.IN_FLIGHT_TOOLS[key] = rt.IN_FLIGHT_TOOLS.get(key, 0) + 1


def mark_tool_finished(chat_id: str) -> None:
    if not chat_id:
        return
    key = str(chat_id)
    rt.STATUS_LAST_ACTIVITY[key] = time.monotonic()
    rt.IN_FLIGHT_TOOLS[key] = max(0, rt.IN_FLIGHT_TOOLS.get(key, 0) - 1)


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
    key = str(chat_id or "")
    if not key:
        return False, "", 0.0
    now = time.monotonic()
    task = rt.PENDING_STATUS_TASKS.get(key)
    task_live = bool(task is not None and not task.done() and not task.get_loop().is_closed())
    is_live = (
        task_live
        or (key in rt.ACTIVE_STATUS_MSG)
        or (key in rt.ACTIVE_DELEGATION_MSG)
        or is_gateway_chat_busy(gateway, source, key)
    )
    if not is_live:
        return False, "", 0.0
    phase = rt.PHASE_BY_CHAT.get(key) or li_i18n.get_fallback_steps()[0]
    started = rt.STATUS_STARTED_AT.get(key, now)
    return True, phase, max(0.0, now - started)


async def send_non_disruptive_notice(
    adapter: Any,
    chat_id: str,
    text: str,
    *,
    metadata: dict[str, Any] | None = None,
) -> bool:
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    if bot is None or not hasattr(bot, "send_message") or not chat_id or not text:
        return False
    send_kwargs: dict[str, Any] = {
        "chat_id": int(chat_id) if str(chat_id).lstrip("-").isdigit() else chat_id,
    }
    thread_id = (metadata or {}).get("thread_id") if isinstance(metadata, dict) else None
    if thread_id:
        send_kwargs["message_thread_id"] = int(thread_id)
    format_fn = getattr(adapter, "format_message", None)
    if callable(format_fn):
        with contextlib.suppress(Exception):
            await bot.send_message(text=format_fn(text), parse_mode="MarkdownV2", **send_kwargs)
            return True
    try:
        await bot.send_message(text=text, **send_kwargs)
        return True
    except Exception:
        return False


def suppress_slow_status(chat_id: str, seconds: float = 6.0) -> None:
    if not chat_id:
        return
    key = str(chat_id)
    rt.SKIP_TYPING_UNTIL[key] = time.monotonic() + seconds
    rt.STATUS_GEN[key] = rt.STATUS_GEN.get(key, 0) + 1


async def clear_slow_status(chat_id: str) -> None:
    key = str(chat_id)
    rt.STATUS_GEN[key] = rt.STATUS_GEN.get(key, 0) + 1
    rt.PHASE_BY_CHAT.pop(key, None)
    rt.STATUS_STARTED_AT.pop(key, None)
    rt.STATUS_LAST_ACTIVITY.pop(key, None)
    rt.IN_FLIGHT_TOOLS.pop(key, None)
    task = rt.PENDING_STATUS_TASKS.pop(key, None)
    if task is not None and not task.done():
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task
    active = rt.ACTIVE_STATUS_MSG.pop(key, None)
    if active is not None:
        bot, msg_id = active
        with contextlib.suppress(Exception):
            await bot.delete_message(chat_id=int(chat_id), message_id=msg_id)


async def _send_status_message(bot: Any, chat_id: str, metadata: dict[str, Any] | None, text: str) -> int | None:
    send_kwargs: dict[str, Any] = {"chat_id": int(chat_id), "text": text}
    thread_id = (metadata or {}).get("thread_id") if isinstance(metadata, dict) else None
    if thread_id:
        send_kwargs["message_thread_id"] = int(thread_id)
    sent = await bot.send_message(**send_kwargs)
    return int(getattr(sent, "message_id", 0) or 0) or None


def _build_typing_kwargs(chat_id: str, metadata: dict[str, Any] | None) -> dict[str, Any]:
    thread_id = (metadata or {}).get("thread_id") if isinstance(metadata, dict) else None
    action_kwargs: dict[str, Any] = {"chat_id": int(chat_id), "action": "typing"}
    if thread_id:
        action_kwargs["message_thread_id"] = int(thread_id)
    return action_kwargs


def _is_status_timed_out(key: str, started: float, now: float) -> bool:
    elapsed = now - started
    idle_s = now - rt.STATUS_LAST_ACTIVITY.get(key, started)
    in_flight = rt.IN_FLIGHT_TOOLS.get(key, 0)
    return (
        elapsed >= _MAX_TOTAL_STATUS_S
        or (in_flight <= 0 and idle_s >= _IDLE_TIMEOUT_S)
        or (in_flight > 0 and idle_s >= _TOOL_STALL_TIMEOUT_S)
    )


async def _send_typing_action(bot: Any, action_kwargs: dict[str, Any]) -> None:
    send_action = getattr(bot, "send_chat_action", None)
    if callable(send_action):
        with contextlib.suppress(Exception):
            await send_action(**action_kwargs)


def _compute_next_status_text(
    key: str,
    current_text: str,
    step_idx: int,
    started: float,
    now: float,
    last_edit_at: float,
    last_heartbeat_at: float,
) -> tuple[str, int, float, float]:
    steps = li_i18n.get_fallback_steps()
    phase = rt.PHASE_BY_CHAT.get(key)
    if phase and not current_text.startswith(phase.rstrip(".… ")):
        return phase, step_idx, now, now
    if step_idx < len(steps) and not phase and (now - last_edit_at) >= _ROTATE_INTERVAL_S:
        return steps[step_idx], step_idx + 1, now, now
    elapsed = now - started
    if elapsed >= _HEARTBEAT_REFRESH_S and (now - last_heartbeat_at) >= _HEARTBEAT_REFRESH_S:
        base = phase or steps[min(step_idx - 1, len(steps) - 1)]
        return _format_heartbeat_text(base, elapsed), step_idx, now, now
    return current_text, step_idx, last_edit_at, last_heartbeat_at


async def _rotate_status_text(
    bot: Any,
    chat_id: str,
    key: str,
    gen: int,
    msg_id: int,
    current_text: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    started = rt.STATUS_STARTED_AT.get(key) or time.monotonic()
    rt.STATUS_STARTED_AT[key] = started
    rt.STATUS_LAST_ACTIVITY.setdefault(key, started)
    step_idx = 1
    last_edit_at = time.monotonic()
    last_heartbeat_at = started
    action_kwargs = _build_typing_kwargs(chat_id, metadata)

    while rt.STATUS_GEN.get(key) == gen and msg_id:
        await asyncio.sleep(_POLL_INTERVAL_S)
        if rt.STATUS_GEN.get(key) != gen:
            return
        now = time.monotonic()
        if _is_status_timed_out(key, started, now):
            return
        await _send_typing_action(bot, action_kwargs)

        next_text, step_idx, last_edit_at, last_heartbeat_at = _compute_next_status_text(
            key, current_text, step_idx, started, now, last_edit_at, last_heartbeat_at
        )
        if next_text != current_text:
            current_text = next_text
            with contextlib.suppress(Exception):
                await bot.edit_message_text(chat_id=int(chat_id), message_id=msg_id, text=current_text)


def _status_is_stale(key: str, gen: int) -> bool:
    return rt.STATUS_GEN.get(key) != gen or time.monotonic() < rt.SKIP_TYPING_UNTIL.get(key, 0.0)


async def _safe_delete_message(bot: Any, chat_id: int, message_id: int) -> None:
    with contextlib.suppress(Exception):
        await bot.delete_message(chat_id=chat_id, message_id=message_id)


async def _delayed_status_notice(bot: Any, chat_id: str, key: str, gen: int, metadata: dict[str, Any] | None) -> None:
    msg_id: int | None = None
    try:
        await asyncio.sleep(SLOW_TURN_DELAY_S)
        if _status_is_stale(key, gen):
            return
        current_text = rt.PHASE_BY_CHAT.get(key) or li_i18n.get_fallback_steps()[0]
        msg_id = await _send_status_message(bot, chat_id, metadata, current_text)
        if _status_is_stale(key, gen):
            if msg_id:
                with contextlib.suppress(Exception):
                    await bot.delete_message(chat_id=int(chat_id), message_id=msg_id)
            return
        if msg_id:
            rt.ACTIVE_STATUS_MSG[key] = (bot, msg_id)
        await _rotate_status_text(bot, chat_id, key, gen, msg_id or 0, current_text, metadata=metadata)
        if msg_id and rt.STATUS_GEN.get(key) == gen:
            active = rt.ACTIVE_STATUS_MSG.get(key)
            if active and active[1] == msg_id:
                rt.ACTIVE_STATUS_MSG.pop(key, None)
                await _safe_delete_message(bot, int(chat_id), msg_id)
    except asyncio.CancelledError:
        if msg_id:
            active = rt.ACTIVE_STATUS_MSG.get(key)
            if active and active[1] == msg_id:
                rt.ACTIVE_STATUS_MSG.pop(key, None)
            _task = asyncio.create_task(_safe_delete_message(bot, int(chat_id), msg_id))
            _CLEANUP_TASKS.add(_task)
            _task.add_done_callback(_CLEANUP_TASKS.discard)
    except Exception:
        if msg_id:
            active = rt.ACTIVE_STATUS_MSG.get(key)
            if active and active[1] == msg_id:
                rt.ACTIVE_STATUS_MSG.pop(key, None)
                await _safe_delete_message(bot, int(chat_id), msg_id)
        return


def start_slow_status(adapter: Any, chat_id: str, metadata: dict[str, Any] | None) -> None:
    bot = getattr(adapter, "_bot", None)
    if bot is None or not chat_id:
        return
    key = str(chat_id)
    if key in rt.ACTIVE_DELEGATION_MSG:
        return
    if time.monotonic() < rt.SKIP_TYPING_UNTIL.get(key, 0.0):
        return
    existing = rt.PENDING_STATUS_TASKS.get(key)
    if existing is not None and not existing.done():
        return
    if key in rt.ACTIVE_STATUS_MSG:
        return
    now = time.monotonic()
    rt.STATUS_STARTED_AT[key] = now
    rt.STATUS_LAST_ACTIVITY[key] = now
    rt.IN_FLIGHT_TOOLS[key] = 0
    gen = rt.STATUS_GEN.get(key, 0) + 1
    rt.STATUS_GEN[key] = gen
    task = asyncio.create_task(_delayed_status_notice(bot, chat_id, key, gen, metadata))
    rt.PENDING_STATUS_TASKS[key] = task
    task.add_done_callback(lambda t: rt.PENDING_STATUS_TASKS.pop(key, None) if rt.PENDING_STATUS_TASKS.get(key) is t else None)


async def _delegation_loading_loop(
    bot: Any,
    chat_id: str,
    key: str,
    gen: int,
    msg_id: int,
    initial_text: str,
    metadata: dict[str, Any] | None,
    *,
    tick_s: float = 4.5,
    max_ticks: int = 200,
) -> None:
    """Keep Telegram's typing indicator and status message alive while a writer subagent runs."""
    action_kwargs = _build_typing_kwargs(chat_id, metadata)
    current_text = initial_text
    started = rt.STATUS_STARTED_AT.get(key) or time.monotonic()
    rt.STATUS_STARTED_AT[key] = started
    step_idx = 0
    try:
        for tick in range(max_ticks):
            if rt.STATUS_GEN.get(key) != gen or key not in rt.ACTIVE_DELEGATION_MSG:
                return
            await _send_typing_action(bot, action_kwargs)
            await asyncio.sleep(tick_s)
            if rt.STATUS_GEN.get(key) != gen or key not in rt.ACTIVE_DELEGATION_MSG:
                return
            if msg_id and tick % 2 == 1:
                steps = li_i18n.get_fallback_steps()
                phase = rt.PHASE_BY_CHAT.get(key)
                base = phase or steps[step_idx % len(steps)]
                if not phase:
                    step_idx += 1
                elapsed = time.monotonic() - started
                next_text = _format_heartbeat_text(base, elapsed) if elapsed >= _HEARTBEAT_REFRESH_S else base
                if next_text != current_text:
                    current_text = next_text
                    with contextlib.suppress(Exception):
                        await bot.edit_message_text(chat_id=int(chat_id), message_id=msg_id, text=current_text)
    except asyncio.CancelledError:
        return
    except Exception:
        return


def start_delegation_loading(
    adapter: Any,
    chat_id: str,
    msg_id: int,
    initial_text: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    bot = getattr(adapter, "_bot", None)
    if bot is None or not chat_id:
        return
    key = str(chat_id)
    previous = rt.PENDING_STATUS_TASKS.pop(key, None)
    if previous is not None and not previous.done():
        previous.cancel()
    now = time.monotonic()
    rt.STATUS_STARTED_AT[key] = now
    rt.STATUS_LAST_ACTIVITY[key] = now
    rt.IN_FLIGHT_TOOLS[key] = 1
    gen = rt.STATUS_GEN.get(key, 0) + 1
    rt.STATUS_GEN[key] = gen
    task = asyncio.create_task(
        _delegation_loading_loop(bot, chat_id, key, gen, msg_id, initial_text, metadata)
    )
    rt.PENDING_STATUS_TASKS[key] = task
    task.add_done_callback(lambda t: rt.PENDING_STATUS_TASKS.pop(key, None) if rt.PENDING_STATUS_TASKS.get(key) is t else None)
