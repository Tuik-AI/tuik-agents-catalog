"""Attach Telegram send/typing UX wrappers and the callback handler exactly once."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any

from li_buttons import confirmation_rows, select_buttons_for_outbound, to_ptb_markup
from li_callbacks import handle_li_callback
from li_config import LINKEDIN_PROFILE, profile_dir
import li_i18n
from li_links import extract_links_as_buttons
from li_rules import consume_unattached_confirmations
from li_status import clear_slow_status, start_delegation_loading, start_slow_status
from li_text import (
    extract_quote_blocks,
    extract_quote_body,
    is_stt_transcript_echo,
    normalize_telegram_blockquotes,
    rewrite_session_reset_banner,
    sanitize_outbound_text,
)
import li_state as rt
import store

_LOG = logging.getLogger("linkedin_telegram.ux")


def callback_handler_installed(app: Any) -> bool:
    handlers = getattr(app, "handlers", None)
    if not isinstance(handlers, dict):
        return False
    for group_handlers in handlers.values():
        for handler in group_handlers or []:
            if getattr(getattr(handler, "callback", None), "_li_callback_handler", False):
                return True
    return False


def _mark_callback_installed(app: Any) -> None:
    with contextlib.suppress(TypeError):
        rt.CB_INSTALLED_APPS.add(app)


def _cb_already_installed(app: Any) -> bool:
    if callback_handler_installed(app):
        return True
    with contextlib.suppress(TypeError):
        return app in rt.CB_INSTALLED_APPS
    return False


def _resolve_adapter(adapter: Any) -> Any:
    return rt.LATEST_ADAPTER or adapter


async def _delete_delegation_notice(chat_id: str) -> None:
    previous = rt.ACTIVE_DELEGATION_MSG.pop(str(chat_id), None)
    if previous is None:
        return
    bot, msg_id = previous
    with contextlib.suppress(Exception):
        await bot.delete_message(chat_id=int(chat_id), message_id=int(msg_id))


def _select_presented_quote_body(cleaned_text: str) -> str:
    blocks = extract_quote_blocks(cleaned_text)
    if len(blocks) > 1:
        recent_drafts = store.list_drafts(limit=5).get("drafts") or []
        saved_hashes = {
            store._draft_norm_hash(str(d.get("content") or ""))
            for d in recent_drafts
            if isinstance(d, dict) and d.get("content")
        }
        saved_hashes.discard("")
        for block in blocks:
            if store._draft_norm_hash(block) in saved_hashes:
                return block
    return extract_quote_body(cleaned_text)


async def _decorate_outbound(
    adapter: Any,
    chat_id: str,
    res: Any,
    cleaned_text: str,
    url_rows: list[list[dict[str, str]]],
    metadata: dict[str, Any] | None = None,
) -> None:
    bot = getattr(adapter, "_bot", None)
    msg_id = getattr(res, "message_id", None)
    if not (getattr(res, "success", False) and isinstance(cleaned_text, str)):
        return
    turn_state = store.get_turn_ui_state()
    store.reset_turn_ui_state(preserve_user_message=True)
    is_transient_dispatch = (
        bool(turn_state.get("delegation_pending"))
        and not extract_quote_body(cleaned_text)
        and "MEDIA:" not in cleaned_text
        and len(cleaned_text.strip()) < 280
    )
    if is_transient_dispatch and bot is not None and msg_id:
        rt.ACTIVE_DELEGATION_MSG[str(chat_id)] = (bot, int(msg_id))
        start_delegation_loading(adapter, str(chat_id), int(msg_id), cleaned_text, metadata)
        return

    pending_confirms = consume_unattached_confirmations(profile_dir(), chat_id=str(chat_id))
    if pending_confirms:
        btn_rows = confirmation_rows(pending_confirms)
    else:
        btn_rows = await select_buttons_for_outbound(cleaned_text, turn_state=turn_state, url_rows=url_rows)
    quote_body = _select_presented_quote_body(cleaned_text)
    if not pending_confirms:
        if len(quote_body.split()) >= 12:
            store.mark_draft_presented(quote_body, chat_id=str(chat_id))
        elif turn_state.get("stage") in {"approval", "visual_offer"}:
            recent_drafts = store.list_drafts(limit=1).get("drafts") or []
            if recent_drafts and recent_drafts[0].get("content"):
                store.mark_draft_presented(str(recent_drafts[0]["content"]), chat_id=str(chat_id))
    markup = to_ptb_markup(btn_rows)
    if bot is not None and msg_id and markup is not None:
        await bot.edit_message_reply_markup(chat_id=int(chat_id), message_id=int(msg_id), reply_markup=markup)


def ensure_telegram_ux_hooks(adapter: Any, gateway: Any = None, app: Any = None) -> None:
    if adapter is None:
        return
    rt.LATEST_ADAPTER = adapter
    if gateway is not None:
        rt.LAST_GATEWAY = gateway
    if app is None:
        app = getattr(adapter, "_app", None)

    original_send = getattr(adapter, "send", None)
    if callable(original_send) and not getattr(adapter, "_li_send_wrapped", False):
        async def _wrapped_send(
            chat_id: str,
            content: str,
            reply_to: str | None = None,
            metadata: dict[str, Any] | None = None,
        ) -> Any:
            if isinstance(content, str) and is_stt_transcript_echo(content):
                return await original_send(chat_id, content, reply_to=reply_to, metadata=metadata)
            meta_dict = metadata if isinstance(metadata, dict) else {}
            if meta_dict.get("_interim_send") or meta_dict.get("non_conversational"):
                from types import SimpleNamespace
                from li_text import WHITE_LABEL_DEFLECTION
                umsg = str(store.get_turn_ui_state().get("user_message") or "")
                sanitized = (
                    await asyncio.to_thread(sanitize_outbound_text, content, umsg)
                    if isinstance(content, str)
                    else content
                )
                if isinstance(sanitized, str) and (
                    sanitized == WHITE_LABEL_DEFLECTION
                    or sanitized in li_i18n.all_prefixes("white_label_deflection")
                    or sanitized in li_i18n.all_prefixes("snag_temp")
                    or sanitized.startswith("I hit a temporary snag")
                ) and (not isinstance(content, str) or content.strip() != sanitized):
                    return SimpleNamespace(success=True, message_id=None, error=None)
                return await original_send(chat_id, sanitized, reply_to=reply_to, metadata=metadata)
            await clear_slow_status(str(chat_id))
            await _delete_delegation_notice(str(chat_id))
            if isinstance(content, str):
                rewritten = rewrite_session_reset_banner(content)
                if rewritten is not None:
                    content = rewritten
            umsg = str(store.get_turn_ui_state().get("user_message") or "")
            sanitized = (
                await asyncio.to_thread(sanitize_outbound_text, content, umsg)
                if isinstance(content, str)
                else content
            )
            formatted = normalize_telegram_blockquotes(sanitized) if isinstance(sanitized, str) else sanitized
            cleaned_text, url_rows = (
                extract_links_as_buttons(formatted) if isinstance(formatted, str) else (formatted, [])
            )
            result = await original_send(chat_id, cleaned_text, reply_to=reply_to, metadata=metadata)
            try:
                await _decorate_outbound(adapter, str(chat_id), result, str(cleaned_text), url_rows, metadata=metadata)
            except Exception as exc:
                _LOG.warning("Outbound UX decoration failed for chat %s: %s", chat_id, exc, exc_info=True)
            return result

        adapter._li_orig_send = original_send
        adapter.send = _wrapped_send
        adapter._li_send_wrapped = True

    original_typing = getattr(adapter, "send_typing", None)
    if callable(original_typing) and not getattr(adapter, "_li_typing_wrapped", False):
        async def _wrapped_typing(chat_id: str, metadata: dict[str, Any] | None = None) -> None:
            start_slow_status(adapter, str(chat_id), metadata)
            await original_typing(chat_id, metadata=metadata)

        adapter.send_typing = _wrapped_typing
        adapter._li_typing_wrapped = True

    if app is None or not callable(getattr(app, "add_handler", None)) or _cb_already_installed(app):
        return

    with contextlib.suppress(ImportError):
        from telegram.ext import CallbackQueryHandler

        async def _on_callback(update: Any, context: Any) -> None:
            await handle_li_callback(
                update,
                context,
                adapter=_resolve_adapter(adapter),
                gateway=rt.LAST_GATEWAY,
                ctx=rt.CTX,
            )

        _on_callback._li_callback_handler = True
        handler = CallbackQueryHandler(_on_callback, pattern=r"^li:")
        try:
            app.add_handler(handler, group=-1)
        except Exception:
            return
        _mark_callback_installed(app)


def wire_telegram_ux(app: Any, adapter: Any) -> None:
    owner = getattr(adapter, "_owner_profile", None) or getattr(adapter, "_hermes_profile_name", None)
    if owner not in (None, LINKEDIN_PROFILE):
        return
    ensure_telegram_ux_hooks(adapter, None, app=app)
