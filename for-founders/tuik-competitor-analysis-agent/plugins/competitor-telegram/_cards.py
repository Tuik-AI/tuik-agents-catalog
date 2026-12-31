"""Curated Telegram cards: brands, competitors, reminders, welcome text and their keyboards."""

from __future__ import annotations

import contextlib
import json
from typing import Any

from . import _constants  # noqa: F401  (puts the shared competitor-tools package on sys.path)
from . import _i18n

from comp_http_utils import (
    atomic_write_json,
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
    MAX_INLINE_BUTTONS,
    MAX_USER_CRONS,
    PICK_FOCUS_MARKER,
    REMINDERS_CARD_MARKER,
    REMINDERS_COUNT_RE,
    WELCOME_MARKER,
    cron_jobs_file,
)
from ._text import truncate_label


def cap_button_rows(
    rows: list[list[dict[str, str]]],
    max_buttons: int = MAX_INLINE_BUTTONS,
) -> list[list[dict[str, str]]]:
    """Enforce a strict total button budget across all rows."""
    budget = max(0, int(max_buttons))
    if budget == 0:
        return []
    out: list[list[dict[str, str]]] = []
    used = 0
    for row in rows:
        if used >= budget:
            break
        kept = list(row[: budget - used])
        if kept:
            out.append(kept)
            used += len(kept)
    return out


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


def _format_brand_slot_entry(
    slot_idx: int, matched: dict[str, Any] | None, *, lang: str | None = None
) -> tuple[str, dict[str, str] | None]:
    if not matched:
        return _i18n.t("slot_empty", lang=lang, slot=slot_idx), None
    is_active = bool(matched.get("is_active_focus"))
    badge = _i18n.t("badge_active" if is_active else "badge_tap_focus", lang=lang)
    dom = f" ({matched['domain']})" if matched.get("domain") else ""
    desc = f"\n   *{matched['description']}*" if matched.get("description") else ""
    comps = matched.get("competitors") or []
    comp_names = ", ".join(c["name"] for c in comps[:5]) if comps else _i18n.t("none_yet", lang=lang)
    line = (
        f"**Slot {slot_idx}: {matched['name']}**{dom}: **{badge}**{desc}\n"
        + _i18n.t("tracked_comps_line", lang=lang, count=len(comps), names=comp_names)
    )
    btn_prefix = "✅ " if is_active else "🎯 "
    btn = {
        "text": f"{btn_prefix}{slot_idx}. {truncate_label(matched['name'], 16)}",
        "callback_data": f"ca:focus:{slot_idx}",
    }
    return line, btn


def _append_brands_secondary_buttons(
    buttons: list[list[dict[str, str]]],
    *,
    brand_count: int,
    has_focus: bool,
    remaining: int,
    lang: str | None = None,
) -> None:
    secondary_row: list[dict[str, str]] = []
    if brand_count < 3 and remaining > 0:
        secondary_row.append({"text": _i18n.t("btn_add_brand", lang=lang), "callback_data": "ca:prompt:add_brand"})
        remaining -= 1
    if has_focus and remaining > 0:
        secondary_row.append({"text": _i18n.t("btn_find_comps", lang=lang), "callback_data": "ca:act:discover"})
        remaining -= 1
        if remaining > 0 and len(secondary_row) < 2:
            secondary_row.append({"text": _i18n.t("btn_swot_map", lang=lang), "callback_data": "ca:act:swot"})
            remaining -= 1
    if secondary_row:
        buttons.append(secondary_row)
    has_swot = any(b.get("callback_data") == "ca:act:swot" for row in buttons for b in row)
    if has_focus and remaining > 0 and not has_swot:
        buttons.append([{"text": _i18n.t("btn_swot_map", lang=lang), "callback_data": "ca:act:swot"}])


def build_brands_card(*, lang: str | None = None) -> tuple[str, list[list[dict[str, str]]]]:
    ov = store.get_overview()
    brands = ov.get("brands") or []
    lines = [_i18n.t("brands_card_header", lang=lang), focus_banner(ov, lang=lang), ""]
    buttons: list[list[dict[str, str]]] = []
    focus_row: list[dict[str, str]] = []

    for slot_idx in (1, 2, 3):
        matched = next((b for b in brands if int(b.get("slot", 0)) == slot_idx), None)
        line, btn = _format_brand_slot_entry(slot_idx, matched, lang=lang)
        lines.append(line)
        if btn is not None:
            focus_row.append(btn)

    if focus_row:
        buttons.append(focus_row)

    hint = (
        _i18n.t("open_slots_hint", lang=lang, open_count=3 - len(brands))
        if len(brands) < 3
        else _i18n.t("all_slots_filled", lang=lang)
    )
    lines.append(hint)
    _append_brands_secondary_buttons(
        buttons,
        brand_count=len(brands),
        has_focus=bool(ov.get("focus_explicitly_set")),
        remaining=MAX_INLINE_BUTTONS - len(focus_row),
        lang=lang,
    )
    return "\n".join(lines), cap_button_rows(buttons, MAX_INLINE_BUTTONS)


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
            raw_cat = str(comp.get("category") or "direct").strip().lower()
            cat = _i18n.t("cat_indirect", lang=lang) if raw_cat == "indirect" else _i18n.t("cat_direct", lang=lang)
            sec_cnt = len(comp.get("intel_sections") or [])
            if sec_cnt == 1:
                sec_note = _i18n.t("saved_report_one", lang=lang)
            elif sec_cnt > 1:
                sec_note = _i18n.t("saved_reports_many", lang=lang, count=sec_cnt)
            else:
                sec_note = ""
            lines.append(f"{idx}. **{comp['name']}**{dom}: *{cat}*{sec_note}")
        lines.append(_i18n.t("competitors_tap_hint", lang=lang))
        buttons: list[list[dict[str, str]]] = [
            [
                {"text": _i18n.t("btn_value_pricing", lang=lang), "callback_data": "ca:act:teardown"},
                {"text": _i18n.t("btn_reviews", lang=lang), "callback_data": "ca:act:reviews"},
            ],
            [
                {"text": _i18n.t("btn_posts_channels", lang=lang), "callback_data": "ca:act:marketing"},
                {"text": _i18n.t("btn_swot_chart", lang=lang), "callback_data": "ca:act:swot"},
            ],
        ]
    else:
        lines.append(_i18n.t("competitors_empty", lang=lang, name=active["name"]))
        buttons = [
            [
                {"text": _i18n.t("btn_discover_comps", lang=lang), "callback_data": "ca:act:discover"},
                {"text": _i18n.t("btn_switch_brand", lang=lang), "callback_data": "ca:act:brands"},
            ]
        ]
    return "\n".join(lines), cap_button_rows(buttons, MAX_INLINE_BUTTONS)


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


def _count_other_active_reminders(jobs: list[Any], job_id: str) -> int:
    return sum(
        1
        for job in jobs
        if isinstance(job, dict)
        and str(job.get("id") or "") != str(job_id)
        and job.get("enabled", True) is not False
        and not str(job.get("name", "")).startswith("system_")
    )


def _apply_reminder_op(jobs: list[Any], op: str, job_id: str) -> tuple[list[dict[str, Any]], bool, str]:
    new_jobs: list[dict[str, Any]] = []
    target_name = ""
    found = False
    for job in jobs:
        if not isinstance(job, dict):
            continue
        if str(job.get("id") or "") == str(job_id):
            found = True
            target_name = HEX12_LEAK_RE.sub("", str(job.get("name") or "Briefing")).strip() or "Briefing"
            if op == "remove":
                continue
            if op in {"pause", "resume"}:
                job["enabled"] = op == "resume"
        new_jobs.append(job)
    return new_jobs, found, target_name


def mutate_user_reminder(op: str, job_id: str, *, lang: str | None = None) -> tuple[bool, str]:
    data = _read_jobs_document()
    if data is None:
        return False, _i18n.t("rem_read_err", lang=lang)
    if op == "resume" and _count_other_active_reminders(data["jobs"], job_id) >= MAX_USER_CRONS:
        return False, _i18n.t("rem_cap_err", lang=lang, max_crons=MAX_USER_CRONS)
    new_jobs, found, target_name = _apply_reminder_op(data["jobs"], op, job_id)
    if not found:
        return False, _i18n.t("rem_not_found", lang=lang)
    data["jobs"] = scrub_payload(new_jobs)
    with contextlib.suppress(Exception):
        atomic_write_json(cron_jobs_file(), data)
        key = {"pause": "rem_paused", "resume": "rem_resumed", "remove": "rem_deleted"}.get(op, "rem_updated")
        return True, _i18n.t(key, lang=lang, name=target_name)
    return False, _i18n.t("rem_write_err", lang=lang)


def _schedule_label(job: dict[str, Any], *, lang: str | None = None) -> str:
    fallback = _i18n.t("schedule_default", lang=lang)
    schedule = job.get("schedule")
    if isinstance(schedule, dict):
        return str(schedule.get("display") or schedule.get("expr") or fallback)
    return str(schedule or fallback)


def format_reminders_message(*, page: int = 0, lang: str | None = None) -> tuple[str, list[list[dict[str, str]]]]:
    rems = list_user_reminders()
    if rems is None:
        return _i18n.t("reminders_read_err", lang=lang), []
    shown = rems[:MAX_USER_CRONS]
    lines = [_i18n.t("reminders_header", lang=lang, count=len(shown), max_crons=MAX_USER_CRONS)]
    buttons: list[list[dict[str, str]]] = []
    if not shown:
        lines.append(_i18n.t("reminders_empty", lang=lang, max_crons=MAX_USER_CRONS))
        return "\n".join(lines), buttons

    active_badge = _i18n.t("reminders_active", lang=lang)
    paused_badge = _i18n.t("reminders_paused", lang=lang)
    for idx, job in enumerate(shown, start=1):
        name = HEX12_LEAK_RE.sub("", str(job.get("name") or f"Briefing #{idx}")).strip()
        status = active_badge if job.get("enabled", True) is not False else paused_badge
        lines.append(f"{idx}. **{name}**: `{_schedule_label(job, lang=lang)}` ({status})")

    def _row_for(idx: int, job: dict[str, Any]) -> list[dict[str, str]]:
        job_id = str(job.get("id") or "")
        if not job_id:
            return []
        toggle = (
            {"text": _i18n.t("btn_pause_num", lang=lang, idx=idx), "callback_data": f"rem_pause:{job_id}"}
            if job.get("enabled", True) is not False
            else {"text": _i18n.t("btn_resume_num", lang=lang, idx=idx), "callback_data": f"rem_resume:{job_id}"}
        )
        return [toggle, {"text": _i18n.t("btn_delete_num", lang=lang, idx=idx), "callback_data": f"rem_del:{job_id}"}]

    if len(shown) <= 2:
        for idx, job in enumerate(shown, start=1):
            row = _row_for(idx, job)
            if row:
                buttons.append(row)
    else:
        cur_page = max(0, min(int(page), len(shown) - 1))
        idx = cur_page + 1
        lines.append(_i18n.t("reminders_page_line", lang=lang, idx=idx, total=len(shown)))
        row = _row_for(idx, shown[cur_page])
        if row:
            buttons.append(row)
        nav_row: list[dict[str, str]] = []
        if cur_page > 0:
            nav_row.append({"text": _i18n.t("btn_prev_page", lang=lang), "callback_data": f"ca:rem_page:{cur_page - 1}"})
        if cur_page < len(shown) - 1:
            nav_row.append({"text": _i18n.t("btn_next_page", lang=lang), "callback_data": f"ca:rem_page:{cur_page + 1}"})
        if nav_row:
            buttons.append(nav_row)

    return "\n".join(lines), cap_button_rows(buttons, MAX_INLINE_BUTTONS)


def build_approval_button_rows(
    pending_items: list[dict[str, Any]],
    *,
    lang: str | None = None,
) -> list[list[dict[str, str]]]:
    """Build localized Cancel/Approve rows (Cancel FIRST, strictly capped at <= 4 buttons)."""
    rows: list[list[dict[str, str]]] = []
    cancel_lbl = _i18n.t("btn_cancel", lang=lang)
    kind_labels = {
        "remove_brand": _i18n.t("btn_approve_brand", lang=lang),
        "remove_competitor": _i18n.t("btn_approve_competitor", lang=lang),
        "remove_reminder": _i18n.t("btn_approve_briefing", lang=lang),
    }
    for item in pending_items[:2]:
        tok = str(item.get("token") or "").strip()
        if not tok:
            continue
        kind = str(item.get("kind") or "").strip()
        approve_lbl = kind_labels.get(kind) or _i18n.t("btn_approve_delete", lang=lang)
        rows.append(
            [
                {"text": cancel_lbl, "callback_data": f"ca:rm_no:{tok}"},
                {"text": approve_lbl, "callback_data": f"ca:rm_ok:{tok}"},
            ]
        )
    return cap_button_rows(rows, MAX_INLINE_BUTTONS)



def _rows_to_markup(rows: list[list[dict[str, str]]]) -> Any:
    try:
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    except Exception:
        return None
    capped = cap_button_rows(rows, MAX_INLINE_BUTTONS)
    if not capped:
        return None
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(btn["text"], callback_data=btn["callback_data"]) for btn in row] for row in capped]
    )


def _has_marker(low: str, static_marker: str, i18n_key: str) -> bool:
    return static_marker in low or any(m in low for m in _i18n.all_markers(i18n_key))


def curated_rows_for(text: str) -> list[list[dict[str, str]]] | None:
    """Rows for our own cards, so their hand-built keyboards are never re-guessed by the LLM."""
    low = (text or "").lower()
    if (
        _has_marker(low, BRANDS_CARD_MARKER, "brands_card_marker")
        or _has_marker(low, WELCOME_MARKER, "welcome_marker")
        or _has_marker(low, PICK_FOCUS_MARKER, "pick_focus_marker")
    ):
        return build_brands_card()[1]
    if _has_marker(low, COMPETITORS_CARD_MARKER, "competitors_card_marker"):
        return build_competitors_card()[1]
    if _has_marker(low, REMINDERS_CARD_MARKER, "reminders_card_marker") and (
        REMINDERS_COUNT_RE.search(low) or f"/{MAX_USER_CRONS}" in low
    ):
        return format_reminders_message()[1]
    return None


def is_static_message(text: str) -> bool:
    """True for messages whose keyboard is fully determined locally (no LLM routing needed)."""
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


_ACTION_I18N_KEYS = {
    "discover_competitors": "btn_find_comps",
    "teardown_pricing_tech": "btn_pricing_tech",
    "fetch_reviews": "btn_reviews",
    "marketing_and_posts": "btn_posts_channels",
    "swot_and_matrix": "btn_swot_chart",
    "switch_brand_focus": "btn_switch_focus",
}


def _build_action_row(
    suggested_actions: list[str],
    *,
    action_cap: int,
    allow_switch: bool,
) -> list[dict[str, str]]:
    action_row: list[dict[str, str]] = []
    seen: set[str] = set()
    for action in suggested_actions:
        if len(action_row) >= action_cap:
            break
        if action in seen or action not in ACTION_LABELS:
            continue
        if action == "switch_brand_focus" and not allow_switch:
            continue
        seen.add(action)
        default_label, callback = ACTION_LABELS[action]
        label = _i18n.t(_ACTION_I18N_KEYS[action]) if action in _ACTION_I18N_KEYS else default_label
        action_row.append({"text": label, "callback_data": callback})
    return action_row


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
    used_buttons = 0
    if (decision.show_brand_focus_selector or not has_active) and len(brands) > 1:
        focus_row = [
            {
                "text": f"{'✅' if b.get('is_active_focus') else '🎯'} {b['slot']}. {truncate_label(b['name'], 16)}",
                "callback_data": f"ca:focus:{b['slot']}",
            }
            for b in brands[:3]
        ]
        rows.append(focus_row)
        used_buttons += len(focus_row)
        has_focus_row = True

    action_row = _build_action_row(
        list(decision.suggested_actions),
        action_cap=min(2, max(0, MAX_INLINE_BUTTONS - used_buttons)),
        allow_switch=not has_focus_row and len(brands) > 1,
    )
    if action_row:
        rows.append(action_row)
    return _rows_to_markup(rows)


def reply_keyboard_rows(*, lang: str | None = None) -> list[list[str]]:
    return _i18n.get_reply_keyboard_rows(lang=lang)
