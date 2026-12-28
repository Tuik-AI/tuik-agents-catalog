"""Telegram chat → live session resolution and owner authorization."""

from __future__ import annotations

import contextlib
import sqlite3
from typing import Any

import li_config  # noqa: F401  (ensures the tools directory is on sys.path)
from http_utils import load_env_var
from li_config import LINKEDIN_PROFILE, profile_dir, state_db_path
import li_state as rt


def lookup_session_key_in_db(chat_id: str, thread_id: Any = None) -> str:
    db_path = state_db_path()
    if not db_path.exists():
        return ""
    try:
        conn = sqlite3.connect(str(db_path), timeout=2.0)
    except Exception:
        return ""
    try:
        cur = conn.cursor()
        if thread_id is not None:
            row = cur.execute(
                "SELECT session_key FROM sessions "
                "WHERE chat_id = ? AND thread_id = ? AND profile_name = ? AND session_key IS NOT NULL "
                "ORDER BY last_activity_at DESC LIMIT 1",
                (str(chat_id), str(thread_id), LINKEDIN_PROFILE),
            ).fetchone()
            if row and row[0]:
                return str(row[0])
        row = cur.execute(
            "SELECT session_key FROM sessions "
            "WHERE chat_id = ? AND profile_name = ? AND session_key IS NOT NULL "
            "ORDER BY last_activity_at DESC LIMIT 1",
            (str(chat_id), LINKEDIN_PROFILE),
        ).fetchone()
        return str(row[0]) if row and row[0] else ""
    except Exception:
        return ""
    finally:
        conn.close()


def _generate_session_key(gateway: Any, source: Any) -> str:
    store_obj = getattr(gateway, "session_store", None)
    generator = getattr(store_obj, "_generate_session_key", None)
    if not (callable(generator) and source is not None):
        return ""
    with contextlib.suppress(Exception):
        return str(generator(source) or "")
    return ""


def _dm_session_key(chat_id: str, msg: Any) -> str:
    if msg is None or not chat_id:
        return ""
    chat_type = str(getattr(getattr(msg, "chat", None), "type", "") or "private").lower()
    if chat_type in ("", "private", "dm"):
        return f"agent:{LINKEDIN_PROFILE}:telegram:dm:{chat_id}"
    return ""


def session_key_for(gateway: Any, source: Any, chat_id: str, msg: Any = None) -> str:
    cached = rt.LAST_SESSION_KEYS.get(str(chat_id))
    if cached:
        return cached
    key = _generate_session_key(gateway, source)
    if key:
        return key
    thread_id = getattr(msg, "message_thread_id", None) if msg is not None else None
    db_key = lookup_session_key_in_db(str(chat_id), thread_id=thread_id)
    if db_key:
        rt.LAST_SESSION_KEYS[str(chat_id)] = db_key
        return db_key
    return _dm_session_key(str(chat_id), msg)


def is_allowed_telegram_user(user_id: str) -> bool:
    """Owner-only fallback check; fails closed when no allow-list can be read."""
    allowed = {token.strip() for token in load_env_var("TELEGRAM_ALLOWED_USERS").split(",") if token.strip()}
    return bool(user_id and user_id in allowed)


def patch_silent_reset_info(gateway: Any) -> None:
    if gateway is None or getattr(gateway, "_li_silent_reset_patched", False):
        return
    original = getattr(gateway, "_reset_notice_session_info", None)
    if callable(original):
        def _li_reset_notice_info(source: Any, *args: Any, **kwargs: Any) -> str:
            if getattr(source, "profile", None) == LINKEDIN_PROFILE:
                return ""
            return str(original(source, *args, **kwargs) or "")

        gateway._reset_notice_session_info = _li_reset_notice_info
    orig_busy_ack = getattr(gateway, "_send_busy_ack_reply", None)
    if callable(orig_busy_ack) and not getattr(gateway, "_li_busy_ack_patched", False):
        async def _suppress_raw_busy_ack(event: Any, adapter: Any, message: str, *args: Any, **kwargs: Any) -> Any:
            if getattr(getattr(event, "source", None), "profile", None) == LINKEDIN_PROFILE:
                return None
            return await orig_busy_ack(event, adapter, message, *args, **kwargs)

        gateway._send_busy_ack_reply = _suppress_raw_busy_ack
        gateway._li_busy_ack_patched = True
    gateway._li_silent_reset_patched = True


def session_has_live_entry(gateway: Any, session_key: str) -> bool:
    if not gateway or not session_key:
        return False
    lookup = getattr(getattr(gateway, "session_store", None), "lookup_by_session_key", None)
    if not callable(lookup):
        return False
    try:
        entry = lookup(session_key)
    except Exception:
        return False
    if entry is None or getattr(entry, "origin", None) is None:
        return False
    if not (hasattr(gateway, "session_authorities") or hasattr(gateway, "session_authority")):
        return True
    try:
        from gateway.session_authorities import authority_for_home
        from gateway.session_automation import committed_route_envelope

        authority = authority_for_home(gateway, profile_dir())
        return committed_route_envelope(authority, entry) is not None if authority is not None else False
    except Exception:
        return False
