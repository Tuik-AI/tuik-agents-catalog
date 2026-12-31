"""Mutable per-process state shared by the seo-telegram modules."""

from __future__ import annotations

from typing import Any
from weakref import WeakSet

CTX: Any = None
LAST_GATEWAY: Any = None
LATEST_ADAPTER: Any = None
LAST_ACTIVE_CHAT_ID: str = ""
LAST_SOURCES: dict[str, Any] = {}
LAST_SESSION_KEYS: dict[str, str] = {}
LAST_USER_MSG: dict[str, str] = {}
ACTIVE_CHAT_BY_SESSION: dict[str, str] = {}

WIRED_APPS: WeakSet[Any] = WeakSet()
WIRED_STRONG_APPS: dict[int, Any] = {}
CMD_HANDLER_MARKER = "_tuik_seo_cmd_handler"
CB_HANDLER_MARKER = "_tuik_seo_cb_handler"


def reset_for_tests() -> None:
    global CTX, LAST_GATEWAY, LATEST_ADAPTER, LAST_ACTIVE_CHAT_ID
    CTX = None
    LAST_GATEWAY = None
    LATEST_ADAPTER = None
    LAST_ACTIVE_CHAT_ID = ""
    for mapping in (
        LAST_SOURCES,
        LAST_SESSION_KEYS,
        LAST_USER_MSG,
        ACTIVE_CHAT_BY_SESSION,
        WIRED_STRONG_APPS,
    ):
        mapping.clear()
    WIRED_APPS.clear()
