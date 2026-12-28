"""Hermes plugin registering the six consolidated competitor-analysis-agent tools."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any

_PLUGIN_DIR = str(Path(__file__).resolve().parent)
if _PLUGIN_DIR not in sys.path:
    sys.path.insert(0, _PLUGIN_DIR)

from comp_http_utils import clear_api_cache, reset_turn_budget  # noqa: E402, F401
from comp_tool_handlers import (  # noqa: E402
    handle_analyze_website,
    handle_brand_focus,
    handle_discover,
    handle_fetch_reviews,
    handle_render_matrix,
    handle_social_and_channels,
)
from comp_tool_schemas import (  # noqa: E402
    ANALYZE_WEBSITE_SCHEMA,
    BRAND_FOCUS_SCHEMA,
    DISCOVER_SCHEMA,
    FETCH_REVIEWS_SCHEMA,
    RENDER_MATRIX_SCHEMA,
    SOCIAL_CHANNELS_SCHEMA,
)

TOOLSET = "competitor_tools"


def register(ctx: Any) -> None:
    for schema, handler in (
        (BRAND_FOCUS_SCHEMA, handle_brand_focus),
        (DISCOVER_SCHEMA, handle_discover),
        (ANALYZE_WEBSITE_SCHEMA, handle_analyze_website),
        (SOCIAL_CHANNELS_SCHEMA, handle_social_and_channels),
        (FETCH_REVIEWS_SCHEMA, handle_fetch_reviews),
        (RENDER_MATRIX_SCHEMA, handle_render_matrix),
    ):
        ctx.register_tool(name=schema["name"], toolset=TOOLSET, schema=schema, handler=handler)
