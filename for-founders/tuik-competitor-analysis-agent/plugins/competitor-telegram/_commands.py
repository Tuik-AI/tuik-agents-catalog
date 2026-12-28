"""Telegram slash-command handlers for the competitor assistant."""

from __future__ import annotations

import contextlib
import inspect
from typing import Any

from . import _constants  # noqa: F401  (puts the shared competitor-tools package on sys.path)

import comp_store as store

from . import _cards
from ._constants import ACTION_PROMPTS, HELP_TEXT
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


async def send_card(
    source: Any,
    text: str,
    rows: list[list[dict[str, str]]] | None = None,
    *,
    adapter: Any = None,
    metadata: dict[str, Any] | None = None,
) -> bool:
    """Send a curated card; the send bridge attaches its keyboard from the card markers."""
    from . import _runtime as runtime

    target_adapter = adapter or getattr(source, "adapter", None) or runtime.LATEST_ADAPTER
    fn = getattr(target_adapter, "send", None)
    if not callable(fn):
        return False
    if not rows:
        # Cards without buttons (help/new-session/stop) must not get auto-generated keyboards.
        mark_plain_send(source, text)
    send_meta = {**(metadata or {}), "notify": True}
    try:
        result = fn(chat_id_for(source), text, metadata=send_meta)
        if inspect.isawaitable(result):
            await result  # type: ignore[misc]
    except TypeError:
        result = fn(chat_id_for(source), text)
        if inspect.isawaitable(result):
            await result  # type: ignore[misc]
    except Exception:
        return False
    return True


def _skip(reason: str) -> dict[str, str]:
    return {"action": "skip", "reason": reason}


async def _send_brands(source: Any, *, adapter: Any = None, metadata: dict[str, Any] | None = None) -> dict[str, str]:
    text, rows = _cards.build_brands_card()
    return _skip("brands_card") if await send_card(source, text, rows, adapter=adapter, metadata=metadata) else {}


async def _send_competitors(source: Any, *, adapter: Any = None, metadata: dict[str, Any] | None = None) -> dict[str, str]:
    text, rows = _cards.build_competitors_card()
    return _skip("competitors_card") if await send_card(source, text, rows, adapter=adapter, metadata=metadata) else {}


async def _send_reminders(source: Any, *, adapter: Any = None, metadata: dict[str, Any] | None = None) -> dict[str, str]:
    text, rows = _cards.format_reminders_message()
    return _skip("reminders_card") if await send_card(source, text, rows, adapter=adapter, metadata=metadata) else {}


async def _send_help(source: Any, *, adapter: Any = None, metadata: dict[str, Any] | None = None) -> dict[str, str]:
    return _skip("help") if await send_card(source, HELP_TEXT, [], adapter=adapter, metadata=metadata) else {}


async def _send_welcome(source: Any, *, adapter: Any = None, metadata: dict[str, Any] | None = None) -> dict[str, str]:
    text = _cards.build_welcome_text()
    _card_text, rows = _cards.build_brands_card()
    return _skip("welcome") if await send_card(source, text, rows, adapter=adapter, metadata=metadata) else {}


_COMMAND_PROMPT_ALIASES = {
    "matrix": "swot",
}


def _format_action_prompt(cmd: str, args: str = "") -> str | None:
    canonical = _COMMAND_PROMPT_ALIASES.get(cmd, cmd)
    key = canonical if canonical.startswith("ca:act:") else f"ca:act:{canonical}"
    base = ACTION_PROMPTS.get(key)
    if base is None:
        return None
    target = (args or "").strip()
    if not target:
        return base
    action = key.rsplit(":", 1)[-1]
    if action == "teardown":
        return (
            f"Analyze the value proposition, problems solved, desires fulfilled, benefits, cited proof data, "
            f"pricing structure, and website technographics for '{target}' (compared against my active focus brand)."
        )
    if action == "reviews":
        return (
            f"Find good (4-5 star) and bad (1-3 star) customer reviews on G2, ProductHunt, Trustpilot, "
            f"Google Maps, and Reddit for '{target}' (compared against my active focus brand)."
        )
    if action == "marketing":
        return (
            f"Pull and reverse-engineer the best LinkedIn and X posts for '{target}', and examine their "
            f"marketing channels, paid ads, brand identity, and customer journey (compared against my active focus brand)."
        )
    if action == "swot":
        return (
            f"Conduct a SWOT analysis, differentiation playbook, and render a 2x2 positioning matrix chart "
            f"comparing my active focus brand against '{target}'."
        )
    return f"{base}\n\nTarget: {target}"


async def _rewrite_to_prompt(_source: Any, event: Any) -> dict[str, str]:
    prompt = _format_action_prompt(command_name(event), command_args(event))
    if prompt is None:
        return {}
    return {"action": "rewrite", "text": prompt}


def _start_failure_text() -> str:
    return (
        "⚠️ **I couldn't start a new conversation just now.**\n\n"
        "Your saved brands and competitors are untouched, please try `/new` again in a moment."
    )


def _start_success_text(title: str) -> str:
    lines = ["✨ **Started a fresh conversation!**"]
    if title:
        lines.append(f"📝 **Title:** {title}")
    lines.extend(
        [
            "",
            _cards.focus_banner(),
            "",
            "Send a brand, competitor, or question whenever you're ready.",
        ]
    )
    return "\n".join(lines)


async def cmd_new(
    gateway: Any,
    event: Any,
    source: Any,
    *,
    adapter: Any = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, str] | None:
    """/new and /reset: reset the session with zero buttons and never claim a false success."""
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
    if not sent:
        return None
    return _skip("new_session")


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
        "Stopped the current analysis. Send a new message whenever you're ready.",
        [],
        adapter=adapter,
        metadata=metadata,
    )
    return _skip("stop") if sent else None


async def cmd_reminders(
    _gateway: Any,
    _event: Any,
    source: Any,
    *,
    adapter: Any = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, str]:
    return await _send_reminders(source, adapter=adapter, metadata=metadata)


async def cmd_brands(
    _gateway: Any,
    event: Any,
    source: Any,
    *,
    adapter: Any = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, str]:
    arg = command_args(event)
    if arg:
        switched = store.set_active_brand(arg)
        text, rows = _cards.build_brands_card()
        if switched.get("ok"):
            active = switched.get("active_brand") or {}
            prefix = f"✅ **Active focus switched to {active.get('name', arg)} (Slot {active.get('slot', '?')}).**\n\n"
        else:
            prefix = f"⚠️ {switched.get('message') or f'Could not find a saved brand matching {arg!r}.'}\n\n"
        return _skip("focus_switch") if await send_card(source, prefix + text, rows, adapter=adapter, metadata=metadata) else {}
    return await _send_brands(source, adapter=adapter, metadata=metadata)


def reg_cmd_brands(args: str = "", **_kwargs: Any) -> str:
    arg = str(args or "").strip()
    if arg:
        switched = store.set_active_brand(arg)
        card = _cards.build_brands_card()[0]
        if switched.get("ok"):
            active = switched.get("active_brand") or {}
            return f"✅ **Active focus switched to {active.get('name', arg)} (Slot {active.get('slot', '?')}).**\n\n{card}"
        return f"⚠️ {switched.get('message') or f'Could not find a saved brand matching {arg!r}.'}\n\n{card}"
    return _cards.build_brands_card()[0]


def reg_cmd_competitors(_args: str = "", **_kwargs: Any) -> str:
    return _cards.build_competitors_card()[0]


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
    "help": lambda _gw, _ev, src, **kw: _send_help(src, **kw),
    "start": lambda _gw, _ev, src, **kw: _send_welcome(src, **kw),
    "brands": cmd_brands,
    "brand": cmd_brands,
    "focus": cmd_brands,
    "competitors": lambda _gw, _ev, src, **kw: _send_competitors(src, **kw),
    "reminders": cmd_reminders,
    "teardown": lambda _gw, ev, src, **_kw: _rewrite_to_prompt(src, ev),
    "reviews": lambda _gw, ev, src, **_kw: _rewrite_to_prompt(src, ev),
    "marketing": lambda _gw, ev, src, **_kw: _rewrite_to_prompt(src, ev),
    "swot": lambda _gw, ev, src, **_kw: _rewrite_to_prompt(src, ev),
    "matrix": lambda _gw, ev, src, **_kw: _rewrite_to_prompt(src, ev),
}


def brand_focus_switch_target(source: Any, message: str) -> dict[str, Any]:
    """Apply a natural-language focus switch among the user's saved brands."""
    import comp_button_selector as button_selector

    overview = store.get_overview()
    brands = overview.get("brands") or []
    if len(brands) < 2:
        return {"switched": False}
    decision = button_selector.detect_brand_focus_switch(message, brands)
    if not decision.is_switching_or_setting_focus:
        return {"switched": False}
    target = store.set_active_brand(decision.matched_brand_name_or_slot or "")
    if not target.get("ok"):
        return {"switched": False}
    return {"switched": True, "banner": _cards.focus_banner(), "chat_id": chat_id_for(source)}
