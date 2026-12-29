"""Per-process mutable runtime state for Celeste Telegram UX."""

from __future__ import annotations

import asyncio
from typing import Any
import weakref

CTX: Any = None
LAST_GATEWAY: Any = None
LATEST_ADAPTER: Any = None
GATEWAY_LOOP: asyncio.AbstractEventLoop | None = None
LAST_ACTIVE_CHAT_ID: str = ""

ACTIVE_CHAT_BY_SESSION: dict[str, str] = {}
LAST_SOURCES: dict[str, Any] = {}
LAST_SESSION_KEYS: dict[str, str] = {}
LAST_USER_MSG: dict[str, str] = {}
CHAT_LANG_HINT: dict[str, str] = {}
TURN_SEQ: dict[str, int] = {}
LAST_MARKUP_MSG: dict[str, tuple[int, Any]] = {}
PLAIN_SENDS: dict[str, dict[str, Any]] = {}

TURN_PHASE: dict[str, str] = {}
STATUS_GEN: dict[str, int] = {}
STATUS_LAST_ACTIVITY: dict[str, float] = {}
STATUS_STARTED_AT: dict[str, float] = {}
IN_FLIGHT_TOOLS: dict[str, int] = {}
CURRENT_TOOL_LABEL: dict[str, str] = {}
ACTIVE_STATUS_MSG: dict[str, tuple[int, int]] = {}
PENDING_STATUS_TASKS: dict[str, asyncio.Task[Any]] = {}
SKIP_TYPING_UNTIL: dict[str, float] = {}

CB_INSTALLED_APPS: weakref.WeakSet[Any] = weakref.WeakSet()
CB_STRONG_APPS: dict[int, Any] = {}
CB_HANDLER_MARKER = "_celeste_telegram_cb_handler"
