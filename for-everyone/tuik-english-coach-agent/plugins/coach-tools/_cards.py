"""Welcome cards and quick-start inline button layouts for English Coach Agent."""

from __future__ import annotations

from typing import Any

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


def build_welcome_text(profile: dict[str, Any] | None = None) -> str:
    data = profile if isinstance(profile, dict) else {}
    name = str(data.get("name") or "").strip()
    dialect_label = str(data.get("dialect_label") or "").strip()
    level = str(data.get("level") or "").strip()
    level_label = str(data.get("level_label") or "").strip()

    if name and dialect_label and level:
        level_str = f"{level} ({level_label})" if level_label else level
        return (
            f"{WELCOME_BACK_MARKER} **{name}**! 🌟\n\n"
            f"You're set to **{dialect_label}** at **{level_str}**.\n"
            "Send a message or voice note anytime, or pick a quick start below:"
        )

    return (
        f"{WELCOME_FRESH_MARKER} 🌟\n\n"
        "Write to me or send a voice note anytime. I always reply in English, matched to your level.\n\n"
        "Pick British or American English below, or jump straight into a quick start:"
    )


def welcome_rows(profile: dict[str, Any] | None = None) -> list[list[dict[str, str]]]:
    data = profile if isinstance(profile, dict) else {}
    has_setup = bool(data.get("dialect") and data.get("level"))
    if has_setup:
        return [
            [
                {"text": "🗣️ Quick Practice", "callback_data": "ec:act:practice"},
                {"text": "📝 5-Question Quiz", "callback_data": "ec:act:quiz"},
            ],
            [
                {"text": "📚 5 New Words", "callback_data": "ec:act:words"},
                {"text": "📊 My Progress", "callback_data": "ec:act:progress"},
            ],
        ]
    return [
        [
            {"text": "🇬🇧 British English", "callback_data": "ec:act:dialect_uk"},
            {"text": "🇺🇸 American English", "callback_data": "ec:act:dialect_us"},
        ],
        [
            {"text": "🎯 Test My Level", "callback_data": "ec:act:test_level"},
            {"text": "🗣️ Quick Practice", "callback_data": "ec:act:practice"},
        ],
        [
            {"text": "📝 5-Question Quiz", "callback_data": "ec:act:quiz"},
            {"text": "📚 5 New Words", "callback_data": "ec:act:words"},
        ],
    ]


def curated_rows_for(text: str, profile: dict[str, Any] | None = None) -> list[list[dict[str, str]]] | None:
    stripped = (text or "").strip()
    if not stripped:
        return None
    if stripped.startswith(WELCOME_FRESH_MARKER):
        return welcome_rows(profile)
    if stripped.startswith(WELCOME_BACK_MARKER) and "quick start below:" in stripped.lower():
        return welcome_rows(profile)
    return None
