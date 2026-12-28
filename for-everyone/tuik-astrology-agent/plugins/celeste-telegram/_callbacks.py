"""Telegram inline callback routing and handler installation for Celeste."""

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


async def _answer_callback(query: Any, text: str = "") -> None:
    with contextlib.suppress(Exception):
        await query.answer(text=text[:190] if text else "")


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
    if bot is not None and hasattr(bot, "send_message") and chat_id:
        target: Any = int(chat_id) if chat_id.lstrip("-").isdigit() else chat_id
        with contextlib.suppress(Exception):
            await bot.send_message(chat_id=target, text=text, parse_mode="Markdown", reply_markup=markup)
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


async def _notify_undelivered(adapter: Any, chat_id: str) -> None:
    msg = i18n.t("cb_undelivered")
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    if bot is not None and hasattr(bot, "send_message") and chat_id:
        target: Any = int(chat_id) if chat_id.lstrip("-").isdigit() else chat_id
        with contextlib.suppress(Exception):
            await bot.send_message(chat_id=target, text=msg)


def _reminder_action(data: str) -> tuple[str, str] | None:
    for prefix, op in (("rem_pause:", "pause"), ("rem_resume:", "resume"), ("rem_del:", "remove")):
        if data.startswith(prefix):
            return op, data[len(prefix) :]
    return None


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
    if not is_authorized_callback(update, adapter):
        await _answer_callback(query, i18n.t("cb_unauthorized"))
        return True

    message = getattr(query, "message", None)
    chat = getattr(message, "chat", None)
    chat_id = str(getattr(chat, "id", "") or "")
    chat_type = str(getattr(chat, "type", "") or "private").lower()
    user_id = callback_sender_id(update)

    # Instant cards (0 LLM calls, instant response)
    if data == "cel:signs":
        await _answer_callback(query, i18n.t("btn_signs"))
        text, rows = _cards.format_signs_picker_card()
        await _send_instant_card(adapter, chat_id, text, rows)
        return True
    if data == "cel:profiles":
        await _answer_callback(query, i18n.t("btn_profiles"))
        text, rows = _cards.format_profiles_card()
        await _send_instant_card(adapter, chat_id, text, rows)
        return True
    if data == "cel:reminders":
        await _answer_callback(query, i18n.t("btn_reminders"))
        text, rows = _cards.format_reminders_card()
        await _send_instant_card(adapter, chat_id, text, rows)
        return True

    reminder = _reminder_action(data)
    if reminder:
        ok, message_text = _cards.mutate_user_reminder(*reminder)
        await _answer_callback(query, message_text)
        if ok:
            text, rows = _cards.format_reminders_card()
            await _send_instant_card(adapter, chat_id, text, rows)
        return True

    prompt = ACTION_PROMPTS.get(data, "")
    if not prompt:
        await _answer_callback(query, i18n.t("cb_done"))
        return True

    await asyncio.gather(_answer_callback(query, i18n.t("cb_on_it")), _send_typing_now(adapter, chat_id))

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
        await _notify_undelivered(adapter, chat_id)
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
