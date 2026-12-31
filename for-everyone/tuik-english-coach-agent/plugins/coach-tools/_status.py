"""Progressive non-blocking Telegram loading/status indicator for English Coach Agent.

Adapted from adapt-from-tuik-agent/templates/status_template.py. Waits SLOW_TURN_DELAY_S
before showing a warm phase message, updates it in place using human-friendly English-coach
labels (never raw tool names), keeps Telegram's typing indicator alive, and deletes the
status bubble cleanly right before the real reply lands.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
import unicodedata
from typing import Any

from . import _i18n as i18n
from . import _runtime as runtime

SLOW_TURN_DELAY_S = 2.5
STATUS_EDIT_INTERVAL_S = 6.0
STATUS_POLL_INTERVAL_S = 4.0
STATUS_IDLE_HOLD_S = 180.0
STATUS_TOOL_STALL_S = 600.0
STATUS_MAX_TOTAL_S = 1800.0
STATUS_HEARTBEAT_S = 25.0
SUPPRESS_TYPING_S = 6.0

TOOL_PHASE_LABELS: dict[str, str] = {
    "coach_profile": "📘 Checking your learning profile...",
    "lingua_add": "📝 Saving to your word deck...",
    "lingua_due": "🧠 Checking your review words...",
    "lingua_grade": "✅ Updating your word progress...",
    "lingua_list": "📚 Looking at your saved words...",
    "lingua_remove": "📚 Updating your saved words...",
    "lingua_stats": "📊 Checking your progress...",
    "text_to_speech": "🗣️ Recording a voice note...",
    "skill_view": "📘 Preparing your lesson...",
    "session_search": "💭 Checking our recent lessons...",
}

STATUS_FALLBACK_STEPS: tuple[str, ...] = (
    "💭 Reading your message...",
    "✍️ Preparing your English reply...",
    "🌟 Almost ready...",
)


def format_elapsed(seconds: float) -> str:
    sec = max(0, int(seconds))
    if sec < 60:
        return f"{max(1, sec)}s"
    if sec < 3600:
        mins, rem = divmod(sec, 60)
        return f"{mins}m" if rem < 15 else f"{mins}m {rem}s"
    hrs, rem = divmod(sec, 3600)
    return f"{hrs}h {rem // 60}m"


def _with_loading_emoji(text: str) -> str:
    clean = (text or "").strip()
    if not clean:
        return "⏳"
    return clean if unicodedata.category(clean[0]) == "So" else f"⏳ {clean}"


def format_heartbeat_text(base_phase: str, elapsed_s: float) -> str:
    steps = i18n.status_steps()
    stem = _with_loading_emoji((base_phase or steps[0]).rstrip(".\u2026 ").strip() or steps[0])
    inner_icon = "" if "⏳" in stem else "⏳ "
    if elapsed_s < 60.0:
        return f"{stem} ({inner_icon}{i18n.t('heartbeat_short')})..."
    return f"{stem} ({inner_icon}{format_elapsed(elapsed_s)} {i18n.t('heartbeat_long')})..."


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
    steps = i18n.status_steps()
    phase = runtime.CURRENT_TOOL_LABEL.get(chat_id) or (steps[0] if steps else STATUS_FALLBACK_STEPS[0])
    started = runtime.STATUS_STARTED_AT.get(chat_id, now)
    return True, phase, max(0.0, now - started)


class TelegramStatusController:
    """Self-contained progressive status controller for English Coach on Telegram."""

    def __init__(
        self,
        runtime_mod: Any,
        *,
        slow_turn_delay_s: float = SLOW_TURN_DELAY_S,
        fallback_steps: tuple[str, ...] = STATUS_FALLBACK_STEPS,
    ) -> None:
        self.runtime = runtime_mod
        self.slow_turn_delay_s = slow_turn_delay_s
        self.fallback_steps = fallback_steps

    @staticmethod
    def chat_id_of(target: Any) -> str:
        if isinstance(target, (str, int)):
            return str(target)
        return str(getattr(target, "chat_id", "") or "")

    @staticmethod
    def _chat_target(chat_id: str) -> Any:
        return int(chat_id) if chat_id.lstrip("-").isdigit() else chat_id

    @staticmethod
    def _running_loop() -> asyncio.AbstractEventLoop | None:
        try:
            return asyncio.get_running_loop()
        except RuntimeError:
            return None

    def record_gateway_loop(self, loop: asyncio.AbstractEventLoop | None = None) -> None:
        candidate = loop or self._running_loop()
        if candidate is not None and not candidate.is_closed():
            self.runtime.GATEWAY_LOOP = candidate

    def telegram_bot_for(self, target: Any) -> Any:
        adapter = self.runtime.LATEST_ADAPTER or getattr(target, "adapter", None)
        bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
        if bot is None:
            app = getattr(self.runtime.LAST_GATEWAY, "_telegram_app", None)
            bot = getattr(app, "bot", None)
        return bot

    def _schedule_coro(self, coro: Any) -> Any:
        gw_loop = self.runtime.GATEWAY_LOOP
        cur_loop = self._running_loop()
        if gw_loop is not None and not gw_loop.is_closed() and gw_loop.is_running():
            if cur_loop is gw_loop:
                return gw_loop.create_task(coro)
            return asyncio.run_coroutine_threadsafe(coro, gw_loop)
        if cur_loop is not None and not cur_loop.is_closed():
            return cur_loop.create_task(coro)
        with contextlib.suppress(Exception):
            coro.close()
        return None

    def _cancel_task_safe(self, task: asyncio.Task[Any]) -> None:
        if task.done():
            return
        with contextlib.suppress(Exception):
            task_loop = task.get_loop()
            cur_loop = self._running_loop()
            if task_loop is not cur_loop and not task_loop.is_closed() and task_loop.is_running():
                task_loop.call_soon_threadsafe(task.cancel)
                return
        with contextlib.suppress(Exception):
            task.cancel()

    def _bump_generation(self, chat_id: str) -> int:
        gen = self.runtime.STATUS_GEN.get(chat_id, 0) + 1
        self.runtime.STATUS_GEN[chat_id] = gen
        return gen

    def _is_active(self, chat_id: str, generation: int) -> bool:
        return (
            bool(chat_id)
            and self.runtime.STATUS_GEN.get(chat_id) == generation
            and self.runtime.TURN_PHASE.get(chat_id) == "tools"
        )

    def touch_activity(self, chat_id: str) -> None:
        if chat_id:
            self.runtime.STATUS_LAST_ACTIVITY[chat_id] = time.monotonic()

    def mark_tool_started(self, chat_id: str) -> None:
        if not chat_id:
            return
        now = time.monotonic()
        self.runtime.STATUS_LAST_ACTIVITY[chat_id] = now
        self.runtime.STATUS_STARTED_AT.setdefault(chat_id, now)
        self.runtime.IN_FLIGHT_TOOLS[chat_id] = self.runtime.IN_FLIGHT_TOOLS.get(chat_id, 0) + 1

    def mark_tool_finished(self, chat_id: str) -> None:
        if not chat_id:
            return
        self.runtime.STATUS_LAST_ACTIVITY[chat_id] = time.monotonic()
        self.runtime.IN_FLIGHT_TOOLS[chat_id] = max(0, self.runtime.IN_FLIGHT_TOOLS.get(chat_id, 0) - 1)

    async def _edit_status(self, bot: Any, target: Any, msg_id: int, label: str) -> None:
        with contextlib.suppress(Exception):
            await bot.edit_message_text(chat_id=target, text=label, message_id=msg_id)

    async def _safe_delete(self, bot: Any, chat_id: str, msg_id: int) -> None:
        with contextlib.suppress(Exception):
            await bot.delete_message(chat_id=self._chat_target(chat_id), message_id=msg_id)

    def _timed_out(self, chat_id: str, now: float, started_at: float) -> bool:
        elapsed = now - started_at
        idle_s = now - self.runtime.STATUS_LAST_ACTIVITY.get(chat_id, started_at)
        in_flight = self.runtime.IN_FLIGHT_TOOLS.get(chat_id, 0)
        return (
            elapsed >= STATUS_MAX_TOTAL_S
            or (in_flight <= 0 and idle_s >= STATUS_IDLE_HOLD_S)
            or (in_flight > 0 and idle_s >= STATUS_TOOL_STALL_S)
        )

    async def _send_initial(self, target: Any, chat_id: str, generation: int) -> tuple[Any, Any, int]:
        bot = self.telegram_bot_for(target)
        if bot is None or not hasattr(bot, "send_message"):
            return None, None, 0
        target_id = self._chat_target(chat_id)
        steps = i18n.status_steps()
        initial_text = _with_loading_emoji(self.runtime.CURRENT_TOOL_LABEL.get(chat_id) or steps[0])
        try:
            message = await bot.send_message(chat_id=target_id, text=initial_text)
        except Exception:
            return bot, target_id, 0
        msg_id = int(getattr(message, "message_id", 0) or 0)
        if msg_id:
            self.runtime.ACTIVE_STATUS_MSG[chat_id] = (msg_id, generation)
            latest = self.runtime.CURRENT_TOOL_LABEL.get(chat_id)
            if latest and _with_loading_emoji(latest) != initial_text:
                await self._edit_status(bot, target_id, msg_id, _with_loading_emoji(latest))
        return bot, target_id, msg_id

    async def _poll_ticks(self, bot: Any, target_id: Any, chat_id: str, msg_id: int, generation: int, started_at: float) -> None:
        fallback_idx = 1
        last_fallback_edit = time.monotonic()
        last_heartbeat_edit = started_at
        while True:
            await asyncio.sleep(STATUS_POLL_INTERVAL_S)
            if not self._is_active(chat_id, generation):
                return
            now = time.monotonic()
            if self._timed_out(chat_id, now, started_at):
                return
            send_action = getattr(bot, "send_chat_action", None)
            if callable(send_action):
                with contextlib.suppress(Exception):
                    await send_action(chat_id=target_id, action="typing")
            if not msg_id:
                continue
            steps = i18n.status_steps()
            if chat_id not in self.runtime.CURRENT_TOOL_LABEL and fallback_idx < len(steps) and now - last_fallback_edit >= STATUS_EDIT_INTERVAL_S:
                await self._edit_status(bot, target_id, msg_id, _with_loading_emoji(steps[fallback_idx]))
                fallback_idx += 1
                last_fallback_edit = now
                last_heartbeat_edit = now
            elif (now - started_at) >= STATUS_HEARTBEAT_S and (now - last_heartbeat_edit) >= STATUS_HEARTBEAT_S:
                base = self.runtime.CURRENT_TOOL_LABEL.get(chat_id) or steps[min(fallback_idx - 1, len(steps) - 1)]
                await self._edit_status(bot, target_id, msg_id, format_heartbeat_text(base, now - started_at))
                last_heartbeat_edit = now

    async def _status_loop(self, target: Any, generation: int) -> None:
        chat_id = self.chat_id_of(target)
        bot: Any = None
        msg_id = 0
        started_at = time.monotonic()
        try:
            await asyncio.sleep(self.slow_turn_delay_s)
            if not self._is_active(chat_id, generation):
                return
            bot, target_id, msg_id = await self._send_initial(target, chat_id, generation)
            if bot is None or target_id is None:
                return
            await self._poll_ticks(bot, target_id, chat_id, msg_id, generation, started_at)
        except asyncio.CancelledError:
            pass
        finally:
            cur = self.runtime.ACTIVE_STATUS_MSG.get(chat_id)
            if cur and cur[0] == msg_id and cur[1] == generation:
                self.runtime.ACTIVE_STATUS_MSG.pop(chat_id, None)
                if bot is not None and msg_id:
                    await self._safe_delete(bot, chat_id, msg_id)

    def update_label(self, chat_id: str, label: str) -> None:
        if not chat_id or not label:
            return
        self.touch_activity(chat_id)
        rendered = _with_loading_emoji(label)
        prev = self.runtime.CURRENT_TOOL_LABEL.get(chat_id)
        self.runtime.CURRENT_TOOL_LABEL[chat_id] = rendered
        active = self.runtime.ACTIVE_STATUS_MSG.get(chat_id)
        if not active or prev == rendered:
            return
        msg_id, generation = active
        if self.runtime.STATUS_GEN.get(chat_id) != generation or not msg_id:
            return
        bot = self.telegram_bot_for(chat_id)
        if bot is not None:
            self._schedule_coro(self._edit_status(bot, self._chat_target(chat_id), msg_id, rendered))

    def clear(self, target: Any) -> None:
        chat_id = self.chat_id_of(target)
        if not chat_id:
            return
        self.runtime.SKIP_TYPING_UNTIL.pop(chat_id, None)
        self.runtime.CURRENT_TOOL_LABEL.pop(chat_id, None)
        self.runtime.STATUS_LAST_ACTIVITY[chat_id] = time.monotonic()
        self.runtime.TURN_PHASE[chat_id] = "tools"
        self._bump_generation(chat_id)

    def suppress(self, target: Any, seconds: float = SUPPRESS_TYPING_S) -> None:
        chat_id = self.chat_id_of(target)
        if not chat_id:
            return
        self.runtime.SKIP_TYPING_UNTIL[chat_id] = time.monotonic() + seconds
        self.runtime.TURN_PHASE[chat_id] = "reply"
        self.runtime.CURRENT_TOOL_LABEL.pop(chat_id, None)
        self.runtime.STATUS_STARTED_AT.pop(chat_id, None)
        self.runtime.STATUS_LAST_ACTIVITY.pop(chat_id, None)
        self.runtime.IN_FLIGHT_TOOLS.pop(chat_id, None)
        task = self.runtime.PENDING_STATUS_TASKS.pop(chat_id, None)
        if task is not None:
            self._cancel_task_safe(task)
        self._bump_generation(chat_id)
        active = self.runtime.ACTIVE_STATUS_MSG.pop(chat_id, None)
        if not active:
            return
        msg_id, _ = active
        bot = self.telegram_bot_for(target)
        if bot is not None and msg_id:
            self._schedule_coro(self._safe_delete(bot, chat_id, msg_id))

    def start(self, target: Any, metadata: dict[str, Any] | None = None) -> None:
        chat_id = self.chat_id_of(target)
        loop = self._running_loop()
        if not chat_id or loop is None:
            return
        self.record_gateway_loop(loop)
        meta = metadata if isinstance(metadata, dict) else {}
        if meta.get("notify") or meta.get("is_cron") or meta.get("cron_job_id"):
            return
        if time.monotonic() < self.runtime.SKIP_TYPING_UNTIL.get(chat_id, 0.0):
            return
        existing = self.runtime.PENDING_STATUS_TASKS.get(chat_id)
        if existing is not None and not existing.done() and self.runtime.TURN_PHASE.get(chat_id) == "tools":
            self.runtime.STATUS_LAST_ACTIVITY[chat_id] = time.monotonic()
            return
        prev = self.runtime.PENDING_STATUS_TASKS.pop(chat_id, None)
        if prev is not None:
            self._cancel_task_safe(prev)
        self.runtime.TURN_PHASE[chat_id] = "tools"
        now = time.monotonic()
        self.runtime.STATUS_STARTED_AT[chat_id] = now
        self.runtime.STATUS_LAST_ACTIVITY[chat_id] = now
        self.runtime.IN_FLIGHT_TOOLS[chat_id] = 0
        generation = self._bump_generation(chat_id)
        self.runtime.PENDING_STATUS_TASKS[chat_id] = loop.create_task(self._status_loop(target, generation))


_CONTROLLER = TelegramStatusController(runtime)

record_gateway_loop = _CONTROLLER.record_gateway_loop
mark_tool_started = _CONTROLLER.mark_tool_started
mark_tool_finished = _CONTROLLER.mark_tool_finished
touch_status_activity = _CONTROLLER.touch_activity
update_status_label = _CONTROLLER.update_label
clear_slow_status = _CONTROLLER.clear
suppress_slow_status = _CONTROLLER.suppress
start_slow_status = _CONTROLLER.start


async def stop_live_status(_adapter: Any, chat_id: str, **_kwargs: Any) -> None:
    suppress_slow_status(chat_id)
