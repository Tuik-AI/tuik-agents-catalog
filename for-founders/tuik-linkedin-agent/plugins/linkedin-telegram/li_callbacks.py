"""Inline-button callback dispatch for LinkedIn actions and button-only HITL."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
from typing import Any

logger = logging.getLogger(__name__)

from li_buttons import build_inline_keyboard_rows, confirmation_rows, to_ptb_markup
from li_config import LINKEDIN_PROFILE, profile_dir
from li_crons import find_user_reminder, format_reminders_message, mutate_user_reminder
import li_i18n
from li_rules import pop_pending_confirmation, queue_pending_confirmation
from li_send import send_plain
from li_sessions import is_allowed_telegram_user, session_has_live_entry, session_key_for
from li_status import clear_slow_status, start_slow_status
import li_state as rt
import store
import zernio_client

_PROMPT_I18N_KEYS: dict[str, str] = {
    "li:publish": "prompt_publish",
    "li:schedule": "prompt_schedule",
    "li:rewrite": "prompt_rewrite",
    "li:humanize": "prompt_humanize",
    "li:add_image": "prompt_add_image",
    "li:infographic": "prompt_infographic",
    "li:keep_text": "prompt_keep_text",
    "li:opt:1": "prompt_opt_1",
    "li:opt:2": "prompt_opt_2",
    "li:opt:other": "prompt_opt_other",
    "li:retry_visual": "prompt_retry_visual",
    "li:pick_hook:1": "prompt_pick_hook_1",
    "li:pick_hook:2": "prompt_pick_hook_2",
    "li:pick_hook:3": "prompt_pick_hook_3",
    "li:fresh_hooks": "prompt_fresh_hooks",
    "li:paste_examples": "prompt_paste_examples",
    "li:import_url": "prompt_import_url",
    "li:interview": "prompt_interview",
    "li:add_anti_example": "prompt_add_anti_example",
    "li:drafts": "prompt_drafts",
    "li:ideas": "prompt_ideas",
}

# Backwards-compatible default English map; active turns resolve via get_prompt_for_callback().
PROMPT_MAP: dict[str, str] = {
    cb_id: li_i18n.t(key, lang="en-US") for cb_id, key in _PROMPT_I18N_KEYS.items()
}


def get_prompt_for_callback(data: str, *, lang: str | None = None) -> str:
    i18n_key = _PROMPT_I18N_KEYS.get(data)
    if i18n_key:
        return li_i18n.t(i18n_key, lang=lang)
    return PROMPT_MAP.get(data, "")


_ONBOARDING_ACTIONS = {"li:paste_examples", "li:import_url", "li:interview", "li:add_anti_example"}
_PUBLISH_ACTIONS = {"li:publish", "li:schedule"}


def _callback_context(query: Any) -> dict[str, Any]:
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
            result = auth_cb(query, ctx_fn(query) if callable(ctx_fn) else _callback_context(query), "Not authorized.")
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


async def _edit_or_send(adapter: Any, query: Any, chat_id: str, text: str, markup: Any) -> None:
    format_fn = getattr(adapter, "format_message", None)
    try:
        if callable(format_fn):
            await query.edit_message_text(format_fn(text), parse_mode="MarkdownV2", reply_markup=markup)
        else:
            await query.edit_message_text(text, reply_markup=markup)
    except Exception:
        await send_plain(adapter, chat_id, text)


async def _refresh_reminder_message(adapter: Any, query: Any, chat_id: str, *, page: int = 0) -> None:
    new_text, _ = format_reminders_message(page=page)
    markup = to_ptb_markup(build_inline_keyboard_rows(new_text, page=page))
    await _edit_or_send(adapter, query, chat_id, new_text, markup)


def _split_id_and_page(raw: str) -> tuple[str, int]:
    text = (raw or "").strip()
    if ":" in text:
        head, tail = text.rsplit(":", 1)
        if tail.isdigit():
            return head.strip(), int(tail)
    return text, 0


async def _prompt_reminder_delete_confirmation(
    adapter: Any,
    query: Any,
    chat_id: str,
    job_id: str,
    page: int,
) -> None:
    target = find_user_reminder(job_id)
    if target is None:
        await query.answer(li_i18n.t("cron_not_found"), show_alert=True)
        await _refresh_reminder_message(adapter, query, chat_id, page=page)
        return
    name = str(target.get("name") or "Posting reminder").strip()
    entry = queue_pending_confirmation(
        profile_dir(),
        kind="reminder_delete",
        summary=f"Remove reminder '{name}'",
        args={"job_id": job_id, "name": name, "from_reminders_ui": True, "page": page},
        chat_id=chat_id,
        attached=True,
    )
    prompt_text = li_i18n.t("confirm_reminder_delete", name=name)
    markup = to_ptb_markup(confirmation_rows([entry]))
    await query.answer()
    await _edit_or_send(adapter, query, chat_id, prompt_text, markup)


async def _handle_reminder_callback(adapter: Any, query: Any, chat_id: str, data: str) -> None:
    if data.startswith("li:rem_del:"):
        job_id, page = _split_id_and_page(data[len("li:rem_del:") :])
        if not job_id:
            await query.answer(li_i18n.t("cb_reminder_invalid"), show_alert=True)
            return
        await _prompt_reminder_delete_confirmation(adapter, query, chat_id, job_id, page)
        return

    parts = data.split(":", 3)
    if len(parts) != 4:
        await query.answer(li_i18n.t("cb_reminder_invalid"), show_alert=True)
        return
    op_code = parts[2]
    if op_code == "pg":
        page = int(parts[3]) if parts[3].isdigit() else 0
        await query.answer()
        await _refresh_reminder_message(adapter, query, chat_id, page=page)
        return
    job_id, page = _split_id_and_page(parts[3])
    if op_code == "d":
        await _prompt_reminder_delete_confirmation(adapter, query, chat_id, job_id, page)
        return
    operation = {"p": "pause", "r": "resume"}.get(op_code, "")
    ok, note = mutate_user_reminder(operation, job_id)
    await query.answer(note, show_alert=not ok)
    if ok:
        await _refresh_reminder_message(adapter, query, chat_id, page=page)


async def _exec_cancel_post(args: dict[str, Any]) -> tuple[bool, str]:
    post_id = str(args.get("post_id") or "").strip()
    res = await asyncio.to_thread(zernio_client.cancel_post, post_id, approved_by_user=True)
    if res.get("ok"):
        return True, li_i18n.t("cb_post_cancelled")
    return False, li_i18n.t("cb_action_failed", error=str(res.get("error") or ""))


async def _exec_voice_reset(args: dict[str, Any]) -> tuple[bool, str]:
    res = await asyncio.to_thread(
        store.reset_voice_state,
        clear_examples=bool(args.get("clear_examples", True)),
        clear_profile=bool(args.get("clear_profile", False)),
        clear_negative_examples=bool(args.get("clear_negative_examples", False)),
    )
    if res.get("ok"):
        return True, li_i18n.t("cb_voice_reset_done")
    return False, li_i18n.t("cb_action_failed", error=str(res.get("error") or ""))


async def _exec_draft_delete(args: dict[str, Any]) -> tuple[bool, str]:
    res = await asyncio.to_thread(
        store.delete_draft,
        draft_id=str(args.get("draft_id") or ""),
        title_or_query=str(args.get("title_or_query") or ""),
    )
    if res.get("ok"):
        title = str(res.get("deleted_title") or args.get("title") or "Untitled")
        return True, li_i18n.t("cb_draft_deleted", title=title)
    return False, li_i18n.t("cb_action_failed", error=str(res.get("error") or ""))


async def _exec_reminder_delete(args: dict[str, Any]) -> tuple[bool, str]:
    job_id = str(args.get("job_id") or "").strip()
    name = str(args.get("name") or "Reminder").strip()
    ok, note = mutate_user_reminder("remove", job_id)
    if ok:
        return True, li_i18n.t("cb_reminder_removed", name=name)
    return False, li_i18n.t("cb_action_failed", error=note)


_CONFIRM_EXECUTORS = {
    "cancel_post": _exec_cancel_post,
    "voice_reset": _exec_voice_reset,
    "draft_delete": _exec_draft_delete,
    "reminder_delete": _exec_reminder_delete,
}


async def _execute_confirmed_action(entry: dict[str, Any]) -> tuple[bool, str]:
    kind = str(entry.get("kind") or "").strip()
    args = entry.get("args") if isinstance(entry.get("args"), dict) else {}
    executor = _CONFIRM_EXECUTORS.get(kind)
    if executor is None:
        return False, li_i18n.t("cb_out_of_date")
    return await executor(args)


async def _handle_confirmation_callback(adapter: Any, query: Any, chat_id: str, data: str) -> None:
    parts = data.split(":", 3)
    if len(parts) != 4 or parts[2] not in {"ok", "no"}:
        await query.answer(li_i18n.t("cb_out_of_date"), show_alert=False)
        return
    approve = parts[2] == "ok"
    token = parts[3].strip()
    entry = pop_pending_confirmation(profile_dir(), token, chat_id=chat_id)
    if entry is None:
        await query.answer(li_i18n.t("cb_confirm_expired"), show_alert=True)
        with contextlib.suppress(Exception):
            await query.edit_message_reply_markup(reply_markup=None)
        return

    args = entry.get("args") if isinstance(entry.get("args"), dict) else {}
    from_reminders_ui = bool(args.get("from_reminders_ui"))
    page = int(args.get("page") or 0) if str(args.get("page") or "0").isdigit() else 0

    if not approve:
        await query.answer(li_i18n.t("cb_cancelled"))
        if from_reminders_ui:
            await _refresh_reminder_message(adapter, query, chat_id, page=page)
            return
        with contextlib.suppress(Exception):
            await query.edit_message_reply_markup(reply_markup=None)
        await send_plain(adapter, chat_id, li_i18n.t("cb_cancelled_msg"))
        return

    ok, note = await _execute_confirmed_action(entry)
    await query.answer(note.replace("*", "")[:180], show_alert=not ok)
    if from_reminders_ui:
        await _refresh_reminder_message(adapter, query, chat_id, page=page)
        return
    with contextlib.suppress(Exception):
        await query.edit_message_reply_markup(reply_markup=None)
    await send_plain(adapter, chat_id, note)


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
    synthetic = get_prompt_for_callback(data)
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
            await query.answer(li_i18n.t("cb_working"))
        else:
            await query.answer(li_i18n.t("cb_send_failed"))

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
            li_i18n.t("cb_start_failed"),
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
        await query.answer(li_i18n.t("cb_unavailable"), show_alert=True)
        return

    message = getattr(query, "message", None)
    chat_id = str(getattr(message, "chat_id", "") or "")
    user_id = str(getattr(getattr(query, "from_user", None), "id", "") or "")

    if not await _is_authorized(adapter, query, user_id, chat_id):
        await query.answer(li_i18n.t("cb_not_authorized"), show_alert=False)
        return

    if data == "li:tts":
        await query.answer()
        return
    if data.startswith("li:cf:"):
        await _handle_confirmation_callback(adapter, query, chat_id, data)
        return
    if data.startswith(("li:cr:", "li:rem_del:")):
        await _handle_reminder_callback(adapter, query, chat_id, data)
        return
    if data in _PROMPT_I18N_KEYS:
        await _dispatch_prompt(adapter, query, data, chat_id, message, gateway, ctx or rt.CTX, user_id)
        return
    await query.answer(li_i18n.t("cb_out_of_date"), show_alert=False)
