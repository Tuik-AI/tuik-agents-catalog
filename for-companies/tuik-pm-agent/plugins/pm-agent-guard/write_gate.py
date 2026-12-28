"""Turn- and scope-isolated Notion write confirmation gate, preview field extractor, and duplicate guard."""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import importlib
import importlib.util
import json
import logging
import os
import re
import sqlite3
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def _load_i18n() -> Any:
    if __package__:
        with contextlib.suppress(Exception):
            return importlib.import_module("._i18n", package=__package__)
    tag = hashlib.sha256(str(Path(__file__).resolve().parent).encode("utf-8")).hexdigest()[:12]
    mod_name = f"pm_guard_{tag}_i18n"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, Path(__file__).with_name("_i18n.py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load sibling module _i18n")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_i18n = _load_i18n()

_WRITE_CONFIRM_MSG = (
    "Before writing to Notion, show the full preview card to the user first and wait for them "
    "to click the Confirm button (or reply to confirm)."
)

PROFILE_HOME = Path(__file__).resolve().parents[2]
GATE_FILE = PROFILE_HOME / "workspace" / "write_gate.json"
STATE_DB_FILE = PROFILE_HOME / "state.db"
DUPLICATE_WINDOW_SEC = 15 * 60
MAX_SCOPES = 128
MAX_SESSION_SCOPES = 256
DEFAULT_SCOPE = "__default__"

_PREVIEW_FIELD_RE = re.compile(r"^\s*(?:[-•]\s+|\*\s+)?\*{1,2}([^*:\n]{1,40}):\*{1,2}\s*(.+?)\s*$")
_ALT_FIELD_RE = re.compile(r"^\s*(?:[-•]\s+|\*\s+)?\*{1,2}([^*:\n]{1,40})\*{1,2}:\s*(.+?)\s*$")


def _default_scope_state() -> dict[str, Any]:
    return {
        "current_turn_seq": 0,
        "preview_turn_seq": 0,
        "preview_active": False,
        "preview_kind": "",
        "preview_fields": {},
        "preview_summary": "",
        "preview_thread_key": "",
        "button_approved": False,
        "turn_confirmed": False,
        "last_user_text": "",
        "recent_creates": [],
        "updated_at": 0.0,
    }


def _default_root() -> dict[str, Any]:
    return {
        "version": 2,
        "enforced": True,
        "active_scope": "",
        "session_scopes": {},
        "scopes": {},
        "updated_at": 0.0,
    }


def _default_state() -> dict[str, Any]:
    """Legacy single-scope view shape (includes top-level `enforced`)."""
    return {"enforced": True, **_default_scope_state()}


def make_scope_key(
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    *,
    thread_key: str = "",
    scope_key: str = "",
) -> str:
    """Build a canonical per-(chat_id, thread_ts, user_id) scope key."""
    if scope_key and scope_key.strip():
        return scope_key.strip()
    cid = str(chat_id or "").strip()
    tts = str(thread_ts or "").strip()
    uid = str(user_id or "").strip()
    if cid or tts or uid:
        return f"{cid}:{tts}:{uid}"
    tkey = str(thread_key or "").strip()
    if tkey:
        parts = tkey.split(":")
        if len(parts) == 2:
            return f"{parts[0]}:{parts[1]}:"
        return tkey
    return DEFAULT_SCOPE


def _has_explicit_scope(
    *,
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    thread_key: str = "",
    scope_key: str = "",
) -> bool:
    return bool(
        (scope_key or "").strip()
        or (chat_id or "").strip()
        or (str(thread_ts or "").strip())
        or (user_id or "").strip()
        or (thread_key or "").strip()
    )


def _excerpt_head_tail(text: str, *, head: int = 1000, tail: int = 800) -> str:
    s = (text or "").strip()
    if len(s) <= head + tail:
        return s
    omitted = len(s) - (head + tail)
    return f"{s[:head]}\n\n[... {omitted} chars omitted ...]\n\n{s[-tail:]}"


def _lock_path(path: Path) -> Path:
    return path.with_suffix(path.suffix + ".lock")


@contextlib.contextmanager
def _file_lock(path: Path, *, exclusive: bool = True) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    lpath = _lock_path(path)
    with open(lpath, "a+", encoding="utf-8") as fh:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
            yield
        finally:
            with contextlib.suppress(OSError):
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _normalize_root(raw: Any) -> dict[str, Any]:
    """Upgrade a v1 flat gate dict or partial v2 dict into canonical v2 structure."""
    if not isinstance(raw, dict):
        return _default_root()
    if isinstance(raw.get("scopes"), dict):
        scopes: dict[str, dict[str, Any]] = {}
        for k, v in raw["scopes"].items():
            if isinstance(k, str) and isinstance(v, dict):
                scopes[k] = {**_default_scope_state(), **v}
        session_scopes = {
            str(k): str(v)
            for k, v in (raw.get("session_scopes") or {}).items()
            if isinstance(k, str) and isinstance(v, str) and k and v
        } if isinstance(raw.get("session_scopes"), dict) else {}
        return {
            "version": 2,
            "enforced": raw.get("enforced", True) is not False,
            "active_scope": str(raw.get("active_scope") or ""),
            "session_scopes": session_scopes,
            "scopes": scopes,
            "updated_at": float(raw.get("updated_at") or 0.0),
        }

    # Legacy v1 flat format
    legacy_scope = make_scope_key(
        thread_key=str(raw.get("active_thread_key") or raw.get("preview_thread_key") or "")
    )
    entry = {**_default_scope_state(), **{k: v for k, v in raw.items() if k in _default_scope_state()}}
    root = _default_root()
    root["enforced"] = raw.get("enforced", True) is not False
    root["active_scope"] = legacy_scope
    root["scopes"][legacy_scope] = entry
    root["updated_at"] = float(raw.get("updated_at") or 0.0)
    return root


def _read_root_unlocked(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    """Read raw JSON without locking. Returns (root, error_kind) where error_kind is 'missing'|'corrupt'|None."""
    if not path.exists():
        return None, "missing"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None, "corrupt"
    if not isinstance(raw, dict):
        return None, "corrupt"
    return _normalize_root(raw), None


def _prune_root(root: dict[str, Any]) -> None:
    scopes = root.get("scopes")
    if isinstance(scopes, dict) and len(scopes) > MAX_SCOPES:
        ordered = sorted(
            scopes.items(),
            key=lambda kv: float((kv[1] or {}).get("updated_at") or 0.0),
        )
        for k, _ in ordered[: len(scopes) - MAX_SCOPES]:
            scopes.pop(k, None)
    sess = root.get("session_scopes")
    if isinstance(sess, dict) and len(sess) > MAX_SESSION_SCOPES:
        for k in list(sess.keys())[: len(sess) - MAX_SESSION_SCOPES]:
            sess.pop(k, None)


def _write_root_unlocked(path: Path, root: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    root["version"] = 2
    root["updated_at"] = time.time()
    _prune_root(root)
    payload = json.dumps(root, ensure_ascii=False, indent=2)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        with contextlib.suppress(OSError):
            os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
    except Exception:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def _lookup_scope_from_state_db(
    session_id: str = "",
    conversation_id: str = "",
    *,
    state_db: Path | None = None,
) -> str:
    """Resolve a session_id/conversation_id to (chat_id, thread_id, user_id) from Hermes state.db (read-only)."""
    db_path = state_db or STATE_DB_FILE
    candidates = [s.strip() for s in (session_id, conversation_id) if (s or "").strip()]
    if not candidates or not db_path.exists():
        return ""
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=0.5)
        try:
            for sid in dict.fromkeys(candidates):
                row = con.execute(
                    "SELECT chat_id, thread_id, user_id FROM sessions WHERE id = ? LIMIT 1",
                    (sid,),
                ).fetchone()
                if row and (row[0] or row[2]):
                    return make_scope_key(
                        chat_id=str(row[0] or ""),
                        thread_ts=str(row[1] or ""),
                        user_id=str(row[2] or ""),
                    )
        finally:
            con.close()
    except Exception:
        return ""
    return ""


def _resolve_scope_for_read(
    root: dict[str, Any],
    *,
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    thread_key: str = "",
    scope_key: str = "",
    session_id: str = "",
    conversation_id: str = "",
    state_db: Path | None = None,
) -> str | None:
    """Resolve which scope to read. Returns None when a session_id was supplied but maps nowhere (fail-closed)."""
    if _has_explicit_scope(
        chat_id=chat_id, thread_ts=thread_ts, user_id=user_id, thread_key=thread_key, scope_key=scope_key
    ):
        return make_scope_key(
            chat_id=chat_id, thread_ts=thread_ts, user_id=user_id, thread_key=thread_key, scope_key=scope_key
        )
    sess_map = root.get("session_scopes") or {}
    for sid in (session_id, conversation_id):
        s = (sid or "").strip()
        if s and s in sess_map:
            return str(sess_map[s])
    if (session_id or "").strip() or (conversation_id or "").strip():
        db_scope = _lookup_scope_from_state_db(session_id, conversation_id, state_db=state_db)
        if db_scope:
            return db_scope
        return None
    active = str(root.get("active_scope") or "").strip()
    return active or DEFAULT_SCOPE


def _bind_session_ids(root: dict[str, Any], scope: str, session_id: str = "", conversation_id: str = "") -> None:
    sess_map = root.setdefault("session_scopes", {})
    for sid in (session_id, conversation_id):
        s = (sid or "").strip()
        if s:
            sess_map[s] = scope


def read_gate(
    gate_file: Path | None = None,
    *,
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    thread_key: str = "",
    scope_key: str = "",
    session_id: str = "",
    conversation_id: str = "",
) -> dict[str, Any]:
    path = gate_file or GATE_FILE
    if not path.exists():
        return _default_state()
    try:
        with _file_lock(path, exclusive=False):
            root, err = _read_root_unlocked(path)
    except OSError:
        return _default_state()
    if err or root is None:
        return _default_state()
    scope = _resolve_scope_for_read(
        root,
        chat_id=chat_id,
        thread_ts=thread_ts,
        user_id=user_id,
        thread_key=thread_key,
        scope_key=scope_key,
        session_id=session_id,
        conversation_id=conversation_id,
    )
    entry = dict((root.get("scopes") or {}).get(scope or "") or _default_scope_state())
    return {
        **_default_scope_state(),
        **entry,
        "enforced": bool(root.get("enforced", True)),
        "scope_key": scope or "",
    }


def write_gate(
    state: dict[str, Any],
    gate_file: Path | None = None,
    *,
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    thread_key: str = "",
    scope_key: str = "",
) -> None:
    path = gate_file or GATE_FILE
    try:
        with _file_lock(path, exclusive=True):
            if isinstance(state, dict) and isinstance(state.get("scopes"), dict):
                root = _normalize_root(state)
            else:
                root, _err = _read_root_unlocked(path)
                if root is None:
                    root = _default_root()
                scope = make_scope_key(
                    chat_id=chat_id,
                    thread_ts=thread_ts,
                    user_id=user_id,
                    thread_key=thread_key or str(state.get("active_thread_key") or state.get("preview_thread_key") or ""),
                    scope_key=scope_key or str(state.get("scope_key") or ""),
                )
                entry = {**_default_scope_state(), **{k: v for k, v in state.items() if k in _default_scope_state()}}
                entry["updated_at"] = time.time()
                root["enforced"] = state.get("enforced", True) is not False
                root["active_scope"] = scope
                root["scopes"][scope] = entry
            _write_root_unlocked(path, root)
    except OSError:
        pass


def reset_gate(
    gate_file: Path | None = None,
    *,
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    thread_key: str = "",
    scope_key: str = "",
) -> None:
    """Reset a single scope when scope args are provided, or the entire gate file otherwise."""
    path = gate_file or GATE_FILE
    scoped = _has_explicit_scope(
        chat_id=chat_id, thread_ts=thread_ts, user_id=user_id, thread_key=thread_key, scope_key=scope_key
    )
    try:
        with _file_lock(path, exclusive=True):
            if scoped:
                root, _err = _read_root_unlocked(path)
                if root is None:
                    root = _default_root()
                scope = make_scope_key(
                    chat_id=chat_id, thread_ts=thread_ts, user_id=user_id, thread_key=thread_key, scope_key=scope_key
                )
                entry = _default_scope_state()
                entry["updated_at"] = time.time()
                root["scopes"][scope] = entry
                root["enforced"] = True
                _write_root_unlocked(path, root)
            else:
                root = _default_root()
                root["enforced"] = True
                _write_root_unlocked(path, root)
    except OSError:
        pass


def extract_preview_fields(reply_text: str) -> dict[str, str]:
    """Parse bold `**Field:** value` lines from a Notion preview card for pre-filling Edit modals."""
    fields: dict[str, str] = {}
    for raw in (reply_text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _PREVIEW_FIELD_RE.match(line) or _ALT_FIELD_RE.match(line)
        if not m:
            continue
        key = m.group(1).strip()
        val = m.group(2).strip()
        if not key or len(fields) >= 12:
            continue
        if val.lower() == "not set":
            val = ""
        fields[key] = val
    return fields


def _load_scope_entry(root: dict[str, Any], scope: str) -> dict[str, Any]:
    raw_entry = root.get("scopes", {}).get(scope)
    return {**_default_scope_state(), **(raw_entry if isinstance(raw_entry, dict) else {})}


def _apply_turn_confirmation(entry: dict[str, Any], user_text: str, button_approved: bool, verdict: str) -> None:
    if button_approved:
        entry["turn_confirmed"] = True
        return
    if entry.get("preview_active") and (user_text or "").strip():
        entry["turn_confirmed"] = verdict == "approve"
        if verdict == "reject":
            entry["preview_active"] = False
        return
    entry["turn_confirmed"] = False


def _classify_approval(user_text: str, preview_summary: str = "") -> str:
    try:
        import importlib.util
        import sys

        mod_name = "pm_ui_approval_helper"
        mod = sys.modules.get(mod_name)
        if mod is None:
            ui_path = Path(__file__).resolve().parent / "slack_ui_selector.py"
            spec = importlib.util.spec_from_file_location(mod_name, str(ui_path))
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                sys.modules[mod_name] = mod
                spec.loader.exec_module(mod)
        if mod is not None:
            return str(mod.classify_user_approval_with_llm(user_text, preview_summary) or "other")
    except Exception as exc:
        logger.debug("LLM approval classification unavailable, using fallback: %s", exc)
    low = (user_text or "").strip().lower().strip(" .!?")
    if low in {
        "yes", "yep", "yeah", "ok", "okay", "sure", "confirm", "approved", "go ahead", "create", "proceed",
        "sí", "si", "vale", "claro", "adelante", "confirmar", "crear", "confirmo",
        "oui", "d'accord", "confirmer", "créer", "vas-y", "allez-y",
        "sim", "avança", "avançar", "criar", "pode ser", "tudo certo",
    }:
        return "approve"
    if low in {
        "no", "nope", "cancel", "stop", "skip", "abort",
        "cancelar", "parar", "saltar", "omitir",
        "non", "annuler", "ignorer", "arrêter",
        "não", "nao",
    }:
        return "reject"
    return "other"


def begin_user_turn(
    user_text: str,
    *,
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    thread_key: str = "",
    scope_key: str = "",
    session_id: str = "",
    conversation_id: str = "",
    button_approved: bool = False,
    gate_file: Path | None = None,
) -> dict[str, Any]:
    path = gate_file or GATE_FILE
    scope = make_scope_key(
        chat_id=chat_id, thread_ts=thread_ts, user_id=user_id, thread_key=thread_key, scope_key=scope_key
    )
    # Pre-read current preview summary outside the exclusive lock so an LLM approval call never holds flock.
    verdict = "other"
    if not button_approved and (user_text or "").strip() and path.exists():
        cur = read_gate(path, scope_key=scope)
        if cur.get("preview_active"):
            verdict = _classify_approval(user_text, str(cur.get("preview_summary") or ""))

    with _file_lock(path, exclusive=True):
        root, _err = _read_root_unlocked(path)
        if root is None:
            root = _default_root()
        root["enforced"] = True
        root["active_scope"] = scope
        _bind_session_ids(root, scope, session_id=session_id, conversation_id=conversation_id)
        entry = _load_scope_entry(root, scope)
        entry["current_turn_seq"] = int(entry.get("current_turn_seq") or 0) + 1
        entry["last_user_text"] = (user_text or "").strip()[:500]
        entry["button_approved"] = bool(button_approved)
        _apply_turn_confirmation(entry, user_text, button_approved, verdict)
        if thread_key or chat_id:
            entry["active_thread_key"] = thread_key or f"{chat_id}:{thread_ts or ''}"
        entry["updated_at"] = time.time()
        root["scopes"][scope] = entry
        _write_root_unlocked(path, root)
        return {"enforced": True, "scope_key": scope, **entry}


def approve_via_button(
    *,
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    thread_key: str = "",
    scope_key: str = "",
    session_id: str = "",
    conversation_id: str = "",
    gate_file: Path | None = None,
) -> dict[str, Any]:
    path = gate_file or GATE_FILE
    scope = make_scope_key(
        chat_id=chat_id, thread_ts=thread_ts, user_id=user_id, thread_key=thread_key, scope_key=scope_key
    )
    with _file_lock(path, exclusive=True):
        root, _err = _read_root_unlocked(path)
        if root is None:
            root = _default_root()
        root["enforced"] = True
        root["active_scope"] = scope
        _bind_session_ids(root, scope, session_id=session_id, conversation_id=conversation_id)
        entry = _load_scope_entry(root, scope)
        entry["button_approved"] = True
        entry["turn_confirmed"] = True
        if thread_key or chat_id:
            entry["active_thread_key"] = thread_key or f"{chat_id}:{thread_ts or ''}"
        entry["updated_at"] = time.time()
        root["scopes"][scope] = entry
        _write_root_unlocked(path, root)
        return {"enforced": True, "scope_key": scope, **entry}


def record_preview_shown(
    reply_text: str,
    *,
    preview_kind: str = "create",
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    thread_key: str = "",
    scope_key: str = "",
    session_id: str = "",
    conversation_id: str = "",
    gate_file: Path | None = None,
) -> dict[str, Any]:
    path = gate_file or GATE_FILE
    scope = make_scope_key(
        chat_id=chat_id, thread_ts=thread_ts, user_id=user_id, thread_key=thread_key, scope_key=scope_key
    )
    fields = extract_preview_fields(reply_text)
    summary = _excerpt_head_tail(reply_text, head=1000, tail=800)
    with _file_lock(path, exclusive=True):
        root, _err = _read_root_unlocked(path)
        if root is None:
            root = _default_root()
        root["enforced"] = True
        root["active_scope"] = scope
        _bind_session_ids(root, scope, session_id=session_id, conversation_id=conversation_id)
        entry = _load_scope_entry(root, scope)
        seq = int(entry.get("current_turn_seq") or 0)
        entry["preview_turn_seq"] = max(seq, 1)
        entry["preview_active"] = True
        entry["preview_kind"] = preview_kind
        entry["preview_fields"] = fields
        entry["preview_summary"] = summary
        entry["preview_thread_key"] = thread_key or (f"{chat_id}:{thread_ts or ''}" if chat_id else "")
        entry["button_approved"] = False
        entry["turn_confirmed"] = False
        entry["updated_at"] = time.time()
        root["scopes"][scope] = entry
        _write_root_unlocked(path, root)
        return {"enforced": True, "scope_key": scope, **entry}


def consume_write_approval(
    *,
    created_title: str = "",
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    thread_key: str = "",
    scope_key: str = "",
    session_id: str = "",
    conversation_id: str = "",
    gate_file: Path | None = None,
) -> None:
    path = gate_file or GATE_FILE
    with _file_lock(path, exclusive=True):
        root, _err = _read_root_unlocked(path)
        if root is None:
            root = _default_root()
        resolved = _resolve_scope_for_read(
            root,
            chat_id=chat_id,
            thread_ts=thread_ts,
            user_id=user_id,
            thread_key=thread_key,
            scope_key=scope_key,
            session_id=session_id,
            conversation_id=conversation_id,
        )
        scope = resolved or make_scope_key(
            chat_id=chat_id, thread_ts=thread_ts, user_id=user_id, thread_key=thread_key, scope_key=scope_key
        )
        entry = _load_scope_entry(root, scope)
        entry["button_approved"] = False
        entry["turn_confirmed"] = False
        entry["preview_active"] = False
        now = time.time()
        recent = [
            item for item in (entry.get("recent_creates") or [])
            if isinstance(item, dict) and now - float(item.get("ts") or 0) < DUPLICATE_WINDOW_SEC
        ]
        norm_title = " ".join((created_title or "").lower().split())
        if norm_title:
            recent.append({"title": norm_title, "scope": scope, "thread": thread_key or scope, "ts": now})
        entry["recent_creates"] = recent[-20:]
        entry["updated_at"] = now
        root["scopes"][scope] = entry
        _write_root_unlocked(path, root)


def extract_create_title(args: dict[str, Any]) -> str:
    pages = args.get("pages")
    if not isinstance(pages, list) or not pages:
        return ""
    first = pages[0] if isinstance(pages[0], dict) else {}
    props = first.get("properties") if isinstance(first.get("properties"), dict) else {}
    for key in ("title", "Title", "Name", "name", "Task", "task"):
        val = props.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    for val in props.values():
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _load_gate_for_check(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    if not path.exists():
        return None, _i18n.t("gate_confirm_msg")
    try:
        with _file_lock(path, exclusive=False):
            root, err = _read_root_unlocked(path)
    except OSError:
        return None, _i18n.t("gate_unreadable_msg")
    if err == "missing":
        return None, _i18n.t("gate_confirm_msg")
    if err == "corrupt" or root is None:
        return None, _i18n.t("gate_unreadable_msg")
    return root, None


def _is_scope_approved(state: dict[str, Any]) -> bool:
    if state.get("button_approved"):
        return True
    preview_seq = int(state.get("preview_turn_seq") or 0)
    current_seq = int(state.get("current_turn_seq") or 0)
    return preview_seq > 0 and current_seq > preview_seq and bool(state.get("turn_confirmed"))


def _is_duplicate_recent_create(state: dict[str, Any], args: dict[str, Any], scope: str) -> bool:
    title = " ".join(extract_create_title(args).lower().split())
    if not title:
        return False
    now = time.time()
    for item in state.get("recent_creates") or []:
        if (
            isinstance(item, dict)
            and item.get("title") == title
            and (item.get("scope") in (None, "", scope))
            and now - float(item.get("ts") or 0) < DUPLICATE_WINDOW_SEC
        ):
            return True
    return False


def check_write_allowed(
    tool_name: str,
    args: dict[str, Any] | None = None,
    *,
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    thread_key: str = "",
    scope_key: str = "",
    session_id: str = "",
    conversation_id: str = "",
    gate_file: Path | None = None,
    state_db: Path | None = None,
) -> str | None:
    """Return block reason when a Notion write lacks explicit confirmation or duplicates a recent create.

    Fails closed when write_gate.json is missing, corrupt, unreadable, or lacks approval for this scope.
    """
    root, err_msg = _load_gate_for_check(gate_file or GATE_FILE)
    if err_msg is not None or root is None:
        return err_msg
    if root.get("enforced") is False:
        return None

    scope = _resolve_scope_for_read(
        root,
        chat_id=chat_id,
        thread_ts=thread_ts,
        user_id=user_id,
        thread_key=thread_key,
        scope_key=scope_key,
        session_id=session_id,
        conversation_id=conversation_id,
        state_db=state_db,
    )
    state = (root.get("scopes") or {}).get(scope) if scope else None
    if not isinstance(state, dict) or not _is_scope_approved(state):
        return _i18n.t("gate_confirm_msg")

    if (
        tool_name == "mcp__notion__notion_create_pages"
        and isinstance(args, dict)
        and scope
        and _is_duplicate_recent_create(state, args, scope)
    ):
        return _i18n.t("gate_duplicate_msg")
    return None
