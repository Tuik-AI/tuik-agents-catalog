"""Curated Telegram cards: brands, competitors, reminders, welcome text and their keyboards."""

from __future__ import annotations

import contextlib
import json
from typing import Any

from . import _constants  # noqa: F401  (puts the shared competitor-tools package on sys.path)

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


def focus_banner(overview: dict[str, Any] | None = None) -> str:
    ov = overview or store.get_overview()
    active = ov.get("active_brand")
    if active:
        dom = f" ({active['domain']})" if active.get("domain") else ""
        return f"🎯 **Active Focus Brand:** {active['name']}{dom} *(Slot {active['slot']}/3)*"
    if ov.get("brand_count", 0) > 0:
        return "⚠️ **Active Focus Brand:** *Not selected yet, tap one of your brands below to set focus!*"
    return "👋 **Active Focus Brand:** *No brands added yet (you can add up to 3 of your own brands)*"


def build_welcome_text() -> str:
    ov = store.get_overview()
    brands = ov.get("brands") or []
    active = ov.get("active_brand")
    if not brands:
        return (
            "🕵️ **Hey, welcome to your Competitor Analysis Agent!**\n\n"
            "I help you keep a close eye on your market so you don't have to dig through dozens of tabs. "
            "Tell me who you're competing against (or let me find them for you), and we can break down their pricing, "
            "tech stack, customer reviews, ads, and positioning together.\n\n"
            "Start by telling me the name and website of your brand (you can track up to 3), and we'll jump right in."
        )
    saved_names = ", ".join(b["name"] for b in brands if b.get("name"))
    focus_line = (
        f"🎯 **Focused brand:** {active['name']}"
        + (f" ({active['domain']})" if active.get("domain") else "")
        if active
        else f"🎯 **Saved brands:** {saved_names}"
    )
    return (
        "🕵️ **Hey, welcome back to your Competitor Analysis Agent!**\n\n"
        f"{focus_line}\n\n"
        "Ask me to find rivals, break down a competitor's pricing or reviews, look at their ads and social posts, "
        "or build a SWOT and positioning chart. Or just tell me if you want to switch brands."
    )


def build_brands_card() -> tuple[str, list[list[dict[str, str]]]]:
    ov = store.get_overview()
    brands = ov.get("brands") or []
    lines = ["🏢 **Your Brands & Active Conversation Focus (Max 3)**\n", focus_banner(ov), ""]
    buttons: list[list[dict[str, str]]] = []
    focus_row: list[dict[str, str]] = []

    for slot_idx in (1, 2, 3):
        matched = next((b for b in brands if int(b.get("slot", 0)) == slot_idx), None)
        if matched:
            badge = "🎯 ACTIVE" if matched.get("is_active_focus") else "Tap to focus"
            dom = f" ({matched['domain']})" if matched.get("domain") else ""
            desc = f"\n   *{matched['description']}*" if matched.get("description") else ""
            comps = matched.get("competitors") or []
            comp_names = ", ".join(c["name"] for c in comps[:5]) if comps else "None yet"
            lines.append(
                f"**Slot {slot_idx}: {matched['name']}**{dom}: **{badge}**{desc}\n"
                f"   • Tracked competitors ({len(comps)}): {comp_names}"
            )
            btn_prefix = "✅ " if matched.get("is_active_focus") else "🎯 "
            focus_row.append(
                {
                    "text": f"{btn_prefix}{slot_idx}. {truncate_label(matched['name'], 16)}",
                    "callback_data": f"ca:focus:{slot_idx}",
                }
            )
        else:
            lines.append(f"**Slot {slot_idx}:** *[Empty, tell me a brand name & website to add it]*")

    if focus_row:
        buttons.append(focus_row)

    if len(brands) < 3:
        lines.append(
            f"\n💡 You have **{3 - len(brands)} open brand slot(s)**. Reply with your brand name and website "
            '(e.g. *"Add my brand Tuik at tuik.ai"*) to save it.'
        )
        buttons.append([{"text": "➕ Add a Brand", "callback_data": "ca:prompt:add_brand"}])
    else:
        lines.append(
            "\n💡 All 3 brand slots are filled. Tap a brand button above to switch your active focus, "
            'or tell me *"Replace brand slot 1/2/3 with..."* to swap one.'
        )

    if ov.get("focus_explicitly_set"):
        buttons.append(
            [
                {"text": "🔍 Find Competitors", "callback_data": "ca:act:discover"},
                {"text": "⚔️ SWOT & 2×2 Map", "callback_data": "ca:act:swot"},
            ]
        )
    return "\n".join(lines), buttons


def build_competitors_card() -> tuple[str, list[list[dict[str, str]]]]:
    ov = store.get_overview()
    active = ov.get("active_brand")
    if not active:
        text, buttons = build_brands_card()
        return f"⚠️ **Please pick which of your brands we're focusing on first!**\n\n{text}", buttons

    comps = active.get("competitors") or []
    lines = [f"🔍 **Competitors for {active['name']}**\n", focus_banner(ov), ""]
    if comps:
        for idx, comp in enumerate(comps, start=1):
            dom = f" (`{comp['domain']}`)" if comp.get("domain") else ""
            cat = comp.get("category", "direct").capitalize()
            sec_cnt = len(comp.get("intel_sections") or [])
            sec_note = f" · {sec_cnt} intel report(s) cached" if sec_cnt else ""
            lines.append(f"{idx}. **{comp['name']}**{dom}: *{cat}*{sec_note}")
        lines.append(
            "\nTap an action below to analyze these competitors, or tell me another competitor's name/website to add them."
        )
    else:
        lines.append(
            f"No competitors saved under **{active['name']}** yet.\n\n"
            "Tap **🔍 Discover Competitors** below to find similar companies automatically, "
            'or reply with a competitor name/domain (e.g. *"Add Lindy at lindy.ai"*).'
        )

    buttons: list[list[dict[str, str]]] = [
        [
            {"text": "🔍 Discover Competitors", "callback_data": "ca:act:discover"},
            {"text": "💰 Value Prop & Pricing", "callback_data": "ca:act:teardown"},
        ],
        [
            {"text": "⭐ Good & Bad Reviews", "callback_data": "ca:act:reviews"},
            {"text": "📱 Posts & Channels", "callback_data": "ca:act:marketing"},
        ],
        [
            {"text": "⚔️ SWOT & 2×2 Chart", "callback_data": "ca:act:swot"},
            {"text": "🎯 Switch My Brand", "callback_data": "ca:act:brands"},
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


def format_reminders_message() -> tuple[str, list[list[dict[str, str]]]]:
    rems = list_user_reminders()
    if rems is None:
        return (
            "⚠️ **Your Competitor Watch Briefings**\n\nI couldn't read your saved briefings right now. "
            "Nothing has been changed, please try again in a moment.",
            [],
        )
    lines = [f"⏰ **Your Competitor Watch Briefings ({len(rems)}/{MAX_USER_CRONS} used)**\n"]
    buttons: list[list[dict[str, str]]] = []
    if not rems:
        lines.append(
            "You don't have any scheduled competitor briefings yet.\n\n"
            "**Example you can ask me:**\n"
            '• *"Every Monday at 9am, check if my competitors posted new LinkedIn launches or changed pricing"*\n'
            f"\n*(You can keep up to {MAX_USER_CRONS} active briefings.)*"
        )
        return "\n".join(lines), buttons

    for idx, job in enumerate(rems[:MAX_USER_CRONS], start=1):
        job_id = str(job.get("id") or "")
        name = HEX12_LEAK_RE.sub("", str(job.get("name") or f"Briefing #{idx}")).strip()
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
    if BRANDS_CARD_MARKER in low or WELCOME_MARKER in low:
        return build_brands_card()[1]
    if COMPETITORS_CARD_MARKER in low:
        return build_competitors_card()[1]
    if PICK_FOCUS_MARKER in low:
        return build_brands_card()[1]
    if REMINDERS_CARD_MARKER in low and REMINDERS_COUNT_RE.search(low):
        return format_reminders_message()[1]
    return None


def is_static_message(text: str) -> bool:
    """True for messages whose keyboard is fully determined locally — no LLM routing needed."""
    low = (text or "").lower()
    return bool(
        curated_rows_for(text) is not None
        or is_non_actionable_text(text)
        or "how to use your competitor analysis assistant" in low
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

    action_row: list[dict[str, str]] = []
    seen: set[str] = set()
    for action in decision.suggested_actions:
        if action in seen or action not in ACTION_LABELS:
            continue
        if action == "switch_brand_focus" and (has_focus_row or len(brands) <= 1):
            continue
        seen.add(action)
        label, callback = ACTION_LABELS[action]
        action_row.append({"text": label, "callback_data": callback})
        if len(action_row) >= 2:
            break
    if action_row:
        rows.append(action_row)
    return _rows_to_markup(rows)


def reply_keyboard_rows() -> list[list[str]]:
    return [list(row) for row in REPLY_KEYBOARD_ROWS]
