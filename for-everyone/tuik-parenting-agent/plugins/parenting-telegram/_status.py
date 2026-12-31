"""Progressive gentle status messages that never block a turn."""

from __future__ import annotations

import asyncio
import contextlib
import time
import unicodedata
from typing import Any

from . import _i18n as i18n
from . import _runtime as runtime
from ._constants import SLOW_TURN_DELAY_S, STATUS_FALLBACK_STEPS

STATUS_EDIT_INTERVAL_S = 6.0
STATUS_POLL_INTERVAL_S = 4.0
STATUS_IDLE_HOLD_S = 180.0
STATUS_TOOL_STALL_S = 600.0
STATUS_MAX_TOTAL_S = 1800.0
STATUS_HEARTBEAT_S = 25.0
SUPPRESS_TYPING_S = 6.0


def format_elapsed(seconds: float) -> str:
    sec = max(0, int(seconds))
    if sec < 60:
        return f"{max(1, sec)}s"
    if sec < 3600:
        mins, rem = divmod(sec, 60)
        return f"{mins}m" if rem < 15 else f"{mins}m {rem}s"
    hrs, rem = divmod(sec, 3600)
    return f"{hrs}h {rem // 60}m"


def _steps_for(chat_id: str) -> tuple[str, ...]:
    return i18n.status_steps(runtime.CHAT_LANG_HINT.get(chat_id, ""))


def _with_loading_emoji(text: str) -> str:
    clean = (text or "").strip()
    if not clean:
        return "⏳"
    return clean if unicodedata.category(clean[0]) == "So" else f"⏳ {clean}"


def _format_heartbeat_text(base_phase: str, elapsed_s: float, chat_id: str = "") -> str:
    lang = runtime.CHAT_LANG_HINT.get(chat_id, "")
    stem = _with_loading_emoji((base_phase or _steps_for(chat_id)[0]).rstrip(".… ").strip() or _steps_for(chat_id)[0])
    inner_icon = "" if "⏳" in stem else "⏳ "
    if elapsed_s < 60.0:
        return f"{stem} ({inner_icon}{i18n.t('heartbeat_short', lang)})…"
    return f"{stem} ({inner_icon}{format_elapsed(elapsed_s)} {i18n.t('heartbeat_long', lang)})…"


def mark_tool_started(chat_id: str) -> None:
    if not chat_id:
        return
    now = time.monotonic()
    runtime.STATUS_LAST_ACTIVITY[chat_id] = now
    runtime.STATUS_STARTED_AT.setdefault(chat_id, now)
    runtime.IN_FLIGHT_TOOLS[chat_id] = runtime.IN_FLIGHT_TOOLS.get(chat_id, 0) + 1


def mark_tool_finished(chat_id: str) -> None:
    if not chat_id:
        return
    runtime.STATUS_LAST_ACTIVITY[chat_id] = time.monotonic()
    runtime.IN_FLIGHT_TOOLS[chat_id] = max(0, runtime.IN_FLIGHT_TOOLS.get(chat_id, 0) - 1)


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
    if not chat_id:
        return False, "", 0.0
    now = time.monotonic()
    task = runtime.PENDING_STATUS_TASKS.get(chat_id)
    is_live = (
        (task is not None and not task.done())
        or (chat_id in runtime.ACTIVE_STATUS_MSG)
        or is_gateway_chat_busy(gateway, source, chat_id)
    )
    if not is_live:
        return False, "", 0.0
    phase = runtime.CURRENT_TOOL_LABEL.get(chat_id) or STATUS_FALLBACK_STEPS[0]
    started = runtime.STATUS_STARTED_AT.get(chat_id, now)
    return True, phase, max(0.0, now - started)



def chat_id_of(target: Any) -> str:
    if isinstance(target, (str, int)):
        return str(target)
    return str(getattr(target, "chat_id", "") or "")


def telegram_bot_for(target: Any) -> Any:
    adapter = runtime.LATEST_ADAPTER or getattr(target, "adapter", None)
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    if bot is None:
        app = getattr(runtime.LAST_GATEWAY, "_telegram_app", None)
        bot = getattr(app, "bot", None)
    return bot


def _running_loop() -> asyncio.AbstractEventLoop | None:
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return None


def record_gateway_loop(loop: asyncio.AbstractEventLoop | None = None) -> None:
    candidate = loop or _running_loop()
    if candidate is not None and not candidate.is_closed():
        runtime.GATEWAY_LOOP = candidate


def _schedule_coro(coro: Any) -> Any:
    gw_loop = runtime.GATEWAY_LOOP
    cur_loop = _running_loop()
    if gw_loop is not None and not gw_loop.is_closed() and gw_loop.is_running():
        if cur_loop is gw_loop:
            return gw_loop.create_task(coro)
        return asyncio.run_coroutine_threadsafe(coro, gw_loop)
    if cur_loop is not None and not cur_loop.is_closed():
        return cur_loop.create_task(coro)
    with contextlib.suppress(Exception):
        coro.close()
    return None


def _cancel_task_safe(task: asyncio.Task[Any]) -> None:
    if task.done():
        return
    with contextlib.suppress(Exception):
        task_loop = task.get_loop()
        cur_loop = _running_loop()
        if task_loop is not cur_loop and not task_loop.is_closed() and task_loop.is_running():
            task_loop.call_soon_threadsafe(task.cancel)
            return
    with contextlib.suppress(Exception):
        task.cancel()


def _chat_target(chat_id: str) -> Any:
    return int(chat_id) if chat_id.lstrip("-").isdigit() else chat_id


async def _safe_delete(bot: Any, chat_id: str, msg_id: int) -> None:
    with contextlib.suppress(Exception):
        await bot.delete_message(chat_id=_chat_target(chat_id), message_id=msg_id)


def _bump_generation(chat_id: str) -> int:
    generation = runtime.STATUS_GEN.get(chat_id, 0) + 1
    runtime.STATUS_GEN[chat_id] = generation
    return generation


def touch_status_activity(chat_id: str) -> None:
    if chat_id:
        runtime.STATUS_LAST_ACTIVITY[chat_id] = time.monotonic()


def _is_status_active(chat_id: str, generation: int) -> bool:
    return bool(chat_id) and runtime.STATUS_GEN.get(chat_id) == generation and runtime.TURN_PHASE.get(chat_id) == "tools"


def _status_timed_out(chat_id: str, now: float, started_at: float) -> bool:
    elapsed = now - started_at
    idle_s = now - runtime.STATUS_LAST_ACTIVITY.get(chat_id, started_at)
    in_flight = runtime.IN_FLIGHT_TOOLS.get(chat_id, 0)
    return (
        elapsed >= STATUS_MAX_TOTAL_S
        or (in_flight <= 0 and idle_s >= STATUS_IDLE_HOLD_S)
        or (in_flight > 0 and idle_s >= STATUS_TOOL_STALL_S)
    )


async def _send_initial_status_msg(target: Any, chat_id: str, generation: int) -> tuple[Any, Any, int]:
    bot = telegram_bot_for(target)
    if bot is None or not hasattr(bot, "send_message"):
        return None, None, 0
    target_id = _chat_target(chat_id)
    steps = _steps_for(chat_id)
    initial_text = _with_loading_emoji(runtime.CURRENT_TOOL_LABEL.get(chat_id) or steps[0])
    try:
        message = await bot.send_message(chat_id=target_id, text=initial_text)
    except Exception:
        return bot, target_id, 0
    msg_id = int(getattr(message, "message_id", 0) or 0)
    if msg_id:
        runtime.ACTIVE_STATUS_MSG[chat_id] = (msg_id, generation)
        latest_label = runtime.CURRENT_TOOL_LABEL.get(chat_id)
        if latest_label and _with_loading_emoji(latest_label) != initial_text:
            await _edit_status(bot, target_id, msg_id, _with_loading_emoji(latest_label))
    return bot, target_id, msg_id


async def _poll_fallback_status(
    bot: Any,
    target_id: Any,
    chat_id: str,
    msg_id: int,
    generation: int,
    started_at: float,
) -> None:
    fallback_idx = 1
    last_fallback_edit = time.monotonic()
    last_heartbeat_edit = started_at
    while True:
        await asyncio.sleep(STATUS_POLL_INTERVAL_S)
        if not _is_status_active(chat_id, generation):
            return
        now = time.monotonic()
        if _status_timed_out(chat_id, now, started_at):
            return
        send_action = getattr(bot, "send_chat_action", None)
        if callable(send_action):
            with contextlib.suppress(Exception):
                await send_action(chat_id=target_id, action="typing")
        if not msg_id:
            continue
        steps = _steps_for(chat_id)
        if chat_id not in runtime.CURRENT_TOOL_LABEL and fallback_idx < len(steps) and now - last_fallback_edit >= STATUS_EDIT_INTERVAL_S:
            await _edit_status(bot, target_id, msg_id, _with_loading_emoji(steps[fallback_idx]))
            fallback_idx += 1
            last_fallback_edit = now
            last_heartbeat_edit = now
        elif (now - started_at) >= STATUS_HEARTBEAT_S and (now - last_heartbeat_edit) >= STATUS_HEARTBEAT_S:
            base_label = runtime.CURRENT_TOOL_LABEL.get(chat_id) or steps[min(fallback_idx - 1, len(steps) - 1)]
            await _edit_status(bot, target_id, msg_id, _format_heartbeat_text(base_label, now - started_at, chat_id))
            last_heartbeat_edit = now


async def _status_loop(target: Any, generation: int) -> None:
    chat_id = chat_id_of(target)
    bot: Any = None
    msg_id: int = 0
    started_at = time.monotonic()
    try:
        await asyncio.sleep(SLOW_TURN_DELAY_S)
        if not _is_status_active(chat_id, generation):
            return
        bot, target_id, msg_id = await _send_initial_status_msg(target, chat_id, generation)
        if bot is None or target_id is None:
            return
        await _poll_fallback_status(bot, target_id, chat_id, msg_id, generation, started_at)
    except asyncio.CancelledError:
        pass
    finally:
        cur = runtime.ACTIVE_STATUS_MSG.get(chat_id)
        if cur and cur[0] == msg_id and cur[1] == generation:
            runtime.ACTIVE_STATUS_MSG.pop(chat_id, None)
            if bot is not None and msg_id:
                await _safe_delete(bot, chat_id, msg_id)


def update_status_label(chat_id: str, label: str) -> None:
    if not chat_id or not label:
        return
    touch_status_activity(chat_id)
    rendered = _with_loading_emoji(label)
    prev_label = runtime.CURRENT_TOOL_LABEL.get(chat_id)
    runtime.CURRENT_TOOL_LABEL[chat_id] = rendered
    active = runtime.ACTIVE_STATUS_MSG.get(chat_id)
    if not active or prev_label == rendered:
        return
    msg_id, generation = active
    if runtime.STATUS_GEN.get(chat_id) != generation or not msg_id:
        return
    bot = telegram_bot_for(chat_id)
    if bot is None:
        return
    _schedule_coro(_edit_status(bot, _chat_target(chat_id), msg_id, rendered))


async def _edit_status(bot: Any, target: Any, msg_id: int, label: str) -> None:
    with contextlib.suppress(Exception):
        await bot.edit_message_text(chat_id=target, text=label, message_id=msg_id)


def clear_slow_status(target: Any) -> None:
    chat_id = chat_id_of(target)
    if not chat_id:
        return
    runtime.SKIP_TYPING_UNTIL.pop(chat_id, None)
    runtime.CURRENT_TOOL_LABEL.pop(chat_id, None)
    runtime.STATUS_LAST_ACTIVITY[chat_id] = time.monotonic()
    runtime.TURN_PHASE[chat_id] = "tools"
    _bump_generation(chat_id)


def suppress_slow_status(target: Any, seconds: float = SUPPRESS_TYPING_S) -> None:
    chat_id = chat_id_of(target)
    if not chat_id:
        return
    runtime.SKIP_TYPING_UNTIL[chat_id] = time.monotonic() + seconds
    runtime.TURN_PHASE[chat_id] = "reply"
    runtime.CURRENT_TOOL_LABEL.pop(chat_id, None)
    runtime.STATUS_STARTED_AT.pop(chat_id, None)
    runtime.STATUS_LAST_ACTIVITY.pop(chat_id, None)
    runtime.IN_FLIGHT_TOOLS.pop(chat_id, None)
    task = runtime.PENDING_STATUS_TASKS.pop(chat_id, None)
    if task is not None:
        _cancel_task_safe(task)
    _bump_generation(chat_id)
    active = runtime.ACTIVE_STATUS_MSG.pop(chat_id, None)
    if not active:
        return
    msg_id, _ = active
    bot = telegram_bot_for(target)
    if bot is None or not msg_id:
        return
    _schedule_coro(_safe_delete(bot, chat_id, msg_id))


def start_slow_status(target: Any, metadata: dict[str, Any] | None = None) -> None:
    chat_id = chat_id_of(target)
    loop = _running_loop()
    if not chat_id or loop is None:
        return
    record_gateway_loop(loop)
    meta = metadata if isinstance(metadata, dict) else {}
    if meta.get("notify") or meta.get("is_cron") or meta.get("cron_job_id"):
        return
    if time.monotonic() < runtime.SKIP_TYPING_UNTIL.get(chat_id, 0.0):
        return
    existing = runtime.PENDING_STATUS_TASKS.get(chat_id)
    if existing is not None and not existing.done() and runtime.TURN_PHASE.get(chat_id) == "tools":
        runtime.STATUS_LAST_ACTIVITY[chat_id] = time.monotonic()
        return
    prev = runtime.PENDING_STATUS_TASKS.pop(chat_id, None)
    if prev is not None:
        _cancel_task_safe(prev)
    runtime.TURN_PHASE[chat_id] = "tools"
    now = time.monotonic()
    runtime.STATUS_STARTED_AT[chat_id] = now
    runtime.STATUS_LAST_ACTIVITY[chat_id] = now
    runtime.IN_FLIGHT_TOOLS[chat_id] = 0
    generation = _bump_generation(chat_id)
    runtime.PENDING_STATUS_TASKS[chat_id] = loop.create_task(_status_loop(target, generation))


async def stop_live_status(_adapter: Any, chat_id: str, **_kwargs: Any) -> None:
    suppress_slow_status(chat_id)
