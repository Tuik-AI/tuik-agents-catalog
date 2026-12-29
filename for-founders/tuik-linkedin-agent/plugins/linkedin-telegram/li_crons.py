"""Cron reminder read/format/mutate helpers (system jobs are read-only)."""

from __future__ import annotations

import contextlib
import json
import os
from typing import Any

from li_config import cron_jobs_file
import li_i18n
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


def find_user_reminder(job_id: str) -> dict[str, Any] | None:
    jid = str(job_id or "").strip()
    if not jid:
        return None
    for job in list_user_reminders():
        if str(job.get("id") or "").strip() == jid:
            return job
    return None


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


def _pause_or_resume(
    target: dict[str, Any],
    action: str,
    jobs: list[dict[str, Any]],
    name: str,
    *,
    lang: str | None = None,
) -> tuple[bool, str]:
    if action == "resume":
        active_count = sum(1 for job in jobs if isinstance(job, dict) and not is_system_cron(job) and is_active_cron(job))
        if not is_active_cron(target) and active_count >= MAX_USER_CRONS:
            return False, li_i18n.t("cron_max_active", lang=lang, max_crons=MAX_USER_CRONS)
        target["enabled"] = True
        target["state"] = "scheduled"
        return True, li_i18n.t("cron_resumed", lang=lang, name=name)
    target["enabled"] = False
    target["state"] = "paused"
    return True, li_i18n.t("cron_paused", lang=lang, name=name)


def mutate_user_reminder(action: str, job_id: str, *, lang: str | None = None) -> tuple[bool, str]:
    path = cron_jobs_file()
    data = load_cron_payload()
    jobs = data.get("jobs") or []
    idx = next((i for i, job in enumerate(jobs) if isinstance(job, dict) and str(job.get("id") or "") == job_id), -1)
    if idx < 0:
        return False, li_i18n.t("cron_not_found", lang=lang)
    target = jobs[idx]
    if is_system_cron(target):
        return False, li_i18n.t("cron_system_locked", lang=lang)
    name = str(target.get("name") or "Reminder").strip()

    if action in {"pause", "resume"}:
        ok, msg = _pause_or_resume(target, action, jobs, name, lang=lang)
        if not ok:
            return False, msg
    elif action == "remove":
        jobs.pop(idx)
        msg = li_i18n.t("cron_removed", lang=lang, name=name)
    else:
        return False, li_i18n.t("cron_unsupported", lang=lang)

    if not _write_cron_payload(path, data):
        return False, li_i18n.t("cron_save_failed", lang=lang)
    return True, msg


def format_reminders_message(*, lang: str | None = None, page: int = 0) -> tuple[str, list[dict[str, Any]]]:
    reminders = list_user_reminders()[:10]
    active_count = sum(1 for reminder in reminders if is_active_cron(reminder))
    if not reminders:
        return li_i18n.t("reminders_empty", lang=lang, max_crons=MAX_USER_CRONS), []
    lines = [li_i18n.t("reminders_header", lang=lang, active=active_count, max_crons=MAX_USER_CRONS)]
    active_badge = li_i18n.t("reminders_active", lang=lang)
    paused_badge = li_i18n.t("reminders_paused", lang=lang)
    for idx, reminder in enumerate(reminders, start=1):
        name = str(reminder.get("name") or "Posting reminder").strip()
        sched = format_schedule_display(reminder.get("schedule_display") or reminder.get("schedule") or "")
        badge = active_badge if is_active_cron(reminder) else paused_badge
        sched_part = f" · {sched}" if sched else ""
        lines.append(f"{idx}. **{name}**{sched_part} · {badge}")
    if len(reminders) > 2:
        clamped = max(0, min(int(page), len(reminders) - 1))
        lines.append(
            li_i18n.t(
                "reminders_page_hint",
                lang=lang,
                idx=clamped + 1,
                page=clamped + 1,
                total=len(reminders),
            )
        )
    lines.append(li_i18n.t("reminders_tap_hint", lang=lang))
    return "\n".join(lines), reminders
