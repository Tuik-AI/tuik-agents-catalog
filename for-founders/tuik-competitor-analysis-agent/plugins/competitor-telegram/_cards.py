"""Curated Telegram cards: brands, competitors, reminders, welcome text and their keyboards."""

from __future__ import annotations

import contextlib
import json
from typing import Any

from . import _constants  # noqa: F401  (puts the shared competitor-tools package on sys.path)
from . import _i18n

from comp_http_utils import (
    atomic_write_json,
    count_active_user_crons,
    is_non_actionable_text,
    load_cron_jobs,
    scrub_payload,
)

import comp_button_selector as button_selector
import comp_store as store

from ._constants import (
    ACTION_LABELS,
    BRANDS_CARD_MARKER,
    COMPETITORS_CARD_MARKER,
    HEX12_LEAK_RE,
    MAX_USER_CRONS,
    PICK_FOCUS_MARKER,
    REMINDERS_CARD_MARKER,
    REMINDERS_COUNT_RE,
    REPLY_KEYBOARD_ROWS,
    WELCOME_MARKER,
    cron_jobs_file,
)
from ._text import truncate_label


def focus_banner(overview: dict[str, Any] | None = None, *, lang: str | None = None) -> str:
    ov = overview or store.get_overview()
    active = ov.get("active_brand")
    if active:
        dom = f" ({active['domain']})" if active.get("domain") else ""
        return _i18n.t("focus_active", lang=lang, name=active["name"], dom=dom, slot=active["slot"])
    if ov.get("brand_count", 0) > 0:
        return _i18n.t("focus_unselected", lang=lang)
    return _i18n.t("focus_empty", lang=lang)


def build_welcome_text(*, lang: str | None = None) -> str:
    ov = store.get_overview()
    brands = ov.get("brands") or []
    active = ov.get("active_brand")
    if not brands:
        return _i18n.t("welcome_new", lang=lang)
    saved_names = ", ".join(b["name"] for b in brands if b.get("name"))
    dom = f" ({active['domain']})" if (active and active.get("domain")) else ""
    focus_line = (
        _i18n.t("focused_brand_label", lang=lang, name=active["name"], dom=dom)
        if active
        else _i18n.t("saved_brands_label", lang=lang, names=saved_names)
    )
    return _i18n.t("welcome_back", lang=lang, focus_line=focus_line)


def build_brands_card(*, lang: str | None = None) -> tuple[str, list[list[dict[str, str]]]]:
    ov = store.get_overview()
    brands = ov.get("brands") or []
    lines = [_i18n.t("brands_card_header", lang=lang), focus_banner(ov, lang=lang), ""]
    buttons: list[list[dict[str, str]]] = []
    focus_row: list[dict[str, str]] = []

    for slot_idx in (1, 2, 3):
        matched = next((b for b in brands if int(b.get("slot", 0)) == slot_idx), None)
        if matched:
            badge = _i18n.t("badge_active", lang=lang) if matched.get("is_active_focus") else _i18n.t("badge_tap_focus", lang=lang)
            dom = f" ({matched['domain']})" if matched.get("domain") else ""
            desc = f"\n   *{matched['description']}*" if matched.get("description") else ""
            comps = matched.get("competitors") or []
            comp_names = ", ".join(c["name"] for c in comps[:5]) if comps else _i18n.t("none_yet", lang=lang)
            lines.append(
                f"**Slot {slot_idx}: {matched['name']}**{dom}: **{badge}**{desc}\n"
                + _i18n.t("tracked_comps_line", lang=lang, count=len(comps), names=comp_names)
            )
            btn_prefix = "✅ " if matched.get("is_active_focus") else "🎯 "
            focus_row.append(
                {
                    "text": f"{btn_prefix}{slot_idx}. {truncate_label(matched['name'], 16)}",
                    "callback_data": f"ca:focus:{slot_idx}",
                }
            )
        else:
            lines.append(_i18n.t("slot_empty", lang=lang, slot=slot_idx))

    if focus_row:
        buttons.append(focus_row)

    if len(brands) < 3:
        lines.append(_i18n.t("open_slots_hint", lang=lang, open_count=3 - len(brands)))
        buttons.append([{"text": _i18n.t("btn_add_brand", lang=lang), "callback_data": "ca:prompt:add_brand"}])
    else:
        lines.append(_i18n.t("all_slots_filled", lang=lang))

    if ov.get("focus_explicitly_set"):
        buttons.append(
            [
                {"text": _i18n.t("btn_find_comps", lang=lang), "callback_data": "ca:act:discover"},
                {"text": _i18n.t("btn_swot_map", lang=lang), "callback_data": "ca:act:swot"},
            ]
        )
    return "\n".join(lines), buttons


def build_competitors_card(*, lang: str | None = None) -> tuple[str, list[list[dict[str, str]]]]:
    ov = store.get_overview()
    active = ov.get("active_brand")
    if not active:
        text, buttons = build_brands_card(lang=lang)
        return f"{_i18n.t('pick_focus_prefix', lang=lang)}{text}", buttons

    comps = active.get("competitors") or []
    lines = [_i18n.t("competitors_card_header", lang=lang, name=active["name"]), focus_banner(ov, lang=lang), ""]
    if comps:
        for idx, comp in enumerate(comps, start=1):
            dom = f" (`{comp['domain']}`)" if comp.get("domain") else ""
            cat = comp.get("category", "direct").capitalize()
            sec_cnt = len(comp.get("intel_sections") or [])
            sec_note = f" · {sec_cnt} intel report(s) cached" if sec_cnt else ""
            lines.append(f"{idx}. **{comp['name']}**{dom}: *{cat}*{sec_note}")
        lines.append(_i18n.t("competitors_tap_hint", lang=lang))
    else:
        lines.append(_i18n.t("competitors_empty", lang=lang, name=active["name"]))

    buttons: list[list[dict[str, str]]] = [
        [
            {"text": _i18n.t("btn_discover_comps", lang=lang), "callback_data": "ca:act:discover"},
            {"text": _i18n.t("btn_value_pricing", lang=lang), "callback_data": "ca:act:teardown"},
        ],
        [
            {"text": _i18n.t("btn_reviews", lang=lang), "callback_data": "ca:act:reviews"},
            {"text": _i18n.t("btn_posts_channels", lang=lang), "callback_data": "ca:act:marketing"},
        ],
        [
            {"text": _i18n.t("btn_swot_chart", lang=lang), "callback_data": "ca:act:swot"},
            {"text": _i18n.t("btn_switch_brand", lang=lang), "callback_data": "ca:act:brands"},
        ],
    ]
    return "\n".join(lines), buttons


def list_user_reminders() -> list[dict[str, Any]] | None:
    """User-created reminders; ``None`` when ``jobs.json`` is unreadable."""
    jobs = load_cron_jobs(cron_jobs_file())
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
            return False, f"You already have {MAX_USER_CRONS} active briefings. Pause or delete one first."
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
    data["jobs"] = scrub_payload(new_jobs)
    with contextlib.suppress(Exception):
        atomic_write_json(cron_jobs_file(), data)
        verb = {"pause": "Paused", "resume": "Resumed", "remove": "Deleted"}.get(op, "Updated")
        return True, f"{verb} **{target_name}**."
    return False, "Could not update that reminder right now."


def _schedule_label(job: dict[str, Any]) -> str:
    schedule = job.get("schedule")
    if isinstance(schedule, dict):
        return str(schedule.get("display") or schedule.get("expr") or "scheduled")
    return str(schedule or "scheduled")


def format_reminders_message(*, lang: str | None = None) -> tuple[str, list[list[dict[str, str]]]]:
    rems = list_user_reminders()
    if rems is None:
        return _i18n.t("reminders_read_err", lang=lang), []
    lines = [_i18n.t("reminders_header", lang=lang, count=len(rems), max_crons=MAX_USER_CRONS)]
    buttons: list[list[dict[str, str]]] = []
    if not rems:
        lines.append(_i18n.t("reminders_empty", lang=lang, max_crons=MAX_USER_CRONS))
        return "\n".join(lines), buttons

    active_badge = _i18n.t("reminders_active", lang=lang)
    paused_badge = _i18n.t("reminders_paused", lang=lang)
    for idx, job in enumerate(rems[:MAX_USER_CRONS], start=1):
        job_id = str(job.get("id") or "")
        name = HEX12_LEAK_RE.sub("", str(job.get("name") or f"Briefing #{idx}")).strip()
        status = active_badge if job.get("enabled", True) is not False else paused_badge
        lines.append(f"{idx}. **{name}**: `{_schedule_label(job)}` ({status})")
        if job_id:
            toggle = (
                {"text": _i18n.t("btn_pause_num", lang=lang, idx=idx), "callback_data": f"rem_pause:{job_id}"}
                if job.get("enabled", True) is not False
                else {"text": _i18n.t("btn_resume_num", lang=lang, idx=idx), "callback_data": f"rem_resume:{job_id}"}
            )
            buttons.append([toggle, {"text": _i18n.t("btn_delete_num", lang=lang, idx=idx), "callback_data": f"rem_del:{job_id}"}])
    return "\n".join(lines), buttons


def sortable_reminder_count() -> int | None:
    return count_active_user_crons(cron_jobs_file())


def _rows_to_markup(rows: list[list[dict[str, str]]]) -> Any:
    try:
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    except Exception:
        return None
    if not rows:
        return None
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(btn["text"], callback_data=btn["callback_data"]) for btn in row] for row in rows]
    )


def curated_rows_for(text: str) -> list[list[dict[str, str]]] | None:
    """Rows for our own cards, so their hand-built keyboards are never re-guessed by the LLM."""
    low = (text or "").lower()
    if (
        BRANDS_CARD_MARKER in low
        or WELCOME_MARKER in low
        or any(m in low for m in _i18n.all_markers("brands_card_marker"))
        or any(m in low for m in _i18n.all_markers("welcome_marker"))
    ):
        return build_brands_card()[1]
    if COMPETITORS_CARD_MARKER in low or any(m in low for m in _i18n.all_markers("competitors_card_marker")):
        return build_competitors_card()[1]
    if PICK_FOCUS_MARKER in low or any(m in low for m in _i18n.all_markers("pick_focus_marker")):
        return build_brands_card()[1]
    if (REMINDERS_CARD_MARKER in low or any(m in low for m in _i18n.all_markers("reminders_card_marker"))) and (
        REMINDERS_COUNT_RE.search(low) or f"/{MAX_USER_CRONS}" in low
    ):
        return format_reminders_message()[1]
    return None


def is_static_message(text: str) -> bool:
    """True for messages whose keyboard is fully determined locally — no LLM routing needed."""
    low = (text or "").lower()
    return bool(
        curated_rows_for(text) is not None
        or is_non_actionable_text(text)
        or "how to use your competitor analysis assistant" in low
        or any(m in low for m in _i18n.all_markers("help_marker"))
        or any(m in low for m in _i18n.all_markers("reset_banner_marker"))
        or "couldn't start a new conversation" in low
        or "couldn't start that right now" in low
    )


def build_inline_markup_for_response(text: str, decision: Any = None) -> Any:
    rows = curated_rows_for(text)
    if rows is not None:
        return _rows_to_markup(rows)
    if is_non_actionable_text(text):
        return None

    overview = store.get_overview()
    brands = overview.get("brands") or []
    active = overview.get("active_brand")
    has_active = bool(overview.get("focus_explicitly_set"))
    has_comps = bool(active and active.get("competitor_count", 0) > 0)

    if decision is None:
        decision = button_selector.heuristic_ui_decision(text, [], has_active, has_comps)

    rows = []
    has_focus_row = False
    if (decision.show_brand_focus_selector or not has_active) and len(brands) > 1:
        rows.append(
            [
                {
                    "text": f"{'✅' if b.get('is_active_focus') else '🎯'} {b['slot']}. {truncate_label(b['name'], 16)}",
                    "callback_data": f"ca:focus:{b['slot']}",
                }
                for b in brands
            ]
        )
        has_focus_row = True

    _action_i18n_keys = {
        "discover_competitors": "btn_find_comps",
        "teardown_pricing_tech": "btn_pricing_tech",
        "fetch_reviews": "btn_reviews",
        "marketing_and_posts": "btn_posts_channels",
        "swot_and_matrix": "btn_swot_chart",
        "switch_brand_focus": "btn_switch_focus",
    }
    action_row: list[dict[str, str]] = []
    seen: set[str] = set()
    for action in decision.suggested_actions:
        if action in seen or action not in ACTION_LABELS:
            continue
        if action == "switch_brand_focus" and (has_focus_row or len(brands) <= 1):
            continue
        seen.add(action)
        default_label, callback = ACTION_LABELS[action]
        label = _i18n.t(_action_i18n_keys[action]) if action in _action_i18n_keys else default_label
        action_row.append({"text": label, "callback_data": callback})
        if len(action_row) >= 2:
            break
    if action_row:
        rows.append(action_row)
    return _rows_to_markup(rows)


def reply_keyboard_rows() -> list[list[str]]:
    return [list(row) for row in REPLY_KEYBOARD_ROWS]
