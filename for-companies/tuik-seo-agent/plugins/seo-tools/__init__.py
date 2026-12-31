"""Hermes plugin registering Tuik SEO Agent's 16 sandboxed SEO & AI-visibility tools."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any

_PLUGIN_DIR = str(Path(__file__).resolve().parent)
if _PLUGIN_DIR not in sys.path:
    sys.path.insert(0, _PLUGIN_DIR)

from seo_constants import TOOLSET  # noqa: E402
from seo_tool_handlers import (  # noqa: E402
    handle_analyze_competitor,
    handle_check_ai_visibility,
    handle_check_backlinks_and_mentions,
    handle_check_serp_and_keywords,
    handle_checkup_url,
    handle_compute_growth_score,
    handle_connect_google_oauth,
    handle_get_project_state,
    handle_lint_draft,
    handle_manage_missions,
    handle_manage_project,
    handle_pull_google_telemetry,
    handle_render_card,
    handle_scan_buyer_threads,
    handle_site_crawl_and_links,
    handle_verify_shipped_live,
)
from seo_tool_schemas import (  # noqa: E402
    ANALYZE_COMPETITOR_SCHEMA,
    CHECK_AI_VISIBILITY_SCHEMA,
    CHECK_BACKLINKS_AND_MENTIONS_SCHEMA,
    CHECK_SERP_AND_KEYWORDS_SCHEMA,
    CHECKUP_URL_SCHEMA,
    COMPUTE_GROWTH_SCORE_SCHEMA,
    CONNECT_GOOGLE_OAUTH_SCHEMA,
    GET_PROJECT_STATE_SCHEMA,
    LINT_DRAFT_SCHEMA,
    MANAGE_MISSIONS_SCHEMA,
    MANAGE_PROJECT_SCHEMA,
    PULL_GOOGLE_TELEMETRY_SCHEMA,
    RENDER_CARD_SCHEMA,
    SCAN_BUYER_THREADS_SCHEMA,
    SITE_CRAWL_AND_LINKS_SCHEMA,
    VERIFY_SHIPPED_LIVE_SCHEMA,
)

TOOL_REGISTRY: tuple[tuple[dict[str, Any], Any], ...] = (
    (MANAGE_PROJECT_SCHEMA, handle_manage_project),
    (GET_PROJECT_STATE_SCHEMA, handle_get_project_state),
    (CHECKUP_URL_SCHEMA, handle_checkup_url),
    (SITE_CRAWL_AND_LINKS_SCHEMA, handle_site_crawl_and_links),
    (CHECK_SERP_AND_KEYWORDS_SCHEMA, handle_check_serp_and_keywords),
    (CHECK_AI_VISIBILITY_SCHEMA, handle_check_ai_visibility),
    (SCAN_BUYER_THREADS_SCHEMA, handle_scan_buyer_threads),
    (ANALYZE_COMPETITOR_SCHEMA, handle_analyze_competitor),
    (CHECK_BACKLINKS_AND_MENTIONS_SCHEMA, handle_check_backlinks_and_mentions),
    (MANAGE_MISSIONS_SCHEMA, handle_manage_missions),
    (VERIFY_SHIPPED_LIVE_SCHEMA, handle_verify_shipped_live),
    (COMPUTE_GROWTH_SCORE_SCHEMA, handle_compute_growth_score),
    (CONNECT_GOOGLE_OAUTH_SCHEMA, handle_connect_google_oauth),
    (PULL_GOOGLE_TELEMETRY_SCHEMA, handle_pull_google_telemetry),
    (LINT_DRAFT_SCHEMA, handle_lint_draft),
    (RENDER_CARD_SCHEMA, handle_render_card),
)


def register(ctx: Any) -> None:
    """Register all 16 seo_* tools into Hermes under the seo_tools toolset."""
    for schema, handler in TOOL_REGISTRY:
        ctx.register_tool(
            name=schema["name"],
            toolset=TOOLSET,
            schema=schema,
            handler=handler,
            check_fn=lambda: True,
            description=schema["description"],
        )
