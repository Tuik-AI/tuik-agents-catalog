"""Contextual inline button selection for LinkedIn replies."""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any

import li_config  # noqa: F401  (ensures the tools directory is on sys.path)
import button_selector
from li_copy import HELP_TEXT, WELCOME_TEXT
from li_crons import is_active_cron, list_user_reminders
import li_i18n
from li_links import extract_links_as_buttons, has_oauth_connect_button
from li_text import extract_quote_body, is_new_session_text
import store


def visual_review_rows() -> list[list[dict[str, str]]]:
    return [
        [
            {"text": li_i18n.t("btn_publish"), "callback_data": "li:publish"},
            {"text": li_i18n.t("btn_schedule"), "callback_data": "li:schedule"},
        ],
        [
            {"text": li_i18n.t("btn_retry_visual"), "callback_data": "li:retry_visual"},
            {"text": li_i18n.t("btn_tweak_post"), "callback_data": "li:rewrite"},
        ],
    ]


def visual_offer_rows() -> list[list[dict[str, str]]]:
    return [
        [
            {"text": li_i18n.t("btn_add_image"), "callback_data": "li:add_image"},
            {"text": li_i18n.t("btn_add_infographic"), "callback_data": "li:infographic"},
        ],
        [
            {"text": li_i18n.t("btn_tweak_story"), "callback_data": "li:rewrite"},
            {"text": li_i18n.t("btn_humanize"), "callback_data": "li:humanize"},
        ],
        [{"text": li_i18n.t("btn_keep_text"), "callback_data": "li:keep_text"}],
    ]


def approval_card_rows() -> list[list[dict[str, str]]]:
    return [
        [
            {"text": li_i18n.t("btn_publish"), "callback_data": "li:publish"},
            {"text": li_i18n.t("btn_schedule"), "callback_data": "li:schedule"},
        ],
        [
            {"text": li_i18n.t("btn_rewrite_hook"), "callback_data": "li:rewrite"},
            {"text": li_i18n.t("btn_humanize"), "callback_data": "li:humanize"},
        ],
        [
            {"text": li_i18n.t("btn_add_image"), "callback_data": "li:add_image"},
            {"text": li_i18n.t("btn_add_infographic"), "callback_data": "li:infographic"},
        ],
    ]


def onboarding_rows() -> list[list[dict[str, str]]]:
    return [
        [
            {"text": li_i18n.t("btn_paste_posts"), "callback_data": "li:paste_examples"},
            {"text": li_i18n.t("btn_import_url"), "callback_data": "li:import_url"},
        ],
        [
            {"text": li_i18n.t("btn_interview"), "callback_data": "li:interview"},
            {"text": li_i18n.t("btn_add_anti"), "callback_data": "li:add_anti_example"},
        ],
    ]


def reminder_control_rows() -> list[list[dict[str, str]]]:
    rows: list[list[dict[str, str]]] = []
    for idx, reminder in enumerate(list_user_reminders()[:5], start=1):
        job_id = str(reminder.get("id") or "").strip()
        if not job_id:
            continue
        toggle = (
            {"text": li_i18n.t("btn_pause_num", idx=idx), "callback_data": f"li:cr:p:{job_id}"}
            if is_active_cron(reminder)
            else {"text": li_i18n.t("btn_resume_num", idx=idx), "callback_data": f"li:cr:r:{job_id}"}
        )
        rows.append([toggle, {"text": li_i18n.t("btn_remove_num", idx=idx), "callback_data": f"li:cr:d:{job_id}"}])
    return rows


def _is_welcome_copy(text: str) -> bool:
    stripped = (text or "").strip()
    return stripped == WELCOME_TEXT.strip() or stripped.startswith(
        (
            "✍️ **Hey, welcome to your LinkedIn Agent",
            "✍️ *Hey, welcome to your LinkedIn Agent",
            "✍️ **Welcome to your Linkedin Agent",
            "✍️ *Welcome to your Linkedin Agent",
            *li_i18n.all_prefixes("welcome"),
        )
    )


def _is_style_copy(text: str) -> bool:
    return (text or "").startswith(("🎨 **Your Writing Style", "🎨 *Your Writing Style", *li_i18n.all_prefixes("style_header_prefix")))


def _is_reminders_copy(text: str) -> bool:
    return (text or "").startswith(("⏰ **Your LinkedIn Reminders (", "⏰ *Your LinkedIn Reminders (", *li_i18n.all_prefixes("reminders_header_prefix")))


def _is_help_copy(text: str) -> bool:
    stripped = (text or "").strip()
    return stripped == HELP_TEXT.strip() or stripped.startswith(li_i18n.all_prefixes("help"))


def _is_credits_copy(text: str) -> bool:
    return (text or "").startswith(("⚠️ **Your AI model credits ran out**", "⚠️ *Your AI model credits ran out*", *li_i18n.all_prefixes("credits_exhausted")))


def _stage_fallback_rows(stage: str, turn_state: dict[str, Any] | None, text: str) -> list[list[dict[str, str]]]:
    if stage == "published":
        return []
    if stage == "visual_offer":
        return visual_offer_rows()
    if stage == "approval":
        return visual_review_rows() if (turn_state or {}).get("has_image") else approval_card_rows()
    if stage == "onboarding" or _is_style_copy(text) or _is_welcome_copy(text):
        return onboarding_rows()
    return []


def build_inline_keyboard_rows(text: str, *, turn_state: dict[str, Any] | None = None) -> list[list[dict[str, str]]]:
    if not text:
        return []
    _, rows = extract_links_as_buttons(text)
    if _is_reminders_copy(text):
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
    if _is_reminders_copy(text) or _is_style_copy(text) or _is_welcome_copy(text):
        return build_inline_keyboard_rows(text, turn_state=turn_state)
    if _is_help_copy(text):
        return extracted_url_rows
    if has_oauth_connect_button(extracted_url_rows):
        return extracted_url_rows
    if _is_credits_copy(text):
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
