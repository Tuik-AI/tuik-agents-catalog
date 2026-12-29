"""Telegram inline callback routing and handler installation for Astrology Agent."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
from typing import Any
import weakref

from . import _cards
from . import _i18n as i18n
from . import _runtime as runtime
from ._constants import ACTION_PROMPTS, CALLBACK_PATTERN
from ._status import clear_slow_status, start_slow_status
from ._text import markdown_to_telegram_html


async def _answer_callback(query: Any, text: str = "") -> None:
    with contextlib.suppress(Exception):
        await query.answer(text=text[:190] if text else "")


def _callback_lang(update: Any, chat_id: str) -> str:
    query = getattr(update, "callback_query", None)
    user = getattr(query, "from_user", None)
    code = i18n.normalize_lang(str(getattr(user, "language_code", "") or ""))
    existing = runtime.CHAT_LANG_HINT.get(chat_id, "")
    chosen = existing or code
    if chat_id and chosen and not existing:
        runtime.CHAT_LANG_HINT[chat_id] = chosen
    return i18n.resolve_lang(chosen)


async def _send_typing_now(adapter: Any, chat_id: str) -> None:
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    if bot is None or not chat_id:
        return
    target: Any = int(chat_id) if chat_id.lstrip("-").isdigit() else chat_id
    with contextlib.suppress(Exception):
        await bot.send_chat_action(chat_id=target, action="typing")


async def _send_instant_card(adapter: Any, chat_id: str, text: str, rows: list[list[dict[str, str]]]) -> None:
    from ._telegram_io import _compose_markup

    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    markup = _compose_markup(rows)
    html_text = markdown_to_telegram_html(text)
    if bot is not None and hasattr(bot, "send_message") and chat_id:
        target: Any = int(chat_id) if chat_id.lstrip("-").isdigit() else chat_id
        with contextlib.suppress(Exception):
            await bot.send_message(chat_id=target, text=html_text, parse_mode="HTML", reply_markup=markup)
            return
        with contextlib.suppress(Exception):
            await bot.send_message(chat_id=target, text=text, reply_markup=markup)
            return
    fn = getattr(adapter, "send", None)
    if callable(fn):
        with contextlib.suppress(Exception):
            res = fn(chat_id, text, metadata={"notify": True})
            if inspect.isawaitable(res):
                await res


async def _notify_undelivered(adapter: Any, chat_id: str, lang: str = "") -> None:
    msg = i18n.t("cb_undelivered", lang)
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    if bot is not None and hasattr(bot, "send_message") and chat_id:
        target: Any = int(chat_id) if chat_id.lstrip("-").isdigit() else chat_id
        with contextlib.suppress(Exception):
            await bot.send_message(chat_id=target, text=msg)


def _parse_id_and_page(payload: str) -> tuple[str, int]:
    parts = payload.rsplit(":", 1)
    if len(parts) == 2 and parts[1].isdigit():
        return parts[0], int(parts[1])
    return payload, 0


async def _handle_reminder_callback(
    query: Any,
    adapter: Any,
    chat_id: str,
    data: str,
    lang: str,
) -> bool:
    if data.startswith("rem_page:"):
        raw_page = data[len("rem_page:"):]
        page = int(raw_page) if raw_page.isdigit() else 0
        await _answer_callback(query)
        text, rows = _cards.format_reminders_card(lang=lang, page=page)
        await _send_instant_card(adapter, chat_id, text, rows)
        return True

    if data.startswith("rem_del:"):
        job_id, page = _parse_id_and_page(data[len("rem_del:"):])
        await _answer_callback(query)
        text, rows = _cards.format_reminder_delete_confirm(job_id, page=page, lang=lang)
        await _send_instant_card(adapter, chat_id, text, rows)
        return True

    if data.startswith("rem_del_cancel:"):
        raw_page = data[len("rem_del_cancel:"):]
        page = int(raw_page) if raw_page.isdigit() else 0
        await _answer_callback(query, i18n.t("rem_cancelled", lang))
        text, rows = _cards.format_reminders_card(lang=lang, page=page)
        await _send_instant_card(adapter, chat_id, text, rows)
        return True

    if data.startswith("rem_del_ok:"):
        job_id, page = _parse_id_and_page(data[len("rem_del_ok:"):])
        ok, message_text = _cards.mutate_user_reminder("remove", job_id, lang=lang)
        await _answer_callback(query, message_text)
        if ok:
            text, rows = _cards.format_reminders_card(lang=lang, page=max(0, page - 1))
            await _send_instant_card(adapter, chat_id, text, rows)
        return True

    for prefix, op in (("rem_pause:", "pause"), ("rem_resume:", "resume")):
        if data.startswith(prefix):
            job_id, page = _parse_id_and_page(data[len(prefix):])
            ok, message_text = _cards.mutate_user_reminder(op, job_id, lang=lang)
            await _answer_callback(query, message_text)
            if ok:
                text, rows = _cards.format_reminders_card(lang=lang, page=page)
                await _send_instant_card(adapter, chat_id, text, rows)
            return True

    return False


async def handle_callback_query(update: Any, adapter: Any) -> bool:
    from ._telegram_io import (
        _SimpleSource,
        _session_for_chat,
        begin_turn,
        callback_sender_id,
        inject_followup_message,
        is_authorized_callback,
    )

    query = getattr(update, "callback_query", None)
    if query is None:
        return False
    data = str(getattr(query, "data", "") or "")
    if not data.startswith(("cel:", "rem_")):
        return False

    message = getattr(query, "message", None)
    chat = getattr(message, "chat", None)
    chat_id = str(getattr(chat, "id", "") or "")
    lang = _callback_lang(update, chat_id)

    if not is_authorized_callback(update, adapter):
        await _answer_callback(query, i18n.t("cb_unauthorized", lang))
        return True

    chat_type = str(getattr(chat, "type", "") or "private").lower()
    user_id = callback_sender_id(update)

    # Instant cards (0 LLM calls, instant response)
    if data == "cel:signs":
        await _answer_callback(query, i18n.t("btn_signs", lang))
        text, rows = _cards.format_signs_picker_card(lang=lang)
        await _send_instant_card(adapter, chat_id, text, rows)
        return True
    if data.startswith("cel:signs:"):
        element = data[len("cel:signs:"):]
        await _answer_callback(query)
        text, rows = _cards.format_signs_picker_card(lang=lang, element=element)
        await _send_instant_card(adapter, chat_id, text, rows)
        return True
    if data == "cel:profiles":
        await _answer_callback(query, i18n.t("btn_profiles", lang))
        text, rows = _cards.format_profiles_card(lang=lang)
        await _send_instant_card(adapter, chat_id, text, rows)
        return True
    if data == "cel:reminders":
        await _answer_callback(query, i18n.t("btn_reminders", lang))
        text, rows = _cards.format_reminders_card(lang=lang)
        await _send_instant_card(adapter, chat_id, text, rows)
        return True

    if data.startswith("rem_"):
        if await _handle_reminder_callback(query, adapter, chat_id, data, lang):
            return True

    prompt = ACTION_PROMPTS.get(data, "")
    if not prompt:
        await _answer_callback(query, i18n.t("cb_done", lang))
        return True

    await asyncio.gather(_answer_callback(query, i18n.t("cb_on_it", lang)), _send_typing_now(adapter, chat_id))

    source = runtime.LAST_SOURCES.get(chat_id) or _SimpleSource(
        chat_id=chat_id,
        session_id=_session_for_chat(chat_id),
        user_id=user_id,
        chat_type="dm" if chat_type in {"private", "dm"} else "group",
    )
    if chat_id:
        runtime.LAST_USER_MSG[chat_id] = prompt[:1000]
    begin_turn(source)
    clear_slow_status(source)
    start_slow_status(source)

    delivered = await inject_followup_message(adapter, source, prompt, user_id=user_id, chat_type=chat_type)
    if not delivered:
        await _notify_undelivered(adapter, chat_id, lang)
    return True


def _app_registered(app: Any) -> bool:
    if id(app) in runtime.CB_STRONG_APPS:
        return True
    try:
        return app in runtime.CB_INSTALLED_APPS
    except TypeError:
        return False


def _app_remember(app: Any) -> None:
    try:
        weakref.ref(app)
    except TypeError:
        runtime.CB_STRONG_APPS[id(app)] = app
        return
    runtime.CB_INSTALLED_APPS.add(app)


def _cb_already_installed(app: Any) -> bool:
    if _app_registered(app):
        return True
    handlers = getattr(app, "handlers", None)
    if isinstance(handlers, dict):
        for group in handlers.values():
            for existing in group if isinstance(group, (list, tuple)) else []:
                if getattr(getattr(existing, "callback", None), runtime.CB_HANDLER_MARKER, False):
                    return True
    return False


def install_callback_handler(adapter: Any) -> bool:
    app = getattr(adapter, "_app", None) or getattr(adapter, "app", None)
    if app is None:
        return False
    try:
        from telegram.ext import CallbackQueryHandler
    except Exception:
        return False

    async def _celeste_callback(update: Any, _context: Any) -> None:
        await handle_callback_query(update, adapter)

    setattr(_celeste_callback, runtime.CB_HANDLER_MARKER, True)
    if _cb_already_installed(app):
        return True
    try:
        app.add_handler(CallbackQueryHandler(_celeste_callback, pattern=CALLBACK_PATTERN), group=-1)
    except TypeError:
        app.add_handler(CallbackQueryHandler(_celeste_callback, pattern=CALLBACK_PATTERN))
    except Exception:
        return False
    _app_remember(app)
    return True
