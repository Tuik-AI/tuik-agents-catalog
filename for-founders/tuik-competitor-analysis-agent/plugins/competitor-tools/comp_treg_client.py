"""treg.to client: company discovery, enrichment, social/channel and review lookups."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any

_DIR = str(Path(__file__).resolve().parent)
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

import comp_http_utils  # noqa: E402
from comp_http_utils import (  # noqa: E402
    clear_api_cache,
    get_env_var,
    http_json_request,
    sanitize_untrusted_text,
)

TREG_BASE_URL = "https://treg.to/call"
TREG_BILLING_URL = "https://treg.to/dashboard/billing"
TREG_SETUP_URL = "https://go.treg.to/marco"

_CREDIT_WORDS = ("credit", "balance", "insufficient", "quota", "payment", "billing")
_DATA_PAYLOAD_KEYS = (
    "output",
    "items",
    "results",
    "data",
    "posts",
    "companies",
    "reviews",
    "ads",
    "keywords",
    "technologies",
    "organic",
    "organic_results",
    "local_results",
    "places",
)


def _first(item: dict[str, Any], *keys: str, default: Any = "") -> Any:
    for key in keys:
        value = item.get(key)
        if value not in (None, ""):
            return value
    return default


def _credits_exhausted(provider: str) -> dict[str, Any]:
    return {
        "ok": False,
        "credits_exhausted": True,
        "provider": provider,
        "billing_url": TREG_BILLING_URL,
        "message": f"Research credits on treg.to are exhausted. Top up at {TREG_BILLING_URL}",
    }


def _is_treg_error_payload(data: dict[str, Any], upstream_status: Any) -> bool:
    explicit_fail = data.get("ok") is False or data.get("success") is False
    has_payload_key = any(k in data and data.get(k) not in (None, "", [], {}) for k in _DATA_PAYLOAD_KEYS)
    error_only = bool(data.get("error")) and not has_payload_key
    is_5xx = isinstance(upstream_status, int) and upstream_status >= 500
    return explicit_fail or error_only or is_5xx


def _extract_treg_dict_error(
    endpoint: str,
    data: dict[str, Any],
    http_status: int,
) -> dict[str, Any] | None:
    upstream_status = data.get("status") if isinstance(data.get("status"), int) else data.get("status_code")
    if not _is_treg_error_payload(data, upstream_status):
        return None
    raw_err = _first(data, "error", "message", "detail", default=f"Upstream error ({upstream_status or http_status})")
    if isinstance(raw_err, dict):
        raw_err = _first(raw_err, "message", "error", "detail", default=str(raw_err))
    message = str(raw_err or "Upstream error")
    if upstream_status == 402 or data.get("code") == 402 or any(word in message.lower() for word in _CREDIT_WORDS):
        return _credits_exhausted("treg.to")
    return {
        "ok": False,
        "endpoint": endpoint,
        "status": int(upstream_status) if isinstance(upstream_status, int) else http_status,
        "error": sanitize_untrusted_text(message, 400),
    }


def _parse_treg_response(endpoint: str, resp: dict[str, Any]) -> dict[str, Any]:
    if not resp.get("ok"):
        if resp.get("credits_exhausted"):
            return _credits_exhausted("treg.to")
        return {
            "ok": False,
            "endpoint": endpoint,
            "status": resp.get("status", 0),
            "error": resp.get("error", "Request failed"),
        }
    http_status = int(resp.get("status", 200) or 200)
    if http_status >= 500:
        return {
            "ok": False,
            "endpoint": endpoint,
            "status": http_status,
            "error": sanitize_untrusted_text(str(resp.get("error") or f"Upstream HTTP {http_status}"), 400),
        }
    resp_headers = resp.get("headers") if isinstance(resp.get("headers"), dict) else {}
    lower_hdrs = {str(k).lower(): str(v) for k, v in resp_headers.items()}
    actual_cost = 0.0
    if lower_hdrs.get("x-treg-cost-micro"):
        try:
            actual_cost = round(float(lower_hdrs["x-treg-cost-micro"]) / 1_000_000.0, 6)
        except (TypeError, ValueError):
            actual_cost = 0.0
    if lower_hdrs.get("x-treg-upstream-failed") in ("1", "true", "yes"):
        return {
            "ok": False,
            "endpoint": endpoint,
            "status": http_status,
            "actual_cost_usd": actual_cost,
            "error": "Upstream data provider reported a failure on this lookup.",
        }
    data = resp.get("data")
    if data is None:
        return {
            "ok": False,
            "endpoint": endpoint,
            "status": http_status,
            "error": "Upstream returned an empty response.",
        }
    if isinstance(data, dict):
        err = _extract_treg_dict_error(endpoint, data, http_status)
        if err is not None:
            return err
    return {"ok": True, "endpoint": endpoint, "data": data, "actual_cost_usd": actual_cost}


def call_treg(
    endpoint: str,
    payload: dict[str, Any],
    timeout: int = 25,
    extra_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    token = get_env_var("TREG_TOKEN")
    if not token:
        return {
            "ok": False,
            "error_code": "missing_treg_token",
            "setup_url": TREG_SETUP_URL,
            "message": f"treg.to is not connected yet. Connect treg.to here: {TREG_SETUP_URL}",
        }
    cache_key = comp_http_utils.make_api_cache_key("treg", endpoint, method="POST", payload=payload)
    cached = comp_http_utils.api_cache_get(cache_key)
    if cached is not None:
        return cached
    budget_err = comp_http_utils.consume_paid_call_budget()
    if budget_err is not None:
        return budget_err
    headers = {"X-Treg-Token": token, "X-Treg-Route-Max-Cost": "0.15"}
    if extra_headers:
        headers.update(extra_headers)
    resp = http_json_request(
        f"{TREG_BASE_URL}/{endpoint.strip('/')}",
        method="POST",
        headers=headers,
        payload=payload,
        timeout=timeout,
    )
    result = _parse_treg_response(endpoint, resp)
    if result.get("ok"):
        comp_http_utils.api_cache_set(cache_key, result)
    return result


def _unwrap_items(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if not isinstance(data, dict):
        return []
    for key in (
        "output", "items", "results", "data", "posts", "companies",
        "reviews", "ads", "keywords", "organic", "organic_results",
        "local_results", "places", "elements", "records",
    ):
        sub = data.get(key)
        if isinstance(sub, list):
            rows = [x for x in sub if isinstance(x, dict)]
            if rows:
                return rows
        if isinstance(sub, dict):
            nested = _unwrap_items(sub)
            if nested:
                return nested
    return []


def _similar_candidate(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": _first(item, "name", "company_name", "title"),
        "domain": _first(item, "domain", "website", "url"),
        "description": sanitize_untrusted_text(str(_first(item, "description", "summary", "industry")), 350),
        "employee_range": _first(item, "employee_count", "size", "employees"),
        "linkedin_url": _first(item, "linkedin_url", "linkedin"),
        "similarity_score": _first(item, "score", "similarity", default=None),
    }


def _serp_candidate(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": _first(item, "title"),
        "domain": _first(item, "domain", "link", "url"),
        "description": sanitize_untrusted_text(str(_first(item, "snippet", "description")), 350),
        "source": "serp",
    }


def _treg_similar_step(
    domain: str,
    limit: int,
    candidates: list[dict[str, Any]],
    sources_used: list[str],
) -> dict[str, Any] | None:
    if not domain:
        return None
    res = call_treg("treg.companies.similar", {"domain": domain, "limit": limit})
    if res.get("credits_exhausted") or res.get("budget_reached"):
        return res
    if res.get("ok"):
        sources_used.append("treg.companies.similar")
        candidates.extend(_similar_candidate(item) for item in _unwrap_items(res.get("data")))
    return None


def _treg_serp_step(
    search_q: str,
    limit: int,
    candidates: list[dict[str, Any]],
    sources_used: list[str],
) -> dict[str, Any] | None:
    if not search_q or len(candidates) >= limit:
        return None
    serp = call_treg("treg.google.serp.organic", {"q": search_q, "num": min(10, limit + 4)})
    if serp.get("credits_exhausted"):
        return serp
    if serp.get("budget_reached"):
        if candidates:
            return {
                "ok": True,
                "sources_used": sources_used,
                "candidates": candidates[:limit],
                "budget_reached": True,
                "budget_notice": serp.get("error", ""),
            }
        return serp
    if serp.get("ok"):
        serp_items = _unwrap_items(serp.get("data"))[:limit]
        if serp_items:
            sources_used.append("treg.google.serp.organic")
            candidates.extend(_serp_candidate(item) for item in serp_items)
    return None


def _treg_web_search_step(
    search_q: str,
    limit: int,
    candidates: list[dict[str, Any]],
    sources_used: list[str],
) -> dict[str, Any] | None:
    # Non-blocking waterfall fallback to treg.web.search if similar + SERP returned too few candidates
    if not search_q or len(candidates) >= 2:
        return None
    web_res = call_treg(
        "treg.web.search",
        {"q": search_q, "limit": min(10, limit + 2)},
        extra_headers={"X-Treg-Route-Max-Cost": "0.015"},
    )
    if web_res.get("credits_exhausted"):
        return web_res
    if web_res.get("ok"):
        web_items = _unwrap_items(web_res.get("data"))[:limit]
        if web_items:
            sources_used.append("treg.web.search")
            candidates.extend(_serp_candidate(item) for item in web_items)
    return None


def find_similar_via_treg(domain: str = "", query: str = "", limit: int = 8) -> dict[str, Any]:
    candidates: list[dict[str, Any]] = []
    sources_used: list[str] = []
    search_q = query.strip() or (f"competitors and alternatives to {domain}" if domain else "")
    for step in (
        lambda: _treg_similar_step(domain, limit, candidates, sources_used),
        lambda: _treg_serp_step(search_q, limit, candidates, sources_used),
        lambda: _treg_web_search_step(search_q, limit, candidates, sources_used),
    ):
        stop = step()
        if stop is not None:
            return stop
    return {"ok": True, "sources_used": sources_used, "candidates": candidates[:limit]}


def _company_profile(inner: dict[str, Any], *, domain: str, company_name: str, linkedin_url: str) -> dict[str, Any]:
    return {
        "name": _first(inner, "name", "company_name", default=company_name),
        "domain": _first(inner, "domain", default=domain),
        "description": sanitize_untrusted_text(str(_first(inner, "description", "overview")), 600),
        "industry": _first(inner, "industry", "category"),
        "employee_count": _first(inner, "employee_count", "employees", "size"),
        "founded_year": _first(inner, "founded_year", "founded"),
        "headquarters": _first(inner, "location", "headquarters", "country"),
        "funding_total": _first(inner, "total_funding", "funding"),
        "linkedin_url": _first(inner, "linkedin_url", "linkedin", default=linkedin_url),
        "x_handle": _first(inner, "twitter_handle", "x_handle", "twitter"),
    }


def _unwrap_inner_dict(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    inner_data = raw.get("output") if isinstance(raw.get("output"), dict) else raw.get("data")
    return inner_data if isinstance(inner_data, dict) else raw


def _fallback_company_search(
    profile: dict[str, Any], domain: str, company_name: str, sources: list[str]
) -> dict[str, Any] | None:
    search_pl = {"domain": domain, "limit": 3} if domain else {"name": company_name, "limit": 3}
    sr = call_treg("treg.companies.search", search_pl, extra_headers={"X-Treg-Route-Max-Cost": "0.02"})
    if sr.get("credits_exhausted") or sr.get("budget_reached"):
        return sr
    if not sr.get("ok"):
        return None
    items = _unwrap_items(sr.get("data"))
    if not items:
        return None
    sources.append("treg.companies.search")
    cand = _company_profile(items[0], domain=domain, company_name=company_name, linkedin_url="")
    for k, v in cand.items():
        if v and not profile.get(k):
            profile[k] = v
    return None


def _enrich_company(profile: dict[str, Any], domain: str, company_name: str, sources: list[str]) -> dict[str, Any] | None:
    payload: dict[str, Any] = {}
    if domain:
        payload["domain"] = domain
    if company_name:
        payload["name"] = company_name
    res = call_treg(
        "treg.companies.enrich:pro",
        payload,
        extra_headers={"X-Treg-Route-Max-Cost": "0.05"},
    )
    if res.get("credits_exhausted") or res.get("budget_reached"):
        return res
    if res.get("ok"):
        sources.append("treg.companies.enrich")
        inner = _unwrap_inner_dict(res.get("data"))
        if inner is not None:
            profile.update(_company_profile(inner, domain=domain, company_name=company_name, linkedin_url=""))

    # Fallback 1: treg.companies.search if enrich missed or returned minimal info
    if not profile.get("description") and not profile.get("linkedin_url"):
        return _fallback_company_search(profile, domain, company_name, sources)
    return None


def _discover_company_linkedin_via_web(company_name: str, domain: str, sources: list[str]) -> tuple[str, dict[str, Any] | None]:
    target = (company_name or domain).strip()
    if not target:
        return "", None
    wr = call_treg(
        "treg.web.search",
        {"q": f'site:linkedin.com/company "{target}"', "limit": 5},
        extra_headers={"X-Treg-Route-Max-Cost": "0.015"},
    )
    if wr.get("credits_exhausted") or wr.get("budget_reached"):
        return "", wr
    if wr.get("ok"):
        for item in _unwrap_items(wr.get("data"))[:5]:
            u = str(_first(item, "url", "link", "href")).strip()
            if "linkedin.com/company/" in u.lower():
                sources.append("treg.web.search")
                return u.split("?", 1)[0].rstrip("/"), None
    return "", None


def _enrich_linkedin(
    profile: dict[str, Any],
    linkedin_url: str,
    sources: list[str],
    *,
    company_name: str = "",
    domain: str = "",
) -> dict[str, Any] | None:
    li_target = profile.get("linkedin_url") or linkedin_url
    if not li_target and (company_name or domain):
        discovered, stop = _discover_company_linkedin_via_web(company_name, domain, sources)
        if stop:
            return stop
        if discovered:
            li_target = discovered
            profile["linkedin_url"] = discovered
    if not li_target:
        return None
    res = call_treg("treg.linkedin.company.profile", {"linkedin_url": li_target})
    if res.get("credits_exhausted") or res.get("budget_reached"):
        return res
    if not res.get("ok"):
        return None
    sources.append("treg.linkedin.company.profile")
    raw = res.get("data")
    if not isinstance(raw, dict):
        return None
    inner_data = raw.get("output") if isinstance(raw.get("output"), dict) else raw.get("data")
    inner = inner_data if isinstance(inner_data, dict) else raw
    profile.setdefault("follower_count", _first(inner, "follower_count", "followers", default=None))
    profile.setdefault("specialties", _first(inner, "specialties", default=[]))
    if not profile.get("description") and inner.get("description"):
        profile["description"] = sanitize_untrusted_text(str(inner["description"]), 600)
    return None


def enrich_company_via_treg(domain: str = "", company_name: str = "", linkedin_url: str = "") -> dict[str, Any]:
    profile: dict[str, Any] = {}
    sources_used: list[str] = []
    if domain or company_name:
        credits = _enrich_company(profile, domain, company_name, sources_used)
        if credits:
            return credits
    li_credits = _enrich_linkedin(profile, linkedin_url, sources_used, company_name=company_name, domain=domain)
    if li_credits:
        if li_credits.get("budget_reached") and profile:
            return {
                "ok": True,
                "sources_used": sources_used,
                "company_structure": profile,
                "budget_reached": True,
                "budget_notice": li_credits.get("error", ""),
            }
        return li_credits
    return {"ok": True, "sources_used": sources_used, "company_structure": profile}


def extract_technographics_via_treg(domain: str) -> dict[str, Any]:
    if not domain:
        return {"ok": False, "error": "Domain required for technographics lookup."}
    res = call_treg("leadmagic.x.technographics", {"domain": domain})
    if res.get("credits_exhausted") or res.get("budget_reached"):
        return res
    if not res.get("ok"):
        return {"ok": False, "error": res.get("error", "Technographics lookup unavailable")}
    raw = res.get("data")
    techs = _unwrap_items(raw)
    if not techs and isinstance(raw, dict):
        inner = raw.get("data") if isinstance(raw.get("data"), dict) else raw
        if isinstance(inner, dict) and isinstance(inner.get("technologies"), list):
            techs = [t if isinstance(t, dict) else {"name": str(t)} for t in inner["technologies"]]
    return {"ok": True, "source": "leadmagic.x.technographics", "technologies": techs[:40]}


from comp_treg_reviews import fetch_reviews_via_treg  # noqa: E402
from comp_treg_social import fetch_social_and_channels_via_treg  # noqa: E402

__all__ = [
    "TREG_BASE_URL",
    "TREG_BILLING_URL",
    "call_treg",
    "clear_api_cache",
    "enrich_company_via_treg",
    "extract_technographics_via_treg",
    "fetch_reviews_via_treg",
    "fetch_social_and_channels_via_treg",
    "find_similar_via_treg",
]
