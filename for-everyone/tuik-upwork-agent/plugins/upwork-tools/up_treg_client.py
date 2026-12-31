"""Treg Smart Router contact lookup client (fast email cascade, phone, company info, LinkedIn finder, cost estimator, local cache)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import re
import threading
import time
from typing import Any
from urllib.parse import urlencode

from up_http_utils import get_env_var, http_json_request, normalize_domain, sanitize_untrusted_text
from up_store import (
    TTL_EMAIL_SEC,
    TTL_PHONE_SEC,
    TTL_PROFILE_SEC,
    cache_get,
    cache_put,
    get_actual_spend_since,
    list_contacts,
    make_cache_key,
    record_spend,
    upsert_contact,
)

TREG_BASE_URL = "https://treg.to/call"
TREG_AFFILIATE_URL = "https://go.treg.to/marco"
TREG_BILLING_URL = "https://treg.to/dashboard/billing"

EST_LINKEDIN_USD = 0.002
EST_EMAIL_USD = 0.006
EST_VERIFY_USD = 0.001
EST_PHONE_USD = 0.06
EST_COMPANY_USD = 0.01

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_LI_URL_RE = re.compile(r"https?://(?:[a-z0-9-]+\.)?linkedin\.com/(?:in|company)/[^\s\"'<>?#]+", re.IGNORECASE)
_LI_MEMBER_ID_RE = re.compile(r"/in/(?:acw|aco)[a-z0-9_-]{12,}$", re.IGNORECASE)
_COMPANY_SUFFIX_RE = re.compile(
    r"\b(?:inc|llc|ltd|limited|corp|corporation|gmbh|sarl|sas|bv|pty|plc|co|solutions|systems|labs|studio|studios|"
    r"agency|consulting|group|partners|media|drinks|foods|ventures|technologies|tech|software|digital|capital|global|"
    r"enterprises|holdings|networks|services|analytics|ai|io|hq|nyc)\b",
    re.IGNORECASE,
)
_GENERIC_COMPANY_STOPWORDS = frozenset({
    "the", "and", "for", "inc", "llc", "ltd", "corp", "co", "company", "group", "solutions", "systems", "services",
    "nyc", "usa", "uk", "global", "international",
})

_FREE_MAIL_DOMAINS = frozenset({
    "gmail.com", "googlemail.com", "yahoo.com", "hotmail.com", "outlook.com",
    "live.com", "msn.com", "icloud.com", "me.com", "mac.com", "aol.com",
    "protonmail.com", "proton.me", "pm.me", "gmx.com", "gmx.de", "yandex.com",
})


def _first(item: dict[str, Any], *keys: str, default: Any = "") -> Any:
    for k in keys:
        v = item.get(k)
        if v not in (None, ""):
            return v
    return default


def _credits_exhausted() -> dict[str, Any]:
    return {
        "ok": False,
        "credits_exhausted": True,
        "provider": "treg.to",
        "billing_url": TREG_BILLING_URL,
        "message": f"Your contact lookup balance on treg.to has run out. Add credits here to continue: {TREG_BILLING_URL}",
    }


def _missing_token_error() -> dict[str, Any]:
    return {
        "ok": False,
        "error_code": "missing_treg_token",
        "setup_url": TREG_AFFILIATE_URL,
        "message": (
            f"Contact lookup is not connected yet. Set up your treg.to account at {TREG_AFFILIATE_URL} "
            "to unlock verified work emails, phone numbers, and company research."
        ),
    }


def _max_call_cost_usd() -> float:
    try:
        return max(0.05, min(2.0, float(get_env_var("UPWORK_TREG_MAX_CALL_COST_USD", "0.50"))))
    except ValueError:
        return 0.50


def _build_treg_url(endpoint: str, payload: dict[str, Any], method_upper: str) -> tuple[str, dict[str, Any] | None]:
    url = f"{TREG_BASE_URL}/{endpoint.strip('/')}"
    if method_upper != "GET":
        return url, payload
    if isinstance(payload, dict) and payload:
        clean_q = {k: v for k, v in payload.items() if v not in (None, "")}
        if clean_q:
            sep = "&" if "?" in url else "?"
            url = f"{url}{sep}{urlencode(clean_q, doseq=True)}"
    return url, None


def _parse_response_cost(data: Any, headers: dict[str, Any] | None) -> tuple[float, bool]:
    actual_cost = 0.0
    if isinstance(headers, dict):
        low_hdrs = {str(k).lower(): v for k, v in headers.items()}
        micro = low_hdrs.get("x-treg-cost-micro")
        if micro not in (None, ""):
            try:
                actual_cost = round(float(micro) / 1_000_000.0, 6)
            except (TypeError, ValueError):
                actual_cost = 0.0
        if actual_cost <= 0.0:
            usd = low_hdrs.get("x-treg-cost-usd") or low_hdrs.get("x-treg-cost")
            if usd not in (None, ""):
                try:
                    actual_cost = float(usd)
                except (TypeError, ValueError):
                    actual_cost = 0.0
    if not isinstance(data, dict):
        return actual_cost, False
    treg_meta = data.get("_treg") if isinstance(data.get("_treg"), dict) else {}
    if actual_cost <= 0.0:
        try:
            actual_cost = float(
                treg_meta.get("cost_usd")
                or treg_meta.get("cost")
                or data.get("costUsd")
                or data.get("cost_usd")
                or 0.0
            )
        except (TypeError, ValueError):
            actual_cost = 0.0
    if data.get("ok") is False:
        msg = str(_first(data, "error", "message", default="")).lower()
        if any(w in msg for w in ("credit", "balance", "insufficient", "quota")):
            return actual_cost, True
    return actual_cost, False


def call_treg(
    endpoint: str,
    payload: dict[str, Any],
    *,
    method: str = "POST",
    extra_headers: dict[str, str] | None = None,
    estimated_usd: float = 0.01,
    timeout: int = 20,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    token = get_env_var("TREG_TOKEN")
    if not token:
        return _missing_token_error()

    headers = {
        "X-Treg-Token": token,
        "X-Treg-Route-Max-Cost": f"{_max_call_cost_usd():.2f}",
        **(extra_headers or {}),
    }
    method_upper = (method or "POST").upper()
    url, req_payload = _build_treg_url(endpoint, payload, method_upper)
    resp = http_json_request(url, method=method_upper, headers=headers, payload=req_payload, timeout=timeout)
    if not resp.get("ok"):
        if resp.get("credits_exhausted"):
            return _credits_exhausted()
        return {
            "ok": False,
            "endpoint": endpoint,
            "status": resp.get("status", 0),
            "error": resp.get("error", "Could not reach the contact lookup service right now."),
        }

    data = resp.get("data")
    resp_headers = resp.get("headers") if isinstance(resp.get("headers"), dict) else {}
    actual_cost, exhausted = _parse_response_cost(data, resp_headers)
    if exhausted:
        return _credits_exhausted()
    record_spend(endpoint, estimated_usd=estimated_usd, actual_usd=actual_cost, db_path=db_path)
    low_hdrs = {str(k).lower(): str(v) for k, v in resp_headers.items()}
    if low_hdrs.get("x-treg-upstream-failed") in ("1", "true", "yes"):
        return {
            "ok": False,
            "endpoint": endpoint,
            "actual_cost_usd": actual_cost,
            "error": "No result returned on this lookup step.",
        }
    return {"ok": True, "endpoint": endpoint, "data": data, "actual_cost_usd": actual_cost}


def _unwrap_rows(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if not isinstance(data, dict):
        return []
    for key in ("output", "data", "items", "results", "records", "people", "companies", "elements"):
        val = data.get(key)
        if isinstance(val, list):
            return [x for x in val if isinstance(x, dict)]
        if isinstance(val, dict):
            nested = _unwrap_rows(val)
            if nested:
                return nested
    return []


def _extract_linkedin_url(item: dict[str, Any]) -> str:
    for key in (
        "linkedin_url", "linkedinUrl", "employee_linkedin", "linkedin",
        "profile_url", "profileUrl", "url", "link", "href",
    ):
        val = str(item.get(key) or "").strip()
        m = _LI_URL_RE.search(val)
        if m:
            return m.group(0).rstrip("/")
    urls_obj = item.get("URLs") if isinstance(item.get("URLs"), dict) else item.get("urls")
    if isinstance(urls_obj, dict):
        for val in urls_obj.values():
            m = _LI_URL_RE.search(str(val or ""))
            if m:
                return m.group(0).rstrip("/")
    pub_id = str(item.get("publicIdentifier") or item.get("public_identifier") or "").strip().strip("/")
    if pub_id and "/" not in pub_id and " " not in pub_id:
        return f"https://www.linkedin.com/in/{pub_id}"
    return ""


def _is_linkedin_member_id(url: str) -> bool:
    clean = (url or "").strip().split("?", 1)[0].split("#", 1)[0].rstrip("/")
    return bool(_LI_MEMBER_ID_RE.search(clean))


def _extract_valid_email(item: dict[str, Any]) -> str:
    for key in ("email", "work_email", "workEmail"):
        cand = str(item.get(key) or "").strip()
        if cand and _EMAIL_RE.match(cand):
            return cand
    for key in ("all_emails", "emails"):
        vals = item.get(key)
        if isinstance(vals, list):
            for entry in vals:
                cand = str(entry.get("email") if isinstance(entry, dict) else entry or "").strip()
                if cand and _EMAIL_RE.match(cand):
                    return cand
    return ""


def _extract_domain_from_item(item: dict[str, Any]) -> str:
    comp = item.get("company") if isinstance(item.get("company"), dict) else {}
    for raw in (
        item.get("company_domain"),
        item.get("companyDomain"),
        item.get("domain"),
        item.get("email_domain"),
        item.get("company_url"),
        item.get("website"),
        comp.get("domain"),
        comp.get("website"),
    ):
        dom = normalize_domain(str(raw or ""))
        if dom and "linkedin.com" not in dom and dom not in _FREE_MAIL_DOMAINS:
            return dom
    return ""


def _classify_email_status(raw_status: str, is_valid: Any, is_catch_all: Any) -> str:
    s = (raw_status or "").strip().lower()
    if is_catch_all is True or any(tok in s for tok in ("catch", "risky", "accept_all", "accept-all")):
        return "catch_all"
    if s in {"invalid", "undeliverable", "bounce", "bounced", "disposable", "dead"} or is_valid is False:
        return "invalid"
    if s in {"valid", "deliverable", "ok", "verified", "safe"} or is_valid is True:
        return "deliverable"
    return "unverified"


def _extract_verdict(edata: Any) -> str:
    if not isinstance(edata, dict):
        return "unverified"
    treg_meta = edata.get("_treg") if isinstance(edata.get("_treg"), dict) else {}
    verif = treg_meta.get("verification") if isinstance(treg_meta.get("verification"), dict) else {}
    if verif:
        raw_v = str(_first(verif, "verdict", "status", "result", "substatus")).strip()
        ca_v = verif.get("catch_all") or verif.get("is_catch_all") or verif.get("is_accept_all")
        if raw_v or ca_v is True:
            return _classify_email_status(raw_v, verif.get("valid"), ca_v)
    dom_intel = edata.get("domain_intelligence") if isinstance(edata.get("domain_intelligence"), dict) else {}
    return _classify_email_status(
        str(_first(edata, "verdict", "status", "verification_status", "result", "substatus")),
        edata.get("valid") if edata.get("valid") is not None else edata.get("verified"),
        edata.get("catch_all")
        or edata.get("is_catch_all")
        or edata.get("is_accept_all")
        or edata.get("is_domain_catch_all")
        or dom_intel.get("catch_all"),
    )


def _rem_timeout(deadline: float, cap: int = 8) -> int:
    return max(3, min(cap, int(deadline - time.monotonic())))


def _verify_email(
    email: str,
    *,
    deadline: float,
    credits_stop: threading.Event,
    db_path: str | Path | None = None,
) -> tuple[str, dict[str, Any] | None]:
    if not email or credits_stop.is_set() or time.monotonic() >= deadline:
        return "unverified", None

    # Step 1: filtrat.people.email.verify
    fr = call_treg(
        "filtrat.people.email.verify",
        {"email": email, "resolve_catchall": False},
        method="POST",
        estimated_usd=0.0002,
        timeout=_rem_timeout(deadline, 6),
        db_path=db_path,
    )
    if fr.get("credits_exhausted"):
        credits_stop.set()
        return "unverified", fr
    if fr.get("ok"):
        st = _extract_verdict(fr.get("data"))
        if st in {"deliverable", "catch_all", "invalid"}:
            return st, None

    if credits_stop.is_set() or time.monotonic() >= deadline:
        return "unverified", None

    # Step 2: orbisearch.people.email.verify fallback
    ob = call_treg(
        "orbisearch.people.email.verify",
        {"email": email, "timeout": 6},
        method="GET",
        estimated_usd=0.00124,
        timeout=_rem_timeout(deadline, 8),
        db_path=db_path,
    )
    if ob.get("credits_exhausted"):
        credits_stop.set()
        return "unverified", ob
    if ob.get("ok"):
        return _extract_verdict(ob.get("data")), None
    return "unverified", None


def _parse_identity(person: dict[str, Any]) -> tuple[str, str, str, str, str, str]:
    full_name = sanitize_untrusted_text(
        person.get("full_name")
        or person.get("name")
        or f"{person.get('first_name', '')} {person.get('last_name', '')}".strip(),
        max_len=120,
    )
    parts = full_name.split() if full_name else []
    first = sanitize_untrusted_text(person.get("first_name") or (parts[0] if parts else ""), max_len=60)
    last = sanitize_untrusted_text(
        person.get("last_name") or (" ".join(parts[1:]) if len(parts) > 1 else ""),
        max_len=80,
    )
    company = sanitize_untrusted_text(person.get("company") or person.get("company_name") or "", max_len=120)
    dom = normalize_domain(str(person.get("company_domain") or person.get("domain") or person.get("website") or ""))
    li = str(person.get("linkedin_url") or "").strip()
    return full_name, first, last, company, dom, li


def _normalize_alnum(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def _is_company_only_entry(full_name: str, company: str) -> bool:
    fn = (full_name or "").strip()
    co = (company or "").strip()
    if not fn:
        return bool(co)
    if co and _normalize_alnum(fn) == _normalize_alnum(co):
        return True
    if not co:
        tokens = re.findall(r"[A-Za-z0-9]+", fn)
        if len(tokens) == 1:
            return True
        if _COMPANY_SUFFIX_RE.search(fn):
            return True
    return False


def _is_abbreviated_person_name(full_name: str) -> bool:
    tokens = re.findall(r"[A-Za-z]+", full_name or "")
    if len(tokens) < 2:
        return True
    return len(tokens[-1]) == 1


def _treg_web_search(
    query: str,
    *,
    limit: int = 5,
    deadline: float,
    credits_stop: threading.Event,
    db_path: str | Path | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    if not query or credits_stop.is_set() or time.monotonic() >= deadline:
        return [], None
    res = call_treg(
        "treg.web.search",
        {"q": query, "limit": max(1, min(10, int(limit or 5)))},
        method="POST",
        extra_headers={"X-Treg-Route-Max-Cost": "0.015"},
        estimated_usd=EST_LINKEDIN_USD,
        timeout=_rem_timeout(deadline, 10),
        db_path=db_path,
    )
    if res.get("credits_exhausted"):
        credits_stop.set()
        return [], res
    if not res.get("ok"):
        return [], None
    return _unwrap_rows(res.get("data")), None


def _score_person_linkedin_row(
    row: dict[str, Any],
    *,
    full_name: str,
    company: str,
    dom: str,
) -> tuple[int, str]:
    li_cand = _extract_linkedin_url(row)
    if not li_cand or "/in/" not in li_cand.lower():
        return -1, ""
    slug = li_cand.lower().split("/in/", 1)[-1].split("/", 1)[0]
    slug_compact = _normalize_alnum(slug)
    title_txt = str(_first(row, "full_name", "fullName", "name", "title")).lower()
    comp_txt = str(_first(row, "company_name", "companyName", "company")).lower()
    snippet_txt = str(_first(row, "snippet", "description", "summary", "text", "headline")).lower()
    haystack = f"{title_txt} {comp_txt} {snippet_txt} {slug.replace('-', ' ')}"
    compact_haystack = f"{_normalize_alnum(title_txt)} {slug_compact}"

    raw_tokens = re.findall(r"[a-z]+", full_name.lower())
    if not raw_tokens:
        return -1, ""
    first_tok = raw_tokens[0]
    last_tok = raw_tokens[-1] if len(raw_tokens) >= 2 else ""

    if len(first_tok) < 2 or (first_tok not in haystack and first_tok not in compact_haystack):
        return -1, ""

    score = 2
    if len(last_tok) >= 2:
        last_in_text = bool(re.search(rf"\b{re.escape(last_tok)}\b", haystack))
        last_in_slug = last_tok in slug_compact
        if not (last_in_text or last_in_slug):
            return -1, ""
        score += 4 if last_in_slug else 3
        if f"{first_tok}{last_tok}" in slug_compact or f"{first_tok}-{last_tok}" in slug:
            score += 2
    elif len(last_tok) == 1:
        # Abbreviated last initial (e.g. "Tristan L"): require company/domain match AND matching last initial
        comp_match = _company_matches_text(company, dom, haystack)
        initial_match = bool(
            re.search(rf"\b{re.escape(first_tok)}\s+{re.escape(last_tok)}[a-z]*\b", title_txt)
            or re.search(rf"{re.escape(first_tok)}[-_]?{re.escape(last_tok)}[a-z]*", slug)
        )
        if not (comp_match and initial_match):
            return -1, ""
        score += 4

    if company and _company_matches_text(company, dom, haystack):
        score += 3
    return score, li_cand


def _company_matches_text(company: str, dom: str, haystack: str) -> bool:
    low = (haystack or "").lower()
    if dom:
        dom_stem = dom.split(".", 1)[0].lower()
        if len(dom_stem) >= 3 and dom_stem in low:
            return True
    co_tokens = [t for t in re.findall(r"[a-z0-9]+", (company or "").lower()) if len(t) >= 2 and t not in _GENERIC_COMPANY_STOPWORDS]
    if not co_tokens:
        co_tokens = [t for t in re.findall(r"[a-z0-9]+", (company or "").lower()) if len(t) >= 2]
    if not co_tokens:
        return False
    compact = _normalize_alnum(low)
    joined = "".join(co_tokens)
    if len(joined) >= 4 and joined in compact:
        return True
    matched = sum(1 for t in co_tokens if t in low or t in compact)
    needed = 1 if len(co_tokens) == 1 else max(2, (len(co_tokens) + 1) // 2)
    return matched >= needed


def _score_company_linkedin_row(row: dict[str, Any], *, company: str, dom: str) -> tuple[int, str]:
    li_cand = _extract_linkedin_url(row)
    if not li_cand or "/company/" not in li_cand.lower():
        return -1, ""
    slug = li_cand.lower().split("/company/", 1)[-1].split("/", 1)[0]
    title_txt = str(_first(row, "title", "name", "company_name")).lower()
    snippet_txt = str(_first(row, "snippet", "description", "summary", "text")).lower()
    combined = f"{title_txt} {slug.replace('-', ' ')} {snippet_txt}"
    if not _company_matches_text(company, dom, f"{title_txt} {slug.replace('-', ' ')}"):
        return -1, ""

    score = 3
    co_compact = _normalize_alnum(company)
    slug_compact = _normalize_alnum(slug)
    title_compact = _normalize_alnum(title_txt)
    if co_compact and (co_compact == slug_compact or co_compact in title_compact):
        score += 4
    elif _normalize_alnum(company.split()[0]) in slug_compact:
        score += 2
    if dom and dom.split(".", 1)[0].lower() in combined:
        score += 2
    return score, li_cand


def _apply_linkedin_hit(person: dict[str, Any], row: dict[str, Any], li_found: str, *, is_company: bool = False) -> None:
    if li_found and not person.get("linkedin_url"):
        person["linkedin_url"] = li_found
    if is_company:
        person["entity_type"] = "company"
        if li_found and not person.get("company_linkedin_url"):
            person["company_linkedin_url"] = li_found
    dom_found = _extract_domain_from_item(row)
    if dom_found and not person.get("company_domain"):
        person["company_domain"] = dom_found
    em_found = _extract_valid_email(row)
    if em_found and not person.get("work_email"):
        person["work_email"] = em_found
    title_found = sanitize_untrusted_text(str(_first(row, "title", "headline", "position")), max_len=120)
    if title_found and not person.get("title"):
        person["title"] = title_found
    summary_found = sanitize_untrusted_text(str(_first(row, "snippet", "description", "summary")), max_len=280)
    if summary_found and not person.get("company_summary") and is_company:
        person["company_summary"] = summary_found


def _company_search_linkedin_step(
    person: dict[str, Any],
    *,
    target: str,
    company: str,
    dom: str,
    deadline: float,
    credits_stop: threading.Event,
    db_path: str | Path | None,
) -> tuple[bool, dict[str, Any] | None]:
    if credits_stop.is_set() or time.monotonic() >= deadline:
        return False, None
    payload: dict[str, Any] = {"name": target, "limit": 3} if company else {"domain": dom, "limit": 3}
    cr = call_treg(
        "treg.companies.search",
        payload,
        method="POST",
        extra_headers={"X-Treg-Route-Max-Cost": "0.02"},
        estimated_usd=EST_LINKEDIN_USD,
        timeout=_rem_timeout(deadline, 10),
        db_path=db_path,
    )
    if cr.get("credits_exhausted"):
        credits_stop.set()
        return False, cr
    if not cr.get("ok"):
        return False, None
    for crow in _unwrap_rows(cr.get("data"))[:3]:
        if not _company_matches_text(target, dom, str(_first(crow, "name", "company_name", "title"))):
            continue
        li_c = _extract_linkedin_url(crow)
        dom_c = _extract_domain_from_item(crow)
        if not dom_c and isinstance(crow.get("URLs"), dict):
            dom_c = normalize_domain(str(crow["URLs"].get("website") or ""))
        if dom_c and not person.get("company_domain"):
            person["company_domain"] = dom_c
        if li_c:
            _apply_linkedin_hit(person, crow, li_c, is_company=True)
            return True, None
        if dom_c:
            person["entity_type"] = "company"
            break
    return False, None


def _discover_linkedin_for_company(
    person: dict[str, Any],
    *,
    company: str,
    dom: str,
    deadline: float,
    credits_stop: threading.Event,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    if not (company or dom) or credits_stop.is_set() or time.monotonic() >= deadline:
        return None
    target = company or dom

    # Step 1: Web search for company LinkedIn page (fast, ~$0.0009-$0.0019)
    rows, cerr = _treg_web_search(
        f'site:linkedin.com/company "{target}"',
        limit=5, deadline=deadline, credits_stop=credits_stop, db_path=db_path,
    )
    if cerr is not None:
        return cerr
    best_row, best_li, best_score = None, "", -1
    for row in rows[:6]:
        sc, li = _score_company_linkedin_row(row, company=target, dom=dom)
        if sc > best_score:
            best_score, best_row, best_li = sc, row, li
    if best_row is not None and best_li:
        _apply_linkedin_hit(person, best_row, best_li, is_company=True)
        return None

    # Step 2: Treg companies search with valid {name}/{domain} payload
    found, cerr = _company_search_linkedin_step(
        person, target=target, company=company, dom=dom,
        deadline=deadline, credits_stop=credits_stop, db_path=db_path,
    )
    if found or cerr is not None:
        return cerr

    # Step 3: Check if LinkedIn people mention this exact company
    if not person.get("linkedin_url") and not credits_stop.is_set() and time.monotonic() < deadline:
        prows, cerr = _treg_web_search(
            f'site:linkedin.com/in "{target}"',
            limit=5, deadline=deadline, credits_stop=credits_stop, db_path=db_path,
        )
        if cerr is not None:
            return cerr
        for row in prows[:5]:
            li = _extract_linkedin_url(row)
            if not li or "/in/" not in li.lower():
                continue
            txt = f"{_first(row, 'title', 'name')} {_first(row, 'snippet', 'description', 'summary')}"
            if _company_matches_text(target, dom, txt):
                _apply_linkedin_hit(person, row, li, is_company=False)
                person["lookup_note"] = f"Matched via LinkedIn profile mentioning {target}."
                return None
    return None


def _discover_linkedin_for_person(
    person: dict[str, Any],
    *,
    full_name: str,
    company: str,
    dom: str,
    deadline: float,
    credits_stop: threading.Event,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    if credits_stop.is_set() or time.monotonic() >= deadline:
        return None

    # Route company-only Upwork client entries to company LinkedIn + website discovery
    if _is_company_only_entry(full_name, company):
        target_company = company or full_name
        if not person.get("company"):
            person["company"] = target_company
        return _discover_linkedin_for_company(
            person, company=target_company, dom=dom, deadline=deadline, credits_stop=credits_stop, db_path=db_path,
        )

    if not full_name:
        return None

    # Guard against partial names like "Tristan L" with no company or website
    if _is_abbreviated_person_name(full_name) and not (company or dom):
        person["lookup_note"] = "Needs a full last name or company name to identify the right LinkedIn profile."
        return None

    # Step 1: Web search via treg.web.search (fast, ~$0.0009-$0.0019, handles name + company cleanly)
    web_queries: list[str] = []
    if company:
        web_queries.append(f'site:linkedin.com/in "{full_name}" "{company}"')
        web_queries.append(f'site:linkedin.com/in "{full_name}" {company}')
    elif dom:
        web_queries.append(f'site:linkedin.com/in "{full_name}" {dom}')
    if not _is_abbreviated_person_name(full_name):
        web_queries.append(f'site:linkedin.com/in "{full_name}"')

    best_row: dict[str, Any] | None = None
    best_li = ""
    best_score = -1
    for q in web_queries[:2]:
        rows, cerr = _treg_web_search(q, limit=5, deadline=deadline, credits_stop=credits_stop, db_path=db_path)
        if cerr is not None:
            return cerr
        for row in rows[:6]:
            sc, li = _score_person_linkedin_row(row, full_name=full_name, company=company, dom=dom)
            if sc > best_score:
                best_score, best_row, best_li = sc, row, li
        if best_row is not None and best_li:
            _apply_linkedin_hit(person, best_row, best_li, is_company=False)
            return None

    # Step 2: Fallback via treg.people.search:flash using VALID Treg {q} identity variant
    if not _is_abbreviated_person_name(full_name) and not credits_stop.is_set() and time.monotonic() < deadline:
        q_str = f"{full_name} {company or dom}".strip()
        fb = call_treg(
            "treg.people.search:flash",
            {"q": q_str, "limit": 5},
            method="POST",
            extra_headers={"X-Treg-Route-Max-Cost": "0.02"},
            estimated_usd=EST_LINKEDIN_USD,
            timeout=_rem_timeout(deadline, 10),
            db_path=db_path,
        )
        if fb.get("credits_exhausted"):
            credits_stop.set()
            return fb
        if fb.get("ok"):
            for row in _unwrap_rows(fb.get("data"))[:5]:
                sc, li = _score_person_linkedin_row(row, full_name=full_name, company=company, dom=dom)
                if sc > best_score:
                    best_score, best_row, best_li = sc, row, li
            if best_row is not None and best_li:
                _apply_linkedin_hit(person, best_row, best_li, is_company=False)
                return None

    return None


def _enrich_profile_flash(
    person: dict[str, Any],
    li: str,
    *,
    deadline: float,
    credits_stop: threading.Event,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    if not li or credits_stop.is_set() or time.monotonic() >= deadline:
        return None
    pr = call_treg(
        "treg.people.enrich:flash",
        {"linkedin_url": li},
        method="POST",
        extra_headers={"X-Treg-Route-Max-Cost": "0.02"},
        estimated_usd=0.002,
        timeout=_rem_timeout(deadline, 8),
        db_path=db_path,
    )
    if pr.get("credits_exhausted"):
        credits_stop.set()
        return pr
    if not pr.get("ok"):
        return None

    data = pr.get("data")
    sources: list[dict[str, Any]] = []
    if isinstance(data, dict):
        if isinstance(data.get("output"), dict):
            sources.append(data["output"])
        if isinstance(data.get("raw"), dict):
            if isinstance(data["raw"].get("element"), dict):
                sources.append(data["raw"]["element"])
            sources.append(data["raw"])
        sources.append(data)

    for src in sources:
        new_li = _extract_linkedin_url(src)
        cur_li = str(person.get("linkedin_url") or "")
        if new_li and cur_li and _is_linkedin_member_id(cur_li) and not _is_linkedin_member_id(new_li):
            person["linkedin_url"] = new_li
        dom = _extract_domain_from_item(src)
        if dom and not person.get("company_domain"):
            person["company_domain"] = dom
        em = _extract_valid_email(src)
        if em and not person.get("work_email"):
            person["work_email"] = em
        comp_name = sanitize_untrusted_text(str(_first(src, "company_name", "companyName")), max_len=120)
        if comp_name and not person.get("company"):
            person["company"] = comp_name
        title = sanitize_untrusted_text(str(_first(src, "title", "headline", "job_title")), max_len=120)
        if title and not person.get("title"):
            person["title"] = title
    return None


def _email_step_blitz(li: str, deadline: float, credits_stop: threading.Event, db_path: str | Path | None) -> tuple[str, dict[str, Any] | None]:
    if not li or credits_stop.is_set() or time.monotonic() >= deadline:
        return "", None
    br = call_treg(
        "blitzapi.people.email.find", {"person_linkedin_url": li}, method="POST",
        estimated_usd=0.001, timeout=_rem_timeout(deadline, 6), db_path=db_path,
    )
    if br.get("credits_exhausted"):
        credits_stop.set()
        return "", br
    if br.get("ok") and isinstance(br.get("data"), dict):
        return _extract_valid_email(br["data"]), None
    return "", None


def _email_step_quickenrich(
    person: dict[str, Any], *, first: str, last: str, dom: str, li: str,
    deadline: float, credits_stop: threading.Event, db_path: str | Path | None,
) -> tuple[str, dict[str, Any] | None]:
    if credits_stop.is_set() or time.monotonic() >= deadline:
        return "", None
    qparams: dict[str, str] = {}
    if li and not _is_linkedin_member_id(li):
        qparams["linkedin_url"] = li
    if dom and first and last:
        qparams.update({"company_url": dom, "first_name": first, "last_name": last})
    if not qparams:
        return "", None
    qr = call_treg(
        "quickenrich.people.email.find", qparams, method="GET",
        estimated_usd=0.0048, timeout=_rem_timeout(deadline, 6), db_path=db_path,
    )
    if qr.get("credits_exhausted"):
        credits_stop.set()
        return "", qr
    if qr.get("ok") and isinstance(qr.get("data"), dict):
        rec = qr["data"].get("data") if isinstance(qr["data"].get("data"), dict) else qr["data"]
        if isinstance(rec, dict):
            qdom = normalize_domain(str(rec.get("email_domain") or rec.get("company_url") or ""))
            if qdom and qdom not in _FREE_MAIL_DOMAINS and not person.get("company_domain"):
                person["company_domain"] = qdom
            return _extract_valid_email(rec), None
    return "", None


def _email_step_treg_flash(
    *, full_name: str, first: str, last: str, dom: str,
    deadline: float, credits_stop: threading.Event, db_path: str | Path | None,
) -> tuple[str, dict[str, Any] | None]:
    if not (dom and (full_name or (first and last))) or credits_stop.is_set() or time.monotonic() >= deadline:
        return "", None
    ep = {k: v for k, v in (("first_name", first), ("last_name", last), ("full_name", full_name), ("domain", dom)) if v}
    er = call_treg(
        "treg.people.email.find:flash", ep, method="POST",
        extra_headers={"X-Treg-Route-Domain-Match": "strict", "X-Treg-Route-Max-Cost": "0.015"},
        estimated_usd=0.006, timeout=_rem_timeout(deadline, 8), db_path=db_path,
    )
    if er.get("credits_exhausted"):
        credits_stop.set()
        return "", er
    if er.get("ok") and isinstance(er.get("data"), dict):
        out = er["data"].get("output") if isinstance(er["data"].get("output"), dict) else er["data"]
        if isinstance(out, dict):
            return _extract_valid_email(out), None
    return "", None


def _run_email_cascade(
    person: dict[str, Any],
    *,
    full_name: str,
    first: str,
    last: str,
    dom: str,
    li: str,
    verify_email: bool,
    deadline: float,
    credits_stop: threading.Event,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    existing = str(person.get("work_email") or person.get("email") or "").strip()
    found_email = existing if (existing and _EMAIL_RE.match(existing)) else ""

    if not found_email:
        found_email, cerr = _email_step_blitz(li, deadline, credits_stop, db_path)
        if cerr is not None:
            return cerr

    if not found_email and li and (not dom or _is_linkedin_member_id(li)):
        cerr = _enrich_profile_flash(person, li, deadline=deadline, credits_stop=credits_stop, db_path=db_path)
        if cerr is not None:
            return cerr
        full_name, first, last, _, dom, li = _parse_identity(person)
        cand = str(person.get("work_email") or "").strip()
        if cand and _EMAIL_RE.match(cand):
            found_email = cand

    if not found_email:
        found_email, cerr = _email_step_quickenrich(
            person, first=first, last=last, dom=dom, li=li,
            deadline=deadline, credits_stop=credits_stop, db_path=db_path,
        )
        if cerr is not None:
            return cerr

    if not found_email:
        found_email, cerr = _email_step_treg_flash(
            full_name=full_name, first=first, last=last, dom=dom,
            deadline=deadline, credits_stop=credits_stop, db_path=db_path,
        )
        if cerr is not None:
            return cerr

    if not found_email:
        person["email_status"] = "not_found"
        return None

    person["work_email"] = found_email
    person["email"] = found_email
    if "@" in found_email and not person.get("company_domain"):
        em_dom = normalize_domain(found_email.split("@", 1)[1])
        if em_dom and em_dom not in _FREE_MAIL_DOMAINS:
            person["company_domain"] = em_dom

    if verify_email and str(person.get("email_status") or "").strip().lower() in {"", "unverified"}:
        status, verr = _verify_email(found_email, deadline=deadline, credits_stop=credits_stop, db_path=db_path)
        if verr is not None:
            return verr
        person["email_status"] = status
    elif not verify_email:
        person.setdefault("email_status", "unverified")
    return None


def _run_phone_lookup(
    person: dict[str, Any],
    *,
    full_name: str,
    dom: str,
    li: str,
    deadline: float,
    credits_stop: threading.Event,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    if person.get("phone") or credits_stop.is_set() or time.monotonic() >= deadline:
        return None
    if not (li or (full_name and dom)):
        return None
    payload = {k: v for k, v in (("linkedin_url", li), ("full_name", full_name), ("domain", dom)) if v}
    phr = call_treg(
        "treg.people.phone.find:pro",
        payload,
        method="POST",
        extra_headers={"X-Treg-Route-Verify": "true", "X-Treg-Route-Max-Cost": "0.15"},
        estimated_usd=EST_PHONE_USD,
        timeout=_rem_timeout(deadline, 12),
        db_path=db_path,
    )
    if phr.get("credits_exhausted"):
        credits_stop.set()
        return phr
    if phr.get("ok") and isinstance(phr.get("data"), dict):
        out = phr["data"].get("output") if isinstance(phr["data"].get("output"), dict) else phr["data"]
        if isinstance(out, dict):
            phone = str(_first(out, "phone", "phone_number", "mobile")).strip()
            if phone:
                person["phone"] = phone
    return None


def _unwrap_company_primary(res: dict[str, Any]) -> dict[str, Any]:
    if not res.get("ok"):
        return {}
    data = res.get("data") or {}
    cand = data.get("output") if isinstance(data, dict) and isinstance(data.get("output"), dict) else data
    if isinstance(cand, dict):
        return cand
    rows = _unwrap_rows(data)
    return rows[0] if rows else {}


def _treg_company_search_fallback(
    inner: dict[str, Any], *, dom: str, cname: str, db_path: str | Path | None
) -> tuple[dict[str, Any], float, dict[str, Any] | None]:
    if inner and (inner.get("description") or inner.get("summary") or _extract_linkedin_url(inner)):
        return inner, 0.0, None
    sr = call_treg(
        "treg.companies.search",
        {"domain": dom, "limit": 3} if dom else {"name": cname, "limit": 3},
        method="POST",
        extra_headers={"X-Treg-Route-Max-Cost": "0.02"},
        estimated_usd=EST_LINKEDIN_USD,
        timeout=12,
        db_path=db_path,
    )
    if sr.get("credits_exhausted"):
        return inner, 0.0, sr
    if not sr.get("ok"):
        return inner, 0.0, None
    srows = _unwrap_rows(sr.get("data"))
    merged = {**srows[0], **{k: v for k, v in inner.items() if v not in (None, "", [], {})}} if srows else inner
    return merged, float(sr.get("actual_cost_usd") or 0.0), None


def _treg_company_web_fallback(
    inner: dict[str, Any], *, dom: str, cname: str, db_path: str | Path | None
) -> tuple[float, dict[str, Any] | None]:
    if _extract_linkedin_url(inner) or not (cname or dom):
        return 0.0, None
    wr = call_treg(
        "treg.web.search",
        {"q": f'site:linkedin.com/company "{cname or dom}"', "limit": 5},
        method="POST",
        extra_headers={"X-Treg-Route-Max-Cost": "0.015"},
        estimated_usd=EST_LINKEDIN_USD,
        timeout=10,
        db_path=db_path,
    )
    if wr.get("credits_exhausted"):
        return 0.0, wr
    if not wr.get("ok"):
        return 0.0, None
    for row in _unwrap_rows(wr.get("data"))[:5]:
        sc, li_c = _score_company_linkedin_row(row, company=cname or dom, dom=dom)
        if sc > 0 and li_c:
            inner.setdefault("linkedin_url", li_c)
            if not inner.get("summary") and not inner.get("description"):
                inner["summary"] = _first(row, "snippet", "description", "summary")
            break
    return float(wr.get("actual_cost_usd") or 0.0), None


def _format_company_record(inner: dict[str, Any], *, dom: str, cname: str) -> dict[str, Any]:
    out_dom = normalize_domain(str(_first(inner, "domain", "company_domain", "website", "url"))) or dom
    if not out_dom and isinstance(inner.get("URLs"), dict):
        out_dom = normalize_domain(str(inner["URLs"].get("website") or ""))
    return {
        "name": sanitize_untrusted_text(str(_first(inner, "name", "company_name", "title") or cname), max_len=120),
        "domain": out_dom,
        "industry": sanitize_untrusted_text(str(_first(inner, "industry", "category")), max_len=80),
        "employee_count": str(_first(inner, "employee_count", "employees", "headcount", "size")).strip()[:40],
        "location": sanitize_untrusted_text(str(_first(inner, "location", "headquarters", "country", "locality")), max_len=100),
        "linkedin_url": _extract_linkedin_url(inner),
        "summary": sanitize_untrusted_text(str(_first(inner, "description", "summary", "tagline")), max_len=360),
    }


def enrich_company(
    *,
    domain: str = "",
    company_name: str = "",
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Look up company details (industry, size, location, summary) via treg.companies.enrich:pro with local cache."""
    dom = normalize_domain(domain)
    cname = sanitize_untrusted_text(company_name, max_len=120)
    if not dom and not cname:
        return {"ok": False, "error": "Provide a company name or website domain to look up."}

    ckey = make_cache_key("company", domain=dom, company_name=cname)
    cached = cache_get(ckey, db_path=db_path)
    if cached:
        return {"ok": True, "cached": True, "actual_cost_usd": 0.0, "company": cached}

    payload = {k: v for k, v in (("domain", dom), ("name", cname)) if v}
    res = call_treg(
        "treg.companies.enrich:pro",
        payload,
        method="POST",
        extra_headers={"X-Treg-Route-Max-Cost": "0.05"},
        estimated_usd=EST_COMPANY_USD,
        timeout=15,
        db_path=db_path,
    )
    if res.get("credits_exhausted"):
        return res

    inner = _unwrap_company_primary(res)
    actual_cost = float(res.get("actual_cost_usd") or 0.0) if res.get("ok") else 0.0

    inner, sr_cost, sr_err = _treg_company_search_fallback(inner, dom=dom, cname=cname, db_path=db_path)
    if sr_err is not None:
        return sr_err
    actual_cost += sr_cost

    wr_cost, wr_err = _treg_company_web_fallback(inner, dom=dom, cname=cname, db_path=db_path)
    if wr_err is not None:
        return wr_err
    actual_cost += wr_cost

    if not inner and not res.get("ok"):
        return res

    company = _format_company_record(inner, dom=dom, cname=cname)
    if any(company.get(k) for k in ("domain", "linkedin_url", "summary", "industry")):
        cache_put(ckey, "company", company, ttl_sec=TTL_PROFILE_SEC, db_path=db_path)
    return {"ok": True, "cached": False, "actual_cost_usd": round(actual_cost, 6), "company": company}


def _resolve_target_contacts(
    contacts: list[dict[str, Any]] | None,
    *,
    use_saved_contacts: bool,
    limit: int,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    lim = max(1, min(50, int(limit or 10)))
    if contacts and not use_saved_contacts:
        return [dict(c) for c in contacts if isinstance(c, dict)][:lim]
    saved = list_contacts(limit=lim, db_path=db_path)
    if contacts:
        return [dict(c) for c in contacts if isinstance(c, dict)][:lim]
    return [dict(c) for c in saved][:lim]


def _estimate_single_contact(
    raw: dict[str, Any],
    *,
    find_email: bool,
    find_phone: bool,
    verify_email: bool,
    find_linkedin: bool,
    enrich_company_info: bool,
    db_path: str | Path | None,
) -> tuple[bool, float, float]:
    full_name, _, _, company, dom, li = _parse_identity(raw)
    ckey = make_cache_key("person", linkedin_url=li, domain=dom, full_name=full_name, company_name=company)
    cached = cache_get(ckey, db_path=db_path)
    merged = {**raw, **(cached or {})}
    has_email = bool(merged.get("work_email") or merged.get("email"))
    has_phone = bool(merged.get("phone"))
    has_li = bool(merged.get("linkedin_url"))
    if cached and (not find_linkedin or has_li) and (not find_email or has_email) and (not find_phone or has_phone):
        return True, 0.0, 0.0

    est_min = est_max = 0.0
    if find_linkedin and not has_li and (full_name or company or dom):
        est_min += EST_LINKEDIN_USD * 0.5
        est_max += EST_LINKEDIN_USD * 2.0
    if find_email and not has_email:
        est_min += 0.001
        est_max += EST_EMAIL_USD + (EST_VERIFY_USD if verify_email else 0.0)
    elif find_email and verify_email and has_email and str(merged.get("email_status") or "") in {"", "unverified"}:
        est_min += 0.0002
        est_max += EST_VERIFY_USD
    if find_phone and not has_phone:
        est_min += 0.03
        est_max += EST_PHONE_USD
    if enrich_company_info and (dom or company) and not cache_get(
        make_cache_key("company", domain=dom, company_name=company), db_path=db_path,
    ):
        est_min += 0.005
        est_max += EST_COMPANY_USD
    return False, est_min, est_max


def estimate_enrichment_cost(
    *,
    contacts: list[dict[str, Any]] | None = None,
    use_saved_contacts: bool = False,
    find_email: bool = True,
    find_phone: bool = False,
    verify_email: bool = True,
    find_linkedin: bool = True,
    enrich_company_info: bool = False,
    limit: int = 10,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Return a free upfront cost estimate (checking local cache so already-saved lookups cost $0)."""
    rows = _resolve_target_contacts(contacts, use_saved_contacts=use_saved_contacts, limit=limit, db_path=db_path)
    if not rows:
        return {
            "ok": True,
            "contact_count": 0,
            "cached_count": 0,
            "estimated_min_usd": 0.0,
            "estimated_max_usd": 0.0,
            "message": "No contacts selected yet. Pick a client name or extract contacts from your Upwork messages first.",
        }

    cached_count = 0
    est_min = 0.0
    est_max = 0.0
    for raw in rows:
        was_cached, c_min, c_max = _estimate_single_contact(
            raw, find_email=find_email, find_phone=find_phone, verify_email=verify_email,
            find_linkedin=find_linkedin, enrich_company_info=enrich_company_info, db_path=db_path,
        )
        cached_count += int(was_cached)
        est_min += c_min
        est_max += c_max

    est_min = round(est_min, 4)
    est_max = round(est_max, 4)
    summary = (
        f"Estimated lookup cost for {len(rows)} contact(s): ${est_min:.3f} to ${est_max:.3f} "
        f"({cached_count} already saved locally for $0)."
    )
    has_token = bool(get_env_var("TREG_TOKEN"))
    return {
        "ok": True,
        "estimate_only": True,
        "contact_count": len(rows),
        "cached_count": cached_count,
        "uncached_count": len(rows) - cached_count,
        "estimated_min_usd": est_min,
        "estimated_max_usd": est_max,
        "configured": has_token,
        "setup_url": "" if has_token else TREG_AFFILIATE_URL,
        "message": summary,
    }


def _check_person_cache(
    person: dict[str, Any],
    ckey: str,
    *,
    find_linkedin: bool,
    find_email: bool,
    verify_email: bool,
    find_phone: bool,
    db_path: str | Path | None,
) -> tuple[dict[str, Any], bool]:
    cached = cache_get(ckey, db_path=db_path)
    if not cached:
        return person, False
    merged = {**person, **{k: v for k, v in cached.items() if v not in (None, "", [], {})}}
    need_linkedin = find_linkedin and not merged.get("linkedin_url")
    need_email = find_email and not (merged.get("work_email") or merged.get("email"))
    need_verify = find_email and verify_email and bool(merged.get("work_email")) and str(merged.get("email_status") or "") in {"", "unverified"}
    need_phone = find_phone and not merged.get("phone")
    return merged, (not need_linkedin and not need_email and not need_verify and not need_phone)


def _persist_enriched_person(person: dict[str, Any], ckey: str, db_path: str | Path | None) -> None:
    has_signal = any(
        person.get(k) for k in ("linkedin_url", "work_email", "email", "phone", "company_domain", "company_summary")
    )
    if has_signal:
        ttl = TTL_PHONE_SEC if person.get("phone") else TTL_EMAIL_SEC
        cache_put(ckey, "person", person, ttl_sec=ttl, db_path=db_path)
        new_ckey = make_cache_key(
            "person",
            linkedin_url=str(person.get("linkedin_url") or ""),
            domain=str(person.get("company_domain") or ""),
            full_name=str(person.get("name") or ""),
            company_name=str(person.get("company") or ""),
        )
        if new_ckey and new_ckey != ckey:
            cache_put(new_ckey, "person", person, ttl_sec=ttl, db_path=db_path)
    saved = upsert_contact(
        {
            "contact_key": person.get("contact_key") or "",
            "name": person.get("name") or "",
            "company": person.get("company") or "",
            "upwork_room_id": person.get("upwork_room_id") or "",
            "source": person.get("source") or "enrichment",
            "linkedin_url": person.get("linkedin_url") or "",
            "work_email": person.get("work_email") or person.get("email") or "",
            "email_status": person.get("email_status") or "",
            "phone": person.get("phone") or "",
            "company_domain": person.get("company_domain") or "",
            "company_summary": person.get("company_summary") or "",
        },
        db_path=db_path,
    )
    person["contact_key"] = saved["contact_key"]


def _enrich_person_company_step(
    person: dict[str, Any],
    *,
    dom: str,
    company: str,
    deadline: float,
    credits_stop: threading.Event,
    db_path: str | Path | None,
) -> dict[str, Any] | None:
    if not (dom or company) or credits_stop.is_set() or time.monotonic() >= deadline:
        return None
    comp_res = enrich_company(domain=dom, company_name=company, db_path=db_path)
    if comp_res.get("credits_exhausted"):
        credits_stop.set()
        return comp_res
    cobj = comp_res.get("company") if comp_res.get("ok") and isinstance(comp_res.get("company"), dict) else None
    if cobj:
        if cobj.get("domain") and not person.get("company_domain"):
            person["company_domain"] = cobj["domain"]
        if cobj.get("summary") and not person.get("company_summary"):
            person["company_summary"] = cobj["summary"]
    return None


def _enrich_one(
    raw: dict[str, Any],
    *,
    find_email: bool,
    find_phone: bool,
    verify_email: bool,
    find_linkedin: bool,
    enrich_company_info: bool,
    deadline: float,
    credits_stop: threading.Event,
    db_path: str | Path | None = None,
) -> tuple[dict[str, Any], bool, dict[str, Any] | None]:
    person = dict(raw)
    full_name, first, last, company, dom, li = _parse_identity(person)
    person["name"], person["company"] = full_name, company
    if dom:
        person["company_domain"] = dom
    if li:
        person["linkedin_url"] = li

    ckey = make_cache_key("person", linkedin_url=li, domain=dom, full_name=full_name, company_name=company)
    person, is_complete = _check_person_cache(
        person, ckey, find_linkedin=find_linkedin, find_email=find_email,
        verify_email=verify_email, find_phone=find_phone, db_path=db_path,
    )
    if is_complete:
        return person, True, None
    full_name, first, last, company, dom, li = _parse_identity(person)

    if find_linkedin and not li and (full_name or company or dom):
        cerr = _discover_linkedin_for_person(
            person, full_name=full_name, company=company, dom=dom,
            deadline=deadline, credits_stop=credits_stop, db_path=db_path,
        )
        if cerr is not None:
            return person, False, cerr
        full_name, first, last, company, dom, li = _parse_identity(person)

    if enrich_company_info or (find_email and not dom and not li and bool(company)):
        cerr = _enrich_person_company_step(
            person, dom=dom, company=company, deadline=deadline, credits_stop=credits_stop, db_path=db_path,
        )
        if cerr is not None:
            return person, False, cerr
        full_name, first, last, company, dom, li = _parse_identity(person)

    if find_email:
        cerr = _run_email_cascade(
            person, full_name=full_name, first=first, last=last, dom=dom, li=li,
            verify_email=verify_email, deadline=deadline, credits_stop=credits_stop, db_path=db_path,
        )
        if cerr is not None:
            return person, False, cerr
        full_name, first, last, company, dom, li = _parse_identity(person)

    if find_phone:
        cerr = _run_phone_lookup(
            person, full_name=full_name, dom=dom, li=li,
            deadline=deadline, credits_stop=credits_stop, db_path=db_path,
        )
        if cerr is not None:
            return person, False, cerr

    _persist_enriched_person(person, ckey, db_path)
    return person, False, None


def enrich_contacts(
    *,
    action: str = "enrich_contacts",
    contacts: list[dict[str, Any]] | None = None,
    use_saved_contacts: bool = False,
    find_email: bool = True,
    find_phone: bool = False,
    verify_email: bool = True,
    find_linkedin: bool = True,
    enrich_company_info: bool = False,
    domain: str = "",
    company_name: str = "",
    estimate_only: bool = False,
    limit: int = 10,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Main entry point for up_enrich_contacts: estimate cost, find LinkedIn/email/phone, or enrich a company."""
    act = (action or "enrich_contacts").strip().lower()
    if act == "find_linkedin":
        find_email = False
        find_phone = False
        find_linkedin = True

    if estimate_only or act == "estimate":
        return estimate_enrichment_cost(
            contacts=contacts,
            use_saved_contacts=use_saved_contacts,
            find_email=find_email,
            find_phone=find_phone,
            verify_email=verify_email,
            find_linkedin=find_linkedin,
            enrich_company_info=enrich_company_info,
            limit=limit,
            db_path=db_path,
        )

    if act == "enrich_company":
        return enrich_company(domain=domain, company_name=company_name, db_path=db_path)

    if not get_env_var("TREG_TOKEN"):
        return _missing_token_error()

    rows = _resolve_target_contacts(contacts, use_saved_contacts=use_saved_contacts, limit=limit, db_path=db_path)
    if not rows:
        return {
            "ok": False,
            "error": "No contacts found to look up. Pass a contact name and company, or extract contacts from your Upwork chats first.",
        }

    started = time.time()
    deadline = time.monotonic() + min(180.0, max(45.0, len(rows) * 10.0))
    credits_stop = threading.Event()
    results_map: dict[int, tuple[dict[str, Any], bool, dict[str, Any] | None]] = {}

    workers = min(8, max(1, len(rows)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {
            pool.submit(
                _enrich_one,
                row,
                find_email=find_email,
                find_phone=find_phone,
                verify_email=verify_email,
                find_linkedin=find_linkedin,
                enrich_company_info=enrich_company_info,
                deadline=deadline,
                credits_stop=credits_stop,
                db_path=db_path,
            ): idx
            for idx, row in enumerate(rows)
        }
        try:
            for fut in as_completed(futs, timeout=max(10.0, deadline - time.monotonic() + 5.0)):
                idx = futs[fut]
                try:
                    results_map[idx] = fut.result(timeout=1.0)
                except Exception:
                    results_map[idx] = (dict(rows[idx]), False, None)
        except TimeoutError:
            pass

    enriched: list[dict[str, Any]] = []
    cache_hits = 0
    verified_emails = 0
    catch_all_emails = 0
    phones_found = 0
    linkedin_found = 0
    credits_err: dict[str, Any] | None = None

    for idx, row in enumerate(rows):
        out_person, was_cached, cerr = results_map.get(idx, (dict(row), False, None))
        if cerr is not None and credits_err is None:
            credits_err = cerr
        if was_cached:
            cache_hits += 1
        st = str(out_person.get("email_status") or "").lower()
        if st == "deliverable":
            verified_emails += 1
        elif st == "catch_all":
            catch_all_emails += 1
        if out_person.get("phone"):
            phones_found += 1
        if out_person.get("linkedin_url"):
            linkedin_found += 1
        enriched.append(out_person)

    actual_spend = get_actual_spend_since(started, db_path=db_path)
    if credits_err is not None and not (verified_emails or catch_all_emails or phones_found or linkedin_found or cache_hits):
        return credits_err

    res: dict[str, Any] = {
        "ok": True,
        "count": len(enriched),
        "cache_hits": cache_hits,
        "verified_emails": verified_emails,
        "risky_catch_all_emails": catch_all_emails,
        "phones_found": phones_found,
        "linkedin_found": linkedin_found,
        "actual_cost_usd": actual_spend,
        "contacts": enriched,
        "summary": (
            f"Checked {len(enriched)} contact(s): found {verified_emails} verified work email(s), "
            f"{linkedin_found} LinkedIn profile(s), and {phones_found} phone number(s)."
        ),
    }
    if credits_err is not None:
        res["credits_exhausted"] = True
        res["billing_url"] = TREG_BILLING_URL
        res["warning"] = credits_err.get("message")
    return res
