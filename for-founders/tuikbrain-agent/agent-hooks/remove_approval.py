"""Shared one-shot button-approval store for all Tuik Brain removal actions.

``guard-tuikbrain.py`` runs as a standalone subprocess hook while ``tuikbrain-telegram``
runs inside the gateway process. Storing pending removal tokens in a private 0600 JSON
file under the profile ensures both sides share exact approval state and prevents any
text-based or prompt-injected bypass from executing a remove without a Telegram tap.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
from pathlib import Path
import secrets
import tempfile
import time
from typing import Any

TTL_S = 600.0
MAX_ENTRIES = 24


def pending_removals_path(profile_dir: Path) -> Path:
    base = profile_dir / ".tuikbrain"
    if not base.exists():
        base = profile_dir / "workspace"
    return base / "pending_removals.json"


@contextlib.contextmanager
def _store_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(f".{path.name}.lock")
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _prune_items(items: list[dict[str, Any]], now: float) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        tok = str(item.get("token") or "").strip()
        exp = float(item.get("expires_at") or 0.0)
        if tok and exp > now:
            kept.append(item)
    return kept[-MAX_ENTRIES:]


def _read_items(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
        return []
    return _prune_items(raw["items"], time.time())


def _write_items(path: Path, items: list[dict[str, Any]]) -> bool:
    tmp_path: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".pending_removals.", suffix=".tmp", dir=str(path.parent))
        tmp_path = Path(tmp_name)
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"items": items}, indent=2, ensure_ascii=False))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
        return True
    except OSError:
        if tmp_path is not None:
            with contextlib.suppress(OSError):
                tmp_path.unlink()
        return False


def queue_pending_removal(
    profile_dir: Path,
    *,
    kind: str,
    summary: str,
    button_label: str,
    args: dict[str, Any],
    chat_id: str = "",
    attached: bool = False,
) -> dict[str, Any]:
    """Queue a one-shot remove action waiting for a Telegram inline button tap."""
    path = pending_removals_path(profile_dir)
    norm_cid = str(chat_id or "").strip()
    norm_args = json.dumps(args or {}, sort_keys=True, ensure_ascii=False)
    with _store_lock(path):
        now = time.time()
        items = _read_items(path)
        for item in reversed(items):
            if (
                item.get("kind") == kind
                and str(item.get("chat_id") or "").strip() == norm_cid
                and json.dumps(item.get("args") or {}, sort_keys=True, ensure_ascii=False) == norm_args
                and (now - float(item.get("created_at") or 0.0)) <= 120.0
            ):
                item["attached"] = bool(attached)
                item["expires_at"] = now + TTL_S
                _write_items(path, items)
                return dict(item)

        entry = {
            "token": secrets.token_hex(6),
            "kind": str(kind),
            "summary": str(summary)[:220],
            "button_label": str(button_label)[:26],
            "args": dict(args or {}),
            "chat_id": norm_cid,
            "created_at": now,
            "expires_at": now + TTL_S,
            "attached": bool(attached),
        }
        items.append(entry)
        _write_items(path, _prune_items(items, now))
        return dict(entry)


_DEFAULT_RM_BUTTONS: dict[str, str] = {
    "rm_btn_cancel": "✖️ Cancel",
    "rm_btn_approve_rm_prefix": "🗑 Approve ",
    "rm_btn_approve_act_prefix": "✅ Approve ",
    "rm_btn_default_rm": "Remove",
    "rm_btn_default_act": "Action",
}

_I18N_CACHE: dict[str, Any] = {}


def _load_tb_i18n(profile_dir: Path | None) -> Any | None:
    base = profile_dir if profile_dir is not None else Path(__file__).resolve().parents[1]
    key = str(base)
    if key in _I18N_CACHE:
        return _I18N_CACHE[key]
    i18n_path = base / "plugins" / "tuikbrain-telegram" / "_i18n.py"
    if not i18n_path.is_file():
        _I18N_CACHE[key] = None
        return None
    try:
        import importlib.util

        spec = importlib.util.spec_from_file_location("tuikbrain_rm_approval_i18n", i18n_path)
        if spec is None or spec.loader is None:
            _I18N_CACHE[key] = None
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _I18N_CACHE[key] = mod
        return mod
    except Exception:
        _I18N_CACHE[key] = None
        return None


def _read_profile_lang(profile_dir: Path | None) -> str:
    if profile_dir is None:
        return ""
    env_file = profile_dir / ".env"
    if not env_file.is_file():
        return ""
    with contextlib.suppress(OSError):
        for ln in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = ln.strip()
            if s.startswith("TUIK_AGENT_LANG="):
                return s.split("=", 1)[1].strip().strip("\"'")
    return ""


def _resolve_lang_code(profile_dir: Path | None = None, lang: str | None = None) -> str:
    raw = (lang or "").strip()
    if not raw:
        with contextlib.suppress(Exception):
            from agent.secret_scope import current_secret_scope

            raw = str((current_secret_scope() or {}).get("TUIK_AGENT_LANG") or "").strip()
    raw = raw or os.environ.get("TUIK_AGENT_LANG", "").strip() or _read_profile_lang(profile_dir)
    mod = _load_tb_i18n(profile_dir)
    return str(mod.normalize_lang(raw)) if mod is not None else (raw or "en-US")


def _rm_label(key: str, profile_dir: Path | None = None, lang: str | None = None) -> str:
    mod = _load_tb_i18n(profile_dir)
    if mod is not None:
        resolved = _resolve_lang_code(profile_dir, lang)
        val = mod.t(key, lang=resolved)
        if val:
            return val
    return _DEFAULT_RM_BUTTONS[key]


def _chat_matches(item: dict[str, Any], req_cid: str) -> bool:
    item_cid = str(item.get("chat_id") or "").strip()
    return not (req_cid and item_cid and item_cid != req_cid)


def consume_unattached_pending(
    profile_dir: Path,
    *,
    chat_id: str = "",
    max_age_s: float = 240.0,
    limit: int = 2,
) -> list[dict[str, Any]]:
    """Return up to `limit` newly queued removals from the active turn and mark them attached."""
    path = pending_removals_path(profile_dir)
    req_cid = str(chat_id or "").strip()
    cap = max(1, min(int(limit), 2))
    with _store_lock(path):
        now = time.time()
        items = _read_items(path)
        candidates = [
            item
            for item in items
            if not item.get("attached")
            and (now - float(item.get("created_at") or 0.0)) <= max_age_s
            and _chat_matches(item, req_cid)
        ]
        chosen = candidates[-cap:]
        if chosen:
            for item in chosen:
                item["attached"] = True
            _write_items(path, items)
        return [dict(item) for item in chosen]


def pop_pending_removal(
    profile_dir: Path,
    token: str,
    *,
    chat_id: str = "",
) -> dict[str, Any] | None:
    """Atomically consume one pending removal by callback token."""
    tok = str(token or "").strip()
    if not tok:
        return None
    path = pending_removals_path(profile_dir)
    req_cid = str(chat_id or "").strip()
    with _store_lock(path):
        now = time.time()
        items = _read_items(path)
        matched: dict[str, Any] | None = None
        remaining: list[dict[str, Any]] = []
        for item in items:
            is_match = (
                matched is None
                and _chat_matches(item, req_cid)
                and str(item.get("token") or "") == tok
                and float(item.get("expires_at") or 0.0) > now
            )
            if is_match:
                matched = dict(item)
            else:
                remaining.append(item)
        if matched is not None:
            _write_items(path, remaining)
        return matched


def build_approval_button_rows(
    pending_items: list[dict[str, Any]],
    *,
    profile_dir: Path | None = None,
    lang: str | None = None,
) -> list[list[dict[str, str]]]:
    """Build Telegram inline rows (max 2 pairs = 4 buttons) with Cancel FIRST."""
    cancel_lbl = _rm_label("rm_btn_cancel", profile_dir, lang)
    approve_prefix = _rm_label("rm_btn_approve_rm_prefix", profile_dir, lang)
    default_lbl = _rm_label("rm_btn_default_rm", profile_dir, lang)
    rows: list[list[dict[str, str]]] = []
    for item in pending_items[:2]:
        tok = str(item.get("token") or "").strip()
        lbl = str(item.get("button_label") or default_lbl).strip()[:22]
        if not tok:
            continue
        rows.append(
            [
                {"text": cancel_lbl, "callback_data": f"tb:rm_no:{tok}"},
                {"text": f"{approve_prefix}{lbl}", "callback_data": f"tb:rm_ok:{tok}"},
            ]
        )
    return rows


def pending_external_actions_path(profile_dir: Path) -> Path:
    isolated = profile_dir / ".tuikbrain"
    if isolated.is_dir():
        return isolated / "pending_actions.json"
    env_home = os.environ.get("TUIKBRAIN_HOME", "").strip()
    if env_home:
        return Path(env_home).expanduser() / "pending_actions.json"
    return Path.home() / ".tuikbrain" / "pending_actions.json"


def consume_unattached_external_actions(
    profile_dir: Path,
    *,
    chat_id: str = "",
    max_age_s: float = 240.0,
    limit: int = 2,
) -> list[dict[str, Any]]:
    """Return up to `limit` newly staged external write actions from tuikbrain and mark them attached."""
    cap = max(0, min(int(limit), 2))
    if cap == 0:
        return []
    path = pending_external_actions_path(profile_dir)
    if not path.exists():
        return []
    req_cid = str(chat_id or "").strip()
    with _store_lock(path):
        now = time.time()
        items = _read_items(path)
        candidates = [
            item
            for item in items
            if not item.get("attached")
            and (now - float(item.get("created_at") or 0.0)) <= max_age_s
            and _chat_matches(item, req_cid)
        ]
        chosen = candidates[-cap:]
        if chosen:
            for item in chosen:
                item["attached"] = True
            _write_items(path, items)
        return [dict(item) for item in chosen]


def build_external_action_button_rows(
    pending_items: list[dict[str, Any]],
    *,
    profile_dir: Path | None = None,
    lang: str | None = None,
) -> list[list[dict[str, str]]]:
    """Build Telegram inline Cancel / Approve rows (max 2 pairs = 4 buttons) for staged external app writes."""
    cancel_lbl = _rm_label("rm_btn_cancel", profile_dir, lang)
    approve_prefix = _rm_label("rm_btn_approve_act_prefix", profile_dir, lang)
    default_lbl = _rm_label("rm_btn_default_act", profile_dir, lang)
    rows: list[list[dict[str, str]]] = []
    for item in pending_items[:2]:
        tok = str(item.get("token") or "").strip()
        lbl = str(item.get("button_label") or default_lbl).strip()[:22]
        if not tok:
            continue
        rows.append(
            [
                {"text": cancel_lbl, "callback_data": f"tb:act_no:{tok}"},
                {"text": f"{approve_prefix}{lbl}", "callback_data": f"tb:act_ok:{tok}"},
            ]
        )
    return rows
