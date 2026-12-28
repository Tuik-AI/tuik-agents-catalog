"""Telegram slash-command handlers for Parenting Agent (Nina)."""

from __future__ import annotations

import contextlib
import inspect
from typing import Any

from . import _cards
from . import _i18n as i18n
from . import _runtime as runtime
from ._constants import ACTION_PROMPTS
from ._telegram_io import chat_id_for, mark_plain_send


def event_text(event: Any) -> str:
    return str(getattr(event, "text", "") or "")


def command_args(event: Any) -> str:
    getter = getattr(event, "get_command_args", None)
    if callable(getter):
        try:
            return str(getter() or "").strip()
        except Exception:
            return ""
    text = event_text(event).strip()
    return text.split(maxsplit=1)[1].strip() if " " in text else ""


def command_name(event: Any) -> str:
    text = event_text(event).strip()
    if not text.startswith("/"):
        return ""
    return text.split()[0].lstrip("/").split("@")[0].lower()


def _lang_for(source: Any, event: Any = None) -> str:
    cid = chat_id_for(source)
    hint = i18n.extract_telegram_lang(event) or runtime.CHAT_LANG_HINT.get(cid, "")
    if cid and hint:
        runtime.CHAT_LANG_HINT[cid] = hint
    return i18n.resolve_lang(hint)


async def send_card(
    source: Any,
    text: str,
    rows: list[list[dict[str, str]]] | None = None,
    *,
    adapter: Any = None,
    metadata: dict[str, Any] | None = None,
) -> bool:
    target_adapter = adapter or getattr(source, "adapter", None) or runtime.LATEST_ADAPTER
    fn = getattr(target_adapter, "send", None)
    if not callable(fn):
        return False
    if not rows:
        mark_plain_send(source, text)
    send_meta = {**(metadata or {}), "notify": True}
    try:
        result = fn(chat_id_for(source), text, metadata=send_meta)
        if inspect.isawaitable(result):
            await result
    except TypeError:
        result = fn(chat_id_for(source), text)
        if inspect.isawaitable(result):
            await result
    except Exception:
        return False
    return True


def _skip(reason: str) -> dict[str, str]:
    return {"action": "skip", "reason": reason}


async def _send_welcome(source: Any, event: Any = None, *, adapter: Any = None, metadata: dict[str, Any] | None = None) -> dict[str, str]:
    lang = _lang_for(source, event)
    text = _cards.build_welcome_text(lang)
    rows = _cards.welcome_rows(lang)
    return _skip("welcome") if await send_card(source, text, rows, adapter=adapter, metadata=metadata) else {}


async def _send_help(source: Any, event: Any = None, *, adapter: Any = None, metadata: dict[str, Any] | None = None) -> dict[str, str]:
    lang = _lang_for(source, event)
    return _skip("help") if await send_card(source, _cards.build_help_text(lang), [], adapter=adapter, metadata=metadata) else {}


async def _send_family(source: Any, event: Any = None, *, adapter: Any = None, metadata: dict[str, Any] | None = None) -> dict[str, str]:
    lang = _lang_for(source, event)
    text, rows = _cards.build_family_card(lang)
    return _skip("family_card") if await send_card(source, text, rows, adapter=adapter, metadata=metadata) else {}


async def _send_log(source: Any, event: Any = None, *, adapter: Any = None, metadata: dict[str, Any] | None = None) -> dict[str, str]:
    args = command_args(event)
    if args:
        return {"action": "rewrite", "text": f"Log or check this in my baby/family diary: {args}"}
    lang = _lang_for(source, event)
    text, rows = _cards.build_log_card(lang=lang)
    return _skip("log_card") if await send_card(source, text, rows, adapter=adapter, metadata=metadata) else {}


async def _send_solids(source: Any, event: Any = None, *, adapter: Any = None, metadata: dict[str, Any] | None = None) -> dict[str, str]:
    args = command_args(event)
    if args:
        return {"action": "rewrite", "text": f"{ACTION_PROMPTS['pa:act:solids']}\n\nParent note: {args}"}
    lang = _lang_for(source, event)
    text, rows = _cards.build_solids_card(lang)
    return _skip("solids_card") if await send_card(source, text, rows, adapter=adapter, metadata=metadata) else {}


async def _send_milk(source: Any, event: Any = None, *, adapter: Any = None, metadata: dict[str, Any] | None = None) -> dict[str, str]:
    args = command_args(event)
    if args:
        return {"action": "rewrite", "text": f"{ACTION_PROMPTS['pa:act:milk']}\n\nParent note: {args}"}
    lang = _lang_for(source, event)
    text, rows = _cards.build_milk_card(lang)
    return _skip("milk_card") if await send_card(source, text, rows, adapter=adapter, metadata=metadata) else {}


async def _send_reminders(source: Any, event: Any = None, *, adapter: Any = None, metadata: dict[str, Any] | None = None) -> dict[str, str]:
    lang = _lang_for(source, event)
    text, rows = _cards.format_reminders_message(lang)
    return _skip("reminders_card") if await send_card(source, text, rows, adapter=adapter, metadata=metadata) else {}


def _format_action_prompt(cmd: str, args: str = "") -> str | None:
    key = cmd if cmd.startswith("pa:act:") else f"pa:act:{cmd}"
    base = ACTION_PROMPTS.get(key)
    if base is None:
        return None
    extra = (args or "").strip()
    return f"{base}\n\nParent note: {extra}" if extra else base


async def _rewrite_to_prompt(_source: Any, event: Any) -> dict[str, str]:
    prompt = _format_action_prompt(command_name(event), command_args(event))
    if prompt is None:
        return {}
    return {"action": "rewrite", "text": prompt}


def _start_failure_text() -> str:
    return (
        "⚠️ **I couldn't start a new conversation just now.**\n\n"
        "Your family notes, milk stash, and logs are completely safe 🤍 Try `/new` again in a moment."
    )


def _start_success_text(title: str) -> str:
    lines = ["✨ **Started a fresh conversation!** 💛"]
    if title:
        lines.append(f"📝 **Topic:** {title}")
    lines.extend([
        "",
        "Everything you've shared about your family, milk stash, and logs is still safe right here. How's home feeling today?",
    ])
    return "\n".join(lines)


async def cmd_new(
    gateway: Any,
    event: Any,
    source: Any,
    *,
    adapter: Any = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, str] | None:
    reset_fn = getattr(gateway, "_handle_reset_command", None)
    if not callable(reset_fn):
        return None
    title = command_args(event)
    failure = False
    try:
        await reset_fn(event)
    except Exception:
        failure = True
    text = _start_failure_text() if failure else _start_success_text(title)
    mark_plain_send(source, text)
    sent = await send_card(source, text, [], adapter=adapter, metadata=metadata)
    return _skip("new_session") if sent else None


async def cmd_stop(
    gateway: Any,
    event: Any,
    source: Any,
    *,
    adapter: Any = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, str] | None:
    stop_fn = getattr(gateway, "_handle_stop_command", None)
    if callable(stop_fn):
        with contextlib.suppress(Exception):
            res = stop_fn(event)
            if inspect.isawaitable(res):
                await res
    sent = await send_card(
        source,
        "All paused here 🤍 Take your time and message me whenever you're ready.",
        [],
        adapter=adapter,
        metadata=metadata,
    )
    return _skip("stop") if sent else None


def reg_cmd_family(_args: str = "", **_kwargs: Any) -> str:
    return _cards.build_family_card()[0]


def reg_cmd_log(_args: str = "", **_kwargs: Any) -> str:
    return _cards.build_log_card()[0]


def reg_cmd_solids(args: str = "", **_kwargs: Any) -> str:
    if str(args or "").strip():
        return _format_action_prompt("pa:act:solids", str(args)) or ""
    return _cards.build_solids_card()[0]


def reg_cmd_milk(args: str = "", **_kwargs: Any) -> str:
    if str(args or "").strip():
        return _format_action_prompt("pa:act:milk", str(args)) or ""
    return _cards.build_milk_card()[0]


def reg_cmd_reminders(_args: str = "", **_kwargs: Any) -> str:
    return _cards.format_reminders_message()[0]


def reg_cmd_prompt(key: str) -> Any:
    def _handler(args: str = "", **_kwargs: Any) -> str:
        return _format_action_prompt(key, str(args or "")) or ""

    return _handler


COMMAND_HANDLERS = {
    "new": cmd_new,
    "reset": cmd_new,
    "stop": cmd_stop,
    "help": lambda _gw, ev, src, **kw: _send_help(src, ev, **kw),
    "start": lambda _gw, ev, src, **kw: _send_welcome(src, ev, **kw),
    "family": lambda _gw, ev, src, **kw: _send_family(src, ev, **kw),
    "log": lambda _gw, ev, src, **kw: _send_log(src, ev, **kw),
    "solids": lambda _gw, ev, src, **kw: _send_solids(src, ev, **kw),
    "milk": lambda _gw, ev, src, **kw: _send_milk(src, ev, **kw),
    "reminders": lambda _gw, ev, src, **kw: _send_reminders(src, ev, **kw),
    "sleep": lambda _gw, ev, src, **_kw: _rewrite_to_prompt(src, ev),
}
