"""Native PTB group=-1 callback handler for seo-telegram inline buttons."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import os
from pathlib import Path
import re
from typing import Any
import weakref

from . import _cards
from . import _db
from . import _runtime as runtime
from ._constants import ACTION_PROMPTS, CALLBACK_PATTERN, PROFILE_DIR, SEO_PROFILE
from ._text import markdown_to_telegram_html

_ALLOWLIST_SPLIT_RE = re.compile(r"[,;\s]+")


def _read_env_value(key: str) -> str:
    env_file = PROFILE_DIR / ".env"
    if env_file.is_file():
        with contextlib.suppress(OSError):
            for raw in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() == key:
                    return v.strip().strip("'\"")
    return os.environ.get(key, "").strip()


def allowed_user_ids(adapter: Any = None) -> set[str]:
    raw: Any = None
    if adapter is not None:
        for attr in ("allowed_users", "_allowed_users", "allowed_user_ids"):
            val = getattr(adapter, attr, None)
            if val:
                raw = val
                break
    if raw is None:
        raw = _read_env_value("TELEGRAM_ALLOWED_USERS")
    if isinstance(raw, str):
        parts = raw.split(",")
    elif isinstance(raw, (list, tuple, set)):
        parts = [str(x) for x in raw]
    else:
        parts = []
    return {piece.strip() for part in parts for piece in _ALLOWLIST_SPLIT_RE.split(str(part)) if piece.strip()}


def extract_user_id(update: Any) -> str:
    eff = getattr(update, "effective_user", None)
    if eff is not None and getattr(eff, "id", None) is not None:
        return str(eff.id)
    query = getattr(update, "callback_query", None)
    if query is not None:
        u = getattr(query, "from_user", None)
        if u is not None and getattr(u, "id", None) is not None:
            return str(u.id)
    msg = getattr(update, "effective_message", None) or getattr(update, "message", None)
    if msg is not None:
        u = getattr(msg, "from_user", None)
        if u is not None and getattr(u, "id", None) is not None:
            return str(u.id)
    return ""


def is_authorized_update(update: Any, adapter: Any = None) -> bool:
    """Fail closed: reject any update whose sender is not in the allowlist."""
    uid = extract_user_id(update)
    if not uid:
        return False
    allowed = allowed_user_ids(adapter)
    return bool(allowed and uid in allowed)


def extract_chat_id(update: Any) -> str:
    chat = getattr(update, "effective_chat", None)
    if chat is not None and getattr(chat, "id", None) is not None:
        return str(chat.id)
    query = getattr(update, "callback_query", None)
    msg = getattr(query, "message", None) if query is not None else getattr(update, "effective_message", None)
    c = getattr(msg, "chat", None) if msg is not None else None
    return str(getattr(c, "id", "") or "")


async def answer_callback(query: Any, text: str = "", *, show_alert: bool = False) -> None:
    clean = re.sub(r"[*_`]+", "", text or "").strip()
    with contextlib.suppress(Exception):
        try:
            res = query.answer(text=clean[:190] if clean else "", show_alert=show_alert)
        except TypeError:
            res = query.answer(text=clean[:190] if clean else "")
        if inspect.isawaitable(res):
            await res


async def edit_card_message(
    query: Any,
    text: str,
    rows: list[list[dict[str, str]]],
) -> bool:
    markup = _cards.rows_to_markup(rows)
    edit_fn = getattr(query, "edit_message_text", None)
    if not callable(edit_fn):
        return False
    html_text = markdown_to_telegram_html(text)
    try:
        res = edit_fn(text=html_text, parse_mode="HTML", reply_markup=markup)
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
    return False


def extract_chat_type(update: Any) -> str:
    chat = getattr(update, "effective_chat", None)
    if chat is None:
        query = getattr(update, "callback_query", None)
        msg = getattr(query, "message", None) if query is not None else getattr(update, "effective_message", None)
        chat = getattr(msg, "chat", None) if msg is not None else None
    raw = str(getattr(chat, "type", "") or "private").strip().lower()
    return "dm" if raw in {"private", "dm"} else "group"


def extract_thread_id(update: Any) -> str:
    query = getattr(update, "callback_query", None)
    msg = (
        (getattr(query, "message", None) if query is not None else None)
        or getattr(update, "effective_message", None)
        or getattr(update, "message", None)
    )
    tid = getattr(msg, "message_thread_id", None) if msg is not None else None
    return str(tid).strip() if tid is not None and str(tid).strip() else ""


def _load_treg_client() -> Any:
    try:
        import seo_treg_client

        return seo_treg_client
    except Exception:
        return None


def _ensure_project_end_user_id(proj: dict[str, Any]) -> str:
    uid = str(proj.get("treg_end_user_id") or "").strip()
    if uid:
        return uid
    slug = str(proj.get("slug") or proj.get("id") or "site").strip()
    uid = f"tuik-seo-{slug}"
    with contextlib.suppress(Exception):
        import seo_store

        seo_store.get_store().update_project_fields(int(proj["id"]), treg_end_user_id=uid)
    return uid


async def _handle_connect_google_tap(
    query: Any,
    chat_id: str,
    *,
    check_status_only: bool = False,
    db_path: Path | str | None = None,
) -> None:
    """Handle 1-tap Google Search Console & Analytics OAuth directly with real URL buttons."""
    proj = _db.get_active_project(chat_id, db_path=db_path)
    if not proj:
        await answer_callback(query, "Add your website first.")
        text = (
            "🔗 **Connect Your Free Google Search & Traffic Data**\n\n"
            "Send your website link first (for example `mysite.com`), and once your site is saved "
            "I'll generate your 1-tap Google sign-in buttons right here."
        )
        await edit_card_message(query, text, [[{"text": "➕ Add My Website", "callback_data": "seo:add_site"}]])
        return

    treg = _load_treg_client()
    if treg is None:
        await answer_callback(query, "Google connector is temporarily unavailable.", show_alert=True)
        return

    end_user_id = _ensure_project_end_user_id(proj)
    site_name = str(proj.get("name") or proj.get("domain") or "your site").strip()

    if check_status_only:
        await answer_callback(query, "Checking Google connection...")
        status = await asyncio.to_thread(treg.check_managed_auth_status, end_user_id)
        gsc_ok = bool(status.get("gsc_connected"))
        ga4_ok = bool(status.get("ga4_connected"))
        if gsc_ok or ga4_ok:
            gsc_badge = "✅ Connected" if gsc_ok else "Not connected yet"
            ga4_badge = "✅ Connected" if ga4_ok else "Not connected yet"
            text = (
                f"✅ **Google Data Connected for {site_name}**\n\n"
                f"• **Google Search Console:** {gsc_badge}\n"
                f"• **Google Analytics (GA4):** {ga4_badge}\n\n"
                "Tap below to pull your real clicks, top Google searches, and quick headline wins."
            )
            rows = [
                [{"text": "📊 Pull My Google Report", "callback_data": "seo:pull_google"}],
                [{"text": "🔄 Reconnect / Add Service", "callback_data": "seo:connect_google"}],
            ]
            await edit_card_message(query, text, rows)
            return

    if not check_status_only:
        await answer_callback(query, "Creating your 1-tap Google link...")
    conn = await asyncio.to_thread(
        treg.create_managed_auth_connect_url,
        end_user_id,
        ["google-search-console", "google-analytics"],
    )
    links = conn.get("links") if isinstance(conn, dict) else {}
    gsc_url = str(((links or {}).get("google-search-console") or {}).get("consent_url") or "").strip()
    ga4_url = str(((links or {}).get("google-analytics") or {}).get("consent_url") or "").strip()

    if not gsc_url and not ga4_url:
        errs = conn.get("errors") if isinstance(conn, dict) else {}
        err_msg = str(conn.get("message") or "").strip() if isinstance(conn, dict) else ""
        if not err_msg and isinstance(errs, dict) and errs:
            err_msg = str(next(iter(errs.values())) or "").strip()
        text = (
            f"⚠️ **Couldn't create your Google link for {site_name} right now**\n\n"
            f"{err_msg or 'Please make sure your Treg key is active in /keys and try again.'}"
        )
        rows = [[{"text": "🔄 Try Again", "callback_data": "seo:connect_google"}]]
        await edit_card_message(query, text, rows)
        return

    status_note = (
        "Not connected yet. Tap a button below to sign in with Google:\n\n"
        if check_status_only
        else ""
    )
    text = (
        f"🔗 **Connect Google for {site_name}** (100% free, read-only)\n\n"
        f"{status_note}"
        "1. Tap a button below and pick the Google account that owns your website.\n"
        "2. Approve read-only access (no copy-paste needed).\n"
        "3. Come back here and tap **Check Connection** to pull your real clicks and traffic."
    )
    rows: list[list[dict[str, str]]] = []
    if gsc_url:
        rows.append([{"text": "🔗 Connect Google Search Console", "url": gsc_url}])
    if ga4_url:
        rows.append([{"text": "📊 Connect Google Analytics", "url": ga4_url}])
    rows.append([{"text": "✅ I Connected, Check Status", "callback_data": "seo:connect_google_status"}])
    await edit_card_message(query, text, rows)


async def inject_followup_message(
    adapter: Any,
    chat_id: str,
    prompt: str,
    *,
    user_id: str = "",
    chat_type: str = "dm",
    thread_id: str = "",
) -> bool:
    """Inject a follow-up prompt into Hermes for this chat (via ctx or adapter)."""
    cid = str(chat_id or "").strip()
    if not cid or not prompt:
        return False
    last_src = runtime.LAST_SOURCES.get(cid)
    uid = str(user_id or getattr(last_src, "user_id", "") or "").strip()
    ctype_raw = str(chat_type or getattr(last_src, "chat_type", "") or "dm").strip().lower()
    ctype = "dm" if ctype_raw in {"private", "dm", ""} else "group"
    tid = str(thread_id or getattr(last_src, "thread_id", "") or "").strip()
    if not uid and ctype == "dm":
        uid = cid
    skey = runtime.LAST_SESSION_KEYS.get(cid) or f"agent:{SEO_PROFILE}:telegram:{ctype}:{cid}"

    ctx_inject = getattr(runtime.CTX, "inject_message", None) if runtime.CTX is not None else None
    if callable(ctx_inject):
        origin: dict[str, Any] = {
            "platform": "telegram",
            "chat_id": cid,
            "chat_type": ctype,
            "profile": SEO_PROFILE,
        }
        if uid:
            origin["user_id"] = uid
        if tid:
            origin["thread_id"] = tid
        for kwargs in (
            {"role": "user", "origin": origin},
            {"role": "user", "session_key": skey},
        ):
            with contextlib.suppress(Exception):
                res = ctx_inject(prompt, **kwargs)
                if inspect.isawaitable(res):
                    res = await res
                if res:
                    return True

    fn = getattr(adapter, "inject_message", None) if adapter is not None else None
    if callable(fn):
        for kwargs in (
            {"chat_id": cid, "text": prompt, "session_key": skey},
            {"chat_id": cid, "text": prompt},
            {"chat_id": cid, "message": prompt},
        ):
            try:
                res = fn(**kwargs)
            except TypeError:
                continue
            except Exception:
                return False
            if inspect.isawaitable(res):
                try:
                    res = await res
                except Exception:
                    return False
            return res is not False
    return False


def _reminder_action(data: str) -> tuple[str, str] | None:
    for prefix, op in (("rem_pause:", "pause"), ("rem_resume:", "resume"), ("rem_del:", "remove")):
        if data.startswith(prefix):
            return op, data[len(prefix) :].strip()
    return None


async def handle_callback_query(
    update: Any,
    adapter: Any = None,
    *,
    db_path: Path | str | None = None,
    cron_file: Path | str | None = None,
) -> bool:
    """Route one inline-button tap. Returns True when handled."""
    query = getattr(update, "callback_query", None)
    if query is None:
        return False
    data = str(getattr(query, "data", "") or "").strip()
    if not data.startswith(("seo:", "rem_pause:", "rem_resume:", "rem_del:")):
        return False
    if not is_authorized_update(update, adapter):
        await answer_callback(query, "Not authorized for this bot.")
        return True

    chat_id = extract_chat_id(update)
    user_id = extract_user_id(update)
    chat_type = extract_chat_type(update)
    thread_id = extract_thread_id(update)

    # 0. Direct 1-tap Google Search Console & Analytics OAuth (instant URL buttons, no LLM wait)
    if data in {"seo:connect_google", "seo:connect_google_status"}:
        await _handle_connect_google_tap(
            query,
            chat_id,
            check_status_only=(data == "seo:connect_google_status"),
            db_path=db_path,
        )
        return True

    # 1. Mode toggle: seo:mode:simple / seo:mode:pro
    if data in {"seo:mode:simple", "seo:mode:pro"}:
        target_mode = data.rsplit(":", 1)[-1]
        saved = _db.set_ux_mode(chat_id, target_mode, db_path=db_path)
        label = "Plain English mode enabled" if saved == "simple" else "Pro / Technical mode enabled"
        await answer_callback(query, label)
        text, rows = _cards.build_mode_card(chat_id, db_path=db_path)
        await edit_card_message(query, text, rows)
        return True

    # 2. Multi-site switcher: seo:site:<id>
    if data.startswith("seo:site:"):
        site_ref = data.split(":", 2)[2].strip()
        switched = _db.set_active_project(chat_id, site_ref, db_path=db_path)
        if switched is None:
            await answer_callback(query, "Couldn't find that website.", show_alert=True)
            return True
        await answer_callback(query, f"Switched to {switched.get('name')}")
        text, rows = _cards.build_sites_card(chat_id, db_path=db_path)
        await edit_card_message(query, text, rows)
        return True

    # 3. Live mission verification: seo:verify:<mission_id>
    if data.startswith("seo:verify:"):
        mid = data.split(":", 2)[2].strip()
        await answer_callback(query, "Checking your live page now...")
        prompt = (
            f"Run seo_verify_shipped_live for mission #{mid} on my active site, update my Growth Score "
            f"and shipping streak, and report the result in my current display mode."
        )
        delivered = await inject_followup_message(
            adapter,
            chat_id,
            prompt,
            user_id=user_id,
            chat_type=chat_type,
            thread_id=thread_id,
        )
        if not delivered:
            await answer_callback(query, "Send 'verify my mission' in chat to check live.", show_alert=True)
        return True

    # 4. Reminder controls: rem_pause:<id>, rem_resume:<id>, rem_del:<id>
    rem = _reminder_action(data)
    if rem is not None:
        op, job_id = rem
        ok, msg = _db.mutate_user_reminder(op, job_id, cron_file=cron_file)
        await answer_callback(query, msg, show_alert=not ok)
        if ok:
            text, rows = _cards.build_reminders_card(chat_id, cron_file=cron_file, db_path=db_path)
            await edit_card_message(query, text, rows)
        return True

    # 5. Agent-routed action buttons: seo:checkup, seo:ai, seo:threads, seo:mission, seo:scorecard,
    #    seo:pull_google, seo:pro_details, seo:competitor, seo:add_site, seo:setup_rhythm, seo:budget
    prompt = ACTION_PROMPTS.get(data)
    if prompt:
        await answer_callback(query, "On it...")
        delivered = await inject_followup_message(
            adapter,
            chat_id,
            prompt,
            user_id=user_id,
            chat_type=chat_type,
            thread_id=thread_id,
        )
        if not delivered:
            await answer_callback(query, "Tap the slash command in chat to run this right away.", show_alert=True)
        return True

    await answer_callback(query, "")
    return True


def _cb_already_installed(app: Any) -> bool:
    handlers = getattr(app, "handlers", None)
    if isinstance(handlers, dict):
        for group in handlers.values():
            for existing in group if isinstance(group, (list, tuple)) else []:
                if getattr(getattr(existing, "callback", None), runtime.CB_HANDLER_MARKER, False):
                    return True
    return False


def install_callback_handler(app: Any, adapter: Any) -> bool:
    """Install native PTB group=-1 CallbackQueryHandler once per Application."""
    if app is None:
        return False
    if _cb_already_installed(app):
        return True
    try:
        from telegram.ext import ApplicationHandlerStop, CallbackQueryHandler
    except Exception:
        return False

    async def _seo_callback(update: Any, _context: Any) -> None:
        handled = await handle_callback_query(update, adapter)
        if handled:
            raise ApplicationHandlerStop()

    setattr(_seo_callback, runtime.CB_HANDLER_MARKER, True)
    try:
        app.add_handler(CallbackQueryHandler(_seo_callback, pattern=CALLBACK_PATTERN), group=-1)
    except TypeError:
        app.add_handler(CallbackQueryHandler(_seo_callback, pattern=CALLBACK_PATTERN))
    except Exception:
        return False

    with contextlib.suppress(Exception):
        try:
            weakref.ref(app)
            runtime.WIRED_APPS.add(app)
        except TypeError:
            runtime.WIRED_STRONG_APPS[id(app)] = app
    return True
