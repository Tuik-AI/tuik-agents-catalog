"""In-memory per-chat turn UI state, pending OAuth state, and background task tracking."""

from __future__ import annotations

import asyncio
import hashlib
import importlib
import importlib.util
from pathlib import Path
import sys
import threading
import time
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
PASTE_OAUTH_PROVIDERS: set[str] = _providers.PASTE_OAUTH_PROVIDERS
PENDING_OAUTH_TTL_S: float = _providers.PENDING_OAUTH_TTL_S
PROVIDER_LABELS: dict[str, str] = _providers.PROVIDER_LABELS

_TURN_LOCK = threading.Lock()
_TURN_UI_STATE: dict[str, dict[str, Any]] = {}
_LAST_ACTIVE_CHAT_ID: str = ""
_PENDING_OAUTH: dict[str, dict[str, Any]] = {}
_PENDING_LABEL_EDIT: dict[str, dict[str, Any]] = {}
_PENDING_TIMEZONE: dict[str, float] = {}
_LABEL_ACCOUNTS_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_OPEN_LOOPS_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_DYNAMIC_BUTTON_ROWS: dict[str, tuple[float, list[list[dict[str, str]]]]] = {}
_RECENT_BUTTON_OUTCOMES: dict[str, list[tuple[float, str]]] = {}
_PENDING_LABEL_TTL_S = 600.0
_DYNAMIC_ROWS_TTL_S = 180.0
_BUTTON_OUTCOME_TTL_S = 1800.0
_BG_TASKS: set[asyncio.Task[Any]] = set()


def _new_turn_state(user_message: str = "") -> dict[str, Any]:
    return {
        "user_message": (user_message or "")[:600],
        "tools": [],
        "events": [],
        "updated_at": time.monotonic(),
    }


def last_active_chat_id() -> str:
    with _TURN_LOCK:
        return _LAST_ACTIVE_CHAT_ID


def peek_user_message(chat_id: str = "") -> str:
    with _TURN_LOCK:
        now = time.monotonic()
        for key in (f"chat:{chat_id}" if chat_id else "", "__latest__"):
            if not key:
                continue
            cand = _TURN_UI_STATE.get(key)
            if cand and (now - float(cand.get("updated_at") or 0.0)) <= 600.0:
                msg = str(cand.get("user_message") or "").strip()
                if msg:
                    return msg
        return ""


def reset_turn_ui_state(chat_id: str = "", *, user_message: str = "") -> None:
    global _LAST_ACTIVE_CHAT_ID
    with _TURN_LOCK:
        if chat_id:
            _LAST_ACTIVE_CHAT_ID = str(chat_id)
        st = _new_turn_state(user_message)
        if chat_id:
            _TURN_UI_STATE[f"chat:{chat_id}"] = dict(st)
        _TURN_UI_STATE["__latest__"] = dict(st)


def record_turn_tool(tool_name: str, *, event: str = "", user_message: str = "") -> None:
    norm = str(tool_name or "").strip().removeprefix("mcp__tuikbrain__")
    with _TURN_LOCK:
        targets = ["__latest__"]
        if _LAST_ACTIVE_CHAT_ID:
            targets.append(f"chat:{_LAST_ACTIVE_CHAT_ID}")
        for key in targets:
            st = _TURN_UI_STATE.setdefault(key, _new_turn_state(user_message))
            if user_message and not st.get("user_message"):
                st["user_message"] = user_message[:600]
            if norm and norm not in st["tools"]:
                st["tools"].append(norm)
            if event and event not in st["events"]:
                st["events"].append(event)
            st["updated_at"] = time.monotonic()


def consume_turn_ui_state(chat_id: str = "", *, is_cron: bool = False) -> dict[str, Any]:
    if is_cron:
        return _new_turn_state()
    with _TURN_LOCK:
        now = time.monotonic()
        st: dict[str, Any] | None = None
        for key in (f"chat:{chat_id}" if chat_id else "", "__latest__"):
            if not key:
                continue
            cand = _TURN_UI_STATE.get(key)
            if cand and (now - float(cand.get("updated_at") or 0.0)) <= 600.0:
                st = {
                    "user_message": str(cand.get("user_message") or ""),
                    "tools": list(cand.get("tools") or []),
                    "events": list(cand.get("events") or []),
                }
                break
        if chat_id:
            _TURN_UI_STATE.pop(f"chat:{chat_id}", None)
        _TURN_UI_STATE.pop("__latest__", None)
        return st or _new_turn_state()


def set_pending_oauth(chat_id: str, provider: str, label: str = "") -> None:
    cid = str(chat_id or "").strip()
    if not cid or provider not in PASTE_OAUTH_PROVIDERS:
        return
    with _TURN_LOCK:
        _PENDING_OAUTH[cid] = {
            "provider": provider,
            "label": label or PROVIDER_LABELS.get(provider, provider.title()),
            "ts": time.monotonic(),
        }


def get_pending_oauth(chat_id: str) -> dict[str, Any] | None:
    cid = str(chat_id or "").strip()
    if not cid:
        return None
    with _TURN_LOCK:
        entry = _PENDING_OAUTH.get(cid)
        if not entry:
            return None
        if (time.monotonic() - float(entry.get("ts") or 0.0)) > PENDING_OAUTH_TTL_S:
            _PENDING_OAUTH.pop(cid, None)
            return None
        return dict(entry)


def clear_pending_oauth(chat_id: str) -> None:
    cid = str(chat_id or "").strip()
    if not cid:
        return
    with _TURN_LOCK:
        _PENDING_OAUTH.pop(cid, None)


def set_pending_label_edit(chat_id: str, account_info: dict[str, Any]) -> None:
    cid = str(chat_id or "").strip()
    if not cid or not isinstance(account_info, dict):
        return
    with _TURN_LOCK:
        _PENDING_LABEL_EDIT[cid] = {
            **account_info,
            "ts": time.monotonic(),
        }


def get_pending_label_edit(chat_id: str) -> dict[str, Any] | None:
    cid = str(chat_id or "").strip()
    if not cid:
        return None
    with _TURN_LOCK:
        entry = _PENDING_LABEL_EDIT.get(cid)
        if not entry:
            return None
        if (time.monotonic() - float(entry.get("ts") or 0.0)) > _PENDING_LABEL_TTL_S:
            _PENDING_LABEL_EDIT.pop(cid, None)
            return None
        return dict(entry)


def clear_pending_label_edit(chat_id: str) -> None:
    cid = str(chat_id or "").strip()
    if not cid:
        return
    with _TURN_LOCK:
        _PENDING_LABEL_EDIT.pop(cid, None)


def store_label_accounts(chat_id: str, accounts: list[dict[str, Any]]) -> None:
    cid = str(chat_id or "").strip()
    if not cid:
        return
    with _TURN_LOCK:
        _LABEL_ACCOUNTS_CACHE[cid] = (time.monotonic() + _PENDING_LABEL_TTL_S, list(accounts))


def resolve_label_account(chat_id: str, token: str) -> dict[str, Any] | None:
    cid = str(chat_id or "").strip()
    if not cid:
        return None
    with _TURN_LOCK:
        entry = _LABEL_ACCOUNTS_CACHE.get(cid)
        if not entry:
            return None
        exp, accs = entry
        if time.monotonic() > exp:
            _LABEL_ACCOUNTS_CACHE.pop(cid, None)
            return None
        if token.isdigit():
            idx = int(token)
            if 0 <= idx < len(accs):
                return dict(accs[idx])
        for acc in accs:
            if str(acc.get("id") or "") == token:
                return dict(acc)
        return None


def track_bg_task(task: asyncio.Task[Any]) -> None:
    _BG_TASKS.add(task)
    task.add_done_callback(_BG_TASKS.discard)


def set_pending_timezone(chat_id: str) -> None:
    cid = str(chat_id or "").strip()
    if not cid:
        return
    with _TURN_LOCK:
        _PENDING_TIMEZONE[cid] = time.monotonic()


def get_pending_timezone(chat_id: str) -> bool:
    cid = str(chat_id or "").strip()
    if not cid:
        return False
    with _TURN_LOCK:
        ts = _PENDING_TIMEZONE.get(cid)
        if ts is None:
            return False
        if (time.monotonic() - ts) > _PENDING_LABEL_TTL_S:
            _PENDING_TIMEZONE.pop(cid, None)
            return False
        return True


def clear_pending_timezone(chat_id: str) -> None:
    cid = str(chat_id or "").strip()
    if not cid:
        return
    with _TURN_LOCK:
        _PENDING_TIMEZONE.pop(cid, None)


def store_open_loops(chat_id: str, loops: list[dict[str, Any]]) -> None:
    key = str(chat_id or "").strip() or "__latest__"
    with _TURN_LOCK:
        _OPEN_LOOPS_CACHE[key] = (time.monotonic() + _PENDING_LABEL_TTL_S, [dict(lp) for lp in loops])


def get_open_loops(chat_id: str = "") -> list[dict[str, Any]]:
    now = time.monotonic()
    with _TURN_LOCK:
        for key in (str(chat_id or "").strip(), "__latest__"):
            if not key:
                continue
            entry = _OPEN_LOOPS_CACHE.get(key)
            if not entry:
                continue
            exp, items = entry
            if now > exp:
                _OPEN_LOOPS_CACHE.pop(key, None)
                continue
            return [dict(lp) for lp in items]
    return []


def store_dynamic_button_rows(kind: str, chat_id: str, rows: list[list[dict[str, str]]]) -> None:
    key = f"{kind}:{str(chat_id or '').strip() or '__latest__'}"
    with _TURN_LOCK:
        _DYNAMIC_BUTTON_ROWS[key] = (
            time.monotonic() + _DYNAMIC_ROWS_TTL_S,
            [[dict(b) for b in row] for row in rows],
        )


def peek_dynamic_button_rows(kind: str, chat_id: str = "", *, consume: bool = False) -> list[list[dict[str, str]]]:
    now = time.monotonic()
    cid = str(chat_id or "").strip()
    keys = [f"{kind}:{cid}"] if cid else []
    keys.append(f"{kind}:__latest__")
    with _TURN_LOCK:
        for key in keys:
            entry = _DYNAMIC_BUTTON_ROWS.get(key)
            if not entry:
                continue
            exp, rows = entry
            if now > exp:
                _DYNAMIC_BUTTON_ROWS.pop(key, None)
                continue
            if consume:
                _DYNAMIC_BUTTON_ROWS.pop(key, None)
            return [[dict(b) for b in row] for row in rows]
    return []


def record_recent_button_outcome(chat_id: str, note: str) -> None:
    """Record an out-of-band Telegram button approval/cancellation so the next LLM turn knows."""
    clean = " ".join(str(note or "").split()).strip()[:400]
    if not clean:
        return
    key = str(chat_id or "").strip() or "__latest__"
    now = time.monotonic()
    with _TURN_LOCK:
        bucket = [
            (ts, msg)
            for ts, msg in _RECENT_BUTTON_OUTCOMES.get(key, [])
            if (now - ts) <= _BUTTON_OUTCOME_TTL_S
        ]
        bucket.append((now, clean))
        _RECENT_BUTTON_OUTCOMES[key] = bucket[-5:]


def consume_recent_button_outcomes(chat_id: str = "", *, fallback_chat_id: str = "") -> list[str]:
    """Pop unexpired recent button outcomes for this chat so the LLM turn sees what the user tapped."""
    now = time.monotonic()
    keys: list[str] = []
    for raw in (chat_id, fallback_chat_id, "__latest__"):
        k = str(raw or "").strip()
        if k and k not in keys:
            keys.append(k)
    out: list[str] = []
    with _TURN_LOCK:
        for key in keys:
            bucket = _RECENT_BUTTON_OUTCOMES.pop(key, None)
            if not bucket:
                continue
            for ts, msg in bucket:
                if (now - ts) <= _BUTTON_OUTCOME_TTL_S and msg not in out:
                    out.append(msg)
    return out[-5:]
