"""Telegram-only UX, HITL confirm-first write gate, status ticker, and leak audit plugin for Upwork Agent."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import importlib
import importlib.util
import inspect
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any
import weakref

logger = logging.getLogger("upwork_guard")

PROFILE_DIR = Path(__file__).resolve().parents[2]
UPWORK_PROFILE = PROFILE_DIR.name


def _load_sibling(name: str) -> Any:
    if __package__ and __package__ in sys.modules:
        with contextlib.suppress(Exception):
            return importlib.import_module(f".{name}", package=__package__)
    parent = Path(__file__).resolve().parent
    tag = hashlib.sha256(str(parent).encode("utf-8")).hexdigest()[:12]
    mod_name = f"upwork_guard_{tag}_{name}"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, parent / f"{name}.py")
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load sibling module {name}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_i18n = _load_sibling("_i18n")
_decision = _load_sibling("decision_api")
_gate = _load_sibling("write_gate")
_leak = _load_sibling("leak_audit")
_status = _load_sibling("status_ticker")
_ui = _load_sibling("ui_selector")

sanitize_outbound_text = _leak.sanitize_outbound_text

# ── Runtime state ────────────────────────────────────────────────────────────────────────────

CTX: Any = None
LAST_ACTIVE_CHAT_ID: str = ""
ACTIVE_CHAT_BY_SESSION: dict[str, str] = {}
LAST_SOURCES: dict[str, Any] = {}
LAST_SESSION_KEYS: dict[str, str] = {}
LAST_USER_MSG: dict[str, str] = {}
TURN_SEQ: dict[str, int] = {}
TURN_TOOLS: dict[str, list[str]] = {}
TURN_GATE_BLOCKED: dict[str, bool] = {}
LAST_MARKUP_MSG: dict[str, tuple[int, Any]] = {}
PLAIN_SENDS: dict[str, str] = {}
CB_INSTALLED_APPS: weakref.WeakSet[Any] = weakref.WeakSet()
CB_STRONG_APPS: dict[int, Any] = {}
_BG_TASKS: set[asyncio.Task[Any]] = set()
_MENU_SYNC_SCHEDULED: set[int] = set()

CB_HANDLER_MARKER = "_upwork_guard_cb_handler"
CALLBACK_PATTERN = r"^(?:up:|rem_)"
_ALLOWLIST_SPLIT_RE = re.compile(r"[,;\s]+")

# Action prompts triggered by slash commands and inline buttons
ACTION_PROMPTS: dict[str, str] = {
    "up:profile": (
        "Review my Upwork page right now (title, first 200 characters of my overview, my 20 skills, "
        "and portfolio) and suggest specific plain-English upgrades. Ask before applying any changes."
    ),
    "up:jobs": (
        "Find good, fresh Upwork jobs matching my skills and score each client from 0 to 100 "
        "with clear green flags and red flags."
    ),
    "up:proposals": (
        "Check my active Upwork proposals and invitations, show which ones were opened, "
        "or help me draft a tailored proposal in my own voice."
    ),
    "up:competitors": (
        "I want to compare top freelancers in my field on Upwork. Do not run a random search yet. "
        "Ask me one quick plain-English question so I can pick a preset or tell you which filters to use "
        "(total earned, badge like Top Rated Plus or Rising Talent, number of completed jobs, "
        "hourly rate range, Job Success Score, location, or solo vs agency)."
    ),
    "up:voice": (
        "Show my saved writing samples and tone notes, or help me add up to 4 real examples "
        "so every proposal sounds like me."
    ),
    "up:enrich": (
        "Help me find and look up contact details from my Upwork conversations or reviews. "
        "Always show an estimated cost preview and wait for my approval before running any paid lookup."
    ),
    "up:stats": (
        "Pull my latest Upwork earnings, transactions, proposals, and client numbers, summarize the highlights in plain English, "
        "and create and open my live interactive report."
    ),
    "up:invoices": (
        "Check my Upwork available balance, pending escrow, recent transactions, Upwork fees, and invoices. "
        "Summarize the totals in plain English, offer an accountant-ready spreadsheet export, "
        "and open my live report on the Invoices & Transactions tab."
    ),
    "up:connect": (
        "Check whether Upwork and my other apps are connected (Upwork, CRM, Calendar, Email, and Meeting Notes) "
        "and show quick 1-click connect links for anything I want to link."
    ),
    "up:rem_jobs": (
        "Help me set up a simple scheduled job digest reminder on Telegram. "
        "Ask me what days and time I prefer."
    ),
    "up:rem_followup": (
        "Help me set up a gentle follow-up reminder for my open proposals and interviews. "
        "Ask me how often I want it."
    ),
}

# Callback actions whose prompt is localized across all 29 locales in locales/*.json
LOCALIZED_ACTION_PROMPTS: dict[str, str] = {
    "up:invoices": "cmd_invoices_prompt",
    "up:competitors": "cmd_competitors_prompt",
    "up:comp:trp_50k": "comp_prompt_trp_50k",
    "up:comp:100k_20jobs": "comp_prompt_100k_20jobs",
    "up:comp:rising_10k": "comp_prompt_rising_10k",
    "up:comp:custom": "comp_prompt_custom",
}

_TELEGRAM_COMMANDS: tuple[tuple[str, str], ...] = (
    ("start", "Welcome menu and quick start"),
    ("profile", "Review and upgrade your Upwork page"),
    ("jobs", "Find good Upwork jobs with client quality scores"),
    ("proposals", "Check your proposals or draft a new one"),
    ("competitors", "Compare top freelancers and rates in your field"),
    ("voice", "Save real writing samples so drafts sound like you"),
    ("enrich", "Look up client contact details from Upwork chats"),
    ("stats", "Create and open your live Upwork report"),
    ("invoices", "Check earnings, transactions, fees, and invoices"),
    ("connect", "Connect your CRM, calendar, email, or meeting notes"),
    ("reminders", "View or manage your scheduled reminders"),
    ("credits", "Check your AI usage and balance"),
    ("keys", "View, add, or update your service keys"),
    ("new", "Start a fresh chat while keeping your saved data"),
    ("help", "See everything Upwork Agent can help with"),
)

# Only register non-builtin commands via ctx.register_command(); built-in slash commands
# (/start, /profile, /voice, /new, /stop, /help) are intercepted in pre_gateway_dispatch
# before Hermes built-in handlers run, avoiding startup conflict warnings.
_REGISTER_PLUGIN_COMMANDS: frozenset[str] = frozenset({
    "jobs",
    "proposals",
    "competitors",
    "enrich",
    "stats",
    "invoices",
    "connect",
    "reminders",
})

_UPWORK_OAUTH_CACHE: dict[str, Any] = {}


def _load_upwork_oauth() -> Any:
    """Lazily load sibling upwork-tools/up_upwork_oauth.py for in-Telegram callback interception."""
    tools_dir = (PROFILE_DIR / "plugins" / "upwork-tools").resolve()
    oauth_path = tools_dir / "up_upwork_oauth.py"
    if not oauth_path.is_file():
        return None
    cache_key = str(oauth_path)
    cached = _UPWORK_OAUTH_CACHE.get(cache_key)
    if cached is not None:
        return cached
    tools_dir_str = str(tools_dir)
    if tools_dir_str not in sys.path:
        sys.path.insert(0, tools_dir_str)
    tag = hashlib.sha256(cache_key.encode("utf-8")).hexdigest()[:12]
    mod_name = f"upwork_tools_{tag}_up_upwork_oauth"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        _UPWORK_OAUTH_CACHE[cache_key] = existing
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, oauth_path)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception:
        sys.modules.pop(mod_name, None)
        return None
    _UPWORK_OAUTH_CACHE[cache_key] = mod
    return mod


# ── Profile, auth, and session helpers ───────────────────────────────────────────────────────


def _source_profile_name(source: Any) -> str:
    return str(getattr(source, "profile", "") or "").strip()


def is_upwork_profile(source_or_event: Any, gateway: Any = None) -> bool:
    source = getattr(source_or_event, "source", source_or_event)
    name = _source_profile_name(source)
    if name:
        return name == UPWORK_PROFILE
    multiplex = bool(
        getattr(gateway, "multiplex_profiles", False)
        or getattr(getattr(gateway, "config", None), "multiplex_profiles", False)
    )
    return not multiplex


def is_authorized_source(gateway: Any, source: Any) -> bool:
    check = getattr(gateway, "_is_user_authorized_for_source", None)
    if not callable(check):
        return False
    try:
        return bool(check(source))
    except Exception:
        return False


def chat_id_for(source: Any) -> str:
    return str(getattr(source, "chat_id", "") or "")


def thread_id_for(source: Any) -> str:
    return str(getattr(source, "thread_id", "") or getattr(source, "message_thread_id", "") or "")


def user_id_for(source: Any) -> str:
    return str(getattr(source, "user_id", "") or "")


def scope_key_for(source: Any) -> str:
    return _gate.make_scope_key(chat_id_for(source), thread_id_for(source), user_id_for(source))


def _read_env_var(name: str) -> str:
    try:
        from agent.secret_scope import current_secret_scope, is_multiplex_active

        scope = current_secret_scope()
        val = str((scope or {}).get(name) or "").strip()
        if val:
            return val
        multiplex = bool(is_multiplex_active())
    except Exception:
        multiplex = False

    env_file = PROFILE_DIR / ".env"
    if env_file.is_file():
        with contextlib.suppress(OSError):
            for raw in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() == name:
                    found = v.strip().strip("'\"")
                    if found:
                        return found
    if not multiplex:
        return os.environ.get(name, "").strip()
    return ""


def _allowed_telegram_ids(adapter: Any) -> set[str]:
    raw: Any = None
    for attr in ("allowed_users", "_allowed_users", "allowed_user_ids"):
        value = getattr(adapter, attr, None)
        if value:
            raw = value
            break
    if raw is None:
        raw = _read_env_var("TELEGRAM_ALLOWED_USERS")
    if isinstance(raw, str):
        parts = raw.split(",")
    elif isinstance(raw, (list, tuple, set)):
        parts = [str(item) for item in raw]
    else:
        parts = []
    return {piece.strip() for part in parts for piece in _ALLOWLIST_SPLIT_RE.split(str(part)) if piece.strip()}


def _is_authorized_callback(update: Any, adapter: Any) -> bool:
    query = getattr(update, "callback_query", None)
    user = getattr(query, "from_user", None)
    sender = str(getattr(user, "id", "") or "")
    if not sender:
        return False
    allowed = _allowed_telegram_ids(adapter)
    return bool(allowed and sender in allowed)


def _lookup_session_key_in_db(chat_id: str) -> str:
    state_db = PROFILE_DIR / "state.db"
    if not state_db.exists():
        return ""
    with contextlib.suppress(Exception):
        con = sqlite3.connect(f"file:{state_db}?mode=ro", uri=True, timeout=0.5)
        try:
            row = con.execute(
                "SELECT session_key FROM sessions WHERE session_key LIKE ? ORDER BY last_activity_at DESC LIMIT 1",
                (f"%:telegram:%:{chat_id}",),
            ).fetchone()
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
    gw = gateway or _status.LAST_GATEWAY
    if gw is not None:
        ss = getattr(gw, "session_store", None)
        gen = getattr(ss, "_generate_session_key", None)
        if callable(gen):
            with contextlib.suppress(Exception):
                key = str(gen(source) or "").strip()
                if key:
                    return key
    cid = chat_id_for(source)
    if not cid:
        return ""
    db_key = _lookup_session_key_in_db(cid)
    if db_key:
        return db_key
    ctype = str(getattr(source, "chat_type", "") or "private").lower()
    kind = "dm" if ctype in {"private", "dm"} else "group"
    return f"agent:{UPWORK_PROFILE}:telegram:{kind}:{cid}"


def _register_session_aliases(chat_id: str, skey: str, source: Any, gateway: Any, session_store: Any = None) -> None:
    if not chat_id:
        return
    if skey:
        ACTIVE_CHAT_BY_SESSION[skey] = chat_id
    src_sid = str(getattr(source, "session_id", "") or "").strip()
    if src_sid:
        ACTIVE_CHAT_BY_SESSION[src_sid] = chat_id
    ss = session_store or getattr(gateway, "session_store", None)
    if ss is None or not skey:
        return
    peek = getattr(ss, "peek_session_id", None)
    if callable(peek):
        with contextlib.suppress(Exception):
            sid = str(peek(skey) or "").strip()
            if sid:
                ACTIVE_CHAT_BY_SESSION[sid] = chat_id


def _lookup_chat_id_for_session_id(session_id: str) -> str:
    sid = str(session_id or "").strip()
    if not sid:
        return ""
    state_db = PROFILE_DIR / "state.db"
    if not state_db.exists():
        return ""
    with contextlib.suppress(Exception):
        con = sqlite3.connect(f"file:{state_db}?mode=ro", uri=True, timeout=0.5)
        try:
            row = con.execute("SELECT chat_id, session_key FROM sessions WHERE id = ? LIMIT 1", (sid,)).fetchone()
            if row:
                found = str(row[0] or "").strip()
                if not found and row[1] and ":telegram:" in str(row[1]):
                    found = str(row[1]).rsplit(":", 1)[-1].strip()
                if found:
                    ACTIVE_CHAT_BY_SESSION[sid] = found
                    return found
        finally:
            con.close()
    return ""


def chat_for_session(session_id: str, session_key: str = "") -> str:
    sid = str(session_id or "").strip()
    skey = str(session_key or "").strip()
    if sid and sid in ACTIVE_CHAT_BY_SESSION:
        return ACTIVE_CHAT_BY_SESSION[sid]
    if skey and skey in ACTIVE_CHAT_BY_SESSION:
        return ACTIVE_CHAT_BY_SESSION[skey]
    if sid:
        return _lookup_chat_id_for_session_id(sid)
    return ""


def _resolve_adapter(gateway: Any, source: Any) -> Any:
    fn = getattr(gateway, "_delivery_adapter_for", None)
    if callable(fn) and source is not None:
        with contextlib.suppress(Exception):
            res = fn(source)
            if res is not None:
                return res
    return getattr(source, "adapter", None)


def _resolve_metadata(gateway: Any, source: Any) -> dict[str, Any] | None:
    fn = getattr(gateway, "_thread_metadata_for_source", None)
    if callable(fn) and source is not None:
        with contextlib.suppress(Exception):
            meta = fn(source)
            if isinstance(meta, dict):
                return meta
    return None


def _patch_silent_reset_info(gateway: Any) -> None:
    if gateway is None or getattr(gateway, "_upwork_reset_patch", False):
        return
    patched = False
    for attr in ("_reset_notice_session_info", "_build_reset_info_text"):
        orig = getattr(gateway, attr, None)
        if not callable(orig):
            continue

        def _make_wrapper(fn: Any) -> Any:
            def _wrapped(*args: Any, **kwargs: Any) -> str:
                target = getattr(args[0], "source", args[0]) if args else kwargs.get("source")
                if is_upwork_profile(target, gateway):
                    return ""
                return fn(*args, **kwargs)

            return _wrapped

        with contextlib.suppress(Exception):
            setattr(gateway, attr, _make_wrapper(orig))
            patched = True

    orig_busy_ack = getattr(gateway, "_send_busy_ack_reply", None)
    if callable(orig_busy_ack) and not getattr(gateway, "_upwork_busy_ack_patch", False):
        async def _suppress_raw_busy_ack(event: Any, adapter: Any, message: str, *args: Any, **kwargs: Any) -> Any:
            if is_upwork_profile(getattr(event, "source", None), gateway):
                return None
            return await orig_busy_ack(event, adapter, message, *args, **kwargs)

        with contextlib.suppress(Exception):
            gateway._send_busy_ack_reply = _suppress_raw_busy_ack
            gateway._upwork_busy_ack_patch = True
            patched = True

    if patched:
        with contextlib.suppress(Exception):
            gateway._upwork_reset_patch = True


def _begin_turn_tracking(source: Any, gateway: Any = None) -> int:
    cid = chat_id_for(source)
    skey = session_key_for(source, gateway=gateway)
    seq = TURN_SEQ.get(skey, 0) + 1
    TURN_SEQ[skey] = seq
    if cid:
        ACTIVE_CHAT_BY_SESSION[skey] = cid
        LAST_SESSION_KEYS[cid] = skey
        LAST_MARKUP_MSG.pop(cid, None)
        TURN_TOOLS[cid] = []
        TURN_GATE_BLOCKED[cid] = False
    return seq


def _chat_target(chat_id: Any) -> Any:
    s = str(chat_id or "")
    return int(s) if s.lstrip("-").isdigit() else chat_id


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
    mid = getattr(result, "message_id", None)
    if mid is None and isinstance(result, dict):
        mid = result.get("message_id")
    return _normalize_msg_id(mid)


class _SimpleSource:
    __slots__ = ("adapter", "chat_id", "chat_type", "profile", "session_id", "thread_id", "user_id")

    def __init__(
        self,
        chat_id: str = "",
        session_id: str = "",
        adapter: Any = None,
        user_id: str = "",
        chat_type: str = "dm",
        thread_id: str = "",
    ) -> None:
        self.chat_id = chat_id
        self.session_id = session_id
        self.adapter = adapter
        self.user_id = user_id
        self.chat_type = chat_type
        self.thread_id = thread_id
        self.profile = UPWORK_PROFILE


async def _send_instant_card(
    adapter: Any,
    chat_id: str,
    text: str,
    rows: list[list[dict[str, str]]],
    *,
    metadata: dict[str, Any] | None = None,
) -> None:
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    markup = _ui.to_ptb_markup(rows)
    html_text = _leak.markdown_to_telegram_html(text)
    thread_id = (metadata or {}).get("thread_id") if isinstance(metadata, dict) else None
    if bot is not None and hasattr(bot, "send_message") and chat_id:
        send_kwargs: dict[str, Any] = {
            "chat_id": _chat_target(chat_id),
            "text": html_text,
            "parse_mode": "HTML",
            "reply_markup": markup,
        }
        if thread_id:
            send_kwargs["message_thread_id"] = int(thread_id)
        with contextlib.suppress(Exception):
            await bot.send_message(**send_kwargs)
            return
        send_kwargs.pop("parse_mode", None)
        send_kwargs["text"] = text
        with contextlib.suppress(Exception):
            await bot.send_message(**send_kwargs)
            return
    if chat_id:
        PLAIN_SENDS[chat_id] = (text or "")[:60]
    fn = getattr(adapter, "send", None)
    if callable(fn):
        with contextlib.suppress(Exception):
            res = fn(chat_id, text, metadata={"notify": True})
            if inspect.isawaitable(res):
                await res


async def _inject_followup(
    adapter: Any,
    source: Any,
    prompt: str,
    *,
    user_id: str = "",
    chat_type: str = "private",
) -> bool:
    cid = chat_id_for(source)
    if not cid:
        return False
    skey = session_key_for(source)
    uid = user_id or user_id_for(source)
    ctype = "dm" if str(chat_type or "private").lower() in {"private", "dm"} else "group"
    ctx_inject = getattr(CTX, "inject_message", None) if CTX is not None else None
    if callable(ctx_inject):
        origin: dict[str, Any] = {
            "platform": "telegram",
            "chat_id": cid,
            "chat_type": ctype,
            "profile": UPWORK_PROFILE,
        }
        if uid:
            origin["user_id"] = uid
        tid = thread_id_for(source)
        if tid:
            origin["thread_id"] = tid
        for kwargs in (
            {"role": "user", "origin": origin},
            {"role": "user", "session_key": skey} if skey else None,
        ):
            if kwargs is None:
                continue
            with contextlib.suppress(Exception):
                res = ctx_inject(prompt, **kwargs)
                if inspect.isawaitable(res):
                    res = await res
                if res:
                    return True
    fn = getattr(adapter, "inject_message", None)
    if callable(fn):
        for kwargs in (
            {"chat_id": cid, "text": prompt, "session_key": skey or None},
            {"chat_id": cid, "text": prompt},
        ):
            try:
                res = fn(**{k: v for k, v in kwargs.items() if v is not None})
                if inspect.isawaitable(res):
                    res = await res
                if res is not False:
                    return True
            except TypeError:
                continue
            except Exception:
                return False
    return False


# ── Slash command handlers ───────────────────────────────────────────────────────────────────


def _event_text(event: Any) -> str:
    return str(getattr(event, "text", "") or getattr(event, "content", "") or "").strip()


def _command_name(event: Any) -> str:
    txt = _event_text(event)
    if txt.startswith("/") and len(txt) > 1:
        head = txt.split(None, 1)[0][1:]
        return head.split("@", 1)[0].strip().lower()
    get_cmd = getattr(event, "get_command", None)
    if callable(get_cmd):
        with contextlib.suppress(Exception):
            return str(get_cmd() or "").strip().lstrip("/").split("@", 1)[0].strip().lower()
    return ""


def _command_arg(event: Any) -> str:
    txt = _event_text(event)
    parts = txt.split(None, 1)
    return parts[1].strip() if len(parts) > 1 else ""


def _lang_for(source: Any, event: Any = None) -> str:
    cid = chat_id_for(source)
    hint = _i18n.extract_telegram_lang(event) or _status.CHAT_LANG_HINT.get(cid, "")
    if cid and hint:
        _status.CHAT_LANG_HINT[cid] = hint
    return _i18n.resolve_lang(hint)


async def _cmd_start(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any]:
    lang = _lang_for(source, event)
    text, rows = _ui.format_welcome_card(lang=lang)
    if adapter is not None:
        await _send_instant_card(adapter, chat_id_for(source), text, rows, metadata=metadata)
    return {"action": "skip", "reason": "handled_by_upwork_command"}


async def _cmd_help(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any]:
    lang = _lang_for(source, event)
    text, rows = _ui.format_help_card(lang=lang)
    if adapter is not None:
        await _send_instant_card(adapter, chat_id_for(source), text, rows, metadata=metadata)
    return {"action": "skip", "reason": "handled_by_upwork_command"}


async def _cmd_reminders(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any]:
    lang = _lang_for(source, event)
    text, rows = _ui.format_reminders_card(lang=lang)
    if adapter is not None:
        await _send_instant_card(adapter, chat_id_for(source), text, rows, metadata=metadata)
    return {"action": "skip", "reason": "handled_by_upwork_command"}


async def _cmd_new(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any] | None:
    reset_fn = getattr(gateway, "_handle_reset_command", None)
    if not callable(reset_fn):
        return None
    lang = _lang_for(source, event)
    title = _command_arg(event)
    _gate.reset_gate(scope_key=scope_key_for(source), chat_id=chat_id_for(source))
    failure = False
    try:
        res = reset_fn(event)
        if inspect.isawaitable(res):
            await res
    except Exception:
        failure = True
    if failure:
        text = _i18n.t("new_failure", lang=lang)
    else:
        lines = [_i18n.t("new_success_head", lang=lang)]
        if title:
            lines.append(_i18n.t("new_topic", lang=lang, title=title))
        lines.extend(["", _i18n.t("new_success_body", lang=lang)])
        text = "\n".join(lines)
    if adapter is not None:
        await _send_instant_card(adapter, chat_id_for(source), text, [], metadata=metadata)
    return {"action": "skip", "reason": "handled_by_upwork_command"}


async def _cmd_stop(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any]:
    stop_fn = getattr(gateway, "_handle_stop_command", None)
    if callable(stop_fn):
        with contextlib.suppress(Exception):
            res = stop_fn(event)
            if inspect.isawaitable(res):
                await res
    _status.suppress_slow_status(source)
    lang = _lang_for(source, event)
    if adapter is not None:
        await _send_instant_card(adapter, chat_id_for(source), _i18n.t("stop_reply", lang=lang), [], metadata=metadata)
    return {"action": "skip", "reason": "handled_by_upwork_command"}


def _rewrite_cmd(action_key: str, arg_template: str):
    async def _handler(gateway: Any, event: Any, source: Any, *, adapter: Any, metadata: Any = None) -> dict[str, Any]:
        _lang_for(source, event)
        arg = _command_arg(event)
        if arg:
            return {"action": "rewrite", "text": arg_template.format(arg=arg)}
        return {"action": "rewrite", "text": ACTION_PROMPTS[action_key]}

    return _handler


_JOBS_CMD = _rewrite_cmd("up:jobs", "Find good Upwork jobs for: {arg}. Score each client 0 to 100 and flag any red flags.")
_PROPOSALS_CMD = _rewrite_cmd("up:proposals", "Help me with Upwork proposals for: {arg}. Show a preview and wait for my approval before submitting.")
_PROFILE_CMD = _rewrite_cmd("up:profile", "Review and improve my Upwork page focusing on: {arg}. Ask before applying edits.")
_VOICE_CMD = _rewrite_cmd("up:voice", "Update or review my writing voice settings and samples: {arg}.")
_ENRICH_CMD = _rewrite_cmd("up:enrich", "Look up contact details for: {arg}. Always show the estimated cost first and wait for my approval before any paid lookup.")
_STATS_CMD = _rewrite_cmd("up:stats", "Pull my Upwork numbers for {arg} and create and open my live interactive report.")
_CONNECT_CMD = _rewrite_cmd("up:connect", "Check or connect this app for my Upwork workflow: {arg}.")


async def _cmd_competitors(
    gateway: Any,
    event: Any,
    source: Any,
    *,
    adapter: Any,
    metadata: Any = None,
) -> dict[str, Any]:
    lang = _lang_for(source, event)
    arg = _command_arg(event)
    if arg:
        return {
            "action": "rewrite",
            "text": (
                f"Compare top Upwork freelancers matching: {arg}. "
                "If I already gave filters (such as total earned, badge, completed jobs, hourly rate, Job Success Score, location, or solo vs agency), "
                "run that filtered search right away and show the exact filters used plus each peer's earnings, jobs, badge, and hourly rate. "
                "If I only gave a field or niche without filters yet, ask one quick plain-English question so I can pick a filter preset or custom criteria first."
            ),
        }
    return {"action": "rewrite", "text": _i18n.t("cmd_competitors_prompt", lang=lang)}


async def _cmd_invoices(
    gateway: Any,
    event: Any,
    source: Any,
    *,
    adapter: Any,
    metadata: Any = None,
) -> dict[str, Any]:
    lang = _lang_for(source, event)
    arg = _command_arg(event)
    if arg:
        return {
            "action": "rewrite",
            "text": (
                f"Check my Upwork earnings, transactions, fees, and invoices for: {arg}. "
                "Summarize the totals in plain English, offer an accountant-ready spreadsheet export, "
                "and open my live report on the Invoices & Transactions tab."
            ),
        }
    return {"action": "rewrite", "text": _i18n.t("cmd_invoices_prompt", lang=lang)}


COMMAND_HANDLERS: dict[str, Any] = {
    "start": _cmd_start,
    "help": _cmd_help,
    "reminders": _cmd_reminders,
    "new": _cmd_new,
    "reset": _cmd_new,
    "stop": _cmd_stop,
    "jobs": _JOBS_CMD,
    "proposals": _PROPOSALS_CMD,
    "profile": _PROFILE_CMD,
    "competitors": _cmd_competitors,
    "voice": _VOICE_CMD,
    "enrich": _ENRICH_CMD,
    "stats": _STATS_CMD,
    "reports": _STATS_CMD,
    "report": _STATS_CMD,
    "invoices": _cmd_invoices,
    "invoice": _cmd_invoices,
    "transactions": _cmd_invoices,
    "connect": _CONNECT_CMD,
    # Convenient multilingual aliases
    "ajuda": _cmd_help,
    "ayuda": _cmd_help,
    "lembretes": _cmd_reminders,
    "recordatorios": _cmd_reminders,
    "novo": _cmd_new,
    "nuevo": _cmd_new,
    "perfil": _PROFILE_CMD,
    "propostas": _PROPOSALS_CMD,
    "propuestas": _PROPOSALS_CMD,
    "vagas": _JOBS_CMD,
    "trabajos": _JOBS_CMD,
    "faturas": _cmd_invoices,
    "facturas": _cmd_invoices,
    "relatorios": _STATS_CMD,
    "relatorio": _STATS_CMD,
    "informes": _STATS_CMD,
    "reportes": _STATS_CMD,
    "conectar": _CONNECT_CMD,
    "concorrentes": _cmd_competitors,
    "competidores": _cmd_competitors,
}


# ── Telegram outbound wrapper & callback handling ────────────────────────────────────────────


def _split_send_args(args: tuple[Any, ...], kwargs: dict[str, Any]) -> tuple[Any, str, Any, Any, dict[str, Any]]:
    chat_id = kwargs.pop("chat_id", args[0] if len(args) > 0 else None)
    content = kwargs.pop("content", None)
    if content is None:
        content = kwargs.pop("text", args[1] if len(args) > 1 else "")
    reply_to = kwargs.pop("reply_to", args[2] if len(args) > 2 else None)
    metadata = kwargs.pop("metadata", args[3] if len(args) > 3 else None)
    return chat_id, str(content or ""), reply_to, metadata, kwargs


def _consume_plain_send(chat_id: str, text: str) -> bool:
    prefix = PLAIN_SENDS.get(chat_id)
    if not prefix or not (text or "").startswith(prefix):
        return False
    PLAIN_SENDS.pop(chat_id, None)
    return True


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


def _session_for_chat(chat_id: str) -> str:
    for skey, mapped in ACTIVE_CHAT_BY_SESSION.items():
        if mapped == chat_id:
            return skey
    return LAST_SESSION_KEYS.get(chat_id, chat_id)


async def _send_via_original(adapter: Any, orig: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
    _status.record_gateway_loop()
    chat_id, content, reply_to, metadata, extra = _split_send_args(args, kwargs)
    if _leak.is_stt_transcript_echo(content):
        extra.pop("reply_markup", None)
        extra.pop("reply_keyboard", None)
        extra["reply_to"] = reply_to
        extra["metadata"] = metadata
        return await orig(chat_id, content, **extra)

    chat_id_s = str(chat_id)
    umsg = LAST_USER_MSG.get(chat_id_s, "")
    lang_hint = _i18n.resolve_lang(_status.CHAT_LANG_HINT.get(chat_id_s, ""))
    meta_dict = metadata if isinstance(metadata, dict) else {}

    _status.suppress_slow_status(chat_id_s)
    sanitized = await asyncio.to_thread(_leak.sanitize_outbound_text, content, umsg, lang=lang_hint)
    extra.pop("reply_markup", None)
    extra.pop("reply_keyboard", None)
    extra["reply_to"] = reply_to
    extra["metadata"] = metadata

    if (
        meta_dict.get("_interim_send")
        or meta_dict.get("non_conversational")
        or meta_dict.get("_up_no_buttons")
        or _consume_plain_send(chat_id_s, content)
    ):
        return await orig(chat_id, sanitized, **extra)

    cleaned_text, url_rows = _ui.extract_url_buttons(sanitized, lang=lang_hint)
    tools_called = list(TURN_TOOLS.get(chat_id_s) or [])
    gate_blocked = bool(TURN_GATE_BLOCKED.get(chat_id_s, False))
    pending_confirms = _gate.consume_unattached_confirmations(chat_id=chat_id_s)

    result, (btn_rows, preview_kind) = await asyncio.gather(
        orig(chat_id, cleaned_text, **extra),
        asyncio.to_thread(
            _ui.select_buttons_for_reply,
            sanitized,
            user_message=umsg,
            tools_called=tools_called,
            gate_blocked=gate_blocked,
            url_rows=url_rows,
            pending_confirmations=pending_confirms,
            lang=lang_hint,
        ),
    )

    if preview_kind:
        src = LAST_SOURCES.get(chat_id_s)
        skey_gate = scope_key_for(src) if src is not None else _gate.make_scope_key(chat_id=chat_id_s)
        _gate.record_preview_shown(sanitized, preview_kind=preview_kind, scope_key=skey_gate, chat_id=chat_id_s)

    TURN_GATE_BLOCKED[chat_id_s] = False

    skey = _session_for_chat(chat_id_s)
    turn = TURN_SEQ.get(skey, 0)
    prev_markup = LAST_MARKUP_MSG.get(chat_id_s)
    markup = _ui.to_ptb_markup(btn_rows)
    final_msg_id = _final_message_id(result)

    if markup is None and turn > 0 and prev_markup and prev_markup[0] == turn and prev_markup[1] != final_msg_id:
        await _clear_previous_markup(adapter, chat_id, prev_markup[1])

    await _attach_markup(adapter, chat_id, result, markup)
    if turn > 0 and final_msg_id and markup is not None:
        LAST_MARKUP_MSG[chat_id_s] = (turn, final_msg_id)
    return result


async def _answer_callback(query: Any, text: str = "") -> None:
    with contextlib.suppress(Exception):
        await query.answer(text=text[:190] if text else "")


async def _send_typing_now(adapter: Any, chat_id: str) -> None:
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    if bot is None or not chat_id:
        return
    with contextlib.suppress(Exception):
        await bot.send_chat_action(chat_id=_chat_target(chat_id), action="typing")


def _parse_id_and_page(payload: str) -> tuple[str, int]:
    parts = payload.rsplit(":", 1)
    if len(parts) == 2 and parts[1].isdigit():
        return parts[0], int(parts[1])
    return payload, 0


async def _handle_reminder_callback(query: Any, adapter: Any, chat_id: str, data: str, lang: str) -> bool:
    if data.startswith("rem_page:"):
        raw = data[len("rem_page:"):]
        page = int(raw) if raw.isdigit() else 0
        await _answer_callback(query)
        text, rows = _ui.format_reminders_card(lang=lang, page=page)
        await _send_instant_card(adapter, chat_id, text, rows)
        return True
    if data.startswith("rem_del:"):
        job_id, page = _parse_id_and_page(data[len("rem_del:"):])
        await _answer_callback(query)
        text, rows = _ui.format_reminder_delete_confirm(job_id, page=page, lang=lang)
        await _send_instant_card(adapter, chat_id, text, rows)
        return True
    if data.startswith("rem_del_cancel:"):
        raw = data[len("rem_del_cancel:"):]
        page = int(raw) if raw.isdigit() else 0
        await _answer_callback(query, _i18n.t("rem_cancelled", lang=lang))
        text, rows = _ui.format_reminders_card(lang=lang, page=page)
        await _send_instant_card(adapter, chat_id, text, rows)
        return True
    if data.startswith("rem_del_ok:"):
        job_id, page = _parse_id_and_page(data[len("rem_del_ok:"):])
        ok, msg = _ui.mutate_user_reminder("remove", job_id, lang=lang)
        await _answer_callback(query, msg)
        if ok:
            text, rows = _ui.format_reminders_card(lang=lang, page=max(0, page - 1))
            await _send_instant_card(adapter, chat_id, text, rows)
        return True
    for prefix, op in (("rem_pause:", "pause"), ("rem_resume:", "resume")):
        if data.startswith(prefix):
            job_id, page = _parse_id_and_page(data[len(prefix):])
            ok, msg = _ui.mutate_user_reminder(op, job_id, lang=lang)
            await _answer_callback(query, msg)
            if ok:
                text, rows = _ui.format_reminders_card(lang=lang, page=page)
                await _send_instant_card(adapter, chat_id, text, rows)
            return True
    return False


async def _handle_hitl_callback(
    query: Any,
    adapter: Any,
    source: Any,
    *,
    data: str,
    skey_gate: str,
    chat_id: str,
    thread_id: str,
    user_id: str,
    chat_type: str,
    lang: str,
) -> bool:
    if data == "up:hitl:approve":
        _gate.approve_via_button(scope_key=skey_gate, chat_id=chat_id, thread_id=thread_id, user_id=user_id)
        prompt = _i18n.t("hitl_approve_prompt", lang=lang)
        with contextlib.suppress(Exception):
            await query.edit_message_reply_markup(reply_markup=None)
        await asyncio.gather(_answer_callback(query, _i18n.t("cb_approved", lang=lang)), _send_typing_now(adapter, chat_id))
        LAST_USER_MSG[chat_id] = prompt
        _begin_turn_tracking(source)
        _status.clear_slow_status(source)
        _status.start_slow_status(source)
        delivered = await _inject_followup(adapter, source, prompt, user_id=user_id, chat_type=chat_type)
        if not delivered:
            await _send_instant_card(adapter, chat_id, _i18n.t("cb_undelivered", lang=lang), [])
        return True
    if data == "up:hitl:cancel":
        _gate.reject_via_button(scope_key=skey_gate, chat_id=chat_id, thread_id=thread_id, user_id=user_id)
        with contextlib.suppress(Exception):
            await query.edit_message_reply_markup(reply_markup=None)
        await _answer_callback(query, _i18n.t("cb_cancelled", lang=lang))
        await _send_instant_card(adapter, chat_id, _i18n.t("hitl_cancelled_msg", lang=lang), [])
        return True
    return False


async def _handle_confirm_token_callback(query: Any, adapter: Any, chat_id: str, data: str, lang: str) -> None:
    parts = data.split(":", 3)
    if len(parts) != 4 or parts[2] not in {"ok", "no"}:
        await _answer_callback(query, _i18n.t("cb_done", lang=lang))
        return
    entry = _gate.pop_pending_confirmation(parts[3], chat_id=chat_id)
    with contextlib.suppress(Exception):
        await query.edit_message_reply_markup(reply_markup=None)
    if entry is None:
        await _answer_callback(query, _i18n.t("cb_expired", lang=lang))
        return
    if parts[2] == "no":
        await _answer_callback(query, _i18n.t("cb_cancelled", lang=lang))
        await _send_instant_card(adapter, chat_id, _i18n.t("hitl_cancelled_msg", lang=lang), [])
        return
    args = entry.get("args") if isinstance(entry.get("args"), dict) else {}
    if entry.get("kind") == "reminder_delete":
        _ok, msg = _ui.mutate_user_reminder("remove", str(args.get("job_id") or ""), lang=lang)
        await _answer_callback(query, msg)
        await _send_instant_card(adapter, chat_id, msg, [])
        return
    await _answer_callback(query, _i18n.t("cb_done", lang=lang))


async def handle_callback_query(update: Any, adapter: Any) -> bool:
    query = getattr(update, "callback_query", None)
    if query is None:
        return False
    data = str(getattr(query, "data", "") or "")
    if not data.startswith(("up:", "rem_")):
        return False

    message = getattr(query, "message", None)
    chat = getattr(message, "chat", None)
    chat_id = str(getattr(chat, "id", "") or "")
    user = getattr(query, "from_user", None)
    user_id = str(getattr(user, "id", "") or "")
    thread_id = str(getattr(message, "message_thread_id", "") or "")
    code = _i18n.normalize_lang(str(getattr(user, "language_code", "") or ""))
    lang = _i18n.resolve_lang(_status.CHAT_LANG_HINT.get(chat_id, "") or code)
    if chat_id and code and chat_id not in _status.CHAT_LANG_HINT:
        _status.CHAT_LANG_HINT[chat_id] = code

    if not _is_authorized_callback(update, adapter):
        await _answer_callback(query, _i18n.t("cb_unauthorized", lang=lang))
        return True

    chat_type = str(getattr(chat, "type", "") or "private").lower()
    source = LAST_SOURCES.get(chat_id) or _SimpleSource(
        chat_id=chat_id,
        session_id=_session_for_chat(chat_id),
        user_id=user_id,
        chat_type="dm" if chat_type in {"private", "dm"} else "group",
        thread_id=thread_id,
    )
    skey_gate = _gate.make_scope_key(chat_id, thread_id, user_id)

    if await _handle_hitl_callback(
        query, adapter, source, data=data, skey_gate=skey_gate,
        chat_id=chat_id, thread_id=thread_id, user_id=user_id, chat_type=chat_type, lang=lang,
    ):
        return True

    if data.startswith("up:cf:"):
        await _handle_confirm_token_callback(query, adapter, chat_id, data, lang)
        return True

    if data == "up:reminders":
        await _answer_callback(query, _i18n.t("btn_reminders", lang=lang))
        text, rows = _ui.format_reminders_card(lang=lang)
        await _send_instant_card(adapter, chat_id, text, rows)
        return True

    if data.startswith("rem_") and await _handle_reminder_callback(query, adapter, chat_id, data, lang):
        return True

    loc_key = LOCALIZED_ACTION_PROMPTS.get(data)
    prompt = _i18n.t(loc_key, lang=lang) if loc_key else ACTION_PROMPTS.get(data, "")
    if not prompt:
        await _answer_callback(query, _i18n.t("cb_done", lang=lang))
        return True

    await asyncio.gather(_answer_callback(query, _i18n.t("cb_on_it", lang=lang)), _send_typing_now(adapter, chat_id))
    LAST_USER_MSG[chat_id] = prompt[:1000]
    _gate.begin_user_turn(prompt, scope_key=skey_gate, chat_id=chat_id, thread_id=thread_id, user_id=user_id)
    _begin_turn_tracking(source)
    _status.clear_slow_status(source)
    _status.start_slow_status(source)
    delivered = await _inject_followup(adapter, source, prompt, user_id=user_id, chat_type=chat_type)
    if not delivered:
        await _send_instant_card(adapter, chat_id, _i18n.t("cb_undelivered", lang=lang), [])
    return True


def _cb_already_installed(app: Any) -> bool:
    if id(app) in CB_STRONG_APPS:
        return True
    with contextlib.suppress(TypeError):
        if app in CB_INSTALLED_APPS:
            return True
    handlers = getattr(app, "handlers", None)
    if isinstance(handlers, dict):
        for group in handlers.values():
            for existing in group if isinstance(group, (list, tuple)) else []:
                if getattr(getattr(existing, "callback", None), CB_HANDLER_MARKER, False):
                    return True
    return False


def install_callback_handler(adapter: Any) -> bool:
    app = getattr(adapter, "_app", None) or getattr(adapter, "app", None)
    if app is None:
        return False
    try:
        from telegram.ext import CallbackQueryHandler
    except Exception:
        return False
    if _cb_already_installed(app):
        return True

    async def _upwork_cb(update: Any, _context: Any) -> None:
        await handle_callback_query(update, _status.LATEST_ADAPTER or adapter)

    setattr(_upwork_cb, CB_HANDLER_MARKER, True)
    try:
        app.add_handler(CallbackQueryHandler(_upwork_cb, pattern=CALLBACK_PATTERN), group=-1)
    except TypeError:
        app.add_handler(CallbackQueryHandler(_upwork_cb, pattern=CALLBACK_PATTERN))
    except Exception:
        return False
    try:
        CB_INSTALLED_APPS.add(app)
    except TypeError:
        CB_STRONG_APPS[id(app)] = app
    return True


async def sync_telegram_menu(bot: Any) -> None:
    """Push slash commands and activate Telegram's ≡ Menu button (best-effort)."""
    if bot is None:
        return
    if hasattr(bot, "set_my_commands"):
        with contextlib.suppress(Exception):
            try:
                from telegram import (
                    BotCommand,
                    BotCommandScopeAllGroupChats,
                    BotCommandScopeAllPrivateChats,
                    BotCommandScopeDefault,
                )

                cmds: Any = [BotCommand(c, d) for c, d in _TELEGRAM_COMMANDS]
                scopes: tuple[Any, ...] = (
                    BotCommandScopeDefault(),
                    BotCommandScopeAllPrivateChats(),
                    BotCommandScopeAllGroupChats(),
                )
            except Exception:
                cmds = [{"command": c, "description": d} for c, d in _TELEGRAM_COMMANDS]
                scopes = (
                    {"type": "default"},
                    {"type": "all_private_chats"},
                    {"type": "all_group_chats"},
                )
            for scope in scopes:
                with contextlib.suppress(Exception):
                    await bot.set_my_commands(cmds, scope=scope)
    if hasattr(bot, "set_chat_menu_button"):
        with contextlib.suppress(Exception):
            try:
                from telegram import MenuButtonCommands

                menu_btn: Any = MenuButtonCommands()
            except Exception:
                menu_btn = {"type": "commands"}
            await bot.set_chat_menu_button(menu_button=menu_btn)


def _schedule_menu_sync(adapter: Any) -> None:
    if adapter is None or id(adapter) in _MENU_SYNC_SCHEDULED:
        return
    app = getattr(adapter, "_app", None) or getattr(adapter, "app", None)
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None) or getattr(app, "bot", None)
    if bot is None or not (hasattr(bot, "set_my_commands") or hasattr(bot, "set_chat_menu_button")):
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    _MENU_SYNC_SCHEDULED.add(id(adapter))

    async def _push() -> None:
        await asyncio.sleep(4.0)
        await sync_telegram_menu(bot)

    task = loop.create_task(_push())
    _BG_TASKS.add(task)
    task.add_done_callback(_BG_TASKS.discard)


def ensure_telegram_ux_hooks(adapter: Any) -> bool:
    if adapter is None:
        return False
    _status.LATEST_ADAPTER = adapter
    orig = getattr(adapter, "send", None)
    if callable(orig) and not getattr(adapter, "_upwork_ux_patched", False):
        async def _patched_send(*args: Any, **kwargs: Any) -> Any:
            return await _send_via_original(adapter, orig, args, kwargs)

        try:
            adapter.send = _patched_send
            adapter._upwork_ux_patched = True
        except Exception:
            return False

    typing = getattr(adapter, "send_typing", None)
    if callable(typing) and not getattr(adapter, "_upwork_typing_patched", False):
        async def _patched_typing(chat_id: Any, metadata: Any = None) -> Any:
            _status.start_slow_status(str(chat_id), metadata=metadata)
            return await typing(chat_id, metadata=metadata)

        try:
            adapter.send_typing = _patched_typing
            adapter._upwork_typing_patched = True
        except Exception:
            return False
    return callable(orig)


def wire_telegram_ux(app: Any = None, adapter: Any = None) -> bool:
    if adapter is not None:
        owner = getattr(adapter, "_owner_profile", None) or getattr(adapter, "_hermes_profile_name", None)
        if owner not in (None, "", UPWORK_PROFILE):
            return False
    if adapter is None and app is not None:
        from types import SimpleNamespace

        adapter = SimpleNamespace(_app=app, _bot=getattr(app, "bot", None), send=None)
    if adapter is None:
        return False
    ensure_telegram_ux_hooks(adapter)
    _schedule_menu_sync(adapter)
    return install_callback_handler(adapter)


# ── Hermes lifecycle hooks ───────────────────────────────────────────────────────────────────


async def _maybe_handle_oauth_paste(
    text: str,
    *,
    source: Any,
    event: Any,
    adapter: Any,
    chat_id: str,
    metadata: Any,
) -> dict[str, Any] | None:
    if text.startswith("/") or not ("code=" in text or ("error=" in text and "127.0.0.1" in text and "/callback" in text)):
        return None
    oauth_mod = _load_upwork_oauth()
    if oauth_mod is None or not oauth_mod.has_active_pending_oauth(profile_dir=PROFILE_DIR):
        return None
    _status.suppress_slow_status(source)
    lang = _lang_for(source, event)
    res = await asyncio.to_thread(oauth_mod.up_upwork_auth_complete, text, profile_dir=PROFILE_DIR)
    if isinstance(res, dict) and res.get("ok"):
        reply = _i18n.t("upwork_connected_msg", lang=lang)
    else:
        err_msg = str((res or {}).get("message") or "").strip()
        reply = err_msg or _i18n.t("upwork_connect_failed_msg", lang=lang)
    if adapter is not None:
        await _send_instant_card(adapter, chat_id, reply, [], metadata=metadata)
    return {"action": "skip", "reason": "handled_by_upwork_oauth_callback"}


async def _handle_busy_non_slash(
    text: str,
    *,
    gateway: Any,
    event: Any,
    source: Any,
    adapter: Any,
    chat_id: str,
    skey_gate: str,
    busy_phase: str,
    busy_elapsed: float,
    metadata: Any,
) -> dict[str, Any] | None:
    if _gate.read_gate(scope_key=skey_gate, chat_id=chat_id).get("preview_active"):
        _gate.begin_user_turn(text, scope_key=skey_gate, chat_id=chat_id, thread_id=thread_id_for(source), user_id=user_id_for(source))
        return None
    intent = await asyncio.to_thread(_decision.classify_busy_message, text, busy_phase)
    if intent == "stop_request":
        _status.suppress_slow_status(source)
        return {"action": "rewrite", "text": "/stop"}
    if intent == "status_checkin" and adapter is not None and chat_id:
        lang = _lang_for(source, event)
        live_detail = await asyncio.to_thread(_status.read_live_activity_progress, PROFILE_DIR)
        elapsed_str = _status.format_elapsed(busy_elapsed) if busy_elapsed >= 4.0 else ""
        raw_phase = (busy_phase or _i18n.status_steps(lang)[0]).rstrip(".… ")
        phase_clean = _status.strip_leading_emoji(raw_phase) or raw_phase
        if live_detail:
            notice = _i18n.t("busy_progress_detail", lang=lang, phase=phase_clean, detail=live_detail)
        elif elapsed_str:
            notice = _i18n.t("busy_progress_elapsed", lang=lang, phase=phase_clean, elapsed=elapsed_str)
        else:
            notice = _i18n.t("busy_progress_basic", lang=lang, phase=phase_clean)
        if not notice.startswith("⏳"):
            notice = f"⏳ {notice}"
        if await _status.send_non_disruptive_notice(adapter, chat_id, notice, metadata=metadata):
            return {"action": "skip"}
    return None


async def _dispatch_slash_command(
    gateway: Any,
    event: Any,
    source: Any,
    *,
    adapter: Any,
    chat_id: str,
    metadata: Any,
) -> dict[str, Any] | None:
    cmd = _command_name(event)
    if cmd in {"keys", "key", "apikey", "apikeys", "credits", "billing"}:
        _status.suppress_slow_status(source)
        return None
    handler = COMMAND_HANDLERS.get(cmd)
    if handler is None:
        return None
    _begin_turn_tracking(source, gateway=gateway)
    _status.suppress_slow_status(source)
    result: dict[str, Any] | None = None
    try:
        result = await handler(gateway, event, source, adapter=adapter, metadata=metadata)
        return result
    finally:
        if isinstance(result, dict) and result.get("action") == "rewrite":
            rewritten = str(result.get("text") or "")
            if rewritten.startswith("/"):
                _status.suppress_slow_status(source)
            else:
                if chat_id and rewritten:
                    LAST_USER_MSG[chat_id] = rewritten[:1000]
                _gate.begin_user_turn(
                    rewritten,
                    scope_key=scope_key_for(source),
                    chat_id=chat_id,
                    thread_id=thread_id_for(source),
                    user_id=user_id_for(source),
                )
                _status.clear_slow_status(source)
                _status.start_slow_status(source, metadata=metadata)
        else:
            _status.suppress_slow_status(source)


async def on_pre_gateway_dispatch(
    gateway: Any,
    event: Any = None,
    session_store: Any = None,
    **_kwargs: Any,
) -> dict[str, Any] | None:
    global LAST_ACTIVE_CHAT_ID
    if event is None or not is_upwork_profile(event, gateway):
        return None
    source = getattr(event, "source", None)
    if source is None or not is_authorized_source(gateway, source):
        return None

    _status.record_gateway_loop()
    _status.LAST_GATEWAY = gateway
    _patch_silent_reset_info(gateway)

    chat_id = chat_id_for(source)
    skey = session_key_for(source, gateway=gateway)
    LAST_ACTIVE_CHAT_ID = chat_id or LAST_ACTIVE_CHAT_ID
    text = _event_text(event)
    if chat_id:
        LAST_SOURCES[chat_id] = source
        LAST_SESSION_KEYS[chat_id] = skey
        _register_session_aliases(chat_id, skey, source, gateway, session_store=session_store)
        tg_lang = _i18n.extract_telegram_lang(event)
        if tg_lang:
            _status.CHAT_LANG_HINT.setdefault(chat_id, tg_lang)

    adapter = _resolve_adapter(gateway, source)
    metadata = _resolve_metadata(gateway, source)
    if adapter is not None:
        ensure_telegram_ux_hooks(adapter)
        install_callback_handler(adapter)
        _schedule_menu_sync(adapter)

    if _leak.is_stt_transcript_echo(text):
        return None

    oauth_res = await _maybe_handle_oauth_paste(
        text, source=source, event=event, adapter=adapter, chat_id=chat_id, metadata=metadata,
    )
    if oauth_res is not None:
        return oauth_res

    if text.startswith("/"):
        return await _dispatch_slash_command(
            gateway, event, source, adapter=adapter, chat_id=chat_id, metadata=metadata,
        )

    skey_gate = scope_key_for(source)
    busy_now, busy_phase, busy_elapsed = _status.get_active_busy_status(chat_id, gateway=gateway, source=source)
    if busy_now and text:
        return await _handle_busy_non_slash(
            text, gateway=gateway, event=event, source=source, adapter=adapter,
            chat_id=chat_id, skey_gate=skey_gate, busy_phase=busy_phase,
            busy_elapsed=busy_elapsed, metadata=metadata,
        )

    if chat_id and text:
        LAST_USER_MSG[chat_id] = text[:1000]
    _gate.begin_user_turn(text, scope_key=skey_gate, chat_id=chat_id, thread_id=thread_id_for(source), user_id=user_id_for(source))
    _begin_turn_tracking(source, gateway=gateway)
    _status.clear_slow_status(source)
    _status.start_slow_status(source, metadata=metadata)
    return None


def on_pre_llm_call(session_id: str = "", session_key: str = "", **_kwargs: Any) -> dict[str, str] | None:
    """Silently inject Tier-2 custom language preference when configured."""
    skey = str(session_key or "").strip()
    if skey and skey.startswith("agent:") and f":{UPWORK_PROFILE}:" not in skey:
        return None
    tier2 = _i18n.get_tier2_custom_lang(PROFILE_DIR)
    if tier2:
        return {
            "context": (
                f"Configured user language: {tier2}. Reply naturally in {tier2} "
                "unless the user writes in a different language."
            )
        }
    return None


def _extract_called_tools(tool_name: str, args: dict[str, Any] | None) -> list[str]:
    names: list[str] = []
    if tool_name == "tool_call" and isinstance(args, dict) and isinstance(args.get("calls"), list):
        for item in args["calls"]:
            if isinstance(item, dict) and item.get("name"):
                names.append(str(item["name"]))
    elif tool_name:
        names.append(tool_name)
    return names


def on_tool_start(
    tool_name: str = "",
    function_name: str = "",
    session_id: str = "",
    session_key: str = "",
    **_kwargs: Any,
) -> None:
    chat_id = chat_for_session(session_id, session_key) or LAST_ACTIVE_CHAT_ID
    if not chat_id:
        return
    _status.TURN_PHASE[chat_id] = "tools"
    _status.mark_tool_started(chat_id)
    tname = tool_name or function_name
    if tname:
        TURN_TOOLS.setdefault(chat_id, []).append(_gate.canonical_tool_name(tname))
        label = _status.tool_label_for(tname, chat_id)
        if label:
            _status.update_status_label(chat_id, label)
        else:
            _status.touch_status_activity(chat_id)


def on_post_tool_call(
    tool_name: str = "",
    function_name: str = "",
    args: dict[str, Any] | None = None,
    result: Any = None,
    status: str | None = None,
    session_id: str = "",
    session_key: str = "",
    **_kwargs: Any,
) -> None:
    chat_id = chat_for_session(session_id, session_key) or LAST_ACTIVE_CHAT_ID
    if not chat_id:
        return
    _status.TURN_PHASE[chat_id] = "tools"
    _status.mark_tool_finished(chat_id)
    tname = tool_name or function_name
    called = _extract_called_tools(tname, args)
    res_txt = result if isinstance(result, str) else json.dumps(result or {}, ensure_ascii=False)
    low_res = res_txt.lower()

    blocked = (status == "error") or ("blocked:" in low_res) or ("approval_required" in low_res) or ("preview" in low_res and "approve" in low_res and "blocked" in low_res)
    for name in called:
        if _gate.requires_confirmation(name, args if isinstance(args, dict) else None):
            if blocked:
                TURN_GATE_BLOCKED[chat_id] = True
            else:
                src = LAST_SOURCES.get(chat_id)
                skey_gate = scope_key_for(src) if src is not None else _gate.make_scope_key(chat_id=chat_id)
                sig = _gate.build_action_signature(name, args if isinstance(args, dict) else None)
                _gate.consume_approval(action_sig=sig, scope_key=skey_gate, chat_id=chat_id)


def on_post_llm_call(
    conversation_history: list[dict[str, Any]] | None = None,
    session_id: str = "",
    session_key: str = "",
    **_kwargs: Any,
) -> None:
    chat_id = chat_for_session(session_id, session_key) or LAST_ACTIVE_CHAT_ID
    if not chat_id:
        return
    if isinstance(conversation_history, list) and conversation_history:
        last_msg = conversation_history[-1]
        if isinstance(last_msg, dict) and last_msg.get("tool_calls"):
            for tc in last_msg.get("tool_calls") or []:
                fn_obj = tc.get("function") if isinstance(tc, dict) else None
                if isinstance(fn_obj, dict) and fn_obj.get("name"):
                    lbl = _status.tool_label_for(str(fn_obj["name"]), chat_id)
                    if lbl:
                        _status.update_status_label(chat_id, lbl)
            return
    _status.suppress_slow_status(chat_id)


def on_transform_llm_output(
    response_text: str = "",
    content: str = "",
    user_message: str = "",
    session_id: str = "",
    session_key: str = "",
    **_kwargs: Any,
) -> str | None:
    text = response_text if response_text else content
    if not isinstance(text, str) or not text:
        return None
    cid = chat_for_session(session_id, session_key) or LAST_ACTIVE_CHAT_ID
    umsg = user_message or (LAST_USER_MSG.get(cid, "") if cid else "")
    lang = _i18n.resolve_lang(_status.CHAT_LANG_HINT.get(cid, "") if cid else "")
    cleaned = _leak.sanitize_outbound_text(text, user_message=umsg, lang=lang)
    return cleaned if cleaned != text else None


def _reg_cmd_stub(desc: str):
    def _fn(*_args: Any, **_kwargs: Any) -> str:
        return desc

    return _fn


def register(ctx: Any) -> None:
    global CTX
    CTX = ctx
    for name, fn in (
        ("pre_gateway_dispatch", on_pre_gateway_dispatch),
        ("pre_llm_call", on_pre_llm_call),
        ("on_tool_start", on_tool_start),
        ("post_tool_call", on_post_tool_call),
        ("post_llm_call", on_post_llm_call),
    ):
        with contextlib.suppress(Exception):
            ctx.register_hook(name, fn)
    with contextlib.suppress(Exception):
        try:
            ctx.register_hook("transform_llm_output", on_transform_llm_output, hold_stream=True)
        except TypeError:
            ctx.register_hook("transform_llm_output", on_transform_llm_output)

    reg_tg = getattr(ctx, "register_telegram_handler", None)
    if callable(reg_tg):
        reg_tg(wire_telegram_ux)

    reg_cmd = getattr(ctx, "register_command", None)
    if callable(reg_cmd):
        for cmd_name, desc in _TELEGRAM_COMMANDS:
            if cmd_name not in _REGISTER_PLUGIN_COMMANDS:
                continue
            with contextlib.suppress(Exception):
                reg_cmd(cmd_name, _reg_cmd_stub(desc), description=desc)


__all__ = ["register", "sanitize_outbound_text", "wire_telegram_ux"]
