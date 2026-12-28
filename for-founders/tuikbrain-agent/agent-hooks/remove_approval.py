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


def consume_unattached_pending(
    profile_dir: Path,
    *,
    chat_id: str = "",
    max_age_s: float = 240.0,
) -> list[dict[str, Any]]:
    """Return newly queued removals from the active turn and mark them attached to a message."""
    path = pending_removals_path(profile_dir)
    req_cid = str(chat_id or "").strip()
    with _store_lock(path):
        now = time.time()
        items = _read_items(path)
        fresh: list[dict[str, Any]] = []
        changed = False
        for item in items:
            if item.get("attached") or (now - float(item.get("created_at") or 0.0)) > max_age_s:
                continue
            item_cid = str(item.get("chat_id") or "").strip()
            if req_cid and item_cid and item_cid != req_cid:
                continue
            item["attached"] = True
            fresh.append(dict(item))
            changed = True
        if changed:
            _write_items(path, items)
        return fresh[-3:]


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
            item_cid = str(item.get("chat_id") or "").strip()
            cid_ok = not (req_cid and item_cid and item_cid != req_cid)
            if (
                matched is None
                and cid_ok
                and str(item.get("token") or "") == tok
                and float(item.get("expires_at") or 0.0) > now
            ):
                matched = dict(item)
                continue
            remaining.append(item)
        if matched is not None:
            _write_items(path, remaining)
        return matched


def build_approval_button_rows(pending_items: list[dict[str, Any]]) -> list[list[dict[str, str]]]:
    """Build Telegram inline rows with the safe Cancel option FIRST."""
    rows: list[list[dict[str, str]]] = []
    for item in pending_items[:3]:
        tok = str(item.get("token") or "").strip()
        lbl = str(item.get("button_label") or "Remove").strip()[:22]
        if not tok:
            continue
        rows.append(
            [
                {"text": "✖️ Cancel", "callback_data": f"tb:rm_no:{tok}"},
                {"text": f"🗑 Approve {lbl}", "callback_data": f"tb:rm_ok:{tok}"},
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
    max_age_s: float = 240.0,
) -> list[dict[str, Any]]:
    """Return newly staged external write actions from tuikbrain and mark them attached."""
    path = pending_external_actions_path(profile_dir)
    if not path.exists():
        return []
    with _store_lock(path):
        now = time.time()
        items = _read_items(path)
        fresh: list[dict[str, Any]] = []
        changed = False
        for item in items:
            if item.get("attached") or (now - float(item.get("created_at") or 0.0)) > max_age_s:
                continue
            item["attached"] = True
            fresh.append(dict(item))
            changed = True
        if changed:
            _write_items(path, items)
        return fresh[-3:]


def build_external_action_button_rows(pending_items: list[dict[str, Any]]) -> list[list[dict[str, str]]]:
    """Build Telegram inline Cancel / Approve rows for staged external app write actions."""
    rows: list[list[dict[str, str]]] = []
    for item in pending_items[:3]:
        tok = str(item.get("token") or "").strip()
        lbl = str(item.get("button_label") or "Action").strip()[:22]
        if not tok:
            continue
        rows.append(
            [
                {"text": "✖️ Cancel", "callback_data": f"tb:act_no:{tok}"},
                {"text": f"✅ Approve {lbl}", "callback_data": f"tb:act_ok:{tok}"},
            ]
        )
    return rows
