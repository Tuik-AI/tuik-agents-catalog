"""Curated Telegram cards, 12-sign keyboard, briefings manager, and Decision API contextual buttons."""

from __future__ import annotations

import json
from typing import Any

from . import _constants  # noqa: F401
from . import _leak_audit
from . import decision_api
from ._constants import (
    PROFILE_DIR,
    SIGN_CALLBACK_NAMES,
    SUPPRESSED_MODE_FOR_PROMPT,
)

CRON_JOBS_FILE = PROFILE_DIR / "cron" / "jobs.json"


def _load_owner_and_profiles() -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    try:
        import astro_store as store

        profs = store.list_profiles()
        owner = next((p for p in profs if p.get("is_owner")), None)
        return owner, profs
    except Exception:
        return None, []


def format_welcome_card() -> tuple[str, list[list[dict[str, str]]]]:
    owner, profs = _load_owner_and_profiles()
    if owner:
        name = owner.get("name") or "friend"
        sign_txt = f" ({owner['sun_sign_hint']})" if owner.get("sun_sign_hint") else ""
        city_txt = f" · 📍 {owner['current_city']}" if owner.get("current_city") else ""
        extra = f"\n\n👥 You have **{len(profs)} profiles** saved in your directory." if len(profs) > 1 else ""
        text = (
            f"✨ **Hi {name}{sign_txt}!** 🌙{city_txt}\n\n"
            "So good to see you here! 😊\n\n"
            "I'm **Celeste**, your personal astrology guide on Telegram.\n\n"
            "I can read your birth chart, check today's sky, build your yearly forecast, or explore any of the 12 zodiac signs and charts for people you care about. Write to me in any language you like."
            f"{extra}\n\n"
            "What would you like to explore right now? ✨"
        )
        rows = [
            [{"text": "🗺️ My chart", "callback_data": "cel:chart"}, {"text": "☀️ Today's sky", "callback_data": "cel:today"}],
            [{"text": "📅 Yearly forecast", "callback_data": "cel:year"}, {"text": "♈ All 12 signs", "callback_data": "cel:signs"}],
            [{"text": "🌙 Moon cycles", "callback_data": "cel:moon"}, {"text": "👥 Profiles", "callback_data": "cel:profiles"}],
        ]
        return text, rows

    text = (
        "✨ **Hi! I'm Celeste.** 🌙\n\n"
        "I'm your personal astrology guide and 12-sign companion on Telegram. Just write in whichever language feels most natural to you. 💛\n\n"
        "Here is what we can explore together:\n\n"
        "♈ Fresh readings for any of the **12 zodiac signs**\n"
        "🗺️ Exact **birth charts** with watercolor chart wheels (for you or anyone else)\n"
        "📅 **Yearly forecasts** with your Solar Return, eclipses, and Mercury retrogrades\n"
        "💫 **Synastry** compatibility and **Moon phases**\n"
        "🔔 **Scheduled sky briefings** delivered automatically in Telegram\n"
        "🎨 Custom **storybook astrological illustrations** on a pure white background\n\n"
        "Would you like to set up your profile in 1 minute or dive straight into today's sky? ✨"
    )
    rows = [
        [{"text": "✨ Set up my profile", "callback_data": "cel:onboard"}, {"text": "♈ All 12 signs", "callback_data": "cel:signs"}],
        [{"text": "☀️ Today's sky", "callback_data": "cel:today"}, {"text": "📰 Astrology news", "callback_data": "cel:news"}],
    ]
    return text, rows


def format_help_card() -> tuple[str, list[list[dict[str, str]]]]:
    text = (
        "✨ **How I can help** 🌙\n\n"
        "♈ **All 12 signs**\n"
        "Use `/signs` or ask about any sign (daily, weekly, monthly, or yearly).\n\n"
        "🗺️ **Charts and profiles**\n"
        "Use `/chart` for a full birth chart with an illustrated wheel and `/profiles` to manage multiple people.\n\n"
        "☀️ **Today's sky and yearly forecast**\n"
        "Use `/today` for live transits and `/year` for your Solar Return and year-ahead forecast.\n\n"
        "💫 **Moon and compatibility**\n"
        "Use `/moon` for Moon phases and eclipses, and `/synastry` to compare two charts.\n\n"
        "🎨 **News, art, and briefings**\n"
        "Use `/news` for fresh astrology updates, `/art` for white-background illustrations, `/reminders` for scheduled briefings, and `/credits` or `/keys` for account settings."
    )
    rows = [
        [{"text": "♈ All 12 signs", "callback_data": "cel:signs"}, {"text": "🗺️ Birth chart", "callback_data": "cel:chart"}],
        [{"text": "🔔 Scheduled briefings", "callback_data": "cel:reminders"}, {"text": "🎨 Illustration", "callback_data": "cel:art"}],
    ]
    return text, rows


def format_signs_picker_card() -> tuple[str, list[list[dict[str, str]]]]:
    text = (
        "♈ **Pick any of the 12 signs** ✨\n\n"
        "Tap a sign below for today's fresh forecast.\n\n"
        '💡 You can also write something like *"monthly forecast for Scorpio"* or *"how is this week looking for Gemini"* in any language.'
    )
    rows: list[list[dict[str, str]]] = []
    for i in range(0, len(SIGN_CALLBACK_NAMES), 2):
        row = []
        for slug, glyph, en_name in SIGN_CALLBACK_NAMES[i : i + 2]:
            row.append({"text": f"{glyph} {en_name}", "callback_data": f"cel:sign:{slug}"})
        rows.append(row)
    return text, rows


def format_profiles_card() -> tuple[str, list[list[dict[str, str]]]]:
    _owner, profs = _load_owner_and_profiles()
    if not profs:
        text = (
            "👥 **Saved profiles directory** ✨\n\n"
            "You do not have any saved profiles yet.\n\n"
            "You can set up your main profile or save charts for family, friends, a partner, or clients. 💛"
        )
        rows = [
            [{"text": "✨ Set up my profile", "callback_data": "cel:onboard"}, {"text": "➕ Add a person", "callback_data": "cel:add_person"}],
        ]
        return text, rows

    lines = ["👥 **Saved profiles directory** ✨\n"]
    for p in profs[:15]:
        badge = "⭐ Primary" if p.get("is_owner") else f"🌿 {str(p.get('relation') or 'other').capitalize()}"
        sign_bit = p.get("sun_sign_hint") or "sign pending"
        bdate = p.get("birth_date") or "no birth date"
        city = p.get("current_city") or p.get("birth_city") or ""
        city_part = f" · 📍 {city}" if city else ""
        lines.append(f"• **{p['name']}** ({badge})\n  {sign_bit} · {bdate}{city_part}\n")
    lines.append("Ask for a chart, transits, yearly forecast, or synastry for anyone on this list. 💫")
    rows = [
        [{"text": "➕ Add a person", "callback_data": "cel:add_person"}, {"text": "💫 Run synastry", "callback_data": "cel:synastry"}],
        [{"text": "🗺️ My chart", "callback_data": "cel:chart"}, {"text": "📅 Yearly forecast", "callback_data": "cel:year"}],
    ]
    return "\n".join(lines), rows


def _read_jobs() -> list[dict[str, Any]]:
    if not CRON_JOBS_FILE.is_file():
        return []
    try:
        data = json.loads(CRON_JOBS_FILE.read_text(encoding="utf-8"))
        jobs = data.get("jobs", []) if isinstance(data, dict) else []
        return [j for j in jobs if isinstance(j, dict) and not str(j.get("name", "")).startswith("system_")]
    except Exception:
        return []


def mutate_user_reminder(op: str, job_id: str) -> tuple[bool, str]:
    if not CRON_JOBS_FILE.is_file():
        return False, "No scheduled briefings found."
    try:
        data = json.loads(CRON_JOBS_FILE.read_text(encoding="utf-8"))
        jobs = data.get("jobs", []) if isinstance(data, dict) else []
    except Exception:
        return False, "Could not read your scheduled briefings."

    changed = False
    new_jobs: list[dict[str, Any]] = []
    for job in jobs:
        if str(job.get("id") or "") == job_id:
            if op == "remove":
                changed = True
                continue
            if op == "pause":
                job["enabled"] = False
                changed = True
            elif op == "resume":
                job["enabled"] = True
                changed = True
        new_jobs.append(job)

    if not changed:
        return False, "Briefing not found."
    try:
        data["jobs"] = new_jobs
        CRON_JOBS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        return False, "Could not save changes right now."
    labels = {"pause": "Briefing paused.", "resume": "Briefing resumed.", "remove": "Briefing deleted."}
    return True, labels.get(op, "Updated.")


def format_reminders_card() -> tuple[str, list[list[dict[str, str]]]]:
    jobs = _read_jobs()
    if not jobs:
        text = (
            "🔔 **Your scheduled briefings** ✨\n\n"
            "You do not have any scheduled briefings set up yet.\n\n"
            "You can turn on:\n\n"
            "🌍 **General Sky Briefing**\n"
            "All 12 signs, Moon phases, and fresh astrology news.\n\n"
            "☀️ **Personal Briefing**\n"
            "Tailored to your sign and transits, in your local timezone.\n\n"
            "✨ **Both**\n"
            "Full view of the collective sky plus your personal chart."
        )
        rows = [
            [{"text": "✨ Turn on both", "callback_data": "cel:rem_both"}],
            [{"text": "🌍 General sky only", "callback_data": "cel:rem_general"}, {"text": "☀️ Personal only", "callback_data": "cel:rem_personal"}],
        ]
        return text, rows

    lines = ["🔔 **Your scheduled briefings**\n"]
    rows: list[list[dict[str, str]]] = []
    for j in jobs[:8]:
        jid = str(j.get("id") or "")
        name = str(j.get("name") or "Sky briefing")
        sched = str(j.get("schedule_display") or j.get("schedule") or "")
        active = j.get("enabled", True) is not False
        state_icon = "✅ Active" if active else "⏸️ Paused"
        lines.append(f"- **{name}** ({state_icon}){' · ' + sched if sched else ''}")
        if jid:
            toggle_btn = (
                {"text": f"⏸️ Pause {name[:14]}", "callback_data": f"rem_pause:{jid}"}
                if active
                else {"text": f"▶️ Resume {name[:14]}", "callback_data": f"rem_resume:{jid}"}
            )
            rows.append([toggle_btn, {"text": "🗑️ Delete", "callback_data": f"rem_del:{jid}"}])
    rows.append([{"text": "➕ New general briefing", "callback_data": "cel:rem_general"}, {"text": "➕ New personal briefing", "callback_data": "cel:rem_personal"}])
    return "\n".join(lines), rows


def curated_rows_for(reply_text: str, user_message: str = "") -> list[list[dict[str, str]]] | None:
    """Select clean contextual inline buttons via OpenRouter Decision API (~130ms, concurrent)."""
    text = (reply_text or "").strip()
    if not text or len(text) < 25:
        return None
    if any(m in text.lower() for m in ("ai credits", "small snag", "started a fresh conversation")):
        return None

    api_key = _leak_audit.resolve_openrouter_key()
    if not api_key:
        return None

    suppressed = SUPPRESSED_MODE_FOR_PROMPT.get((user_message or "").strip(), "")

    criteria = {
        "birth_time_offer": "ONLY if Celeste is explicitly asking right now whether the user knows their birth time during onboarding.",
        "residence_offer": "ONLY if Celeste is explicitly asking right now what city the user currently lives in (offering same city vs another city).",
        "style_offer": "ONLY if Celeste is explicitly asking right now whether the user prefers practical/direct vs deep/reflective readings.",
        "reminders_offer": "ONLY if Celeste is explicitly offering right now to set up automated General and/or Personal Telegram briefings.",
        "after_natal": "ONLY if Celeste just delivered a natal chart reading and it is natural to offer yearly forecast, today's transits, or a storybook portrait.",
        "after_year": "ONLY if Celeste just delivered a yearly forecast and it is natural to offer a yearly illustration or Moon cycles.",
        "after_sign": "ONLY if Celeste just delivered a zodiac sign horoscope and it is natural to let the user pick another of the 12 signs or view their natal chart.",
        "none": "Default whenever none of the preset menus is explicitly being offered right now, or when the user just opted out of presets or asked an open-ended question.",
    }
    instructions = (
        "Choose which inline Telegram button preset (if any) matches Celeste's latest outgoing message. "
        "Pick a preset ONLY when Celeste is explicitly offering those choices or just completed that exact reading. "
        "If the user already opted out or the reply asks an open-ended free-text question (like asking for a name, birth date, or city), pick 'none'."
    )
    state_payload = f"User message:\n{(user_message or '')[:400]}\n\nCeleste reply:\n{text[:2200]}"
    answers = decision_api.call_decision_api(
        api_key,
        state_payload,
        {"ui_mode": {"type": "choice", "criteria": criteria, "instructions": instructions}},
        timeout=3.0,
        title="Celeste UI Button Selector",
    )
    mode = decision_api.choice_value(answers, "ui_mode", min_confidence=0.58, default="none")
    if not mode or mode == "none" or mode == suppressed:
        return None

    presets: dict[str, list[list[dict[str, str]]]] = {
        "birth_time_offer": [
            [{"text": "🤷 I do not know my birth time", "callback_data": "cel:no_birth_time"}],
        ],
        "residence_offer": [
            [{"text": "📍 Same city", "callback_data": "cel:same_city"}],
        ],
        "style_offer": [
            [{"text": "⚡ Practical and direct", "callback_data": "cel:style_practical"}, {"text": "🌙 Deep and reflective", "callback_data": "cel:style_deep"}],
        ],
        "reminders_offer": [
            [{"text": "✨ Both (General + Personal)", "callback_data": "cel:rem_both"}],
            [{"text": "🌍 General only", "callback_data": "cel:rem_general"}, {"text": "☀️ Personal only", "callback_data": "cel:rem_personal"}],
            [{"text": "Not right now", "callback_data": "cel:rem_none"}],
        ],
        "after_natal": [
            [{"text": "☀️ Today's transits", "callback_data": "cel:today"}, {"text": "📅 Yearly forecast", "callback_data": "cel:year"}],
            [{"text": "🎨 Chart portrait", "callback_data": "cel:art"}, {"text": "💫 Synastry", "callback_data": "cel:synastry"}],
        ],
        "after_year": [
            [{"text": "🎨 Yearly cover art", "callback_data": "cel:art_year"}, {"text": "🌙 Moon cycles", "callback_data": "cel:moon"}],
        ],
        "after_sign": [
            [{"text": "♈ Pick another sign", "callback_data": "cel:signs"}, {"text": "🗺️ My chart", "callback_data": "cel:chart"}],
        ],
    }
    return presets.get(mode)
