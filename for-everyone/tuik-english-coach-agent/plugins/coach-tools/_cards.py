"""Welcome cards and quick-start inline button layouts for English Coach Agent."""

from __future__ import annotations

from typing import Any

from . import _i18n as i18n

CALLBACK_PATTERN = r"^ec:"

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
        return [
            [
                {"text": i18n.t("btn_practice", loc), "callback_data": "ec:act:practice"},
                {"text": i18n.t("btn_quiz", loc), "callback_data": "ec:act:quiz"},
            ],
            [
                {"text": i18n.t("btn_words", loc), "callback_data": "ec:act:words"},
                {"text": i18n.t("btn_progress", loc), "callback_data": "ec:act:progress"},
            ],
        ]
    return [
        [
            {"text": i18n.t("btn_uk", loc), "callback_data": "ec:act:dialect_uk"},
            {"text": i18n.t("btn_us", loc), "callback_data": "ec:act:dialect_us"},
        ],
        [
            {"text": i18n.t("btn_test_level", loc), "callback_data": "ec:act:test_level"},
            {"text": i18n.t("btn_practice", loc), "callback_data": "ec:act:practice"},
        ],
        [
            {"text": i18n.t("btn_quiz", loc), "callback_data": "ec:act:quiz"},
            {"text": i18n.t("btn_words", loc), "callback_data": "ec:act:words"},
        ],
    ]


def curated_rows_for(text: str, profile: dict[str, Any] | None = None, lang: str = "") -> list[list[dict[str, str]]] | None:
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
