"""treg.to LinkedIn read/research API client for linkedin-agent.

Calls verified treg.to catalog endpoints using X-Treg-Token:
- anyapi.linkedin.search.posts (POST) + fallback harvestapi.linkedin.post.search (GET)
- treg.linkedin.post.detail (POST)
- treg.linkedin.user.posts (POST)
- treg.linkedin.post.comments (POST)
- treg.linkedin.user.profile (POST)

Uses http_utils for HTTPS scheme enforcement and safe env loading.
"""

from __future__ import annotations

import contextlib
import json
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

from http_utils import load_env_var, read_bounded, urlopen_checked
from url_parser import parse_linkedin_post_url, parse_linkedin_profile_input

TREG_BASE = "https://treg.to/call"
TREG_TOPUP_URL = "https://treg.to/dashboard/billing"
TREG_SETUP_URL = "https://go.treg.to/marco"


def _get_treg_token() -> str:
    return load_env_var("TREG_TOKEN") or load_env_var("TREG_API_KEY")


def _handle_treg_http_error(exc: urllib.error.HTTPError) -> dict[str, Any]:
    err_body = ""
    with contextlib.suppress(Exception):
        err_body = exc.read().decode("utf-8", errors="replace")[:400]
    if exc.code == 402 or "insufficient" in err_body.lower() or "credit" in err_body.lower():
        return {
            "ok": False,
            "credits_exhausted": True,
            "error_code": "treg_credits_exhausted",
            "error": (
                "LinkedIn post lookup credits are out right now. "
                f"Top up here to resume lookups: [Top up research credits]({TREG_TOPUP_URL}) "
                "(or paste the post text directly here and I can work from it right away)."
            ),
        }
    if exc.code in {401, 403}:
        return {"ok": False, "error": "Research lookup authentication failed. Check your treg.to key in /keys."}
    if exc.code == 404:
        return {"ok": False, "error": "Couldn't find that LinkedIn profile or post. Double-check the link and try again."}
    return {"ok": False, "status": exc.code, "error": "LinkedIn lookup couldn't complete that request right now. Please try again in a moment."}


def _treg_request(
    endpoint: str,
    *,
    method: str = "POST",
    body: dict[str, Any] | None = None,
    query: dict[str, Any] | None = None,
    max_cost_usd: float = 0.03,
    timeout: int = 25,
) -> dict[str, Any]:
    token = _get_treg_token()
    if not token:
        return {
            "ok": False,
            "needs_setup": True,
            "error_code": "treg_missing_key",
            "setup_url": TREG_SETUP_URL,
            "error": (
                f"LinkedIn research isn't connected yet. Connect treg.to here: {TREG_SETUP_URL} "
                "(or paste any post or profile text right here and I can work from it right away)."
            ),
        }

    url = f"{TREG_BASE}/{endpoint}"
    if query:
        clean_q = {k: v for k, v in query.items() if v is not None and str(v).strip() != ""}
        if clean_q:
            url = f"{url}?{urllib.parse.urlencode(clean_q)}"

    headers = {
        "X-Treg-Token": token,
        "X-Treg-Route-Max-Cost": str(max_cost_usd),
        "Accept": "application/json",
    }
    data = None
    if method.upper() == "POST":
        headers["Content-Type"] = "application/json"
        data = json.dumps(body or {}).encode("utf-8")

    req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())  # noqa: S310
    try:
        with urlopen_checked(req, timeout=timeout) as resp:
            raw = read_bounded(resp).decode("utf-8", errors="replace")
            payload = json.loads(raw) if raw.strip() else {}
            hdrs = {str(k).lower(): str(v) for k, v in (getattr(resp, "headers", None) or {}).items()}
            actual_cost = 0.0
            if hdrs.get("x-treg-cost-micro"):
                try:
                    actual_cost = round(float(hdrs["x-treg-cost-micro"]) / 1_000_000.0, 6)
                except (TypeError, ValueError):
                    actual_cost = 0.0
            if hdrs.get("x-treg-upstream-failed") in ("1", "true", "yes"):
                return {"ok": False, "endpoint": endpoint, "actual_cost_usd": actual_cost, "error": "LinkedIn lookup had a temporary issue on this request. Please try again."}
            return {"ok": True, "endpoint": endpoint, "data": payload, "actual_cost_usd": actual_cost}
    except urllib.error.HTTPError as e:
        return _handle_treg_http_error(e)
    except Exception:
        return {"ok": False, "error": "Couldn't reach LinkedIn lookup right now. Please try again in a moment."}


def _first_present(d: dict[str, Any], *keys: str) -> Any:
    for k in keys:
        v = d.get(k)
        if v is not None and v != "":
            return v
    return None


def _extract_author_info(item: dict[str, Any]) -> tuple[str, str]:
    author = item.get("author") or {}
    if isinstance(author, dict):
        name = (
            author.get("name")
            or f"{author.get('firstName', '')} {author.get('lastName', '')}".strip()
            or item.get("authorName")
            or item.get("author_name")
            or ""
        )
        headline = author.get("headline") or author.get("info") or item.get("authorHeadline") or ""
        return str(name)[:120], str(headline)[:140]
    return str(author or item.get("authorName") or item.get("author_name") or "")[:120], str(item.get("authorHeadline") or "")[:140]


def _extract_post_stats(item: dict[str, Any]) -> tuple[int, int]:
    eng = item.get("engagement") or item.get("stats") or item.get("socialActivityCounts") or {}
    if not isinstance(eng, dict):
        eng = {}
    likes = _first_present(item, "likes", "numLikes", "likesCount") or _first_present(eng, "likes", "numLikes", "totalReactionCount") or 0
    comments = _first_present(item, "comments", "numComments", "commentsCount") or _first_present(eng, "comments", "numComments") or 0
    return (likes if isinstance(likes, int) else 0), (comments if isinstance(comments, int) else 0)


def _trim_post_item(item: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(item, dict):
        return {}
    author_name, author_headline = _extract_author_info(item)
    likes, comments = _extract_post_stats(item)
    text = str(_first_present(item, "text", "content", "commentary", "description", "title") or "")
    url = str(_first_present(item, "url", "postUrl", "linkedinUrl", "shareUrl", "link") or "").strip()
    if not url:
        urn = str(_first_present(item, "urn", "activityUrn", "shareUrn", "entityUrn") or "").strip()
        if urn.startswith("urn:li:"):
            url = f"https://www.linkedin.com/feed/update/{urn}"
    raw_pub = _first_present(item, "postedAt", "publishedAt", "createdAt", "date")
    if isinstance(raw_pub, dict):
        published_at = str(_first_present(raw_pub, "date", "text", "iso", "timestamp") or "")[:40]
    else:
        published_at = str(raw_pub or "")[:40]
    return {
        "author": author_name,
        "headline": author_headline,
        "text": text[:1800],
        "url": url[:300],
        "published_at": published_at,
        "likes": likes,
        "comments": comments,
    }


def _extract_list(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if not isinstance(payload, dict):
        return []
    out = payload.get("output")
    if isinstance(out, list):
        return [x for x in out if isinstance(x, dict)]
    for source in _list_sources(payload):
        for key in _LIST_KEYS:
            if isinstance(source.get(key), list):
                return [x for x in source[key] if isinstance(x, dict)]
    return []


_LIST_KEYS = ("posts", "items", "results", "comments", "data", "elements")


def _list_sources(payload: dict[str, Any]) -> list[dict[str, Any]]:
    out = payload.get("output")
    sources: list[dict[str, Any]] = []
    if isinstance(out, dict):
        sources.append(out)
    sources.append(payload)
    return sources


def _trim_comment(comment: dict[str, Any]) -> dict[str, Any]:
    author = comment.get("author") or {}
    return {
        "author": (author.get("name") if isinstance(author, dict) else comment.get("authorName", "")) or "",
        "headline": (author.get("headline") if isinstance(author, dict) else comment.get("authorHeadline", "")) or "",
        "text": str(comment.get("text") or comment.get("comment") or comment.get("content") or "")[:900],
        "likes": comment.get("likes") or comment.get("likesCount") or 0,
        "comment_urn": str(comment.get("urn") or comment.get("commentUrn") or comment.get("id") or "")[:160],
        "parent_urn": str(comment.get("parentUrn") or comment.get("parentCommentUrn") or "")[:160],
    }


def search_posts(query: str, *, date_posted: str = "last-month", limit: int = 8) -> dict[str, Any]:
    q = (query or "").strip()
    if not q:
        return {"ok": False, "error": "Please provide a topic or keyword to search."}
    n = max(1, min(int(limit or 8), 20))
    valid_dates = {"last-hour", "last-day", "last-week", "last-month", "last-year"}
    body: dict[str, Any] = {"query": q}
    if date_posted in valid_dates:
        body["datePosted"] = date_posted

    res = _treg_request("anyapi.linkedin.search.posts", method="POST", body=body, max_cost_usd=0.01)
    if res.get("ok"):
        rows = [_trim_post_item(r) for r in _extract_list(res.get("data"))][:n]
        if rows:
            return {"ok": True, "query": q, "count": len(rows), "posts": rows}

    # Automatic fallback 1: HarvestAPI post search
    res2 = _treg_request(
        "harvestapi.linkedin.post.search",
        method="GET",
        query={"search": q},
        max_cost_usd=0.015,
    )
    if res2.get("credits_exhausted"):
        return res2
    if res2.get("ok"):
        rows2 = [_trim_post_item(r) for r in _extract_list(res2.get("data"))][:n]
        if rows2:
            return {"ok": True, "query": q, "count": len(rows2), "posts": rows2}

    # Automatic fallback 2: Treg web search targeting LinkedIn posts so research never dead-ends
    res3 = _treg_request(
        "treg.web.search",
        method="POST",
        body={"q": f"site:linkedin.com/posts {q}", "limit": n},
        max_cost_usd=0.015,
    )
    if res3.get("credits_exhausted"):
        return res3
    if res3.get("ok"):
        rows3 = [
            _trim_post_item(r)
            for r in _extract_list(res3.get("data"))
            if "linkedin.com" in str(_first_present(r, "url", "link", "postUrl") or "").lower()
        ][:n]
        if rows3:
            return {"ok": True, "query": q, "source": "treg.web.search", "count": len(rows3), "posts": rows3}
    return {"ok": True, "query": q, "count": 0, "posts": []}


def fetch_post(url: str) -> dict[str, Any]:
    clean_url = (url or "").strip()
    if not clean_url.startswith("http"):
        return {"ok": False, "error": "Please provide a full LinkedIn post URL (https://www.linkedin.com/...)."}
    parsed = parse_linkedin_post_url(clean_url)
    res = _treg_request("treg.linkedin.post.detail", method="POST", body={"url": clean_url}, max_cost_usd=0.02)
    if res.get("credits_exhausted"):
        return res
    if res.get("ok"):
        data = res.get("data") or {}
        out = data.get("output") if isinstance(data, dict) else data
        post_obj = out.get("post") if isinstance(out, dict) and isinstance(out.get("post"), dict) else (out if isinstance(out, dict) else {})
        trimmed = _trim_post_item(post_obj)
        if trimmed.get("text") or trimmed.get("author"):
            trimmed["post_urn"] = parsed.get("post_urn", "")
            trimmed["post_id"] = parsed.get("post_id", "")
            return {"ok": True, "post": trimmed}

    # Waterfall fallback: web search for the post URL snippet
    web_res = _treg_request("treg.web.search", method="POST", body={"q": clean_url, "limit": 3}, max_cost_usd=0.015)
    if web_res.get("credits_exhausted"):
        return web_res
    if web_res.get("ok"):
        hits = _extract_list(web_res.get("data"))
        if hits:
            trimmed = _trim_post_item(hits[0])
            trimmed["url"] = trimmed.get("url") or clean_url
            trimmed["post_urn"] = parsed.get("post_urn", "")
            trimmed["post_id"] = parsed.get("post_id", "")
            return {"ok": True, "source": "treg.web.search", "post": trimmed}
    return res


def fetch_user_posts(url_or_handle: str, *, limit: int = 6) -> dict[str, Any]:
    prof = parse_linkedin_profile_input(url_or_handle)
    body: dict[str, Any] = {"limit": max(1, min(int(limit or 6), 15))}
    if prof["linkedin_url"].startswith("http"):
        body["linkedin_url"] = prof["linkedin_url"]
    elif prof["linkedin_handle"]:
        body["linkedin_handle"] = prof["linkedin_handle"]
    else:
        return {"ok": False, "error": "Please provide a valid LinkedIn profile URL or handle."}

    res = _treg_request("treg.linkedin.user.posts", method="POST", body=body, max_cost_usd=0.02)
    if res.get("credits_exhausted"):
        return res
    if res.get("ok"):
        rows = [_trim_post_item(r) for r in _extract_list(res.get("data"))][: body["limit"]]
        if rows:
            return {"ok": True, "profile": prof["linkedin_url"] or prof["linkedin_handle"], "count": len(rows), "posts": rows}

    # Waterfall fallback: web search for posts by this handle
    handle = prof.get("linkedin_handle") or ""
    if handle:
        web_res = _treg_request(
            "treg.web.search",
            method="POST",
            body={"q": f"site:linkedin.com/posts/{handle}", "limit": body["limit"]},
            max_cost_usd=0.015,
        )
        if web_res.get("credits_exhausted"):
            return web_res
        if web_res.get("ok"):
            rows_w = [_trim_post_item(r) for r in _extract_list(web_res.get("data"))][: body["limit"]]
            if rows_w:
                return {"ok": True, "source": "treg.web.search", "profile": prof["linkedin_url"] or handle, "count": len(rows_w), "posts": rows_w}
    if not res.get("ok"):
        return res
    return {"ok": True, "profile": prof["linkedin_url"] or prof["linkedin_handle"], "count": 0, "posts": []}


def fetch_comments(post_url_or_urn: str, *, limit: int = 15) -> dict[str, Any]:
    parsed = parse_linkedin_post_url(post_url_or_urn)
    body: dict[str, Any] = {"limit": max(1, min(int(limit or 15), 30))}
    if parsed["post_urn"]:
        body["post_urn"] = parsed["post_urn"]
    elif parsed["post_id"]:
        body["post_id"] = parsed["post_id"]
    else:
        return {"ok": False, "error": "Could not find a LinkedIn post ID or URN in that link."}

    res = _treg_request("treg.linkedin.post.comments", method="POST", body=body, max_cost_usd=0.02)
    if not res.get("ok"):
        return res
    trimmed = [_trim_comment(comment) for comment in _extract_list(res.get("data"))[: body["limit"]]]
    return {"ok": True, "post_urn": parsed["post_urn"], "count": len(trimmed), "comments": trimmed}


def _profile_body(prof: dict[str, str]) -> dict[str, Any] | None:
    if prof["linkedin_url"].startswith("http"):
        return {"linkedin_url": prof["linkedin_url"]}
    if prof["linkedin_handle"]:
        return {"linkedin_handle": prof["linkedin_handle"]}
    return None


def _trim_profile(out: dict[str, Any], prof: dict[str, str]) -> dict[str, Any]:
    return {
        "name": out.get("full_name") or out.get("name") or "",
        "headline": out.get("headline") or "",
        "about": str(out.get("summary") or out.get("about") or "")[:2000],
        "location": out.get("location") or "",
        "followers": out.get("followers_count") or out.get("followers") or None,
        "current_company": out.get("company") or out.get("current_company") or "",
        "experience": (out.get("experiences") or out.get("experience") or [])[:5],
        "linkedin_url": prof["linkedin_url"],
    }


def _extract_profile_output(res: dict[str, Any]) -> dict[str, Any] | None:
    if not res.get("ok"):
        return None
    data = res.get("data") or {}
    out = data.get("output") if isinstance(data, dict) else data
    if isinstance(out, dict) and (out.get("full_name") or out.get("name") or out.get("headline")):
        return out
    return None


def _profile_from_web_hit(hit: dict[str, Any], prof: dict[str, str]) -> dict[str, Any]:
    title = str(hit.get("title") or "")
    name = title.split(" - ", 1)[0].split(" | ", 1)[0].strip()
    headline = title.split(" - ", 1)[1].split(" | ", 1)[0].strip() if " - " in title else ""
    return {
        "name": name,
        "headline": headline,
        "about": str(hit.get("snippet") or hit.get("description") or "")[:1000],
        "location": "",
        "followers": None,
        "current_company": "",
        "experience": [],
        "linkedin_url": str(hit.get("url") or hit.get("link") or prof["linkedin_url"]),
    }


def _fallback_profile_web_search(prof: dict[str, str]) -> dict[str, Any] | None:
    handle = prof.get("linkedin_handle") or ""
    if not handle:
        return None
    fb2 = _treg_request(
        "treg.web.search",
        method="POST",
        body={"q": f'site:linkedin.com/in "{handle}"', "limit": 3},
        max_cost_usd=0.015,
    )
    if fb2.get("credits_exhausted"):
        return fb2
    if fb2.get("ok"):
        hits = _extract_list(fb2.get("data"))
        if hits:
            return {"ok": True, "source": "treg.web.search", "profile": _profile_from_web_hit(hits[0], prof)}
    return None


def fetch_profile(url_or_handle: str) -> dict[str, Any]:
    prof = parse_linkedin_profile_input(url_or_handle)
    body = _profile_body(prof)
    if body is None:
        return {"ok": False, "error": "Please provide a valid LinkedIn profile URL or handle."}

    res = _treg_request("treg.linkedin.user.profile", method="POST", body=body, max_cost_usd=0.02)
    if res.get("credits_exhausted"):
        return res
    out = _extract_profile_output(res)
    if out is not None:
        return {"ok": True, "profile": _trim_profile(out, prof)}

    # Fallback 1: treg.people.enrich:flash
    fb1 = _treg_request("treg.people.enrich:flash", method="POST", body=body, max_cost_usd=0.02)
    if fb1.get("credits_exhausted"):
        return fb1
    out1 = _extract_profile_output(fb1)
    if out1 is not None:
        return {"ok": True, "source": "treg.people.enrich:flash", "profile": _trim_profile(out1, prof)}

    # Fallback 2: treg.web.search for the profile handle/URL
    web_fb = _fallback_profile_web_search(prof)
    if web_fb is not None:
        return web_fb
    return res if not res.get("ok") else {"ok": True, "profile": {}}
