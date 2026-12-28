"""Curated multilingual Telegram cards for Parenting Agent (Nina)."""

from __future__ import annotations

import contextlib
import json
from typing import Any

from . import _constants  # noqa: F401
from . import _i18n as i18n

import parenting_blw as blw
import parenting_milk as milk
import parenting_store as store

from ._constants import (
    HEX12_LEAK_RE,
    MAX_USER_CRONS,
    REMINDERS_COUNT_RE,
    cron_jobs_file,
)


def build_welcome_text(lang: str = "") -> str:
    return i18n.t("welcome", i18n.resolve_lang(lang))


def build_help_text(lang: str = "") -> str:
    return i18n.t("help", i18n.resolve_lang(lang))


def welcome_rows(lang: str = "") -> list[list[dict[str, str]]]:
    loc = i18n.resolve_lang(lang)
    return [
        [
            {"text": i18n.t("btn_sleep", loc), "callback_data": "pa:act:sleep"},
            {"text": i18n.t("btn_solids", loc), "callback_data": "pa:act:solids"},
        ],
        [
            {"text": i18n.t("btn_milk", loc), "callback_data": "pa:act:milk"},
            {"text": i18n.t("btn_log", loc), "callback_data": "pa:act:log"},
        ],
    ]


def _format_parent_lines(parent: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    bits = [
        f"**{parent['name']}**" if parent.get("name") else "",
        str(parent["role"]) if parent.get("role") else "",
        f"lang: `{parent['language']}`" if parent.get("language") else "",
        f"clock: `{parent['timezone']}`" if parent.get("timezone") else "",
    ]
    parent_bits = [b for b in bits if b]
    if parent_bits:
        lines.append("• **Parent:** " + " · ".join(parent_bits))
    if parent.get("expecting"):
        due = f" (due {parent['due_date']})" if parent.get("due_date") else ""
        lines.append(f"• **Baby on the way:** Yes{due}")
    if parent.get("household"):
        lines.append(f"• **Home:** {parent['household']}")
    if parent.get("goal"):
        lines.append(f"• **Focus:** {parent['goal']}")
    return lines


def _format_children_lines(children: list[dict[str, Any]]) -> list[str]:
    if not children:
        return ["\nI don't have your little ones' names or ages saved yet 💛 Just mention them whenever we chat and I'll remember."]
    lines = ["\n**Kids:**"]
    for child in children:
        age_part = f" ({child['age']})" if child.get("age") else ""
        extras: list[str] = []
        if child.get("allergies"):
            extras.append("allergies: " + ", ".join(child["allergies"]))
        if child.get("feeding_type"):
            extras.append(child["feeding_type"])
        suffix = f" · {' · '.join(extras)}" if extras else ""
        lines.append(f"• **{child.get('name', 'Child')}**{age_part}{suffix}")
    return lines


def build_family_card(lang: str = "") -> tuple[str, list[list[dict[str, str]]]]:
    loc = i18n.resolve_lang(lang)
    state = store.load_family_state()
    parent = state.get("parent") or {}
    children = state.get("children") or []
    notes = state.get("notes") or []

    lines = [i18n.t("family_title", loc) + "\n"]
    lines.extend(_format_parent_lines(parent))
    lines.extend(_format_children_lines(children))
    if notes:
        lines.append("\n**Saved notes:**")
        lines.extend(f"• {note.get('text', '')}" for note in notes[-5:])
    lines.append("\nTell me anytime if something changed or if you want me to forget a note 🤍")
    return "\n".join(lines), []


def build_log_card(limit: int = 8, lang: str = "") -> tuple[str, list[list[dict[str, str]]]]:
    loc = i18n.resolve_lang(lang)
    entries = store.query_daily_logs(limit=limit)
    lines = [i18n.t("log_title", loc) + "\n"]
    if not entries:
        lines.append(
            "Nothing logged yet 🤍 Send me a quick text, photo, or voice note whenever your hands are free, like:\n"
            '• *"Fed 120ml at 7am and napped 45 minutes"*\n'
            '• *"Make a sitter handoff sheet for tonight"*'
        )
    else:
        for entry in entries:
            cat = str(entry.get("category") or "note").replace("_", " ").capitalize()
            child = f" ({entry['child_name']})" if entry.get("child_name") else ""
            when = str(entry.get("happened_at") or "")[:16].replace("T", " ")
            lines.append(f"• **{cat}**{child} · `{when}`: {entry.get('summary', '')}")

    buttons = [
        [
            {"text": i18n.t("btn_handoff_pdf", loc), "callback_data": "pa:act:handoff_pdf"},
            {"text": i18n.t("btn_visit_pdf", loc), "callback_data": "pa:act:visit_pdf"},
        ],
    ]
    return "\n".join(lines), buttons


def build_solids_card(lang: str = "") -> tuple[str, list[list[dict[str, str]]]]:
    loc = i18n.resolve_lang(lang)
    prog = blw.get_blw_progress()
    lines = [i18n.t("solids_title", loc) + "\n"]
    lines.append(
        f"• **Progress ({prog['childName']}):** {prog['foodsTriedCount']}/{prog['totalDatasetFoods']} foods tried · "
        f"{prog['allergensClearedCount']}/{prog['totalDatasetAllergens']} top allergens cleared"
    )
    if prog["loved"]:
        lines.append("• **Loved:** " + ", ".join(prog["loved"][:8]))
    if prog["rejectionLog"]:
        rej = ", ".join(f"{r['name']} ({r['rejections']}x)" for r in prog["rejectionLog"][:6])
        lines.append(f"• **Retry list (rejected):** {rej}")
    if prog["reactions"]:
        rx = ", ".join(r["name"] for r in prog["reactions"][:6])
        lines.append(f"• **Flagged reactions:** {rx}")
    if prog["foodsTriedCount"] == 0:
        lines.append(
            "\nTell me a food your baby tried (or snap a photo of how you cut it) and I'll check safety and track progress for you 💛"
        )

    buttons = [
        [
            {"text": i18n.t("btn_blw_pdf", loc), "callback_data": "pa:act:blw_pdf"},
            {"text": i18n.t("btn_blw_cut", loc), "callback_data": "pa:act:blw_cut"},
        ],
        [
            {"text": i18n.t("btn_blw_web", loc), "url": i18n.BLW_WEB_URL},
        ],
    ]
    return "\n".join(lines), buttons


def build_milk_card(lang: str = "") -> tuple[str, list[list[dict[str, str]]]]:
    loc = i18n.resolve_lang(lang)
    audit = milk.audit_stash()
    summ = audit.get("summary") or {}
    bags = audit.get("bags") or []

    lines = [i18n.t("milk_title", loc) + "\n"]
    if not bags:
        lines.append(
            "No milk bags saved in your stash yet 🍼\n\n"
            'Tell me something like *"Pumped 5 oz into the fridge today"* (or paste a CSV of your bags) and I will track expiry dates and oldest-first feeding order for you.'
        )
    else:
        lines.append(
            f"• **Usable stash:** {audit.get('totalSafeOz', 0)} oz ({audit.get('totalSafeMl', 0)} mL) across {len(bags)} bag(s)"
        )
        lines.append(
            f"• **Status:** {summ.get('safe', 0)} safe · {summ.get('soon', 0)} use soon (<72h) · "
            f"{summ.get('expiring', 0)} expiring (<24h) · {summ.get('expired', 0)} expired"
        )
        if audit.get("expiringSoonAlert"):
            lines.append(f"• ⚠️ **Use first:** {audit['expiringSoonAlert']}")
        for bag in bags[:6]:
            tag = {"expired": "🔴", "expiring": "🟠", "soon": "🟡", "safe": "🟢"}.get(bag["urgency"], "⚪")
            lines.append(f"  {tag} **{bag['id']}** ({bag['volumeOz']} oz, {bag['location']}, pumped {bag['pumpDate']})")

    buttons = [
        [
            {"text": i18n.t("btn_milk_add", loc), "callback_data": "pa:act:milk_add"},
            {"text": i18n.t("btn_milk_pdf", loc), "callback_data": "pa:act:milk_pdf"},
        ],
        [
            {"text": i18n.t("btn_milk_web", loc), "url": i18n.MILKDROP_WEB_URL},
        ],
    ]
    return "\n".join(lines), buttons


def list_user_reminders() -> list[dict[str, Any]] | None:
    jobs = store.load_cron_jobs(cron_jobs_file())
    if jobs is None:
        return None
    return [job for job in jobs if not str(job.get("name", "")).startswith("system_")]


def _read_jobs_document() -> dict[str, Any] | None:
    path = cron_jobs_file()
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) and isinstance(data.get("jobs"), list) else None


def mutate_user_reminder(op: str, job_id: str) -> tuple[bool, str]:
    data = _read_jobs_document()
    if data is None:
        return False, "I couldn't read your reminders right now."
    if op == "resume":
        active_other = sum(
            1
            for job in data["jobs"]
            if isinstance(job, dict)
            and str(job.get("id") or "") != str(job_id)
            and job.get("enabled", True) is not False
            and not str(job.get("name", "")).startswith("system_")
        )
        if active_other >= MAX_USER_CRONS:
            return False, f"You already have {MAX_USER_CRONS} active reminders. Pause or delete one first."
    new_jobs: list[dict[str, Any]] = []
    target_name = ""
    found = False
    for job in data["jobs"]:
        if not isinstance(job, dict):
            continue
        if str(job.get("id") or "") == str(job_id):
            found = True
            target_name = str(job.get("name") or "Reminder")
            if op == "remove":
                continue
            if op in {"pause", "resume"}:
                job["enabled"] = op == "resume"
        new_jobs.append(job)
    if not found:
        return False, "Reminder not found."
    data["jobs"] = store.scrub_payload(new_jobs)
    with contextlib.suppress(Exception):
        store.atomic_write_json(cron_jobs_file(), data)
        verb = {"pause": "Paused", "resume": "Resumed", "remove": "Deleted"}.get(op, "Updated")
        return True, f"{verb} **{target_name}**."
    return False, "Could not update that reminder right now."


def _schedule_label(job: dict[str, Any]) -> str:
    schedule = job.get("schedule")
    if isinstance(schedule, dict):
        return str(schedule.get("display") or schedule.get("expr") or "scheduled")
    return str(schedule or "scheduled")


def format_reminders_message(lang: str = "") -> tuple[str, list[list[dict[str, str]]]]:
    loc = i18n.resolve_lang(lang)
    rems = list_user_reminders()
    if rems is None:
        return (
            f"⚠️ {i18n.t('rem_title', loc)}**\n\nI couldn't read your saved reminders right now. "
            "Nothing was changed, please try again in a moment.",
            [],
        )
    lines = [f"{i18n.t('rem_title', loc)} ({len(rems)}/{MAX_USER_CRONS} used)**\n"]
    buttons: list[list[dict[str, str]]] = []
    if not rems:
        lines.append(
            "You don't have any reminders set up yet 💛\n\n"
            "**Examples you can ask me:**\n"
            '• *"Check my milk stash every morning at 8am and alert me if a bag is expiring soon"*\n'
            '• *"Remind me every Sunday at 6pm to plan family dinners and groceries"*\n'
            f"\n*(You can keep up to {MAX_USER_CRONS} active reminders.)*"
        )
        return "\n".join(lines), buttons

    for idx, job in enumerate(rems[:MAX_USER_CRONS], start=1):
        job_id = str(job.get("id") or "")
        name = HEX12_LEAK_RE.sub("", str(job.get("name") or f"Reminder #{idx}")).strip()
        status = "🟢 Active" if job.get("enabled", True) is not False else "⏸ Paused"
        lines.append(f"{idx}. **{name}**: `{_schedule_label(job)}` ({status})")
        if job_id:
            toggle = (
                {"text": f"⏸ Pause #{idx}", "callback_data": f"rem_pause:{job_id}"}
                if job.get("enabled", True) is not False
                else {"text": f"▶️ Resume #{idx}", "callback_data": f"rem_resume:{job_id}"}
            )
            buttons.append([toggle, {"text": f"🗑 Delete #{idx}", "callback_data": f"rem_del:{job_id}"}])
    return "\n".join(lines), buttons


def curated_rows_for(text: str, lang: str = "") -> list[list[dict[str, str]]] | None:
    low = (text or "").strip().lower()
    if not low:
        return None
    if any(low.startswith(m) for m in i18n.all_markers_for("welcome")):
        return welcome_rows(lang)
    if any(m in low for m in i18n.all_markers_for("family_title")):
        return []
    if any(m in low for m in i18n.all_markers_for("log_title")):
        return build_log_card(lang=lang)[1]
    if any(m in low for m in i18n.all_markers_for("solids_title")):
        return build_solids_card(lang=lang)[1]
    if any(m in low for m in i18n.all_markers_for("milk_title")):
        return build_milk_card(lang=lang)[1]
    if any(m in low for m in i18n.all_markers_for("rem_title")) and REMINDERS_COUNT_RE.search(low):
        return format_reminders_message(lang=lang)[1]
    return None
