"""Telegram inline callback routing & handler installation for parenting-agent (Nina)."""

from __future__ import annotations

import contextlib
import inspect
from typing import Any
import weakref

from . import _cards
from . import _runtime as runtime
from ._constants import ACTION_PROMPTS, CALLBACK_PATTERN


async def _answer_callback(query: Any, text: str = "") -> None:
    with contextlib.suppress(Exception):
        await query.answer(text=text[:190] if text else "")


async def _notify_undelivered(adapter: Any, chat_id: str) -> None:
    msg = "⚠️ I couldn't start that just now, please send it as a message."
    sender = getattr(adapter, "send_notification", None)
    if callable(sender):
        with contextlib.suppress(Exception):
            result = sender(chat_id=chat_id, text=msg)
            if inspect.isawaitable(result):
                await result
            return
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    if bot is not None and hasattr(bot, "send_message") and chat_id:
        target: Any = int(chat_id) if chat_id.isdigit() else chat_id
        with contextlib.suppress(Exception):
            await bot.send_message(chat_id=target, text=msg)


def _reminder_action(data: str) -> tuple[str, str] | None:
    for prefix, op in (("rem_pause:", "pause"), ("rem_resume:", "resume"), ("rem_del:", "remove")):
        if data.startswith(prefix):
            return op, data[len(prefix):]
    return None


async def _send_notify_card(adapter: Any, chat_id: str, text: str) -> None:
    fn = getattr(adapter, "send", None)
    if callable(fn):
        with contextlib.suppress(Exception):
            result = fn(chat_id, text, metadata={"notify": True})
            if inspect.isawaitable(result):
                await result


async def _handle_reminder_callback(query: Any, adapter: Any, chat_id: str, op: str, job_id: str) -> None:
    ok, message_text = _cards.mutate_user_reminder(op, job_id)
    await _answer_callback(query, message_text)
    if ok:
        text, _rows = _cards.format_reminders_message()
        await _send_notify_card(adapter, chat_id, text)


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
    if not is_authorized_callback(update, adapter):
        await _answer_callback(query, "Not authorized.")
        return True

    message = getattr(query, "message", None)
    chat = getattr(message, "chat", None)
    chat_id = str(getattr(chat, "id", "") or "")
    chat_type = str(getattr(chat, "type", "") or "private")
    sender_id = callback_sender_id(update)
    source = runtime.LAST_SOURCES.get(chat_id) or _SimpleSource(
        chat_id=chat_id,
        session_id=_session_for_chat(chat_id),
        user_id=sender_id,
        chat_type=chat_type,
    )

    reminder = _reminder_action(data)
    if reminder:
        await _handle_reminder_callback(query, adapter, chat_id, *reminder)
        return True

    prompt = ACTION_PROMPTS.get(data, "")
    await _answer_callback(query, "On it…")
    delivered = (
        await inject_followup_message(adapter, source, prompt, user_id=sender_id, chat_type=chat_type)
        if prompt
        else False
    )
    if not delivered:
        await _notify_undelivered(adapter, chat_id)
        await _answer_callback(query, "Couldn't start that just now, please send it as a message.")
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
