"""Persistent, activity-aware emoji loading indicator and busy-status tracker for Upwork Agent."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import importlib
import importlib.util
from pathlib import Path
import re
import sqlite3
import sys
import time
from typing import Any

PROFILE_DIR = Path(__file__).resolve().parents[2]
SLOW_TURN_DELAY_S = 2.0
STATUS_EDIT_INTERVAL_S = 6.5
STATUS_POLL_INTERVAL_S = 4.0
STATUS_HEARTBEAT_S = 25.0
STATUS_IDLE_HOLD_S = 180.0
STATUS_TOOL_STALL_S = 600.0
STATUS_MAX_TOTAL_S = 1800.0
SUPPRESS_TYPING_S = 6.0


def _load_sibling(name: str) -> Any:
    if __package__ and __package__ in sys.modules:
        with contextlib.suppress(Exception):
            return importlib.import_module(f".{name}", package=__package__)
    parent = Path(__file__).resolve().parent
    tag = hashlib.sha256(str(parent).encode("utf-8")).hexdigest()[:12]
    mod_name = f"upwork_guard_{tag}_{name}"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, parent / f"{name}.py")
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_i18n = _load_sibling("_i18n")

# Shared runtime state (scoped per Telegram chat_id)
GATEWAY_LOOP: asyncio.AbstractEventLoop | None = None
LAST_GATEWAY: Any = None
LATEST_ADAPTER: Any = None

TURN_PHASE: dict[str, str] = {}
CURRENT_TOOL_LABEL: dict[str, str] = {}
STATUS_GEN: dict[str, int] = {}
ACTIVE_STATUS_MSG: dict[str, tuple[int, int]] = {}
PENDING_STATUS_TASKS: dict[str, asyncio.Task[Any]] = {}
SKIP_TYPING_UNTIL: dict[str, float] = {}
STATUS_STARTED_AT: dict[str, float] = {}
STATUS_LAST_ACTIVITY: dict[str, float] = {}
IN_FLIGHT_TOOLS: dict[str, int] = {}
CHAT_LANG_HINT: dict[str, str] = {}

DEFAULT_FALLBACK_STEPS: tuple[str, ...] = (
    "⏳ Checking Upwork...",
    "✍️ Putting your answer together...",
    "✨ Almost ready...",
)

_LEADING_EMOJI_RE = re.compile(
    r"^[\U0001F300-\U0001FAFF\u2300-\u27BF\uFE0F\u200D]+\s*"
)


def strip_leading_emoji(text: str) -> str:
    """Strip a single leading emoji prefix so heartbeat/busy labels never stack emojis."""
    return _LEADING_EMOJI_RE.sub("", (text or "").strip()).strip()

DEFAULT_TOOL_LABELS: dict[str, str] = {
    "up_upwork_auth_start": "🔗 Preparing your Upwork sign-in link...",
    "up_upwork_auth_complete": "🔐 Finishing your Upwork sign-in...",
    "up_connect_app": "🔗 Preparing your app connection link...",
    "up_list_connections": "🔗 Checking your connected apps...",
    "up_read_invoice_file": "🧾 Reading your invoice file...",
    "up_export_transactions_csv": "📥 Exporting your transactions spreadsheet...",
}


def tool_label_for(tool_name: str, chat_id: str = "") -> str:
    """Return localized tool phase label, falling back to DEFAULT_TOOL_LABELS."""
    if _i18n is not None:
        lbl = _i18n.tool_phase_label(tool_name, _lang_for(chat_id))
        if lbl:
            return str(lbl)
    return DEFAULT_TOOL_LABELS.get(str(tool_name or "").strip(), "")


def format_elapsed(seconds: float) -> str:
    sec = max(0, int(seconds))
    if sec < 60:
        return f"{max(1, sec)}s"
    if sec < 3600:
        mins, rem = divmod(sec, 60)
        return f"{mins}m" if rem < 15 else f"{mins}m {rem}s"
    hrs, rem = divmod(sec, 3600)
    return f"{hrs}h {rem // 60}m"


def _lang_for(chat_id: str) -> str:
    hint = CHAT_LANG_HINT.get(chat_id, "")
    return _i18n.resolve_lang(hint) if _i18n is not None else hint


def _steps_for(chat_id: str) -> tuple[str, ...]:
    if _i18n is not None:
        steps = _i18n.status_steps(_lang_for(chat_id))
        if steps:
            return steps
    return DEFAULT_FALLBACK_STEPS


def _format_heartbeat(base_phase: str, elapsed_s: float, chat_id: str = "") -> str:
    lang = _lang_for(chat_id)
    steps = _steps_for(chat_id)
    raw_stem = (base_phase or steps[0]).rstrip(".… ").strip() or steps[0]
    clean_stem = strip_leading_emoji(raw_stem) or raw_stem
    if _i18n is not None:
        key = "heartbeat_short" if elapsed_s < 60.0 else "heartbeat_long"
        kwargs = {"stem": clean_stem} if elapsed_s < 60.0 else {"stem": clean_stem, "elapsed": format_elapsed(elapsed_s)}
        body = str(_i18n.t(key, lang=lang, **kwargs))
    elif elapsed_s < 60.0:
        body = f"{clean_stem} (just a moment)..."
    else:
        body = f"{clean_stem} ({format_elapsed(elapsed_s)} elapsed, still working)..."
    return body if body.startswith("⏳") else f"⏳ {body}"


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
    global GATEWAY_LOOP
    candidate = loop or _running_loop()
    if candidate is not None and not candidate.is_closed():
        GATEWAY_LOOP = candidate


def _telegram_bot_for(target: Any) -> Any:
    adapter = LATEST_ADAPTER or getattr(target, "adapter", None)
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    if bot is None:
        app = getattr(LAST_GATEWAY, "_telegram_app", None)
        bot = getattr(app, "bot", None)
    return bot


def _schedule_coro(coro: Any) -> Any:
    cur_loop = _running_loop()
    if GATEWAY_LOOP is not None and not GATEWAY_LOOP.is_closed() and GATEWAY_LOOP.is_running():
        if cur_loop is GATEWAY_LOOP:
            return GATEWAY_LOOP.create_task(coro)
        return asyncio.run_coroutine_threadsafe(coro, GATEWAY_LOOP)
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
    gen = STATUS_GEN.get(chat_id, 0) + 1
    STATUS_GEN[chat_id] = gen
    return gen


def _is_active(chat_id: str, generation: int) -> bool:
    return bool(chat_id) and STATUS_GEN.get(chat_id) == generation and TURN_PHASE.get(chat_id) == "tools"


def touch_status_activity(chat_id: str) -> None:
    if chat_id:
        STATUS_LAST_ACTIVITY[chat_id] = time.monotonic()


def mark_tool_started(chat_id: str) -> None:
    if not chat_id:
        return
    now = time.monotonic()
    STATUS_LAST_ACTIVITY[chat_id] = now
    STATUS_STARTED_AT.setdefault(chat_id, now)
    IN_FLIGHT_TOOLS[chat_id] = IN_FLIGHT_TOOLS.get(chat_id, 0) + 1


def mark_tool_finished(chat_id: str) -> None:
    if not chat_id:
        return
    STATUS_LAST_ACTIVITY[chat_id] = time.monotonic()
    IN_FLIGHT_TOOLS[chat_id] = max(0, IN_FLIGHT_TOOLS.get(chat_id, 0) - 1)


async def _edit_status(bot: Any, target: Any, msg_id: int, label: str) -> None:
    with contextlib.suppress(Exception):
        await bot.edit_message_text(chat_id=target, text=label, message_id=msg_id)


async def _safe_delete(bot: Any, chat_id: str, msg_id: int) -> None:
    with contextlib.suppress(Exception):
        await bot.delete_message(chat_id=_chat_target(chat_id), message_id=msg_id)


async def _send_initial_status_msg(
    bot: Any, target_id: Any, chat_id: str, generation: int, thread_id: Any
) -> int:
    steps = _steps_for(chat_id)
    initial_text = CURRENT_TOOL_LABEL.get(chat_id) or steps[0]
    send_kwargs: dict[str, Any] = {"chat_id": target_id, "text": initial_text}
    if thread_id:
        send_kwargs["message_thread_id"] = int(thread_id)
    try:
        message = await bot.send_message(**send_kwargs)
    except Exception:
        return 0
    msg_id = int(getattr(message, "message_id", 0) or 0)
    if msg_id:
        ACTIVE_STATUS_MSG[chat_id] = (msg_id, generation)
        latest_label = CURRENT_TOOL_LABEL.get(chat_id)
        if latest_label and latest_label != initial_text:
            await _edit_status(bot, target_id, msg_id, latest_label)
    return msg_id


def _should_stop_status_loop(chat_id: str, now: float, started_at: float) -> bool:
    elapsed = now - started_at
    idle_s = now - STATUS_LAST_ACTIVITY.get(chat_id, started_at)
    in_flight = IN_FLIGHT_TOOLS.get(chat_id, 0)
    return (
        elapsed >= STATUS_MAX_TOTAL_S
        or (in_flight <= 0 and idle_s >= STATUS_IDLE_HOLD_S)
        or (in_flight > 0 and idle_s >= STATUS_TOOL_STALL_S)
    )


async def _tick_status_edit(
    bot: Any,
    target_id: Any,
    chat_id: str,
    msg_id: int,
    *,
    now: float,
    elapsed: float,
    fallback_idx: int,
    last_fallback_edit: float,
    last_heartbeat_edit: float,
) -> tuple[int, float, float]:
    if not msg_id:
        return fallback_idx, last_fallback_edit, last_heartbeat_edit
    steps = _steps_for(chat_id)
    if (
        chat_id not in CURRENT_TOOL_LABEL
        and fallback_idx < len(steps)
        and now - last_fallback_edit >= STATUS_EDIT_INTERVAL_S
    ):
        await _edit_status(bot, target_id, msg_id, steps[fallback_idx])
        return fallback_idx + 1, now, now
    if elapsed >= STATUS_HEARTBEAT_S and (now - last_heartbeat_edit) >= STATUS_HEARTBEAT_S:
        base = CURRENT_TOOL_LABEL.get(chat_id) or steps[min(fallback_idx - 1, len(steps) - 1)]
        await _edit_status(bot, target_id, msg_id, _format_heartbeat(base, elapsed, chat_id))
        return fallback_idx, last_fallback_edit, now
    return fallback_idx, last_fallback_edit, last_heartbeat_edit


async def _status_loop(target: Any, generation: int, metadata: dict[str, Any] | None = None) -> None:
    chat_id = _chat_id_of(target)
    bot: Any = None
    msg_id = 0
    started_at = time.monotonic()
    thread_id = (metadata or {}).get("thread_id") if isinstance(metadata, dict) else None
    try:
        await asyncio.sleep(SLOW_TURN_DELAY_S)
        if not _is_active(chat_id, generation):
            return
        bot = _telegram_bot_for(target)
        if bot is None or not hasattr(bot, "send_message"):
            return
        target_id = _chat_target(chat_id)
        msg_id = await _send_initial_status_msg(bot, target_id, chat_id, generation, thread_id)
        if not msg_id:
            return
        fallback_idx = 1
        last_fallback_edit = time.monotonic()
        last_heartbeat_edit = started_at
        action_kwargs: dict[str, Any] = {"chat_id": target_id, "action": "typing"}
        if thread_id:
            action_kwargs["message_thread_id"] = int(thread_id)
        send_action = getattr(bot, "send_chat_action", None)
        while True:
            await asyncio.sleep(STATUS_POLL_INTERVAL_S)
            if not _is_active(chat_id, generation):
                return
            now = time.monotonic()
            if _should_stop_status_loop(chat_id, now, started_at):
                return
            if callable(send_action):
                with contextlib.suppress(Exception):
                    await send_action(**action_kwargs)
            fallback_idx, last_fallback_edit, last_heartbeat_edit = await _tick_status_edit(
                bot,
                target_id,
                chat_id,
                msg_id,
                now=now,
                elapsed=now - started_at,
                fallback_idx=fallback_idx,
                last_fallback_edit=last_fallback_edit,
                last_heartbeat_edit=last_heartbeat_edit,
            )
    except asyncio.CancelledError:
        pass
    finally:
        cur = ACTIVE_STATUS_MSG.get(chat_id)
        if cur and cur[0] == msg_id and cur[1] == generation:
            ACTIVE_STATUS_MSG.pop(chat_id, None)
            if bot is not None and msg_id:
                await _safe_delete(bot, chat_id, msg_id)


def update_status_label(chat_id: str, label: str) -> None:
    if not chat_id or not label:
        return
    touch_status_activity(chat_id)
    prev = CURRENT_TOOL_LABEL.get(chat_id)
    CURRENT_TOOL_LABEL[chat_id] = label
    active = ACTIVE_STATUS_MSG.get(chat_id)
    if not active or prev == label:
        return
    msg_id, generation = active
    if STATUS_GEN.get(chat_id) != generation or not msg_id:
        return
    bot = _telegram_bot_for(chat_id)
    if bot is not None:
        _schedule_coro(_edit_status(bot, _chat_target(chat_id), msg_id, label))


def clear_slow_status(target: Any) -> None:
    chat_id = _chat_id_of(target)
    if not chat_id:
        return
    SKIP_TYPING_UNTIL.pop(chat_id, None)
    CURRENT_TOOL_LABEL.pop(chat_id, None)
    STATUS_LAST_ACTIVITY[chat_id] = time.monotonic()
    TURN_PHASE[chat_id] = "tools"
    _bump_gen(chat_id)


def suppress_slow_status(target: Any, seconds: float = SUPPRESS_TYPING_S) -> None:
    chat_id = _chat_id_of(target)
    if not chat_id:
        return
    SKIP_TYPING_UNTIL[chat_id] = time.monotonic() + seconds
    TURN_PHASE[chat_id] = "reply"
    CURRENT_TOOL_LABEL.pop(chat_id, None)
    STATUS_STARTED_AT.pop(chat_id, None)
    STATUS_LAST_ACTIVITY.pop(chat_id, None)
    IN_FLIGHT_TOOLS.pop(chat_id, None)
    task = PENDING_STATUS_TASKS.pop(chat_id, None)
    if task is not None:
        _cancel_task_safe(task)
    _bump_gen(chat_id)
    active = ACTIVE_STATUS_MSG.pop(chat_id, None)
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
    if time.monotonic() < SKIP_TYPING_UNTIL.get(chat_id, 0.0):
        return
    existing = PENDING_STATUS_TASKS.get(chat_id)
    if existing is not None and not existing.done() and TURN_PHASE.get(chat_id) == "tools":
        STATUS_LAST_ACTIVITY[chat_id] = time.monotonic()
        return
    prev = PENDING_STATUS_TASKS.pop(chat_id, None)
    if prev is not None:
        _cancel_task_safe(prev)
    TURN_PHASE[chat_id] = "tools"
    now = time.monotonic()
    STATUS_STARTED_AT[chat_id] = now
    STATUS_LAST_ACTIVITY[chat_id] = now
    IN_FLIGHT_TOOLS[chat_id] = 0
    generation = _bump_gen(chat_id)
    PENDING_STATUS_TASKS[chat_id] = loop.create_task(_status_loop(target, generation, metadata=meta))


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


def get_active_busy_status(
    chat_id: str,
    *,
    gateway: Any = None,
    source: Any = None,
) -> tuple[bool, str, float]:
    key = str(chat_id or "")
    if not key:
        return False, "", 0.0
    now = time.monotonic()
    task = PENDING_STATUS_TASKS.get(key)
    task_live = bool(task is not None and not task.done() and not task.get_loop().is_closed())
    is_live = (
        task_live
        or (key in ACTIVE_STATUS_MSG)
        or (IN_FLIGHT_TOOLS.get(key, 0) > 0)
        or is_gateway_chat_busy(gateway, source, key)
    )
    if not is_live:
        return False, "", 0.0
    phase = CURRENT_TOOL_LABEL.get(key) or _steps_for(key)[0]
    started = STATUS_STARTED_AT.get(key, now)
    return True, phase, max(0.0, now - started)


def read_live_activity_progress(profile_dir: Path | None = None) -> str:
    """Read-only (<2ms) live progress summary from workspace/upwork.db activity_status if present."""
    db_path = (profile_dir or PROFILE_DIR) / "workspace" / "upwork.db"
    if not db_path.is_file():
        return ""
    con = None
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=0.5)
        row = con.execute(
            "SELECT phase, message, progress_pct FROM activity_status WHERE id = 1"
        ).fetchone()
        if not row:
            return ""
        phase = str(row[0] or "").strip()
        msg = str(row[1] or "").strip()
        pct = int(row[2] or 0)
        if phase.lower() == "idle" and not msg:
            return ""
        pct_part = f" ({pct}%)" if 0 < pct < 100 else ""
        if msg:
            return f"{msg}{pct_part}"
        return f"{phase}{pct_part}" if phase else ""
    except Exception:
        return ""
    finally:
        if con is not None:
            with contextlib.suppress(Exception):
                con.close()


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
        "chat_id": _chat_target(str(chat_id)),
        "text": text,
    }
    thread_id = (metadata or {}).get("thread_id") if isinstance(metadata, dict) else None
    if thread_id:
        send_kwargs["message_thread_id"] = int(thread_id)
    try:
        await bot.send_message(**send_kwargs)
        return True
    except Exception:
        return False
