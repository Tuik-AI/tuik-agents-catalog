"""Constants, Plain-English <-> Pro glossary, verified treg.to catalog IDs, and scoring defaults."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

TOOLSET = "seo_tools"

PROFILE_DIR = Path(__file__).resolve().parents[2]
RUNTIME_DIR = PROFILE_DIR / "runtime"
DEFAULT_DB_PATH = RUNTIME_DIR / "seo.db"
GENERATED_IMAGES_DIR = PROFILE_DIR / "cache" / "generated" / "images"

UX_MODES: tuple[str, ...] = ("simple", "pro")
DEFAULT_UX_MODE = "simple"

CADENCE_MODES: tuple[str, ...] = ("light", "standard", "power")
DEFAULT_CADENCE_MODE = "standard"

# 4-pillar Leading + Lagging Growth Score (0-100 total, 25 points each)
GROWTH_SCORE_WEIGHTS: dict[str, int] = {
    "site_health": 25,
    "work_shipped": 25,
    "ai_web_mentions": 25,
    "search_growth": 25,
}

GROWTH_PILLAR_META: dict[str, dict[str, Any]] = {
    "site_health": {
        "weight": 25,
        "db_column": "tech_health_25",
        "simple_label": "Site Health",
        "pro_label": "Technical & AI-Crawl Health",
        "simple_hint": "Pages readable by Google & AI, clean titles, no broken links",
    },
    "work_shipped": {
        "weight": 25,
        "db_column": "ship_velocity_25",
        "simple_label": "Work Shipped",
        "pro_label": "Ship Velocity & Asset Coverage",
        "simple_hint": "Weekly fixes verified live, comparison pages, links to pricing",
    },
    "ai_web_mentions": {
        "weight": 25,
        "db_column": "offsite_aeo_25",
        "simple_label": "AI & Web Mentions",
        "pro_label": "Off-Site & AI Visibility Footprint",
        "simple_hint": "Recommended by ChatGPT/Google AI, buyer threads answered, directories",
    },
    "search_growth": {
        "weight": 25,
        "db_column": "search_traction_25",
        "simple_label": "Search Growth",
        "pro_label": "Search Traction",
        "simple_hint": "Pages indexed, Page-1 & Top-3 search wins, Google clicks",
    },
}

# Bidirectional Plain-English <-> Pro Jargon Translation Glossary (plan §2.5)
JARGON_GLOSSARY: dict[str, dict[str, str]] = {
    "aeo": {
        "pro": "AEO / GEO",
        "simple": "Showing up in ChatGPT & Google AI",
        "explain": "how AI tools recommend you",
    },
    "geo": {
        "pro": "GEO (Generative Engine Optimization)",
        "simple": "Showing up in ChatGPT & Google AI",
        "explain": "how AI tools recommend you",
    },
    "serp": {
        "pro": "SERP",
        "simple": "Google search results",
        "explain": "Google search results page",
    },
    "paa": {
        "pro": "PAA (People Also Ask)",
        "simple": "Common questions people search on Google",
        "explain": "related questions on Google",
    },
    "kd": {
        "pro": "KD (Keyword Difficulty)",
        "simple": "How hard it is to beat competitors for this search",
        "explain": "competition difficulty score",
    },
    "ssr_parity": {
        "pro": "SSR / CSR Parity",
        "simple": "Can Google & AI actually read your page?",
        "explain": "page text visible without JavaScript",
    },
    "cwv": {
        "pro": "CWV (LCP / CLS / TBT)",
        "simple": "How fast and steady your page loads on a phone",
        "explain": "phone loading speed score",
    },
    "json_ld": {
        "pro": "JSON-LD / Schema",
        "simple": "Structured labels that tell Google & AI what you sell",
        "explain": "machine-readable page labels",
    },
    "canonical": {
        "pro": "Canonical URL",
        "simple": "Telling Google which version of a page is the main one",
        "explain": "main page version tag",
    },
    "cannibalization": {
        "pro": "Keyword Cannibalization",
        "simple": "Two of your pages competing against each other",
        "explain": "your own pages competing",
    },
    "internal_linking": {
        "pro": "Internal Linking",
        "simple": "Pointing popular posts to your signup & pricing pages",
        "explain": "links between your own pages",
    },
    "ghost_citation": {
        "pro": "Ghost Citation",
        "simple": "AI linked your page in the footnotes, but didn't recommend you by name",
        "explain": "linked in footnotes without naming you",
    },
    "unlinked_ai_mention": {
        "pro": "Unlinked AI Mention",
        "simple": "AI mentioned your name without linking to your website",
        "explain": "named without a website link",
    },
    "content_decay": {
        "pro": "Content Decay",
        "simple": "Older pages starting to slip in search",
        "explain": "older pages losing visitors",
    },
    "backlinks": {
        "pro": "Backlinks / DR / TF / CF",
        "simple": "Other trusted websites vouching for you",
        "explain": "links from trusted sites",
    },
    "gsc": {
        "pro": "GSC (Google Search Console)",
        "simple": "Your free Google search traffic report",
        "explain": "free Google search report",
    },
    "crux": {
        "pro": "CrUX (Field CWV)",
        "simple": "Real visitor speed data from Chrome",
        "explain": "real Chrome visitor speeds",
    },
    "orphan_page": {
        "pro": "Orphan Money Page",
        "simple": "An important signup or pricing page that none of your posts link to",
        "explain": "important page with no links",
    },
    "noindex": {
        "pro": "Meta Robots Noindex",
        "simple": "Your page is accidentally hidden from Google",
        "explain": "hidden from Google search",
    },
}

# Acronyms prohibited in unsolicited Simple Mode cards and summaries
SIMPLE_MODE_BANNED_ACRONYMS: tuple[str, ...] = (
    "AEO",
    "GEO",
    "SERP",
    "PAA",
    "KD",
    "DR",
    "TF/CF",
    "CWV",
    "LCP",
    "CLS",
    "TBT",
    "SSR",
    "CSR",
    "JSON-LD",
    "CrUX",
    "GSC",
)

SIMPLE_BANNED_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(a) for a in SIMPLE_MODE_BANNED_ACRONYMS) + r")\b"
)


def plain_label(term_key: str, ux_mode: str = DEFAULT_UX_MODE) -> str:
    """Return Plain-English or Pro label for a glossary key."""
    entry = JARGON_GLOSSARY.get(term_key)
    if not entry:
        return term_key.replace("_", " ").title()
    return entry["pro"] if ux_mode == "pro" else entry["simple"]


# Verified live treg.to catalog tool IDs (plan §4.2 — ZERO dead or BYOK-only IDs)
VERIFIED_TREG_TOOLS: dict[str, dict[str, str]] = {
    "fetch": {
        "raw_or_js": "litescrape.web.fetch",
        "scrape": "crawl4ai.web.scrape",
        "map": "crawl4ai.web.map",
        "crawl": "crawl4ai.web.crawl",
        "firecrawl_scrape": "firecrawl.web.scrape",
        "lighthouse": "dataforseo.on-page-lighthouse-live-json",
        "page_audit": "dataforseo.web.page.audit",
        "screenshot": "anyapi.web.screenshot",
    },
    "serp": {
        "google_budget": "crawl4ai.google.serp.organic",
        "google_ultra_cheap": "litescrape.google.serp.organic",
        "google_standard": "serper.web.search",
        "google_aio": "cloro.google.serp.organic",
        "google_advanced": "dataforseo.serp-google-organic-live-advanced",
        "bing_organic": "litescrape.bing.serp.organic",
        "autocomplete": "serper.google.serp.autocomplete",
    },
    "keywords": {
        "volume_batch": "seranking.google.keywords.volume",
        "domain_ranked": "seranking.google.domain.ranked_keywords",
        "domain_overview": "seranking.google.domain.overview",
        "domain_competitors": "seranking.google.domain.competitors",
        "dfs_keyword_overview": "dataforseo.dataforseo-labs-google-keyword-overview-live",
        "dfs_keyword_difficulty": "dataforseo.dataforseo-labs-google-bulk-keyword-difficulty-live",
        "dfs_search_intent": "dataforseo.dataforseo-labs-google-search-intent-live",
        "dfs_domain_intersection": "dataforseo.dataforseo-labs-google-domain-intersection-live",
        "dfs_keyword_ideas": "dataforseo.dataforseo-labs-google-keyword-ideas-live",
        "trends": "treg.google.keywords.trends",
    },
    "ai_search": {
        "chatgpt": "cloro.ai-search.chatgpt.scrape",
        "google_ai_mode": "cloro.google.serp.ai_mode",
        "google_ai_mode_budget": "crawl4ai.google.serp.ai_mode",
        "google_aio": "litescrape.google.serp.ai_overview",
        "gemini": "cloro.ai-search.gemini.scrape",
        "perplexity": "dataforseo.ai-optimization-perplexity-llm-responses-live",
        "perplexity_fast": "perplexity.web.answer.fast",
        "claude": "dataforseo.ai-optimization-claude-llm-responses-live",
        "bing_ai_mode": "cloro.bing.serp.ai_mode",
        "llm_mentions_metrics": "dataforseo.ai-optimization-llm-mentions-target-metrics-live",
    },
    "buyer_threads": {
        "reddit_posts": "crawl4ai.reddit.search.posts",
        "reddit_comments": "crawl4ai.reddit.post.comments",
        "x_posts": "crawl4ai.x.search.posts",
        "youtube_videos": "crawl4ai.youtube.search.videos",
        "youtube_captions": "crawl4ai.youtube.video.captions",
        "hackernews": "crawl4ai.hackernews.search.stories",
        "producthunt": "crawl4ai.producthunt.product.detail",
        "github": "crawl4ai.github.search.general",
    },
    "backlinks": {
        "dfs_summary": "dataforseo.web.backlinks.summary",
        "dfs_list": "dataforseo.web.backlinks.list",
        "dfs_intersection": "dataforseo.backlinks-domain-intersection-live",
        "moz_metrics": "moz.web.url.metrics",
        "majestic_summary": "majestic.web.backlinks.summary",
        "serpstat_summary": "serpstat.web.backlinks.summary",
        "content_mentions": "dataforseo.content-analysis-search-live",
    },
    "competitor": {
        "technologies": "dataforseo.domain-analytics-technologies-domain-technologies-live",
        "leadmagic_tech": "leadmagic.technographics",
        "dns_records": "crawl4ai.domains.dns.records",
        "whois": "crawl4ai.domains.whois.lookup",
        "watch_create": "crawl4ai.watch.create",
        "watch_changes": "crawl4ai.watch.changes",
    },
    "google_oauth": {
        "gsc_sites": "google-search-console.sites",
        "gsc_performance": "google-search-console.performance",
        "gsc_url_inspection": "google-search-console.url_inspection",
        "gsc_sitemaps": "google-search-console.sitemaps",
        "ga4_report": "google-analytics.report",
        "ga4_realtime": "google-analytics.realtime",
    },
}

# AI Search Engine metadata for querying, scoring, and Pillow cards
AI_ENGINES: dict[str, dict[str, Any]] = {
    "chatgpt": {
        "key": "chatgpt",
        "simple_name": "ChatGPT",
        "pro_name": "ChatGPT Search",
        "primary_tool_id": "cloro.ai-search.chatgpt.scrape",
        "fallback_tool_id": None,
        "accent_hex": "#10B981",
        "default_enabled": True,
    },
    "google_ai_mode": {
        "key": "google_ai_mode",
        "simple_name": "Google AI",
        "pro_name": "Google AI Mode",
        "primary_tool_id": "cloro.google.serp.ai_mode",
        "fallback_tool_id": "crawl4ai.google.serp.ai_mode",
        "accent_hex": "#3B82F6",
        "default_enabled": True,
    },
    "gemini": {
        "key": "gemini",
        "simple_name": "Gemini",
        "pro_name": "Google Gemini",
        "primary_tool_id": "cloro.ai-search.gemini.scrape",
        "fallback_tool_id": None,
        "accent_hex": "#8B5CF6",
        "default_enabled": True,
    },
    "perplexity": {
        "key": "perplexity",
        "simple_name": "Perplexity",
        "pro_name": "Perplexity AI",
        "primary_tool_id": "dataforseo.ai-optimization-perplexity-llm-responses-live",
        "fallback_tool_id": "perplexity.web.answer.fast",
        "accent_hex": "#06B6D4",
        "default_enabled": True,
    },
    "google_aio": {
        "key": "google_aio",
        "simple_name": "Google AI Summary",
        "pro_name": "Google AI Overview (AIO)",
        "primary_tool_id": "litescrape.google.serp.ai_overview",
        "fallback_tool_id": "cloro.google.serp.organic",
        "accent_hex": "#60A5FA",
        "default_enabled": False,
    },
    "claude": {
        "key": "claude",
        "simple_name": "Claude",
        "pro_name": "Anthropic Claude",
        "primary_tool_id": "dataforseo.ai-optimization-claude-llm-responses-live",
        "fallback_tool_id": None,
        "accent_hex": "#F59E0B",
        "default_enabled": False,
    },
    "bing_ai_mode": {
        "key": "bing_ai_mode",
        "simple_name": "Bing AI",
        "pro_name": "Bing Copilot / AI Mode",
        "primary_tool_id": "cloro.bing.serp.ai_mode",
        "fallback_tool_id": None,
        "accent_hex": "#14B8A6",
        "default_enabled": False,
    },
}

DEFAULT_AI_ENGINES: tuple[str, ...] = ("chatgpt", "google_ai_mode", "gemini", "perplexity")

# High-intent buyer search templates & intent scoring signals (Reddit, X, HN, YouTube)
BUYER_QUERY_TEMPLATES: tuple[str, ...] = (
    "best {topic} tool",
    "{topic} alternative",
    "recommend {topic} software",
    "switching from {competitor}",
    "{competitor} vs",
    "looking for {topic}",
)

HIGH_INTENT_PHRASES: dict[str, int] = {
    "alternative to": 3,
    "switching from": 3,
    "looking for a tool": 3,
    "what do you use for": 3,
    "best tool for": 3,
    "recommendations for": 2,
    "recommend a": 2,
    "anyone using": 2,
    "worth the price": 2,
    "too expensive": 2,
    "pricing": 1,
    " vs ": 2,
    "compare": 1,
    "migrating from": 3,
    "hate ": 1,
    "frustrated with": 2,
    "need a ": 2,
    "help me choose": 3,
}

# Local SQLite api_cache TTL defaults (seconds)
CACHE_TTLS_S: dict[str, int] = {
    "serp": 86_400,          # 24h
    "keywords": 604_800,     # 7d
    "volume": 2_592_000,     # 30d
    "crawl": 86_400,         # 24h
    "backlinks": 604_800,    # 7d
    "ai_visibility": 86_400, # 24h
    "buyer_threads": 21_600, # 6h
    "competitor": 604_800,   # 7d
    "google_oauth": 43_200,  # 12h
}

# Curated high-DR starter directory waves (user submits manually — never bypasses logins/CAPTCHAs)
STARTER_DIRECTORY_WAVES: tuple[dict[str, Any], ...] = (
    {"wave": 1, "name": "AlternativeTo", "submit_url": "https://alternativeto.net/manage-apps/"},
    {"wave": 1, "name": "SaaSHub", "submit_url": "https://www.saashub.com/services/submit"},
    {"wave": 1, "name": "G2", "submit_url": "https://sell.g2.com/create-a-profile"},
    {"wave": 1, "name": "Capterra", "submit_url": "https://www.capterra.com/vendors/sign-up"},
    {"wave": 1, "name": "StackShare", "submit_url": "https://stackshare.io/"},
    {"wave": 2, "name": "Product Hunt", "submit_url": "https://www.producthunt.com/posts/new"},
    {"wave": 2, "name": "Show HN (Hacker News)", "submit_url": "https://news.ycombinator.com/submit"},
    {"wave": 2, "name": "Trustpilot", "submit_url": "https://business.trustpilot.com/"},
    {"wave": 2, "name": "Crunchbase", "submit_url": "https://www.crunchbase.com/"},
    {"wave": 3, "name": "There's An AI For That", "submit_url": "https://theresanaiforthat.com/submit/"},
    {"wave": 3, "name": "Futurepedia", "submit_url": "https://www.futurepedia.io/submit-tool"},
    {"wave": 3, "name": "LibHunt", "submit_url": "https://www.libhunt.com/"},
    {"wave": 4, "name": "Official MCP Registry", "submit_url": "https://registry.modelcontextprotocol.io/"},
    {"wave": 4, "name": "GitHub Awesome Lists", "submit_url": "https://github.com/sindresorhus/awesome"},
    {"wave": 5, "name": "BetaList", "submit_url": "https://betalist.com/submit"},
)

# Deterministic page-type classification (matches crawled_pages.page_type CHECK)
MONEY_PATH_FRAGMENTS: tuple[str, ...] = (
    "/pricing",
    "/plans",
    "/buy",
    "/signup",
    "/sign-up",
    "/register",
    "/demo",
    "/book-a-demo",
    "/contact",
    "/product",
    "/products",
    "/features",
    "/solutions",
    "/use-cases",
    "/use-case",
    "/agents",
    "/enterprise",
)

VS_PATH_FRAGMENTS: tuple[str, ...] = (
    "/vs/",
    "/vs-",
    "-vs-",
    "/compare",
    "-alternative",
    "/alternatives",
)

BLOG_PATH_FRAGMENTS: tuple[str, ...] = (
    "/blog",
    "/articles",
    "/guides",
    "/guide",
    "/learn",
    "/resources",
    "/news",
    "/post",
    "/posts",
)

DOCS_PATH_FRAGMENTS: tuple[str, ...] = (
    "/docs",
    "/documentation",
    "/api",
    "/reference",
    "/help",
    "/kb",
    "/support",
)

TOOL_PATH_FRAGMENTS: tuple[str, ...] = (
    "/tools",
    "/tool/",
    "/calculator",
    "/generator",
    "/checker",
    "/grader",
    "/free-",
)

AI_REFERRAL_REGEX = r"chatgpt|openai|perplexity|claude|anthropic|gemini|copilot|you\.com|phind"


def classify_page_type(url: str) -> str:
    """Classify a URL path into crawled_pages.page_type."""
    from urllib.parse import urlparse

    path = (urlparse(url).path or "/").lower().rstrip("/")
    if not path or path == "/":
        return "home"
    if any(frag in path for frag in VS_PATH_FRAGMENTS):
        return "vs"
    if any(frag in path for frag in TOOL_PATH_FRAGMENTS):
        return "tool"
    if any(frag in path for frag in MONEY_PATH_FRAGMENTS):
        return "money"
    if any(frag in path for frag in DOCS_PATH_FRAGMENTS):
        return "docs"
    if any(frag in path for frag in BLOG_PATH_FRAGMENTS):
        return "blog"
    return "other"


def health_dot_and_band(score_ratio: float) -> tuple[str, str]:
    """Return (emoji, band_name) for a 0.0-1.0 ratio."""
    if score_ratio >= 0.72:
        return "🟢", "strong"
    if score_ratio >= 0.45:
        return "🟡", "growing"
    return "🔴", "needs_work"
