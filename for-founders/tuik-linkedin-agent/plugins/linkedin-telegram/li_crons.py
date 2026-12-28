"""Cron reminder read/format/mutate helpers (system jobs are read-only)."""

from __future__ import annotations

import contextlib
import json
import os
from typing import Any

from li_config import cron_jobs_file
from li_rules import MAX_USER_CRONS, is_active_cron, is_system_cron

_CRON_DOW_NAMES = {
    "0": "Sundays",
    "7": "Sundays",
    "1": "Mondays",
    "2": "Tuesdays",
    "3": "Wednesdays",
    "4": "Thursdays",
    "5": "Fridays",
    "6": "Saturdays",
    "1-5": "Weekdays",
    "0,6": "Weekends",
    "6,0": "Weekends",
}


def load_cron_payload() -> dict[str, Any]:
    path = cron_jobs_file()
    if not path.exists():
        return {"jobs": []}
    with contextlib.suppress(OSError, ValueError):
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("jobs"), list):
            return data
    return {"jobs": []}


def list_user_reminders() -> list[dict[str, Any]]:
    return [job for job in load_cron_payload().get("jobs", []) if isinstance(job, dict) and not is_system_cron(job)]


def format_schedule_display(raw_sched: Any) -> str:
    sched = raw_sched
    if isinstance(sched, dict):
        sched = sched.get("display") or sched.get("expr") or ""
    text = str(sched or "").strip()
    if not text:
        return ""
    parts = text.split()
    if len(parts) == 5 and parts[0].isdigit() and parts[1].isdigit():
        minute, hour, dom, month, dow = parts
        hhmm = f"{int(hour):02d}:{int(minute):02d}"
        if dom == "*" and month == "*":
            if dow == "*":
                return f"Daily at {hhmm}"
            if dow in _CRON_DOW_NAMES:
                return f"{_CRON_DOW_NAMES[dow]} at {hhmm}"
        if month == "*" and dow == "*" and dom.isdigit():
            return f"Monthly on day {int(dom)} at {hhmm}"
    if "*" in text or "_" in text:
        return f"`{text}`"
    return text


def _write_cron_payload(path: Any, data: dict[str, Any]) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(data, indent=2))
        tmp.replace(path)
    except OSError:
        return False
    return True


def _pause_or_resume(target: dict[str, Any], action: str, jobs: list[dict[str, Any]], name: str) -> tuple[bool, str]:
    if action == "resume":
        active_count = sum(1 for job in jobs if isinstance(job, dict) and not is_system_cron(job) and is_active_cron(job))
        if not is_active_cron(target) and active_count >= MAX_USER_CRONS:
            return False, f"You already have {MAX_USER_CRONS}/{MAX_USER_CRONS} active reminders. Pause or remove one first."
        target["enabled"] = True
        target["state"] = "scheduled"
        return True, f"Resumed '{name}'."
    target["enabled"] = False
    target["state"] = "paused"
    return True, f"Paused '{name}'."


def mutate_user_reminder(action: str, job_id: str) -> tuple[bool, str]:
    path = cron_jobs_file()
    data = load_cron_payload()
    jobs = data.get("jobs") or []
    idx = next((i for i, job in enumerate(jobs) if isinstance(job, dict) and str(job.get("id") or "") == job_id), -1)
    if idx < 0:
        return False, "That reminder wasn't found."
    target = jobs[idx]
    if is_system_cron(target):
        return False, "Built-in background jobs can't be modified here."
    name = str(target.get("name") or "Reminder").strip()

    if action in {"pause", "resume"}:
        ok, msg = _pause_or_resume(target, action, jobs, name)
        if not ok:
            return False, msg
    elif action == "remove":
        jobs.pop(idx)
        msg = f"Removed '{name}'."
    else:
        return False, "Unsupported reminder action."

    if not _write_cron_payload(path, data):
        return False, "Couldn't update that reminder right now."
    return True, msg


def format_reminders_message() -> tuple[str, list[dict[str, Any]]]:
    reminders = list_user_reminders()
    active_count = sum(1 for reminder in reminders if is_active_cron(reminder))
    if not reminders:
        return (
            f"⏰ **Your LinkedIn Reminders (0/{MAX_USER_CRONS} active)**\n\n"
            "You don't have any posting reminders yet.\n\n"
            "Just ask in plain English. For example:\n"
            '• "Send me 3 post ideas every Monday at 8:30 AM"\n'
            '• "Remind me every Thursday at 9 AM to draft next week\'s post"'
        ), []
    lines = [f"⏰ **Your LinkedIn Reminders ({active_count}/{MAX_USER_CRONS} active)**\n"]
    for idx, reminder in enumerate(reminders[:10], start=1):
        name = str(reminder.get("name") or "Posting reminder").strip()
        sched = format_schedule_display(reminder.get("schedule_display") or reminder.get("schedule") or "")
        badge = "🟢 Active" if is_active_cron(reminder) else "⏸ Paused"
        sched_part = f" · {sched}" if sched else ""
        lines.append(f"{idx}. **{name}**{sched_part} · {badge}")
    lines.append("\nTap a button below, or use `/reminders pause 1` / `/reminders remove 1`.")
    return "\n".join(lines), reminders[:10]
