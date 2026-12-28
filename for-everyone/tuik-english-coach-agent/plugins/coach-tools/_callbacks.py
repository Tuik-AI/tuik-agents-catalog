"""Telegram inline callback routing & handler installation for English Coach Agent."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
from typing import Any
import weakref

from . import _i18n as i18n
from . import _runtime as runtime
from ._cards import ACTION_PROMPTS, CALLBACK_PATTERN
from ._status import clear_slow_status, start_slow_status


async def _answer_callback(query: Any, text: str = "") -> None:
    with contextlib.suppress(Exception):
        await query.answer(text=text[:190] if text else "")


async def _notify_undelivered(adapter: Any, chat_id: str) -> None:
    msg = i18n.t("cb_undelivered")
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
    if not data.startswith("ec:"):
        return False
    if not is_authorized_callback(update, adapter):
        await _answer_callback(query, i18n.t("cb_unauthorized"))
        return True

    message = getattr(query, "message", None)
    chat = getattr(message, "chat", None)
    chat_id = str(getattr(chat, "id", "") or "")
    chat_type = str(getattr(chat, "type", "") or "private")
    sender_id = callback_sender_id(update)
    source = runtime.LAST_SOURCES.get(chat_id) or _SimpleSource(
        chat_id=chat_id,
        session_id=_session_for_chat(chat_id),
        adapter=adapter,
        user_id=sender_id,
        chat_type=chat_type,
    )

    prompt = ACTION_PROMPTS.get(data, "")
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    send_action = getattr(bot, "send_chat_action", None) if bot is not None else None
    if callable(send_action) and chat_id:
        target: Any = int(chat_id) if chat_id.lstrip("-").isdigit() else chat_id
        await asyncio.gather(
            _answer_callback(query, i18n.t("cb_got_it")),
            _safe_typing(send_action, target),
        )
    else:
        await _answer_callback(query, i18n.t("cb_got_it"))

    if not prompt:
        return True

    if chat_id:
        runtime.LAST_USER_MSG[chat_id] = prompt[:1000]
    begin_turn(source)
    clear_slow_status(source)
    start_slow_status(source)

    delivered = await inject_followup_message(
        adapter,
        source,
        prompt,
        user_id=sender_id,
        chat_type=chat_type,
    )
    if not delivered:
        await _notify_undelivered(adapter, chat_id)
    return True


async def _safe_typing(send_action: Any, target: Any) -> None:
    with contextlib.suppress(Exception):
        res = send_action(chat_id=target, action="typing")
        if inspect.isawaitable(res):
            await res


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

    async def _coach_callback(update: Any, _context: Any) -> None:
        await handle_callback_query(update, adapter)

    setattr(_coach_callback, runtime.CB_HANDLER_MARKER, True)
    if _cb_already_installed(app):
        return True
    try:
        app.add_handler(CallbackQueryHandler(_coach_callback, pattern=CALLBACK_PATTERN), group=-1)
    except TypeError:
        app.add_handler(CallbackQueryHandler(_coach_callback, pattern=CALLBACK_PATTERN))
    except Exception:
        return False
    _app_remember(app)
    return True
