"""Shared one-shot button-approval store for Competitor Analysis removal actions.

``guard-competitor.py`` runs as a standalone subprocess hook while ``competitor-telegram``
runs inside the gateway process. Storing pending removal tokens in a private 0600 JSON
file under the profile ensures both sides share exact approval state and prevents any
text-based or prompt-injected bypass from executing a removal without a Telegram tap.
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
MAX_ATTACHED_PER_REPLY = 2  # Each pending item renders 2 buttons (Cancel + Approve) -> max 4 buttons total.


def pending_removals_path(profile_dir: Path) -> Path:
    return profile_dir / "workspace" / "pending_removals.json"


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
            with contextlib.suppress(OSError):
                os.fsync(fh.fileno())
        os.replace(tmp_path, path)
        return True
    except OSError:
        if tmp_path is not None:
            with contextlib.suppress(OSError):
                tmp_path.unlink()
        return False


def _caller_matches(
    item: dict[str, Any],
    req_cid: str,
    req_uid: str = "",
    req_tid: str = "",
) -> bool:
    """Fail closed whenever a stored caller dimension is present and does not match."""
    item_cid = str(item.get("chat_id") or "").strip()
    if item_cid and item_cid != req_cid:
        return False
    item_uid = str(item.get("user_id") or "").strip()
    if item_uid and item_uid != req_uid:
        return False
    item_tid = str(item.get("thread_id") or "").strip()
    return not (item_tid and item_tid != req_tid)


def _find_recent_duplicate(
    items: list[dict[str, Any]],
    *,
    kind: str,
    norm_cid: str,
    norm_uid: str,
    norm_tid: str,
    norm_args: str,
    now: float,
) -> dict[str, Any] | None:
    for item in reversed(items):
        same_scope = (
            item.get("kind") == kind
            and str(item.get("chat_id") or "").strip() == norm_cid
            and str(item.get("user_id") or "").strip() == norm_uid
            and str(item.get("thread_id") or "").strip() == norm_tid
        )
        if not same_scope:
            continue
        if (now - float(item.get("created_at") or 0.0)) > 120.0:
            continue
        if json.dumps(item.get("args") or {}, sort_keys=True, ensure_ascii=False) == norm_args:
            return item
    return None


def queue_pending_removal(
    profile_dir: Path,
    *,
    kind: str,
    summary: str,
    button_label: str,
    args: dict[str, Any],
    chat_id: str = "",
    user_id: str = "",
    thread_id: str = "",
    attached: bool = False,
) -> dict[str, Any]:
    """Queue a one-shot removal waiting for a Telegram Cancel/Approve inline button tap."""
    path = pending_removals_path(profile_dir)
    norm_cid = str(chat_id or "").strip()
    norm_uid = str(user_id or "").strip()
    norm_tid = str(thread_id or "").strip()
    norm_args = json.dumps(args or {}, sort_keys=True, ensure_ascii=False)
    with _store_lock(path):
        now = time.time()
        items = _read_items(path)
        dup = _find_recent_duplicate(
            items,
            kind=kind,
            norm_cid=norm_cid,
            norm_uid=norm_uid,
            norm_tid=norm_tid,
            norm_args=norm_args,
            now=now,
        )
        if dup is not None:
            dup["attached"] = bool(attached)
            dup["expires_at"] = now + TTL_S
            _write_items(path, items)
            return dict(dup)

        entry = {
            "token": secrets.token_hex(6),
            "kind": str(kind),
            "summary": str(summary)[:220],
            "button_label": str(button_label)[:26],
            "args": dict(args or {}),
            "chat_id": norm_cid,
            "user_id": norm_uid,
            "thread_id": norm_tid,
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
    user_id: str = "",
    thread_id: str = "",
    max_age_s: float = 240.0,
) -> list[dict[str, Any]]:
    """Return newly queued removals from the active turn and mark only returned items attached."""
    path = pending_removals_path(profile_dir)
    req_cid = str(chat_id or "").strip()
    req_uid = str(user_id or "").strip()
    req_tid = str(thread_id or "").strip()
    with _store_lock(path):
        now = time.time()
        items = _read_items(path)
        candidates = [
            item
            for item in items
            if not item.get("attached")
            and (now - float(item.get("created_at") or 0.0)) <= max_age_s
            and _caller_matches(item, req_cid, req_uid, req_tid)
        ]
        selected = candidates[-MAX_ATTACHED_PER_REPLY:]
        if selected:
            for item in selected:
                item["attached"] = True
            _write_items(path, items)
        return [dict(item) for item in selected]


def _matches_pending_token(
    item: dict[str, Any],
    tok: str,
    now: float,
    req_cid: str,
    req_uid: str,
    req_tid: str,
) -> bool:
    return (
        str(item.get("token") or "") == tok
        and float(item.get("expires_at") or 0.0) > now
        and _caller_matches(item, req_cid, req_uid, req_tid)
    )


def pop_pending_removal(
    profile_dir: Path,
    token: str,
    *,
    chat_id: str = "",
    user_id: str = "",
    thread_id: str = "",
) -> dict[str, Any] | None:
    """Atomically consume one pending removal by callback token."""
    tok = str(token or "").strip()
    if not tok:
        return None
    path = pending_removals_path(profile_dir)
    req_cid = str(chat_id or "").strip()
    req_uid = str(user_id or "").strip()
    req_tid = str(thread_id or "").strip()
    with _store_lock(path):
        now = time.time()
        items = _read_items(path)
        matched: dict[str, Any] | None = None
        remaining: list[dict[str, Any]] = []
        for item in items:
            if matched is None and _matches_pending_token(item, tok, now, req_cid, req_uid, req_tid):
                matched = dict(item)
                continue
            remaining.append(item)
        if matched is not None:
            _write_items(path, remaining)
        return matched


def build_approval_button_rows(
    pending_items: list[dict[str, Any]],
    *,
    cancel_label: str = "✖️ Cancel",
    approve_prefix: str = "🗑 Approve",
) -> list[list[dict[str, str]]]:
    """Build Telegram inline rows with Cancel FIRST, strictly capped at <= 4 buttons total."""
    rows: list[list[dict[str, str]]] = []
    for item in pending_items[:MAX_ATTACHED_PER_REPLY]:
        tok = str(item.get("token") or "").strip()
        lbl = str(item.get("button_label") or "").strip()[:18]
        if not tok:
            continue
        approve_text = f"{approve_prefix} {lbl}".strip() if lbl else approve_prefix
        rows.append(
            [
                {"text": cancel_label, "callback_data": f"ca:rm_no:{tok}"},
                {"text": approve_text[:32], "callback_data": f"ca:rm_ok:{tok}"},
            ]
        )
    return rows
