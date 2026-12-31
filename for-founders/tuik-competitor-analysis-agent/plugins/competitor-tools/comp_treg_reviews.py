"""treg.to review retrieval across Trustpilot, ProductHunt and Google Maps."""

from __future__ import annotations

from typing import Any

from comp_http_utils import sanitize_untrusted_text
from comp_treg_client import _first, _unwrap_items, call_treg


def _review(platform: str, item: dict[str, Any], *, default_rating: Any = None) -> dict[str, Any]:
    return {
        "platform": platform,
        "rating": _first(item, "rating", "stars", "score", default=default_rating),
        "title": sanitize_untrusted_text(str(_first(item, "title")), 200),
        "text": sanitize_untrusted_text(str(_first(item, "text", "content", "review", "snippet")), 700),
        "author": _first(item, "author", "reviewer", "user"),
        "date": _first(item, "date", "created_at"),
    }


def _trustpilot(domain: str, limit: int, reviews: list[dict[str, Any]], sources: list[str]) -> dict[str, Any] | None:
    if not domain:
        return None
    res = call_treg("crawl4ai.trustpilot.business.reviews", {"domain": domain, "limit": limit})
    if res.get("credits_exhausted") or res.get("budget_reached"):
        return res
    if res.get("ok"):
        sources.append("crawl4ai.trustpilot.business.reviews")
        reviews.extend(_review("trustpilot", item) for item in _unwrap_items(res.get("data")))
    return None


def _producthunt(company_name: str, reviews: list[dict[str, Any]], sources: list[str]) -> dict[str, Any] | None:
    if not company_name:
        return None
    slug = company_name.strip().lower().replace(" ", "-")
    res = call_treg("crawl4ai.producthunt.product.detail", {"slug": slug})
    if res.get("credits_exhausted") or res.get("budget_reached"):
        return res
    if not res.get("ok"):
        return None
    sources.append("crawl4ai.producthunt.product.detail")
    for item in _unwrap_items(res.get("data")):
        # ProductHunt comments are unrated unless an explicit rating field is present; never force 5★.
        review = _review("producthunt", item, default_rating=None)
        review["title"] = review["title"] or "ProductHunt Launch Feedback"
        reviews.append(review)
    return None


def _google_maps(company_name: str, limit: int, reviews: list[dict[str, Any]], sources: list[str]) -> dict[str, Any] | None:
    if not company_name:
        return None
    # Step 1: resolve Google Maps place_id via treg.google.serp.maps ({q}) because treg.google.maps.reviews requires {place_id}
    maps_res = call_treg(
        "treg.google.serp.maps",
        {"q": company_name},
        extra_headers={"X-Treg-Route-Max-Cost": "0.02"},
    )
    if maps_res.get("credits_exhausted") or maps_res.get("budget_reached"):
        return maps_res
    place_id = ""
    if maps_res.get("ok"):
        for item in _unwrap_items(maps_res.get("data"))[:3]:
            pid = str(_first(item, "place_id", "placeId", "data_id")).strip()
            if pid:
                place_id = pid
                break
    if not place_id:
        return None
    res = call_treg("treg.google.maps.reviews", {"place_id": place_id, "limit": limit})
    if res.get("credits_exhausted") or res.get("budget_reached"):
        return res
    if not res.get("ok"):
        return None
    sources.append("treg.google.maps.reviews")
    reviews.extend(_review("google_maps", item) for item in _unwrap_items(res.get("data")))
    return None


def _web_reviews_fallback(
    company_name: str,
    domain: str,
    limit: int,
    reviews: list[dict[str, Any]],
    sources: list[str],
) -> dict[str, Any] | None:
    if len(reviews) >= 3:
        return None
    target = (company_name or domain).strip()
    if not target:
        return None
    q = f'"{target}" reviews site:g2.com OR site:trustpilot.com OR site:capterra.com OR site:reddit.com'
    res = call_treg(
        "treg.web.search",
        {"q": q, "limit": max(5, min(10, limit))},
        extra_headers={"X-Treg-Route-Max-Cost": "0.015"},
    )
    if res.get("credits_exhausted") or res.get("budget_reached"):
        return res
    if not res.get("ok"):
        return None
    items = _unwrap_items(res.get("data"))[:limit]
    if items:
        sources.append("treg.web.search")
        for item in items:
            url = str(_first(item, "url", "link", "href")).lower()
            plat = "g2" if "g2.com" in url else ("trustpilot" if "trustpilot" in url else ("capterra" if "capterra" in url else ("reddit" if "reddit.com" in url else "web")))
            rev = _review(plat, item)
            if url:
                rev["url"] = str(_first(item, "url", "link", "href"))[:300]
            reviews.append(rev)
    return None


def fetch_reviews_via_treg(company_name: str, domain: str = "", limit: int = 10) -> dict[str, Any]:
    reviews: list[dict[str, Any]] = []
    sources_used: list[str] = []
    for step in (
        lambda: _trustpilot(domain, limit, reviews, sources_used),
        lambda: _producthunt(company_name, reviews, sources_used),
        lambda: _google_maps(company_name, limit, reviews, sources_used),
        lambda: _web_reviews_fallback(company_name, domain, limit, reviews, sources_used),
    ):
        stop_res = step()
        if stop_res:
            if stop_res.get("budget_reached") and reviews:
                return {
                    "ok": True,
                    "sources_used": sources_used,
                    "reviews": reviews,
                    "budget_reached": True,
                    "budget_notice": stop_res.get("error", ""),
                }
            return stop_res
    return {"ok": True, "sources_used": sources_used, "reviews": reviews}
