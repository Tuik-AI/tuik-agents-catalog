"""Hermes plugin registering Celeste's 9 sandboxed astrology and live-source tools."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any

_PLUGIN_DIR = str(Path(__file__).resolve().parent)
if _PLUGIN_DIR not in sys.path:
    sys.path.insert(0, _PLUGIN_DIR)

from astro_tool_handlers import (  # noqa: E402
    handle_electional_windows,
    handle_live_sources,
    handle_lunar_calendar,
    handle_manage_profile,
    handle_natal_chart,
    handle_render_wheel,
    handle_sky_and_transits,
    handle_synastry,
    handle_yearly_forecast,
)
from astro_tool_schemas import (  # noqa: E402
    ELECTIONAL_WINDOWS_SCHEMA,
    LIVE_SOURCES_SCHEMA,
    LUNAR_CALENDAR_SCHEMA,
    MANAGE_PROFILE_SCHEMA,
    NATAL_CHART_SCHEMA,
    RENDER_WHEEL_SCHEMA,
    SKY_AND_TRANSITS_SCHEMA,
    SYNASTRY_SCHEMA,
    YEARLY_FORECAST_SCHEMA,
)

TOOLSET = "astro_tools"


def register(ctx: Any) -> None:
    for schema, handler in (
        (MANAGE_PROFILE_SCHEMA, handle_manage_profile),
        (NATAL_CHART_SCHEMA, handle_natal_chart),
        (SKY_AND_TRANSITS_SCHEMA, handle_sky_and_transits),
        (YEARLY_FORECAST_SCHEMA, handle_yearly_forecast),
        (SYNASTRY_SCHEMA, handle_synastry),
        (LUNAR_CALENDAR_SCHEMA, handle_lunar_calendar),
        (ELECTIONAL_WINDOWS_SCHEMA, handle_electional_windows),
        (LIVE_SOURCES_SCHEMA, handle_live_sources),
        (RENDER_WHEEL_SCHEMA, handle_render_wheel),
    ):
        ctx.register_tool(name=schema["name"], toolset=TOOLSET, schema=schema, handler=handler)
