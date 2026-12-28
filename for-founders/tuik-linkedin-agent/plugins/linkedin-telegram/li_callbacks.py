"""Inline-button callback dispatch for LinkedIn actions."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
from typing import Any

logger = logging.getLogger(__name__)

from li_buttons import build_inline_keyboard_rows, to_ptb_markup
from li_config import LINKEDIN_PROFILE
from li_crons import format_reminders_message, mutate_user_reminder
from li_send import send_plain
from li_sessions import is_allowed_telegram_user, session_has_live_entry, session_key_for
from li_status import clear_slow_status, start_slow_status
import li_state as rt
import store

PROMPT_MAP = {
    "li:publish": "Approved, please publish that draft to LinkedIn right now (and attach the draft's image_path if we generated or attached an image).",
    "li:schedule": "Approved, please schedule that draft for the next best LinkedIn posting window (and attach the draft's image_path if we generated or attached an image).",
    "li:rewrite": "Please pitch 3 sharper, more disruptive Hook + Re-hook pairs (~8 words max each) so I can pick one.",
    "li:humanize": "Please run another strict humanize & anti-AI-slop pass on that draft so it sounds even more natural in my voice.",
    "li:add_image": (
        "I want to add a corporate or founder LinkedIn image to that draft. "
        "Using linkedin-image-creator, suggest the 2 best visual directions for this post "
        "and invite me to drop up to 3 reference photos (like a headshot, product shot, or brand style) "
        "or tell you Option 1/2 to generate right away."
    ),
    "li:infographic": (
        "I want to add a clean infographic for that draft. "
        "Using linkedin-infographic, suggest the 2 best layout and visual look options for this post "
        "using only friendly, plain-English names (never technical slugs or internal names), "
        "and invite me to reply 1, 2, or drop a brand logo/color screenshot to match."
    ),
    "li:keep_text": (
        "Keep this post text-only, I'm happy with the story as-is. "
        "Please mark it ready to publish now or schedule for the next best slot."
    ),
    "li:opt:1": "Approved, go with Option 1 and generate that visual now.",
    "li:opt:2": "Approved, go with Option 2 and generate that visual now.",
    "li:opt:other": (
        "Neither Option 1 nor Option 2 feels quite right, pitch 2 fresh visual concepts first "
        "and wait for my approval before generating anything."
    ),
    "li:retry_visual": (
        "Let's try a different visual for this draft, pitch 2 fresh visual concepts first "
        "and wait for my approval before generating anything."
    ),
    "li:pick_hook:1": "I pick Hook 1, please write the full LinkedIn post using Hook 1 in my voice.",
    "li:pick_hook:2": "I pick Hook 2, please write the full LinkedIn post using Hook 2 in my voice.",
    "li:pick_hook:3": "I pick Hook 3, please write the full LinkedIn post using Hook 3 in my voice.",
    "li:fresh_hooks": "None of those 3 quite hit, please pitch 3 fresh, more disruptive Hook + Re-hook pairs from different angles.",
    "li:paste_examples": "I want to paste my example posts/articles now so you can learn my writing style.",
    "li:import_url": "I want to import my writing style automatically from my LinkedIn profile URL.",
    "li:interview": "Let's do a quick 5-question style and Story Bank interview so you learn my voice.",
    "li:add_anti_example": "I want to save a 'never sound like this' anti-example post so you know what tone or style I hate.",
    "li:drafts": "Show me my recent saved LinkedIn drafts and scheduled posts.",
    "li:ideas": "Pitch 3 fresh, sharp LinkedIn post hook ideas in my voice.",
}

_ONBOARDING_ACTIONS = {"li:paste_examples", "li:import_url", "li:interview", "li:add_anti_example"}
_PUBLISH_ACTIONS = {"li:publish", "li:schedule"}


def _callback_context(adapter: Any, query: Any) -> dict[str, Any]:
    message = getattr(query, "message", None)
    chat = getattr(message, "chat", None)
    user = getattr(query, "from_user", None)
    return {
        "chat_id": getattr(message, "chat_id", None),
        "chat_type": getattr(chat, "type", None),
        "thread_id": getattr(message, "message_thread_id", None),
        "user_name": getattr(user, "first_name", None),
    }


async def _is_authorized(adapter: Any, query: Any, user_id: str, chat_id: str) -> bool:
    auth_cb = getattr(adapter, "_callback_authorized", None)
    if callable(auth_cb):
        ctx_fn = getattr(adapter, "_callback_ctx", None)
        try:
            result = auth_cb(query, ctx_fn(query) if callable(ctx_fn) else _callback_context(adapter, query), "Not authorized.")
            if inspect.isawaitable(result):
                result = await result
            return bool(result)
        except TypeError:
            try:
                result = auth_cb(query, user_id, chat_id)
            except Exception:
                return False
            if inspect.isawaitable(result):
                result = await result
            return bool(result)
        except Exception:
            return False
    return is_allowed_telegram_user(user_id)


async def _refresh_reminder_message(adapter: Any, query: Any, chat_id: str) -> None:
    new_text, _ = format_reminders_message()
    markup = to_ptb_markup(build_inline_keyboard_rows(new_text))
    format_fn = getattr(adapter, "format_message", None)
    try:
        if callable(format_fn):
            await query.edit_message_text(format_fn(new_text), parse_mode="MarkdownV2", reply_markup=markup)
        else:
            await query.edit_message_text(new_text, reply_markup=markup)
    except Exception:
        await send_plain(adapter, chat_id, new_text)


async def _handle_reminder_callback(adapter: Any, query: Any, chat_id: str, data: str) -> None:
    parts = data.split(":", 3)
    if len(parts) != 4:
        await query.answer("That reminder button is no longer valid.", show_alert=True)
        return
    operation = {"p": "pause", "r": "resume", "d": "remove"}.get(parts[2], "")
    ok, note = mutate_user_reminder(operation, parts[3])
    await query.answer(note, show_alert=not ok)
    if ok:
        await _refresh_reminder_message(adapter, query, chat_id)


def _inject_synthetic_turn(
    synthetic: str,
    chat_id: str,
    msg: Any,
    gateway: Any,
    ctx: Any,
    source: Any,
    user_id: str,
) -> tuple[bool, str]:
    session_key = session_key_for(gateway, source, chat_id, msg=msg)
    if ctx is None:
        return False, session_key
    origin = (
        source.to_dict()
        if source is not None and hasattr(source, "to_dict")
        else {
            "platform": "telegram",
            "chat_id": chat_id,
            "chat_type": str(getattr(getattr(msg, "chat", None), "type", "") or "private"),
            "user_id": user_id,
            "thread_id": str(getattr(msg, "message_thread_id", "") or "") or None,
            "profile": LINKEDIN_PROFILE,
        }
    )
    if isinstance(origin, dict) and not origin.get("profile"):
        origin["profile"] = LINKEDIN_PROFILE
    # Prefer origin-based injection: in multiplexed gateways, Hermes binds the live
    # connected adapter directly instead of relying on persisted transport_profile.
    try:
        if ctx.inject_message(synthetic, role="user", origin=origin):
            return True, session_key
    except Exception as exc:
        logger.debug("LinkedIn origin inject_message failed: %s", exc)
    if (
        session_key
        and rt.LAST_SESSION_KEYS.get(chat_id) == session_key
        and (gateway is None or session_has_live_entry(gateway, session_key))
    ):
        try:
            if ctx.inject_message(synthetic, role="user", session_key=session_key):
                return True, session_key
        except Exception as exc:
            logger.debug("LinkedIn session_key inject_message failed: %s", exc)
    return False, session_key


async def _send_typing(adapter: Any, chat_id: str, thread_id: Any) -> None:
    bot = getattr(adapter, "_bot", None)
    send_action = getattr(bot, "send_chat_action", None)
    if not callable(send_action):
        return
    with contextlib.suppress(Exception):
        kwargs: dict[str, Any] = {"chat_id": int(chat_id), "action": "typing"}
        if thread_id is not None:
            kwargs["message_thread_id"] = int(thread_id)
        result = send_action(**kwargs)
        if inspect.isawaitable(result):
            await result


async def _dispatch_prompt(
    adapter: Any,
    query: Any,
    data: str,
    chat_id: str,
    msg: Any,
    gateway: Any,
    ctx: Any,
    user_id: str,
) -> None:
    synthetic = PROMPT_MAP[data]
    rt.LAST_CHAT_ID = chat_id
    rt.PHASE_BY_CHAT.pop(chat_id, None)
    store.begin_turn_approval_gate(
        synthetic,
        button_approved=(data in _PUBLISH_ACTIONS),
        source="telegram_button",
        chat_id=chat_id,
    )
    if data == "li:keep_text":
        store.reset_turn_ui_state(stage="approval", keep_text_only=True, user_message=synthetic)
    elif data in _ONBOARDING_ACTIONS:
        store.reset_turn_ui_state(stage="onboarding", user_message=synthetic)
    else:
        store.reset_turn_ui_state(user_message=synthetic)

    source = rt.LAST_SOURCES.get(chat_id)
    gw = gateway or rt.LAST_GATEWAY
    thread_id = getattr(msg, "message_thread_id", None)
    delivered, _ = await asyncio.to_thread(_inject_synthetic_turn, synthetic, chat_id, msg, gw, ctx, source, user_id)
    if delivered:
        start_slow_status(adapter, chat_id, {"thread_id": thread_id} if thread_id is not None else None)

    async def _ack() -> None:
        if delivered:
            await query.answer("Got it, working on it…")
        else:
            await query.answer("Couldn't send that. Please tap again or type your choice.")

    async def _clear_markup() -> None:
        if not delivered:
            return
        with contextlib.suppress(Exception):
            await query.edit_message_reply_markup(reply_markup=None)

    tasks = [_ack()]
    if delivered:
        tasks.extend([_clear_markup(), _send_typing(adapter, chat_id, thread_id)])
    await asyncio.gather(*tasks, return_exceptions=True)

    if not delivered:
        await clear_slow_status(chat_id)
        await send_plain(
            adapter,
            chat_id,
            "I couldn't start that action. Send a quick message first so this chat is active, then tap the button again.",
        )


async def handle_li_callback(
    update: Any,
    _context: Any,
    *,
    adapter: Any = None,
    gateway: Any = None,
    ctx: Any = None,
) -> None:
    query = getattr(update, "callback_query", None)
    if query is None:
        return
    data = str(getattr(query, "data", "") or "")
    if not data.startswith("li:"):
        return
    adapter = adapter or rt.LATEST_ADAPTER
    if adapter is None:
        await query.answer("This action is unavailable right now.", show_alert=True)
        return

    message = getattr(query, "message", None)
    chat_id = str(getattr(message, "chat_id", "") or "")
    user_id = str(getattr(getattr(query, "from_user", None), "id", "") or "")

    if not await _is_authorized(adapter, query, user_id, chat_id):
        await query.answer("Not authorized.", show_alert=False)
        return

    if data == "li:tts":
        await query.answer()
        return
    if data.startswith("li:cr:"):
        await _handle_reminder_callback(adapter, query, chat_id, data)
        return
    if data in PROMPT_MAP:
        await _dispatch_prompt(adapter, query, data, chat_id, message, gateway, ctx or rt.CTX, user_id)
        return
    await query.answer("That button is out of date.", show_alert=False)
