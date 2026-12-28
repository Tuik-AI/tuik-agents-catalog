"""Mutable per-process state shared by the competitor Telegram modules."""

from __future__ import annotations

import asyncio
from typing import Any
from weakref import WeakSet

PENDING_STATUS_TASKS: dict[str, asyncio.Task[Any]] = {}
ACTIVE_STATUS_MSG: dict[str, tuple[Any, int]] = {}
STATUS_GEN: dict[str, int] = {}
STATUS_STARTED_AT: dict[str, float] = {}
STATUS_LAST_ACTIVITY: dict[str, float] = {}
IN_FLIGHT_TOOLS: dict[str, int] = {}
CURRENT_TOOL_LABEL: dict[str, str] = {}
SKIP_TYPING_UNTIL: dict[str, float] = {}
TURN_PHASE: dict[str, str] = {}
ACTIVE_CHAT_BY_SESSION: dict[str, str] = {}
LAST_ACTIVE_CHAT_ID = ""
LAST_SOURCES: dict[str, Any] = {}
LAST_SESSION_KEYS: dict[str, str] = {}
LAST_USER_MSG: dict[str, str] = {}
LAST_GATEWAY: Any = None
LATEST_ADAPTER: Any = None
GATEWAY_LOOP: asyncio.AbstractEventLoop | None = None
CTX: Any = None

# One UI decision (LLM or deterministic) per agent turn, and one plain (button-free) send token.
TURN_SEQ: dict[str, int] = {}
UI_DECISION: dict[str, Any] = {}
PLAIN_SENDS: dict[str, dict[str, Any]] = {}
LAST_MARKUP_MSG: dict[str, tuple[int, Any]] = {}

CB_INSTALLED_APPS: WeakSet[Any] = WeakSet()
# Slotted/immutable Application stand-ins cannot be weak-referenced; hold a strong ref so the
# object (and therefore its id, used as the fallback key) can never be recycled by the GC.
CB_STRONG_APPS: dict[int, Any] = {}
CB_HANDLER_MARKER = "_competitor_callback_handler"


def reset_for_tests() -> None:
    for mapping in (
        PENDING_STATUS_TASKS,
        ACTIVE_STATUS_MSG,
        STATUS_GEN,
        STATUS_STARTED_AT,
        STATUS_LAST_ACTIVITY,
        IN_FLIGHT_TOOLS,
        CURRENT_TOOL_LABEL,
        SKIP_TYPING_UNTIL,
        TURN_PHASE,
        ACTIVE_CHAT_BY_SESSION,
        LAST_SOURCES,
        LAST_SESSION_KEYS,
        LAST_USER_MSG,
        TURN_SEQ,
        UI_DECISION,
        PLAIN_SENDS,
        LAST_MARKUP_MSG,
    ):
        mapping.clear()
    CB_STRONG_APPS.clear()
    global LAST_ACTIVE_CHAT_ID, LAST_GATEWAY, LATEST_ADAPTER, GATEWAY_LOOP, CTX
    LAST_ACTIVE_CHAT_ID = ""
    LAST_GATEWAY = None
    LATEST_ADAPTER = None
    GATEWAY_LOOP = None
    CTX = None
