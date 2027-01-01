"""treg.to social post and marketing-channel retrieval."""

from __future__ import annotations

import re
from typing import Any

from comp_http_utils import sanitize_untrusted_text
from comp_treg_client import _first, _unwrap_items, call_treg

_COUNT_RE = re.compile(r"^\s*([+-]?\d+(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)\s*([kmb])?\s*\+?\s*$", re.IGNORECASE)
_COUNT_FALLBACK_RE = re.compile(r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*([kmb])?\b", re.IGNORECASE)
_COUNT_MULTIPLIERS = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}


def _parse_count(value: Any) -> int:
    """Safely parse social engagement counts such as '1.2K', '3.4M', '1,234', '500+', or ints."""
    if value is None or isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return max(0, int(value))
    raw = str(value).strip()
    if not raw:
        return 0
    match = _COUNT_RE.match(raw) or _COUNT_FALLBACK_RE.search(raw)
    if not match:
        return 0
    num_str, suffix = match.group(1), match.group(2)
    try:
        num = float(num_str.replace(",", ""))
    except ValueError:
        return 0
    mult = _COUNT_MULTIPLIERS.get((suffix or "").lower(), 1)
    return max(0, int(round(num * mult)))


def _normalize_social_post(item: dict[str, Any], platform: str) -> dict[str, Any]:
    text = str(_first(item, "text", "content", "commentary", "full_text", "description")).strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    hook = lines[0] if lines else text[:140]
    likes = _parse_count(_first(item, "likes", "like_count", "num_likes", "favorite_count", default=0))
    comments = _parse_count(_first(item, "comments", "comment_count", "num_comments", "reply_count", default=0))
    reposts = _parse_count(_first(item, "reposts", "shares", "Shares", "num_shares", "retweet_count", default=0))
    return {
        "platform": platform,
        "url": _first(item, "url", "post_url", "permalink"),
        "author": _first(item, "author_name", "author", "username"),
        "posted_at": _first(item, "posted_at", "created_at", "date"),
        "hook_opening": sanitize_untrusted_text(hook, 220),
        "text": sanitize_untrusted_text(text, 1200),
        "likes": likes,
        "comments": comments,
        "reposts": reposts,
        "engagement_total": likes + (comments * 2) + (reposts * 2),
        "media_type": _first(item, "media_type", "type", default="text"),
    }


def _collect(platform: str, result: dict[str, Any], bucket: list[dict[str, Any]]) -> None:
    if not result.get("ok"):
        return
    bucket.extend(_normalize_social_post(post, platform) for post in _unwrap_items(result.get("data")))


def _search(
    platform: str,
    endpoint: str,
    payload: dict[str, Any],
    bucket: list[dict[str, Any]],
    sources: list[str],
) -> dict[str, Any] | None:
    result = call_treg(endpoint, payload)
    if result.get("credits_exhausted") or result.get("budget_reached"):
        return result
    if not result.get("ok"):
        return None
    sources.append(endpoint)
    _collect(platform, result, bucket)
    return None


def _channels_audit(
    company_name: str,
    domain: str,
    channels: dict[str, Any],
    sources: list[str],
) -> dict[str, Any] | None:
    if company_name or domain:
        meta_pl = {"company_name": company_name, "limit": 5} if company_name else {"company_domain": domain, "limit": 5}
        meta_ads = call_treg("treg.meta-ads.library.advertiser", meta_pl)
        if meta_ads.get("credits_exhausted") or meta_ads.get("budget_reached"):
            return meta_ads
        if (not meta_ads.get("ok") or not _unwrap_items(meta_ads.get("data"))) and company_name and domain:
            meta_ads = call_treg("treg.meta-ads.library.advertiser", {"company_domain": domain, "limit": 5})
            if meta_ads.get("credits_exhausted") or meta_ads.get("budget_reached"):
                return meta_ads
        if meta_ads.get("ok"):
            sources.append("treg.meta-ads.library.advertiser")
            channels["meta_ads"] = _unwrap_items(meta_ads.get("data"))[:5]
    if not domain:
        return None
    for key, endpoint, payload in (
        ("google_ads", "adyntel.google.ads.transparency", {"domain": domain}),
        ("linkedin_ads", "adyntel.linkedin.search.ads.company", {"domain": domain}),
        ("seo_overview", "spyfu.google.domain.overview", {"domain": domain}),
    ):
        result = call_treg(endpoint, payload)
        if result.get("credits_exhausted") or result.get("budget_reached"):
            return result
        if not result.get("ok"):
            continue
        sources.append(endpoint)
        items = _unwrap_items(result.get("data"))[:5]
        channels[key] = items or result.get("data")
    return None


def _social_response(
    sources_used: list[str],
    linkedin_posts: list[dict[str, Any]],
    x_posts: list[dict[str, Any]],
    channels: dict[str, Any],
    limit: int,
    *,
    budget_notice: str | None = None,
) -> dict[str, Any]:
    linkedin_posts.sort(key=lambda post: post.get("engagement_total", 0), reverse=True)
    x_posts.sort(key=lambda post: post.get("engagement_total", 0), reverse=True)
    payload: dict[str, Any] = {
        "ok": True,
        "sources_used": sources_used,
        "linkedin_posts": linkedin_posts[:limit],
        "x_posts": x_posts[:limit],
        "marketing_channels": channels,
    }
    if budget_notice is not None:
        payload["budget_reached"] = True
        payload["budget_notice"] = budget_notice
    return payload


def _stop_or_partial(
    stop_res: dict[str, Any],
    sources_used: list[str],
    linkedin_posts: list[dict[str, Any]],
    x_posts: list[dict[str, Any]],
    channels: dict[str, Any],
    limit: int,
) -> dict[str, Any]:
    if stop_res.get("budget_reached") and (linkedin_posts or x_posts or channels):
        return _social_response(
            sources_used,
            linkedin_posts,
            x_posts,
            channels,
            limit,
            budget_notice=str(stop_res.get("error", "")),
        )
    return stop_res


def _fetch_platform_posts(
    platform: str,
    calls: list[tuple[str, dict[str, Any]]],
    bucket: list[dict[str, Any]],
    sources: list[str],
) -> dict[str, Any] | None:
    for idx, (ep, pl) in enumerate(calls):
        if idx > 0 and len(bucket) >= 3:
            break
        err = _search(platform, ep, pl, bucket, sources)
        if err:
            return err
    return None


def fetch_social_and_channels_via_treg(
    company_name: str,
    domain: str = "",
    linkedin_url: str = "",
    x_handle: str = "",
    limit: int = 8,
    include_channels: bool = True,
) -> dict[str, Any]:
    from concurrent.futures import ThreadPoolExecutor

    brand_q = f'"{company_name}"' if company_name else domain
    li_calls: list[tuple[str, dict[str, Any]]] = []
    if linkedin_url:
        li_calls.append(("treg.linkedin.company.posts", {"linkedin_url": linkedin_url, "limit": limit}))
    if brand_q:
        li_calls.append(("anyapi.linkedin.search.posts", {"query": brand_q, "limit": limit}))
        li_calls.append(("treg.web.search", {"q": f"site:linkedin.com/posts {brand_q}", "limit": limit}))

    clean_x = x_handle.strip().lstrip("@")
    x_q = clean_x or domain or company_name
    x_calls: list[tuple[str, dict[str, Any]]] = []
    if clean_x:
        x_calls.append(("treg.x.user.posts", {"username": clean_x, "limit": limit}))
    if x_q:
        x_calls.append(("treg.x.search.posts", {"q": x_q, "limit": limit}))
        x_calls.append(("anyapi.x.search.posts", {"query": x_q, "limit": limit}))
        x_calls.append(("treg.web.search", {"q": f'site:x.com "{x_q}"', "limit": limit}))

    def _run_li() -> tuple[list[dict[str, Any]], list[str], dict[str, Any] | None]:
        posts: list[dict[str, Any]] = []
        srcs: list[str] = []
        err = _fetch_platform_posts("linkedin", li_calls, posts, srcs)
        return posts, srcs, err

    def _run_x() -> tuple[list[dict[str, Any]], list[str], dict[str, Any] | None]:
        posts: list[dict[str, Any]] = []
        srcs: list[str] = []
        err = _fetch_platform_posts("x", x_calls, posts, srcs)
        return posts, srcs, err

    def _run_ch() -> tuple[dict[str, Any], list[str], dict[str, Any] | None]:
        ch: dict[str, Any] = {}
        srcs: list[str] = []
        if not (include_channels and (domain or company_name)):
            return ch, srcs, None
        err = _channels_audit(company_name, domain, ch, srcs)
        return ch, srcs, err

    with ThreadPoolExecutor(max_workers=3) as pool:
        f_li = pool.submit(_run_li)
        f_x = pool.submit(_run_x)
        f_ch = pool.submit(_run_ch)
        linkedin_posts, li_srcs, li_err = f_li.result(timeout=20)
        x_posts, x_srcs, x_err = f_x.result(timeout=20)
        channels, ch_srcs, ch_err = f_ch.result(timeout=20)

    sources_used = list(dict.fromkeys(li_srcs + x_srcs + ch_srcs))
    first_err = li_err or x_err or ch_err
    if first_err:
        return _stop_or_partial(first_err, sources_used, linkedin_posts, x_posts, channels, limit)
    return _social_response(sources_used, linkedin_posts, x_posts, channels, limit)
