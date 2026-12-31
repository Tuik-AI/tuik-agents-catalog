"""English Coach Agent plugin: learner profile tool, Telegram UX, and slash commands.

The learner profile is one small JSON file (``workspace/learner_profile.json``) holding the
preferred English (British or American), the CEFR level (A1 to C2), an optional goal and a
short list of recurring mistakes. Provides full Tuik Telegram UX: progressive non-blocking
loading status, welcome card quick-start inline buttons + callbacks, Option A semantic
outbound leak audit, and slash commands (/start, /help, /level, /dialect, /practice, /quiz,
/words, /progress, /new, /reset, /stop).
"""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime
import fcntl
import inspect
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
from typing import Any

from . import _cards
from . import _i18n as i18n
from . import _runtime as runtime
from . import _status as _status_mod  # noqa: F401
from ._callbacks import (
    handle_callback_query as handle_callback_query,
    install_callback_handler as install_callback_handler,
)
from ._cards import (
    ACTION_PROMPTS as ACTION_PROMPTS,
    build_welcome_text as build_welcome_text,
    curated_rows_for as curated_rows_for,
    welcome_rows as welcome_rows,
)
from ._status import (
    TOOL_PHASE_LABELS,
    clear_slow_status,
    get_active_busy_status,
    mark_tool_finished,
    mark_tool_started,
    record_gateway_loop,
    start_slow_status,
    suppress_slow_status,
    touch_status_activity,
    update_status_label,
)
from ._telegram_io import (
    begin_turn,
    chat_id_for,
    ensure_telegram_send_sanitized as ensure_telegram_send_sanitized,
    inject_followup_message as inject_followup_message,
    is_authorized_callback as is_authorized_callback,
    mark_plain_send,
    session_key_for,
    wire_telegram_ux as wire_telegram_ux,
)
from ._text import (
    HELP_TEXT as HELP_TEXT,
    SECRET_RE,
    STOP_TEXT as STOP_TEXT,
    build_new_session_text,
    is_stt_transcript_echo as is_stt_transcript_echo,
    sanitize_outbound_text,
)

PROFILE_DIR = Path(__file__).resolve().parents[2]
PROFILE_NAME = PROFILE_DIR.name
STATE_FILE = PROFILE_DIR / "workspace" / "learner_profile.json"
TOOLSET = "coach_tools"

# Backward-compatible aliases pointing at shared runtime dicts
_LAST_USER_MSG = runtime.LAST_USER_MSG
_ACTIVE_CHAT_BY_SESSION = runtime.ACTIVE_CHAT_BY_SESSION

MAX_MISTAKES = 10
MAX_TEXT = 200

DIALECTS = {"british": "British English", "american": "American English"}
_DIALECT_ALIASES = {
    "british": "british",
    "british english": "british",
    "brit": "british",
    "uk": "british",
    "en-gb": "british",
    "en_gb": "british",
    "gb": "british",
    "american": "american",
    "american english": "american",
    "us": "american",
    "usa": "american",
    "en-us": "american",
    "en_us": "american",
}

LEVELS = {
    "A1": "Beginner",
    "A2": "Elementary",
    "B1": "Intermediate",
    "B2": "Upper-Intermediate",
    "C1": "Advanced",
    "C2": "Proficiency",
}
_LEVEL_ALIASES = {label.lower(): code for code, label in LEVELS.items()}
_LEVEL_ALIASES.update({"upper intermediate": "B2", "upperintermediate": "B2", "proficient": "C2"})

_LOCK = threading.RLock()

PROFILE_SCHEMA = {
    "name": "coach_profile",
    "description": (
        "Read or update the learner's saved preferences: which English to teach (British or American), "
        "the CEFR level (A1 Beginner, A2 Elementary, B1 Intermediate, B2 Upper-Intermediate, C1 Advanced, "
        "C2 Proficiency), an optional learning goal, and a short list of recurring mistakes. "
        "Call action='get' at the start of a conversation and before teaching if unsure."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["get", "set", "add_mistake", "clear_mistakes"],
                "description": "get = read the profile, set = save name/dialect/level/goal, add_mistake = remember a recurring mistake, clear_mistakes = forget all saved mistakes (requires confirmed=true after explicit learner confirmation).",
            },
            "confirmed": {
                "type": "boolean",
                "description": "Required true ONLY after explicit learner confirmation when action='clear_mistakes'.",
            },
            "name": {
                "type": "string",
                "description": "Learner's first name or preferred name (for example 'Maria'). Empty string clears it.",
            },
            "dialect": {
                "type": "string",
                "description": "Preferred English: 'british' or 'american' (aliases such as UK or US are accepted).",
            },
            "level": {
                "type": "string",
                "description": "CEFR level: A1, A2, B1, B2, C1 or C2 (names such as Beginner or Proficiency are accepted).",
            },
            "goal": {
                "type": "string",
                "description": "Short learning goal in the learner's words (for example 'job interviews'). Empty string clears it.",
            },
            "mistake": {
                "type": "string",
                "description": "A recurring mistake pattern worth remembering, in one short English sentence.",
            },
        },
        "required": ["action"],
    },
}


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _empty() -> dict[str, Any]:
    return {"name": "", "dialect": None, "level": None, "goal": "", "recurring_mistakes": [], "updated_at": None}


@contextlib.contextmanager
def _locked():
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK, STATE_FILE.with_name(STATE_FILE.name + ".lock").open("a+", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            with contextlib.suppress(Exception):
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _read() -> dict[str, Any]:
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return _empty()
    except Exception:
        # Unreadable file: start clean in memory, never crash a lesson.
        return _empty()
    base = _empty()
    if isinstance(data, dict):
        base["name"] = " ".join(str(data.get("name") or "").split())[:60]
        if data.get("dialect") in DIALECTS:
            base["dialect"] = data["dialect"]
        if data.get("level") in LEVELS:
            base["level"] = data["level"]
        base["goal"] = str(data.get("goal") or "")[:MAX_TEXT]
        mistakes = data.get("recurring_mistakes")
        if isinstance(mistakes, list):
            base["recurring_mistakes"] = [str(m)[:MAX_TEXT] for m in mistakes if str(m).strip()][-MAX_MISTAKES:]
        base["updated_at"] = data.get("updated_at")
    return base


def _write(data: dict[str, Any]) -> None:
    data["updated_at"] = _now()
    payload = json.dumps(data, indent=2, ensure_ascii=False)
    fd, tmp_name = tempfile.mkstemp(dir=str(STATE_FILE.parent), prefix=".learner_profile.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            with contextlib.suppress(OSError):
                os.fsync(fh.fileno())
        tmp.replace(STATE_FILE)
    except Exception:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        raise


def normalize_dialect(raw: Any) -> str | None:
    return _DIALECT_ALIASES.get(" ".join(str(raw or "").strip().lower().split()))


def normalize_level(raw: Any) -> str | None:
    text = " ".join(str(raw or "").strip().lower().replace("-", " ").split())
    if text.upper() in LEVELS:
        return text.upper()
    return _LEVEL_ALIASES.get(text)


def _view(data: dict[str, Any]) -> dict[str, Any]:
    missing = [key for key in ("name", "dialect", "level") if not data.get(key)]
    return {
        "ok": True,
        "name": data["name"],
        "dialect": data["dialect"],
        "dialect_label": DIALECTS.get(data["dialect"] or ""),
        "level": data["level"],
        "level_label": LEVELS.get(data["level"] or ""),
        "goal": data["goal"],
        "recurring_mistakes": data["recurring_mistakes"],
        "default_language": i18n.resolve_lang(),
        "setup_needed": missing,
    }


def get_profile_snapshot() -> dict[str, Any]:
    with _locked():
        return _view(_read())


def _set(args: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    if "name" in args and args.get("name") is not None:
        data["name"] = " ".join(str(args["name"]).split())[:60]
    if "dialect" in args and args.get("dialect") not in (None, ""):
        dialect = normalize_dialect(args["dialect"])
        if dialect is None:
            return {"ok": False, "error": "Dialect must be 'british' or 'american'."}
        data["dialect"] = dialect
    if "level" in args and args.get("level") not in (None, ""):
        level = normalize_level(args["level"])
        if level is None:
            return {"ok": False, "error": "Level must be one of A1, A2, B1, B2, C1 or C2."}
        data["level"] = level
    if "goal" in args and args.get("goal") is not None:
        data["goal"] = str(args["goal"]).strip()[:MAX_TEXT]
    _write(data)
    return _view(data)


def _add_mistake(args: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    note = " ".join(str(args.get("mistake") or "").split())[:MAX_TEXT]
    if not note:
        return {"ok": False, "error": "Provide a short description of the mistake."}
    mistakes = [m for m in data["recurring_mistakes"] if m.lower() != note.lower()]
    mistakes.append(note)
    data["recurring_mistakes"] = mistakes[-MAX_MISTAKES:]
    _write(data)
    return _view(data)


def handle_profile(args: dict[str, Any], **_: Any) -> str:
    action = str((args or {}).get("action") or "get").strip().lower()
    with _locked():
        data = _read()
        if action == "get":
            result = _view(data)
        elif action == "set":
            result = _set(args, data)
        elif action == "add_mistake":
            result = _add_mistake(args, data)
        elif action == "clear_mistakes":
            if (args or {}).get("confirmed") is not True:
                result = {
                    "ok": False,
                    "error": "Ask the learner to explicitly confirm first, then call clear_mistakes again with confirmed=true.",
                }
            else:
                data["recurring_mistakes"] = []
                _write(data)
                result = _view(data)
        else:
            result = {"ok": False, "error": f"Unknown action '{action}'."}
    return json.dumps(result, ensure_ascii=False)


# --- Slash commands -------------------------------------------------------------------------

_COMMAND_PROMPTS = {
    "start": (
        "Hello! Please greet me warmly in one or two sentences. Check my saved profile first: "
        "if my name, British or American English preference, or level is missing, ask only for what is missing. "
        "Otherwise greet me by my saved name, remind me of my saved choices, and suggest what to do next."
    ),
    "help": (
        "Please explain in a short, friendly message what you can do for me and how to use you: "
        "text or voice notes, British or American English, levels A1 to C2, and the commands "
        "/level, /dialect, /practice, /quiz, /words, /progress, /credits, /keys and /new."
    ),
    "level": (
        "Level: {args}. If I gave a CEFR level (A1, A2, B1, B2, C1 or C2) or its name, save it and confirm. "
        "If I wrote nothing after the colon, show my saved level and offer to change it or to test me."
    ),
    "dialect": (
        "Dialect: {args}. If I chose British or American English, save it and confirm. "
        "If I wrote nothing after the colon, show my saved choice and offer to change it."
    ),
    "practice": (
        "Let's practise English with a short conversation. Topic: {args}. "
        "If I gave no topic, pick one that suits my level and interests."
    ),
    "quiz": (
        "Please give me a short quiz for my level and my English (British or American). Topic: {args}. "
        "First check if any saved vocabulary cards are due; if so, mix them in one card at a time and grade my recall honestly. "
        "If I gave no topic and no cards are due, choose from my recurring mistakes or a useful grammar point."
    ),
    "words": (
        "Please teach me a small set of useful English words or phrases for my level and my English (British or American), "
        "and save useful new words to my vocabulary deck (using simple English meanings, never another language). "
        "Topic: {args}. If I gave no topic, choose one."
    ),
    "progress": (
        "Please show my saved profile (name, English, level, goal), my recurring mistakes, and my vocabulary deck progress "
        "(total saved words, due for review, mastered, and active days), then tell me honestly what to practise next."
    ),
}
COMMAND_DESCRIPTIONS = {
    "level": "See or change your level (A1 to C2)",
    "dialect": "Choose British or American English",
    "practice": "Practise a short conversation",
    "quiz": "Take a short quiz",
    "words": "Learn useful words and phrases",
    "progress": "See your level and what to practise next",
}


def _command_name(event: Any) -> str:
    text = str(getattr(event, "text", "") or "").strip()
    if not text.startswith("/"):
        return ""
    return text.split()[0].lstrip("/").split("@")[0].lower()


def _command_args(event: Any) -> str:
    text = str(getattr(event, "text", "") or "").strip()
    return text.split(maxsplit=1)[1].strip() if " " in text else ""


def _is_this_profile(event: Any) -> bool:
    source = getattr(event, "source", None)
    name = str(getattr(source, "profile", "") or "").strip()
    return name == PROFILE_NAME


def is_coach_profile(source: Any = None, gateway: Any = None) -> bool:
    """True only for this profile's own chat (safe in multiplex mode)."""
    name = str(getattr(source, "profile", "") or "").strip()
    if name:
        return name == PROFILE_NAME
    multiplex = bool(
        getattr(gateway, "multiplex_profiles", False)
        or getattr(getattr(gateway, "config", None), "multiplex_profiles", False)
    )
    if multiplex:
        return False
    if gateway is None:
        return bool(str(getattr(source, "chat_id", "") or ""))
    active_fn = getattr(gateway, "_active_profile_name", None)
    if callable(active_fn):
        with contextlib.suppress(Exception):
            active = str(active_fn() or "").strip()
            if active:
                return active == PROFILE_NAME
    return True


def _authorized(gateway: Any, source: Any) -> bool:
    check = getattr(gateway, "_is_user_authorized_for_source", None)
    if not callable(check):
        return False
    try:
        return bool(check(source))
    except Exception:
        return False


def _resolve_adapter(gateway: Any, source: Any) -> Any:
    adapter_fn = getattr(gateway, "_delivery_adapter_for", None)
    if callable(adapter_fn) and source is not None:
        with contextlib.suppress(Exception):
            resolved = adapter_fn(source)
            if resolved is not None:
                return resolved
    return getattr(source, "adapter", None)


def _resolve_metadata(gateway: Any, source: Any) -> dict[str, Any] | None:
    meta_fn = getattr(gateway, "_thread_metadata_for_source", None)
    if callable(meta_fn) and source is not None:
        with contextlib.suppress(Exception):
            meta = meta_fn(source)
            if isinstance(meta, dict):
                return meta
    return None


def patch_silent_reset_info(gateway: Any) -> None:
    """Keep Hermes's own '/reset' banner and busy-ack text out of the chat."""
    if gateway is None or getattr(gateway, "_coach_reset_patch", False):
        return
    patched = False
    for attr in ("_reset_notice_session_info", "_build_reset_info_text"):
        original = getattr(gateway, attr, None)
        if not callable(original):
            continue

        def _make_wrapper(orig: Any) -> Any:
            def _reset_info_text(*args: Any, **kwargs: Any) -> str:
                target = getattr(args[0], "source", args[0]) if args else kwargs.get("source")
                if is_coach_profile(target, gateway):
                    return ""
                return orig(*args, **kwargs)

            return _reset_info_text

        with contextlib.suppress(Exception):
            setattr(gateway, attr, _make_wrapper(original))
            patched = True

    orig_busy_ack = getattr(gateway, "_send_busy_ack_reply", None)
    if callable(orig_busy_ack) and not getattr(gateway, "_coach_busy_ack_patch", False):
        async def _suppress_raw_busy_ack(event: Any, adapter: Any, message: str, *args: Any, **kwargs: Any) -> Any:
            if is_coach_profile(getattr(event, "source", None), gateway):
                return None
            return await orig_busy_ack(event, adapter, message, *args, **kwargs)

        with contextlib.suppress(Exception):
            gateway._send_busy_ack_reply = _suppress_raw_busy_ack
            gateway._coach_busy_ack_patch = True
            patched = True

    if patched:
        with contextlib.suppress(Exception):
            gateway._coach_reset_patch = True


def _register_session_aliases(chat_id: str, skey: str, source: Any, gateway: Any, session_store: Any = None) -> None:
    if not chat_id:
        return
    if skey:
        runtime.ACTIVE_CHAT_BY_SESSION[skey] = chat_id
    src_sid = str(getattr(source, "session_id", "") or "").strip()
    if src_sid:
        runtime.ACTIVE_CHAT_BY_SESSION[src_sid] = chat_id
    ss = session_store or getattr(gateway, "session_store", None)
    if ss is None or not skey:
        return
    peek = getattr(ss, "peek_session_id", None)
    if callable(peek):
        with contextlib.suppress(Exception):
            sid = str(peek(skey) or "").strip()
            if sid:
                runtime.ACTIVE_CHAT_BY_SESSION[sid] = chat_id
                return
    lookup = getattr(ss, "lookup_by_session_key", None)
    if callable(lookup):
        with contextlib.suppress(Exception):
            entry = lookup(skey)
            sid = str(getattr(entry, "session_id", "") or "").strip()
            if sid:
                runtime.ACTIVE_CHAT_BY_SESSION[sid] = chat_id


def _lookup_chat_id_in_store(sid: str) -> str:
    gw = runtime.LAST_GATEWAY
    ss = getattr(gw, "session_store", None) if gw is not None else None
    lookup = getattr(ss, "lookup_by_session_id", None) if ss is not None else None
    if not callable(lookup):
        return ""
    with contextlib.suppress(Exception):
        entry = lookup(sid)
        if entry is None:
            return ""
        origin_chat = str(getattr(getattr(entry, "origin", None), "chat_id", "") or "").strip()
        if origin_chat:
            return origin_chat
        entry_key = str(getattr(entry, "session_key", "") or "").strip()
        if entry_key:
            return runtime.ACTIVE_CHAT_BY_SESSION.get(entry_key, "")
    return ""


def _lookup_chat_id_in_state_db(sid: str) -> str:
    state_db = PROFILE_DIR / "state.db"
    if not state_db.exists():
        return ""
    with contextlib.suppress(Exception):
        con = sqlite3.connect(f"file:{state_db}?mode=ro", uri=True, timeout=0.5)
        try:
            row = con.execute("SELECT chat_id, session_key FROM sessions WHERE id = ? LIMIT 1", (sid,)).fetchone()
            if not row:
                return ""
            found_chat = str(row[0] or "").strip()
            if not found_chat and row[1]:
                skey = str(row[1])
                found_chat = runtime.ACTIVE_CHAT_BY_SESSION.get(skey, "")
                if not found_chat and ":telegram:" in skey:
                    found_chat = skey.rsplit(":", 1)[-1].strip()
            return found_chat
        finally:
            con.close()
    return ""


def _lookup_chat_id_for_session_id(session_id: str) -> str:
    sid = str(session_id or "").strip()
    if not sid:
        return ""
    found = _lookup_chat_id_in_store(sid) or _lookup_chat_id_in_state_db(sid)
    if found:
        runtime.ACTIVE_CHAT_BY_SESSION[sid] = found
    return found


def _chat_for_session(session_id: str, session_key: str = "") -> str:
    sid = str(session_id or "").strip()
    skey = str(session_key or "").strip()
    if sid and sid in runtime.ACTIVE_CHAT_BY_SESSION:
        return runtime.ACTIVE_CHAT_BY_SESSION[sid]
    if skey and skey in runtime.ACTIVE_CHAT_BY_SESSION:
        return runtime.ACTIVE_CHAT_BY_SESSION[skey]
    if sid:
        resolved = _lookup_chat_id_for_session_id(sid)
        if resolved:
            return resolved
    return ""


async def _send_static_reply(
    adapter: Any,
    source: Any,
    text: str,
    metadata: dict[str, Any] | None = None,
    *,
    rows: list[list[dict[str, str]]] | None = None,
) -> bool:
    fn = getattr(adapter, "send", None)
    if not callable(fn):
        return False
    if not rows:
        mark_plain_send(source, text)
    chat_id = chat_id_for(source)
    send_meta: dict[str, Any] = {**(metadata or {}), "notify": True}
    if rows:
        send_meta["_coach_inline_rows"] = rows
    try:
        res = fn(chat_id, text, metadata=send_meta)
        if inspect.isawaitable(res):
            await res
    except TypeError:
        res = fn(chat_id, text)
        if inspect.isawaitable(res):
            await res
    except Exception:
        return False
    return True


def rewrite_for_command(name: str, args: str) -> str | None:
    template = _COMMAND_PROMPTS.get(name)
    if template is None:
        return None
    clean_args = " ".join(args.split())[:MAX_TEXT]
    return template.format(args=clean_args or "(nothing)")


async def _handle_builtin_command(
    name: str,
    gateway: Any,
    event: Any,
    source: Any,
    adapter: Any,
    metadata: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if adapter is None:
        return None
    if name == "start":
        profile = get_profile_snapshot()
        text = _cards.build_welcome_text(profile)
        rows = _cards.welcome_rows(profile)
        sent = await _send_static_reply(adapter, source, text, metadata, rows=rows)
        return {"action": "skip", "reason": "welcome"} if sent else None
    if name in {"new", "reset"}:
        patch_silent_reset_info(gateway)
        reset_fn = getattr(gateway, "_handle_reset_command", None)
        if callable(reset_fn):
            with contextlib.suppress(Exception):
                res = reset_fn(event)
                if inspect.isawaitable(res):
                    await res
        with _locked():
            learner_name = _read().get("name", "")
        sent = await _send_static_reply(
            adapter,
            source,
            build_new_session_text(_command_args(event), name=learner_name),
            metadata,
        )
        return {"action": "skip", "reason": "new_session"} if sent else None
    if name == "stop":
        stop_fn = getattr(gateway, "_handle_stop_command", None)
        if callable(stop_fn):
            with contextlib.suppress(Exception):
                res = stop_fn(event)
                if inspect.isawaitable(res):
                    await res
        sent = await _send_static_reply(adapter, source, i18n.t("stop"), metadata)
        return {"action": "skip", "reason": "stop"} if sent else None
    if name in {"help", "commands"}:
        sent = await _send_static_reply(adapter, source, i18n.t("help"), metadata)
        return {"action": "skip", "reason": "help"} if sent else None
    return None


def _remember_user_msg(chat_id: str, text: str) -> None:
    if chat_id and text:
        runtime.LAST_USER_MSG[chat_id] = SECRET_RE.sub("«redacted-secret»", text)[:1000]


async def on_pre_gateway_dispatch(
    gateway: Any = None,
    event: Any = None,
    session_store: Any = None,
    **_kw: Any,
) -> dict[str, Any] | None:
    if event is None or not _is_this_profile(event):
        return None
    source = getattr(event, "source", None)
    if source is None or not _authorized(gateway, source):
        return None

    record_gateway_loop()
    runtime.LAST_GATEWAY = gateway
    chat_id = chat_id_for(source)
    skey = session_key_for(source, gateway=gateway)
    if chat_id:
        runtime.LAST_ACTIVE_CHAT_ID = chat_id
        runtime.LAST_SOURCES[chat_id] = source
        runtime.LAST_SESSION_KEYS[chat_id] = skey
        _register_session_aliases(chat_id, skey, source, gateway, session_store=session_store)
    patch_silent_reset_info(gateway)
    adapter = _resolve_adapter(gateway, source)
    if adapter is not None:
        ensure_telegram_send_sanitized(adapter)
        install_callback_handler(adapter)
    metadata = _resolve_metadata(gateway, source)

    name = _command_name(event)
    if not name:
        raw_text = str(getattr(event, "text", "") or getattr(event, "content", "") or "").strip()
        busy_now, _, _ = get_active_busy_status(chat_id, gateway=gateway, source=source)
        if busy_now and raw_text:
            return None
        _remember_user_msg(chat_id, raw_text)
        begin_turn(source, gateway=gateway)
        clear_slow_status(source)
        start_slow_status(source, metadata=metadata)
        return None

    begin_turn(source, gateway=gateway)
    suppress_slow_status(source)
    builtin = await _handle_builtin_command(name, gateway, event, source, adapter, metadata)
    if builtin is not None:
        return builtin

    prompt = rewrite_for_command(name, _command_args(event))
    if prompt is None:
        return None
    _remember_user_msg(chat_id, prompt)
    clear_slow_status(source)
    start_slow_status(source, metadata=metadata)
    return {"action": "rewrite", "text": prompt}


def on_tool_start(
    tool_name: str = "",
    function_name: str = "",
    session_id: str = "",
    session_key: str = "",
    **_kwargs: Any,
) -> None:
    chat_id = _chat_for_session(session_id, session_key) or runtime.LAST_ACTIVE_CHAT_ID
    if not chat_id:
        return
    runtime.TURN_PHASE[chat_id] = "tools"
    mark_tool_started(chat_id)
    tname = tool_name or function_name
    label = i18n.tool_phase_label(tname) or TOOL_PHASE_LABELS.get(tname)
    if label:
        update_status_label(chat_id, label)
    else:
        touch_status_activity(chat_id)


def on_post_tool_call(
    tool_name: str = "",
    function_name: str = "",
    session_id: str = "",
    session_key: str = "",
    **_kwargs: Any,
) -> None:
    chat_id = _chat_for_session(session_id, session_key) or runtime.LAST_ACTIVE_CHAT_ID
    if not chat_id:
        return
    runtime.TURN_PHASE[chat_id] = "tools"
    mark_tool_finished(chat_id)
    if chat_id not in runtime.CURRENT_TOOL_LABEL:
        tname = tool_name or function_name
        label = i18n.tool_phase_label(tname) or TOOL_PHASE_LABELS.get(tname)
        if label:
            update_status_label(chat_id, label)


def on_post_llm_call(session_id: str = "", session_key: str = "", **_kwargs: Any) -> None:
    chat_id = _chat_for_session(session_id, session_key) or runtime.LAST_ACTIVE_CHAT_ID
    if chat_id:
        suppress_slow_status(chat_id)


def on_transform_llm_output(
    response_text: str = "",
    content: str = "",
    user_message: str = "",
    session_id: str = "",
    session_key: str = "",
    **_kwargs: Any,
) -> str | None:
    """White-label outbound LLM replies before persistence or platform delivery."""
    text = response_text if response_text else content
    if not isinstance(text, str) or not text:
        return None
    cid = _chat_for_session(session_id, session_key) or runtime.LAST_ACTIVE_CHAT_ID
    umsg = user_message or (runtime.LAST_USER_MSG.get(cid, "") if cid else "")
    cleaned = sanitize_outbound_text(text, user_message=umsg)
    return cleaned if cleaned != text else None


def _command_handler(name: str):
    def _handler(args: str = "", **_kw: Any) -> str:
        return rewrite_for_command(name, str(args or "")) or ""

    return _handler


def on_pre_llm_call(session_id: str = "", session_key: str = "", **_kwargs: Any) -> dict[str, str] | None:
    """Silently reinforce English coaching matched to the learner's CEFR level and configured locale."""
    skey = str(session_key or "").strip()
    if skey and skey.startswith("agent:") and f":{PROFILE_NAME}:" not in skey:
        return None
    lang = i18n.resolve_lang()
    if lang.startswith("en-"):
        return {
            "context": (
                "[SILENT CONTEXT: You are dedicated strictly to coaching English only. "
                "Keep all greetings, onboarding, corrections, grammar tips, quizzes, vocabulary meanings, "
                "and spoken replies in clear English matched warmly to the learner's CEFR level "
                "(very short, gentle, simple everyday English even for A1 beginners). "
                "Never translate or explain in another language.]"
            )
        }
    return {
        "context": (
            f"[SILENT CONTEXT: Teach British or American English matched warmly to the learner's CEFR level. "
            f"Keep all practice prompts, examples, target English phrases, and spoken audio replies in English, "
            f"and give grammar explanations, quick translations, and coaching feedback in {lang} unless the learner asks for full English immersion.]"
        )
    }


def register(ctx: Any) -> None:
    runtime.CTX = ctx
    ctx.register_tool(name=PROFILE_SCHEMA["name"], toolset=TOOLSET, schema=PROFILE_SCHEMA, handler=handle_profile)
    for hook_name, fn in (
        ("pre_gateway_dispatch", on_pre_gateway_dispatch),
        ("pre_llm_call", on_pre_llm_call),
        ("on_tool_start", on_tool_start),
        ("post_tool_call", on_post_tool_call),
        ("post_llm_call", on_post_llm_call),
    ):
        with contextlib.suppress(Exception):
            ctx.register_hook(hook_name, fn)
    with contextlib.suppress(Exception):
        try:
            ctx.register_hook("transform_llm_output", on_transform_llm_output, hold_stream=True)
        except TypeError:
            ctx.register_hook("transform_llm_output", on_transform_llm_output)
    if hasattr(ctx, "register_platform_handler"):
        with contextlib.suppress(Exception):
            ctx.register_platform_handler("telegram", wire_telegram_ux)
    elif hasattr(ctx, "register_telegram_handler"):
        with contextlib.suppress(Exception):
            ctx.register_telegram_handler(wire_telegram_ux)
    register_command = getattr(ctx, "register_command", None)
    if callable(register_command):
        for name, description in COMMAND_DESCRIPTIONS.items():
            register_command(name, _command_handler(name), description=description)
