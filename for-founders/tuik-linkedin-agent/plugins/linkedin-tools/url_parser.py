"""LinkedIn URL and URN parser (stdlib only)."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, unquote, urlparse

_URN_RE = re.compile(r"(urn:li:(?:activity|share|ugcPost|groupPost):(\d+))")
_POST_ID_RE = re.compile(r"[_-](activity|share|ugcPost)-(\d+)")
_PROFILE_RE = re.compile(r"linkedin\.com/in/([A-Za-z0-9._%-]+)", re.IGNORECASE)
_COMPANY_RE = re.compile(r"linkedin\.com/company/([A-Za-z0-9._%-]+)", re.IGNORECASE)


def parse_linkedin_post_url(url_or_urn: str) -> dict[str, str]:
    """Extract normalized post_urn, post_id, and optional comment_urn from a LinkedIn URL or URN."""
    raw = (url_or_urn or "").strip()
    if not raw:
        return {"raw": "", "post_urn": "", "post_id": "", "comment_urn": "", "kind": "unknown"}

    decoded = unquote(raw)
    post_urn = ""
    post_id = ""
    comment_urn = ""

    m_urn = _URN_RE.search(decoded)
    if m_urn:
        post_urn = m_urn.group(1)
        post_id = m_urn.group(2)
    else:
        m_slug = _POST_ID_RE.search(decoded)
        if m_slug:
            kind_tok, num = m_slug.group(1), m_slug.group(2)
            post_urn = f"urn:li:{kind_tok}:{num}"
            post_id = num
        elif raw.isdigit() and len(raw) >= 10:
            post_id = raw
            post_urn = f"urn:li:activity:{raw}"

    parsed = urlparse(raw)
    if parsed.query:
        qs = parse_qs(parsed.query)
        c_vals = qs.get("commentUrn") or qs.get("dashCommentUrn") or []
        if c_vals:
            comment_urn = unquote(c_vals[0])

    return {
        "raw": raw,
        "post_urn": post_urn,
        "post_id": post_id,
        "comment_urn": comment_urn,
        "kind": "comment" if comment_urn else ("post" if post_urn else "unknown"),
    }


def parse_linkedin_profile_input(url_or_handle: str) -> dict[str, str]:
    """Normalize a LinkedIn profile URL or handle into both linkedin_url and linkedin_handle."""
    raw = (url_or_handle or "").strip()
    if not raw:
        return {"linkedin_url": "", "linkedin_handle": "", "kind": "unknown"}

    m_prof = _PROFILE_RE.search(raw)
    if m_prof:
        handle = m_prof.group(1).strip("/")
        return {
            "linkedin_url": f"https://www.linkedin.com/in/{handle}/",
            "linkedin_handle": handle,
            "kind": "person",
        }

    m_co = _COMPANY_RE.search(raw)
    if m_co:
        handle = m_co.group(1).strip("/")
        return {
            "linkedin_url": f"https://www.linkedin.com/company/{handle}/",
            "linkedin_handle": handle,
            "kind": "company",
        }

    clean = raw.lstrip("@").strip("/")
    if re.fullmatch(r"[A-Za-z0-9._-]{2,100}", clean):
        return {
            "linkedin_url": f"https://www.linkedin.com/in/{clean}/",
            "linkedin_handle": clean,
            "kind": "person",
        }
    return {"linkedin_url": raw, "linkedin_handle": "", "kind": "unknown"}
