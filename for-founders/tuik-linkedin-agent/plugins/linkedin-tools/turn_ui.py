"""Per-turn Telegram UI state and the cross-process publish approval gate."""

from __future__ import annotations

import re
import threading
import time
from typing import Any

from li_rules import mutate_approval_gate, norm_draft_hash, read_approval_gate
from store_paths import _now_iso, profile_root

_TURN_UI_LOCK = threading.Lock()
_SECRET_VALUE_RE = re.compile(
    r"(?:sk-or-v1-[A-Za-z0-9_-]{12,}|sk-ant-[A-Za-z0-9_-]{12,}|"
    r"sk_[A-Za-z0-9_-]{16,}|Sk_[A-Za-z0-9_-]{16,}|ak_[A-Za-z0-9_-]{16,}|"
    r"ck_[A-Za-z0-9_-]{16,}|ctxt_[A-Za-z0-9_-]{12,}|treg_[A-Za-z0-9_-]{12,}|"
    r"\b\d{8,12}:AA[A-Za-z0-9_-]{20,}\b|Bearer\s+[A-Za-z0-9._-]{20,})"
)


def _scrub_user_message(text: str) -> str:
    return _SECRET_VALUE_RE.sub("[REDACTED]", str(text or ""))[:500]


def _default_turn_ui_state() -> dict[str, Any]:
    return {
        "stage": "",
        "draft_id": "",
        "draft_status": "",
        "has_image": False,
        "keep_text_only": False,
        "published": False,
        "delegation_pending": False,
        "user_message": "",
        "tools": [],
        "check_count": 0,
        "events": [],
        "updated_at": "",
    }


_TURN_UI_STATE: dict[str, Any] = _default_turn_ui_state()


def reset_turn_ui_state(
    *,
    stage: str = "",
    keep_text_only: bool = False,
    has_image: bool = False,
    user_message: str | None = None,
    preserve_user_message: bool = False,
) -> dict[str, Any]:
    with _TURN_UI_LOCK:
        prev_msg = str(_TURN_UI_STATE.get("user_message") or "")
        state = _default_turn_ui_state()
        state["stage"] = stage
        state["keep_text_only"] = bool(keep_text_only)
        state["has_image"] = bool(has_image)
        if user_message is not None:
            state["user_message"] = _scrub_user_message(user_message)
        elif preserve_user_message:
            state["user_message"] = prev_msg
        state["updated_at"] = _now_iso()
        _TURN_UI_STATE.clear()
        _TURN_UI_STATE.update(state)
        return dict(_TURN_UI_STATE)


def get_turn_ui_state() -> dict[str, Any]:
    with _TURN_UI_LOCK:
        merged = _default_turn_ui_state()
        merged.update(_TURN_UI_STATE)
        merged["events"] = list(merged.get("events") or [])
        merged["tools"] = list(merged.get("tools") or [])
        return merged


def increment_turn_check_count() -> int:
    with _TURN_UI_LOCK:
        cur = int(_TURN_UI_STATE.get("check_count") or 0) + 1
        _TURN_UI_STATE["check_count"] = cur
        return cur


def _next_stage(state: dict[str, Any], stage: str) -> str:
    if state.get("published"):
        return str(state.get("stage") or "published")
    if state.get("keep_text_only") and stage == "visual_offer":
        return "approval"
    return stage


def record_turn_ui_event(
    event: str,
    *,
    stage: str | None = None,
    draft_id: str | None = None,
    draft_status: str | None = None,
    has_image: bool | None = None,
    keep_text_only: bool | None = None,
    published: bool | None = None,
    delegation_pending: bool | None = None,
    tool_name: str | None = None,
) -> dict[str, Any]:
    with _TURN_UI_LOCK:
        state = dict(_TURN_UI_STATE) if _TURN_UI_STATE else _default_turn_ui_state()
        events = list(state.get("events") or [])
        if event:
            events.append(event)
        state["events"] = events[-12:]
        tools = list(state.get("tools") or [])
        if tool_name and tool_name not in tools:
            tools.append(str(tool_name))
        state["tools"] = tools[-12:]
        for key, value in (
            ("keep_text_only", keep_text_only),
            ("has_image", has_image),
            ("published", published),
            ("delegation_pending", delegation_pending),
        ):
            if value is not None:
                state[key] = bool(value)
        if draft_id is not None:
            state["draft_id"] = str(draft_id)
        if draft_status is not None:
            state["draft_status"] = str(draft_status)
        if stage is not None:
            state["stage"] = _next_stage(state, stage)
        state["updated_at"] = _now_iso()
        _TURN_UI_STATE.clear()
        _TURN_UI_STATE.update(state)
        return dict(_TURN_UI_STATE)


def _draft_norm_hash(text: str) -> str:
    return norm_draft_hash(text)


def _default_approval_gate(chat_id: str = "") -> dict[str, Any]:
    state: dict[str, Any] = {
        "current_turn_seq": 0,
        "button_approved": False,
        "source": "",
        "user_message": "",
        "turn_started_at": 0.0,
        "presented_turn_seq": 0,
        "presented_hash": "",
        "presented_at": 0.0,
    }
    if chat_id:
        state["chat_id"] = chat_id
    return state


def get_approval_gate_state(chat_id: str = "") -> dict[str, Any]:
    cid = str(chat_id or "").strip()
    gate = read_approval_gate(profile_root(), chat_id=cid)
    return gate if isinstance(gate, dict) else _default_approval_gate(cid)


def begin_turn_approval_gate(
    user_message: str,
    *,
    button_approved: bool = False,
    source: str = "telegram",
    chat_id: str = "",
) -> dict[str, Any]:
    with _TURN_UI_LOCK:
        def _update(state: dict[str, Any]) -> None:
            state["current_turn_seq"] = int(state.get("current_turn_seq") or 0) + 1
            state["button_approved"] = bool(button_approved)
            state["source"] = str(source or "telegram")
            state["user_message"] = _scrub_user_message(user_message)
            state["turn_started_at"] = time.time()

        return mutate_approval_gate(profile_root(), _update, chat_id=chat_id)


def mark_draft_presented(draft_text: str, *, chat_id: str = "") -> dict[str, Any] | None:
    digest = _draft_norm_hash(draft_text)
    if not digest:
        return None
    with _TURN_UI_LOCK:
        def _update(state: dict[str, Any]) -> None:
            state["presented_hash"] = digest
            state["presented_turn_seq"] = int(state.get("current_turn_seq") or 0)
            state["presented_at"] = time.time()

        return mutate_approval_gate(profile_root(), _update, chat_id=chat_id)


def clear_presented_draft_gate(*, chat_id: str = "") -> dict[str, Any]:
    with _TURN_UI_LOCK:
        def _update(state: dict[str, Any]) -> None:
            state["button_approved"] = False
            state["presented_hash"] = ""
            state["presented_turn_seq"] = 0
            state["presented_at"] = 0.0

        return mutate_approval_gate(profile_root(), _update, chat_id=chat_id)
