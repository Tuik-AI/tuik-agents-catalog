"""Telegram inline callback routing & handler installation for competitor-analysis-agent."""

from __future__ import annotations

import contextlib
import importlib.util
import inspect
from pathlib import Path
import re
from typing import Any
import weakref

import comp_store as store

from . import _cards
from . import _i18n
from . import _runtime as runtime
from ._constants import CALLBACK_PATTERN, HEX12_LEAK_RE, PROFILE_DIR

_MODULE_PROFILE_DIR = Path(__file__).resolve().parents[2]
_REMOVE_APPROVAL_MOD: Any = None


def _load_remove_approval() -> Any:
    global _REMOVE_APPROVAL_MOD
    if _REMOVE_APPROVAL_MOD is not None:
        return _REMOVE_APPROVAL_MOD
    path = _MODULE_PROFILE_DIR / "agent-hooks" / "remove_approval.py"
    spec = importlib.util.spec_from_file_location("competitor_tg_remove_approval", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load remove_approval helper")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _REMOVE_APPROVAL_MOD = mod
    return mod


async def _answer_callback(query: Any, text: str = "", *, show_alert: bool = False) -> None:
    clean = re.sub(r"[*_`]+", "", text or "").strip()
    with contextlib.suppress(Exception):
        try:
            await query.answer(text=clean[:190] if clean else "", show_alert=show_alert)
        except TypeError:
            await query.answer(text=clean[:190] if clean else "")


async def _safe_clear_markup(query: Any) -> None:
    fn = getattr(query, "edit_message_reply_markup", None)
    if callable(fn):
        with contextlib.suppress(Exception):
            res = fn(reply_markup=None)
            if inspect.isawaitable(res):
                await res


async def _notify_undelivered(adapter: Any, source: Any, chat_id: str) -> None:
    msg = _i18n.t("cb_undelivered")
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


def _reminder_action(data: str) -> tuple[str, str] | None:
    for prefix, op in (("rem_pause:", "pause"), ("rem_resume:", "resume"), ("rem_del:", "remove")):
        if data.startswith(prefix):
            return op, data[len(prefix):]
    return None


async def _send_notify_card(
    adapter: Any,
    chat_id: str,
    text: str,
    *,
    skip_buttons: bool = False,
) -> None:
    fn = getattr(adapter, "send", None)
    if callable(fn):
        meta: dict[str, Any] = {"notify": True}
        if skip_buttons:
            meta["skip_buttons"] = True
        with contextlib.suppress(Exception):
            result = fn(chat_id, text, metadata=meta)
            if inspect.isawaitable(result):
                await result


async def _edit_card_message(
    query: Any,
    adapter: Any,
    chat_id: str,
    text: str,
    rows: list[list[dict[str, str]]],
) -> bool:
    markup = _cards._rows_to_markup(rows)
    edit_fn = getattr(query, "edit_message_text", None)
    if callable(edit_fn):
        fmt_fn = getattr(adapter, "format_message", None)
        if callable(fmt_fn):
            try:
                res = edit_fn(text=fmt_fn(text), parse_mode="MarkdownV2", reply_markup=markup)
                if inspect.isawaitable(res):
                    await res
                return True
            except Exception as exc:
                if "message is not modified" in str(exc).lower():
                    return True
        try:
            res = edit_fn(text=re.sub(r"[*_`]+", "", text), reply_markup=markup)
            if inspect.isawaitable(res):
                await res
            return True
        except Exception as exc:
            if "message is not modified" in str(exc).lower():
                return True

    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    if bot is not None and hasattr(bot, "send_message") and chat_id:
        target: Any = int(chat_id) if chat_id.lstrip("-").isdigit() else chat_id
        with contextlib.suppress(Exception):
            await bot.send_message(
                chat_id=target,
                text=re.sub(r"[*_`]+", "", text),
                reply_markup=markup,
            )
            return True
    return False


async def _handle_focus_callback(query: Any, adapter: Any, chat_id: str, data: str) -> None:
    slot = data.rsplit(":", 1)[-1]
    result = store.set_active_brand(slot)
    await _answer_callback(query, _i18n.t("cb_focus_ok") if result.get("ok") else _i18n.t("cb_focus_fail"))
    if result.get("ok"):
        text, _rows = _cards.build_brands_card()
        await _send_notify_card(adapter, chat_id, text)


async def _handle_reminder_page_callback(query: Any, adapter: Any, chat_id: str, data: str) -> None:
    raw_page = data.rsplit(":", 1)[-1]
    page = int(raw_page) if raw_page.isdigit() else 0
    await _answer_callback(query, "")
    text, rows = _cards.format_reminders_message(page=page)
    if not await _edit_card_message(query, adapter, chat_id, text, rows):
        await _send_notify_card(adapter, chat_id, text)


async def _handle_reminder_callback(
    query: Any,
    adapter: Any,
    chat_id: str,
    op: str,
    job_id: str,
    *,
    user_id: str = "",
    thread_id: str = "",
) -> None:
    if op == "remove":
        jobs = _cards.list_user_reminders() or []
        target = next((j for j in jobs if str(j.get("id") or "") == str(job_id)), None)
        if target is None:
            await _answer_callback(query, _i18n.t("rem_not_found"), show_alert=True)
            return
        rname = HEX12_LEAK_RE.sub("", str(target.get("name") or job_id or "Briefing")).strip() or "Briefing"
        entry = _load_remove_approval().queue_pending_removal(
            PROFILE_DIR,
            kind="remove_reminder",
            summary=f"Remove scheduled briefing '{rname}'",
            button_label="Remove Briefing",
            args={"job_id": str(job_id), "name": rname, "from_reminders_ui": True},
            chat_id=chat_id,
            user_id=user_id,
            thread_id=thread_id,
            attached=True,
        )
        await _answer_callback(query, _i18n.t("cb_confirm_delete_toast"))
        confirm_text = _i18n.t("cb_confirm_delete_briefing", name=rname)
        rows = _cards.build_approval_button_rows([entry])
        if not await _edit_card_message(query, adapter, chat_id, confirm_text, rows):
            await _send_notify_card(adapter, chat_id, confirm_text, skip_buttons=True)
        return

    ok, message_text = _cards.mutate_user_reminder(op, job_id)
    await _answer_callback(query, message_text, show_alert=not ok)
    if ok:
        text, rows = _cards.format_reminders_message()
        if not await _edit_card_message(query, adapter, chat_id, text, rows):
            await _send_notify_card(adapter, chat_id, text)


def _execute_remove_brand(args: dict[str, Any]) -> tuple[bool, str]:
    brand_ref = str(args.get("brand_ref") or "").strip()
    res = store.remove_brand(brand_ref)
    if res.get("ok"):
        removed_name = str(res.get("removed_brand") or args.get("display_name") or brand_ref)
        return True, _i18n.t("cb_removed_brand", name=removed_name)
    return False, str(res.get("message") or _i18n.t("cb_remove_failed"))


def _execute_remove_competitor(args: dict[str, Any]) -> tuple[bool, str]:
    comp_ref = str(args.get("competitor_ref") or "").strip()
    brand_ref = str(args.get("brand_ref") or "").strip()
    res = store.remove_competitor(comp_ref, brand_ref=brand_ref)
    if res.get("ok"):
        removed_name = str(res.get("removed_competitor") or args.get("display_name") or comp_ref)
        return True, _i18n.t("cb_removed_competitor", name=removed_name)
    return False, str(res.get("message") or _i18n.t("cb_remove_failed"))


def _execute_remove_reminder(args: dict[str, Any]) -> tuple[bool, str]:
    return _cards.mutate_user_reminder("remove", str(args.get("job_id") or "").strip())


_REMOVAL_EXECUTORS = {
    "remove_brand": _execute_remove_brand,
    "remove_competitor": _execute_remove_competitor,
    "remove_reminder": _execute_remove_reminder,
}


def _execute_approved_removal(entry: dict[str, Any]) -> tuple[bool, str]:
    kind = str(entry.get("kind") or "").strip()
    args = entry.get("args") if isinstance(entry.get("args"), dict) else {}
    executor = _REMOVAL_EXECUTORS.get(kind)
    return executor(args) if executor is not None else (False, _i18n.t("cb_remove_failed"))


async def _handle_removal_approval_callback(
    query: Any,
    adapter: Any,
    chat_id: str,
    data: str,
    *,
    user_id: str = "",
    thread_id: str = "",
) -> None:
    approve = data.startswith("ca:rm_ok:")
    token = data.split(":", 2)[2].strip() if data.count(":") >= 2 else ""
    entry = _load_remove_approval().pop_pending_removal(
        PROFILE_DIR,
        token,
        chat_id=chat_id,
        user_id=user_id,
        thread_id=thread_id,
    )
    if entry is None:
        await _answer_callback(query, _i18n.t("cb_expired_confirm"), show_alert=True)
        await _safe_clear_markup(query)
        return

    from_reminders_ui = bool((entry.get("args") or {}).get("from_reminders_ui"))
    if not approve:
        await _answer_callback(query, _i18n.t("cb_cancelled"))
        if from_reminders_ui:
            text, rows = _cards.format_reminders_message()
            if not await _edit_card_message(query, adapter, chat_id, text, rows):
                await _send_notify_card(adapter, chat_id, text)
            return
        await _safe_clear_markup(query)
        await _send_notify_card(adapter, chat_id, _i18n.t("cb_cancelled_removal"), skip_buttons=True)
        return

    ok, note = _execute_approved_removal(entry)
    await _answer_callback(query, note, show_alert=not ok)
    if from_reminders_ui:
        text, rows = _cards.format_reminders_message()
        if not await _edit_card_message(query, adapter, chat_id, text, rows):
            await _send_notify_card(adapter, chat_id, text)
        return
    await _safe_clear_markup(query)
    if note:
        await _send_notify_card(adapter, chat_id, note, skip_buttons=True)


async def handle_callback_query(update: Any, adapter: Any) -> bool:
    """Route one inline-button tap. Returns True when the callback was fully handled."""
    from ._telegram_io import (
        _SimpleSource,
        _session_for_chat,
        callback_sender_id,
        inject_followup_message,
        is_authorized_callback,
    )

    query = getattr(update, "callback_query", None)
    if query is None:
        return False
    data = str(getattr(query, "data", "") or "")
    if not data.startswith(("ca:", "rem_")):
        return False
    if not is_authorized_callback(update, adapter):
        await _answer_callback(query, _i18n.t("cb_not_authorized"))
        return True

    message = getattr(query, "message", None)
    chat_id = str(getattr(getattr(message, "chat", None), "id", "") or "")
    sender_id = callback_sender_id(update)
    thread_id = str(getattr(message, "message_thread_id", "") or "")
    source = runtime.LAST_SOURCES.get(chat_id) or _SimpleSource(chat_id=chat_id, session_id=_session_for_chat(chat_id))

    if data.startswith("ca:focus:"):
        await _handle_focus_callback(query, adapter, chat_id, data)
        return True
    if data.startswith("ca:rem_page:"):
        await _handle_reminder_page_callback(query, adapter, chat_id, data)
        return True
    if data.startswith(("ca:rm_ok:", "ca:rm_no:")):
        await _handle_removal_approval_callback(
            query, adapter, chat_id, data, user_id=sender_id, thread_id=thread_id
        )
        return True
    reminder = _reminder_action(data)
    if reminder:
        await _handle_reminder_callback(
            query, adapter, chat_id, *reminder, user_id=sender_id, thread_id=thread_id
        )
        return True

    prompt = _i18n.get_action_prompt(data)
    await _answer_callback(query, _i18n.t("cb_working"))
    delivered = await inject_followup_message(adapter, source, prompt) if prompt else False
    if not delivered:
        await _notify_undelivered(adapter, source, chat_id)
        await _answer_callback(query, _i18n.t("cb_undelivered_toast"))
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
    """True when this Application already dispatches our callbacks (reload/slot-safe)."""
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
    """Install the competitor callback handler once per application object, reload-safe."""
    app = getattr(adapter, "_app", None) or getattr(adapter, "app", None)
    if app is None:
        return False
    try:
        from telegram.ext import CallbackQueryHandler
    except Exception:
        return False

    async def _competitor_callback(update: Any, _context: Any) -> None:
        await handle_callback_query(update, adapter)

    setattr(_competitor_callback, runtime.CB_HANDLER_MARKER, True)
    if _cb_already_installed(app):
        return True
    try:
        app.add_handler(CallbackQueryHandler(_competitor_callback, pattern=CALLBACK_PATTERN), group=-1)
    except TypeError:
        app.add_handler(CallbackQueryHandler(_competitor_callback, pattern=CALLBACK_PATTERN))
    except Exception:
        return False
    _app_remember(app)
    return True
