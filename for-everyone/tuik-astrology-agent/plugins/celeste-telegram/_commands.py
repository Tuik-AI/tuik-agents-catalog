"""Telegram slash command handlers for Astrology Agent (English primary plus multilingual aliases)."""

from __future__ import annotations

import contextlib
import inspect
from typing import Any

from . import _cards
from . import _i18n as i18n
from . import _runtime as runtime
from ._constants import ACTION_PROMPTS
from ._text import markdown_to_telegram_html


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


def _lang_for(source: Any, event: Any = None) -> str:
    from ._telegram_io import chat_id_for

    cid = chat_id_for(source)
    hint = i18n.extract_telegram_lang(event) or runtime.CHAT_LANG_HINT.get(cid, "")
    if cid and hint:
        runtime.CHAT_LANG_HINT[cid] = hint
    return i18n.resolve_lang(hint)


async def _send_card(adapter: Any, source: Any, text: str, rows: list[list[dict[str, str]]]) -> dict[str, Any]:
    from ._telegram_io import _compose_markup, chat_id_for, mark_plain_send

    chat_id = chat_id_for(source)
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    markup = _compose_markup(rows)
    html_text = markdown_to_telegram_html(text)
    if bot is not None and hasattr(bot, "send_message") and chat_id:
        target: Any = int(chat_id) if chat_id.lstrip("-").isdigit() else chat_id
        with contextlib.suppress(Exception):
            await bot.send_message(chat_id=target, text=html_text, parse_mode="HTML", reply_markup=markup)
            return {"action": "skip", "reason": "handled_by_celeste_command"}
        with contextlib.suppress(Exception):
            await bot.send_message(chat_id=target, text=text, reply_markup=markup)
            return {"action": "skip", "reason": "handled_by_celeste_command"}
    mark_plain_send(source, text)
    fn = getattr(adapter, "send", None)
    if callable(fn):
        with contextlib.suppress(Exception):
            res = fn(chat_id, text, metadata={"notify": True})
            if inspect.isawaitable(res):
                await res
    return {"action": "skip", "reason": "handled_by_celeste_command"}


async def cmd_start(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any]:
    lang = _lang_for(source, event)
    text, rows = _cards.format_welcome_card(lang=lang)
    return await _send_card(adapter, source, text, rows)


async def cmd_help(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any]:
    lang = _lang_for(source, event)
    text, rows = _cards.format_help_card(lang=lang)
    return await _send_card(adapter, source, text, rows)


async def cmd_signs(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any]:
    arg = command_arg(event)
    if arg:
        return {"action": "rewrite", "text": f"Give me today's fresh horoscope for {arg} grounded in today's sky and live astrology sources."}
    lang = _lang_for(source, event)
    text, rows = _cards.format_signs_picker_card(lang=lang)
    return await _send_card(adapter, source, text, rows)


async def cmd_profiles(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any]:
    lang = _lang_for(source, event)
    text, rows = _cards.format_profiles_card(lang=lang)
    return await _send_card(adapter, source, text, rows)


async def cmd_reminders(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any]:
    lang = _lang_for(source, event)
    text, rows = _cards.format_reminders_card(lang=lang)
    return await _send_card(adapter, source, text, rows)


async def cmd_new(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any] | None:
    reset_fn = getattr(gateway, "_handle_reset_command", None)
    if not callable(reset_fn):
        return None
    lang = _lang_for(source, event)
    title = command_arg(event)
    failure = False
    try:
        res = reset_fn(event)
        if inspect.isawaitable(res):
            await res
    except Exception:
        failure = True
    if failure:
        text = i18n.t("new_failure", lang)
    else:
        lines = [i18n.t("new_success_head", lang)]
        if title:
            lines.append(i18n.t("new_topic", lang).format(title=title))
        lines.extend(["", i18n.t("new_success_body", lang)])
        text = "\n".join(lines)
    return await _send_card(adapter, source, text, [])


async def cmd_stop(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any]:
    stop_fn = getattr(gateway, "_handle_stop_command", None)
    if callable(stop_fn):
        with contextlib.suppress(Exception):
            res = stop_fn(event)
            if inspect.isawaitable(res):
                await res
    lang = _lang_for(source, event)
    return await _send_card(adapter, source, i18n.t("stop_reply", lang), [])


def _rewrite_cmd(action_key: str, arg_template: str = ""):
    async def _handler(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any]:
        _lang_for(source, event)
        arg = command_arg(event)
        if arg and arg_template:
            return {"action": "rewrite", "text": arg_template.format(arg=arg)}
        return {"action": "rewrite", "text": ACTION_PROMPTS[action_key]}

    return _handler


_CHART_HANDLER = _rewrite_cmd("cel:chart", "Calculate and read the full natal chart for {arg}, including the watercolor chart wheel on a pure white background.")
_TODAY_HANDLER = _rewrite_cmd("cel:today", "How is the sky today and what are the personal transits for {arg}?")
_YEAR_HANDLER = _rewrite_cmd("cel:year", "Build the full yearly forecast for {arg} (Solar Return, year theme, eclipses, and quarters).")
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
    "new": cmd_new,
    "reset": cmd_new,
    "stop": cmd_stop,
    "chart": _CHART_HANDLER,
    "today": _TODAY_HANDLER,
    "year": _YEAR_HANDLER,
    "moon": _MOON_HANDLER,
    "synastry": _SYNASTRY_HANDLER,
    "news": _NEWS_HANDLER,
    "art": _ART_HANDLER,
    # Convenient multilingual aliases
    "ajuda": cmd_help,
    "signos": cmd_signs,
    "perfis": cmd_profiles,
    "lembretes": cmd_reminders,
    "novo": cmd_new,
    "mapa": _CHART_HANDLER,
    "hoje": _TODAY_HANDLER,
    "lua": _MOON_HANDLER,
    "sinastria": _SYNASTRY_HANDLER,
    "noticias": _NEWS_HANDLER,
    "arte": _ART_HANDLER,
}


def reg_cmd_stub(label: str):
    def _fn(*_args: Any, **_kwargs: Any) -> str:
        return label

    return _fn
