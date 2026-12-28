"""Mutable module-level state shared across the Telegram plugin's sibling modules."""

from __future__ import annotations

import asyncio
from typing import Any
from weakref import WeakSet

CTX: Any = None
LAST_GATEWAY: Any = None
LATEST_ADAPTER: Any = None
LAST_SOURCES: dict[str, Any] = {}
LAST_SESSION_KEYS: dict[str, str] = {}
LAST_CHAT_ID: str = ""

PENDING_STATUS_TASKS: dict[str, asyncio.Task[Any]] = {}
ACTIVE_STATUS_MSG: dict[str, tuple[Any, int]] = {}
ACTIVE_DELEGATION_MSG: dict[str, tuple[Any, int]] = {}
PHASE_BY_CHAT: dict[str, str] = {}
ACTIVE_CHAT_BY_SESSION: dict[str, str] = {}
STATUS_GEN: dict[str, int] = {}
STATUS_STARTED_AT: dict[str, float] = {}
STATUS_LAST_ACTIVITY: dict[str, float] = {}
IN_FLIGHT_TOOLS: dict[str, int] = {}
SKIP_TYPING_UNTIL: dict[str, float] = {}

CB_INSTALLED_APPS: WeakSet[Any] = WeakSet()
