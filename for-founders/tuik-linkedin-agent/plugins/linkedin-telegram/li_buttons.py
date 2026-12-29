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


MAX_INLINE_BUTTONS = 4

_CONFIRM_APPROVE_I18N: dict[str, str] = {
    "cancel_post": "btn_approve_cancel_post",
    "voice_reset": "btn_approve_reset_voice",
    "draft_delete": "btn_approve_delete_draft",
    "reminder_delete": "btn_approve_remove",
}


def cap_button_rows(
    rows: list[list[dict[str, str]]],
    max_buttons: int = MAX_INLINE_BUTTONS,
) -> list[list[dict[str, str]]]:
    """Deduplicate and strictly cap total inline buttons at <= max_buttons (default 4)."""
    cap = max(0, min(int(max_buttons), MAX_INLINE_BUTTONS))
    if cap == 0 or not rows:
        return []
    out: list[list[dict[str, str]]] = []
    seen_keys: set[tuple[str, str]] = set()
    total = 0
    for row in rows:
        if not isinstance(row, list) or total >= cap:
            continue
        clean_row: list[dict[str, str]] = []
        for spec in row:
            if not isinstance(spec, dict) or total >= cap:
                continue
            text = str(spec.get("text") or "").strip()
            if not text:
                continue
            if "url" in spec:
                target = str(spec.get("url") or "").strip()
                if not target:
                    continue
                dedup = ("url", target)
                btn = {"text": text, "url": target}
            else:
                target = str(spec.get("callback_data") or "").strip()
                if not target:
                    continue
                dedup = ("cb", target)
                btn = {"text": text, "callback_data": target}
            if dedup in seen_keys:
                continue
            seen_keys.add(dedup)
            clean_row.append(btn)
            total += 1
        if clean_row:
            out.append(clean_row)
    return out


def confirmation_rows(
    pending_items: list[dict[str, Any]],
    *,
    lang: str | None = None,
) -> list[list[dict[str, str]]]:
    """Build localized Cancel/Approve rows for destructive actions (Cancel first, max 4 buttons)."""
    rows: list[list[dict[str, str]]] = []
    cancel_lbl = li_i18n.t("btn_cancel", lang=lang)
    for item in (pending_items or [])[:2]:
        tok = str(item.get("token") or "").strip()
        if not tok:
            continue
        kind = str(item.get("kind") or "").strip()
        approve_key = _CONFIRM_APPROVE_I18N.get(kind, "btn_approve_remove")
        approve_lbl = li_i18n.t(approve_key, lang=lang)
        rows.append(
            [
                {"text": cancel_lbl, "callback_data": f"li:cf:no:{tok}"},
                {"text": approve_lbl, "callback_data": f"li:cf:ok:{tok}"},
            ]
        )
    return cap_button_rows(rows, MAX_INLINE_BUTTONS)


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
            {"text": li_i18n.t("btn_keep_text"), "callback_data": "li:keep_text"},
        ],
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


def reminder_control_rows(*, page: int = 0, lang: str | None = None) -> list[list[dict[str, str]]]:
    """Paginated reminder buttons strictly capped at <= 4 buttons per view (including nav)."""
    reminders = [r for r in list_user_reminders()[:10] if str(r.get("id") or "").strip()]
    if not reminders:
        return []

    def _pair_row(reminder: dict[str, Any], idx: int, page_idx: int) -> list[dict[str, str]]:
        job_id = str(reminder.get("id") or "").strip()
        toggle = (
            {"text": li_i18n.t("btn_pause_num", lang=lang, idx=idx), "callback_data": f"li:cr:p:{job_id}:{page_idx}"}
            if is_active_cron(reminder)
            else {"text": li_i18n.t("btn_resume_num", lang=lang, idx=idx), "callback_data": f"li:cr:r:{job_id}:{page_idx}"}
        )
        remove = {"text": li_i18n.t("btn_remove_num", lang=lang, idx=idx), "callback_data": f"li:rem_del:{job_id}:{page_idx}"}
        return [toggle, remove]

    if len(reminders) <= 2:
        rows = [_pair_row(rem, idx, 0) for idx, rem in enumerate(reminders, start=1)]
        return cap_button_rows(rows, MAX_INLINE_BUTTONS)

    clamped = max(0, min(int(page), len(reminders) - 1))
    rows: list[list[dict[str, str]]] = [_pair_row(reminders[clamped], clamped + 1, clamped)]
    nav_row: list[dict[str, str]] = []
    if clamped > 0:
        nav_row.append({"text": li_i18n.t("btn_prev_page", lang=lang), "callback_data": f"li:cr:pg:{clamped - 1}"})
    if clamped < len(reminders) - 1:
        nav_row.append({"text": li_i18n.t("btn_next_page", lang=lang), "callback_data": f"li:cr:pg:{clamped + 1}"})
    if nav_row:
        rows.append(nav_row)
    return cap_button_rows(rows, MAX_INLINE_BUTTONS)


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
    return (text or "").startswith(
        (
            "⚠️ **Your AI credits ran out**",
            "⚠️ *Your AI credits ran out*",
            "⚠️ **Your AI model credits ran out**",
            "⚠️ *Your AI model credits ran out*",
            *li_i18n.all_prefixes("credits_exhausted"),
        )
    )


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


def build_inline_keyboard_rows(
    text: str,
    *,
    turn_state: dict[str, Any] | None = None,
    page: int = 0,
) -> list[list[dict[str, str]]]:
    if not text:
        return []
    _, rows = extract_links_as_buttons(text)
    if _is_reminders_copy(text):
        return cap_button_rows(rows + reminder_control_rows(page=page), MAX_INLINE_BUTTONS)
    if has_oauth_connect_button(rows):
        return cap_button_rows(rows, MAX_INLINE_BUTTONS)
    return cap_button_rows(rows + _stage_fallback_rows(str((turn_state or {}).get("stage") or ""), turn_state, text), MAX_INLINE_BUTTONS)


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
        return cap_button_rows(extracted_url_rows, MAX_INLINE_BUTTONS)
    if has_oauth_connect_button(extracted_url_rows):
        return cap_button_rows(extracted_url_rows, MAX_INLINE_BUTTONS)
    if _is_credits_copy(text):
        return cap_button_rows(extracted_url_rows, MAX_INLINE_BUTTONS)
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
        return cap_button_rows(deterministic, MAX_INLINE_BUTTONS)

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
        return cap_button_rows(extracted_url_rows + list(decision.get("rows") or []), MAX_INLINE_BUTTONS)

    fallback_rows = build_inline_keyboard_rows(text, turn_state=turn_state)
    seen = {btn["url"] for row in extracted_url_rows for btn in row if "url" in btn}
    extra = [row for row in fallback_rows if not all("url" in btn and btn["url"] in seen for btn in row)]
    return cap_button_rows(extracted_url_rows + extra, MAX_INLINE_BUTTONS)


def to_ptb_markup(rows: list[list[dict[str, str]]]) -> Any:
    capped = cap_button_rows(rows, MAX_INLINE_BUTTONS)
    if not capped:
        return None
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup

    keyboard = []
    for row in capped:
        button_row = []
        for spec in row:
            if "url" in spec:
                button_row.append(InlineKeyboardButton(spec["text"], url=spec["url"]))
            else:
                button_row.append(InlineKeyboardButton(spec["text"], callback_data=spec["callback_data"]))
        if button_row:
            keyboard.append(button_row)
    return InlineKeyboardMarkup(keyboard) if keyboard else None
