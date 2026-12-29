"""Scheduled reminder listing, formatting, and atomic cron/jobs.json mutations."""

from __future__ import annotations

import contextlib
from datetime import datetime
import hashlib
import importlib
import importlib.util
import json
import logging
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones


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
MAX_USER_CRONS: int = _providers.MAX_USER_CRONS
PROFILE_DIR: Path = _providers.PROFILE_DIR
TUIKBRAIN_PROFILE: str = _providers.TUIKBRAIN_PROFILE

_LOG = logging.getLogger("tuikbrain_telegram.reminders")
_CRON_FILE_LOCK = threading.Lock()
_LIST_REMINDERS_GETTER: Any = None


def set_list_reminders_getter(getter: Any) -> None:
    global _LIST_REMINDERS_GETTER
    _LIST_REMINDERS_GETTER = getter


def _get_reminders() -> list[dict[str, Any]]:
    fn = _LIST_REMINDERS_GETTER() if callable(_LIST_REMINDERS_GETTER) else list_user_reminders
    return fn()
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


def cron_jobs_file() -> Path:
    hermes_home = os.environ.get("HERMES_HOME", "")
    if hermes_home and Path(hermes_home).name == TUIKBRAIN_PROFILE:
        return Path(hermes_home) / "cron" / "jobs.json"
    return PROFILE_DIR / "cron" / "jobs.json"


def is_system_cron(job: dict[str, Any]) -> bool:
    name = str(job.get("name") or "").strip().lower()
    return bool(job.get("no_agent") or job.get("script") or name.startswith("tuikbrain-"))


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
    data = load_cron_payload()
    return [j for j in data.get("jobs", []) if isinstance(j, dict) and not is_system_cron(j)]


def get_configured_timezone() -> str:
    """Return the user-pinned IANA timezone from cron/jobs.json if set, else empty string."""
    data = load_cron_payload()
    for job in data.get("jobs") or []:
        if not isinstance(job, dict):
            continue
        raw_tz = str(job.get("timezone") or "").strip()
        if not raw_tz:
            continue
        with contextlib.suppress(ZoneInfoNotFoundError, ValueError):
            return ZoneInfo(raw_tz).key
    return ""


def is_reminder_active(job: dict[str, Any]) -> bool:
    return bool(job.get("enabled", True)) and str(job.get("state") or "scheduled") != "paused"


def _format_five_part_cron(parts: list[str]) -> str | None:
    if len(parts) != 5 or not parts[0].isdigit() or not parts[1].isdigit():
        return None
    minute, hour, dom, month, dow = parts
    hhmm = f"{int(hour):02d}:{int(minute):02d}"
    if dom == "*" and month == "*":
        if dow == "*":
            return f"Daily at {hhmm}"
        if dow in _CRON_DOW_NAMES:
            return f"{_CRON_DOW_NAMES[dow]} at {hhmm}"
    if month == "*" and dow == "*" and dom.isdigit():
        return f"Monthly on day {int(dom)} at {hhmm}"
    return None


def format_schedule_display(raw_sched: Any) -> str:
    """Convert raw cron expressions like '0 9 * * 5' into human labels."""
    sched = raw_sched.get("display") or raw_sched.get("expr") or "" if isinstance(raw_sched, dict) else raw_sched
    text = str(sched or "").strip()
    if not text:
        return ""
    human = _format_five_part_cron(text.split())
    if human:
        return human
    return f"`{text}`" if ("*" in text or "_" in text) else text


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".jobs.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(data, indent=2) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        raise


def mutate_user_reminder(action: str, job_id: str, *, lang: str | None = None) -> tuple[bool, str]:
    with _CRON_FILE_LOCK:
        path = cron_jobs_file()
        data = load_cron_payload()
        jobs = data.get("jobs") or []
        target_idx = next(
            (i for i, j in enumerate(jobs) if isinstance(j, dict) and str(j.get("id") or "") == job_id),
            -1,
        )
        if target_idx < 0:
            return False, _i18n.t("rem_not_found", lang=lang)
        target = jobs[target_idx]
        if is_system_cron(target):
            return False, _i18n.t("rem_system_locked", lang=lang)
        name = str(target.get("name") or "Reminder").strip()
        if action == "pause":
            target["enabled"] = False
            target["state"] = "paused"
            verb = _i18n.t("rem_paused", lang=lang, name=name)
        elif action == "resume":
            active_user = sum(1 for j in jobs if isinstance(j, dict) and not is_system_cron(j) and is_reminder_active(j))
            if not is_reminder_active(target) and active_user >= MAX_USER_CRONS:
                return False, _i18n.t("rem_max_active", lang=lang, max_crons=MAX_USER_CRONS)
            target["enabled"] = True
            target["state"] = "scheduled"
            verb = _i18n.t("rem_resumed", lang=lang, name=name)
        elif action == "delete":
            jobs.pop(target_idx)
            verb = _i18n.t("rem_removed", lang=lang, name=name)
        else:
            return False, _i18n.t("rem_unsupported", lang=lang)
        data["jobs"] = jobs
        try:
            _write_json_atomic(path, data)
        except OSError as exc:
            _LOG.warning("Could not write reminders file: %s", type(exc).__name__)
            return False, _i18n.t("rem_write_err", lang=lang)
        return True, verb


def render_reminders_view(*, lang: str | None = None) -> str:
    reminders = _get_reminders()
    active_count = sum(1 for r in reminders if is_reminder_active(r))
    if not reminders:
        return _i18n.t("reminders_empty", lang=lang, max_crons=MAX_USER_CRONS)
    lines = [_i18n.t("reminders_header", lang=lang, active=active_count, max_crons=MAX_USER_CRONS, total=len(reminders))]
    active_lbl = _i18n.t("reminders_status_active", lang=lang)
    paused_lbl = _i18n.t("reminders_status_paused", lang=lang)
    for idx, job in enumerate(reminders[:10], start=1):
        name = str(job.get("name") or "Reminder").strip()
        sched = format_schedule_display(job.get("schedule_display") or job.get("schedule") or "")
        status = active_lbl if is_reminder_active(job) else paused_lbl
        sched_part = f" · {sched}" if sched else ""
        lines.append(f"{idx}. **{name}**: {status}{sched_part}")
    lines.append(_i18n.t("reminders_tap_hint", lang=lang))
    return "\n".join(lines)


def truncate_button_label(name: str, limit: int = 24) -> str:
    clean = " ".join(str(name or "").split()).strip()
    if len(clean) <= limit:
        return clean
    cut = clean[: limit - 1]
    if " " in cut and cut.rfind(" ") >= 8:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,.:;-") + "…"


def build_reminder_button_rows(
    text: str,
    *,
    page: int = 0,
    lang: str | None = None,
) -> list[list[dict[str, str]]]:
    """Build reminder controls strictly capped at <= 4 buttons per view (paginated when > 2)."""
    if not text.startswith(_i18n.all_prefixes("reminders_header_prefix")):
        return []
    valid_jobs = [
        (idx, job)
        for idx, job in enumerate(_get_reminders()[:10], start=1)
        if str(job.get("id") or "").strip()
    ]
    if not valid_jobs:
        return []
    pause_p = _i18n.t("btn_pause_prefix", lang=lang)
    resume_p = _i18n.t("btn_resume_prefix", lang=lang)
    remove_lbl = _i18n.t("btn_remove", lang=lang)

    def _job_row(idx: int, job: dict[str, Any]) -> list[dict[str, str]]:
        jid = str(job.get("id") or "").strip()
        short_name = truncate_button_label(str(job.get("name") or f"#{idx}"), 22)
        if is_reminder_active(job):
            toggle = {"text": f"{pause_p}{short_name}", "callback_data": f"tb:cr:p:{jid}"}
        else:
            toggle = {"text": f"{resume_p}{short_name}", "callback_data": f"tb:cr:r:{jid}"}
        return [toggle, {"text": remove_lbl, "callback_data": f"tb:cr:d:{jid}"}]

    if len(valid_jobs) <= 2:
        return [_job_row(idx, job) for idx, job in valid_jobs]

    total = len(valid_jobs)
    cur = max(0, min(int(page), total - 1))
    idx, job = valid_jobs[cur]
    rows: list[list[dict[str, str]]] = [_job_row(idx, job)]
    nav_row: list[dict[str, str]] = []
    if cur > 0:
        nav_row.append({"text": f"{_i18n.t('btn_prev', lang=lang)} ({cur}/{total})", "callback_data": f"tb:cr_p:{cur - 1}"})
    if cur + 1 < total:
        nav_row.append({"text": f"{_i18n.t('btn_next', lang=lang)} ({cur + 2}/{total})", "callback_data": f"tb:cr_p:{cur + 1}"})
    if nav_row:
        rows.append(nav_row)
    return rows


_TZ_ALIASES: dict[str, str] = {
    "utc": "UTC",
    "gmt": "UTC",
    "z": "UTC",
    "pt": "America/Los_Angeles",
    "pst": "America/Los_Angeles",
    "pdt": "America/Los_Angeles",
    "pacific": "America/Los_Angeles",
    "los angeles": "America/Los_Angeles",
    "la": "America/Los_Angeles",
    "sf": "America/Los_Angeles",
    "san francisco": "America/Los_Angeles",
    "seattle": "America/Los_Angeles",
    "vancouver": "America/Vancouver",
    "mt": "America/Denver",
    "mst": "America/Denver",
    "mdt": "America/Denver",
    "mountain": "America/Denver",
    "denver": "America/Denver",
    "phoenix": "America/Phoenix",
    "ct": "America/Chicago",
    "cst": "America/Chicago",
    "cdt": "America/Chicago",
    "central": "America/Chicago",
    "chicago": "America/Chicago",
    "dallas": "America/Chicago",
    "austin": "America/Chicago",
    "monterrey": "America/Monterrey",
    "tampico": "America/Monterrey",
    "mexico city": "America/Mexico_City",
    "et": "America/New_York",
    "est": "America/New_York",
    "edt": "America/New_York",
    "eastern": "America/New_York",
    "new york": "America/New_York",
    "nyc": "America/New_York",
    "boston": "America/New_York",
    "miami": "America/New_York",
    "toronto": "America/Toronto",
    "sao paulo": "America/Sao_Paulo",
    "brazil": "America/Sao_Paulo",
    "buenos aires": "America/Argentina/Buenos_Aires",
    "uk": "Europe/London",
    "britain": "Europe/London",
    "london": "Europe/London",
    "bst": "Europe/London",
    "dublin": "Europe/Dublin",
    "lisbon": "Europe/Lisbon",
    "cet": "Europe/Berlin",
    "cest": "Europe/Berlin",
    "central europe": "Europe/Berlin",
    "europe": "Europe/Berlin",
    "berlin": "Europe/Berlin",
    "paris": "Europe/Paris",
    "amsterdam": "Europe/Amsterdam",
    "madrid": "Europe/Madrid",
    "rome": "Europe/Rome",
    "milan": "Europe/Rome",
    "zurich": "Europe/Zurich",
    "vienna": "Europe/Vienna",
    "brussels": "Europe/Brussels",
    "stockholm": "Europe/Stockholm",
    "warsaw": "Europe/Warsaw",
    "eet": "Europe/Athens",
    "athens": "Europe/Athens",
    "helsinki": "Europe/Helsinki",
    "bucharest": "Europe/Bucharest",
    "istanbul": "Europe/Istanbul",
    "dubai": "Asia/Dubai",
    "abu dhabi": "Asia/Dubai",
    "gulf": "Asia/Dubai",
    "gst": "Asia/Dubai",
    "riyadh": "Asia/Riyadh",
    "tel aviv": "Asia/Jerusalem",
    "jerusalem": "Asia/Jerusalem",
    "cairo": "Africa/Cairo",
    "johannesburg": "Africa/Johannesburg",
    "lagos": "Africa/Lagos",
    "india": "Asia/Kolkata",
    "ist": "Asia/Kolkata",
    "mumbai": "Asia/Kolkata",
    "delhi": "Asia/Kolkata",
    "bangalore": "Asia/Kolkata",
    "bengaluru": "Asia/Kolkata",
    "kolkata": "Asia/Kolkata",
    "bangkok": "Asia/Bangkok",
    "jakarta": "Asia/Jakarta",
    "singapore": "Asia/Singapore",
    "sgt": "Asia/Singapore",
    "hong kong": "Asia/Hong_Kong",
    "hk": "Asia/Hong_Kong",
    "hkt": "Asia/Hong_Kong",
    "shanghai": "Asia/Shanghai",
    "beijing": "Asia/Shanghai",
    "china": "Asia/Shanghai",
    "taipei": "Asia/Taipei",
    "tokyo": "Asia/Tokyo",
    "japan": "Asia/Tokyo",
    "jst": "Asia/Tokyo",
    "seoul": "Asia/Seoul",
    "korea": "Asia/Seoul",
    "kst": "Asia/Seoul",
    "sydney": "Australia/Sydney",
    "melbourne": "Australia/Melbourne",
    "aest": "Australia/Sydney",
    "aedt": "Australia/Sydney",
    "auckland": "Pacific/Auckland",
    "new zealand": "Pacific/Auckland",
    "nz": "Pacific/Auckland",
}

_UTC_OFFSET_RE = re.compile(r"^(?:utc|gmt)\s*([+-])\s*(\d{1,2})(?::(00|30|45))?$", re.IGNORECASE)
_HALF_HOUR_ZONES: dict[tuple[str, int, str], str] = {
    ("+", 5, "30"): "Asia/Kolkata",
    ("+", 5, "45"): "Asia/Kathmandu",
    ("+", 9, "30"): "Australia/Adelaide",
    ("-", 3, "30"): "America/St_Johns",
    ("+", 3, "30"): "Asia/Tehran",
    ("+", 4, "30"): "Asia/Kabul",
    ("+", 6, "30"): "Asia/Yangon",
}
_IANA_LOWER_MAP: dict[str, str] | None = None


def _iana_lower_lookup() -> dict[str, str]:
    global _IANA_LOWER_MAP
    if _IANA_LOWER_MAP is None:
        _IANA_LOWER_MAP = {z.lower(): z for z in available_timezones()}
    return _IANA_LOWER_MAP


def resolve_timezone_input(raw: str) -> str | None:
    """Resolve an IANA name, major city/abbreviation, or UTC/GMT offset into a valid IANA zone."""
    cleaned = " ".join((raw or "").strip().split())
    if not cleaned:
        return None
    low = cleaned.lower()

    alias = _TZ_ALIASES.get(low)
    if alias:
        return ZoneInfo(alias).key

    # Direct or case-insensitive IANA match (allow space -> underscore like "America/New York")
    iana_cand = cleaned.replace(" ", "_")
    try:
        return ZoneInfo(iana_cand).key
    except (ZoneInfoNotFoundError, ValueError):
        pass
    ci_hit = _iana_lower_lookup().get(iana_cand.lower())
    if ci_hit:
        return ZoneInfo(ci_hit).key

    m = _UTC_OFFSET_RE.match(cleaned)
    if m:
        sign, hours_s, mins = m.group(1), m.group(2), m.group(3) or "00"
        hours = int(hours_s)
        if mins != "00":
            half = _HALF_HOUR_ZONES.get((sign, hours, mins))
            return ZoneInfo(half).key if half else None
        if hours == 0:
            return "UTC"
        # POSIX Etc/GMT sign is inverted relative to ISO UTC offsets (UTC+2 == Etc/GMT-2).
        if (sign == "+" and hours <= 14) or (sign == "-" and hours <= 12):
            etc_sign = "-" if sign == "+" else "+"
            cand = f"Etc/GMT{etc_sign}{hours}"
            with contextlib.suppress(ZoneInfoNotFoundError, ValueError):
                return ZoneInfo(cand).key
    return None


def _compute_cron_next_run_iso(expr: str, tz_name: str) -> str | None:
    try:
        from croniter import croniter

        tz = ZoneInfo(tz_name)
        now_local = datetime.now(tz)
        nxt = croniter(expr, now_local).get_next(datetime)
        if nxt.tzinfo is None:
            nxt = nxt.replace(tzinfo=tz)
        return nxt.isoformat()
    except Exception:
        return None


def set_cron_timezone(raw_tz: str, *, lang: str | None = None) -> tuple[bool, str, int]:
    """Pin an IANA timezone across cron-scheduled jobs in cron/jobs.json atomically."""
    canonical = resolve_timezone_input(raw_tz)
    if not canonical:
        return False, _i18n.t("tz_invalid_err", lang=lang), 0

    with _CRON_FILE_LOCK:
        path = cron_jobs_file()
        data = load_cron_payload()
        jobs = data.get("jobs") or []
        updated = 0
        for job in jobs:
            if not isinstance(job, dict):
                continue
            sched = job.get("schedule")
            if not isinstance(sched, dict):
                continue
            kind = str(sched.get("kind") or "").lower()
            expr = str(sched.get("expr") or "").strip()
            if kind == "cron" or expr:
                job["timezone"] = canonical
                if expr:
                    recomputed = _compute_cron_next_run_iso(expr, canonical)
                    if recomputed:
                        job["next_run_at"] = recomputed
                updated += 1
        data["jobs"] = jobs
        data["updated_at"] = datetime.now(ZoneInfo(canonical)).isoformat()
        try:
            _write_json_atomic(path, data)
        except OSError as exc:
            _LOG.warning("Could not update cron timezone: %s", type(exc).__name__)
            return False, _i18n.t("tz_save_err", lang=lang), 0
        return True, canonical, updated
