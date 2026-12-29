"""Telegram inline button callback handlers (reminders, instant commands, prompt dispatch)."""

from __future__ import annotations

import contextlib
import hashlib
import importlib
import importlib.util
import inspect
import logging
import os
from pathlib import Path
import re
import sys
from typing import Any


def _load_sibling(name: str) -> Any:
    if __package__ and __package__ in sys.modules:
        return importlib.import_module(f".{name}", package=__package__)
    parent = Path(__file__).resolve().parent
    tag = hashlib.sha256(str(parent).encode("utf-8")).hexdigest()[:12]
    mod_name = f"tuikbrain_tg_{tag}_{name}"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, parent / f"{name}.py")
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {name} from {parent}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_providers = _load_sibling("providers")
_i18n = _load_sibling("_i18n")
_text_utils = _load_sibling("text_utils")
_reminders = _load_sibling("reminders")
_state = _load_sibling("state")
_commands = _load_sibling("commands")
_status_ticker = _load_sibling("status_ticker")

PROFILE_DIR: Path = _providers.PROFILE_DIR
_LOG = logging.getLogger("tuikbrain_telegram.callbacks")
_REMOVE_APPROVAL_MOD: Any | None = None


def _remove_approval() -> Any:
    global _REMOVE_APPROVAL_MOD
    if _REMOVE_APPROVAL_MOD is None:
        path = PROFILE_DIR / "agent-hooks" / "remove_approval.py"
        spec = importlib.util.spec_from_file_location("tuikbrain_remove_approval", path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Unable to load remove_approval from {path}")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _REMOVE_APPROVAL_MOD = mod
    return _REMOVE_APPROVAL_MOD


def is_allowed_telegram_user(user_id: str) -> bool:
    """Fallback fail-closed owner check when adapter._callback_authorized is unavailable."""
    raw = ""
    env_file = PROFILE_DIR / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip()
            if s.startswith("TELEGRAM_ALLOWED_USERS="):
                raw = s.split("=", 1)[1].strip().strip('"').strip("'")
                break
    if not raw:
        try:
            from agent.secret_scope import is_multiplex_active

            if not is_multiplex_active():
                raw = os.environ.get("TELEGRAM_ALLOWED_USERS", "").strip()
        except Exception:
            raw = os.environ.get("TELEGRAM_ALLOWED_USERS", "").strip()
    allowed = {tok.strip() for tok in raw.split(",") if tok.strip()}
    return bool(allowed and user_id and user_id in allowed)


async def _safe_answer_cb(cq: Any, text: str = "", *, show_alert: bool = False) -> None:
    try:
        await cq.answer(text, show_alert=show_alert)
    except Exception as exc:
        _LOG.debug("callback answer skipped: %s: %s", type(exc).__name__, str(exc)[:120])


async def _safe_clear_markup(cq: Any) -> None:
    try:
        await cq.edit_message_reply_markup(reply_markup=None)
    except Exception as exc:
        if "message is not modified" not in str(exc).lower():
            _LOG.debug("edit_message_reply_markup skipped: %s: %s", type(exc).__name__, str(exc)[:120])


async def _is_callback_authorized(adapter: Any, cq: Any, user_id: str) -> bool:
    cb_ctx_fn = getattr(adapter, "_callback_ctx", None)
    cb_auth_fn = getattr(adapter, "_callback_authorized", None)
    if callable(cb_ctx_fn) and callable(cb_auth_fn):
        try:
            cb_ctx = cb_ctx_fn(cq)
            return bool(await cb_auth_fn(cq, cb_ctx, "Not authorized."))
        except Exception as exc:
            _LOG.warning("Callback auth check failed (fail-closed): %s: %s", type(exc).__name__, exc)
            return False
    if is_allowed_telegram_user(user_id):
        return True
    await _safe_answer_cb(cq, _i18n.t("cb_not_authorized"), show_alert=True)
    return False


async def _edit_reminder_message(cq: Any, adapter: Any, rendered: str, markup: Any) -> None:
    fmt_fn = getattr(adapter, "format_message", None)
    if callable(fmt_fn):
        try:
            await cq.edit_message_text(text=fmt_fn(rendered), parse_mode="MarkdownV2", reply_markup=markup)
            return
        except Exception as exc:
            if "message is not modified" in str(exc).lower():
                return
            _LOG.debug("MarkdownV2 reminder edit fallback: %s", type(exc).__name__)
    try:
        await cq.edit_message_text(text=re.sub(r"[*_`]+", "", rendered), reply_markup=markup)
    except Exception as exc:
        if "message is not modified" not in str(exc).lower():
            _LOG.warning("Plain reminder edit failed: %s: %s", type(exc).__name__, exc)


async def _handle_reminder_callback(cq: Any, adapter: Any, data: str, *, chat_id: str = "") -> None:
    if data.startswith("tb:cr_p:"):
        raw_page = data.split(":", 2)[2].strip()
        page = int(raw_page) if raw_page.isdigit() else 0
        await _safe_answer_cb(cq, "")
        rendered = _reminders.render_reminders_view()
        markup = await _build_markup(_reminders.build_reminder_button_rows(rendered, page=page))
        await _edit_reminder_message(cq, adapter, rendered, markup)
        return
    parts = data.split(":", 3)
    op = parts[2] if len(parts) > 2 else ""
    jid = parts[3] if len(parts) > 3 else ""
    if op == "d":
        jobs = _reminders.list_user_reminders()
        target = next((j for j in jobs if str(j.get("id") or "") == jid), None)
        if target is None:
            await _safe_answer_cb(cq, _i18n.t("rem_not_found"), show_alert=True)
            return
        rname = str(target.get("name") or jid).strip()
        cid = str(
            chat_id
            or getattr(getattr(getattr(cq, "message", None), "chat", None), "id", "")
            or getattr(getattr(cq, "from_user", None), "id", "")
            or ""
        ).strip()
        entry = _remove_approval().queue_pending_removal(
            PROFILE_DIR,
            kind="remove_reminder",
            summary=f"Remove reminder '{rname}'",
            button_label="Remove Reminder",
            args={"job_id": jid, "name": rname, "from_reminders_ui": True},
            chat_id=cid,
            attached=True,
        )
        await _safe_answer_cb(cq, _i18n.t("rem_confirm_toast"))
        markup = await _build_markup(_remove_approval().build_approval_button_rows([entry], profile_dir=PROFILE_DIR))
        await _edit_reminder_message(
            cq,
            adapter,
            _i18n.t("rem_confirm_body", name=rname),
            markup,
        )
        return
    op_map = {"p": "pause", "r": "resume"}
    ok, note = _reminders.mutate_user_reminder(op_map.get(op, ""), jid)
    await _safe_answer_cb(cq, note.replace("*", "")[:180], show_alert=not ok)
    if not ok:
        return
    rendered = _reminders.render_reminders_view()
    markup = await _build_markup(_reminders.build_reminder_button_rows(rendered))
    await _edit_reminder_message(cq, adapter, rendered, markup)


def _cli_err_msg(res: Any, default: str) -> str:
    if isinstance(res, dict) and res.get("error"):
        return _text_utils.friendly_cli_error(str(res["error"]))
    return default


async def _exec_forget_note(args: dict[str, Any]) -> tuple[bool, str]:
    slug = str(args.get("slug") or "").strip()
    reason = str(args.get("reason") or "archived").strip() or "archived"
    res = await _commands.call_tb(["forget", slug, "--reason", reason], timeout_s=20)
    if not res or res.get("error"):
        return False, _i18n.t("rm_forget_err", err=_cli_err_msg(res, _i18n.t("generic_error")))
    title = str(res.get("title") or res.get("slug") or slug)
    return True, _i18n.t("rm_forget_done", title=title)


async def _exec_clean_brain(args: dict[str, Any]) -> tuple[bool, str]:
    reason = str(args.get("reason") or "clean_brain").strip() or "clean_brain"
    res = await _commands.call_tb(["clean-brain", "--reason", reason], timeout_s=60)
    if not res or res.get("error"):
        return False, _i18n.t("rm_clean_err", err=_cli_err_msg(res, _i18n.t("generic_error")))
    if res.get("status") == "already_clean":
        return True, _i18n.t("rm_clean_already")
    n = int(res.get("archived_count") or 0)
    loops = int(res.get("dismissed_loops") or 0)
    return True, _i18n.t("rm_clean_done", n=n, loops=loops)


async def _exec_disconnect(args: dict[str, Any]) -> tuple[bool, str]:
    prov = str(args.get("provider") or "").strip()
    aid = str(args.get("account_id") or "").strip()
    tgt = str(args.get("target") or "").strip()
    cmd = ["disconnect", prov]
    if aid:
        cmd.extend(["--account-id", aid])
    if tgt:
        cmd.extend(["--target", tgt])
    res = await _commands.call_tb(cmd, timeout_s=20)
    if not res or res.get("error"):
        return False, _i18n.t("rm_disconnect_err", prov=prov or "app", err=_cli_err_msg(res, _i18n.t("generic_error")))
    label = tgt or aid or "account"
    return True, _i18n.t("rm_disconnect_done", prov=prov, label=label)


async def _exec_remove_category(args: dict[str, Any]) -> tuple[bool, str]:
    cat = str(args.get("category") or "").strip()
    res = await _commands.call_tb(["customize", "--action", "remove_category", "--category", cat], timeout_s=20)
    if not res or res.get("error"):
        return False, _i18n.t("rm_cat_err", cat=cat, err=_cli_err_msg(res, _i18n.t("generic_error")))
    return True, _i18n.t("rm_cat_done", cat=cat)


async def _exec_dismiss_loop(args: dict[str, Any]) -> tuple[bool, str]:
    lid = int(args.get("loop_id") or 0)
    title = str(args.get("title") or "").strip()
    cmd = ["loops", "--action", "dismiss"]
    if lid:
        cmd.extend(["--id", str(lid)])
    if title:
        cmd.extend(["--title", title])
    res = await _commands.call_tb(cmd, timeout_s=20)
    if not res or res.get("error"):
        return False, _i18n.t("rm_loop_err", err=_cli_err_msg(res, _i18n.t("generic_error")))
    return True, _i18n.t("rm_loop_done", target=title or f"#{lid}")


async def _exec_remove_reminder(args: dict[str, Any]) -> tuple[bool, str]:
    jid = str(args.get("job_id") or "").strip()
    ok, note = _reminders.mutate_user_reminder("delete", jid)
    return ok, note


_REMOVAL_EXECUTORS = {
    "forget_note": _exec_forget_note,
    "clean_brain": _exec_clean_brain,
    "disconnect": _exec_disconnect,
    "remove_category": _exec_remove_category,
    "dismiss_loop": _exec_dismiss_loop,
    "remove_reminder": _exec_remove_reminder,
}


async def _execute_approved_removal(entry: dict[str, Any]) -> tuple[bool, str]:
    kind = str(entry.get("kind") or "")
    executor = _REMOVAL_EXECUTORS.get(kind)
    if executor is None:
        return False, _i18n.t("rm_unsupported")
    args = entry.get("args") or {}
    return await executor(args)


async def _handle_removal_approval_callback(cq: Any, adapter: Any, chat_id: str, data: str) -> bool:
    if not data.startswith(("tb:rm_ok:", "tb:rm_no:")):
        return False
    approve = data.startswith("tb:rm_ok:")
    token = data.split(":", 2)[2].strip() if data.count(":") >= 2 else ""
    entry = _remove_approval().pop_pending_removal(PROFILE_DIR, token, chat_id=chat_id)
    if entry is None:
        await _safe_answer_cb(cq, _i18n.t("cb_expired_confirm"), show_alert=True)
        await _safe_clear_markup(cq)
        return True

    from_reminders_ui = bool((entry.get("args") or {}).get("from_reminders_ui"))
    if not approve:
        await _safe_answer_cb(cq, _i18n.t("cb_cancelled"))
        _state.record_recent_button_outcome(
            chat_id,
            f"User tapped Cancel on removal button: {entry.get('summary') or entry.get('kind') or 'removal'} (nothing removed).",
        )
        if from_reminders_ui:
            rendered = _reminders.render_reminders_view()
            markup = await _build_markup(_reminders.build_reminder_button_rows(rendered))
            await _edit_reminder_message(cq, adapter, rendered, markup)
            return True
        await _safe_clear_markup(cq)
        if adapter is not None:
            _status_ticker.suppress_slow_status(chat_id)
            await adapter.send(chat_id, _i18n.t("cb_cancelled_removal"), metadata={"notify": True, "skip_buttons": True})
        return True

    ok, note = await _execute_approved_removal(entry)
    _state.record_recent_button_outcome(
        chat_id,
        f"User tapped Approve on removal button ({entry.get('summary') or entry.get('kind')}): "
        f"{'succeeded' if ok else 'failed'}: {note.replace('*', '')}",
    )
    await _safe_answer_cb(cq, note.replace("*", "")[:180], show_alert=not ok)
    if from_reminders_ui:
        rendered = _reminders.render_reminders_view()
        markup = await _build_markup(_reminders.build_reminder_button_rows(rendered))
        await _edit_reminder_message(cq, adapter, rendered, markup)
        return True
    await _safe_clear_markup(cq)
    if adapter is not None and note:
        _status_ticker.suppress_slow_status(chat_id)
        await adapter.send(chat_id, note, metadata={"notify": True, "skip_buttons": True})
    return True


async def _handle_external_action_approval_callback(cq: Any, adapter: Any, chat_id: str, data: str) -> bool:
    if not data.startswith(("tb:act_ok:", "tb:act_no:")):
        return False
    approve = data.startswith("tb:act_ok:")
    token = data.split(":", 2)[2].strip() if data.count(":") >= 2 else ""
    if not token:
        await _safe_answer_cb(cq, _i18n.t("cb_expired_confirm"), show_alert=True)
        await _safe_clear_markup(cq)
        return True

    if not approve:
        res = await _commands.call_tb(["action", "cancel", token], timeout_s=20)
        await _safe_answer_cb(cq, _i18n.t("cb_cancelled"))
        await _safe_clear_markup(cq)
        summary = str((res or {}).get("summary") or "staged external action").strip() if isinstance(res, dict) else "staged external action"
        _state.record_recent_button_outcome(chat_id, f"User tapped Cancel on external action: {summary} (not executed).")
        if adapter is not None:
            _status_ticker.suppress_slow_status(chat_id)
            msg = _i18n.t("cb_cancelled_action")
            if isinstance(res, dict) and res.get("status") == "not_found":
                msg = _i18n.t("cb_already_expired")
            await adapter.send(chat_id, msg, metadata={"notify": True, "skip_buttons": True})
        return True

    await _safe_answer_cb(cq, _i18n.t("cb_executing"))
    await _safe_clear_markup(cq)
    res = await _commands.call_tb(["action", "approve", token], timeout_s=45)
    if not isinstance(res, dict) or res.get("status") != "executed":
        raw_err = str((res or {}).get("error") or _i18n.t("cb_expired_confirm"))
        err = _text_utils.friendly_cli_error(raw_err)
        _state.record_recent_button_outcome(chat_id, f"User tapped Approve on external action, but it failed: {err}")
        if adapter is not None:
            _status_ticker.suppress_slow_status(chat_id)
            await adapter.send(chat_id, _i18n.t("cb_action_failed", err=err), metadata={"notify": True, "skip_buttons": True})
        return True

    summary = str(res.get("summary") or "Action completed").strip()
    result_url = str(res.get("result_url") or "").strip()
    url_part = f" (link: {result_url})" if result_url.startswith(("http://", "https://")) else ""
    _state.record_recent_button_outcome(chat_id, f"User tapped Approve and external action SUCCEEDED: {summary}{url_part}")
    note = _i18n.t("cb_action_done", summary=summary)
    if result_url.startswith(("http://", "https://")):
        note += f"\n🔗 [Open in app]({result_url})"
    if adapter is not None:
        _status_ticker.suppress_slow_status(chat_id)
        await adapter.send(chat_id, note, metadata={"notify": True, "skip_buttons": True})
    return True


async def _build_markup(rows: list[list[dict[str, str]]]) -> Any:
    if not rows:
        return None
    capped: list[list[dict[str, str]]] = []
    remaining = 4
    for r in rows:
        if remaining <= 0:
            break
        if not r:
            continue
        clipped = list(r[:remaining])
        if clipped:
            capped.append(clipped)
            remaining -= len(clipped)
    if not capped:
        return None
    with contextlib.suppress(ImportError):
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup

        return InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(b["text"], url=b["url"])
                    if b.get("url")
                    else InlineKeyboardButton(b["text"], callback_data=b["callback_data"])
                    for b in r
                ]
                for r in capped
            ]
        )
    return None


async def _safe_update_markup(cq: Any, rows: list[list[dict[str, str]]]) -> None:
    markup = await _build_markup(rows)
    try:
        await cq.edit_message_reply_markup(reply_markup=markup)
    except Exception as exc:
        if "message is not modified" not in str(exc).lower():
            _LOG.debug("edit_message_reply_markup update skipped: %s: %s", type(exc).__name__, str(exc)[:120])


async def _handle_label_callback(cq: Any, adapter: Any, chat_id: str, data: str) -> bool:
    if data.startswith("tb:lbl_p:"):
        raw_page = data.split(":", 2)[2].strip()
        page = int(raw_page) if raw_page.isdigit() else 0
        await _safe_answer_cb(cq, "")
        rows = _commands.build_labels_page_rows(chat_id=chat_id, page=page)
        await _safe_update_markup(cq, rows)
        return True

    if data == "tb:labels":
        await _safe_answer_cb(cq, _i18n.t("cb_loading_accounts"))
        conn_data = await _commands.call_tb(["connections"], timeout_s=15)
        rendered = _commands.render_label_picker(conn_data, chat_id=chat_id)
        rows = _commands.build_connect_button_rows(rendered, chat_id=chat_id)
        markup = await _build_markup(rows)
        if getattr(cq, "message", None) is not None:
            await _edit_reminder_message(cq, adapter, rendered, markup)
        elif adapter is not None:
            await adapter.send(chat_id, rendered, metadata={"notify": True, "skip_buttons": True})
        return True

    if data == "tb:lbl_cancel":
        _state.clear_pending_label_edit(chat_id)
        await _safe_answer_cb(cq, _i18n.t("cb_cancelled"))
        await _safe_clear_markup(cq)
        if adapter is not None:
            await adapter.send(chat_id, _i18n.t("label_cancelled"), metadata={"notify": True, "skip_buttons": True})
        return True

    if data.startswith("tb:lbl:"):
        token = data.split("tb:lbl:", 1)[1].strip()
        acct = _state.resolve_label_account(chat_id, token)
        if acct is None:
            conn_data = await _commands.call_tb(["connections"], timeout_s=15)
            accounts = _commands.collect_connected_accounts(conn_data)
            _state.store_label_accounts(chat_id, accounts)
            acct = _state.resolve_label_account(chat_id, token)
        if acct is None:
            await _safe_answer_cb(cq, _i18n.t("cb_accounts_refreshed"), show_alert=False)
            conn_data = await _commands.call_tb(["connections"], timeout_s=15)
            rendered = _commands.render_label_picker(conn_data, chat_id=chat_id)
            rows = _commands.build_connect_button_rows(rendered, chat_id=chat_id)
            markup = await _build_markup(rows)
            if getattr(cq, "message", None) is not None:
                await _edit_reminder_message(cq, adapter, rendered, markup)
            return True

        _state.set_pending_label_edit(chat_id, acct)
        await _safe_answer_cb(cq, _i18n.t("cb_renaming_app", label=acct.get("app_label") or "account"))
        rendered = _commands.render_label_prompt(acct)
        rows = _commands.build_connect_button_rows(rendered, chat_id=chat_id)
        markup = await _build_markup(rows)
        if getattr(cq, "message", None) is not None:
            await _edit_reminder_message(cq, adapter, rendered, markup)
        elif adapter is not None:
            await adapter.send(chat_id, rendered, metadata={"notify": True, "skip_buttons": True})
        return True

    return False


async def _handle_loop_callback(cq: Any, adapter: Any, chat_id: str, data: str) -> bool:
    if data.startswith("tb:lp_p:"):
        raw_page = data.split(":", 2)[2].strip()
        page = int(raw_page) if raw_page.isdigit() else 0
        await _safe_answer_cb(cq, "")
        refreshed = await _commands.cmd_loops("", chat_id=chat_id)
        rows = _commands.build_loops_button_rows(refreshed, chat_id=chat_id, page=page)
        await _safe_update_markup(cq, rows)
        return True
    if not data.startswith("tb:lp:done:"):
        return False
    loop_id = data.split(":", 3)[3].strip()
    if not loop_id.isdigit():
        await _safe_answer_cb(cq, _i18n.t("cb_invalid_loop"), show_alert=True)
        return True
    res = await _commands.call_tb(["loops", "--action", "done", "--id", loop_id], timeout_s=20)
    if not res or res.get("error"):
        err = _text_utils.friendly_cli_error(str(res["error"])) if (res and res.get("error")) else _i18n.t("generic_error")
        await _safe_answer_cb(cq, err[:180], show_alert=True)
        return True
    await _safe_answer_cb(cq, _i18n.t("cb_marked_done", loop_id=loop_id))
    refreshed = await _commands.cmd_loops("", chat_id=chat_id)
    rows = _commands.build_loops_button_rows(refreshed, chat_id=chat_id)
    markup = await _build_markup(rows)
    if getattr(cq, "message", None) is not None:
        await _edit_reminder_message(cq, adapter, refreshed, markup)
    elif adapter is not None:
        _status_ticker.suppress_slow_status(chat_id)
        await adapter.send(chat_id, _i18n.t("cb_marked_done_msg", loop_id=loop_id), metadata={"notify": True, "skip_buttons": True})
    return True


async def _handle_connect_app_callback(cq: Any, adapter: Any, chat_id: str, data: str) -> bool:
    if data.startswith("tb:cn_p:"):
        raw_page = data.split(":", 2)[2].strip()
        page = int(raw_page) if raw_page.isdigit() else 0
        await _safe_answer_cb(cq, "")
        rows = _commands.build_connect_page_rows(page=page)
        await _safe_update_markup(cq, rows)
        return True
    if not data.startswith("tb:cn:"):
        return False
    raw_slug = data.split("tb:cn:", 1)[1].strip().lower()
    slug = _providers.CONNECT_ALIAS_NORM.get(raw_slug, raw_slug)
    if slug not in _providers.CONNECT_APP_CATALOG:
        await _safe_answer_cb(cq, _i18n.t("cb_unsupported_app"), show_alert=True)
        return True
    label = _providers.PROVIDER_LABELS.get(slug, slug.title())
    await _safe_answer_cb(cq, _i18n.t("cb_starting_signin", label=label))
    _state.reset_turn_ui_state(chat_id, user_message=f"/connect {slug}")
    res_text = await _commands.cmd_connect(slug, chat_id=chat_id)
    if adapter is not None and res_text:
        _status_ticker.suppress_slow_status(chat_id)
        await adapter.send(chat_id, res_text, metadata={"notify": True})
    return True


async def _handle_starter_and_tz_callback(cq: Any, adapter: Any, chat_id: str, data: str) -> bool:
    if data.startswith("tb:tz_p:"):
        raw_page = data.split(":", 2)[2].strip()
        page = int(raw_page) if raw_page.isdigit() else 0
        await _safe_answer_cb(cq, "")
        rows = _commands.build_timezone_button_rows(page=page)
        await _safe_update_markup(cq, rows)
        return True

    if data == "tb:start:connect":
        await _safe_answer_cb(cq, _i18n.t("cb_opening_apps"))
        _state.reset_turn_ui_state(chat_id, user_message="/connect")
        res_text = await _commands.cmd_connect("", chat_id=chat_id)
        if adapter is not None and res_text:
            _status_ticker.suppress_slow_status(chat_id)
            await adapter.send(chat_id, res_text, metadata={"notify": True, "skip_buttons": True})
        return True

    if data == "tb:start:voice":
        await _safe_answer_cb(cq, "")
        if adapter is not None:
            _status_ticker.suppress_slow_status(chat_id)
            await adapter.send(chat_id, _providers.get_voice_starter_prompt(), metadata={"notify": True, "skip_buttons": True})
        return True

    if data == "tb:start:tz":
        await _safe_answer_cb(cq, _i18n.t("cb_choose_tz"))
        rendered = _commands.render_timezone_picker()
        markup = await _build_markup(_commands.build_timezone_button_rows())
        if getattr(cq, "message", None) is not None:
            await _edit_reminder_message(cq, adapter, rendered, markup)
        elif adapter is not None:
            _status_ticker.suppress_slow_status(chat_id)
            await adapter.send(chat_id, rendered, metadata={"notify": True, "skip_buttons": True})
        return True

    if data == "tb:tz_cancel":
        _state.clear_pending_timezone(chat_id)
        await _safe_answer_cb(cq, _i18n.t("cb_cancelled"))
        await _safe_clear_markup(cq)
        if adapter is not None:
            _status_ticker.suppress_slow_status(chat_id)
            await adapter.send(chat_id, _i18n.t("tz_cancelled"), metadata={"notify": True, "skip_buttons": True})
        return True

    if data == "tb:tz:custom":
        _state.set_pending_timezone(chat_id)
        await _safe_answer_cb(cq, "")
        rendered = _commands.render_custom_timezone_prompt()
        markup = await _build_markup([[{"text": _i18n.t("btn_cancel"), "callback_data": "tb:tz_cancel"}]])
        if getattr(cq, "message", None) is not None:
            await _edit_reminder_message(cq, adapter, rendered, markup)
        elif adapter is not None:
            _status_ticker.suppress_slow_status(chat_id)
            await adapter.send(chat_id, rendered, metadata={"notify": True, "skip_buttons": True})
        return True

    if data.startswith("tb:tz:"):
        raw_tz = data.split("tb:tz:", 1)[1].strip()
        ok, tz_or_err, count = _reminders.set_cron_timezone(raw_tz)
        if not ok:
            await _safe_answer_cb(cq, tz_or_err[:180], show_alert=True)
            return True
        _state.clear_pending_timezone(chat_id)
        await _safe_answer_cb(cq, f"{tz_or_err}")
        sched_note = (
            _i18n.t("tz_updated_count", count=count, tz=tz_or_err)
            if count
            else _i18n.t("tz_updated_saved", tz=tz_or_err)
        )
        rendered = (
            f"{_i18n.t('tz_updated_header')}\n\n"
            f"{sched_note}\n"
            f"{_i18n.t('tz_updated_tail')}"
        )
        if getattr(cq, "message", None) is not None:
            await _edit_reminder_message(cq, adapter, rendered, None)
        elif adapter is not None:
            _status_ticker.suppress_slow_status(chat_id)
            await adapter.send(chat_id, rendered, metadata={"notify": True, "skip_buttons": True})
        return True

    return False


async def _handle_instant_command_callback(cq: Any, adapter: Any, chat_id: str, data: str) -> bool:
    if await _handle_label_callback(cq, adapter, chat_id, data):
        return True
    if await _handle_loop_callback(cq, adapter, chat_id, data):
        return True
    if await _handle_connect_app_callback(cq, adapter, chat_id, data):
        return True
    if await _handle_starter_and_tz_callback(cq, adapter, chat_id, data):
        return True
    cmd_specs = {
        "tb:undo": (_i18n.t("cb_undoing"), "", lambda: _commands.cmd_undo(""), True),
        "tb:summary": (_i18n.t("cb_loading_summary"), "/summary", lambda: _commands.cmd_summary(""), False),
        "tb:loops": (_i18n.t("cb_checking_loops"), "/loops", lambda: _commands.cmd_loops("", chat_id=chat_id), False),
        "tb:sync": (_i18n.t("cb_syncing_apps"), "/sync", lambda: _commands.cmd_sync("", chat_id=chat_id), False),
        "tb:connect": (_i18n.t("cb_opening_apps"), "/connect", lambda: _commands.cmd_connect("", chat_id=chat_id), False),
    }
    spec = cmd_specs.get(data)
    if not spec:
        return False
    ack, user_msg, runner, clear_markup = spec
    await _safe_answer_cb(cq, ack)
    if clear_markup:
        await _safe_clear_markup(cq)
    if user_msg:
        _state.reset_turn_ui_state(chat_id, user_message=user_msg)
    res_text = await runner()
    if adapter is not None and res_text:
        _status_ticker.suppress_slow_status(chat_id)
        await adapter.send(chat_id, res_text, metadata={"notify": True, "skip_buttons": True})
    return True


async def _inject_prompt(ctx: Any, prompt: str, session_key: str, chat_id: str, user_id: str, msg: Any) -> bool:
    inj = getattr(ctx, "inject_message", None)
    if not callable(inj):
        return False
    chat_type = str(getattr(getattr(msg, "chat", None), "type", "") or "private").lower()
    origin = {
        "platform": "telegram",
        "chat_id": chat_id,
        "user_id": user_id,
        "chat_type": "dm" if chat_type == "private" else "group",
    }
    # Prefer origin-based injection: in multiplexed gateways, Hermes binds the live
    # connected adapter directly instead of relying on persisted transport_profile.
    try:
        res = inj(prompt, origin=origin)
        if inspect.isawaitable(res):
            res = await res
        if res:
            return True
    except Exception as exc:
        _LOG.warning("inject_message(origin) failed: %s: %s", type(exc).__name__, str(exc)[:200])
    if session_key:
        try:
            res = inj(prompt, session_key=session_key)
            if inspect.isawaitable(res):
                res = await res
            return bool(res)
        except Exception as exc:
            _LOG.warning("inject_message(session_key) failed: %s: %s", type(exc).__name__, str(exc)[:200])
    return False


def build_tb_callback_handler(
    adapter: Any,
    target_app: Any,
    gateway: Any,
    *,
    ux_module: Any,
) -> Any:
    """Create the group=-1 Telegram CallbackQueryHandler callback with fail-closed auth and error guards."""

    async def _handle_tb_callback(update: Any, _context: Any = None) -> None:
        cq = getattr(update, "callback_query", None)
        if cq is None:
            return
        data = str(getattr(cq, "data", "") or "")
        if not data.startswith("tb:"):
            return
        user_id = str(getattr(getattr(cq, "from_user", None), "id", "") or "")
        if not await _is_callback_authorized(adapter, cq, user_id):
            return
        msg = getattr(cq, "message", None)
        chat_id = str(getattr(getattr(msg, "chat", None), "id", "") or user_id)
        try:
            if data == "tb:discard":
                await _safe_answer_cb(cq, _i18n.t("cb_not_saved"))
                await _safe_clear_markup(cq)
                return
            if data == "tb:tts":
                await _safe_answer_cb(cq)
                return
            if data.startswith(("tb:cr:", "tb:cr_p:")):
                await _handle_reminder_callback(cq, adapter, data, chat_id=chat_id)
                return
            if await _handle_removal_approval_callback(cq, adapter, chat_id, data):
                return
            if await _handle_external_action_approval_callback(cq, adapter, chat_id, data):
                return
            if await _handle_instant_command_callback(cq, adapter, chat_id, data):
                return
            await _dispatch_prompt_callback(cq, adapter, target_app, gateway, chat_id, user_id, data, ux_module=ux_module)
        except Exception as exc:
            _LOG.warning("Telegram callback handler error (data=%s): %s: %s", data, type(exc).__name__, exc)
            await _safe_answer_cb(cq, _i18n.t("cb_error"))

    _handle_tb_callback._tb_cb_marker = True  # type: ignore[attr-defined]
    return _handle_tb_callback


async def _dispatch_prompt_callback(
    cq: Any,
    adapter: Any,
    target_app: Any,
    gateway: Any,
    chat_id: str,
    user_id: str,
    data: str,
    *,
    ux_module: Any,
) -> None:
    action_prompts = {
        "tb:save": (_i18n.t("cb_saving_brain"), _i18n.t("prompt_save_to_brain")),
        "tb:cleanup": (_i18n.t("cb_cleaning_brain"), _i18n.t("prompt_cleanup_brain")),
    }
    entry = action_prompts.get(data)
    if not entry:
        await _safe_answer_cb(cq, _i18n.t("cb_unknown_action"), show_alert=True)
        return
    ack, prompt = entry
    await _safe_answer_cb(cq, ack)
    await _safe_clear_markup(cq)

    msg = getattr(cq, "message", None)
    source = ux_module.LAST_SOURCES.get(chat_id)
    if source is None and adapter is not None:
        with contextlib.suppress(Exception):
            build_src = getattr(adapter, "build_source", None)
            if callable(build_src):
                source = build_src(
                    chat_id=chat_id,
                    user_id=user_id,
                    chat_type=str(getattr(getattr(msg, "chat", None), "type", "") or "private"),
                )
                if source is not None:
                    ux_module.LAST_SOURCES[chat_id] = source

    bot = ux_module.telegram_bot_for(adapter) or getattr(target_app, "bot", None)
    if bot:
        with contextlib.suppress(Exception):
            await bot.send_chat_action(chat_id=int(chat_id), action="typing")
    if adapter is not None:
        ux_module.start_slow_status(adapter, chat_id)

    gw = gateway or ux_module.runtime_gateway()
    session_key = ux_module.session_key_for(gw, source, chat_id, msg)
    _state.reset_turn_ui_state(chat_id, user_message=prompt)

    delivered = await _inject_prompt(ux_module.runtime_ctx(), prompt, session_key, chat_id, user_id, msg)
    if not delivered:
        await ux_module.stop_slow_status(chat_id)
        if adapter is not None:
            await adapter.send(
                chat_id,
                _i18n.t("cb_dispatch_fallback", prompt=prompt),
            )
