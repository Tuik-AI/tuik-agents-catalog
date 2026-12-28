"""Contextual inline button selection for LinkedIn replies."""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any

import li_config  # noqa: F401  (ensures the tools directory is on sys.path)
import button_selector
from li_copy import HELP_TEXT, WELCOME_TEXT
from li_crons import is_active_cron, list_user_reminders
from li_links import extract_links_as_buttons, has_oauth_connect_button
from li_text import extract_quote_body, is_new_session_text
import store


def visual_review_rows() -> list[list[dict[str, str]]]:
    return [
        [
            {"text": "🚀 Publish Now", "callback_data": "li:publish"},
            {"text": "🗓 Schedule Best Slot", "callback_data": "li:schedule"},
        ],
        [
            {"text": "🔄 Try Different Visual", "callback_data": "li:retry_visual"},
            {"text": "✏️ Tweak Post", "callback_data": "li:rewrite"},
        ],
    ]


def visual_offer_rows() -> list[list[dict[str, str]]]:
    return [
        [
            {"text": "🖼 Add Image", "callback_data": "li:add_image"},
            {"text": "📊 Add Infographic", "callback_data": "li:infographic"},
        ],
        [
            {"text": "✏️ Tweak Story", "callback_data": "li:rewrite"},
            {"text": "🧹 Humanize More", "callback_data": "li:humanize"},
        ],
        [{"text": "✅ Keep Text Only", "callback_data": "li:keep_text"}],
    ]


def approval_card_rows() -> list[list[dict[str, str]]]:
    return [
        [
            {"text": "🚀 Publish Now", "callback_data": "li:publish"},
            {"text": "🗓 Schedule Best Slot", "callback_data": "li:schedule"},
        ],
        [
            {"text": "✏️ Rewrite Hook", "callback_data": "li:rewrite"},
            {"text": "🧹 Humanize More", "callback_data": "li:humanize"},
        ],
        [
            {"text": "🖼 Add Image", "callback_data": "li:add_image"},
            {"text": "📊 Add Infographic", "callback_data": "li:infographic"},
        ],
    ]


def onboarding_rows() -> list[list[dict[str, str]]]:
    return [
        [
            {"text": "📝 Paste My Posts", "callback_data": "li:paste_examples"},
            {"text": "🔍 Import From My URL", "callback_data": "li:import_url"},
        ],
        [
            {"text": "🎙 Style Interview", "callback_data": "li:interview"},
            {"text": "🚫 Add Anti-Example", "callback_data": "li:add_anti_example"},
        ],
    ]


def reminder_control_rows() -> list[list[dict[str, str]]]:
    rows: list[list[dict[str, str]]] = []
    for idx, reminder in enumerate(list_user_reminders()[:5], start=1):
        job_id = str(reminder.get("id") or "").strip()
        if not job_id:
            continue
        toggle = (
            {"text": f"⏸ Pause #{idx}", "callback_data": f"li:cr:p:{job_id}"}
            if is_active_cron(reminder)
            else {"text": f"▶️ Resume #{idx}", "callback_data": f"li:cr:r:{job_id}"}
        )
        rows.append([toggle, {"text": f"🗑 Remove #{idx}", "callback_data": f"li:cr:d:{job_id}"}])
    return rows


def _is_welcome_copy(text: str) -> bool:
    stripped = (text or "").strip()
    return stripped == WELCOME_TEXT.strip() or stripped.startswith(
        (
            "✍️ **Hey, welcome to your LinkedIn Agent",
            "✍️ *Hey, welcome to your LinkedIn Agent",
            "✍️ **Welcome to your Linkedin Agent",
            "✍️ *Welcome to your Linkedin Agent",
        )
    )


def _stage_fallback_rows(stage: str, turn_state: dict[str, Any] | None, text: str) -> list[list[dict[str, str]]]:
    if stage == "published":
        return []
    if stage == "visual_offer":
        return visual_offer_rows()
    if stage == "approval":
        return visual_review_rows() if (turn_state or {}).get("has_image") else approval_card_rows()
    if stage == "onboarding" or text.startswith(("🎨 **Your Writing Style", "🎨 *Your Writing Style")) or _is_welcome_copy(text):
        return onboarding_rows()
    return []


def build_inline_keyboard_rows(text: str, *, turn_state: dict[str, Any] | None = None) -> list[list[dict[str, str]]]:
    if not text:
        return []
    _, rows = extract_links_as_buttons(text)
    if text.startswith(("⏰ **Your LinkedIn Reminders (", "⏰ *Your LinkedIn Reminders (")):
        return rows + reminder_control_rows()
    if has_oauth_connect_button(rows):
        return rows
    return rows + _stage_fallback_rows(str((turn_state or {}).get("stage") or ""), turn_state, text)


def deterministic_outbound_buttons(
    text: str,
    extracted_url_rows: list[list[dict[str, str]]],
    turn_state: dict[str, Any] | None,
) -> list[list[dict[str, str]]] | None:
    if is_new_session_text(text):
        return []
    if text.startswith(("⏰ **Your LinkedIn Reminders (", "⏰ *Your LinkedIn Reminders (", "🎨 **Your Writing Style", "🎨 *Your Writing Style")) or _is_welcome_copy(text):
        return build_inline_keyboard_rows(text, turn_state=turn_state)
    if text.strip() == HELP_TEXT.strip():
        return extracted_url_rows
    if has_oauth_connect_button(extracted_url_rows):
        return extracted_url_rows
    if text.startswith(("⚠️ **Your AI model credits ran out**", "⚠️ *Your AI model credits ran out*")):
        return extracted_url_rows
    return None


def ensure_blockquote_draft_saved(text: str) -> None:
    body = extract_quote_body(text)
    if len(body.split()) < 25:
        return
    first_line = next((line.strip() for line in body.splitlines() if line.strip()), "LinkedIn Post Draft")
    store.save_draft(content=body, title=first_line[:60], status="draft")


async def select_buttons_for_outbound(
    text: str,
    *,
    turn_state: dict[str, Any] | None = None,
    url_rows: list[list[dict[str, str]]] | None = None,
) -> list[list[dict[str, str]]]:
    if is_new_session_text(text):
        return []
    if not text and not url_rows:
        return []

    if url_rows is None:
        _, extracted_url_rows = extract_links_as_buttons(text)
    else:
        extracted_url_rows = list(url_rows)

    deterministic = deterministic_outbound_buttons(text, extracted_url_rows, turn_state)
    if deterministic is not None:
        return deterministic

    ts = turn_state or {}
    decision = await asyncio.to_thread(
        button_selector.select_telegram_buttons,
        text,
        user_message=str(ts.get("user_message") or ""),
        turn_tools=list(ts.get("tools") or []),
        turn_events=list(ts.get("events") or []),
        has_media=bool(ts.get("has_image")),
    )
    if decision.get("ran"):
        if decision.get("contains_full_post_draft"):
            with contextlib.suppress(Exception):
                ensure_blockquote_draft_saved(text)
        seen_urls = {btn["url"] for row in extracted_url_rows for btn in row if "url" in btn}
        opt_url_rows = [
            row
            for row in list(decision.get("url_rows") or [])
            if not all("url" in btn and btn["url"] in seen_urls for btn in row)
        ]
        return extracted_url_rows + list(decision.get("rows") or []) + opt_url_rows

    fallback_rows = build_inline_keyboard_rows(text, turn_state=turn_state)
    seen = {btn["url"] for row in extracted_url_rows for btn in row if "url" in btn}
    extra = [row for row in fallback_rows if not all("url" in btn and btn["url"] in seen for btn in row)]
    return extracted_url_rows + extra


def to_ptb_markup(rows: list[list[dict[str, str]]]) -> Any:
    if not rows:
        return None
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup

    keyboard = []
    for row in rows:
        button_row = []
        for spec in row:
            if "url" in spec:
                button_row.append(InlineKeyboardButton(spec["text"], url=spec["url"]))
            else:
                button_row.append(InlineKeyboardButton(spec["text"], callback_data=spec["callback_data"]))
        if button_row:
            keyboard.append(button_row)
    return InlineKeyboardMarkup(keyboard) if keyboard else None
