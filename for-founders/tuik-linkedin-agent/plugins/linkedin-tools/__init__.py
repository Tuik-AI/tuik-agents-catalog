"""linkedin_tools — sandboxed LinkedIn publishing, research, and voice toolkit.

The plugin loader imports this package as ``user_plugins.linkedin-tools``; sibling
modules are imported by plain name, so this file inserts its own directory on
``sys.path`` before importing handlers.
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any

_TOOLS_DIR = str(Path(__file__).resolve().parent)
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from li_handlers import (  # noqa: E402,F401
    _h_check_post,
    _h_draft_delete,
    _h_draft_list,
    _h_draft_save,
    _h_export_csv,
    _h_fetch_comments,
    _h_fetch_post,
    _h_fetch_profile,
    _h_fetch_user_posts,
    _h_search_posts,
    _h_story_get,
    _h_story_save,
    _h_voice_get,
    _h_voice_reset,
    _h_voice_save_example,
    _h_voice_save_negative,
    _h_voice_save_profile,
    _h_zernio_analytics,
    _h_zernio_cancel_post,
    _h_zernio_connect_url,
    _h_zernio_list_posts,
    _h_zernio_publish,
    _h_zernio_status,
    _on_transform_tool_result,
    _record_zernio_publish_ui,
)
from li_schemas import TOOLS  # noqa: E402

__all__ = ["TOOLS", "register"]


def register(ctx: Any) -> None:
    for name, description, schema, handler in TOOLS:
        ctx.register_tool(
            name=name,
            toolset="linkedin_tools",
            schema={"name": name, "description": description, "parameters": schema},
            handler=handler,
        )
    ctx.register_hook("transform_tool_result", _on_transform_tool_result)
