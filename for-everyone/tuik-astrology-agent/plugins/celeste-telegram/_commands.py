"""Telegram slash command handlers for Celeste (English primary plus multilingual aliases)."""

from __future__ import annotations

import contextlib
import inspect
from typing import Any

from . import _cards
from ._constants import ACTION_PROMPTS


def event_text(event: Any) -> str:
    return str(getattr(event, "text", "") or getattr(event, "content", "") or "").strip()


def command_name(event: Any) -> str:
    txt = event_text(event)
    if not txt.startswith("/"):
        return ""
    head = txt.split(None, 1)[0][1:]
    return head.split("@", 1)[0].strip().lower()


def command_arg(event: Any) -> str:
    txt = event_text(event)
    parts = txt.split(None, 1)
    return parts[1].strip() if len(parts) > 1 else ""


async def _send_card(adapter: Any, source: Any, text: str, rows: list[list[dict[str, str]]]) -> dict[str, Any]:
    from ._telegram_io import _compose_markup, chat_id_for, mark_plain_send

    chat_id = chat_id_for(source)
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    markup = _compose_markup(rows)
    if bot is not None and hasattr(bot, "send_message") and chat_id:
        target: Any = int(chat_id) if chat_id.lstrip("-").isdigit() else chat_id
        with contextlib.suppress(Exception):
            await bot.send_message(chat_id=target, text=text, parse_mode="Markdown", reply_markup=markup)
            return {"action": "handled"}
        with contextlib.suppress(Exception):
            await bot.send_message(chat_id=target, text=text, reply_markup=markup)
            return {"action": "handled"}
    mark_plain_send(source, text)
    fn = getattr(adapter, "send", None)
    if callable(fn):
        with contextlib.suppress(Exception):
            res = fn(chat_id, text, metadata={"notify": True})
            if inspect.isawaitable(res):
                await res
    return {"action": "handled"}


async def cmd_start(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any]:
    text, rows = _cards.format_welcome_card()
    return await _send_card(adapter, source, text, rows)


async def cmd_help(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any]:
    text, rows = _cards.format_help_card()
    return await _send_card(adapter, source, text, rows)


async def cmd_signs(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any]:
    arg = command_arg(event)
    if arg:
        return {"action": "rewrite", "text": f"Give me today's fresh horoscope for {arg} grounded in today's sky and live astrology sources."}
    text, rows = _cards.format_signs_picker_card()
    return await _send_card(adapter, source, text, rows)


async def cmd_profiles(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any]:
    text, rows = _cards.format_profiles_card()
    return await _send_card(adapter, source, text, rows)


async def cmd_reminders(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any]:
    text, rows = _cards.format_reminders_card()
    return await _send_card(adapter, source, text, rows)


def _rewrite_cmd(action_key: str, arg_template: str = ""):
    async def _handler(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any]:
        arg = command_arg(event)
        if arg and arg_template:
            return {"action": "rewrite", "text": arg_template.format(arg=arg)}
        return {"action": "rewrite", "text": ACTION_PROMPTS[action_key]}

    return _handler


async def _rewrite_new() -> dict[str, Any]:
    return {"action": "rewrite", "text": "/new"}


_CHART_HANDLER = _rewrite_cmd("cel:chart", "Calculate and read the full natal chart for {arg}, including the watercolor chart wheel on a pure white background.")
_TODAY_HANDLER = _rewrite_cmd("cel:today", "How is the sky today and what are the personal transits for {arg}?")
_YEAR_HANDLER = _rewrite_cmd("cel:year", "Build the full yearly forecast for {arg} (Solar Return, Annual Profection, eclipses, and quarters).")
_MOON_HANDLER = _rewrite_cmd("cel:moon", "What are the next lunar cycles and eclipses for {arg}?")
_SYNASTRY_HANDLER = _rewrite_cmd("cel:synastry", "Run a synastry and compatibility reading for: {arg}.")
_NEWS_HANDLER = _rewrite_cmd("cel:news", "Bring me the freshest astrology news about: {arg}.")
_ART_HANDLER = _rewrite_cmd("cel:art", "Create a storybook astrological illustration on a pure white background about: {arg}.")

COMMAND_HANDLERS: dict[str, Any] = {
    # Primary English commands
    "start": cmd_start,
    "help": cmd_help,
    "signs": cmd_signs,
    "profiles": cmd_profiles,
    "reminders": cmd_reminders,
    "chart": _CHART_HANDLER,
    "today": _TODAY_HANDLER,
    "year": _YEAR_HANDLER,
    "moon": _MOON_HANDLER,
    "synastry": _SYNASTRY_HANDLER,
    "news": _NEWS_HANDLER,
    "art": _ART_HANDLER,
    # Convenient multilingual / legacy aliases
    "ajuda": cmd_help,
    "signos": cmd_signs,
    "perfis": cmd_profiles,
    "lembretes": cmd_reminders,
    "novo": lambda *_a, **_kw: _rewrite_new(),
    "mapa": _CHART_HANDLER,
    "hoje": _TODAY_HANDLER,
    "2027": _YEAR_HANDLER,
    "lua": _MOON_HANDLER,
    "sinastria": _SYNASTRY_HANDLER,
    "noticias": _NEWS_HANDLER,
    "arte": _ART_HANDLER,
}


def reg_cmd_stub(label: str):
    def _fn(*_args: Any, **_kwargs: Any) -> str:
        return label

    return _fn
