"""Hermes plugin registering the four sandboxed parenting-agent tools."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any

_PLUGIN_DIR = str(Path(__file__).resolve().parent)
if _PLUGIN_DIR not in sys.path:
    sys.path.insert(0, _PLUGIN_DIR)

from parenting_tool_handlers import (  # noqa: E402
    handle_blw_planner,
    handle_daily_log,
    handle_family_profile,
    handle_milk_planner,
)
from parenting_tool_schemas import (  # noqa: E402
    BLW_PLANNER_SCHEMA,
    DAILY_LOG_SCHEMA,
    FAMILY_PROFILE_SCHEMA,
    MILK_PLANNER_SCHEMA,
)

TOOLSET = "parenting_tools"


def register(ctx: Any) -> None:
    for schema, handler in (
        (FAMILY_PROFILE_SCHEMA, handle_family_profile),
        (DAILY_LOG_SCHEMA, handle_daily_log),
        (MILK_PLANNER_SCHEMA, handle_milk_planner),
        (BLW_PLANNER_SCHEMA, handle_blw_planner),
    ):
        ctx.register_tool(name=schema["name"], toolset=TOOLSET, schema=schema, handler=handler)
