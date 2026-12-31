"""Curated multilingual Telegram cards and Decision API buttons for Parenting Agent."""

from __future__ import annotations

import contextlib
import json
from typing import Any

from . import _constants  # noqa: F401
from . import _i18n as i18n
from . import _leak_audit
from . import decision_api

import parenting_blw as blw
import parenting_milk as milk
import parenting_store as store

from ._constants import (
    HEX12_LEAK_RE,
    MAX_USER_CRONS,
    SUPPRESSED_MODE_FOR_PROMPT,
    cron_jobs_file,
)

MAX_INLINE_BUTTONS = 4


def cap_rows(rows: list[list[dict[str, str]]] | None, limit: int = MAX_INLINE_BUTTONS) -> list[list[dict[str, str]]]:
    """Hard-cap inline keyboard rows at `limit` total buttons."""
    if not rows:
        return []
    capped: list[list[dict[str, str]]] = []
    count = 0
    for row in rows:
        if count >= limit:
            break
        kept: list[dict[str, str]] = []
        for btn in row:
            if count >= limit:
                break
            kept.append(btn)
            count += 1
        if kept:
            capped.append(kept)
    return capped


def build_welcome_text(lang: str = "") -> str:
    return i18n.t("welcome", i18n.resolve_lang(lang))


def build_help_text(lang: str = "") -> str:
    return i18n.t("help", i18n.resolve_lang(lang))


def welcome_rows(lang: str = "") -> list[list[dict[str, str]]]:
    loc = i18n.resolve_lang(lang)
    return cap_rows([
        [
            {"text": i18n.t("btn_sleep", loc), "callback_data": "pa:act:sleep"},
            {"text": i18n.t("btn_solids", loc), "callback_data": "pa:act:solids"},
        ],
        [
            {"text": i18n.t("btn_milk", loc), "callback_data": "pa:act:milk"},
            {"text": i18n.t("btn_log", loc), "callback_data": "pa:act:log"},
        ],
    ])


def _format_parent_lines(parent: dict[str, Any], loc: str) -> list[str]:
    lines: list[str] = []
    bits = [
        f"**{parent['name']}**" if parent.get("name") else "",
        str(parent["role"]) if parent.get("role") else "",
        f"{i18n.t('family_lang_label', loc)}: {parent['language']}" if parent.get("language") else "",
        f"{i18n.t('family_tz_label', loc)}: {parent['timezone']}" if parent.get("timezone") else "",
    ]
    parent_bits = [b for b in bits if b]
    if parent_bits:
        lines.append(f"• **{i18n.t('family_parent_label', loc)}:** " + " · ".join(parent_bits))
    if parent.get("expecting"):
        due = i18n.t("family_due", loc).format(date=parent["due_date"]) if parent.get("due_date") else ""
        lines.append(i18n.t("family_expecting", loc).format(due=due))
    if parent.get("household"):
        lines.append(f"• **{i18n.t('family_home_label', loc)}:** {parent['household']}")
    if parent.get("goal"):
        lines.append(f"• **{i18n.t('family_focus_label', loc)}:** {parent['goal']}")
    return lines


def _format_children_lines(children: list[dict[str, Any]], loc: str) -> list[str]:
    if not children:
        return [i18n.t("family_no_kids", loc)]
    lines = [i18n.t("family_kids_label", loc)]
    default_child = i18n.t("family_child_default", loc)
    allergy_lbl = i18n.t("family_allergies_label", loc)
    for child in children:
        age_part = f" ({child['age']})" if child.get("age") else ""
        extras: list[str] = []
        if child.get("allergies"):
            extras.append(f"{allergy_lbl}: " + ", ".join(child["allergies"]))
        if child.get("feeding_type"):
            extras.append(str(child["feeding_type"]))
        suffix = f" · {' · '.join(extras)}" if extras else ""
        lines.append(f"• **{child.get('name', default_child)}**{age_part}{suffix}")
    return lines


def build_family_card(lang: str = "") -> tuple[str, list[list[dict[str, str]]]]:
    loc = i18n.resolve_lang(lang)
    state = store.load_family_state()
    parent = state.get("parent") or {}
    children = state.get("children") or []
    notes = state.get("notes") or []

    lines = [i18n.t("family_title", loc) + "\n"]
    lines.extend(_format_parent_lines(parent, loc))
    lines.extend(_format_children_lines(children, loc))
    if notes:
        lines.append(i18n.t("family_notes_label", loc))
        lines.extend(f"• {note.get('text', '')}" for note in notes[-5:])
    lines.append(i18n.t("family_footer", loc))
    return "\n".join(lines), []


def build_log_card(limit: int = 8, lang: str = "") -> tuple[str, list[list[dict[str, str]]]]:
    loc = i18n.resolve_lang(lang)
    entries = store.query_daily_logs(limit=limit)
    lines = [i18n.t("log_title", loc) + "\n"]
    if not entries:
        lines.append(i18n.t("log_empty", loc))
    else:
        for entry in entries:
            cat = str(entry.get("category") or "note").replace("_", " ").capitalize()
            child = f" ({entry['child_name']})" if entry.get("child_name") else ""
            when = str(entry.get("happened_at") or "")[:16].replace("T", " ")
            lines.append(f"• **{cat}**{child} · {when}: {entry.get('summary', '')}")

    buttons = cap_rows([
        [
            {"text": i18n.t("btn_handoff_pdf", loc), "callback_data": "pa:act:handoff_pdf"},
            {"text": i18n.t("btn_visit_pdf", loc), "callback_data": "pa:act:visit_pdf"},
        ],
    ])
    return "\n".join(lines), buttons


def build_solids_card(lang: str = "") -> tuple[str, list[list[dict[str, str]]]]:
    loc = i18n.resolve_lang(lang)
    prog = blw.get_blw_progress()
    lines = [i18n.t("solids_title", loc) + "\n"]
    lines.append(
        i18n.t("solids_progress", loc).format(
            child=prog["childName"],
            tried=prog["foodsTriedCount"],
            total_foods=prog["totalDatasetFoods"],
            cleared=prog["allergensClearedCount"],
            total_allergens=prog["totalDatasetAllergens"],
        )
    )
    if prog["loved"]:
        lines.append(i18n.t("solids_loved", loc).format(items=", ".join(prog["loved"][:8])))
    if prog["rejectionLog"]:
        rej = ", ".join(f"{r['name']} ({r['rejections']}x)" for r in prog["rejectionLog"][:6])
        lines.append(i18n.t("solids_retry", loc).format(items=rej))
    if prog["reactions"]:
        rx = ", ".join(r["name"] for r in prog["reactions"][:6])
        lines.append(i18n.t("solids_reactions", loc).format(items=rx))
    if prog["foodsTriedCount"] == 0:
        lines.append(i18n.t("solids_empty_hint", loc))

    buttons = cap_rows([
        [
            {"text": i18n.t("btn_blw_pdf", loc), "callback_data": "pa:act:blw_pdf"},
            {"text": i18n.t("btn_blw_cut", loc), "callback_data": "pa:act:blw_cut"},
        ],
        [
            {"text": i18n.t("btn_blw_web", loc), "url": i18n.BLW_WEB_URL},
        ],
    ])
    return "\n".join(lines), buttons


def build_milk_card(lang: str = "") -> tuple[str, list[list[dict[str, str]]]]:
    loc = i18n.resolve_lang(lang)
    audit = milk.audit_stash()
    summ = audit.get("summary") or {}
    bags = audit.get("bags") or []

    lines = [i18n.t("milk_title", loc) + "\n"]
    if not bags:
        lines.append(i18n.t("milk_empty", loc))
    else:
        lines.append(
            i18n.t("milk_usable", loc).format(
                oz=audit.get("totalSafeOz", 0),
                ml=audit.get("totalSafeMl", 0),
                count=len(bags),
            )
        )
        lines.append(
            i18n.t("milk_status", loc).format(
                safe=summ.get("safe", 0),
                soon=summ.get("soon", 0),
                expiring=summ.get("expiring", 0),
                expired=summ.get("expired", 0),
            )
        )
        if audit.get("expiringSoonAlert"):
            lines.append(i18n.t("milk_use_first", loc).format(alert=audit["expiringSoonAlert"]))
        for bag in bags[:6]:
            tag = {"expired": "🔴", "expiring": "🟠", "soon": "🟡", "safe": "🟢"}.get(bag["urgency"], "⚪")
            lines.append(
                i18n.t("milk_bag_line", loc).format(
                    tag=tag,
                    id=bag["id"],
                    oz=bag["volumeOz"],
                    loc=bag["location"],
                    date=bag["pumpDate"],
                )
            )

    buttons = cap_rows([
        [
            {"text": i18n.t("btn_milk_add", loc), "callback_data": "pa:act:milk_add"},
            {"text": i18n.t("btn_milk_pdf", loc), "callback_data": "pa:act:milk_pdf"},
        ],
        [
            {"text": i18n.t("btn_milk_web", loc), "url": i18n.MILKDROP_WEB_URL},
        ],
    ])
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


def find_user_reminder(job_id: str) -> dict[str, Any] | None:
    rems = list_user_reminders() or []
    for job in rems:
        if str(job.get("id") or "") == str(job_id):
            return job
    return None


def _count_other_active_reminders(jobs: list[Any], exclude_id: str) -> int:
    return sum(
        1
        for job in jobs
        if isinstance(job, dict)
        and str(job.get("id") or "") != exclude_id
        and job.get("enabled", True) is not False
        and not str(job.get("name", "")).startswith("system_")
    )


def _apply_reminder_mutation(jobs: list[Any], op: str, job_id: str) -> tuple[list[dict[str, Any]], bool, str]:
    new_jobs: list[dict[str, Any]] = []
    target_name = ""
    found = False
    for job in jobs:
        if not isinstance(job, dict):
            continue
        is_user_job = not str(job.get("name", "")).startswith("system_")
        if is_user_job and str(job.get("id") or "") == job_id:
            found = True
            target_name = HEX12_LEAK_RE.sub("", str(job.get("name") or "Reminder")).strip()
            if op == "remove":
                continue
            if op in {"pause", "resume"}:
                job["enabled"] = op == "resume"
        new_jobs.append(job)
    return new_jobs, found, target_name


def mutate_user_reminder(op: str, job_id: str, lang: str = "") -> tuple[bool, str]:
    loc = i18n.resolve_lang(lang)
    data = _read_jobs_document()
    if data is None:
        return False, i18n.t("rem_read_err", loc)
    target_id = str(job_id)
    if op == "resume" and _count_other_active_reminders(data["jobs"], target_id) >= MAX_USER_CRONS:
        return False, i18n.t("rem_max_active", loc).format(max_crons=MAX_USER_CRONS)

    new_jobs, found, target_name = _apply_reminder_mutation(data["jobs"], op, target_id)
    if not found:
        return False, i18n.t("rem_not_found", loc)
    data["jobs"] = store.scrub_payload(new_jobs)
    with contextlib.suppress(Exception):
        store.atomic_write_json(cron_jobs_file(), data)
        verb_key = {"pause": "rem_verb_pause", "resume": "rem_verb_resume", "remove": "rem_verb_remove"}.get(op)
        verb = i18n.t(verb_key, loc) if verb_key else i18n.t("cb_updated", loc)
        return True, i18n.t("rem_mutated", loc).format(verb=verb, name=target_name)
    return False, i18n.t("rem_save_err", loc)


def _schedule_label(job: dict[str, Any]) -> str:
    schedule = job.get("schedule")
    if isinstance(schedule, dict):
        return str(schedule.get("display") or schedule.get("expr") or "scheduled")
    return str(schedule or "scheduled")


def format_reminders_message(lang: str = "", page: int = 0) -> tuple[str, list[list[dict[str, str]]]]:
    loc = i18n.resolve_lang(lang)
    rems = list_user_reminders()
    if rems is None:
        return (
            f"⚠️ {i18n.t('rem_title', loc)}**\n\n{i18n.t('rem_read_err', loc)}",
            [],
        )
    visible = rems[:MAX_USER_CRONS]
    used_lbl = i18n.t("rem_used", loc)
    lines = [f"{i18n.t('rem_title', loc)} ({len(visible)}/{MAX_USER_CRONS} {used_lbl})**\n"]
    if not visible:
        lines.append(i18n.t("rem_empty", loc).format(max_crons=MAX_USER_CRONS))
        return "\n".join(lines), []

    selected = max(0, min(int(page), len(visible) - 1))
    for idx, job in enumerate(visible):
        num = idx + 1
        name = HEX12_LEAK_RE.sub("", str(job.get("name") or f"Reminder #{num}")).strip()
        status = i18n.t("rem_active", loc) if job.get("enabled", True) is not False else i18n.t("rem_paused_badge", loc)
        prefix = "▶ " if len(visible) > 1 and idx == selected else ""
        lines.append(f"{prefix}{num}. **{name}**: {_schedule_label(job)} ({status})")

    sel_job = visible[selected]
    sel_id = str(sel_job.get("id") or "")
    sel_num = selected + 1
    buttons: list[list[dict[str, str]]] = []
    if sel_id:
        toggle = (
            {"text": i18n.t("rem_pause_btn", loc).format(idx=sel_num), "callback_data": f"rem_pause:{sel_id}:{selected}"}
            if sel_job.get("enabled", True) is not False
            else {"text": i18n.t("rem_resume_btn", loc).format(idx=sel_num), "callback_data": f"rem_resume:{sel_id}:{selected}"}
        )
        buttons.append([
            toggle,
            {"text": i18n.t("rem_delete_btn", loc).format(idx=sel_num), "callback_data": f"rem_del:{sel_id}:{selected}"},
        ])
    if len(visible) > 1:
        nav_row: list[dict[str, str]] = []
        prev_idx = (selected - 1) % len(visible)
        next_idx = (selected + 1) % len(visible)
        if len(visible) == 2:
            other = 1 - selected
            btn_key = "rem_next_btn" if other > selected else "rem_prev_btn"
            nav_row.append({"text": i18n.t(btn_key, loc).format(idx=other + 1), "callback_data": f"rem_page:{other}"})
        else:
            nav_row.append({"text": i18n.t("rem_prev_btn", loc).format(idx=prev_idx + 1), "callback_data": f"rem_page:{prev_idx}"})
            nav_row.append({"text": i18n.t("rem_next_btn", loc).format(idx=next_idx + 1), "callback_data": f"rem_page:{next_idx}"})
        buttons.append(nav_row)
    return "\n".join(lines), cap_rows(buttons)


def format_reminder_delete_confirm(job_id: str, page: int = 0, lang: str = "") -> tuple[str, list[list[dict[str, str]]]]:
    loc = i18n.resolve_lang(lang)
    job = find_user_reminder(job_id)
    if job is None:
        return i18n.t("rem_not_found", loc), []
    name = HEX12_LEAK_RE.sub("", str(job.get("name") or "Reminder")).strip()
    text = f"{i18n.t('rem_confirm_title', loc)}\n\n{i18n.t('rem_confirm_body', loc).format(name=name)}"
    rows = cap_rows([
        [
            {"text": i18n.t("rem_confirm_yes", loc), "callback_data": f"rem_del_ok:{job_id}:{page}"},
            {"text": i18n.t("rem_confirm_cancel", loc), "callback_data": f"rem_del_cancel:{page}"},
        ]
    ])
    return text, rows


def static_rows_for(text: str, lang: str = "") -> list[list[dict[str, str]]] | None:
    low = (text or "").strip().lower()
    if not low:
        return None
    if any(low.startswith(m) for m in i18n.all_markers_for("welcome")):
        return welcome_rows(lang)
    card_matchers = (
        ("family_title", lambda: []),
        ("log_title", lambda: build_log_card(lang=lang)[1]),
        ("solids_title", lambda: build_solids_card(lang=lang)[1]),
        ("milk_title", lambda: build_milk_card(lang=lang)[1]),
    )
    for key, builder in card_matchers:
        if any(m in low for m in i18n.all_markers_for(key)):
            return builder()
    if any(m in low for m in i18n.all_markers_for("rem_title")) and f"/{MAX_USER_CRONS}" in low:
        return format_reminders_message(lang=lang)[1]
    return None


def _select_contextual_rows(reply_text: str, user_message: str, loc: str) -> list[list[dict[str, str]]] | None:
    text = (reply_text or "").strip()
    if not text or len(text) < 25:
        return None
    low = text.lower()
    if "openrouter.ai/settings/credits" in low or any(
        low.startswith(m)
        for key in ("deflection", "snag", "credits_out", "reset_banner", "stop_reply", "new_success_head", "help")
        for m in i18n.all_markers_for(key)
    ):
        return None

    api_key = _leak_audit._resolve_openrouter_key()
    if not api_key:
        return None

    suppressed = SUPPRESSED_MODE_FOR_PROMPT.get((user_message or "").strip(), "")
    criteria = {
        "milk_followup": "ONLY if the reply specifically discusses pumped breastmilk stash, logging bags, milk expiry/storage windows, or a 7-day oldest-first feeding plan.",
        "solids_followup": "ONLY if the reply specifically discusses starting solids, baby-led weaning (BLW), safe food cuts/choking hazards, or first-foods allergen tracking.",
        "log_followup": "ONLY if the reply specifically discusses daily baby logs, preparing a babysitter/caregiver handoff sheet, or preparing for an upcoming pediatrician visit.",
        "none": "Default whenever none of those action buttons is directly helpful right now, including general parenting support, comfort, sleep advice, behavior/discipline, or when asking an open-ended question.",
    }
    instructions = (
        "Choose which inline Telegram button preset (if any) directly helps the parent act on Nina's latest reply. "
        "Default to 'none' unless a concrete tool action (logging a milk bag, exporting a 7-day milk plan PDF, checking a food cut, exporting a 30-day solids PDF, or exporting a sitter/pediatrician PDF) is genuinely useful right now."
    )
    state_payload = f"Parent message:\n{(user_message or '')[:400]}\n\nNina reply:\n{text[:2200]}"
    answers = decision_api.call_decision_api(
        api_key,
        state_payload,
        {"ui_mode": {"type": "choice", "criteria": criteria, "instructions": instructions}},
        timeout=3.0,
        title="Parenting UI Button Selector",
    )
    mode = decision_api.choice_value(answers, "ui_mode", min_confidence=0.60, default="none")
    if not mode or mode == "none" or mode == suppressed:
        return None

    presets: dict[str, list[list[dict[str, str]]]] = {
        "milk_followup": [
            [
                {"text": i18n.t("btn_milk_add", loc), "callback_data": "pa:act:milk_add"},
                {"text": i18n.t("btn_milk_pdf", loc), "callback_data": "pa:act:milk_pdf"},
            ],
        ],
        "solids_followup": [
            [
                {"text": i18n.t("btn_blw_cut", loc), "callback_data": "pa:act:blw_cut"},
                {"text": i18n.t("btn_blw_pdf", loc), "callback_data": "pa:act:blw_pdf"},
            ],
        ],
        "log_followup": [
            [
                {"text": i18n.t("btn_handoff_pdf", loc), "callback_data": "pa:act:handoff_pdf"},
                {"text": i18n.t("btn_visit_pdf", loc), "callback_data": "pa:act:visit_pdf"},
            ],
        ],
    }
    chosen = presets.get(mode)
    return cap_rows(chosen) if chosen else None


def curated_rows_for(text: str, user_message: str = "", lang: str = "") -> list[list[dict[str, str]]] | None:
    static = static_rows_for(text, lang=lang)
    if static is not None:
        return cap_rows(static)
    loc = i18n.resolve_lang(lang)
    return _select_contextual_rows(text, user_message, loc)
