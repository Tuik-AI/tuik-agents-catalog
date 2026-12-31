"""Welcome cards, max-4 quick-start layouts, and Decision API buttons for English Coach Agent."""

from __future__ import annotations

from typing import Any

from . import _i18n as i18n
from . import _leak_audit
from . import decision_api

CALLBACK_PATTERN = r"^ec:"
MAX_INLINE_BUTTONS = 4

WELCOME_FRESH_MARKER = "👋 **Welcome to Your English Coach!**"
WELCOME_BACK_MARKER = "👋 Welcome back,"

ACTION_PROMPTS: dict[str, str] = {
    "ec:act:dialect_uk": (
        "I want to learn British English. Please save British English to my profile right away, "
        "confirm warmly in one line, and ask only for my name or level if either is still missing."
    ),
    "ec:act:dialect_us": (
        "I want to learn American English. Please save American English to my profile right away, "
        "confirm warmly in one line, and ask only for my name or level if either is still missing."
    ),
    "ec:act:test_level": (
        "Test me! Please check my English level with a quick 5-question placement test, one question at a time."
    ),
    "ec:act:practice": (
        "Let's practise English with a short conversation that matches my saved level and English variety."
    ),
    "ec:act:quiz": (
        "Please give me a short 5-question quiz for my level and saved English variety. "
        "Check if any saved vocabulary cards are due first and mix them in one card at a time."
    ),
    "ec:act:words": (
        "Please teach me 5 useful English words or phrases for my level and saved English variety, "
        "and save useful new ones to my vocabulary deck using simple English meanings."
    ),
    "ec:act:progress": (
        "Please show my saved profile (name, English variety, level, goal), recurring mistakes, "
        "and vocabulary deck progress, then suggest what to practise next."
    ),
}

SUPPRESSED_MODE_FOR_PROMPT: dict[str, str] = {
    ACTION_PROMPTS["ec:act:dialect_uk"]: "dialect_choice",
    ACTION_PROMPTS["ec:act:dialect_us"]: "dialect_choice",
    ACTION_PROMPTS["ec:act:test_level"]: "placement_offer",
    ACTION_PROMPTS["ec:act:practice"]: "after_activity",
    ACTION_PROMPTS["ec:act:quiz"]: "after_activity",
    ACTION_PROMPTS["ec:act:words"]: "after_activity",
    ACTION_PROMPTS["ec:act:progress"]: "after_activity",
}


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


def build_welcome_text(profile: dict[str, Any] | None = None, lang: str = "") -> str:
    loc = i18n.resolve_lang(lang)
    data = profile if isinstance(profile, dict) else {}
    name = str(data.get("name") or "").strip()
    dialect_label = str(data.get("dialect_label") or "").strip()
    level = str(data.get("level") or "").strip()
    level_label = str(data.get("level_label") or "").strip()

    if name and dialect_label and level:
        level_str = f"{level} ({level_label})" if level_label else level
        return i18n.t("welcome_back", loc).format(name=name, dialect_label=dialect_label, level_str=level_str)

    return i18n.t("welcome_fresh", loc)


def welcome_rows(profile: dict[str, Any] | None = None, lang: str = "") -> list[list[dict[str, str]]]:
    loc = i18n.resolve_lang(lang)
    data = profile if isinstance(profile, dict) else {}
    has_setup = bool(data.get("dialect") and data.get("level"))
    if has_setup:
        return cap_rows([
            [
                {"text": i18n.t("btn_practice", loc), "callback_data": "ec:act:practice"},
                {"text": i18n.t("btn_quiz", loc), "callback_data": "ec:act:quiz"},
            ],
            [
                {"text": i18n.t("btn_words", loc), "callback_data": "ec:act:words"},
                {"text": i18n.t("btn_progress", loc), "callback_data": "ec:act:progress"},
            ],
        ])
    return cap_rows([
        [
            {"text": i18n.t("btn_uk", loc), "callback_data": "ec:act:dialect_uk"},
            {"text": i18n.t("btn_us", loc), "callback_data": "ec:act:dialect_us"},
        ],
        [
            {"text": i18n.t("btn_test_level", loc), "callback_data": "ec:act:test_level"},
            {"text": i18n.t("btn_practice", loc), "callback_data": "ec:act:practice"},
        ],
    ])


def static_rows_for(text: str, profile: dict[str, Any] | None = None, lang: str = "") -> list[list[dict[str, str]]] | None:
    stripped = (text or "").strip()
    if not stripped:
        return None
    low = stripped.lower()
    if any(low.startswith(m) for m in i18n.all_markers_for("welcome_fresh")):
        return welcome_rows(profile, lang=lang)
    if stripped.startswith("👋") and any(
        cue in low for cue in ("quick start below:", "acceso rápido abajo:", "raccourci ci-dessous", "atalho abaixo:")
    ):
        return welcome_rows(profile, lang=lang)
    return None


_UI_CRITERIA = {
    "dialect_choice": "ONLY if the coach is explicitly asking right now whether the learner wants British English or American English.",
    "placement_offer": "ONLY if the coach is explicitly asking for the learner's English level (A1-C2) or offering to test their level right now.",
    "after_activity": "ONLY if the coach just finished a quiz, placement test, vocabulary set, or feedback round and is explicitly offering next activity choices (practice, quiz, new words, or progress).",
    "none": "Default for normal conversation turns, mid-quiz questions, mid-placement questions, vocabulary review questions, or any open-ended reply where buttons are not needed.",
}
_UI_INSTRUCTIONS = (
    "Choose which inline Telegram button preset (if any) directly helps the learner respond to the English Coach's latest reply. "
    "Default to 'none' on normal conversation turns, active quizzes, or open-ended questions. "
    "Pick a preset ONLY when the coach is explicitly offering those exact quick-tap choices right now."
)


def _should_skip_contextual_buttons(text: str) -> bool:
    if not text or len(text) < 25:
        return True
    low = text.lower()
    if "openrouter.ai/settings/credits" in low:
        return True
    return any(
        low.startswith(m)
        for key in ("new_head", "help", "stop", "deflection", "snag", "credits_out")
        for m in i18n.all_markers_for(key)
    )


def _preset_rows_for_mode(mode: str, loc: str) -> list[list[dict[str, str]]] | None:
    presets: dict[str, list[list[dict[str, str]]]] = {
        "dialect_choice": [[
            {"text": i18n.t("btn_uk", loc), "callback_data": "ec:act:dialect_uk"},
            {"text": i18n.t("btn_us", loc), "callback_data": "ec:act:dialect_us"},
        ]],
        "placement_offer": [[
            {"text": i18n.t("btn_test_level", loc), "callback_data": "ec:act:test_level"},
        ]],
        "after_activity": [
            [
                {"text": i18n.t("btn_practice", loc), "callback_data": "ec:act:practice"},
                {"text": i18n.t("btn_quiz", loc), "callback_data": "ec:act:quiz"},
            ],
            [
                {"text": i18n.t("btn_words", loc), "callback_data": "ec:act:words"},
                {"text": i18n.t("btn_progress", loc), "callback_data": "ec:act:progress"},
            ],
        ],
    }
    chosen = presets.get(mode)
    return cap_rows(chosen) if chosen else None


def _select_contextual_rows(
    reply_text: str,
    user_message: str,
    profile: dict[str, Any] | None,
    loc: str,
) -> list[list[dict[str, str]]] | None:
    text = (reply_text or "").strip()
    if _should_skip_contextual_buttons(text):
        return None
    api_key = _leak_audit._resolve_openrouter_key()
    if not api_key:
        return None

    suppressed = SUPPRESSED_MODE_FOR_PROMPT.get((user_message or "").strip(), "")
    state_payload = f"Learner message:\n{(user_message or '')[:400]}\n\nCoach reply:\n{text[:2200]}"
    answers = decision_api.call_decision_api(
        api_key,
        state_payload,
        {"ui_mode": {"type": "choice", "criteria": _UI_CRITERIA, "instructions": _UI_INSTRUCTIONS}},
        timeout=3.0,
        title="English Coach UI Button Selector",
    )
    mode = decision_api.choice_value(answers, "ui_mode", min_confidence=0.60, default="none")
    if not mode or mode == "none" or mode == suppressed:
        return None

    low = text.lower()
    data = profile if isinstance(profile, dict) else {}
    if mode == "dialect_choice" and data.get("dialect") and "dialect" not in low and "british" not in low:
        return None
    if mode == "placement_offer" and data.get("level") and "test" not in low and "level" not in low:
        return None
    return _preset_rows_for_mode(mode, loc)


def curated_rows_for(
    text: str,
    user_message: str = "",
    profile: dict[str, Any] | None = None,
    lang: str = "",
) -> list[list[dict[str, str]]] | None:
    static = static_rows_for(text, profile=profile, lang=lang)
    if static is not None:
        return cap_rows(static)
    loc = i18n.resolve_lang(lang)
    return _select_contextual_rows(text, user_message, profile, loc)
