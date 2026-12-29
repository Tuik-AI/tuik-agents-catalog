"""Progressive non-blocking loading indicator for Celeste on Telegram."""

from __future__ import annotations

import asyncio
import contextlib
import time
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


def _format_elapsed(seconds: float) -> str:
    sec = max(0, int(seconds))
    if sec < 60:
        return f"{max(1, sec)}s"
    mins, rem = divmod(sec, 60)
    return f"{mins}m" if rem < 15 else f"{mins}m {rem}s"


def _lang_for(chat_id: str) -> str:
    return runtime.CHAT_LANG_HINT.get(chat_id, "")


def _format_heartbeat(base_phase: str, elapsed_s: float, chat_id: str = "") -> str:
    lang = _lang_for(chat_id)
    steps = i18n.status_steps(lang)
    stem = (base_phase or steps[0]).rstrip(".… ").strip() or steps[0]
    if elapsed_s < 60.0:
        return f"{stem} ({i18n.t('heartbeat_short', lang)})..."
    return f"{stem} ({_format_elapsed(elapsed_s)} {i18n.t('heartbeat_long', lang)})..."


def _chat_id_of(target: Any) -> str:
    if isinstance(target, (str, int)):
        return str(target)
    return str(getattr(target, "chat_id", "") or "")


def _chat_target(chat_id: str) -> Any:
    return int(chat_id) if chat_id.lstrip("-").isdigit() else chat_id


def _running_loop() -> asyncio.AbstractEventLoop | None:
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return None


def record_gateway_loop(loop: asyncio.AbstractEventLoop | None = None) -> None:
    candidate = loop or _running_loop()
    if candidate is not None and not candidate.is_closed():
        runtime.GATEWAY_LOOP = candidate


def _telegram_bot_for(target: Any) -> Any:
    adapter = runtime.LATEST_ADAPTER or getattr(target, "adapter", None)
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    if bot is None:
        app = getattr(runtime.LAST_GATEWAY, "_telegram_app", None)
        bot = getattr(app, "bot", None)
    return bot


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


def _bump_gen(chat_id: str) -> int:
    gen = runtime.STATUS_GEN.get(chat_id, 0) + 1
    runtime.STATUS_GEN[chat_id] = gen
    return gen


def _is_active(chat_id: str, generation: int) -> bool:
    return bool(chat_id) and runtime.STATUS_GEN.get(chat_id) == generation and runtime.TURN_PHASE.get(chat_id) == "tools"


def touch_status_activity(chat_id: str) -> None:
    if chat_id:
        runtime.STATUS_LAST_ACTIVITY[chat_id] = time.monotonic()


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


async def _edit_status(bot: Any, target: Any, msg_id: int, label: str) -> None:
    with contextlib.suppress(Exception):
        await bot.edit_message_text(chat_id=target, text=label, message_id=msg_id)


async def _safe_delete(bot: Any, chat_id: str, msg_id: int) -> None:
    with contextlib.suppress(Exception):
        await bot.delete_message(chat_id=_chat_target(chat_id), message_id=msg_id)


async def _status_loop(target: Any, generation: int) -> None:
    chat_id = _chat_id_of(target)
    bot: Any = None
    msg_id = 0
    started_at = time.monotonic()
    try:
        await asyncio.sleep(SLOW_TURN_DELAY_S)
        if not _is_active(chat_id, generation):
            return
        bot = _telegram_bot_for(target)
        if bot is None or not hasattr(bot, "send_message"):
            return
        target_id = _chat_target(chat_id)
        steps = i18n.status_steps(_lang_for(chat_id))
        initial_text = runtime.CURRENT_TOOL_LABEL.get(chat_id) or steps[0]
        try:
            message = await bot.send_message(chat_id=target_id, text=initial_text)
        except Exception:
            return
        msg_id = int(getattr(message, "message_id", 0) or 0)
        if msg_id:
            runtime.ACTIVE_STATUS_MSG[chat_id] = (msg_id, generation)
            latest_label = runtime.CURRENT_TOOL_LABEL.get(chat_id)
            if latest_label and latest_label != initial_text:
                await _edit_status(bot, target_id, msg_id, latest_label)
        fallback_idx = 1
        last_fallback_edit = time.monotonic()
        last_heartbeat_edit = started_at
        while True:
            await asyncio.sleep(STATUS_POLL_INTERVAL_S)
            if not _is_active(chat_id, generation):
                return
            now = time.monotonic()
            elapsed = now - started_at
            idle_s = now - runtime.STATUS_LAST_ACTIVITY.get(chat_id, started_at)
            in_flight = runtime.IN_FLIGHT_TOOLS.get(chat_id, 0)
            if (
                elapsed >= STATUS_MAX_TOTAL_S
                or (in_flight <= 0 and idle_s >= STATUS_IDLE_HOLD_S)
                or (in_flight > 0 and idle_s >= STATUS_TOOL_STALL_S)
            ):
                return
            send_action = getattr(bot, "send_chat_action", None)
            if callable(send_action):
                with contextlib.suppress(Exception):
                    await send_action(chat_id=target_id, action="typing")
            steps = i18n.status_steps(_lang_for(chat_id))
            if (
                msg_id
                and chat_id not in runtime.CURRENT_TOOL_LABEL
                and fallback_idx < len(steps)
                and now - last_fallback_edit >= STATUS_EDIT_INTERVAL_S
            ):
                await _edit_status(bot, target_id, msg_id, steps[fallback_idx])
                fallback_idx += 1
                last_fallback_edit = now
                last_heartbeat_edit = now
            elif msg_id and elapsed >= STATUS_HEARTBEAT_S and (now - last_heartbeat_edit) >= STATUS_HEARTBEAT_S:
                base = runtime.CURRENT_TOOL_LABEL.get(chat_id) or steps[
                    min(fallback_idx - 1, len(steps) - 1)
                ]
                await _edit_status(bot, target_id, msg_id, _format_heartbeat(base, elapsed, chat_id))
                last_heartbeat_edit = now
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
    prev = runtime.CURRENT_TOOL_LABEL.get(chat_id)
    runtime.CURRENT_TOOL_LABEL[chat_id] = label
    active = runtime.ACTIVE_STATUS_MSG.get(chat_id)
    if not active or prev == label:
        return
    msg_id, generation = active
    if runtime.STATUS_GEN.get(chat_id) != generation or not msg_id:
        return
    bot = _telegram_bot_for(chat_id)
    if bot is not None:
        _schedule_coro(_edit_status(bot, _chat_target(chat_id), msg_id, label))


def clear_slow_status(target: Any) -> None:
    chat_id = _chat_id_of(target)
    if not chat_id:
        return
    runtime.SKIP_TYPING_UNTIL.pop(chat_id, None)
    runtime.CURRENT_TOOL_LABEL.pop(chat_id, None)
    runtime.STATUS_LAST_ACTIVITY[chat_id] = time.monotonic()
    runtime.TURN_PHASE[chat_id] = "tools"
    _bump_gen(chat_id)


def suppress_slow_status(target: Any, seconds: float = SUPPRESS_TYPING_S) -> None:
    chat_id = _chat_id_of(target)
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
    _bump_gen(chat_id)
    active = runtime.ACTIVE_STATUS_MSG.pop(chat_id, None)
    if not active:
        return
    msg_id, _ = active
    bot = _telegram_bot_for(target)
    if bot is not None and msg_id:
        _schedule_coro(_safe_delete(bot, chat_id, msg_id))


def start_slow_status(target: Any, metadata: dict[str, Any] | None = None) -> None:
    chat_id = _chat_id_of(target)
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
    generation = _bump_gen(chat_id)
    runtime.PENDING_STATUS_TASKS[chat_id] = loop.create_task(_status_loop(target, generation))
