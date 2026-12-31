"""Hardened treg.to REST & Managed Auth OAuth client for tuik-seo-agent.

100% Python standard library (urllib.request).

CRITICAL RULES:
- ZERO DEFAULT SPENDING CAPS: Never block calls or send a restrictive
  X-Treg-Route-Max-Cost header by default. Daily spend enforcement triggers
  ONLY when a project has an explicit non-NULL positive daily_budget_usd set
  by the user via /budget.
- Transparently records X-Treg-Cost-Micro, X-Treg-Cache, X-Treg-Call-Id into
  treg_spend_ledger and supports scoped SQLite api_cache TTL caching.
- Never logs TREG_TOKEN and never proxies raw treg.to 402/429/403 bodies.
"""
from __future__ import annotations

import contextlib
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import re
import time
from typing import Any
import urllib.error
import urllib.request
from urllib.parse import quote, urlencode
import uuid

try:
    from .seo_http_utils import (
        _SAFE_OPENER,
        get_env_var,
        sanitize_untrusted_text,
        scrub_live_secrets,
        strip_invisible_and_bidi,
        validate_public_http_url,
    )
except ImportError:
    from seo_http_utils import (
        _SAFE_OPENER,
        get_env_var,
        sanitize_untrusted_text,
        scrub_live_secrets,
        strip_invisible_and_bidi,
        validate_public_http_url,
    )

logger = logging.getLogger(__name__)

TREG_API_BASE = "https://treg.to"
TREG_CALL_BASE = f"{TREG_API_BASE}/call"

# Live-verified HTTP methods from https://treg.to/catalog/endpoints/<id>
ENDPOINT_METHODS: dict[str, str] = {
    # GET endpoints
    "litescrape.web.fetch": "GET",
    "litescrape.google.serp.organic": "GET",
    "litescrape.bing.serp.organic": "GET",
    "litescrape.google.serp.ai_overview": "GET",
    "crawl4ai.google.serp.organic": "GET",
    "crawl4ai.google.serp.ai_mode": "GET",
    "crawl4ai.watch.changes": "GET",
    "seranking.google.domain.overview": "GET",
    "seranking.google.domain.ranked_keywords": "GET",
    "seranking.google.domain.competitors": "GET",
    "majestic.web.backlinks.summary": "GET",
    "google-search-console.sites": "GET",
    "google-search-console.sitemaps": "GET",
    # POST endpoints
    "serper.web.search": "POST",
    "serper.google.serp.autocomplete": "POST",
    "cloro.google.serp.organic": "POST",
    "cloro.google.serp.ai_mode": "POST",
    "cloro.bing.serp.ai_mode": "POST",
    "cloro.ai-search.chatgpt.scrape": "POST",
    "cloro.ai-search.gemini.scrape": "POST",
    "crawl4ai.web.scrape": "POST",
    "crawl4ai.web.map": "POST",
    "crawl4ai.web.crawl": "POST",
    "crawl4ai.reddit.search.posts": "POST",
    "crawl4ai.reddit.post.comments": "POST",
    "crawl4ai.x.search.posts": "POST",
    "crawl4ai.youtube.search.videos": "POST",
    "crawl4ai.youtube.video.captions": "POST",
    "crawl4ai.hackernews.search.stories": "POST",
    "crawl4ai.producthunt.product.detail": "POST",
    "crawl4ai.github.search.general": "POST",
    "crawl4ai.domains.dns.records": "POST",
    "crawl4ai.domains.whois.lookup": "POST",
    "crawl4ai.watch.create": "POST",
    "seranking.google.keywords.volume": "POST",
    "moz.web.url.metrics": "POST",
    "firecrawl.web.scrape": "POST",
    "serpstat.web.backlinks.summary": "POST",
    "leadmagic.technographics": "POST",
    "anyapi.web.screenshot": "POST",
    "perplexity.web.answer.fast": "POST",
    "treg.google.keywords.trends": "POST",
    "treg.reddit.search.posts": "POST",
    "treg.x.search.posts": "POST",
    "treg.youtube.search.videos": "POST",
    "treg.web.backlinks.list": "POST",
    "dataforseo.on-page-lighthouse-live-json": "POST",
    "dataforseo.on-page-task-post": "POST",
    "dataforseo.web.page.audit": "POST",
    "dataforseo.web.backlinks.summary": "POST",
    "dataforseo.web.backlinks.list": "POST",
    "dataforseo.backlinks-domain-intersection-live": "POST",
    "dataforseo.backlinks-timeseries-new-lost-summary-live": "POST",
    "dataforseo.content-analysis-search-live": "POST",
    "dataforseo.ai-optimization-perplexity-llm-responses-live": "POST",
    "dataforseo.ai-optimization-claude-llm-responses-live": "POST",
    "dataforseo.ai-optimization-llm-mentions-target-metrics-live": "POST",
    "dataforseo.ai-optimization-llm-mentions-search-mentions-live": "POST",
    "dataforseo.domain-analytics-technologies-domain-technologies-live": "POST",
    "dataforseo.dataforseo-labs-google-keyword-overview-live": "POST",
    "dataforseo.dataforseo-labs-google-bulk-keyword-difficulty-live": "POST",
    "dataforseo.dataforseo-labs-google-search-intent-live": "POST",
    "dataforseo.dataforseo-labs-google-domain-intersection-live": "POST",
    "dataforseo.dataforseo-labs-google-page-intersection-live": "POST",
    "dataforseo.dataforseo-labs-google-keyword-ideas-live": "POST",
    "dataforseo.serp-google-organic-live-advanced": "POST",
    "dataforseo.dataforseo-labs-google-bulk-traffic-estimation-live": "POST",
    "dataforseo.dataforseo-labs-google-relevant-pages-live": "POST",
    "google-search-console.performance": "POST",
    "google-search-console.url_inspection": "POST",
    "google-analytics.report": "POST",
    "google-analytics.realtime": "POST",
}

# Verified POST endpoints that require specific query parameters on the URL
_POST_QUERY_KEYS: dict[str, tuple[str, ...]] = {
    "seranking.google.keywords.volume": ("source",),
    "google-search-console.performance": ("siteUrl",),
    "google-analytics.report": ("property_id",),
    "google-analytics.realtime": ("property_id",),
}

# Known dead (404) or BYOK-only (platform_eligible=false) endpoint IDs
_BLOCKED_DEAD_OR_BYOK: dict[str, str] = {
    "serper.google.serp.organic": "Use serper.web.search instead.",
    "litescrape.web.screenshot": "BYOK-only; use anyapi.web.screenshot instead.",
    "scrapegraphai.web.monitor.create": "BYOK-only; use crawl4ai.watch.create or scheduled crawl4ai.web.scrape.",
}
_BLOCKED_PREFIXES = ("semrush.", "ahrefs.", "similarweb.", "bing-webmaster.")

_MANAGED_AUTH_PREFIXES = (
    "google-search-console.",
    "google-analytics.",
    "google-business-profile.",
    "google-tag-manager.",
)

MANAGED_AUTH_PLATFORMS: dict[str, dict[str, str]] = {
    "google-search-console": {
        "capability": "read",
        "scope": "https://www.googleapis.com/auth/webmasters.readonly",
        "label": "Google Search Console (read-only)",
    },
    "google-analytics": {
        "capability": "read",
        "scope": "https://www.googleapis.com/auth/analytics.readonly",
        "label": "Google Analytics GA4 (read-only)",
    },
    "google-business-profile": {
        "capability": "read",
        "scope": "read",
        "label": "Google Business Profile (read-only)",
    },
    "google-tag-manager": {
        "capability": "read",
        "scope": "read",
        "label": "Google Tag Manager (read-only)",
    },
}

_META_SAFE_RE = re.compile(r"[^A-Za-z0-9._:-]")
_END_USER_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_URL_PARAM_KEYS = frozenset({"url", "inspectionUrl", "target_url", "page_url", "sitemap_url"})
_HTML_PRESERVE_KEYS = frozenset({"html", "raw_html", "rawHtml", "content_html", "cleaned_html", "page_html"})
_LONG_TEXT_KEYS = frozenset({"markdown", "md", "text", "body", "content", "answer", "response", "selftext", "transcript"})
_URL_VALUE_KEYS = frozenset(
    {
        "url",
        "href",
        "link",
        "canonical",
        "canonical_url",
        "final_url",
        "source_url",
        "siteUrl",
        "site_url",
        "image",
        "image_url",
        "thumbnail",
        "favicon",
        "src",
        "permalink",
        "uri",
    }
)
_ROW_CONTAINER_KEYS = (
    "rows",
    "data",
    "items",
    "results",
    "organic",
    "organic_results",
    "posts",
    "stories",
    "videos",
    "tweets",
    "comments",
    "elements",
    "records",
    "urls",
    "links",
    "sites",
    "siteEntry",
    "sitemaps",
    "sitemap",
    "competitors",
    "keywords",
)


def _get_treg_token() -> str:
    return get_env_var("TREG_TOKEN", "")


def _is_managed_auth_tool(tool_id: str) -> bool:
    return any(tool_id.startswith(prefix) for prefix in _MANAGED_AUTH_PREFIXES)


def resolve_endpoint_method(tool_id: str, method: str | None = None) -> str:
    """Resolve the verified HTTP method (GET or POST) for a treg.to catalog tool_id."""
    if method:
        return method.strip().upper()
    if tool_id in ENDPOINT_METHODS:
        return ENDPOINT_METHODS[tool_id]
    if tool_id.startswith(("litescrape.", "crawl4ai.google.serp.", "seranking.google.domain.", "majestic.")):
        return "GET"
    return "POST"


def _sanitize_meta_val(val: str) -> str:
    cleaned = _META_SAFE_RE.sub("_", str(val or "").strip())
    cleaned = cleaned.strip("._:-")[:120]
    return cleaned or "default"


def _build_treg_meta(
    tool_id: str,
    *,
    project_id: int | None = None,
    end_user_id: str | None = None,
    meta_feature: str | None = None,
) -> str:
    if end_user_id:
        customer = _sanitize_meta_val(end_user_id)
    elif project_id is not None:
        customer = f"proj_{int(project_id)}"
    else:
        customer = "tuik_seo_agent"
    feature = _sanitize_meta_val(meta_feature or tool_id.split(".", 1)[0] or "seo")
    pairs = [f"customer={customer}", f"feature={feature}", "agent=tuik_seo"]
    return ", ".join(pairs)


def _validate_param_urls(params: Any) -> str | None:
    if isinstance(params, dict):
        for k, v in params.items():
            if k in _URL_PARAM_KEYS and isinstance(v, str) and v.strip():
                raw = v.strip()
                if raw.startswith(("http://", "https://")) or "://" in raw:
                    try:
                        validate_public_http_url(raw)
                    except ValueError as exc:
                        return f"Blocked unsafe URL parameter '{k}': {exc}"
            elif isinstance(v, (dict, list)):
                err = _validate_param_urls(v)
                if err:
                    return err
    elif isinstance(params, list):
        for item in params:
            err = _validate_param_urls(item)
            if err:
                return err
    return None


def _build_cache_key(
    tool_id: str,
    project_scope: str,
    params: Any,
    query_params: dict[str, Any] | None,
) -> str:
    canonical = json.dumps(
        {
            "tool_id": tool_id,
            "scope": project_scope,
            "params": params,
            "query": query_params or {},
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return f"treg:{tool_id}:{project_scope}:{digest}"


def _get_store_connection(store: Any) -> Any:
    if store is None:
        return None
    if hasattr(store, "execute"):
        return store
    for attr in ("conn", "_conn", "connection"):
        val = getattr(store, attr, None)
        if val is not None and hasattr(val, "execute"):
            return val
    for method_name in ("_connect", "connect", "get_connection", "_get_conn"):
        fn = getattr(store, method_name, None)
        if callable(fn):
            with contextlib.suppress(Exception):
                conn = fn()
                if hasattr(conn, "execute"):
                    return conn
    return None


def _store_cache_get(store: Any, cache_key: str) -> Any | None:
    if store is None:
        return None
    for method_name in ("get_api_cache", "cache_get", "get_cache"):
        fn = getattr(store, method_name, None)
        if callable(fn):
            try:
                return fn(cache_key)
            except Exception:
                logger.debug("Store %s failed", method_name, exc_info=True)
                return None

    conn = _get_store_connection(store)
    if conn is None:
        return None
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    try:
        cur = conn.execute(
            "SELECT response_json FROM api_cache WHERE cache_key = ? AND expires_at > ?",
            (cache_key, now_iso),
        )
        row = cur.fetchone()
        if not row:
            return None
        raw = row["response_json"] if hasattr(row, "keys") else row[0]
        return json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        return None


def _store_cache_put(
    store: Any,
    cache_key: str,
    project_id: int | None,
    tool_id: str,
    payload: Any,
    ttl_s: int,
) -> None:
    if store is None or ttl_s <= 0:
        return
    set_api = getattr(store, "set_api_cache", None) or getattr(store, "cache_set", None)
    if callable(set_api):
        try:
            set_api(cache_key, tool_id, payload, int(ttl_s), project_id=project_id)
            return
        except TypeError:
            with contextlib.suppress(Exception):
                set_api(cache_key, payload, ttl_s=int(ttl_s), project_id=project_id, tool_id=tool_id)
                return
        except Exception:
            return

    for method_name in ("cache_put", "set_cache", "put_api_cache"):
        fn = getattr(store, method_name, None)
        if callable(fn):
            try:
                fn(cache_key, payload, ttl_s=int(ttl_s), project_id=project_id, tool_id=tool_id)
                return
            except TypeError:
                with contextlib.suppress(Exception):
                    fn(cache_key, project_id, tool_id, payload, int(ttl_s))
                    return
            except Exception:
                return

    conn = _get_store_connection(store)
    if conn is None:
        return
    expires_iso = (datetime.now(timezone.utc) + timedelta(seconds=int(ttl_s))).strftime("%Y-%m-%d %H:%M:%S")
    try:
        conn.execute(
            """
            INSERT INTO api_cache (cache_key, project_id, tool_id, response_json, expires_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                project_id = excluded.project_id,
                tool_id = excluded.tool_id,
                response_json = excluded.response_json,
                created_at = datetime('now'),
                expires_at = excluded.expires_at
            """,
            (cache_key, project_id, tool_id, json.dumps(payload, ensure_ascii=False, default=str), expires_iso),
        )
        conn.commit()
    except Exception:
        logger.debug("Fallback api_cache insert failed", exc_info=True)


def _store_check_optional_daily_budget(store: Any, project_id: int | None) -> tuple[bool, float | None, float]:
    """Enforce daily budget ONLY if the user explicitly set a non-NULL positive daily_budget_usd.

    Returns (allowed, budget_usd_or_none, spent_today_usd).
    Default daily_budget_usd is NULL -> always allowed (zero default spending cap!).
    """
    if store is None or project_id is None:
        return True, None, 0.0

    # Native SeoStore.check_daily_budget(project_id=...) integration
    check_fn = getattr(store, "check_daily_budget", None)
    if callable(check_fn):
        try:
            chk = check_fn(project_id=int(project_id))
            if isinstance(chk, dict):
                raw_cap = chk.get("daily_budget_usd")
                if raw_cap is None or float(raw_cap) <= 0.0:
                    return True, None, float(chk.get("spent_today_usd") or 0.0)
                return (
                    bool(chk.get("allowed", True)),
                    float(raw_cap),
                    round(float(chk.get("spent_today_usd") or 0.0), 6),
                )
        except Exception:
            logger.debug("Store check_daily_budget failed", exc_info=True)

    budget_usd: float | None = None
    spent_today_usd = 0.0

    get_proj = getattr(store, "get_project", None) or getattr(store, "get_project_by_id", None)
    if callable(get_proj):
        with contextlib.suppress(Exception):
            try:
                proj = get_proj(project_id=int(project_id))
            except TypeError:
                proj = get_proj(int(project_id))
            if isinstance(proj, dict):
                raw_b = proj.get("daily_budget_usd")
                if raw_b is not None:
                    budget_usd = float(raw_b)

    if budget_usd is None:
        conn = _get_store_connection(store)
        if conn is not None:
            with contextlib.suppress(Exception):
                row = conn.execute(
                    "SELECT daily_budget_usd FROM projects WHERE id = ?",
                    (int(project_id),),
                ).fetchone()
                if row is not None:
                    raw_b = row["daily_budget_usd"] if hasattr(row, "keys") else row[0]
                    if raw_b is not None:
                        budget_usd = float(raw_b)

    # ZERO DEFAULT CAP: NULL or <= 0 means unlimited
    if budget_usd is None or budget_usd <= 0.0:
        return True, None, 0.0

    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    get_spend = getattr(store, "get_daily_spend_usd", None) or getattr(store, "get_today_spend_usd", None)
    if callable(get_spend):
        with contextlib.suppress(Exception):
            spent_today_usd = float(get_spend(project_id=project_id, date_utc=today_utc))
    else:
        conn = _get_store_connection(store)
        if conn is not None:
            with contextlib.suppress(Exception):
                row = conn.execute(
                    "SELECT COALESCE(SUM(cost_micro), 0) FROM treg_spend_ledger WHERE date_utc = ? AND project_id = ?",
                    (today_utc, int(project_id)),
                ).fetchone()
                if row is not None:
                    micro = row[0] if not hasattr(row, "keys") else list(row)[0]
                    spent_today_usd = float(micro or 0) / 1_000_000.0

    return (spent_today_usd < budget_usd), budget_usd, round(spent_today_usd, 6)


def _store_record_spend(
    store: Any,
    *,
    project_id: int | None,
    tool_id: str,
    cost_micro: int,
    cache_hit: bool,
    call_id: str,
    result_state: str,
    http_status: int,
) -> None:
    if store is None:
        return
    date_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for method_name in ("log_treg_spend", "record_treg_spend", "record_spend", "log_spend"):
        fn = getattr(store, method_name, None)
        if callable(fn):
            try:
                fn(
                    tool_id=tool_id,
                    cost_micro=max(0, int(cost_micro)),
                    project_id=project_id,
                    treg_call_id=call_id or None,
                    cache_hit=bool(cache_hit),
                    result_state=result_state or None,
                    http_status=int(http_status),
                    date_utc=date_utc,
                )
                return
            except TypeError:
                with contextlib.suppress(Exception):
                    fn(project_id, tool_id, max(0, int(cost_micro)), bool(cache_hit), call_id or None)
                    return
            except Exception:
                return

    conn = _get_store_connection(store)
    if conn is None:
        return
    try:
        conn.execute(
            """
            INSERT INTO treg_spend_ledger
                (project_id, date_utc, treg_call_id, tool_id, cost_micro, cache_hit, result_state, http_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                date_utc,
                call_id or None,
                tool_id,
                max(0, int(cost_micro)),
                1 if cache_hit else 0,
                result_state or None,
                int(http_status),
            ),
        )
        conn.commit()
    except Exception:
        logger.debug("Fallback treg_spend_ledger insert failed", exc_info=True)


def _sanitize_treg_payload(obj: Any, *, key_name: str = "", depth: int = 0) -> Any:
    """Recursively sanitize untrusted external fields while preserving HTML structure and valid URLs."""
    if depth > 14:
        return obj
    if isinstance(obj, dict):
        return {
            k: _sanitize_treg_payload(v, key_name=str(k), depth=depth + 1)
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [
            _sanitize_treg_payload(item, key_name=key_name, depth=depth + 1)
            for item in obj
        ]
    if isinstance(obj, str):
        kl = key_name.lower()
        if key_name in _HTML_PRESERVE_KEYS or kl.endswith("_html") or kl == "html":
            cleaned_html = strip_invisible_and_bidi(obj)
            return scrub_live_secrets(cleaned_html[:2_000_000])
        if key_name in _URL_VALUE_KEYS or kl.endswith("_url") or kl.endswith("url"):
            return scrub_live_secrets(strip_invisible_and_bidi(obj).strip()[:2048])
        if key_name in _LONG_TEXT_KEYS or kl.endswith("_markdown") or kl.endswith("_text"):
            return sanitize_untrusted_text(obj, max_len=16000)
        return sanitize_untrusted_text(obj, max_len=4000)
    return obj


def unwrap_treg_rows(data: Any) -> list[dict[str, Any]]:
    """Unwrap row lists cleanly across treg.to, DataForSEO, SE Ranking, Cloro, Crawl4AI, Serper, and Google shapes."""
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if not isinstance(data, dict):
        return []

    # DataForSEO tasks[].result[].items shape
    tasks = data.get("tasks")
    if isinstance(tasks, list) and tasks:
        dfs_rows: list[dict[str, Any]] = []
        for task in tasks:
            if not isinstance(task, dict):
                continue
            results = task.get("result")
            if isinstance(results, list):
                for res in results:
                    if not isinstance(res, dict):
                        continue
                    items = res.get("items")
                    if isinstance(items, list):
                        dfs_rows.extend(x for x in items if isinstance(x, dict))
                    else:
                        dfs_rows.append(res)
        if dfs_rows:
            return dfs_rows

    # Direct top-level list containers (rows, data, items, organic, posts, etc.)
    for key in _ROW_CONTAINER_KEYS:
        val = data.get(key)
        if isinstance(val, list):
            dicts = [x for x in val if isinstance(x, dict)]
            if dicts or not val:
                return dicts

    # One level nested (e.g. {"output": {"data": [...]}} or {"data": {"rows": [...]}})
    for outer in ("output", "data", "result", "response"):
        sub = data.get(outer)
        if isinstance(sub, list):
            return [x for x in sub if isinstance(x, dict)]
        if isinstance(sub, dict):
            for key in _ROW_CONTAINER_KEYS:
                inner = sub.get(key)
                if isinstance(inner, list):
                    dicts = [x for x in inner if isinstance(x, dict)]
                    if dicts or not inner:
                        return dicts
            nested_data = sub.get("data")
            if isinstance(nested_data, dict):
                for key in _ROW_CONTAINER_KEYS:
                    inner = nested_data.get(key)
                    if isinstance(inner, list):
                        return [x for x in inner if isinstance(x, dict)]
    return []


def _parse_cost_micro(headers: dict[str, str], data: Any) -> int:
    raw_micro = headers.get("x-treg-cost-micro")
    if raw_micro not in (None, ""):
        with contextlib.suppress(ValueError, TypeError):
            return max(0, int(float(raw_micro)))
    raw_usd = headers.get("x-treg-cost-usd") or headers.get("x-treg-cost")
    if raw_usd not in (None, ""):
        with contextlib.suppress(ValueError, TypeError):
            return max(0, int(round(float(raw_usd) * 1_000_000)))
    if isinstance(data, dict):
        treg_meta = data.get("_treg") if isinstance(data.get("_treg"), dict) else {}
        for cand in (treg_meta.get("cost_micro"), data.get("cost_micro")):
            if cand not in (None, ""):
                with contextlib.suppress(ValueError, TypeError):
                    return max(0, int(float(cand)))
        for cand in (treg_meta.get("cost_usd"), data.get("cost_usd"), data.get("costUsd")):
            if cand not in (None, ""):
                with contextlib.suppress(ValueError, TypeError):
                    return max(0, int(round(float(cand) * 1_000_000)))
    return 0


def _map_safe_error(
    status: int,
    headers: dict[str, str],
    raw_err_text: str,
) -> tuple[str, str]:
    """Map treg.to / upstream HTTP errors to safe user-facing messages.

    NEVER proxies raw 402/429/403 bodies (which can leak team balances or internal URLs).
    """
    is_treg_err = headers.get("x-treg-error", "").lower() in ("1", "true", "yes")
    treg_code = (headers.get("x-treg-error-code") or "").strip().lower()

    if status == 402 or treg_code in ("insufficient_balance", "payment_required", "route_max_cost", "balance_exhausted"):
        code = treg_code or "credits_exhausted"
        return code, "Data service credits need a top-up before running this check."

    if status == 429 or "rate_limit" in treg_code or "cap_reached" in treg_code:
        code = treg_code or "rate_limited"
        return code, "The data service is temporarily busy. Please try again shortly."

    if status == 403 or treg_code in ("end_user_own_account", "end_users_disabled", "end_user_provider_off", "forbidden"):
        code = treg_code or "access_denied"
        return code, "Access to this data source is not enabled for this workspace yet."

    if treg_code == "end_user_not_connected":
        return "end_user_not_connected", "Your Google account is not connected yet. Use /connect_google to connect in one tap."

    if status == 401:
        return "auth_failed", "The data service credentials are invalid or expired."

    if status == 404:
        code = treg_code or "not_found"
        return code, "The requested data endpoint or resource was not found."

    if status == 400 or status == 422:
        code = treg_code or "invalid_request"
        if is_treg_err:
            return code, f"Request parameters were rejected ({code})."
        return code, "The upstream provider rejected the request parameters."

    if status >= 500:
        return treg_code or "upstream_error", "The data provider encountered a temporary server error. Please try again."

    # Never leak raw provider bodies containing balance/key words
    low = (raw_err_text or "").lower()
    if any(w in low for w in ("balance", "credit", "top-up", "topup", "billing", "invoice")):
        return treg_code or "service_error", "The data service could not complete this request right now."

    return treg_code or f"http_{status}", "The data lookup failed temporarily. Please try again."


def _prepare_request(
    tool_id: str,
    params: dict[str, Any] | list[Any] | None,
    http_method: str,
    query_params: dict[str, Any] | None,
) -> tuple[str, bytes | None]:
    url = f"{TREG_CALL_BASE}/{tool_id.strip('/')}"
    q_dict: dict[str, Any] = dict(query_params or {})

    if http_method == "GET":
        if isinstance(params, dict):
            for k, v in params.items():
                if v is not None and v != "":
                    q_dict[k] = v
        if q_dict:
            url = f"{url}?{urlencode(q_dict, doseq=True)}"
        return url, None

    # POST / PUT / PATCH
    body_obj: Any = params if params is not None else {}
    if isinstance(body_obj, dict):
        body_copy = dict(body_obj)
        for qk in _POST_QUERY_KEYS.get(tool_id, ()):
            if qk in body_copy and qk not in q_dict:
                val = body_copy.pop(qk)
                if val is not None and val != "":
                    q_dict[qk] = val
        # Firecrawl scrape safeguard: avoid unexpected extra PDF parser billing unless explicitly asked
        if tool_id == "firecrawl.web.scrape" and "parsers" not in body_copy:
            body_copy["parsers"] = []
        body_obj = body_copy

    # DataForSEO live endpoints expect a JSON array body [{...}]
    if tool_id.startswith("dataforseo.") and isinstance(body_obj, dict):
        body_obj = [body_obj]

    if q_dict:
        url = f"{url}?{urlencode(q_dict, doseq=True)}"
    body_bytes = json.dumps(body_obj, ensure_ascii=False).encode("utf-8")
    return url, body_bytes


def call_treg(
    tool_id: str,
    params: dict[str, Any] | list[Any] | None = None,
    *,
    method: str | None = None,
    store: Any = None,
    project_id: int | None = None,
    end_user_id: str | None = None,
    cache_ttl_s: int = 0,
    force_refresh: bool = False,
    idempotency_key: str | None = None,
    timeout: float = 120.0,
    query_params: dict[str, Any] | None = None,
    meta_feature: str | None = None,
    sanitize_response: bool = True,
    route_max_cost_usd: float | None = None,
) -> dict[str, Any]:
    """Call a verified treg.to catalog or Managed Auth endpoint safely.

    Enforces ZERO default spending caps (only checks daily_budget_usd if the user
    explicitly set a non-NULL positive cap on the project via /budget).
    """
    clean_tool_id = str(tool_id or "").strip()
    if not clean_tool_id:
        return {
            "ok": False,
            "tool_id": "",
            "status": 0,
            "error_code": "missing_tool_id",
            "message": "No data endpoint was specified.",
            "call_id": "",
            "cost_micro": 0,
            "cost_usd": 0.0,
            "data": None,
            "rows": [],
        }

    if clean_tool_id in _BLOCKED_DEAD_OR_BYOK or clean_tool_id.startswith(_BLOCKED_PREFIXES):
        hint = _BLOCKED_DEAD_OR_BYOK.get(clean_tool_id, "This provider is unavailable on the unified data gateway.")
        return {
            "ok": False,
            "tool_id": clean_tool_id,
            "status": 0,
            "error_code": "unsupported_endpoint",
            "message": hint,
            "call_id": "",
            "cost_micro": 0,
            "cost_usd": 0.0,
            "data": None,
            "rows": [],
        }

    if end_user_id is not None:
        clean_euid = str(end_user_id).strip()
        if clean_euid and not _END_USER_ID_RE.match(clean_euid):
            return {
                "ok": False,
                "tool_id": clean_tool_id,
                "status": 0,
                "error_code": "invalid_end_user_id",
                "message": "Invalid end-user identifier format.",
                "call_id": "",
                "cost_micro": 0,
                "cost_usd": 0.0,
                "data": None,
                "rows": [],
            }
        end_user_id = clean_euid or None

    # Validate any URLs inside params against SSRF before dispatching
    url_err = _validate_param_urls(params) or _validate_param_urls(query_params)
    if url_err:
        return {
            "ok": False,
            "tool_id": clean_tool_id,
            "status": 0,
            "error_code": "blocked_url",
            "message": url_err,
            "call_id": "",
            "cost_micro": 0,
            "cost_usd": 0.0,
            "data": None,
            "rows": [],
        }

    is_private = _is_managed_auth_tool(clean_tool_id) or bool(end_user_id)
    cache_project_id = project_id if is_private else None
    project_scope = (
        f"project:{project_id}"
        if (is_private and project_id is not None)
        else (f"user:{end_user_id}" if is_private and end_user_id else "public")
    )
    cache_key = _build_cache_key(clean_tool_id, project_scope, params, query_params)

    # Layer 1: Scoped SQLite TTL cache ($0)
    if store is not None and cache_ttl_s > 0 and not force_refresh:
        cached_val = _store_cache_get(store, cache_key)
        if cached_val is not None:
            sanitized_cached = (
                _sanitize_treg_payload(cached_val) if sanitize_response else scrub_live_secrets(cached_val)
            )
            return {
                "ok": True,
                "tool_id": clean_tool_id,
                "method": resolve_endpoint_method(clean_tool_id, method),
                "status": 200,
                "cached": True,
                "treg_cache_hit": False,
                "cost_micro": 0,
                "cost_usd": 0.0,
                "call_id": "",
                "result_state": "local_cache_hit",
                "data": sanitized_cached,
                "rows": unwrap_treg_rows(sanitized_cached),
            }

    # Layer 2: Optional user-configured daily cap ONLY (default NULL = unlimited!)
    if not _is_managed_auth_tool(clean_tool_id):
        allowed, budget_usd, spent_today = _store_check_optional_daily_budget(store, project_id)
        if not allowed:
            return {
                "ok": False,
                "tool_id": clean_tool_id,
                "status": 0,
                "error_code": "user_daily_budget_reached",
                "message": (
                    f"Your optional daily data budget (${budget_usd:.2f}/day, "
                    f"${spent_today:.2f} used today) has been reached. "
                    "You can raise or clear it anytime with /budget."
                ),
                "call_id": "",
                "cost_micro": 0,
                "cost_usd": 0.0,
                "data": None,
                "rows": [],
            }

    token = _get_treg_token()
    if not token:
        return {
            "ok": False,
            "tool_id": clean_tool_id,
            "status": 0,
            "error_code": "missing_treg_token",
            "message": "The data service connection is not configured yet.",
            "call_id": "",
            "cost_micro": 0,
            "cost_usd": 0.0,
            "data": None,
            "rows": [],
        }

    http_method = resolve_endpoint_method(clean_tool_id, method)
    url, body_bytes = _prepare_request(clean_tool_id, params, http_method, query_params)

    idem_key = idempotency_key or str(uuid.uuid4())
    req_headers: dict[str, str] = {
        "Accept": "application/json",
        "User-Agent": "TuikSEOAgent/1.0",
        "X-Treg-Token": token,
        "X-Treg-Meta": _build_treg_meta(
            clean_tool_id,
            project_id=project_id,
            end_user_id=end_user_id,
            meta_feature=meta_feature,
        ),
        "Idempotency-Key": idem_key,
    }
    if body_bytes is not None:
        req_headers["Content-Type"] = "application/json"
    if end_user_id:
        req_headers["X-Treg-End-User"] = end_user_id
    if force_refresh:
        req_headers["Cache-Control"] = "no-cache"
    # NEVER send a default restrictive X-Treg-Route-Max-Cost; only if explicitly passed by caller
    if route_max_cost_usd is not None and float(route_max_cost_usd) > 0:
        req_headers["X-Treg-Route-Max-Cost"] = f"{float(route_max_cost_usd):.4f}"

    eff_timeout = max(5.0, min(210.0, float(timeout)))
    max_attempts = 2
    last_exc: Exception | None = None

    for attempt in range(max_attempts):
        req = urllib.request.Request(url, data=body_bytes, headers=req_headers, method=http_method)  # noqa: S310
        try:
            with _SAFE_OPENER.open(req, timeout=eff_timeout) as resp:  # noqa: S310
                status = int(getattr(resp, "status", 200) or 200)
                resp_headers = {str(k).lower(): str(v) for k, v in resp.headers.items()}
                raw_text = resp.read().decode("utf-8", errors="replace")
                parsed: Any
                try:
                    parsed = json.loads(raw_text) if raw_text.strip() else {}
                except json.JSONDecodeError:
                    parsed = {"text": raw_text}

                cost_micro = _parse_cost_micro(resp_headers, parsed)
                treg_cache_hit = resp_headers.get("x-treg-cache", "").lower() == "hit"
                call_id = resp_headers.get("x-treg-call-id", "")
                result_state = resp_headers.get("x-treg-result-state", "")
                upstream_failed = resp_headers.get("x-treg-upstream-failed", "").lower() in ("1", "true", "yes")
                treg_error_flag = resp_headers.get("x-treg-error", "").lower() in ("1", "true", "yes")

                _store_record_spend(
                    store,
                    project_id=project_id,
                    tool_id=clean_tool_id,
                    cost_micro=cost_micro,
                    cache_hit=treg_cache_hit,
                    call_id=call_id,
                    result_state="upstream_failed" if upstream_failed else (result_state or "ok"),
                    http_status=status,
                )

                if treg_error_flag:
                    err_code, safe_msg = _map_safe_error(status, resp_headers, raw_text)
                    return {
                        "ok": False,
                        "tool_id": clean_tool_id,
                        "status": status,
                        "error_code": err_code,
                        "message": safe_msg,
                        "call_id": call_id,
                        "cost_micro": cost_micro,
                        "cost_usd": round(cost_micro / 1_000_000.0, 6),
                        "data": None,
                        "rows": [],
                    }

                if upstream_failed:
                    return {
                        "ok": False,
                        "tool_id": clean_tool_id,
                        "status": status,
                        "error_code": "upstream_failed",
                        "message": "The upstream data provider failed to return results for this request. Please retry.",
                        "call_id": call_id,
                        "cost_micro": cost_micro,
                        "cost_usd": round(cost_micro / 1_000_000.0, 6),
                        "data": None,
                        "rows": [],
                    }

                sanitized = (
                    _sanitize_treg_payload(parsed) if sanitize_response else scrub_live_secrets(parsed)
                )

                if store is not None and cache_ttl_s > 0 and result_state.lower() != "empty":
                    _store_cache_put(store, cache_key, cache_project_id, clean_tool_id, sanitized, cache_ttl_s)

                return {
                    "ok": True,
                    "tool_id": clean_tool_id,
                    "method": http_method,
                    "status": status,
                    "cached": False,
                    "treg_cache_hit": treg_cache_hit,
                    "cost_micro": cost_micro,
                    "cost_usd": round(cost_micro / 1_000_000.0, 6),
                    "call_id": call_id,
                    "result_state": result_state or "ok",
                    "data": sanitized,
                    "rows": unwrap_treg_rows(sanitized),
                }

        except urllib.error.HTTPError as exc:
            status = int(exc.code)
            resp_headers = {str(k).lower(): str(v) for k, v in exc.headers.items()} if exc.headers else {}
            raw_err = ""
            with contextlib.suppress(OSError, UnicodeDecodeError):
                raw_err = exc.read(8192).decode("utf-8", errors="replace")

            # Retry once on 409 idempotency-in-flight with same Idempotency-Key
            if status == 409 and attempt + 1 < max_attempts:
                retry_after = 1.5
                with contextlib.suppress(ValueError, TypeError):
                    retry_after = max(0.5, min(5.0, float(resp_headers.get("retry-after", "1.5"))))
                time.sleep(retry_after)
                continue

            cost_micro = _parse_cost_micro(resp_headers, None)
            call_id = resp_headers.get("x-treg-call-id", "")
            treg_cache_hit = resp_headers.get("x-treg-cache", "").lower() == "hit"
            err_code, safe_msg = _map_safe_error(status, resp_headers, raw_err)

            _store_record_spend(
                store,
                project_id=project_id,
                tool_id=clean_tool_id,
                cost_micro=cost_micro,
                cache_hit=treg_cache_hit,
                call_id=call_id,
                result_state=f"error:{err_code}",
                http_status=status,
            )

            return {
                "ok": False,
                "tool_id": clean_tool_id,
                "status": status,
                "error_code": err_code,
                "message": safe_msg,
                "call_id": call_id,
                "cost_micro": cost_micro,
                "cost_usd": round(cost_micro / 1_000_000.0, 6),
                "data": None,
                "rows": [],
            }

        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_exc = exc
            if attempt + 1 < max_attempts:
                time.sleep(1.0)
                continue

    return {
        "ok": False,
        "tool_id": clean_tool_id,
        "status": 0,
        "error_code": "network_error",
        "message": scrub_live_secrets(f"Network error contacting data service: {str(last_exc)[:200]}"),
        "call_id": "",
        "cost_micro": 0,
        "cost_usd": 0.0,
        "data": None,
        "rows": [],
    }


def create_managed_auth_connect_url(
    end_user_id: str,
    platforms: list[str] | None = None,
    *,
    label: str | None = None,
    return_url: str | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    """Generate 1-tap $0 treg.to Managed Auth OAuth connect URL(s).

    Defaults to Google Search Console (least-privilege read / webmasters.readonly)
    and Google Analytics GA4 (read / analytics.readonly).
    """
    clean_uid = str(end_user_id or "").strip()
    if not clean_uid or not _END_USER_ID_RE.match(clean_uid):
        return {
            "ok": False,
            "end_user_id": clean_uid,
            "cost_usd": 0.0,
            "consent_url": "",
            "links": {},
            "message": "Invalid end-user ID for Google connection.",
        }

    token = _get_treg_token()
    if not token:
        return {
            "ok": False,
            "end_user_id": clean_uid,
            "cost_usd": 0.0,
            "consent_url": "",
            "links": {},
            "message": "Data service credentials are not configured yet.",
        }

    if return_url:
        try:
            return_url = validate_public_http_url(return_url)
        except ValueError as exc:
            return {
                "ok": False,
                "end_user_id": clean_uid,
                "cost_usd": 0.0,
                "consent_url": "",
                "links": {},
                "message": f"Invalid return URL: {exc}",
            }

    requested = list(platforms) if platforms else ["google-search-console", "google-analytics"]
    links: dict[str, dict[str, Any]] = {}
    errors: dict[str, str] = {}
    first_consent_url = ""

    endpoint_url = f"{TREG_API_BASE}/end-users/{quote(clean_uid, safe='._:-')}/connect"
    eff_timeout = max(5.0, min(60.0, float(timeout)))

    for raw_platform in requested:
        platform = str(raw_platform or "").strip().lower()
        spec = MANAGED_AUTH_PLATFORMS.get(platform)
        if not spec:
            errors[platform or "unknown"] = f"Unsupported Managed Auth platform: {platform}"
            continue

        # Explicitly enforce least-privilege read capability (webmasters.readonly for GSC!)
        payload: dict[str, Any] = {
            "provider": platform,
            "capability": spec["capability"],
        }
        if label:
            payload["label"] = sanitize_untrusted_text(str(label), max_len=100)
        if return_url:
            payload["return_url"] = return_url

        body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req_headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "TuikSEOAgent/1.0",
            "X-Treg-Token": token,
        }
        req = urllib.request.Request(endpoint_url, data=body_bytes, headers=req_headers, method="POST")  # noqa: S310
        try:
            with _SAFE_OPENER.open(req, timeout=eff_timeout) as resp:  # noqa: S310
                raw = resp.read().decode("utf-8", errors="replace")
                parsed = json.loads(raw) if raw.strip() else {}
                consent_url = str(
                    parsed.get("consent_url") or parsed.get("url") or parsed.get("connect_url") or ""
                ).strip()
                if consent_url:
                    validate_public_http_url(consent_url)
                    if not first_consent_url:
                        first_consent_url = consent_url
                    links[platform] = {
                        "ok": True,
                        "provider": platform,
                        "label": spec["label"],
                        "capability": spec["capability"],
                        "scope": spec["scope"],
                        "consent_url": consent_url,
                    }
                else:
                    errors[platform] = "No consent link was returned for this Google service."
        except urllib.error.HTTPError as exc:
            resp_headers = {str(k).lower(): str(v) for k, v in exc.headers.items()} if exc.headers else {}
            _, safe_msg = _map_safe_error(int(exc.code), resp_headers, "")
            errors[platform] = safe_msg
        except Exception as exc:
            errors[platform] = scrub_live_secrets(f"Could not generate connection link: {str(exc)[:180]}")

    return {
        "ok": bool(links),
        "end_user_id": clean_uid,
        "cost_usd": 0.0,
        "consent_url": first_consent_url,
        "links": links,
        "errors": errors,
    }


def check_managed_auth_status(
    end_user_id: str,
    *,
    timeout: float = 20.0,
) -> dict[str, Any]:
    """Check connected Google Managed Auth OAuth status cleanly for an end user."""
    clean_uid = str(end_user_id or "").strip()
    if not clean_uid or not _END_USER_ID_RE.match(clean_uid):
        return {
            "ok": False,
            "end_user_id": clean_uid,
            "connected": False,
            "gsc_connected": False,
            "ga4_connected": False,
            "needs_attention": False,
            "providers": {},
            "message": "Invalid end-user ID.",
        }

    token = _get_treg_token()
    if not token:
        return {
            "ok": False,
            "end_user_id": clean_uid,
            "connected": False,
            "gsc_connected": False,
            "ga4_connected": False,
            "needs_attention": False,
            "providers": {},
            "message": "Data service credentials are not configured yet.",
        }

    endpoint_url = f"{TREG_API_BASE}/end-users/{quote(clean_uid, safe='._:-')}"
    req_headers = {
        "Accept": "application/json",
        "User-Agent": "TuikSEOAgent/1.0",
        "X-Treg-Token": token,
    }
    req = urllib.request.Request(endpoint_url, headers=req_headers, method="GET")  # noqa: S310
    eff_timeout = max(5.0, min(45.0, float(timeout)))

    try:
        with _SAFE_OPENER.open(req, timeout=eff_timeout) as resp:  # noqa: S310
            raw = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw) if raw.strip() else {}
            parsed = scrub_live_secrets(parsed)
    except urllib.error.HTTPError as exc:
        if int(exc.code) == 404:
            return {
                "ok": True,
                "end_user_id": clean_uid,
                "connected": False,
                "gsc_connected": False,
                "ga4_connected": False,
                "needs_attention": False,
                "providers": {},
                "message": "No Google account connected yet.",
            }
        resp_headers = {str(k).lower(): str(v) for k, v in exc.headers.items()} if exc.headers else {}
        err_code, safe_msg = _map_safe_error(int(exc.code), resp_headers, "")
        return {
            "ok": False,
            "end_user_id": clean_uid,
            "connected": False,
            "gsc_connected": False,
            "ga4_connected": False,
            "needs_attention": False,
            "providers": {},
            "error_code": err_code,
            "message": safe_msg,
        }
    except Exception as exc:
        return {
            "ok": False,
            "end_user_id": clean_uid,
            "connected": False,
            "gsc_connected": False,
            "ga4_connected": False,
            "needs_attention": False,
            "providers": {},
            "message": scrub_live_secrets(f"Could not check Google connection status: {str(exc)[:180]}"),
        }

    providers_map: dict[str, dict[str, Any]] = {}
    needs_attention = False

    # Support list or dict representations of end-user connections
    raw_conns = (
        parsed.get("connections")
        or parsed.get("providers")
        or parsed.get("accounts")
        or []
    )
    if isinstance(raw_conns, dict):
        for pname, info in raw_conns.items():
            if not isinstance(info, dict):
                info = {"connected": bool(info)}
            status_val = str(info.get("status") or "connected").lower()
            is_conn = bool(info.get("connected", status_val not in ("disconnected", "revoked", "expired", "failed")))
            attn = bool(info.get("attention") or info.get("needs_attention") or status_val in ("expired", "error"))
            needs_attention = needs_attention or attn
            providers_map[str(pname).lower()] = {
                "connected": is_conn,
                "status": status_val,
                "capabilities": info.get("capabilities") or [],
                "account_id": str(info.get("account_id") or ""),
                "attention": attn,
            }
    elif isinstance(raw_conns, list):
        for item in raw_conns:
            if not isinstance(item, dict):
                continue
            pname = str(item.get("provider") or item.get("service") or item.get("platform") or "").lower()
            if not pname:
                continue
            status_val = str(item.get("status") or "connected").lower()
            is_conn = bool(item.get("connected", status_val not in ("disconnected", "revoked", "expired", "failed")))
            attn = bool(item.get("attention") or item.get("needs_attention") or status_val in ("expired", "error"))
            needs_attention = needs_attention or attn
            providers_map[pname] = {
                "connected": is_conn,
                "status": status_val,
                "capabilities": item.get("capabilities") or [],
                "account_id": str(item.get("account_id") or ""),
                "attention": attn,
            }

    gsc_connected = bool(providers_map.get("google-search-console", {}).get("connected"))
    ga4_connected = bool(providers_map.get("google-analytics", {}).get("connected"))
    any_connected = any(v.get("connected") for v in providers_map.values())

    return {
        "ok": True,
        "end_user_id": clean_uid,
        "connected": any_connected,
        "gsc_connected": gsc_connected,
        "ga4_connected": ga4_connected,
        "needs_attention": needs_attention,
        "providers": providers_map,
    }


__all__ = [
    "ENDPOINT_METHODS",
    "MANAGED_AUTH_PLATFORMS",
    "TREG_API_BASE",
    "TREG_CALL_BASE",
    "call_treg",
    "check_managed_auth_status",
    "create_managed_auth_connect_url",
    "resolve_endpoint_method",
    "unwrap_treg_rows",
]
