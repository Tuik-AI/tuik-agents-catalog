"""Telegram send, typing, and callback bridge for Celeste."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import re
import time
from typing import Any

from . import _cards
from . import _constants  # noqa: F401
from . import _runtime as runtime
from ._callbacks import (
    handle_callback_query as handle_callback_query,
    install_callback_handler as install_callback_handler,
)
from ._constants import CELESTE_PROFILE, PROFILE_DIR, RESET_BANNER_MARKER
from ._text import is_stt_transcript_echo, sanitize_outbound_text

from astro_store import get_env_var  # noqa: E402

_ALLOWLIST_SPLIT_RE = re.compile(r"[,;\s]+")
_PLAIN_SEND_TTL_S = 30.0


def chat_id_for(source: Any) -> str:
    return str(getattr(source, "chat_id", "") or "")


def _lookup_session_key_in_db(chat_id: str) -> str:
    import sqlite3

    state_db = PROFILE_DIR / "state.db"
    if not state_db.exists():
        return ""
    with contextlib.suppress(Exception):
        con = sqlite3.connect(f"file:{state_db}?mode=ro", uri=True, timeout=0.5)
        try:
            cur = con.execute(
                "SELECT session_key FROM sessions WHERE session_key LIKE ? ORDER BY last_activity_at DESC LIMIT 1",
                (f"%:telegram:%:{chat_id}",),
            )
            row = cur.fetchone()
            if row and row[0]:
                return str(row[0])
        finally:
            con.close()
    return ""


def session_key_for(source: Any, gateway: Any = None) -> str:
    if source is None:
        return ""
    explicit = str(getattr(source, "session_id", "") or getattr(source, "session_key", "") or "").strip()
    if explicit:
        return explicit
    gw = gateway or runtime.LAST_GATEWAY
    if gw is not None:
        session_store = getattr(gw, "session_store", None)
        gen = getattr(session_store, "_generate_session_key", None)
        if callable(gen):
            with contextlib.suppress(Exception):
                key = str(gen(source) or "").strip()
                if key:
                    return key
    chat_id = chat_id_for(source)
    if not chat_id:
        return ""
    db_key = _lookup_session_key_in_db(chat_id)
    if db_key:
        return db_key
    chat_type = str(getattr(source, "chat_type", "") or "private").lower()
    kind = "dm" if chat_type in {"private", "dm"} else "group"
    return f"agent:{CELESTE_PROFILE}:telegram:{kind}:{chat_id}"


def _allowed_ids(adapter: Any) -> set[str]:
    raw: Any = None
    for attr in ("allowed_users", "_allowed_users", "allowed_user_ids"):
        value = getattr(adapter, attr, None)
        if value:
            raw = value
            break
    if raw is None:
        raw = get_env_var("TELEGRAM_ALLOWED_USERS")
    if isinstance(raw, str):
        parts = raw.split(",")
    elif isinstance(raw, (list, tuple, set)):
        parts = [str(item) for item in raw]
    else:
        parts = []
    return {piece.strip() for part in parts for piece in _ALLOWLIST_SPLIT_RE.split(str(part)) if piece.strip()}


def callback_sender_id(update: Any) -> str:
    query = getattr(update, "callback_query", None)
    user = getattr(query, "from_user", None)
    return str(getattr(user, "id", "") or "")


def is_authorized_callback(update: Any, adapter: Any = None, **_ignored: Any) -> bool:
    sender = callback_sender_id(update)
    if not sender:
        return False
    allowed = _allowed_ids(adapter)
    return bool(allowed and sender in allowed)


def begin_turn(source: Any, gateway: Any = None) -> int:
    chat_id = chat_id_for(source)
    key = session_key_for(source, gateway=gateway)
    seq = runtime.TURN_SEQ.get(key, 0) + 1
    runtime.TURN_SEQ[key] = seq
    if chat_id:
        runtime.ACTIVE_CHAT_BY_SESSION[key] = chat_id
        runtime.LAST_SESSION_KEYS[chat_id] = key
        runtime.LAST_MARKUP_MSG.pop(chat_id, None)
    return seq


def mark_plain_send(source: Any, text: str) -> None:
    chat_id = chat_id_for(source)
    if chat_id:
        runtime.PLAIN_SENDS[chat_id] = {"prefix": (text or "")[:60], "expires": time.monotonic() + _PLAIN_SEND_TTL_S}


def _consume_plain_send(chat_id: str, text: str) -> bool:
    pending = runtime.PLAIN_SENDS.get(chat_id)
    if not pending:
        return False
    if time.monotonic() > float(pending.get("expires", 0.0)):
        runtime.PLAIN_SENDS.pop(chat_id, None)
        return False
    if not (text or "").startswith(pending["prefix"]):
        return False
    runtime.PLAIN_SENDS.pop(chat_id, None)
    return True


async def _inject_via_ctx(prompt: str, chat_id: str, session_key: str, uid: str, ctype: str) -> bool:
    ctx_inject = getattr(runtime.CTX, "inject_message", None) if runtime.CTX is not None else None
    if not callable(ctx_inject):
        return False
    origin: dict[str, Any] = {"platform": "telegram", "chat_id": chat_id, "chat_type": ctype}
    if uid:
        origin["user_id"] = uid
    candidates = [
        {"role": "user", "session_key": session_key},
        {"role": "user", "origin": origin},
    ] if session_key else [{"role": "user", "origin": origin}]
    for kwargs in candidates:
        with contextlib.suppress(Exception):
            res = ctx_inject(prompt, **kwargs)
            if inspect.isawaitable(res):
                res = await res
            if res:
                return True
    return False


async def _inject_via_adapter(adapter: Any, prompt: str, chat_id: str, session_key: str) -> bool:
    fn = getattr(adapter, "inject_message", None)
    if not callable(fn):
        return False
    for kwargs in (
        {"chat_id": chat_id, "text": prompt, "session_key": session_key or None},
        {"chat_id": chat_id, "text": prompt},
        {"chat_id": chat_id, "message": prompt},
    ):
        try:
            result = fn(**{k: v for k, v in kwargs.items() if v is not None})
        except TypeError:
            continue
        except Exception:
            return False
        if inspect.isawaitable(result):
            try:
                result = await result
            except Exception:
                return False
        return result is not False
    return False


async def inject_followup_message(
    adapter: Any,
    source: Any,
    prompt: str,
    *,
    user_id: str = "",
    chat_type: str = "private",
) -> bool:
    chat_id = chat_id_for(source)
    if not chat_id:
        return False
    session_key = session_key_for(source)
    uid = user_id or str(getattr(source, "user_id", "") or "")
    ctype = "dm" if str(chat_type or "private").lower() in {"private", "dm"} else "group"
    if await _inject_via_ctx(prompt, chat_id, session_key, uid, ctype):
        return True
    return await _inject_via_adapter(adapter, prompt, chat_id, session_key)


def _split_send_args(args: tuple[Any, ...], kwargs: dict[str, Any]) -> tuple[Any, str, Any, Any, dict[str, Any]]:
    chat_id = kwargs.pop("chat_id", args[0] if len(args) > 0 else None)
    content = kwargs.pop("content", None)
    if content is None:
        content = kwargs.pop("text", args[1] if len(args) > 1 else "")
    reply_to = kwargs.pop("reply_to", args[2] if len(args) > 2 else None)
    metadata = kwargs.pop("metadata", args[3] if len(args) > 3 else None)
    return chat_id, str(content or ""), reply_to, metadata, kwargs


def _normalize_msg_id(msg_id: Any) -> Any:
    if isinstance(msg_id, str) and msg_id.strip().isdigit():
        return int(msg_id.strip())
    return msg_id


def _final_message_id(result: Any) -> Any:
    raw = getattr(result, "raw_response", None)
    if raw is None and isinstance(result, dict):
        raw = result.get("raw_response")
    if isinstance(raw, dict):
        for k in ("message_ids", "continuation_message_ids"):
            ids = raw.get(k)
            if isinstance(ids, (list, tuple)) and ids:
                return _normalize_msg_id(ids[-1])
        if raw.get("last_message_id"):
            return _normalize_msg_id(raw["last_message_id"])
    cont = getattr(result, "continuation_message_ids", None)
    if isinstance(cont, (list, tuple)) and cont:
        return _normalize_msg_id(cont[-1])
    msg_id = getattr(result, "message_id", None)
    if msg_id is None and isinstance(result, dict):
        msg_id = result.get("message_id")
    return _normalize_msg_id(msg_id)


def _chat_target(chat_id: Any) -> Any:
    s = str(chat_id or "")
    return int(s) if s.lstrip("-").isdigit() else chat_id


async def _clear_previous_markup(adapter: Any, chat_id: Any, prev_msg_id: Any) -> None:
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    if bot is None or not prev_msg_id:
        return
    with contextlib.suppress(Exception):
        await bot.edit_message_reply_markup(
            chat_id=_chat_target(chat_id),
            message_id=_normalize_msg_id(prev_msg_id),
            reply_markup=None,
        )


async def _attach_markup(adapter: Any, chat_id: Any, result: Any, markup: Any) -> Any:
    msg_id = _final_message_id(result)
    if markup is None:
        return msg_id
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    if bot is None or not msg_id:
        return msg_id
    with contextlib.suppress(Exception):
        await bot.edit_message_reply_markup(chat_id=_chat_target(chat_id), message_id=msg_id, reply_markup=markup)
    return msg_id


def _compose_markup(rows: list[list[dict[str, str]]]) -> Any:
    capped = _cards.cap_rows(rows)
    if not capped:
        return None
    try:
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    except Exception:
        return None
    buttons = []
    for row in capped:
        built_row = []
        for btn in row:
            if btn.get("url"):
                built_row.append(InlineKeyboardButton(btn["text"], url=btn["url"]))
            elif btn.get("callback_data"):
                built_row.append(InlineKeyboardButton(btn["text"], callback_data=btn["callback_data"]))
        if built_row:
            buttons.append(built_row)
    return InlineKeyboardMarkup(buttons) if buttons else None


def _is_plain_or_reset(chat_id_s: str, raw_content: str, final_text: str, meta_dict: dict[str, Any]) -> bool:
    from . import _i18n as i18n

    if meta_dict.get("_interim_send") or meta_dict.get("non_conversational"):
        return True
    if _consume_plain_send(chat_id_s, raw_content):
        return True
    low_final = final_text.strip().lower()
    return RESET_BANNER_MARKER in low_final or any(
        low_final.startswith(m)
        for m in (*i18n.all_markers_for("reset_banner"), *i18n.all_markers_for("new_success_head"))
    )


async def _apply_contextual_markup(
    adapter: Any,
    chat_id: Any,
    chat_id_s: str,
    result: Any,
    curated: list[list[dict[str, str]]] | None,
) -> None:
    source = _SimpleSource(chat_id=chat_id_s, session_id=_session_for_chat(chat_id_s))
    turn = runtime.TURN_SEQ.get(session_key_for(source), 0)
    prev_markup = runtime.LAST_MARKUP_MSG.get(chat_id_s)
    same_turn_continuation = bool(curated is None and turn > 0 and prev_markup and prev_markup[0] == turn)
    markup = _compose_markup([list(row) for row in curated] if curated is not None else [])
    final_msg_id = _final_message_id(result)

    if same_turn_continuation and prev_markup and prev_markup[1] and prev_markup[1] != final_msg_id:
        await _clear_previous_markup(adapter, chat_id, prev_markup[1])
    await _attach_markup(adapter, chat_id, result, markup)
    if turn > 0 and final_msg_id and markup is not None:
        runtime.LAST_MARKUP_MSG[chat_id_s] = (turn, final_msg_id)


async def _send_via_original(adapter: Any, orig: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
    from ._status import record_gateway_loop, suppress_slow_status

    record_gateway_loop()
    chat_id, content, reply_to, metadata, extra = _split_send_args(args, kwargs)
    extra.pop("reply_markup", None)
    extra.pop("reply_keyboard", None)
    extra["reply_to"] = reply_to
    extra["metadata"] = metadata
    if is_stt_transcript_echo(content):
        return await orig(chat_id, content, **extra)

    chat_id_s = str(chat_id)
    umsg = runtime.LAST_USER_MSG.get(chat_id_s, "")
    lang_hint = runtime.CHAT_LANG_HINT.get(chat_id_s, "")
    meta_dict = metadata if isinstance(metadata, dict) else {}

    suppress_slow_status(chat_id_s)
    final_text = await asyncio.to_thread(sanitize_outbound_text, content, umsg, lang=lang_hint)
    if _is_plain_or_reset(chat_id_s, content, final_text, meta_dict):
        return await orig(chat_id, final_text, **extra)

    result, curated = await asyncio.gather(
        orig(chat_id, final_text, **extra),
        asyncio.to_thread(_cards.curated_rows_for, final_text, umsg, lang=lang_hint),
    )
    await _apply_contextual_markup(adapter, chat_id, chat_id_s, result, curated)
    return result


def _session_for_chat(chat_id: str) -> str:
    for session_key, mapped in runtime.ACTIVE_CHAT_BY_SESSION.items():
        if mapped == chat_id:
            return session_key
    return runtime.LAST_SESSION_KEYS.get(chat_id, chat_id)


class _SimpleSource:
    __slots__ = ("adapter", "chat_id", "chat_type", "session_id", "user_id")

    def __init__(
        self,
        chat_id: str = "",
        session_id: str = "",
        adapter: Any = None,
        user_id: str = "",
        chat_type: str = "dm",
    ) -> None:
        self.chat_id = chat_id
        self.session_id = session_id
        self.adapter = adapter
        self.user_id = user_id
        self.chat_type = chat_type


_BG_TASKS: set[asyncio.Task[Any]] = set()
_MENU_SYNC_SCHEDULED: set[int] = set()
_TELEGRAM_COMMANDS: tuple[tuple[str, str], ...] = (
    ("start", "Start and open the main menu"),
    ("chart", "Calculate and read a full birth chart with wheel art"),
    ("signs", "Pick any of the 12 zodiac signs for today's forecast"),
    ("today", "See today's sky and your personal transits"),
    ("year", "Full yearly forecast (Solar Return, year theme, eclipses)"),
    ("moon", "Current Moon phase, upcoming lunations, and eclipses"),
    ("synastry", "Compare two charts for compatibility"),
    ("news", "Fresh astrology news and transit updates"),
    ("art", "Create a storybook astrological illustration"),
    ("profiles", "View or manage your saved profiles directory"),
    ("reminders", "Manage scheduled general and personal briefings"),
    ("credits", "Check your AI usage and balance"),
    ("keys", "View, add, or update your provider API keys"),
    ("new", "Start a fresh chat while keeping saved profiles"),
    ("stop", "Pause the current reply"),
    ("help", "See what Astrology Agent can help with"),
)


def _schedule_menu_sync(adapter: Any) -> None:
    if adapter is None or id(adapter) in _MENU_SYNC_SCHEDULED:
        return
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    if bot is None or not hasattr(bot, "set_my_commands"):
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    _MENU_SYNC_SCHEDULED.add(id(adapter))

    async def _push() -> None:
        await asyncio.sleep(4.0)
        with contextlib.suppress(Exception):
            from telegram import (
                BotCommand,
                BotCommandScopeAllGroupChats,
                BotCommandScopeAllPrivateChats,
                BotCommandScopeDefault,
            )

            cmds = [BotCommand(c, d) for c, d in _TELEGRAM_COMMANDS]
            for scope in (
                BotCommandScopeDefault(),
                BotCommandScopeAllPrivateChats(),
                BotCommandScopeAllGroupChats(),
            ):
                with contextlib.suppress(Exception):
                    await bot.set_my_commands(cmds, scope=scope)

    task = loop.create_task(_push())
    _BG_TASKS.add(task)
    task.add_done_callback(_BG_TASKS.discard)


def wire_telegram_ux(app: Any = None, adapter: Any = None) -> bool:
    if adapter is not None:
        owner = getattr(adapter, "_owner_profile", None) or getattr(adapter, "_hermes_profile_name", None)
        if owner not in (None, "", CELESTE_PROFILE):
            return False
    if adapter is None and app is not None:
        from types import SimpleNamespace

        adapter = SimpleNamespace(_app=app, send=None)
    if adapter is None:
        return False
    ensure_telegram_ux_hooks(adapter)
    _schedule_menu_sync(adapter)
    return install_callback_handler(adapter)


def ensure_telegram_ux_hooks(adapter: Any) -> bool:
    if adapter is None:
        return False
    runtime.LATEST_ADAPTER = adapter
    orig = getattr(adapter, "send", None)
    if callable(orig) and not getattr(adapter, "_celeste_ux_patched", False):
        async def _patched_send(*args: Any, **kwargs: Any) -> Any:
            return await _send_via_original(adapter, orig, args, kwargs)

        try:
            adapter.send = _patched_send
            adapter._celeste_ux_patched = True
        except Exception:
            return False

    typing = getattr(adapter, "send_typing", None)
    if callable(typing) and not getattr(adapter, "_celeste_typing_patched", False):
        async def _patched_typing(chat_id: Any, metadata: Any = None) -> Any:
            from ._status import start_slow_status

            start_slow_status(str(chat_id), metadata=metadata)
            return await typing(chat_id, metadata=metadata)

        try:
            adapter.send_typing = _patched_typing
            adapter._celeste_typing_patched = True
        except Exception:
            return False
    return callable(orig)
