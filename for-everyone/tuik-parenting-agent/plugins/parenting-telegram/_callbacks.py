"""Telegram inline callback routing & handler installation for Parenting Agent."""

from __future__ import annotations

import contextlib
import inspect
from typing import Any
import weakref

from . import _cards
from . import _i18n as i18n
from . import _runtime as runtime
from ._constants import ACTION_PROMPTS, CALLBACK_PATTERN
from ._status import clear_slow_status, start_slow_status


async def _answer_callback(query: Any, text: str = "") -> None:
    with contextlib.suppress(Exception):
        await query.answer(text=text[:190] if text else "")


def _callback_lang(update: Any, chat_id: str) -> str:
    query = getattr(update, "callback_query", None)
    user = getattr(query, "from_user", None)
    code = i18n.normalize_lang(str(getattr(user, "language_code", "") or ""))
    if chat_id and code:
        runtime.CHAT_LANG_HINT[chat_id] = code
    return i18n.resolve_lang(runtime.CHAT_LANG_HINT.get(chat_id, "") or code)


async def _notify_undelivered(adapter: Any, chat_id: str, lang: str = "") -> None:
    msg = i18n.t("cb_undelivered", lang)
    sender = getattr(adapter, "send_notification", None)
    if callable(sender):
        with contextlib.suppress(Exception):
            result = sender(chat_id=chat_id, text=msg)
            if inspect.isawaitable(result):
                await result
            return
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


async def _send_notify_card(
    adapter: Any,
    chat_id: str,
    text: str,
    rows: list[list[dict[str, str]]] | None = None,
) -> None:
    fn = getattr(adapter, "send", None)
    if callable(fn):
        meta: dict[str, Any] = {"notify": True}
        if rows is not None:
            meta["pa_rows"] = rows
        with contextlib.suppress(Exception):
            result = fn(chat_id, text, metadata=meta)
            if inspect.isawaitable(result):
                await result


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
        text, rows = _cards.format_reminders_message(lang=lang, page=page)
        await _send_notify_card(adapter, chat_id, text, rows)
        return True

    if data.startswith("rem_del:"):
        job_id, page = _parse_id_and_page(data[len("rem_del:"):])
        await _answer_callback(query)
        text, rows = _cards.format_reminder_delete_confirm(job_id, page=page, lang=lang)
        await _send_notify_card(adapter, chat_id, text, rows)
        return True

    if data.startswith("rem_del_cancel:"):
        raw_page = data[len("rem_del_cancel:"):]
        page = int(raw_page) if raw_page.isdigit() else 0
        await _answer_callback(query, i18n.t("rem_cancelled", lang))
        text, rows = _cards.format_reminders_message(lang=lang, page=page)
        await _send_notify_card(adapter, chat_id, text, rows)
        return True

    if data.startswith("rem_del_ok:"):
        job_id, page = _parse_id_and_page(data[len("rem_del_ok:"):])
        ok, message_text = _cards.mutate_user_reminder("remove", job_id, lang=lang)
        await _answer_callback(query, message_text)
        if ok:
            text, rows = _cards.format_reminders_message(lang=lang, page=max(0, page - 1))
            await _send_notify_card(adapter, chat_id, text, rows)
        return True

    for prefix, op in (("rem_pause:", "pause"), ("rem_resume:", "resume")):
        if data.startswith(prefix):
            job_id, page = _parse_id_and_page(data[len(prefix):])
            ok, message_text = _cards.mutate_user_reminder(op, job_id, lang=lang)
            await _answer_callback(query, message_text)
            if ok:
                text, rows = _cards.format_reminders_message(lang=lang, page=page)
                await _send_notify_card(adapter, chat_id, text, rows)
            return True

    return False


async def handle_callback_query(update: Any, adapter: Any) -> bool:
    from ._telegram_io import (
        _SimpleSource,
        _session_for_chat,
        callback_sender_id,
        inject_followup_message,
        is_authorized_callback,
    )

    query = getattr(update, "callback_query", None)
    if query is None:
        return False
    data = str(getattr(query, "data", "") or "")
    if not data.startswith(("pa:", "rem_")):
        return False

    message = getattr(query, "message", None)
    chat = getattr(message, "chat", None)
    chat_id = str(getattr(chat, "id", "") or "")
    lang = _callback_lang(update, chat_id)

    if not is_authorized_callback(update, adapter):
        await _answer_callback(query, i18n.t("cb_not_auth", lang))
        return True

    chat_type = str(getattr(chat, "type", "") or "private")
    sender_id = callback_sender_id(update)
    source = runtime.LAST_SOURCES.get(chat_id) or _SimpleSource(
        chat_id=chat_id,
        session_id=_session_for_chat(chat_id),
        user_id=sender_id,
        chat_type=chat_type,
    )

    if data.startswith("rem_") and await _handle_reminder_callback(query, adapter, chat_id, data, lang):
        return True

    prompt = ACTION_PROMPTS.get(data, "")
    await _answer_callback(query, i18n.t("cb_on_it", lang))
    if chat_id and prompt:
        runtime.LAST_USER_MSG[chat_id] = prompt[:1000]
        clear_slow_status(source)
        start_slow_status(source)
    delivered = (
        await inject_followup_message(adapter, source, prompt, user_id=sender_id, chat_type=chat_type)
        if prompt
        else False
    )
    if not delivered:
        await _notify_undelivered(adapter, chat_id, lang)
        await _answer_callback(query, i18n.t("cb_undelivered", lang))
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

    async def _parenting_callback(update: Any, _context: Any) -> None:
        await handle_callback_query(update, adapter)

    setattr(_parenting_callback, runtime.CB_HANDLER_MARKER, True)
    if _cb_already_installed(app):
        return True
    try:
        app.add_handler(CallbackQueryHandler(_parenting_callback, pattern=CALLBACK_PATTERN), group=-1)
    except TypeError:
        app.add_handler(CallbackQueryHandler(_parenting_callback, pattern=CALLBACK_PATTERN))
    except Exception:
        return False
    _app_remember(app)
    return True
