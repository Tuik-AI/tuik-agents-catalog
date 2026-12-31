"""OpenAI-compatible JSON schemas for all 16 Tuik SEO Agent tools."""

from __future__ import annotations

from typing import Any

MANAGE_PROJECT_SCHEMA: dict[str, Any] = {
    "name": "seo_manage_project",
    "description": (
        "Add, list, switch, update, pause, or delete tracked websites, manage competitors or target keywords, "
        "switch Plain-English Simple Mode vs. Pro Mode, or set/clear an optional user-requested daily budget cap "
        "(default is unlimited / NULL — never invent a default cap)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": [
                    "add",
                    "list",
                    "switch",
                    "update",
                    "delete",
                    "add_competitor",
                    "remove_competitor",
                    "add_keywords",
                    "set_mode",
                    "set_budget",
                    "pause",
                ],
                "description": "Project management action to perform.",
            },
            "domain": {"type": "string", "description": "Website domain (e.g. example.com)."},
            "name": {"type": "string", "description": "Friendly brand or site name."},
            "base_url": {"type": "string", "description": "Optional canonical homepage URL (defaults to https://<domain>)."},
            "project_ref": {"type": "string", "description": "Project ID, slug, domain, or name for switch/update/delete."},
            "competitor_domain": {"type": "string", "description": "Competitor domain to add or remove."},
            "competitor_name": {"type": "string", "description": "Competitor brand name."},
            "keywords": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Target buyer keywords to track.",
            },
            "language": {"type": "string", "description": "Preferred language code (default 'en')."},
            "country_code": {"type": "string", "description": "Target country code (default 'US')."},
            "cadence_mode": {"type": "string", "enum": ["light", "standard", "power"]},
            "ux_mode": {
                "type": "string",
                "enum": ["simple", "pro"],
                "description": "Language complexity mode ('simple' = Plain English default, 'pro' = Technical details).",
            },
            "daily_budget_usd": {
                "type": ["number", "null"],
                "description": "Optional user-requested daily spend cap in USD. Omit or set null/0 for unlimited.",
            },
            "clear_daily_budget": {
                "type": "boolean",
                "description": "Set true to remove a previously set daily cap and return to unlimited.",
            },
            "paused_until_utc": {
                "type": ["string", "null"],
                "description": "Optional ISO date/timestamp to pause weekly streak reminders, or null to resume.",
            },
            "brand_facts": {
                "type": "object",
                "description": "Verified brand facts (category, pricing, differentiators, not_confused_with aliases).",
            },
            "chat_id": {"type": "string", "description": "Optional Telegram chat ID for per-chat active site and ux_mode."},
        },
        "required": ["action"],
    },
}

GET_PROJECT_STATE_SCHEMA: dict[str, Any] = {
    "name": "seo_get_project_state",
    "description": (
        "Read the active website's full saved state: competitors, tracked keywords, recent page checkups, "
        "active weekly missions, Completed Work Vault, latest Growth Score, transparent 7-day usage summary, "
        "UX mode, and free Google Search Console / GA4 connection status."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "project_ref": {"type": "string", "description": "Optional site slug, domain, or ID (defaults to active site)."},
            "chat_id": {"type": "string", "description": "Optional chat ID."},
        },
    },
}

CHECKUP_URL_SCHEMA: dict[str, Any] = {
    "name": "seo_checkup_url",
    "description": (
        "Run a live 60-second Website Checkup on a single URL: compares raw HTML vs. rendered JavaScript HTML, "
        "audits title pixel width, headings, structured labels, AI-answer readiness, and writing quality, "
        "optionally runs mobile speed checks (Lighthouse), saves results, and returns Plain-English 3-beat fixes "
        "(plus optional Pro/Dev diagnostics)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "Public http(s) URL to check (defaults to active site homepage)."},
            "include_lighthouse": {
                "type": "boolean",
                "description": "Set true to also run a Google Lighthouse mobile speed & SEO audit.",
            },
            "force_refresh": {"type": "boolean", "description": "Bypass local 24h cache for a fresh live fetch."},
            "project_ref": {"type": "string", "description": "Optional project slug/domain/ID."},
            "chat_id": {"type": "string", "description": "Optional chat ID."},
        },
    },
}

SITE_CRAWL_AND_LINKS_SCHEMA: dict[str, Any] = {
    "name": "seo_site_crawl_and_links",
    "description": (
        "Map a website's URLs, inspect robots.txt (AI crawler permissions) & sitemap.xml, batch-crawl key pages, "
        "build the contextual internal-link graph, and identify orphan signup/pricing pages plus specific "
        "reverse internal-linking edits."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "domain": {"type": "string", "description": "Target domain (defaults to active site)."},
            "max_pages": {
                "type": "integer",
                "description": "Maximum number of pages to scrape and link-graph (default 15, max 50).",
            },
            "force_refresh": {"type": "boolean", "description": "Bypass local cache for a fresh crawl."},
            "project_ref": {"type": "string"},
            "chat_id": {"type": "string"},
        },
    },
}

CHECK_SERP_AND_KEYWORDS_SCHEMA: dict[str, Any] = {
    "name": "seo_check_serp_and_keywords",
    "description": (
        "Check live Google search rankings, multi-URL competing-page cannibalization, common Google questions (PAA), "
        "batch keyword search volumes, and existing domain ranked keywords."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "keywords": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Keywords to check live on Google (defaults to tracked project keywords).",
            },
            "include_volume": {"type": "boolean", "description": "Fetch batch monthly search volume (default true)."},
            "include_domain_ranked": {
                "type": "boolean",
                "description": "Also pull the domain's currently ranked Google keywords.",
            },
            "serp_provider": {
                "type": "string",
                "enum": ["auto", "crawl4ai", "serper", "cloro", "litescrape"],
                "description": "Search provider preference (default 'auto').",
            },
            "country_code": {"type": "string", "description": "2-letter country code (defaults to project country)."},
            "force_refresh": {"type": "boolean"},
            "project_ref": {"type": "string"},
            "chat_id": {"type": "string"},
        },
    },
}

CHECK_AI_VISIBILITY_SCHEMA: dict[str, Any] = {
    "name": "seo_check_ai_visibility",
    "description": (
        "Test real buyer questions across ChatGPT, Google AI, Gemini, and Perplexity to measure how often "
        "AI assistants name your brand vs. link your website, spot footnote-only Ghost Citations and brand confusion, "
        "compare against competitors, and save longitudinal results."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "prompts": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Buyer questions to ask AI assistants (defaults to saved project prompts or auto-generated buyer prompts).",
            },
            "engines": {
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": ["chatgpt", "google_ai_mode", "gemini", "perplexity", "google_aio", "claude", "bing_ai_mode"],
                },
                "description": "AI assistants to query (default: chatgpt, google_ai_mode, gemini, perplexity).",
            },
            "runs_per_prompt": {
                "type": "integer",
                "description": "Repeat runs per prompt/engine (default 1, max 3).",
            },
            "prompt_type": {
                "type": "string",
                "enum": ["buyer_words", "category_words", "branded_accuracy"],
            },
            "force_refresh": {"type": "boolean"},
            "project_ref": {"type": "string"},
            "chat_id": {"type": "string"},
        },
    },
}

SCAN_BUYER_THREADS_SCHEMA: dict[str, Any] = {
    "name": "seo_scan_buyer_threads",
    "description": (
        "Find live Reddit, X, Hacker News, and YouTube threads where buyers are asking for recommendations "
        "or competitor alternatives, score buyer intent (1-10), optionally badge threads ranking on Google Page 1, "
        "and save draft-only helpful reply opportunities (never auto-posts)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "queries": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Search queries (defaults to project category/competitor buyer patterns).",
            },
            "sources": {
                "type": "array",
                "items": {"type": "string", "enum": ["reddit", "x", "youtube", "hackernews"]},
                "description": "Platforms to scan (default: reddit, x, hackernews, youtube).",
            },
            "check_google_page1": {
                "type": "boolean",
                "description": "Cross-check top threads on Google to badge threads already ranking on Page 1.",
            },
            "fetch_top_reddit_comments": {
                "type": "boolean",
                "description": "Fetch comments for the top Reddit threads to ground reply drafts.",
            },
            "max_results_per_source": {"type": "integer", "description": "Max items per platform (default 6, max 15)."},
            "project_ref": {"type": "string"},
            "chat_id": {"type": "string"},
        },
    },
}

ANALYZE_COMPETITOR_SCHEMA: dict[str, Any] = {
    "name": "seo_analyze_competitor",
    "description": (
        "Run a Competitor X-Ray: pulls a rival's search footprint, top ranked keywords, overlapping competitors, "
        "website authority/backlinks, and live homepage/pricing scrape to detect pricing changes and build a "
        "'You vs. Competitor' comparison gap dossier."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "competitor_domain": {"type": "string", "description": "Competitor domain (e.g. n8n.io)."},
            "competitor_name": {"type": "string", "description": "Friendly competitor name."},
            "pricing_url": {"type": "string", "description": "Optional explicit competitor pricing URL."},
            "force_refresh": {"type": "boolean"},
            "project_ref": {"type": "string"},
            "chat_id": {"type": "string"},
        },
        "required": ["competitor_domain"],
    },
}

CHECK_BACKLINKS_AND_MENTIONS_SCHEMA: dict[str, Any] = {
    "name": "seo_check_backlinks_and_mentions",
    "description": (
        "Check who vouches for your site across the web (referring domains, authority metrics), hunt for "
        "unlinked web mentions of your brand name, and manage/seed your Wave 1-5 directory listing tracker."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "domain": {"type": "string", "description": "Target domain (defaults to active site)."},
            "brand_query": {"type": "string", "description": "Brand name to search for unlinked web mentions."},
            "seed_directories": {
                "type": "boolean",
                "description": "Seed starter Wave 1-5 directories if none are tracked yet (default true).",
            },
            "directory_update": {
                "type": "object",
                "description": "Optional update for a directory listing: {directory_name, status, listing_url, wave, submit_url}.",
            },
            "force_refresh": {"type": "boolean"},
            "project_ref": {"type": "string"},
            "chat_id": {"type": "string"},
        },
    },
}

MANAGE_MISSIONS_SCHEMA: dict[str, Any] = {
    "name": "seo_manage_missions",
    "description": (
        "Create, list, pick, snooze, skip, or complete weekly High-Impact Growth Missions, or check due "
        "+14d/+30d/+60d past-win checkbacks. Marking a mission shipped can trigger live verification."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["create", "list", "get", "pick_active", "snooze", "skip", "mark_shipped", "due_checkbacks"],
            },
            "mission_id": {"type": "integer", "description": "Mission ID for get/pick_active/snooze/skip/mark_shipped."},
            "title": {"type": "string", "description": "Clear, plain-English mission title."},
            "skill_name": {"type": "string", "description": "Mission category (e.g. title-rewrite, vs-page, internal-linking, site-health)."},
            "target_url": {"type": "string", "description": "Website URL that this mission updates or publishes."},
            "deliverable_md": {"type": "string", "description": "Copy-paste ready deliverable text or steps."},
            "verify_rule": {
                "type": "object",
                "description": "Live verification rule, e.g. {check_type: 'title_contains'|'h1_contains'|'link_to'|'schema_type'|'text_contains'|'page_live', expected: '...'}",
            },
            "status_filter": {"type": "string", "enum": ["queued", "active", "snoozed", "shipped", "verified_live", "skipped"]},
            "project_ref": {"type": "string"},
            "chat_id": {"type": "string"},
        },
        "required": ["action"],
    },
}

VERIFY_SHIPPED_LIVE_SCHEMA: dict[str, Any] = {
    "name": "seo_verify_shipped_live",
    "description": (
        "Re-fetch a single live URL right now to verify that the user's title, headline, link, structured label, "
        "or new page change is actually live. When verified, logs it to the Completed Work Vault, schedules "
        "+14d/+30d/+60d checkbacks, extends the shipping streak, and recalculates the Growth Score."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "mission_id": {"type": "integer", "description": "Optional mission ID to verify and mark verified_live."},
            "url": {"type": "string", "description": "Live URL to re-fetch (falls back to mission target_url or site homepage)."},
            "check_type": {
                "type": "string",
                "enum": ["page_live", "title_contains", "h1_contains", "link_to", "schema_type", "text_contains"],
                "description": "What to verify on the live page.",
            },
            "expected": {"type": "string", "description": "Expected substring, target URL fragment, or schema type."},
            "project_ref": {"type": "string"},
            "chat_id": {"type": "string"},
        },
    },
}

COMPUTE_GROWTH_SCORE_SCHEMA: dict[str, Any] = {
    "name": "seo_compute_growth_score",
    "description": (
        "Compute the 4-pillar 0-100 Growth Score (Site Health 25, Work Shipped 25, AI & Web Mentions 25, "
        "Search Growth 25) from stored checkups, verified work, AI visibility runs, buyer threads, and search "
        "snapshots, and save the weekly snapshot."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "week_iso": {"type": "string", "description": "Optional ISO week string like 2026-W52 (defaults to current week)."},
            "project_ref": {"type": "string"},
            "chat_id": {"type": "string"},
        },
    },
}

CONNECT_GOOGLE_OAUTH_SCHEMA: dict[str, Any] = {
    "name": "seo_connect_google_oauth",
    "description": (
        "Generate a 1-tap FREE ($0/call) Google consent link or check connection status for Google Search Console "
        "(read-only) and Google Analytics GA4."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["connect_url", "status"], "description": "Action to perform (default 'connect_url')."},
            "platforms": {
                "type": "array",
                "items": {"type": "string", "enum": ["google-search-console", "google-analytics"]},
                "description": "Google platforms to connect (default: both).",
            },
            "gsc_site_url": {"type": "string", "description": "Optional Search Console property URL to save."},
            "ga4_property_id": {"type": "string", "description": "Optional GA4 property ID to save."},
            "project_ref": {"type": "string"},
            "chat_id": {"type": "string"},
        },
    },
}

PULL_GOOGLE_TELEMETRY_SCHEMA: dict[str, Any] = {
    "name": "seo_pull_google_telemetry",
    "description": (
        "Pull first-party FREE ($0/call) Google Search Console clicks, impressions, low-CTR opportunities, sitemaps, "
        "or URL indexation inspection, plus GA4 organic and AI-assistant referral sessions (ChatGPT, Perplexity, "
        "Claude, Gemini) when connected, with friendly setup guidance if not connected yet."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "report_type": {
                "type": "string",
                "enum": ["overview", "gsc_performance", "gsc_sitemaps", "gsc_url_inspection", "ga4_organic_and_ai"],
                "description": "Which first-party Google report to pull (default 'overview').",
            },
            "days": {"type": "integer", "description": "Lookback window in days (default 28, max 90)."},
            "inspect_url": {"type": "string", "description": "Specific page URL for gsc_url_inspection."},
            "gsc_site_url": {"type": "string", "description": "Optional explicit Search Console property URL."},
            "ga4_property_id": {"type": "string", "description": "Optional explicit GA4 numeric property ID."},
            "force_refresh": {"type": "boolean"},
            "project_ref": {"type": "string"},
            "chat_id": {"type": "string"},
        },
    },
}

LINT_DRAFT_SCHEMA: dict[str, Any] = {
    "name": "seo_lint_draft",
    "description": (
        "Quality-check any draft page title, blog post, comparison page, or community reply before handing it to "
        "the user: checks for robotic AI clichés, em/en dashes, prose semicolons, Google title truncation pixels, "
        "and AI-answer readiness."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "Draft body text or reply to lint."},
            "title": {"type": "string", "description": "Optional page title to check for Google desktop/mobile truncation."},
            "content_type": {
                "type": "string",
                "enum": ["article", "title", "reply", "vs_page", "landing_page"],
                "description": "Type of draft being checked (default 'article').",
            },
            "ux_mode": {"type": "string", "enum": ["simple", "pro"]},
            "chat_id": {"type": "string"},
        },
        "required": ["text"],
    },
}

RENDER_CARD_SCHEMA: dict[str, Any] = {
    "name": "seo_render_card",
    "description": (
        "Render a crisp dark-mode visual PNG card into cache/generated/images/ and return a MEDIA:<path> line "
        "for Telegram delivery. Supports 'growth_scorecard', 'ai_visibility', and 'growth_trend'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "card_type": {
                "type": "string",
                "enum": ["growth_scorecard", "ai_visibility", "growth_trend"],
                "description": "Which visual card to render.",
            },
            "ux_mode": {
                "type": "string",
                "enum": ["simple", "pro"],
                "description": "Override label mode (defaults to chat's saved ux_mode, which defaults to 'simple').",
            },
            "project_ref": {"type": "string"},
            "chat_id": {"type": "string"},
        },
        "required": ["card_type"],
    },
}

ALL_SCHEMAS: tuple[dict[str, Any], ...] = (
    MANAGE_PROJECT_SCHEMA,
    GET_PROJECT_STATE_SCHEMA,
    CHECKUP_URL_SCHEMA,
    SITE_CRAWL_AND_LINKS_SCHEMA,
    CHECK_SERP_AND_KEYWORDS_SCHEMA,
    CHECK_AI_VISIBILITY_SCHEMA,
    SCAN_BUYER_THREADS_SCHEMA,
    ANALYZE_COMPETITOR_SCHEMA,
    CHECK_BACKLINKS_AND_MENTIONS_SCHEMA,
    MANAGE_MISSIONS_SCHEMA,
    VERIFY_SHIPPED_LIVE_SCHEMA,
    COMPUTE_GROWTH_SCORE_SCHEMA,
    CONNECT_GOOGLE_OAUTH_SCHEMA,
    PULL_GOOGLE_TELEMETRY_SCHEMA,
    LINT_DRAFT_SCHEMA,
    RENDER_CARD_SCHEMA,
)
