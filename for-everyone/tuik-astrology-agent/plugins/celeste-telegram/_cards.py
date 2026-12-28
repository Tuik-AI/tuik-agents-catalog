"""Curated 4-language Telegram cards, 12-sign keyboard, briefings manager, and Decision API buttons."""

from __future__ import annotations

import json
from typing import Any

from . import _constants  # noqa: F401
from . import _i18n as i18n
from . import _leak_audit
from . import decision_api
from ._constants import (
    PROFILE_DIR,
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


def format_welcome_card(lang: str = "") -> tuple[str, list[list[dict[str, str]]]]:
    loc = i18n.resolve_lang(lang)
    owner, profs = _load_owner_and_profiles()
    if owner:
        name = owner.get("name") or "friend"
        sign_txt = f" ({owner['sun_sign_hint']})" if owner.get("sun_sign_hint") else ""
        city_txt = f" · 📍 {owner['current_city']}" if owner.get("current_city") else ""
        extra = i18n.t("welcome_extra_profiles", loc).format(count=len(profs)) if len(profs) > 1 else ""
        text = i18n.t("welcome_return_head", loc).format(name=name, sign_txt=sign_txt, city_txt=city_txt, extra=extra)
        rows = [
            [{"text": i18n.t("btn_chart", loc), "callback_data": "cel:chart"}, {"text": i18n.t("btn_today", loc), "callback_data": "cel:today"}],
            [{"text": i18n.t("btn_year", loc), "callback_data": "cel:year"}, {"text": i18n.t("btn_signs", loc), "callback_data": "cel:signs"}],
            [{"text": i18n.t("btn_moon", loc), "callback_data": "cel:moon"}, {"text": i18n.t("btn_profiles", loc), "callback_data": "cel:profiles"}],
        ]
        return text, rows

    text = i18n.t("welcome_fresh", loc)
    rows = [
        [{"text": i18n.t("btn_onboard", loc), "callback_data": "cel:onboard"}, {"text": i18n.t("btn_signs", loc), "callback_data": "cel:signs"}],
        [{"text": i18n.t("btn_today", loc), "callback_data": "cel:today"}, {"text": i18n.t("btn_news", loc), "callback_data": "cel:news"}],
    ]
    return text, rows


def format_help_card(lang: str = "") -> tuple[str, list[list[dict[str, str]]]]:
    loc = i18n.resolve_lang(lang)
    text = i18n.t("help", loc)
    rows = [
        [{"text": i18n.t("btn_signs", loc), "callback_data": "cel:signs"}, {"text": i18n.t("btn_chart", loc), "callback_data": "cel:chart"}],
        [{"text": i18n.t("btn_reminders", loc), "callback_data": "cel:reminders"}, {"text": i18n.t("btn_art", loc), "callback_data": "cel:art"}],
    ]
    return text, rows


def format_signs_picker_card(lang: str = "") -> tuple[str, list[list[dict[str, str]]]]:
    loc = i18n.resolve_lang(lang)
    text = i18n.t("signs_picker", loc)
    signs = i18n.sign_labels(loc)
    rows: list[list[dict[str, str]]] = []
    for i in range(0, len(signs), 2):
        row = []
        for slug, glyph, sign_name in signs[i : i + 2]:
            row.append({"text": f"{glyph} {sign_name}", "callback_data": f"cel:sign:{slug}"})
        rows.append(row)
    return text, rows


def format_profiles_card(lang: str = "") -> tuple[str, list[list[dict[str, str]]]]:
    loc = i18n.resolve_lang(lang)
    _owner, profs = _load_owner_and_profiles()
    if not profs:
        text = i18n.t("profiles_empty", loc)
        rows = [
            [{"text": i18n.t("btn_onboard", loc), "callback_data": "cel:onboard"}, {"text": i18n.t("btn_add_person", loc), "callback_data": "cel:add_person"}],
        ]
        return text, rows

    lines = [i18n.t("profiles_title", loc)]
    for p in profs[:15]:
        badge = i18n.t("primary_badge", loc) if p.get("is_owner") else f"🌿 {str(p.get('relation') or 'other').capitalize()}"
        sign_bit = p.get("sun_sign_hint") or "-"
        bdate = p.get("birth_date") or "-"
        city = p.get("current_city") or p.get("birth_city") or ""
        city_part = f" · 📍 {city}" if city else ""
        lines.append(f"• **{p['name']}** ({badge})\n  {sign_bit} · {bdate}{city_part}\n")
    lines.append(i18n.t("profiles_footer", loc))
    rows = [
        [{"text": i18n.t("btn_add_person", loc), "callback_data": "cel:add_person"}, {"text": i18n.t("btn_synastry", loc), "callback_data": "cel:synastry"}],
        [{"text": i18n.t("btn_chart", loc), "callback_data": "cel:chart"}, {"text": i18n.t("btn_year", loc), "callback_data": "cel:year"}],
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


def mutate_user_reminder(op: str, job_id: str, lang: str = "") -> tuple[bool, str]:
    loc = i18n.resolve_lang(lang)
    if not CRON_JOBS_FILE.is_file():
        return False, i18n.t("rem_none_found", loc)
    try:
        data = json.loads(CRON_JOBS_FILE.read_text(encoding="utf-8"))
        jobs = data.get("jobs", []) if isinstance(data, dict) else []
    except Exception:
        return False, i18n.t("rem_read_err", loc)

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
        return False, i18n.t("rem_not_found", loc)
    try:
        data["jobs"] = new_jobs
        CRON_JOBS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        return False, i18n.t("rem_save_err", loc)
    key_map = {"pause": "rem_paused", "resume": "rem_resumed", "remove": "rem_deleted"}
    return True, i18n.t(key_map.get(op, "cb_done"), loc)


def format_reminders_card(lang: str = "") -> tuple[str, list[list[dict[str, str]]]]:
    loc = i18n.resolve_lang(lang)
    jobs = _read_jobs()
    if not jobs:
        text = i18n.t("reminders_empty", loc)
        rows = [
            [{"text": i18n.t("btn_rem_both", loc), "callback_data": "cel:rem_both"}],
            [{"text": i18n.t("btn_rem_general", loc), "callback_data": "cel:rem_general"}, {"text": i18n.t("btn_rem_personal", loc), "callback_data": "cel:rem_personal"}],
        ]
        return text, rows

    lines = [i18n.t("reminders_title", loc)]
    rows: list[list[dict[str, str]]] = []
    for j in jobs[:8]:
        jid = str(j.get("id") or "")
        name = str(j.get("name") or "Sky briefing")
        sched = str(j.get("schedule_display") or j.get("schedule") or "")
        active = j.get("enabled", True) is not False
        state_icon = i18n.t("active_badge", loc) if active else i18n.t("paused_badge", loc)
        lines.append(f"- **{name}** ({state_icon}){' · ' + sched if sched else ''}")
        if jid:
            toggle_btn = (
                {"text": f"{i18n.t('btn_pause', loc)} {name[:12]}", "callback_data": f"rem_pause:{jid}"}
                if active
                else {"text": f"{i18n.t('btn_resume', loc)} {name[:12]}", "callback_data": f"rem_resume:{jid}"}
            )
            rows.append([toggle_btn, {"text": i18n.t("btn_delete", loc), "callback_data": f"rem_del:{jid}"}])
    rows.append([{"text": i18n.t("btn_new_general", loc), "callback_data": "cel:rem_general"}, {"text": i18n.t("btn_new_personal", loc), "callback_data": "cel:rem_personal"}])
    return "\n".join(lines), rows


def curated_rows_for(reply_text: str, user_message: str = "", lang: str = "") -> list[list[dict[str, str]]] | None:
    """Select clean contextual inline buttons via OpenRouter Decision API (~130ms, concurrent)."""
    loc = i18n.resolve_lang(lang)
    text = (reply_text or "").strip()
    if not text or len(text) < 25:
        return None
    low = text.lower()
    if any(m in low for m in ("openrouter.ai/settings/credits", "started a fresh conversation", "nova conversa", "conversación nueva", "nouvelle conversation")):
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
            [{"text": i18n.t("btn_no_birth_time", loc), "callback_data": "cel:no_birth_time"}],
        ],
        "residence_offer": [
            [{"text": i18n.t("btn_same_city", loc), "callback_data": "cel:same_city"}],
        ],
        "style_offer": [
            [{"text": i18n.t("btn_style_practical", loc), "callback_data": "cel:style_practical"}, {"text": i18n.t("btn_style_deep", loc), "callback_data": "cel:style_deep"}],
        ],
        "reminders_offer": [
            [{"text": i18n.t("btn_rem_both", loc), "callback_data": "cel:rem_both"}],
            [{"text": i18n.t("btn_rem_general", loc), "callback_data": "cel:rem_general"}, {"text": i18n.t("btn_rem_personal", loc), "callback_data": "cel:rem_personal"}],
            [{"text": i18n.t("btn_rem_none", loc), "callback_data": "cel:rem_none"}],
        ],
        "after_natal": [
            [{"text": i18n.t("btn_today_transits", loc), "callback_data": "cel:today"}, {"text": i18n.t("btn_year", loc), "callback_data": "cel:year"}],
            [{"text": i18n.t("btn_chart_portrait", loc), "callback_data": "cel:art"}, {"text": i18n.t("btn_synastry", loc), "callback_data": "cel:synastry"}],
        ],
        "after_year": [
            [{"text": i18n.t("btn_year_cover", loc), "callback_data": "cel:art_year"}, {"text": i18n.t("btn_moon", loc), "callback_data": "cel:moon"}],
        ],
        "after_sign": [
            [{"text": i18n.t("btn_other_sign", loc), "callback_data": "cel:signs"}, {"text": i18n.t("btn_chart", loc), "callback_data": "cel:chart"}],
        ],
    }
    return presets.get(mode)
