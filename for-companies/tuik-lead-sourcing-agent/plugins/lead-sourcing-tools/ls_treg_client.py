"""Hardened treg.to client for B2B lead sourcing, company discovery, signals, and contact enrichment."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import logging
import re
import threading
import time
from typing import Any
from urllib.parse import urlencode

logger = logging.getLogger(__name__)

from ls_http_utils import get_env_var, http_json_request, normalize_domain, sanitize_untrusted_text
from ls_intent_engine import (
    build_queries_from_icp_clusters,
    build_social_search_scope_with_llm,
    compile_social_queries,
    deterministic_prefilter_leads,
    infer_country_from_linkedin_url,
    match_geo_against_icp,
    score_social_leads_with_llm,
)
from ls_store import (
    TTL_EMAIL_SEC,
    TTL_PHONE_SEC,
    TTL_PROFILE_SEC,
    cache_get,
    cache_put,
    check_budget_allows,
    filter_unseen_leads,
    get_active_list_for_chat,
    get_actual_spend_since,
    list_icps,
    make_identity_key,
    mark_leads_seen,
    merge_lead_rows,
    normalize_campaign_key,
    normalize_headcount_bands,
    normalize_titles,
    record_spend,
    save_active_list,
)

TTL_SEARCH_CACHE_SEC = 24 * 3600

# LinkedIn numeric industryIds for harvestapi.linkedin.leads.search
_LINKEDIN_INDUSTRY_IDS: dict[str, str] = {
    "real estate": "44",
    "real estate agency": "44",
    "residential real estate": "44",
    "property management": "44",
    "real estate investment": "44",
    "relocation": "44",
    "relocation services": "44",
    "proptech": "44",
    "commercial real estate": "128",
    "construction": "48",
    "architecture": "50",
    "architecture & planning": "50",
    "software": "4",
    "software development": "4",
    "saas": "4",
    "computer software": "4",
    "information technology": "96",
    "it services": "96",
    "internet": "6",
    "marketing": "80",
    "marketing and advertising": "80",
    "advertising": "80",
    "financial services": "43",
    "fintech": "43",
    "banking": "41",
    "insurance": "42",
    "legal": "10",
    "legal services": "10",
    "law practice": "9",
    "accounting": "47",
    "management consulting": "11",
    "consulting": "11",
    "staffing": "104",
    "recruiting": "104",
    "staffing and recruiting": "104",
    "healthcare": "14",
    "hospitals and health care": "14",
    "hospital & health care": "14",
    "medical practice": "13",
    "mental health care": "139",
    "mental health": "139",
    "biotechnology": "12",
    "biotech": "12",
    "pharmaceuticals": "15",
    "medical devices": "17",
    "health, wellness and fitness": "124",
    "wellness": "124",
    "nonprofit": "100",
    "non-profit": "100",
    "nonprofit organization management": "100",
    "non-profit organizations": "100",
    "nonprofit organizations": "100",
    "charity": "100",
    "charitable": "100",
    "individual & family services": "88",
    "individual and family services": "88",
    "human services": "88",
    "social services": "88",
    "disability services": "88",
    "civic & social organization": "90",
    "civic and social organization": "90",
    "community services": "90",
    "hospitality": "31",
    "food & beverages": "34",
    "restaurants": "32",
    "retail": "27",
    "e-commerce": "27",
    "ecommerce": "27",
    "logistics": "116",
    "logistics and supply chain": "116",
    "manufacturing": "112",
    "automotive": "53",
    "renewable energy": "144",
    "oil & energy": "57",
    "energy": "57",
    "education": "69",
    "education management": "69",
    "higher education": "68",
    "primary/secondary education": "67",
    "e-learning": "132",
    "telecommunications": "8",
    "media": "126",
    "design": "99",
    "graphic design": "140",
    "public relations": "98",
    "events services": "110",
    "venture capital": "106",
    "private equity": "106",
    "investment management": "46",
}

TREG_BASE_URL = "https://treg.to/call"
TREG_BILLING_URL = "https://treg.to/dashboard/billing"

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_LI_URL_RE = re.compile(r"https?://(?:[a-z]+\.)?linkedin\.com/(?:in|company)/[^\s\"'<>?#]+", re.IGNORECASE)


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
        "message": f"Data credits on treg.to are exhausted. Top up at {TREG_BILLING_URL}",
    }


def _max_call_cost_usd() -> float:
    try:
        return max(0.05, min(5.0, float(get_env_var("LEAD_SOURCING_MAX_CALL_COST_USD", "1.00"))))
    except ValueError:
        return 1.00


def _build_treg_url_and_payload(
    endpoint: str,
    payload: dict[str, Any],
    method_upper: str,
) -> tuple[str, dict[str, Any] | None]:
    url = f"{TREG_BASE_URL}/{endpoint.strip('/')}"
    if method_upper != "GET":
        return url, payload
    if isinstance(payload, dict) and payload:
        clean_q = {k: v for k, v in payload.items() if v not in (None, "")}
        if clean_q:
            sep = "&" if "?" in url else "?"
            url = f"{url}{sep}{urlencode(clean_q, doseq=True)}"
    return url, None


def _parse_treg_response_cost(data: Any, headers: dict[str, Any] | None = None) -> tuple[float, bool]:
    actual_cost = 0.0
    if isinstance(headers, dict):
        lower_hdrs = {str(k).lower(): v for k, v in headers.items()}
        micro_raw = lower_hdrs.get("x-treg-cost-micro")
        if micro_raw not in (None, ""):
            try:
                actual_cost = round(float(micro_raw) / 1_000_000.0, 6)
            except (TypeError, ValueError):
                actual_cost = 0.0
        if actual_cost <= 0.0:
            usd_raw = lower_hdrs.get("x-treg-cost-usd") or lower_hdrs.get("x-treg-cost")
            if usd_raw not in (None, ""):
                try:
                    actual_cost = float(usd_raw)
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
        msg = str(_first(data, "error", "message", default="Upstream error")).lower()
        if any(w in msg for w in ("credit", "balance", "insufficient", "quota")):
            return actual_cost, True
    return actual_cost, False


def call_treg(
    endpoint: str,
    payload: dict[str, Any],
    *,
    method: str = "POST",
    extra_headers: dict[str, str] | None = None,
    estimated_usd: float = 0.03,
    timeout: int = 30,
    thread_key: str = "",
) -> dict[str, Any]:
    token = get_env_var("TREG_TOKEN")
    if not token:
        return {
            "ok": False,
            "error_code": "missing_treg_token",
            "setup_url": "https://go.treg.to/marco",
            "message": "Data sourcing isn't configured yet. Set up treg.to at https://go.treg.to/marco to enable B2B sourcing and contact verification.",
        }

    ok_budget, budget_err = check_budget_allows(estimated_usd)
    if not ok_budget:
        return {"ok": False, "error_code": "daily_cap_reached", "message": budget_err}

    headers = {
        "X-Treg-Token": token,
        "X-Treg-Route-Max-Cost": f"{_max_call_cost_usd():.2f}",
        **(extra_headers or {}),
    }
    method_upper = (method or "POST").upper()
    url, req_payload = _build_treg_url_and_payload(endpoint, payload, method_upper)
    resp = http_json_request(url, method=method_upper, headers=headers, payload=req_payload, timeout=timeout)
    if not resp.get("ok"):
        if resp.get("credits_exhausted"):
            return _credits_exhausted()
        return {
            "ok": False,
            "endpoint": endpoint,
            "status": resp.get("status", 0),
            "error": resp.get("error", "Upstream request failed"),
        }

    data = resp.get("data")
    resp_headers = resp.get("headers") if isinstance(resp.get("headers"), dict) else {}
    actual_cost, exhausted = _parse_treg_response_cost(data, resp_headers)
    if exhausted:
        return _credits_exhausted()
    record_spend(endpoint, estimated_usd=estimated_usd, actual_usd=actual_cost, thread_key=thread_key)
    lower_hdrs = {str(k).lower(): str(v) for k, v in resp_headers.items()}
    if lower_hdrs.get("x-treg-upstream-failed") in ("1", "true", "yes"):
        return {
            "ok": False,
            "endpoint": endpoint,
            "status": resp.get("status", 200),
            "actual_cost_usd": actual_cost,
            "error": "Upstream data provider reported a failure on this lookup.",
        }
    return {"ok": True, "endpoint": endpoint, "data": data, "actual_cost_usd": actual_cost}


_ROW_LIST_KEYS = ("items", "posts", "results", "records", "people", "companies", "jobs", "elements", "tweets")


def _extract_dict_rows(container: dict[str, Any], keys: tuple[str, ...] = _ROW_LIST_KEYS) -> list[dict[str, Any]] | None:
    for key in keys:
        val = container.get(key)
        if isinstance(val, list):
            return [x for x in val if isinstance(x, dict)]
    return None


def _unwrap_rows(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if not isinstance(data, dict):
        return []
    out = data.get("output")
    if isinstance(out, list):
        return [x for x in out if isinstance(x, dict)]
    if isinstance(out, dict):
        nested = out.get("data")
        if isinstance(nested, list):
            return [x for x in nested if isinstance(x, dict)]
        if isinstance(nested, dict):
            found = _extract_dict_rows(nested)
            if found is not None:
                return found
        found = _extract_dict_rows(out)
        if found is not None:
            return found
    found = _extract_dict_rows(data, ("data", *_ROW_LIST_KEYS))
    if found is not None:
        return found
    for key in ("data", *_ROW_LIST_KEYS):
        val = data.get(key)
        if isinstance(val, dict):
            nested_found = _extract_dict_rows(val)
            if nested_found is not None:
                return nested_found
    return []


def _extract_linkedin_url(item: dict[str, Any]) -> str:
    for key in ("linkedin_url", "linkedinUrl", "employee_linkedin", "linkedin", "profile_url", "profileUrl", "url"):
        val = str(item.get(key) or "").strip()
        m = _LI_URL_RE.search(val)
        if m:
            return m.group(0).rstrip("/")
    pub_id = str(item.get("publicIdentifier") or item.get("public_identifier") or "").strip().strip("/")
    if pub_id and "/" not in pub_id and " " not in pub_id:
        return f"https://www.linkedin.com/in/{pub_id}"
    return ""


_FREE_MAIL_DOMAINS = frozenset({
    "gmail.com", "googlemail.com", "yahoo.com", "hotmail.com", "outlook.com",
    "live.com", "msn.com", "icloud.com", "me.com", "mac.com", "aol.com",
    "protonmail.com", "proton.me", "pm.me", "gmx.com", "gmx.de", "yandex.com",
})


def _extract_company_domain_from_item(item: dict[str, Any], comp_obj: dict[str, Any]) -> str:
    candidates: list[Any] = [
        _first(item, "company_domain", "companyDomain", "domain", "email_domain", "company_url", "website"),
        _first(comp_obj, "domain", "website"),
    ]
    websites = item.get("websites")
    if isinstance(websites, list):
        candidates.extend(websites[:4])
    for raw in candidates:
        if isinstance(raw, dict):
            raw = raw.get("url") or raw.get("domain") or ""
        dom = normalize_domain(str(raw or ""))
        if dom and "linkedin.com" not in dom and dom not in _FREE_MAIL_DOMAINS:
            return dom
    return ""


def _extract_location_text(item: dict[str, Any]) -> str:
    raw = _first(item, "location", "country", "city")
    if isinstance(raw, dict):
        parsed = raw.get("parsed") if isinstance(raw.get("parsed"), dict) else {}
        return str(
            raw.get("linkedinText") or raw.get("text") or parsed.get("text")
            or ", ".join(str(x) for x in (parsed.get("city"), parsed.get("state"), parsed.get("country")) if x)
            or ""
        ).strip()
    return str(raw or "").strip()


def _extract_valid_email(item: dict[str, Any]) -> str:
    email = str(_first(item, "email", "work_email", "workEmail")).strip()
    if email and _EMAIL_RE.match(email):
        return email
    if isinstance(item.get("emails"), list):
        for em_cand in item["emails"]:
            em_s = str(em_cand.get("email") if isinstance(em_cand, dict) else em_cand or "").strip()
            if em_s and _EMAIL_RE.match(em_s):
                return em_s
    return ""


def _extract_person_names(item: dict[str, Any]) -> tuple[str, str, str]:
    first = str(_first(item, "first_name", "firstName")).strip()
    last = str(_first(item, "last_name", "lastName")).strip()
    full_name = str(_first(item, "full_name", "fullName", "name")).strip() or f"{first} {last}".strip()
    parts = full_name.split() if full_name else []
    if not first and parts:
        first = parts[0]
    if not last and len(parts) > 1:
        last = " ".join(parts[1:])
    return full_name, first, last


def _find_exa_entity_props(item: dict[str, Any], entity_type: str) -> dict[str, Any] | None:
    entities = item.get("entities")
    if not isinstance(entities, list):
        return None
    for ent in entities:
        if isinstance(ent, dict) and ent.get("type") == entity_type and isinstance(ent.get("properties"), dict):
            return ent["properties"]
    return None


def _unwrap_exa_person_item(item: dict[str, Any]) -> dict[str, Any]:
    props = _find_exa_entity_props(item, "person")
    if not props:
        return item
    work = props.get("workHistory")
    job0 = work[0] if isinstance(work, list) and work and isinstance(work[0], dict) else {}
    comp0 = job0.get("company") if isinstance(job0.get("company"), dict) else {}
    return {
        "full_name": props.get("name") or item.get("title") or "",
        "first_name": props.get("firstName") or "",
        "last_name": props.get("lastName") or "",
        "title": job0.get("title") or props.get("title") or "",
        "company_name": comp0.get("name") or "",
        "company_domain": comp0.get("domain") or comp0.get("website") or "",
        "location": props.get("location") or job0.get("location") or "",
        "linkedin_url": item.get("url") or "",
        "summary": props.get("summary") or props.get("bio") or "",
    }


def _format_exa_funding(fin: dict[str, Any]) -> str:
    latest = fin.get("fundingLatestRound") if isinstance(fin.get("fundingLatestRound"), dict) else {}
    funding_parts: list[str] = []
    if latest.get("name"):
        funding_parts.append(str(latest["name"]).replace("_", " ").title())
    if fin.get("fundingTotal"):
        try:
            funding_parts.append(f"${int(fin['fundingTotal']):,}")
        except (TypeError, ValueError):
            funding_parts.append(str(fin["fundingTotal"]))
    return " · ".join(funding_parts)


def _unwrap_exa_company_item(item: dict[str, Any]) -> dict[str, Any]:
    props = _find_exa_entity_props(item, "company")
    if not props:
        return item
    wf = props.get("workforce") if isinstance(props.get("workforce"), dict) else {}
    hq = props.get("headquarters") if isinstance(props.get("headquarters"), dict) else {}
    fin = props.get("financials") if isinstance(props.get("financials"), dict) else {}
    loc_parts = [str(hq.get(k) or "").strip() for k in ("city", "country") if hq.get(k)]
    return {
        "name": props.get("name") or item.get("title") or "",
        "url": item.get("url") or props.get("website") or "",
        "industry": props.get("industry") or props.get("category") or "",
        "employee_count": wf.get("total") or props.get("employees") or "",
        "location": ", ".join(loc_parts),
        "funding": _format_exa_funding(fin),
        "description": props.get("description") or item.get("summary") or "",
        "linkedin_url": props.get("linkedinUrl") or props.get("linkedin_url") or "",
    }


def _normalize_person(item: dict[str, Any]) -> dict[str, Any]:
    item = _unwrap_exa_person_item(item)
    full_name, first, last = _extract_person_names(item)
    comp_obj = item.get("company") if isinstance(item.get("company"), dict) else {}
    cur_pos = item.get("currentPositions") or item.get("currentPosition") or []
    pos0 = cur_pos[0] if isinstance(cur_pos, list) and cur_pos and isinstance(cur_pos[0], dict) else {}

    company_name = str(
        _first(item, "company_name", "companyName", "organization_name")
        or _first(comp_obj, "name", "companyName")
        or _first(pos0, "companyName", "company")
    ).strip()
    company_domain = _extract_company_domain_from_item(item, comp_obj)
    title = str(_first(item, "title", "job_title", "headline", "position") or _first(pos0, "title", "position")).strip()
    location = _extract_location_text(item)
    email = _extract_valid_email(item)
    phone = str(_first(item, "phone", "phone_number", "mobile_phone")).strip()

    return {
        "full_name": sanitize_untrusted_text(full_name, 100),
        "first_name": sanitize_untrusted_text(first, 50),
        "last_name": sanitize_untrusted_text(last, 60),
        "title": sanitize_untrusted_text(title, 120),
        "company_name": sanitize_untrusted_text(company_name, 100),
        "company_domain": company_domain,
        "location": sanitize_untrusted_text(location, 100),
        "linkedin_url": _extract_linkedin_url(item),
        "email": email,
        "email_status": str(_first(item, "email_status", "verification_status", default=("unverified" if email else ""))),
        "phone": phone,
        "summary": sanitize_untrusted_text(str(_first(item, "summary", "about", "bio")), 240),
    }


def _normalize_company(item: dict[str, Any]) -> dict[str, Any]:
    item = _unwrap_exa_company_item(item)
    domain = normalize_domain(str(_first(item, "domain", "company_domain", "website", "url")))
    return {
        "name": sanitize_untrusted_text(str(_first(item, "name", "company_name", "title")), 100),
        "domain": domain,
        "industry": sanitize_untrusted_text(str(_first(item, "industry", "category")), 80),
        "headcount": str(_first(item, "employee_count", "employees", "headcount", "size", "staffCount")),
        "location": sanitize_untrusted_text(str(_first(item, "location", "headquarters", "country")), 100),
        "funding": sanitize_untrusted_text(str(_first(item, "total_funding", "funding", "funding_stage")), 80),
        "linkedin_url": _extract_linkedin_url(item),
        "description": sanitize_untrusted_text(str(_first(item, "description", "short_description", "overview")), 280),
    }


_HARVEST_HEADCOUNT_CODES: dict[str, str] = {
    "self-employed": "A", "1": "A", "a": "A",
    "1-10": "B", "2-10": "B", "b": "B",
    "11-50": "C", "c": "C",
    "51-200": "D", "d": "D",
    "201-500": "E", "e": "E",
    "501-1000": "F", "f": "F",
    "1001-5000": "G", "g": "G",
    "5001-10000": "H", "h": "H",
    "10001+": "I", "10000+": "I", "i": "I",
}
_NON_GEO_LOCATIONS = frozenset({"remote", "worldwide", "anywhere", "global", "hybrid", "onsite", "on-site"})


def _clean_geo_locations(locations: list[str] | None) -> list[str]:
    return [loc.strip() for loc in (locations or []) if loc and loc.strip().lower() not in _NON_GEO_LOCATIONS]


def _map_harvest_headcount(bands: list[str]) -> list[str]:
    codes: list[str] = []
    for b in bands:
        code = _HARVEST_HEADCOUNT_CODES.get(str(b or "").strip().lower())
        if code and code not in codes:
            codes.append(code)
    return codes


def _csv_join_nonempty(items: list[str] | None, *, limit: int = 12, digits_only: bool = False) -> str:
    cleaned = [
        str(x).strip()
        for x in (items or [])
        if str(x).strip() and (not digits_only or str(x).strip().isdigit())
    ]
    return ",".join(cleaned[:limit])


def _format_harvest_search_query(keywords: str, dom: str, company_name: str, *, has_titles: bool) -> str:
    kw_clean = " ".join(p for p in (keywords, dom or company_name) if p).strip()
    if not kw_clean:
        return ""
    kw_tokens = [k.strip() for k in re.split(r"[,;/]+", kw_clean) if k.strip()]
    return " ".join(kw_tokens[:2])[:80] if has_titles and len(kw_tokens) > 2 else kw_clean[:100]


_LLM_INDUSTRY_ID_CACHE: dict[str, list[str]] = {}


def _resolve_industry_ids_with_llm(unknown_terms: list[str]) -> list[str]:
    """Use fast Pydantic structured output to map unseen industry labels to official LinkedIn industry IDs."""
    cleaned = [t.strip() for t in unknown_terms if t and t.strip()][:6]
    if not cleaned:
        return []
    cache_key = "|".join(sorted(t.lower() for t in cleaned))
    if cache_key in _LLM_INDUSTRY_ID_CACHE:
        return list(_LLM_INDUSTRY_ID_CACHE[cache_key])
    api_key = get_env_var("OPENROUTER_API_KEY")
    if not api_key:
        return []
    try:
        from openai import OpenAI
        from pydantic import BaseModel, Field

        class _IndustryIdMap(BaseModel):
            industry_ids: list[str] = Field(
                default_factory=list,
                description="Official LinkedIn numeric industry IDs as digit strings (e.g. '100', '88', '4', '14'). Empty if unsure.",
            )

        client = OpenAI(api_key=api_key, base_url="https://openrouter.ai/api/v1", timeout=8.0, max_retries=0)
        comp = client.beta.chat.completions.parse(
            model=get_env_var("LEAD_SOURCING_SCORER_MODEL", "deepseek/deepseek-v4.1-flash-1214"),
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Map each requested B2B industry or vertical name to the closest official LinkedIn V1 numeric industry ID(s). "
                        "Return ONLY verified numeric IDs as strings (e.g. '4' Software, '14' Hospitals & Health Care, "
                        "'100' Non-profit Organization Management, '88' Individual & Family Services, '90' Civic & Social Organization, "
                        "'43' Financial Services, '44' Real Estate, '116' Logistics & Supply Chain). Leave empty if genuinely unknown."
                    ),
                },
                {"role": "user", "content": f"Industries: {', '.join(cleaned)}"},
            ],
            response_format=_IndustryIdMap,
            temperature=0.0,
        )
        parsed = comp.choices[0].message.parsed if comp and comp.choices else None
        ids = [str(x).strip() for x in (parsed.industry_ids if parsed else []) if str(x).strip().isdigit()][:8]
        _LLM_INDUSTRY_ID_CACHE[cache_key] = ids
        return list(ids)
    except Exception:
        return []


def _resolve_harvest_industry_ids(items: list[str] | None, *, limit: int = 12) -> list[str]:
    out: list[str] = []
    unmatched: list[str] = []
    for raw in items or []:
        s = str(raw or "").strip()
        if not s:
            continue
        if s.isdigit():
            if s not in out:
                out.append(s)
            continue
        low = s.lower()
        mapped = _LINKEDIN_INDUSTRY_IDS.get(low)
        if not mapped:
            for k, vid in _LINKEDIN_INDUSTRY_IDS.items():
                if k in low:
                    mapped = vid
                    break
        if mapped and mapped not in out:
            out.append(mapped)
        elif not mapped:
            unmatched.append(s)
        if len(out) >= limit:
            break
    if unmatched and len(out) < limit:
        for lid in _resolve_industry_ids_with_llm(unmatched):
            if lid not in out:
                out.append(lid)
            if len(out) >= limit:
                break
    return out


def _build_harvest_people_payload(
    lim: int,
    norm_titles: list[str],
    exclude_titles: list[str] | None,
    locations: list[str] | None,
    norm_hc: list[str],
    industries: list[str] | None,
    exclude_industries: list[str] | None,
    keywords: str,
    dom: str,
    company_name: str,
    posted_on_linkedin: bool,
    recently_changed_jobs: bool,
    page: int = 1,
) -> dict[str, Any]:
    """Strict GET query parameters for harvestapi.linkedin.leads.search (comma-separated strings, no limit/industries)."""
    _ = lim
    optional_pairs = (
        ("currentJobTitles", _csv_join_nonempty(norm_titles)),
        ("excludeCurrentJobTitles", _csv_join_nonempty(exclude_titles)),
        ("locations", ",".join(_clean_geo_locations(locations)[:12])),
        ("companyHeadcount", ",".join(_map_harvest_headcount(norm_hc))),
        ("industryIds", ",".join(_resolve_harvest_industry_ids(industries))),
        ("excludeIndustryIds", ",".join(_resolve_harvest_industry_ids(exclude_industries))),
        ("search", _format_harvest_search_query(keywords, dom, company_name, has_titles=bool(norm_titles))),
        ("postedOnLinkedin", "true" if posted_on_linkedin else ""),
        ("recentlyChangedJobs", "true" if recently_changed_jobs else ""),
    )
    params: dict[str, Any] = {"page": max(1, min(100, int(page or 1)))}
    for k, v in optional_pairs:
        if v:
            params[k] = v
    return params


def _build_treg_people_payload(
    lim: int,
    full_name: str,
    norm_titles: list[str],
    dom: str,
    locations: list[str] | None,
    keywords: str,
    company_name: str,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"limit": lim}
    if full_name:
        payload["full_name"] = full_name
    if norm_titles:
        payload["title"] = norm_titles[0] if len(norm_titles) == 1 else norm_titles[:8]
    if dom:
        payload["company_domain"] = dom
    geos = _clean_geo_locations(locations)
    if geos:
        payload["location"] = geos[0] if len(geos) == 1 else ", ".join(geos[:5])
    kw_list = [k.strip() for k in re.split(r"[,;]+", keywords or "") if k.strip()][:8]
    if kw_list:
        payload["keywords"] = kw_list
    q_parts = [p for p in (keywords, company_name) if p]
    if q_parts:
        payload["q"] = " ".join(q_parts)[:240]
    return payload


def _harvest_row_dedupe_key(row: dict[str, Any]) -> str:
    li = _extract_linkedin_url(row).lower()
    if li:
        return f"li:{li}"
    pid = str(_first(row, "publicIdentifier", "id", "urn", "fullName", "full_name", "name")).strip().lower()
    return f"id:{pid}" if pid else ""


def _append_unique_harvest_rows(
    rows: list[dict[str, Any]],
    all_rows: list[dict[str, Any]],
    seen_keys: set[str],
) -> int:
    added = 0
    for r in rows:
        k = _harvest_row_dedupe_key(r)
        if k and k in seen_keys:
            continue
        if k:
            seen_keys.add(k)
        all_rows.append(r)
        added += 1
    return added


def _fetch_harvest_people_first_page(
    source_ep: str,
    active_payload: dict[str, Any],
    *,
    thread_key: str,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], float, float, bool]:
    t0 = time.monotonic()
    res = call_treg(source_ep, active_payload, method="GET", estimated_usd=0.025, timeout=20, thread_key=thread_key)
    elapsed = time.monotonic() - t0
    if res.get("credits_exhausted"):
        return res, active_payload, [], 0.025, 0.0, True
    total_actual = float(res.get("actual_cost_usd") or 0.0) if res.get("ok") else 0.0
    total_est = 0.025
    first_rows = _unwrap_rows(res.get("data")) if res.get("ok") else []

    if (
        res.get("ok")
        and not first_rows
        and elapsed < 12.0
        and active_payload.get("search")
        and active_payload.get("currentJobTitles")
    ):
        active_payload = {k: v for k, v in active_payload.items() if k != "search"}
        res2 = call_treg(source_ep, active_payload, method="GET", estimated_usd=0.025, timeout=15, thread_key=thread_key)
        if res2.get("credits_exhausted"):
            return res2, active_payload, [], total_est + 0.025, total_actual, True
        total_est += 0.025
        if res2.get("ok"):
            total_actual += float(res2.get("actual_cost_usd") or 0.0)
            res = res2
            first_rows = _unwrap_rows(res2.get("data"))
    return res, active_payload, first_rows, total_est, total_actual, False


def _paginate_harvest_people(
    source_ep: str,
    active_payload: dict[str, Any],
    first_rows: list[dict[str, Any]],
    *,
    lim: int,
    total_est: float,
    total_actual: float,
    thread_key: str,
) -> tuple[list[dict[str, Any]], float, float, int]:
    all_rows: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    _append_unique_harvest_rows(first_rows, all_rows, seen_keys)

    max_pages = min(4, max(1, (lim + 24) // 25))
    page = int(active_payload.get("page") or 1)
    pages_fetched = 1
    last_page_count = len(first_rows)

    while len(all_rows) < lim and pages_fetched < max_pages and last_page_count >= 15:
        page += 1
        nxt = call_treg(source_ep, {**active_payload, "page": page}, method="GET", estimated_usd=0.025, timeout=18, thread_key=thread_key)
        if nxt.get("credits_exhausted") or not nxt.get("ok"):
            break
        pages_fetched += 1
        total_est += 0.025
        total_actual += float(nxt.get("actual_cost_usd") or 0.0)
        page_rows = _unwrap_rows(nxt.get("data"))
        last_page_count = len(page_rows)
        if not page_rows or _append_unique_harvest_rows(page_rows, all_rows, seen_keys) == 0:
            break
    return all_rows, total_est, total_actual, pages_fetched


def _try_harvest_people_search(
    payload: dict[str, Any],
    *,
    lim: int = 25,
    thread_key: str = "",
) -> tuple[dict[str, Any], bool]:
    source_ep = "harvestapi.linkedin.leads.search"
    res, active_payload, first_rows, total_est, total_actual, credits_hit = _fetch_harvest_people_first_page(
        source_ep, dict(payload), thread_key=thread_key
    )
    if credits_hit:
        return res, True
    if not (res.get("ok") and first_rows):
        return res, False

    all_rows, total_est, total_actual, pages_fetched = _paginate_harvest_people(
        source_ep,
        active_payload,
        first_rows,
        lim=lim,
        total_est=total_est,
        total_actual=total_actual,
        thread_key=thread_key,
    )
    combined = {
        "ok": True,
        "endpoint": source_ep,
        "data": {"items": all_rows},
        "actual_cost_usd": round(total_actual, 6),
        "estimated_cost_usd": round(total_est, 4),
        "pages_fetched": pages_fetched,
    }
    return combined, True


def _filter_person_rows(raw_rows: list[dict[str, Any]], lim: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for r in raw_rows:
        p = _normalize_person(r)
        li = str(p.get("linkedin_url") or "").lower()
        if li and ("/company/" in li or "/showcase/" in li):
            continue
        if p.get("full_name") or p.get("linkedin_url"):
            out.append(p)
        if len(out) >= lim:
            break
    return out


def _people_search_cache_key(
    *,
    dom: str,
    company_name: str,
    full_name: str,
    norm_titles: list[str],
    locations: list[str] | None,
    industries: list[str] | None,
    norm_hc: list[str],
    keywords: str,
    posted_on_linkedin: bool,
    recently_changed_jobs: bool,
    lim: int,
) -> str:
    cache_sig = "|".join([
        dom,
        company_name.lower(),
        full_name.lower(),
        ",".join(sorted(t.lower() for t in norm_titles[:6])),
        ",".join(sorted(loc.lower() for loc in _clean_geo_locations(locations)[:6])),
        ",".join(_resolve_harvest_industry_ids(industries)),
        ",".join(norm_hc),
        keywords.strip().lower()[:120],
        f"p={int(posted_on_linkedin)}r={int(recently_changed_jobs)}l={lim}",
    ])
    return make_identity_key("people_search", full_name=cache_sig)


def _should_use_harvest_people(
    *,
    full_name: str,
    dom: str,
    posted_on_linkedin: bool,
    recently_changed_jobs: bool,
    exclude_titles: list[str] | None,
    exclude_industries: list[str] | None,
    norm_hc: list[str],
    industries: list[str] | None,
    locations: list[str] | None,
    norm_titles: list[str],
) -> bool:
    if full_name or dom:
        return False
    return bool(
        posted_on_linkedin
        or recently_changed_jobs
        or exclude_titles
        or exclude_industries
        or norm_hc
        or _resolve_harvest_industry_ids(industries)
        or (_clean_geo_locations(locations) and norm_titles)
    )


def _build_web_people_query(query: str, full_name: str, company_name: str) -> tuple[str, str, str]:
    clean_name = " ".join((full_name or "").split()).strip()
    clean_co = " ".join((company_name or "").split()).strip()
    clean_q = " ".join((query or "").split()).strip()
    if clean_name and clean_co:
        return f'site:linkedin.com/in "{clean_name}" "{clean_co}"', clean_name, clean_co
    if clean_name:
        return f'site:linkedin.com/in "{clean_name}"', clean_name, clean_co
    if clean_q:
        return f"site:linkedin.com/in {clean_q}", clean_name, clean_co
    return "", clean_name, clean_co


def _parse_web_linkedin_person_row(
    row: dict[str, Any],
    *,
    clean_name: str,
    clean_co: str,
    name_tokens: list[str],
    seen: set[str],
) -> dict[str, Any] | None:
    raw_url = str(_first(row, "url", "link", "href", "linkedin_url", "profile_url")).strip()
    m = _LI_URL_RE.search(raw_url)
    if not m or "/in/" not in m.group(0).lower():
        return None
    li_url = m.group(0).rstrip("/")
    if li_url.lower() in seen:
        return None
    title_txt = sanitize_untrusted_text(str(_first(row, "title", "name")), 140)
    snip = sanitize_untrusted_text(str(_first(row, "snippet", "description", "summary")), 240)
    slug = li_url.lower().split("/in/", 1)[-1].split("/", 1)[0]
    hay = f"{title_txt.lower()} {snip.lower()} {slug.replace('-', ' ')} {re.sub(r'[^a-z0-9]+', '', slug)}"
    if name_tokens and not all(tok in hay for tok in name_tokens[:2]):
        return None
    seen.add(li_url.lower())
    parsed_name = clean_name or title_txt.split(" - ", 1)[0].split(" | ", 1)[0].strip()[:100]
    parsed_title = title_txt.split(" - ", 1)[1].split(" | ", 1)[0].strip()[:120] if " - " in title_txt else ""
    return {
        "full_name": parsed_name,
        "title": parsed_title,
        "company": clean_co,
        "company_domain": "",
        "location": "",
        "linkedin_url": li_url,
        "source": "treg.web.search",
        "summary": snip,
    }


def _web_search_linkedin_people(
    query: str,
    *,
    full_name: str = "",
    company_name: str = "",
    lim: int = 10,
    thread_key: str = "default",
) -> dict[str, Any]:
    """Fallback people lookup via treg.web.search targeting LinkedIn profiles when structured endpoints miss."""
    q, clean_name, clean_co = _build_web_people_query(query, full_name, company_name)
    if not q:
        return {"ok": True, "source": "treg.web.search", "people": [], "estimated_cost_usd": 0.0, "actual_cost_usd": 0.0}

    res = call_treg(
        "treg.web.search",
        {"q": q, "limit": max(3, min(10, int(lim or 10)))},
        method="POST",
        extra_headers={"X-Treg-Route-Max-Cost": "0.015"},
        estimated_usd=0.002,
        timeout=12,
        thread_key=thread_key,
    )
    if res.get("credits_exhausted"):
        return res
    if not res.get("ok"):
        return {"ok": False, "source": "treg.web.search", "people": [], "error": res.get("error", "")}

    name_tokens = [t for t in re.findall(r"[a-z]+", clean_name.lower()) if len(t) >= 2]
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in _unwrap_rows(res.get("data"))[: max(5, lim)]:
        parsed = _parse_web_linkedin_person_row(
            row, clean_name=clean_name, clean_co=clean_co, name_tokens=name_tokens, seen=seen
        )
        if parsed is not None:
            out.append(parsed)
            if len(out) >= lim:
                break
    return {
        "ok": True,
        "source": "treg.web.search",
        "people": out,
        "estimated_cost_usd": 0.002,
        "actual_cost_usd": float(res.get("actual_cost_usd") or 0.0),
        "cache_hit": False,
    }


def _web_search_linkedin_companies(
    query: str,
    *,
    lim: int = 10,
    thread_key: str = "default",
) -> dict[str, Any]:
    """Fallback company lookup via treg.web.search targeting LinkedIn company pages."""
    clean_q = " ".join((query or "").split()).strip()
    if not clean_q:
        return {"ok": True, "source": "treg.web.search", "companies": [], "estimated_cost_usd": 0.0, "actual_cost_usd": 0.0}
    res = call_treg(
        "treg.web.search",
        {"q": f"site:linkedin.com/company {clean_q}", "limit": max(3, min(10, int(lim or 10)))},
        method="POST",
        extra_headers={"X-Treg-Route-Max-Cost": "0.015"},
        estimated_usd=0.002,
        timeout=12,
        thread_key=thread_key,
    )
    if res.get("credits_exhausted"):
        return res
    if not res.get("ok"):
        return {"ok": False, "source": "treg.web.search", "companies": [], "error": res.get("error", "")}
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in _unwrap_rows(res.get("data"))[: max(5, lim)]:
        raw_url = str(_first(row, "url", "link", "href", "linkedin_url")).strip()
        m = _LI_URL_RE.search(raw_url)
        if not m or "/company/" not in m.group(0).lower():
            continue
        li_url = m.group(0).rstrip("/")
        if li_url.lower() in seen:
            continue
        seen.add(li_url.lower())
        title_txt = sanitize_untrusted_text(str(_first(row, "title", "name")), 120)
        cname = title_txt.split(" | ", 1)[0].split(" - ", 1)[0].strip()
        out.append({
            "name": cname,
            "domain": "",
            "linkedin_url": li_url,
            "description": sanitize_untrusted_text(str(_first(row, "snippet", "description", "summary")), 260),
            "source": "treg.web.search",
        })
        if len(out) >= lim:
            break
    return {
        "ok": True,
        "source": "treg.web.search",
        "companies": out,
        "estimated_cost_usd": 0.002,
        "actual_cost_usd": float(res.get("actual_cost_usd") or 0.0),
        "cache_hit": False,
    }


def _exa_people_lookup(query: str, *, lim: int, thread_key: str) -> dict[str, Any]:
    q = " ".join((query or "").split()).strip()
    ckey = make_identity_key("exa_people_search", full_name=f"{q.lower()[:180]}|l={lim}")
    cached = cache_get(ckey)
    if cached and isinstance(cached.get("people"), list):
        return {
            "ok": True,
            "source": "exa.people.search",
            "people": list(cached["people"])[:lim],
            "estimated_cost_usd": 0.0,
            "actual_cost_usd": 0.0,
            "cache_hit": True,
        }
    est = round(0.007 + max(0, lim - 10) * 0.001, 4)
    res = call_treg(
        "exa.people.search",
        {"query": q, "category": "people", "numResults": lim},
        method="POST",
        extra_headers={"X-Treg-Route-Max-Cost": "0.12"},
        estimated_usd=est,
        timeout=20,
        thread_key=thread_key,
    )
    if not res.get("ok"):
        return res
    people = _filter_person_rows(_unwrap_rows(res.get("data")), lim)
    if people:
        cache_put(ckey, "exa_people_search", {"source": "exa.people.search", "people": people}, ttl_sec=TTL_SEARCH_CACHE_SEC)
    return {
        "ok": True,
        "source": "exa.people.search",
        "people": people,
        "estimated_cost_usd": est,
        "actual_cost_usd": float(res.get("actual_cost_usd") or 0.0),
        "cache_hit": False,
    }


def _single_people_lookup(
    *,
    lim: int,
    norm_titles: list[str],
    exclude_titles: list[str] | None,
    dom: str,
    company_name: str,
    industries: list[str] | None,
    exclude_industries: list[str] | None,
    norm_hc: list[str],
    locations: list[str] | None,
    keywords: str,
    posted_on_linkedin: bool,
    recently_changed_jobs: bool,
    full_name: str,
    thread_key: str,
) -> dict[str, Any]:
    ckey = _people_search_cache_key(
        dom=dom,
        company_name=company_name,
        full_name=full_name,
        norm_titles=norm_titles,
        locations=locations,
        industries=industries,
        norm_hc=norm_hc,
        keywords=keywords,
        posted_on_linkedin=posted_on_linkedin,
        recently_changed_jobs=recently_changed_jobs,
        lim=lim,
    )
    cached = cache_get(ckey)
    if cached and isinstance(cached.get("people"), list):
        return {
            "ok": True,
            "source": str(cached.get("source") or "cache"),
            "people": list(cached["people"])[:lim],
            "estimated_cost_usd": 0.0,
            "actual_cost_usd": 0.0,
            "cache_hit": True,
        }

    want_harvest = _should_use_harvest_people(
        full_name=full_name,
        dom=dom,
        posted_on_linkedin=posted_on_linkedin,
        recently_changed_jobs=recently_changed_jobs,
        exclude_titles=exclude_titles,
        exclude_industries=exclude_industries,
        norm_hc=norm_hc,
        industries=industries,
        locations=locations,
        norm_titles=norm_titles,
    )
    res: dict[str, Any] = {}
    source_ep = "treg.people.search"
    est = round(0.01 + 0.0008 * lim, 4)
    used_harvest = False
    if want_harvest:
        h_payload = _build_harvest_people_payload(
            lim, norm_titles, exclude_titles, locations, norm_hc, industries,
            exclude_industries, keywords, dom, company_name, posted_on_linkedin, recently_changed_jobs, page=1,
        )
        res, used_harvest = _try_harvest_people_search(h_payload, lim=lim, thread_key=thread_key)
        if res.get("credits_exhausted"):
            return res
        if used_harvest:
            est = float(res.get("estimated_cost_usd") or 0.025)
            source_ep = "harvestapi.linkedin.leads.search"

    if not used_harvest:
        payload = _build_treg_people_payload(lim, full_name, norm_titles, dom, locations, keywords, company_name)
        fallback_timeout = 15 if want_harvest else 20
        res = call_treg(
            source_ep, payload, method="POST",
            extra_headers={"X-Treg-Route-Strict-Filters": "1", "X-Treg-Route-Max-Cost": "0.10"},
            estimated_usd=est, timeout=fallback_timeout, thread_key=thread_key,
        )
    if not res.get("ok"):
        return res

    people = _filter_person_rows(_unwrap_rows(res.get("data")), lim)
    if dom:
        for p in people:
            if not p.get("company_domain"):
                p["company_domain"] = dom
    if people:
        cache_put(ckey, "people_search", {"source": source_ep, "people": people}, ttl_sec=TTL_SEARCH_CACHE_SEC)
    return {
        "ok": True,
        "source": source_ep,
        "people": people,
        "estimated_cost_usd": est,
        "actual_cost_usd": float(res.get("actual_cost_usd") or 0.0),
        "cache_hit": False,
    }


def _collect_batch_people_results(
    futs: list[Any],
) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]], dict[str, int], float, float, int, list[str], dict[str, Any] | None]:
    all_people: list[dict[str, Any]] = []
    per_target_rows: dict[str, list[dict[str, Any]]] = {}
    per_target: dict[str, int] = {}
    est_total = 0.0
    act_total = 0.0
    cache_hits = 0
    errors: list[str] = []
    credits_err: dict[str, Any] | None = None
    for fut in as_completed(futs):
        lbl, r = fut.result()
        if r.get("credits_exhausted") and credits_err is None:
            credits_err = r
            continue
        if not r.get("ok"):
            if r.get("error") != "batch_deadline_reached":
                errors.append(f"{lbl}: {r.get('error') or r.get('message') or 'failed'}")
            continue
        rows = list(r.get("people") or [])
        per_target[lbl] = len(rows)
        per_target_rows[lbl] = rows
        if r.get("cache_hit"):
            cache_hits += 1
        est_total += float(r.get("estimated_cost_usd") or 0.0)
        act_total += float(r.get("actual_cost_usd") or 0.0)
        all_people.extend(rows)
    return all_people, per_target_rows, per_target, est_total, act_total, cache_hits, errors, credits_err


def _interleave_target_rows(
    ordered_labels: list[str],
    per_target_rows: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    buckets = [list(per_target_rows.get(lbl) or []) for lbl in ordered_labels if per_target_rows.get(lbl)]
    interleaved: list[dict[str, Any]] = []
    idx = 0
    while True:
        added_round = False
        for bucket in buckets:
            if idx < len(bucket):
                interleaved.append(bucket[idx])
                added_round = True
        if not added_round:
            break
        idx += 1
    return interleaved


def _run_batch_people_search(
    targets: list[tuple[str, str, list[str] | None]],
    *,
    per_target_lim: int,
    total_limit: int = 0,
    norm_titles: list[str],
    exclude_titles: list[str] | None,
    company_name: str,
    industries: list[str] | None,
    exclude_industries: list[str] | None,
    norm_hc: list[str],
    keywords: str,
    posted_on_linkedin: bool,
    recently_changed_jobs: bool,
    append: bool,
    campaign: str,
    thread_key: str,
) -> dict[str, Any]:
    stop_flag = threading.Event()
    deadline = time.monotonic() + 55.0

    def _run_one(label: str, dom_val: str, locs_val: list[str] | None) -> tuple[str, dict[str, Any]]:
        if stop_flag.is_set() or time.monotonic() >= deadline:
            return label, {"ok": False, "error": "batch_deadline_reached"}
        r = _single_people_lookup(
            lim=per_target_lim,
            norm_titles=norm_titles,
            exclude_titles=exclude_titles,
            dom=dom_val,
            company_name=company_name,
            industries=industries,
            exclude_industries=exclude_industries,
            norm_hc=norm_hc,
            locations=locs_val,
            keywords=keywords,
            posted_on_linkedin=posted_on_linkedin,
            recently_changed_jobs=recently_changed_jobs,
            full_name="",
            thread_key=thread_key,
        )
        if r.get("credits_exhausted") or r.get("error_code") == "daily_cap_reached":
            stop_flag.set()
        return label, r

    workers = min(8, max(1, len(targets)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(_run_one, lbl, dv, lv) for lbl, dv, lv in targets]
        all_people, per_target_rows, per_target, est_total, act_total, cache_hits, errors, credits_err = _collect_batch_people_results(futs)

    if total_limit > 0:
        ordered_labels = [lbl for lbl, _dv, _lv in targets]
        merged_batch = merge_lead_rows([], _interleave_target_rows(ordered_labels, per_target_rows))[:total_limit]
    else:
        merged_batch = merge_lead_rows([], all_people)
    if credits_err is not None and not merged_batch:
        return credits_err

    saved_meta: dict[str, Any] = {}
    if merged_batch:
        saved_meta = save_active_list(
            thread_key=thread_key,
            list_name=f"{campaign.strip() or 'People'} ({len(merged_batch)})",
            list_kind="people",
            rows=merged_batch,
            source_query=keywords or ", ".join(norm_titles[:3]) or f"{len(targets)} targets",
            append=bool(append or campaign),
            campaign=campaign,
        )
    total_saved = int(saved_meta.get("count") or len(merged_batch))
    out: dict[str, Any] = {
        "ok": True,
        "batch_mode": True,
        "targets_requested": len(targets),
        "targets_completed": len(per_target),
        "cache_hits": cache_hits,
        "per_target_counts": per_target,
        "count": len(merged_batch),
        "total_saved_in_list": total_saved,
        "campaign_key": saved_meta.get("campaign_key", ""),
        "csv_recommended": total_saved > 100,
        "estimated_cost_usd": round(est_total, 4),
        "actual_cost_usd": round(act_total, 6),
        "people": merged_batch[:25],
        "note": (
            f"Merged & deduplicated into persistent list ({total_saved} total rows saved). "
            "Results already reflect the requested headcount/industry/location filters. Do NOT call ls_company_enrich in a loop to re-verify companies; "
            "go straight to ls_enrich_contacts(campaign=..., skip_already_enriched=true) if emails were requested. "
            "Present up to 20 inline or paginate via ls_active_list_manage; export CSV only if >100 rows or explicitly requested."
        ),
    }
    if total_limit > 0:
        out["total_limit_applied"] = total_limit
    if errors:
        out["target_errors"] = errors[:10]
    if credits_err is not None:
        out["credits_exhausted"] = True
        out["credits_warning"] = credits_err.get("message")
    return out


def _resolve_people_batch_spec(
    company_domains: list[str] | None,
    countries: list[str] | None,
    locations: list[str] | None,
    lim: int,
    company_name: str,
    *,
    total_limit: int = 0,
) -> tuple[list[tuple[str, str, list[str] | None]], int, str, int] | None:
    clean_domains = list(dict.fromkeys(
        nd for d in (company_domains or []) if (nd := normalize_domain(str(d)))
    ))[:40]
    if clean_domains:
        if total_limit > 0:
            per_dom = max(1, min(25, (total_limit + len(clean_domains) - 1) // len(clean_domains) + 1))
            return [(d, d, locations) for d in clean_domains], per_dom, "", total_limit
        return [(d, d, locations) for d in clean_domains], min(lim, 25), "", 0
    clean_countries = list(dict.fromkeys(
        s for c in (countries or []) if (s := str(c).strip())
    ))[:25]
    if clean_countries:
        effective_total = total_limit
        # Per-country cap is 50; passing limit > 50 with >=4 countries signals a combined target cap (e.g. 100 across 13 countries).
        if effective_total == 0 and lim > 50 and len(clean_countries) >= 4:
            effective_total = lim
        if effective_total > 0:
            per_country = max(1, min(50, (effective_total + len(clean_countries) - 1) // len(clean_countries) + 2))
            return [(c, "", [c]) for c in clean_countries], per_country, company_name, effective_total
        return [(c, "", [c]) for c in clean_countries], min(lim, 50), company_name, 0
    return None


def _has_people_filters(
    *,
    clean_query: str,
    norm_titles: list[str],
    exclude_titles: list[str] | None,
    dom: str,
    company_name: str,
    company_domains: list[str] | None,
    industries: list[str] | None,
    exclude_industries: list[str] | None,
    norm_hc: list[str],
    clean_locs: list[str],
    countries: list[str] | None,
    keywords: str,
    full_name: str,
    posted_on_linkedin: bool,
    recently_changed_jobs: bool,
) -> tuple[bool, bool]:
    structured = any((
        norm_titles, exclude_titles, dom, (company_name or "").strip(),
        industries, exclude_industries, norm_hc, clean_locs,
        (full_name or "").strip(), posted_on_linkedin, recently_changed_jobs,
    ))
    has_any = structured or any((clean_query, company_domains, countries, (keywords or "").strip()))
    return has_any, structured


def _has_usable_results(res: dict[str, Any], key: str) -> bool:
    return bool(res.get("ok") and res.get(key))


def _people_search_semantic_waterfall(clean_query: str, *, lim: int, thread_key: str) -> dict[str, Any]:
    single = _exa_people_lookup(clean_query, lim=lim, thread_key=thread_key)
    if single.get("credits_exhausted") or _has_usable_results(single, "people"):
        return single
    fb_struct = _single_people_lookup(
        lim=lim,
        norm_titles=[],
        exclude_titles=None,
        dom="",
        company_name="",
        industries=None,
        exclude_industries=None,
        norm_hc=[],
        locations=None,
        keywords=clean_query,
        posted_on_linkedin=False,
        recently_changed_jobs=False,
        full_name="",
        thread_key=thread_key,
    )
    if fb_struct.get("credits_exhausted") or _has_usable_results(fb_struct, "people"):
        return fb_struct
    fb_web = _web_search_linkedin_people(clean_query, lim=lim, thread_key=thread_key)
    if fb_web.get("credits_exhausted") or _has_usable_results(fb_web, "people"):
        return fb_web
    return single


def _people_search_structured_waterfall(
    *,
    lim: int,
    norm_titles: list[str],
    exclude_titles: list[str] | None,
    dom: str,
    company_name: str,
    industries: list[str] | None,
    exclude_industries: list[str] | None,
    norm_hc: list[str],
    locations: list[str] | None,
    clean_locs: list[str],
    effective_keywords: str,
    posted_on_linkedin: bool,
    recently_changed_jobs: bool,
    full_name: str,
    thread_key: str,
) -> dict[str, Any]:
    single = _single_people_lookup(
        lim=lim,
        norm_titles=norm_titles,
        exclude_titles=exclude_titles,
        dom=dom,
        company_name=company_name,
        industries=industries,
        exclude_industries=exclude_industries,
        norm_hc=norm_hc,
        locations=locations,
        keywords=effective_keywords,
        posted_on_linkedin=posted_on_linkedin,
        recently_changed_jobs=recently_changed_jobs,
        full_name=full_name,
        thread_key=thread_key,
    )
    if single.get("credits_exhausted") or _has_usable_results(single, "people"):
        return single
    fallback_q = " ".join(
        p for p in (
            full_name,
            " ".join(norm_titles[:3]),
            company_name or dom,
            effective_keywords,
            " ".join(clean_locs[:2]),
        )
        if p
    ).strip()
    if fallback_q and not full_name:
        fb_exa = _exa_people_lookup(fallback_q, lim=lim, thread_key=thread_key)
        if fb_exa.get("credits_exhausted") or _has_usable_results(fb_exa, "people"):
            return fb_exa
    if full_name or fallback_q:
        fb_web = _web_search_linkedin_people(
            fallback_q, full_name=full_name, company_name=company_name or dom, lim=lim, thread_key=thread_key,
        )
        if fb_web.get("credits_exhausted") or _has_usable_results(fb_web, "people"):
            return fb_web
    return single


def _persist_people_search_results(
    single: dict[str, Any],
    *,
    source_query: str,
    append: bool,
    campaign: str,
    thread_key: str,
) -> dict[str, Any]:
    people = list(single.get("people") or [])
    saved_meta: dict[str, Any] = {}
    if people:
        saved_meta = save_active_list(
            thread_key=thread_key,
            list_name=f"{campaign.strip() or 'People'} ({len(people)})",
            list_kind="people",
            rows=people,
            source_query=source_query,
            append=bool(append or campaign),
            campaign=campaign,
        )
    total_saved = int(saved_meta.get("count") or len(people))
    return {
        "ok": True,
        "source": single.get("source", "treg.people.search"),
        "count": len(people),
        "total_saved_in_list": total_saved,
        "campaign_key": saved_meta.get("campaign_key", ""),
        "cache_hit": bool(single.get("cache_hit")),
        "csv_recommended": total_saved > 100,
        "estimated_cost_usd": single.get("estimated_cost_usd", 0.0),
        "actual_cost_usd": single.get("actual_cost_usd", 0.0),
        "people": people[:30],
        "note": (
            f"Saved to active list ({total_saved} total rows; auto-merged within active batch). "
            "Present up to 20 leads inline (paginate if >20; do NOT export CSV unless >100 leads or explicitly asked)."
        ),
    }


def people_search(
    *,
    query: str = "",
    titles: list[str] | None = None,
    exclude_titles: list[str] | None = None,
    company_domain: str = "",
    company_domains: list[str] | None = None,
    company_name: str = "",
    industries: list[str] | None = None,
    exclude_industries: list[str] | None = None,
    headcount_bands: list[str] | None = None,
    locations: list[str] | None = None,
    countries: list[str] | None = None,
    keywords: str = "",
    posted_on_linkedin: bool = False,
    recently_changed_jobs: bool = False,
    full_name: str = "",
    limit: int = 20,
    total_limit: int = 0,
    append: bool = False,
    campaign: str = "",
    thread_key: str = "default",
) -> dict[str, Any]:
    lim = max(1, min(100, int(limit or 20)))
    tot_lim = max(0, min(1000, int(total_limit or 0)))
    clean_query = " ".join((query or "").split()).strip()
    norm_titles = normalize_titles(titles)
    norm_hc = normalize_headcount_bands(headcount_bands)
    dom = normalize_domain(company_domain)
    clean_locs = _clean_geo_locations(locations)

    has_any_filter, has_structured_filters = _has_people_filters(
        clean_query=clean_query, norm_titles=norm_titles, exclude_titles=exclude_titles,
        dom=dom, company_name=company_name, company_domains=company_domains,
        industries=industries, exclude_industries=exclude_industries, norm_hc=norm_hc,
        clean_locs=clean_locs, countries=countries, keywords=keywords, full_name=full_name,
        posted_on_linkedin=posted_on_linkedin, recently_changed_jobs=recently_changed_jobs,
    )
    if not has_any_filter:
        return {
            "ok": False,
            "error": "empty_search_filters",
            "message": (
                "Provide at least one search filter (query, titles, industries, locations/countries, "
                "headcount_bands, company_domain, keywords, or full_name)."
            ),
        }

    batch_spec = _resolve_people_batch_spec(
        company_domains, countries, locations, lim, company_name, total_limit=tot_lim
    )
    if batch_spec is not None:
        targets, per_target_lim, batch_company_name, effective_total = batch_spec
        return _run_batch_people_search(
            targets,
            per_target_lim=per_target_lim,
            total_limit=effective_total,
            norm_titles=norm_titles,
            exclude_titles=exclude_titles,
            company_name=batch_company_name,
            industries=industries,
            exclude_industries=exclude_industries,
            norm_hc=norm_hc,
            keywords=keywords,
            posted_on_linkedin=posted_on_linkedin,
            recently_changed_jobs=recently_changed_jobs,
            append=append,
            campaign=campaign,
            thread_key=thread_key,
        )

    if clean_query and not has_structured_filters:
        single = _people_search_semantic_waterfall(clean_query, lim=lim, thread_key=thread_key)
    else:
        single = _people_search_structured_waterfall(
            lim=lim,
            norm_titles=norm_titles,
            exclude_titles=exclude_titles,
            dom=dom,
            company_name=company_name,
            industries=industries,
            exclude_industries=exclude_industries,
            norm_hc=norm_hc,
            locations=locations,
            clean_locs=clean_locs,
            effective_keywords=(keywords or "").strip() or clean_query,
            posted_on_linkedin=posted_on_linkedin,
            recently_changed_jobs=recently_changed_jobs,
            full_name=full_name,
            thread_key=thread_key,
        )
    if not single.get("ok"):
        return single
    return _persist_people_search_results(
        single,
        source_query=keywords or clean_query or ", ".join(norm_titles[:3]) or dom or full_name,
        append=append,
        campaign=campaign,
        thread_key=thread_key,
    )


def _build_company_search_request(
    *,
    lim: int,
    industries: list[str] | None,
    norm_hc: list[str],
    locations: list[str] | None,
    technologies: list[str] | None,
    keywords: str,
    min_revenue_usd: int | None,
    max_revenue_usd: int | None,
) -> tuple[str, dict[str, Any], dict[str, str] | None]:
    if min_revenue_usd is not None or max_revenue_usd is not None:
        payload: dict[str, Any] = {"limit": lim}
        geos = _clean_geo_locations(locations)
        if geos:
            payload["location"] = geos[0]
        if industries:
            payload["industry"] = industries[0]
        if norm_hc:
            payload["sizes"] = ",".join(norm_hc)
        if min_revenue_usd is not None:
            payload["revenue_range_low"] = int(min_revenue_usd)
        if max_revenue_usd is not None:
            payload["revenue_range_high"] = int(max_revenue_usd)
        return "predictleads.companies.discover", payload, None

    payload = {"limit": lim}
    if industries:
        payload["industry"] = industries[0] if len(industries) == 1 else industries[:5]
    if locations:
        loc0 = str(locations[0]).strip()
        if "," in loc0:
            parts = [p.strip() for p in loc0.split(",") if p.strip()]
            payload["country"] = parts[-1]
            payload["location"] = loc0
        else:
            payload["country"] = loc0
    if norm_hc:
        payload["headcount"] = norm_hc
    if technologies:
        payload["technology"] = technologies[0]
    if keywords:
        payload["q"] = keywords
    return "treg.companies.search", payload, {"X-Treg-Route-Strict-Filters": "1", "X-Treg-Route-Max-Cost": "0.10"}


def _company_search_cache_key(
    *,
    industries: list[str] | None,
    locations: list[str] | None,
    norm_hc: list[str],
    technologies: list[str] | None,
    keywords: str,
    min_revenue_usd: int | None,
    max_revenue_usd: int | None,
    lim: int,
) -> str:
    cache_sig = "|".join([
        ",".join(sorted(str(i).lower() for i in (industries or [])[:5])),
        ",".join(sorted(str(loc).lower() for loc in (locations or [])[:5])),
        ",".join(norm_hc),
        ",".join(sorted(str(t).lower() for t in (technologies or [])[:5])),
        keywords.strip().lower()[:120],
        f"{min_revenue_usd}-{max_revenue_usd}-{lim}",
    ])
    return make_identity_key("company_search", full_name=cache_sig)


def _normalize_company_results(raw_data: Any, lim: int, locations: list[str] | None) -> list[dict[str, Any]]:
    companies = [
        c for c in (_normalize_company(r) for r in _unwrap_rows(raw_data)[:lim])
        if c.get("name") or c.get("domain")
    ]
    if locations and len(locations) == 1:
        loc_tag = str(locations[0]).strip()
        for c in companies:
            if not c.get("location"):
                c["location"] = loc_tag
    return companies


def _single_company_lookup(
    *,
    lim: int,
    industries: list[str] | None,
    norm_hc: list[str],
    locations: list[str] | None,
    technologies: list[str] | None,
    keywords: str,
    min_revenue_usd: int | None,
    max_revenue_usd: int | None,
    thread_key: str,
) -> dict[str, Any]:
    ckey = _company_search_cache_key(
        industries=industries,
        locations=locations,
        norm_hc=norm_hc,
        technologies=technologies,
        keywords=keywords,
        min_revenue_usd=min_revenue_usd,
        max_revenue_usd=max_revenue_usd,
        lim=lim,
    )
    cached = cache_get(ckey)
    if cached and isinstance(cached.get("companies"), list):
        return {
            "ok": True,
            "source": str(cached.get("source") or "cache"),
            "companies": list(cached["companies"])[:lim],
            "estimated_cost_usd": 0.0,
            "actual_cost_usd": 0.0,
            "cache_hit": True,
        }

    est = round(0.01 + 0.0008 * lim, 4)
    source_ep, payload, extra_headers = _build_company_search_request(
        lim=lim,
        industries=industries,
        norm_hc=norm_hc,
        locations=locations,
        technologies=technologies,
        keywords=keywords,
        min_revenue_usd=min_revenue_usd,
        max_revenue_usd=max_revenue_usd,
    )
    http_method = "GET" if source_ep == "predictleads.companies.discover" else "POST"
    res = call_treg(
        source_ep, payload, method=http_method,
        extra_headers=extra_headers, estimated_usd=est, timeout=20, thread_key=thread_key,
    )
    if not res.get("ok"):
        return res

    companies = _normalize_company_results(res.get("data"), lim, locations)
    if companies:
        cache_put(ckey, "company_search", {"source": source_ep, "companies": companies}, ttl_sec=TTL_SEARCH_CACHE_SEC)
    return {
        "ok": True,
        "source": source_ep,
        "companies": companies,
        "estimated_cost_usd": est,
        "actual_cost_usd": float(res.get("actual_cost_usd") or 0.0),
        "cache_hit": False,
    }


def _collect_batch_company_results(
    futs: list[Any],
) -> tuple[list[dict[str, Any]], dict[str, int], float, float, int, dict[str, Any] | None]:
    all_companies: list[dict[str, Any]] = []
    per_country: dict[str, int] = {}
    est_total = 0.0
    act_total = 0.0
    cache_hits = 0
    credits_err: dict[str, Any] | None = None
    for fut in as_completed(futs):
        c_name, r = fut.result()
        if r.get("credits_exhausted") and credits_err is None:
            credits_err = r
            continue
        if not r.get("ok"):
            continue
        rows = list(r.get("companies") or [])
        per_country[c_name] = len(rows)
        if r.get("cache_hit"):
            cache_hits += 1
        est_total += float(r.get("estimated_cost_usd") or 0.0)
        act_total += float(r.get("actual_cost_usd") or 0.0)
        all_companies.extend(rows)
    return all_companies, per_country, est_total, act_total, cache_hits, credits_err


def _run_batch_company_search(
    clean_countries: list[str],
    *,
    lim: int,
    industries: list[str] | None,
    norm_hc: list[str],
    technologies: list[str] | None,
    keywords: str,
    min_revenue_usd: int | None,
    max_revenue_usd: int | None,
    append: bool,
    campaign: str,
    thread_key: str,
) -> dict[str, Any]:
    stop_flag = threading.Event()

    def _one_country(country: str) -> tuple[str, dict[str, Any]]:
        if stop_flag.is_set():
            return country, {"ok": False, "error": "stopped"}
        r = _single_company_lookup(
            lim=min(lim, 50),
            industries=industries,
            norm_hc=norm_hc,
            locations=[country],
            technologies=technologies,
            keywords=keywords,
            min_revenue_usd=min_revenue_usd,
            max_revenue_usd=max_revenue_usd,
            thread_key=thread_key,
        )
        if r.get("credits_exhausted") or r.get("error_code") == "daily_cap_reached":
            stop_flag.set()
        return country, r

    with ThreadPoolExecutor(max_workers=min(6, len(clean_countries))) as pool:
        futs = [pool.submit(_one_country, c) for c in clean_countries]
        all_companies, per_country, est_total, act_total, cache_hits, credits_err = _collect_batch_company_results(futs)

    merged = merge_lead_rows([], all_companies)
    if credits_err is not None and not merged:
        return credits_err
    saved_meta: dict[str, Any] = {}
    if merged:
        saved_meta = save_active_list(
            thread_key=thread_key,
            list_name=f"{campaign.strip() or 'Companies'} ({len(merged)})",
            list_kind="companies",
            rows=merged,
            source_query=keywords or ", ".join((industries or [])[:3]),
            append=bool(append or campaign),
            campaign=campaign,
        )
    total_saved = int(saved_meta.get("count") or len(merged))
    return {
        "ok": True,
        "batch_mode": True,
        "countries_completed": len(per_country),
        "per_country_counts": per_country,
        "cache_hits": cache_hits,
        "count": len(merged),
        "total_saved_in_list": total_saved,
        "campaign_key": saved_meta.get("campaign_key", ""),
        "csv_recommended": total_saved > 100,
        "estimated_cost_usd": round(est_total, 4),
        "actual_cost_usd": round(act_total, 6),
        "companies": merged[:30],
    }


def _exa_company_lookup(query: str, *, lim: int, thread_key: str) -> dict[str, Any]:
    q = " ".join((query or "").split()).strip()
    ckey = make_identity_key("exa_company_search", full_name=f"{q.lower()[:180]}|l={lim}")
    cached = cache_get(ckey)
    if cached and isinstance(cached.get("companies"), list):
        return {
            "ok": True,
            "source": "exa.companies.search",
            "companies": list(cached["companies"])[:lim],
            "estimated_cost_usd": 0.0,
            "actual_cost_usd": 0.0,
            "cache_hit": True,
        }
    est = round(max(0.007, lim * 0.001), 4)
    res = call_treg(
        "exa.companies.search",
        {"query": q, "category": "company", "numResults": lim},
        method="POST",
        extra_headers={"X-Treg-Route-Max-Cost": "0.12"},
        estimated_usd=est,
        timeout=20,
        thread_key=thread_key,
    )
    if not res.get("ok"):
        return res
    companies = _normalize_company_results(res.get("data"), lim, None)
    if companies:
        cache_put(ckey, "exa_company_search", {"source": "exa.companies.search", "companies": companies}, ttl_sec=TTL_SEARCH_CACHE_SEC)
    return {
        "ok": True,
        "source": "exa.companies.search",
        "companies": companies,
        "estimated_cost_usd": est,
        "actual_cost_usd": float(res.get("actual_cost_usd") or 0.0),
        "cache_hit": False,
    }


def _company_search_semantic_waterfall(clean_query: str, *, lim: int, thread_key: str) -> dict[str, Any]:
    single = _exa_company_lookup(clean_query, lim=lim, thread_key=thread_key)
    if single.get("credits_exhausted") or _has_usable_results(single, "companies"):
        return single
    fb_struct = _single_company_lookup(
        lim=lim,
        industries=None,
        norm_hc=[],
        locations=None,
        technologies=None,
        keywords=clean_query,
        min_revenue_usd=None,
        max_revenue_usd=None,
        thread_key=thread_key,
    )
    if fb_struct.get("credits_exhausted") or _has_usable_results(fb_struct, "companies"):
        return fb_struct
    fb_web = _web_search_linkedin_companies(clean_query, lim=lim, thread_key=thread_key)
    if fb_web.get("credits_exhausted") or _has_usable_results(fb_web, "companies"):
        return fb_web
    return single


def _company_search_structured_waterfall(
    *,
    lim: int,
    industries: list[str] | None,
    norm_hc: list[str],
    locations: list[str] | None,
    clean_locs: list[str],
    technologies: list[str] | None,
    effective_keywords: str,
    min_revenue_usd: int | None,
    max_revenue_usd: int | None,
    thread_key: str,
) -> dict[str, Any]:
    single = _single_company_lookup(
        lim=lim,
        industries=industries,
        norm_hc=norm_hc,
        locations=locations,
        technologies=technologies,
        keywords=effective_keywords,
        min_revenue_usd=min_revenue_usd,
        max_revenue_usd=max_revenue_usd,
        thread_key=thread_key,
    )
    if single.get("credits_exhausted") or _has_usable_results(single, "companies"):
        return single
    fb_q = " ".join(
        p for p in (
            effective_keywords,
            " ".join((industries or [])[:2]),
            " ".join(clean_locs[:2]),
            " ".join((technologies or [])[:2]),
        )
        if p
    ).strip()
    if not fb_q:
        return single
    fb_exa = _exa_company_lookup(fb_q, lim=lim, thread_key=thread_key)
    if fb_exa.get("credits_exhausted") or _has_usable_results(fb_exa, "companies"):
        return fb_exa
    fb_web = _web_search_linkedin_companies(fb_q, lim=lim, thread_key=thread_key)
    if fb_web.get("credits_exhausted") or _has_usable_results(fb_web, "companies"):
        return fb_web
    return single


def _persist_company_search_results(
    single: dict[str, Any],
    *,
    source_query: str,
    append: bool,
    campaign: str,
    thread_key: str,
) -> dict[str, Any]:
    companies = list(single.get("companies") or [])
    saved_meta: dict[str, Any] = {}
    if companies:
        saved_meta = save_active_list(
            thread_key=thread_key,
            list_name=f"{campaign.strip() or 'Companies'} ({len(companies)})",
            list_kind="companies",
            rows=companies,
            source_query=source_query,
            append=bool(append or campaign),
            campaign=campaign,
        )
    total_saved = int(saved_meta.get("count") or len(companies))
    return {
        "ok": True,
        "source": single.get("source", "treg.companies.search"),
        "count": len(companies),
        "total_saved_in_list": total_saved,
        "campaign_key": saved_meta.get("campaign_key", ""),
        "cache_hit": bool(single.get("cache_hit")),
        "csv_recommended": total_saved > 100,
        "estimated_cost_usd": single.get("estimated_cost_usd", 0.0),
        "actual_cost_usd": single.get("actual_cost_usd", 0.0),
        "companies": companies[:30],
    }


def company_search(
    *,
    query: str = "",
    industries: list[str] | None = None,
    headcount_bands: list[str] | None = None,
    locations: list[str] | None = None,
    countries: list[str] | None = None,
    technologies: list[str] | None = None,
    keywords: str = "",
    min_revenue_usd: int | None = None,
    max_revenue_usd: int | None = None,
    limit: int = 20,
    append: bool = False,
    campaign: str = "",
    thread_key: str = "default",
) -> dict[str, Any]:
    lim = max(1, min(100, int(limit or 20)))
    clean_query = " ".join((query or "").split()).strip()
    norm_hc = normalize_headcount_bands(headcount_bands)

    clean_countries = list(dict.fromkeys(str(c).strip() for c in (countries or []) if str(c).strip()))[:25]
    if clean_countries:
        return _run_batch_company_search(
            clean_countries,
            lim=lim,
            industries=industries,
            norm_hc=norm_hc,
            technologies=technologies,
            keywords=keywords,
            min_revenue_usd=min_revenue_usd,
            max_revenue_usd=max_revenue_usd,
            append=append,
            campaign=campaign,
            thread_key=thread_key,
        )

    clean_locs = _clean_geo_locations(locations)
    has_structured_company_filters = any((
        industries,
        norm_hc,
        clean_locs,
        technologies,
        min_revenue_usd is not None,
        max_revenue_usd is not None,
    ))
    if clean_query and not has_structured_company_filters:
        single = _company_search_semantic_waterfall(clean_query, lim=lim, thread_key=thread_key)
    else:
        single = _company_search_structured_waterfall(
            lim=lim,
            industries=industries,
            norm_hc=norm_hc,
            locations=locations,
            clean_locs=clean_locs,
            technologies=technologies,
            effective_keywords=(keywords or "").strip() or clean_query,
            min_revenue_usd=min_revenue_usd,
            max_revenue_usd=max_revenue_usd,
            thread_key=thread_key,
        )
    if not single.get("ok"):
        return single
    return _persist_company_search_results(
        single,
        source_query=keywords or clean_query or ", ".join((industries or [])[:3]),
        append=append,
        campaign=campaign,
        thread_key=thread_key,
    )


def company_enrich(*, domain: str = "", company_name: str = "", thread_key: str = "default") -> dict[str, Any]:
    dom = normalize_domain(domain)
    if not dom and not company_name:
        return {"ok": False, "error": "Provide a company domain or name."}

    ckey = make_identity_key("company", domain=dom, full_name=company_name)
    cached = cache_get(ckey)
    if cached:
        return {"ok": True, "cached": True, "cost_usd": 0.0, "company": cached}

    payload: dict[str, Any] = {}
    if dom:
        payload["domain"] = dom
    if company_name:
        payload["name"] = company_name
    res = call_treg(
        "treg.companies.enrich:pro",
        payload,
        method="POST",
        extra_headers={"X-Treg-Route-Max-Cost": "0.05"},
        estimated_usd=0.01,
        thread_key=thread_key,
    )
    if not res.get("ok"):
        return res

    data = res.get("data") or {}
    inner = data.get("output") if isinstance(data, dict) and isinstance(data.get("output"), dict) else data
    if not isinstance(inner, dict):
        rows = _unwrap_rows(data)
        inner = rows[0] if rows else {}
    company = _normalize_company(inner)
    if company.get("name") or company.get("domain"):
        cache_put(ckey, "company", company, ttl_sec=TTL_PROFILE_SEC)
    return {"ok": True, "cached": False, "actual_cost_usd": res.get("actual_cost_usd", 0.0), "company": company}


def _search_hiring_discovery(
    *,
    job_title: str,
    country: str,
    posted_within_days: int,
    lim: int,
    thread_key: str,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "title": job_title,
        "posted_within_days": int(posted_within_days or 30),
        "limit": lim,
    }
    if country:
        payload["country"] = country
    res = call_treg("treg.companies.jobs.search", payload, method="POST", estimated_usd=0.05, thread_key=thread_key)
    if not res.get("ok"):
        return res
    cleaned_jobs = [
        {
            "company_name": sanitize_untrusted_text(str(_first(j, "company_name", "company", "organization")), 100),
            "company_domain": normalize_domain(str(_first(j, "company_domain", "domain", "url"))),
            "job_title": sanitize_untrusted_text(str(_first(j, "title", "job_title")), 120),
            "location": sanitize_untrusted_text(str(_first(j, "location", "country")), 80),
            "posted_at": str(_first(j, "posted_at", "published_at", "date")),
            "job_url": str(_first(j, "url", "job_url")),
        }
        for j in _unwrap_rows(res.get("data"))[:lim]
    ]
    if cleaned_jobs:
        save_active_list(
            thread_key=thread_key,
            list_name=f"Hiring: {job_title} ({len(cleaned_jobs)})",
            list_kind="companies",
            rows=[{"name": j["company_name"], "domain": j["company_domain"], "signal": f"Hiring: {j['job_title']}"} for j in cleaned_jobs],
            source_query=f"hiring:{job_title}",
        )
    return {"ok": True, "mode": "hiring_discovery", "count": len(cleaned_jobs), "jobs": cleaned_jobs}


def _fetch_company_jobs(dom: str, lim: int, thread_key: str) -> tuple[str, Any, dict[str, Any] | None]:
    res = call_treg("treg.companies.jobs", {"domain": dom, "limit": lim}, method="POST", estimated_usd=0.03, timeout=15, thread_key=thread_key)
    if res.get("credits_exhausted"):
        return "", None, res
    if not res.get("ok"):
        return "", None, None
    return "open_jobs", [
        {
            "title": sanitize_untrusted_text(str(_first(j, "title", "job_title")), 100),
            "location": sanitize_untrusted_text(str(_first(j, "location", "department")), 80),
            "posted_at": str(_first(j, "posted_at", "created_at")),
        }
        for j in _unwrap_rows(res.get("data"))[:10]
    ], None


def _fetch_company_tech(dom: str, _lim: int, thread_key: str) -> tuple[str, Any, dict[str, Any] | None]:
    res = call_treg("leadmagic.x.technographics", {"company_domain": dom}, method="POST", estimated_usd=0.04, timeout=15, thread_key=thread_key)
    if res.get("credits_exhausted"):
        return "", None, res
    if not res.get("ok"):
        return "", None, None
    raw_t = res.get("data") or {}
    tech_list = raw_t.get("technologies") or raw_t.get("tech") or _unwrap_rows(raw_t)
    if not isinstance(tech_list, list):
        return "", None, None
    return "technologies", [
        sanitize_untrusted_text(str(t.get("name") if isinstance(t, dict) else t), 60)
        for t in tech_list[:25]
    ], None


def _fetch_company_funding(dom: str, _lim: int, thread_key: str) -> tuple[str, Any, dict[str, Any] | None]:
    res = call_treg("predictleads.companies.financing_events", {"company_id_or_domain": dom, "limit": 5}, method="GET", estimated_usd=0.04, timeout=15, thread_key=thread_key)
    if res.get("credits_exhausted"):
        return "", None, res
    if not res.get("ok"):
        return "", None, None
    return "funding_events", [
        {
            "round": sanitize_untrusted_text(str(_first(f, "round_type", "series", "type")), 60),
            "amount": str(_first(f, "amount", "amount_usd")),
            "date": str(_first(f, "announced_on", "date", "created_at")),
        }
        for f in _unwrap_rows(res.get("data"))[:5]
    ], None


def _fetch_company_news(dom: str, _lim: int, thread_key: str) -> tuple[str, Any, dict[str, Any] | None]:
    res = call_treg("treg.companies.news", {"domain": dom, "limit": 5}, method="POST", estimated_usd=0.03, timeout=15, thread_key=thread_key)
    if res.get("credits_exhausted"):
        return "", None, res
    if not res.get("ok"):
        return "", None, None
    return "news_events", [
        {
            "title": sanitize_untrusted_text(str(_first(n, "title", "headline", "summary")), 140),
            "category": str(_first(n, "category", "event_type")),
            "date": str(_first(n, "published_at", "date", "found_at")),
        }
        for n in _unwrap_rows(res.get("data"))[:5]
    ], None


_DOMAIN_SIGNAL_FETCHERS = {
    "jobs": _fetch_company_jobs,
    "tech": _fetch_company_tech,
    "funding": _fetch_company_funding,
    "news": _fetch_company_news,
}


def _fetch_domain_signal(
    kind: str,
    dom: str,
    lim: int,
    thread_key: str,
) -> tuple[str, Any, dict[str, Any] | None]:
    fetcher = _DOMAIN_SIGNAL_FETCHERS.get(kind)
    return fetcher(dom, lim, thread_key) if fetcher is not None else ("", None, None)


def company_signals(
    *,
    domain: str = "",
    job_title: str = "",
    country: str = "",
    include_jobs: bool = True,
    include_tech: bool = True,
    include_funding: bool = True,
    include_news: bool = True,
    posted_within_days: int = 30,
    limit: int = 15,
    thread_key: str = "default",
) -> dict[str, Any]:
    dom = normalize_domain(domain)
    lim = max(1, min(30, int(limit or 15)))
    if not dom and job_title:
        return _search_hiring_discovery(
            job_title=job_title, country=country, posted_within_days=posted_within_days, lim=lim, thread_key=thread_key,
        )
    if not dom:
        return {"ok": False, "error": "Provide a company domain or a hiring job_title to search."}

    signals: dict[str, Any] = {"ok": True, "domain": dom, "signals": {}}
    active_kinds = [
        kind for kind, enabled in (
            ("jobs", include_jobs), ("tech", include_tech), ("funding", include_funding), ("news", include_news)
        )
        if enabled
    ]
    if not active_kinds:
        return signals
    credits_err: dict[str, Any] | None = None
    with ThreadPoolExecutor(max_workers=len(active_kinds)) as pool:
        futs = {pool.submit(_fetch_domain_signal, kind, dom, lim, thread_key): kind for kind in active_kinds}
        for fut in as_completed(futs):
            try:
                key, val, err = fut.result()
            except Exception as exc:
                logger.debug("Signal future failed for %s: %s", futs.get(fut), exc)
                continue
            if err is not None and credits_err is None:
                credits_err = err
            elif key:
                signals["signals"][key] = val
    if credits_err is not None and not signals["signals"]:
        return credits_err
    return signals


_LI_MEMBER_ID_RE = re.compile(r"/in/(?:acw|aco)[a-z0-9_-]{12,}$", re.IGNORECASE)


def _is_linkedin_member_id_url(url: str) -> bool:
    u = (url or "").strip().split("?", 1)[0].split("#", 1)[0].rstrip("/")
    return bool(_LI_MEMBER_ID_RE.search(u))


def _classify_email_status(raw_status: str, is_valid: Any, is_catch_all: Any) -> str:
    s = (raw_status or "").strip().lower()
    if is_catch_all is True or "catch" in s or "risky" in s or "accept_all" in s or "accept-all" in s:
        return "catch_all"
    if s in {"invalid", "undeliverable", "bounce", "bounced", "disposable", "dead"} or is_valid is False:
        return "invalid"
    if s in {"valid", "deliverable", "ok", "verified", "safe"} or is_valid is True:
        return "deliverable"
    return "unverified"


def _empty_enrich_stats(total: int = 0) -> dict[str, int]:
    return {
        "total": total,
        "cache_hits": 0,
        "deliverable": 0,
        "catch_all": 0,
        "invalid": 0,
        "unverified": 0,
        "not_found": 0,
        "skipped_missing_identifiers": 0,
        "skipped_company_pages": 0,
        "skipped_timeout": 0,
        "phones_found": 0,
        "icp_geo_matches": 0,
    }


def _rem_timeout_for(deadline: float, cap: int = 8) -> int:
    return max(3, min(cap, int(deadline - time.monotonic())))


def _merge_profile_payload_into_person(person: dict[str, Any], payload: Any) -> None:
    if not isinstance(payload, dict):
        return
    sources: list[dict[str, Any]] = []
    if isinstance(payload.get("output"), dict):
        sources.append(payload["output"])
    raw = payload.get("raw")
    if isinstance(raw, dict):
        if isinstance(raw.get("element"), dict):
            sources.append(raw["element"])
        sources.append(raw)
    if not sources:
        sources.append(payload)

    for src in sources:
        norm = _normalize_person(src)
        new_li = norm.get("linkedin_url") or ""
        cur_li = str(person.get("linkedin_url") or "").strip()
        if new_li and cur_li and _is_linkedin_member_id_url(cur_li) and not _is_linkedin_member_id_url(new_li):
            person.setdefault("linkedin_member_url", cur_li)
            person["linkedin_url"] = new_li
        for k, v in norm.items():
            if k == "email_status":
                continue
            if v and not person.get(k):
                person[k] = v


def _enrich_person_profile(
    person: dict[str, Any],
    li: str,
    dom: str,
    full_name: str,
    *,
    force: bool = False,
    deadline: float,
    credits_stop: threading.Event,
    thread_key: str,
) -> dict[str, Any] | None:
    needs_profile = force or not full_name or (not dom and (not person.get("location") or not person.get("title")))
    if not (li and needs_profile and not credits_stop.is_set() and time.monotonic() < deadline):
        return None
    pr = call_treg(
        "treg.people.enrich:flash", {"linkedin_url": li}, method="POST",
        extra_headers={"X-Treg-Route-Max-Cost": "0.02"},
        estimated_usd=0.002, timeout=_rem_timeout_for(deadline, 8), thread_key=thread_key,
    )
    if pr.get("credits_exhausted"):
        credits_stop.set()
        return pr
    if pr.get("ok"):
        _merge_profile_payload_into_person(person, pr.get("data"))
    return None


def _extract_treg_verdict(edata: Any, out: Any) -> str:
    treg_meta = edata.get("_treg") if isinstance(edata, dict) and isinstance(edata.get("_treg"), dict) else {}
    verif = treg_meta.get("verification") if isinstance(treg_meta.get("verification"), dict) else {}
    if verif:
        v_raw = str(_first(verif, "verdict", "status", "result", "substatus")).strip()
        v_ca = verif.get("catch_all") or verif.get("is_catch_all") or verif.get("is_accept_all")
        if v_raw or v_ca is True:
            return _classify_email_status(v_raw, verif.get("valid"), v_ca)
    if isinstance(out, dict):
        dom_intel = out.get("domain_intelligence") if isinstance(out.get("domain_intelligence"), dict) else {}
        return _classify_email_status(
            str(_first(out, "verdict", "status", "verification_status", "result", "substatus")),
            out.get("valid") if out.get("valid") is not None else out.get("verified"),
            out.get("catch_all") or out.get("is_catch_all") or out.get("is_accept_all") or out.get("is_domain_catch_all") or dom_intel.get("catch_all"),
        )
    return "unverified"


def _verify_email_fast(
    email: str,
    *,
    deadline: float,
    credits_stop: threading.Event,
    thread_key: str,
) -> tuple[str, dict[str, Any] | None]:
    if not email or credits_stop.is_set() or time.monotonic() >= deadline:
        return "unverified", None
    # 1. Primary: filtrat.people.email.verify (~1.2s, $0.00018 uncached / $0 cached/catchall)
    fr = call_treg(
        "filtrat.people.email.verify",
        {"email": email, "resolve_catchall": False},
        method="POST",
        estimated_usd=0.0002,
        timeout=_rem_timeout_for(deadline, 6),
        thread_key=thread_key,
    )
    if fr.get("credits_exhausted"):
        credits_stop.set()
        return "unverified", fr
    if fr.get("ok"):
        fdata = fr.get("data") or {}
        st = _extract_treg_verdict(fdata, fdata)
        if st in {"deliverable", "catch_all", "invalid"}:
            return st, None

    if credits_stop.is_set() or time.monotonic() >= deadline:
        return "unverified", None

    # 2. Fast fallback: orbisearch.people.email.verify (~1.0s, $0.00124, 100% ok rate)
    ob = call_treg(
        "orbisearch.people.email.verify",
        {"email": email, "timeout": 6},
        method="GET",
        estimated_usd=0.00124,
        timeout=_rem_timeout_for(deadline, 8),
        thread_key=thread_key,
    )
    if ob.get("credits_exhausted"):
        credits_stop.set()
        return "unverified", ob
    if ob.get("ok"):
        odata = ob.get("data") or {}
        return _extract_treg_verdict(odata, odata), None
    return "unverified", None


def _extract_blitz_email(bdata: dict[str, Any]) -> str:
    em = str(bdata.get("email") or "").strip()
    if em and _EMAIL_RE.match(em):
        return em
    for cand in (bdata.get("all_emails") or []):
        if isinstance(cand, dict):
            c_em = str(cand.get("email") or "").strip()
            if c_em and _EMAIL_RE.match(c_em):
                return c_em
    return ""


def _backfill_company_domain_from_email(person: dict[str, Any], email: str) -> None:
    em_dom = normalize_domain(email.split("@", 1)[1]) if "@" in email else ""
    if em_dom and em_dom not in _FREE_MAIL_DOMAINS and not person.get("company_domain"):
        person["company_domain"] = em_dom


def _find_email_blitz(
    person: dict[str, Any],
    li: str,
    *,
    deadline: float,
    credits_stop: threading.Event,
    thread_key: str,
) -> tuple[str, dict[str, Any] | None]:
    if not li or credits_stop.is_set() or time.monotonic() >= deadline:
        return "", None
    br = call_treg(
        "blitzapi.people.email.find",
        {"person_linkedin_url": li},
        method="POST",
        estimated_usd=0.001,
        timeout=_rem_timeout_for(deadline, 6),
        thread_key=thread_key,
    )
    if br.get("credits_exhausted"):
        credits_stop.set()
        return "", br
    if not br.get("ok"):
        return "", None
    bdata = br.get("data") if isinstance(br.get("data"), dict) else {}
    em = _extract_blitz_email(bdata)
    if em:
        _backfill_company_domain_from_email(person, em)
    return em, None


def _build_quickenrich_params(li: str, dom: str, first: str, last: str) -> dict[str, str]:
    params: dict[str, str] = {}
    if li and not _is_linkedin_member_id_url(li):
        params["linkedin_url"] = li
    if dom and first and last:
        params["company_url"] = dom
        params["first_name"] = first
        params["last_name"] = last
    return params


def _extract_quickenrich_email(person: dict[str, Any], qdata: dict[str, Any]) -> str:
    rec = qdata.get("data") if isinstance(qdata.get("data"), dict) else qdata
    if not isinstance(rec, dict):
        return ""
    # Opportunistically capture free firmographic fields (domain, employee_count, company_name)
    qdom = normalize_domain(str(rec.get("email_domain") or rec.get("company_url") or ""))
    if qdom and qdom not in _FREE_MAIL_DOMAINS and not person.get("company_domain"):
        person["company_domain"] = qdom
    if rec.get("company_name") and not person.get("company_name"):
        person["company_name"] = sanitize_untrusted_text(str(rec["company_name"]), 100)
    emp_cnt = rec.get("employee_count")
    if emp_cnt and str(emp_cnt).upper() != "N/A" and not person.get("headcount"):
        person["headcount"] = sanitize_untrusted_text(str(emp_cnt), 40)
    em = str(rec.get("email") or "").strip()
    return em if (em and _EMAIL_RE.match(em)) else ""


def _find_email_quickenrich(
    person: dict[str, Any],
    *,
    li: str,
    dom: str,
    first: str,
    last: str,
    deadline: float,
    credits_stop: threading.Event,
    thread_key: str,
) -> tuple[str, dict[str, Any] | None]:
    if credits_stop.is_set() or time.monotonic() >= deadline:
        return "", None
    params = _build_quickenrich_params(li, dom, first, last)
    if not params:
        return "", None
    qr = call_treg(
        "quickenrich.people.email.find",
        params,
        method="GET",
        estimated_usd=0.0048,
        timeout=_rem_timeout_for(deadline, 6),
        thread_key=thread_key,
    )
    if qr.get("credits_exhausted"):
        credits_stop.set()
        return "", qr
    if not qr.get("ok"):
        return "", None
    qdata = qr.get("data") if isinstance(qr.get("data"), dict) else {}
    return _extract_quickenrich_email(person, qdata), None


def _handle_existing_person_email(
    person: dict[str, Any],
    delta: dict[str, int],
    existing_email: str,
    *,
    verify_email: bool,
    deadline: float,
    credits_stop: threading.Event,
    thread_key: str,
) -> dict[str, Any] | None:
    cur_st = str(person.get("email_status") or "").strip().lower()
    if verify_email and cur_st in {"", "unverified"}:
        st, verr = _verify_email_fast(existing_email, deadline=deadline, credits_stop=credits_stop, thread_key=thread_key)
        if verr is not None:
            return verr
        person["email_status"] = st
        delta[st if st in delta else "unverified"] += 1
        return None
    st = cur_st or "unverified"
    delta[st if st in delta else "unverified"] += 1
    return None


def _can_lookup_person_email(
    dom: str,
    li: str,
    full_name: str,
    first: str,
    last: str,
    deadline: float,
    credits_stop: threading.Event,
) -> bool:
    if credits_stop.is_set() or time.monotonic() >= deadline:
        return False
    return bool((dom or li) and (li or full_name or (first and last)))


def _try_member_id_person_fallback(
    person: dict[str, Any],
    *,
    li: str,
    dom: str,
    full_name: str,
    first: str,
    last: str,
    deadline: float,
    credits_stop: threading.Event,
    thread_key: str,
) -> tuple[str, tuple[str, str, str, str, str], dict[str, Any] | None]:
    identity = (full_name, first, last, dom, li)
    if not (li and _is_linkedin_member_id_url(li) and not dom):
        return "", identity, None
    cerr = _enrich_person_profile(
        person, li, dom, full_name, force=True, deadline=deadline, credits_stop=credits_stop, thread_key=thread_key,
    )
    if cerr is not None:
        return "", identity, cerr
    identity = _parse_person_identity(person)
    prof_em = str(person.get("email") or "").strip()
    found = prof_em if (prof_em and _EMAIL_RE.match(prof_em)) else ""
    return found, identity, None


def _find_email_treg_fallback(
    *,
    dom: str,
    li: str,
    first: str,
    last: str,
    full_name: str,
    deadline: float,
    credits_stop: threading.Event,
    thread_key: str,
) -> tuple[str, dict[str, Any] | None]:
    _ = li
    if not (dom and (full_name or (first and last)) and not credits_stop.is_set() and time.monotonic() < deadline):
        return "", None
    ep_payload = {k: v for k, v in (("first_name", first), ("last_name", last), ("full_name", full_name), ("domain", dom)) if v}
    er = call_treg(
        "treg.people.email.find:flash",
        ep_payload,
        method="POST",
        extra_headers={"X-Treg-Route-Domain-Match": "strict", "X-Treg-Route-Max-Cost": "0.015"},
        estimated_usd=0.006,
        timeout=_rem_timeout_for(deadline, 8),
        thread_key=thread_key,
    )
    if er.get("credits_exhausted"):
        credits_stop.set()
        return "", er
    if er.get("ok"):
        edata = er.get("data") or {}
        out = edata.get("output") if isinstance(edata, dict) and isinstance(edata.get("output"), dict) else edata
        cand = str(_first(out, "email", "work_email")).strip() if isinstance(out, dict) else ""
        if cand and _EMAIL_RE.match(cand):
            return cand, None
    return "", None


def _finalize_found_person_email(
    person: dict[str, Any],
    delta: dict[str, int],
    found_email: str,
    *,
    verify_email: bool,
    deadline: float,
    credits_stop: threading.Event,
    thread_key: str,
) -> dict[str, Any] | None:
    if not (found_email and _EMAIL_RE.match(found_email)):
        person["email_status"] = "not_found"
        delta["not_found"] += 1
        return None
    person["email"] = found_email
    if verify_email:
        status, verr = _verify_email_fast(found_email, deadline=deadline, credits_stop=credits_stop, thread_key=thread_key)
        if verr is not None:
            return verr
    else:
        status = "unverified"
    person["email_status"] = status
    delta[status if status in delta else "unverified"] += 1
    return None


def _enrich_person_email(
    person: dict[str, Any],
    delta: dict[str, int],
    *,
    first: str,
    last: str,
    full_name: str,
    dom: str,
    li: str,
    find_email: bool,
    verify_email: bool,
    deadline: float,
    credits_stop: threading.Event,
    thread_key: str,
) -> dict[str, Any] | None:
    existing_email = str(person.get("email") or "").strip()
    if existing_email and _EMAIL_RE.match(existing_email):
        return _handle_existing_person_email(
            person, delta, existing_email, verify_email=verify_email,
            deadline=deadline, credits_stop=credits_stop, thread_key=thread_key,
        )

    if not find_email:
        person.setdefault("email_status", "profile_qualified_only")
        return None

    if not _can_lookup_person_email(dom, li, full_name, first, last, deadline, credits_stop):
        person["email_status"] = "not_found"
        delta["not_found"] += 1
        return None

    found_email = ""
    # Step 1: BlitzAPI (~450ms, $0.001/hit, free miss, works on BOTH ACw member-ID and vanity LinkedIn URLs)
    if li:
        found_email, cerr = _find_email_blitz(person, li, deadline=deadline, credits_stop=credits_stop, thread_key=thread_key)
        if cerr is not None:
            return cerr

    # Step 2: If Blitz missed on an ACw member-ID URL with no domain, resolve vanity URL + domain via profile enrich (~2s, $0.0018)
    if not found_email:
        found_email, (full_name, first, last, dom, li), cerr = _try_member_id_person_fallback(
            person, li=li, dom=dom, full_name=full_name, first=first, last=last,
            deadline=deadline, credits_stop=credits_stop, thread_key=thread_key,
        )
        if cerr is not None:
            return cerr

    # Step 3: QuickEnrich (~93-500ms, $0.0048/hit, free miss; uses vanity LinkedIn URL and/or domain+name)
    if not found_email:
        found_email, cerr = _find_email_quickenrich(
            person, li=li, dom=dom, first=first, last=last,
            deadline=deadline, credits_stop=credits_stop, thread_key=thread_key,
        )
        if cerr is not None:
            return cerr

    # Step 4: Smart Router (:flash) Name + Domain fallback on Blitz/QuickEnrich misses (strict domain match, <=$0.015 cap)
    if not found_email:
        found_email, cerr = _find_email_treg_fallback(
            dom=dom, li=li, first=first, last=last, full_name=full_name,
            deadline=deadline, credits_stop=credits_stop, thread_key=thread_key,
        )
        if cerr is not None:
            return cerr

    return _finalize_found_person_email(
        person, delta, found_email, verify_email=verify_email,
        deadline=deadline, credits_stop=credits_stop, thread_key=thread_key,
    )


def _enrich_person_phone(
    person: dict[str, Any],
    delta: dict[str, int],
    *,
    full_name: str,
    dom: str,
    li: str,
    find_phone: bool,
    deadline: float,
    credits_stop: threading.Event,
    thread_key: str,
) -> dict[str, Any] | None:
    if not (find_phone and (li or (full_name and dom)) and not credits_stop.is_set() and time.monotonic() < deadline):
        return None
    ph_payload = {k: v for k, v in (("linkedin_url", li), ("full_name", full_name), ("domain", dom)) if v}
    phr = call_treg(
        "treg.people.phone.find:pro", ph_payload, method="POST",
        extra_headers={"X-Treg-Route-Verify": "true", "X-Treg-Route-Max-Cost": "0.15"}, estimated_usd=0.06,
        timeout=_rem_timeout_for(deadline, 12), thread_key=thread_key,
    )
    if phr.get("credits_exhausted"):
        credits_stop.set()
        return phr
    if phr.get("ok"):
        pdata = phr.get("data") or {}
        out = pdata.get("output") if isinstance(pdata, dict) and isinstance(pdata.get("output"), dict) else pdata
        ph = str(_first(out, "phone", "phone_number", "mobile")).strip() if isinstance(out, dict) else ""
        if ph:
            person["phone"] = ph
            delta["phones_found"] += 1
    return None


def _try_cached_person(
    person: dict[str, Any],
    delta: dict[str, int],
    ckey: str,
    *,
    find_email: bool,
    find_phone: bool,
    verify_email: bool,
    icp_geos: list[str],
) -> dict[str, Any] | None:
    cached = cache_get(ckey)
    if not cached:
        return None
    merged = {**person, **cached}
    if (find_email and not merged.get("email")) or (find_phone and not merged.get("phone")):
        return None
    st = str(merged.get("email_status") or "unverified").strip().lower()
    if find_email and verify_email and merged.get("email") and st in {"", "unverified"}:
        # Carry cached email onto person so caller verifies directly without re-finding
        person.update({k: v for k, v in merged.items() if v not in (None, "", [], {})})
        return None
    delta["cache_hits"] += 1
    if st in delta:
        delta[st] += 1
    if merged.get("phone"):
        delta["phones_found"] += 1
    geo_fit = match_geo_against_icp(str(merged.get("location") or merged.get("detected_geo") or ""), icp_geos)
    merged["geo_fit"] = geo_fit
    if geo_fit == "in_target_geos":
        delta["icp_geo_matches"] += 1
    return merged


def _parse_person_identity(person: dict[str, Any]) -> tuple[str, str, str, str, str]:
    full_name = str(person.get("full_name") or f"{person.get('first_name', '')} {person.get('last_name', '')}".strip()).strip()
    parts = full_name.split() if full_name else []
    first = str(person.get("first_name") or (parts[0] if parts else "")).strip()
    last = str(person.get("last_name") or (" ".join(parts[1:]) if len(parts) > 1 else "")).strip()
    dom = normalize_domain(str(person.get("company_domain") or person.get("domain") or person.get("website") or ""))
    li = str(person.get("linkedin_url") or "").strip()
    return full_name, first, last, dom, li


def _tag_person_geo_fit(person: dict[str, Any], delta: dict[str, int], li: str, icp_geos: list[str]) -> None:
    geo_val = str(person.get("location") or person.get("detected_geo") or infer_country_from_linkedin_url(li))
    if geo_val and not person.get("detected_geo"):
        person["detected_geo"] = geo_val
    geo_fit = match_geo_against_icp(geo_val, icp_geos)
    person["geo_fit"] = geo_fit
    if geo_fit == "in_target_geos":
        delta["icp_geo_matches"] += 1


def _handle_missing_identifiers(person: dict[str, Any], delta: dict[str, int]) -> None:
    if person.get("email"):
        st = person.get("email_status") or "unverified"
        if st in delta:
            delta[st] += 1
        return
    person["email_status"] = "needs_domain_or_linkedin"
    person["enrichment_note"] = "Skipped email lookup: missing company_domain and linkedin_url (provide a company domain or LinkedIn URL to enrich)."
    delta["skipped_missing_identifiers"] += 1


def _check_person_enrich_preconditions(
    person: dict[str, Any],
    delta: dict[str, int],
    orig_ckey: str,
    *,
    dom: str,
    li: str,
    find_email: bool,
    find_phone: bool,
    verify_email: bool,
    icp_geos: list[str],
    deadline: float,
    credits_stop: threading.Event,
) -> tuple[dict[str, Any], dict[str, int], dict[str, Any] | None] | None:
    if li and ("/company/" in li.lower() or "/showcase/" in li.lower()):
        person["email_status"] = "company_page_skipped"
        person["enrichment_note"] = "Skipped contact lookup: LinkedIn company/showcase page, not an individual person."
        delta["skipped_company_pages"] += 1
        return person, delta, None

    if dom or li or person.get("email"):
        cached_hit = _try_cached_person(
            person, delta, orig_ckey, find_email=find_email, find_phone=find_phone, verify_email=verify_email, icp_geos=icp_geos,
        )
        if cached_hit is not None:
            return cached_hit, delta, None

    if credits_stop.is_set() or time.monotonic() >= deadline:
        if time.monotonic() >= deadline:
            delta["skipped_timeout"] += 1
        else:
            person.setdefault("email_status", "not_found")
            delta["not_found"] += 1
        return person, delta, None

    if not dom and not li and not person.get("email"):
        _handle_missing_identifiers(person, delta)
        return person, delta, None
    return None


def _resolve_missing_linkedin_via_web(
    person: dict[str, Any],
    *,
    full_name: str,
    dom: str,
    li: str,
    deadline: float,
    credits_stop: threading.Event,
    thread_key: str,
) -> tuple[str, dict[str, Any] | None]:
    if dom or li or person.get("email") or len(full_name.split()) < 2:
        return li, None
    if credits_stop.is_set() or time.monotonic() >= deadline:
        return li, None
    comp_hint = str(person.get("company") or person.get("company_name") or "").strip()
    web_hit = _web_search_linkedin_people(
        f"{full_name} {comp_hint}".strip(),
        full_name=full_name,
        company_name=comp_hint,
        lim=3,
        thread_key=thread_key,
    )
    if web_hit.get("credits_exhausted"):
        credits_stop.set()
        return li, web_hit
    if web_hit.get("ok") and web_hit.get("people"):
        first_match = web_hit["people"][0]
        if first_match.get("linkedin_url"):
            person["linkedin_url"] = first_match["linkedin_url"]
            return first_match["linkedin_url"], None
    return li, None


def _cache_enriched_person(person: dict[str, Any], orig_ckey: str, *, li: str, dom: str, full_name: str) -> None:
    ttl = TTL_PHONE_SEC if person.get("phone") else TTL_EMAIL_SEC
    cache_put(orig_ckey, "person", person, ttl_sec=ttl)
    new_ckey = make_identity_key("person", linkedin_url=li, domain=dom, full_name=full_name)
    if new_ckey != orig_ckey:
        cache_put(new_ckey, "person", person, ttl_sec=ttl)


def _enrich_single_person(
    person_in: dict[str, Any],
    *,
    find_email: bool,
    find_phone: bool,
    verify_email: bool,
    icp_geos: list[str],
    deadline: float,
    credits_stop: threading.Event,
    thread_key: str,
) -> tuple[dict[str, Any], dict[str, int], dict[str, Any] | None]:
    person = dict(person_in)
    delta = _empty_enrich_stats(total=1)
    full_name, first, last, dom, li = _parse_person_identity(person)

    li, web_err = _resolve_missing_linkedin_via_web(
        person, full_name=full_name, dom=dom, li=li, deadline=deadline, credits_stop=credits_stop, thread_key=thread_key
    )
    if web_err is not None:
        return person, delta, web_err
    orig_ckey = make_identity_key("person", linkedin_url=li, domain=dom, full_name=full_name)

    early = _check_person_enrich_preconditions(
        person, delta, orig_ckey,
        dom=dom, li=li, find_email=find_email, find_phone=find_phone, verify_email=verify_email,
        icp_geos=icp_geos, deadline=deadline, credits_stop=credits_stop,
    )
    if early is not None:
        return early
    full_name, first, last, dom, li = _parse_person_identity(person)

    if (not find_email or not full_name) and not person.get("email"):
        cerr = _enrich_person_profile(person, li, dom, full_name, deadline=deadline, credits_stop=credits_stop, thread_key=thread_key)
        if cerr is not None:
            return person, delta, cerr
        full_name, first, last, dom, li = _parse_person_identity(person)

    _tag_person_geo_fit(person, delta, li, icp_geos)

    cerr = _enrich_person_email(
        person, delta, first=first, last=last, full_name=full_name, dom=dom, li=li,
        find_email=find_email, verify_email=verify_email, deadline=deadline, credits_stop=credits_stop, thread_key=thread_key,
    )
    if cerr is not None:
        return person, delta, cerr

    full_name, first, last, dom, li = _parse_person_identity(person)
    cerr = _enrich_person_phone(
        person, delta, full_name=full_name, dom=dom, li=li,
        find_phone=find_phone, deadline=deadline, credits_stop=credits_stop, thread_key=thread_key,
    )
    if cerr is not None:
        return person, delta, cerr

    _cache_enriched_person(person, orig_ckey, li=li, dom=dom, full_name=full_name)
    return person, delta, None


def _run_enrichment_pool(
    rows: list[dict[str, Any]],
    *,
    find_email: bool,
    find_phone: bool,
    verify_email: bool,
    icp_geos: list[str],
    deadline: float,
    credits_stop: threading.Event,
    thread_key: str,
) -> dict[int, tuple[dict[str, Any], dict[str, int], dict[str, Any] | None]]:
    workers = min(15, max(1, len(rows)))
    results_by_idx: dict[int, tuple[dict[str, Any], dict[str, int], dict[str, Any] | None]] = {}
    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        future_map = {
            pool.submit(
                _enrich_single_person, row,
                find_email=find_email, find_phone=find_phone, verify_email=verify_email,
                icp_geos=icp_geos, deadline=deadline, credits_stop=credits_stop, thread_key=thread_key,
            ): idx
            for idx, row in enumerate(rows)
        }
        remaining = max(5.0, deadline - time.monotonic() + 5.0)
        try:
            for fut in as_completed(future_map, timeout=remaining):
                idx = future_map[fut]
                try:
                    results_by_idx[idx] = fut.result(timeout=1.0)
                except Exception:
                    p_fallback = dict(rows[idx])
                    p_fallback.setdefault("email_status", "not_found")
                    results_by_idx[idx] = (p_fallback, {"total": 1, "skipped_timeout": 1}, None)
        except TimeoutError:
            pass
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return results_by_idx


_ENRICHED_TERMINAL_STATUSES = frozenset({"deliverable", "catch_all", "invalid", "not_found", "company_page_skipped"})


def _filter_unenriched_rows(rows: list[dict[str, Any]], *, verify_email: bool) -> list[dict[str, Any]]:
    skip_set = _ENRICHED_TERMINAL_STATUSES if verify_email else (_ENRICHED_TERMINAL_STATUSES | {"unverified"})
    return [r for r in rows if str(r.get("email_status") or "").strip().lower() not in skip_set]


_ENRICH_IDENTIFIER_KEYS = ("full_name", "name", "first_name", "linkedin_url", "profile_url", "email", "company_domain")


def _has_usable_person_identifier(row: Any) -> bool:
    if not isinstance(row, dict):
        return False
    return any(str(row.get(k) or "").strip() for k in _ENRICH_IDENTIFIER_KEYS)


def _resolve_enrichment_rows(
    people: list[dict[str, Any]] | None,
    use_active_list: bool,
    limit: int,
    thread_key: str,
    *,
    campaign: str = "",
    list_key: str = "",
    offset: int = 0,
    skip_already_enriched: bool = False,
    verify_email: bool = True,
) -> tuple[list[dict[str, Any]], str]:
    target_key = list_key.strip() or (normalize_campaign_key(campaign, "") if campaign else "")
    fallback_key = target_key or thread_key
    if not (use_active_list or not people or target_key):
        valid_people = [dict(r) for r in people if _has_usable_person_identifier(r)][:limit]
        return valid_people, fallback_key
    active = get_active_list_for_chat(thread_key, list_key=target_key)
    if not (active and active.get("rows")):
        return [], fallback_key
    raw_rows = [dict(r) for r in active["rows"] if isinstance(r, dict)]
    if skip_already_enriched:
        raw_rows = _filter_unenriched_rows(raw_rows, verify_email=verify_email)
    start = max(0, int(offset or 0))
    return raw_rows[start : start + limit], str(active.get("thread_key") or fallback_key)


def _aggregate_enrichment_results(
    rows: list[dict[str, Any]],
    results_by_idx: dict[int, tuple[dict[str, Any], dict[str, int], dict[str, Any] | None]],
    stats: dict[str, int],
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    enriched: list[dict[str, Any]] = []
    credits_err: dict[str, Any] | None = None
    for idx, row in enumerate(rows):
        if idx in results_by_idx:
            person_out, delta, cerr = results_by_idx[idx]
            if cerr is not None and credits_err is None:
                credits_err = cerr
            for k, v in delta.items():
                if k in stats:
                    stats[k] += v
            enriched.append(person_out)
        else:
            p_fallback = dict(row)
            stats["total"] += 1
            stats["skipped_timeout"] += 1
            enriched.append(p_fallback)
    return enriched, credits_err


def _empty_enrichment_response(
    *,
    people: list[dict[str, Any]] | None,
    use_active_list: bool,
    skip_already_enriched: bool,
    campaign: str,
    list_key: str,
    thread_key: str,
) -> dict[str, Any]:
    if people and not (use_active_list or campaign or list_key):
        return {
            "ok": False,
            "error": (
                "Provided 'people' entries had no usable identifiers (full_name, linkedin_url, company_domain, or email). "
                "Prefer passing campaign, list_key, or use_active_list=true (after ls_active_list_manage save_shortlist) "
                "to enrich saved contacts directly."
            ),
        }
    if skip_already_enriched and (use_active_list or campaign or list_key):
        target_key = list_key.strip() or (normalize_campaign_key(campaign, "") if campaign else "")
        existing = get_active_list_for_chat(thread_key, list_key=target_key)
        if existing and existing.get("rows"):
            return {
                "ok": True,
                "already_complete": True,
                "count": 0,
                "total_saved_in_list": len(existing["rows"]),
                "list_key": str(existing.get("thread_key") or target_key or thread_key),
                "note": "All rows in this list already have terminal email statuses; stop enriching and present your results.",
            }
    return {"ok": False, "error": "No people provided and no matching active/campaign people list found."}


def _persist_enriched_contacts(
    enriched: list[dict[str, Any]],
    *,
    resolved_list_key: str,
    thread_key: str,
    campaign: str,
) -> int:
    list_name = f"{campaign.strip() or 'Enriched'} ({len(enriched)})"
    saved_meta = save_active_list(
        thread_key=resolved_list_key or thread_key,
        list_name=list_name,
        list_kind="people",
        rows=enriched,
        source_query="enrichment",
        append=True,
        prefer_incoming=True,
        campaign=campaign,
    )
    if resolved_list_key and resolved_list_key != thread_key:
        save_active_list(
            thread_key=thread_key,
            list_name=list_name,
            list_kind="people",
            rows=enriched,
            source_query="enrichment",
            append=True,
            prefer_incoming=True,
        )
    return int(saved_meta.get("count") or len(enriched))


def _build_enrichment_response(
    *,
    enriched: list[dict[str, Any]],
    stats: dict[str, int],
    total_saved: int,
    actual_cost_usd: float,
    resolved_list_key: str,
    thread_key: str,
    credits_err: dict[str, Any] | None,
) -> dict[str, Any]:
    timeout_note = (
        f" Note: {stats['skipped_timeout']} rows hit this batch's time budget and remain untouched for resuming; "
        "report these live progress counts to the user (and check any mid-run user message) before launching another long pass."
        if stats.get("skipped_timeout")
        else ""
    )
    out_payload: dict[str, Any] = {
        "ok": True,
        "stats": stats,
        "count": len(enriched),
        "total_saved_in_list": total_saved,
        "actual_cost_usd": actual_cost_usd,
        "list_key": resolved_list_key or thread_key,
        "csv_recommended": total_saved > 100,
        "people": enriched[:30],
        "note": (
            f"Enriched {len(enriched)} contacts and merged into saved list ({total_saved} total rows preserved). "
            "Only addresses marked 'deliverable' are verified deliverable. 'catch_all', 'needs_domain_or_linkedin', "
            "'company_page_skipped', and 'not_found' are reported separately."
            + timeout_note
        ),
    }
    if credits_err is not None:
        out_payload["credits_exhausted"] = True
        out_payload["provider"] = "treg.to"
        out_payload["billing_url"] = TREG_BILLING_URL
        out_payload["credits_warning"] = (
            credits_err.get("message") or f"Data credits on treg.to are exhausted. Top up at {TREG_BILLING_URL}"
        )
    return out_payload


def enrich_contacts(
    *,
    people: list[dict[str, Any]] | None = None,
    use_active_list: bool = False,
    find_email: bool = True,
    find_phone: bool = False,
    verify_email: bool = True,
    limit: int = 25,
    offset: int = 0,
    skip_already_enriched: bool = False,
    campaign: str = "",
    list_key: str = "",
    thread_key: str = "default",
) -> dict[str, Any]:
    rows, resolved_list_key = _resolve_enrichment_rows(
        people,
        use_active_list,
        limit,
        thread_key,
        campaign=campaign,
        list_key=list_key,
        offset=offset,
        skip_already_enriched=skip_already_enriched,
        verify_email=verify_email,
    )
    if not rows:
        return _empty_enrichment_response(
            people=people,
            use_active_list=use_active_list,
            skip_already_enriched=skip_already_enriched,
            campaign=campaign,
            list_key=list_key,
            thread_key=thread_key,
        )

    active_icp = (list_icps() or {}).get("active_icp") or {}
    icp_geos = list(active_icp.get("geos") or []) if isinstance(active_icp, dict) else []
    stats = _empty_enrich_stats()
    started_ts = time.time()
    batch_timeout_s = min(300.0, max(90.0, len(rows) * 1.5))
    results_by_idx = _run_enrichment_pool(
        rows, find_email=find_email, find_phone=find_phone, verify_email=verify_email,
        icp_geos=icp_geos, deadline=time.monotonic() + batch_timeout_s, credits_stop=threading.Event(), thread_key=thread_key,
    )
    actual_cost_usd = get_actual_spend_since(started_ts, thread_key=thread_key)
    enriched, credits_err = _aggregate_enrichment_results(rows, results_by_idx, stats)
    if credits_err is not None and not any(stats[k] for k in ("deliverable", "catch_all", "cache_hits", "phones_found")):
        return credits_err

    total_saved = _persist_enriched_contacts(
        enriched, resolved_list_key=resolved_list_key, thread_key=thread_key, campaign=campaign
    )
    return _build_enrichment_response(
        enriched=enriched,
        stats=stats,
        total_saved=total_saved,
        actual_cost_usd=actual_cost_usd,
        resolved_list_key=resolved_list_key,
        thread_key=thread_key,
        credits_err=credits_err,
    )


def _utc_iso_from_ts(ts: Any) -> str:
    try:
        val = float(ts)
        if val > 1e12:
            val /= 1000.0
        if val > 0:
            return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(val))
    except (TypeError, ValueError):
        pass
    return str(ts or "")[:40]


def _extract_x_author(row: dict[str, Any]) -> tuple[dict[str, Any], str, str, str, str]:
    author_obj = row.get("author") if isinstance(row.get("author"), dict) else (row.get("user") if isinstance(row.get("user"), dict) else {})
    handle = str(
        _first(row, "authorUsername", "username", "screen_name")
        or _first(author_obj, "userName", "username", "screen_name", "handle")
    ).strip().lstrip("@")
    name = str(_first(row, "authorName", "name") or _first(author_obj, "name", "fullName")).strip() or (f"@{handle}" if handle else "")
    bio = str(_first(row, "authorBio", "authorDescription", "bio") or _first(author_obj, "description", "bio", "headline")).strip()
    loc = str(_first(row, "authorLocation", "location") or _first(author_obj, "location", "country")).strip()
    return author_obj, handle, name, bio, loc


def _normalize_x_lead(row: dict[str, Any]) -> dict[str, Any]:
    author_obj, handle, name, bio, loc = _extract_x_author(row)
    profile_url = f"https://x.com/{handle}" if handle else ""
    post_url = str(_first(row, "url", "postUrl")).strip()
    if not post_url and handle and row.get("id"):
        post_url = f"https://x.com/{handle}/status/{row['id']}"
    text = sanitize_untrusted_text(str(_first(row, "text", "content", "full_text")), 500)
    return {
        "platform": "x",
        "full_name": sanitize_untrusted_text(name, 120),
        "handle": f"@{handle}" if handle else "",
        "title": sanitize_untrusted_text(bio, 140),
        "company": "",
        "company_name": "",
        "company_domain": "",
        "location": sanitize_untrusted_text(loc, 80),
        "detected_geo": sanitize_untrusted_text(loc, 60),
        "is_company_page": False,
        "profile_url": profile_url,
        "x_url": profile_url,
        "linkedin_url": "",
        "followers": int(row.get("authorFollowers") or author_obj.get("followers") or 0),
        "verified": bool(row.get("authorVerified", author_obj.get("isVerified", False))),
        "post_url": post_url[:300],
        "post_text": text,
        "posted_at": _utc_iso_from_ts(row.get("createdUtc") or row.get("createdAt")),
        "created_utc": float(row.get("createdUtc") or 0),
        "likes": int(row.get("likeCount") or 0),
        "replies": int(row.get("replyCount") or 0),
        "reposts": int(row.get("retweetCount") or 0),
        "views": int(row.get("viewCount") or 0),
        "signal": "Posted on X",
    }


def _normalize_linkedin_post_lead(row: dict[str, Any]) -> dict[str, Any]:
    author_obj = row.get("author") if isinstance(row.get("author"), dict) else {}
    name = str(
        _first(row, "authorName", "author_name")
        or _first(author_obj, "name", "fullName")
    ).strip()
    headline = str(
        _first(row, "authorHeadline", "headline", "authorTitle", "authorInfo")
        or _first(author_obj, "headline", "info", "occupation", "title", "description")
    ).strip()
    loc = str(
        _first(row, "authorLocation", "location")
        or _first(author_obj, "location", "country")
    ).strip()
    profile_url = str(
        _first(row, "authorUrl", "authorLinkedinUrl")
        or _first(author_obj, "url", "linkedinUrl", "profileUrl")
    ).strip()
    post_url = str(_first(row, "url", "postUrl", "shareUrl")).strip()
    if not post_url and row.get("id"):
        post_url = f"https://www.linkedin.com/feed/update/urn:li:activity:{row['id']}"
    text = sanitize_untrusted_text(str(_first(row, "text", "content", "commentary")), 500)
    inferred_geo = loc or infer_country_from_linkedin_url(profile_url)
    is_company = "/company/" in profile_url.lower() or "/showcase/" in profile_url.lower()
    return {
        "platform": "linkedin",
        "full_name": sanitize_untrusted_text(name, 120),
        "handle": "",
        "title": sanitize_untrusted_text(headline, 140),
        "company": "",
        "company_name": "",
        "company_domain": "",
        "location": sanitize_untrusted_text(loc, 80),
        "detected_geo": sanitize_untrusted_text(inferred_geo, 60),
        "is_company_page": is_company,
        "profile_url": profile_url[:300],
        "x_url": "",
        "linkedin_url": profile_url[:300],
        "followers": 0,
        "verified": False,
        "post_url": post_url[:300],
        "post_text": text,
        "posted_at": _utc_iso_from_ts(row.get("createdUtc") or row.get("postedAt") or row.get("createdAt")),
        "created_utc": float(row.get("createdUtc") or 0),
        "likes": int(row.get("reactionCount") or row.get("likesCount") or row.get("likes") or 0),
        "replies": int(row.get("commentCount") or row.get("commentsCount") or row.get("comments") or 0),
        "reposts": int(row.get("repostCount") or 0),
        "views": 0,
        "signal": "Posted on LinkedIn",
    }


_TIME_WINDOW_ALIASES = {
    "1d": "24h", "today": "24h", "last24h": "24h", "last-day": "24h", "24hours": "24h", "24h": "24h",
    "2d": "2d", "48h": "2d", "2days": "2d", "last2d": "2d", "last48h": "2d",
    "3d": "3d", "72h": "3d", "3days": "3d", "last3d": "3d",
    "week": "7d", "last7d": "7d", "last-week": "7d", "7days": "7d", "7d": "7d",
    "month": "30d", "last30d": "30d", "last-month": "30d", "30days": "30d", "30d": "30d",
    "any": "any",
}


def _normalize_social_params(platform: str, time_window: str) -> tuple[str, str]:
    plat = (platform or "both").strip().lower()
    if plat in {"twitter", "x.com"}:
        plat = "x"
    elif plat not in {"both", "x", "linkedin"}:
        plat = "both"
    tw_key = (time_window or "7d").strip().lower().replace(" ", "")
    return plat, _TIME_WINDOW_ALIASES.get(tw_key, "7d")


def _compile_social_query_plan(
    *,
    query: str,
    queries: list[str] | None,
    use_icp_clusters: bool,
    cluster_names: list[str] | None,
    active_icp: dict[str, Any] | None,
    plat: str,
) -> tuple[list[str], list[str], list[str], list[str]]:
    raw_queries: list[str] = []
    if queries and isinstance(queries, list):
        raw_queries.extend(str(item).strip() for item in queries if str(item).strip())
    if (query or "").strip():
        raw_queries.append((query or "").strip())

    used_clusters: list[str] = []
    compiled: dict[str, list[str]] = {"x": [], "linkedin": []}
    if use_icp_clusters or bool(cluster_names):
        compiled, used_clusters = build_queries_from_icp_clusters(
            active_icp, cluster_names=cluster_names, platform=plat, max_per_platform=6,
        )
    if raw_queries:
        extra_comp = compile_social_queries(raw_queries, platform=plat, max_per_platform=6)
        for p_key in ("x", "linkedin"):
            seen_q = {q_s.lower() for q_s in compiled[p_key]}
            for q_s in extra_comp[p_key]:
                if q_s.lower() not in seen_q and len(compiled[p_key]) < 6:
                    compiled[p_key].append(q_s)
                    seen_q.add(q_s.lower())

    x_queries = compiled["x"] if plat in {"both", "x"} else []
    li_queries = compiled["linkedin"] if plat in {"both", "linkedin"} else []
    return raw_queries, x_queries, li_queries, used_clusters


def _build_x_query_string(
    search_q: str,
    *,
    exclude_replies: bool,
    language: str,
    window_secs: int,
    now_ts: float,
) -> str:
    low_q = search_q.lower()
    add_reply = bool(exclude_replies and "is:reply" not in low_q)
    add_rt = "is:retweet" not in low_q
    add_lang = bool(language and "lang:" not in low_q)
    add_since = bool(window_secs and "since:" not in low_q)
    base_q = search_q
    if (
        (add_reply or add_rt or add_lang or add_since)
        and re.search(r"\bOR\b", base_q)
        and not (base_q.startswith("(") and base_q.endswith(")"))
    ):
        base_q = f"({base_q})"
    parts = [base_q]
    if add_rt:
        parts.append("-is:retweet")
    if add_reply:
        parts.append("-is:reply")
    if add_lang:
        parts.append(f"lang:{language.strip().lower()[:5]}")
    if add_since:
        parts.append(f"since:{time.strftime('%Y-%m-%d', time.gmtime(now_ts - window_secs))}")
    return " ".join(parts)


def _run_x_social_subquery(
    search_q: str,
    *,
    exclude_replies: bool,
    language: str,
    window_secs: int,
    now_ts: float,
    per_subquery: int,
    thread_key: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    query_str = _build_x_query_string(
        search_q, exclude_replies=exclude_replies, language=language, window_secs=window_secs, now_ts=now_ts,
    )
    x_res = call_treg(
        "anyapi.x.search.posts",
        {"query": query_str, "limit": min(40, per_subquery)},
        method="POST",
        extra_headers={"X-Treg-Route-Max-Cost": "0.02"},
        estimated_usd=0.0005,
        thread_key=thread_key,
    )
    leads_out: list[dict[str, Any]] = []
    if x_res.get("ok"):
        for raw in _unwrap_rows(x_res.get("data")):
            lead = _normalize_x_lead(raw)
            if not lead["full_name"] and not lead["handle"]:
                continue
            if window_secs and lead["created_utc"] > 0 and (now_ts - lead["created_utc"]) > (window_secs + 3600):
                continue
            lead["matched_query"] = search_q
            lead.pop("created_utc", None)
            leads_out.append(lead)

    # Automatic waterfall fallback to Smart Router treg.x.search.posts ({q}) when anyapi errors or returns 0
    if not leads_out and not x_res.get("credits_exhausted"):
        x_fb = call_treg(
            "treg.x.search.posts",
            {"q": query_str, "limit": min(25, per_subquery)},
            method="POST",
            extra_headers={"X-Treg-Route-Max-Cost": "0.02"},
            estimated_usd=0.001,
            thread_key=thread_key,
        )
        if x_fb.get("credits_exhausted"):
            return x_fb, []
        if x_fb.get("ok"):
            x_res = x_fb
            for raw in _unwrap_rows(x_fb.get("data")):
                lead = _normalize_x_lead(raw)
                if not lead["full_name"] and not lead["handle"]:
                    continue
                if window_secs and lead["created_utc"] > 0 and (now_ts - lead["created_utc"]) > (window_secs + 3600):
                    continue
                lead["matched_query"] = search_q
                lead.pop("created_utc", None)
                leads_out.append(lead)
    return x_res, leads_out


def _run_li_social_subquery(
    search_q: str,
    *,
    tw: str,
    window_secs: int,
    now_ts: float,
    thread_key: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    li_date_map = {"24h": "last-day", "2d": "last-week", "3d": "last-week", "7d": "last-week", "30d": "last-month"}
    li_payload: dict[str, Any] = {"query": search_q}
    if tw in li_date_map:
        li_payload["datePosted"] = li_date_map[tw]
    li_res = call_treg(
        "anyapi.linkedin.search.posts",
        li_payload,
        method="POST",
        extra_headers={"X-Treg-Route-Max-Cost": "0.03"},
        estimated_usd=0.0015,
        thread_key=thread_key,
    )
    leads_out: list[dict[str, Any]] = []
    if li_res.get("ok"):
        for raw in _unwrap_rows(li_res.get("data")):
            lead = _normalize_linkedin_post_lead(raw)
            if not lead["full_name"] and not lead["linkedin_url"]:
                continue
            if window_secs and lead["created_utc"] > 0 and (now_ts - lead["created_utc"]) > (window_secs + 3600):
                continue
            lead["matched_query"] = search_q
            lead.pop("created_utc", None)
            leads_out.append(lead)

    # Automatic waterfall fallback: harvestapi.linkedin.post.search -> treg.web.search
    if not leads_out and not li_res.get("credits_exhausted"):
        li_fb = call_treg(
            "harvestapi.linkedin.post.search",
            {"search": search_q},
            method="GET",
            extra_headers={"X-Treg-Route-Max-Cost": "0.02"},
            estimated_usd=0.003,
            timeout=12,
            thread_key=thread_key,
        )
        if li_fb.get("credits_exhausted"):
            return li_fb, []
        if li_fb.get("ok"):
            li_res = li_fb
            for raw in _unwrap_rows(li_fb.get("data")):
                lead = _normalize_linkedin_post_lead(raw)
                if not lead["full_name"] and not lead["linkedin_url"]:
                    continue
                if window_secs and lead["created_utc"] > 0 and (now_ts - lead["created_utc"]) > (window_secs + 3600):
                    continue
                lead["matched_query"] = search_q
                lead.pop("created_utc", None)
                leads_out.append(lead)
    return li_res, leads_out


def _execute_social_subqueries(
    x_queries: list[str],
    li_queries: list[str],
    *,
    tw: str,
    exclude_replies: bool,
    language: str,
    window_secs: int,
    now_ts: float,
    per_subquery: int,
    thread_key: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str], list[str], float, dict[str, Any] | None]:
    tasks: list[tuple[str, str]] = [("x", sq) for sq in x_queries] + [("linkedin", sq) for sq in li_queries]
    x_raw: list[dict[str, Any]] = []
    li_raw: list[dict[str, Any]] = []
    sources: list[str] = []
    errors: list[str] = []
    total_cost = 0.0
    credits_err: dict[str, Any] | None = None

    def _exec(task: tuple[str, str]) -> tuple[str, dict[str, Any], list[dict[str, Any]]]:
        p_kind, sq = task
        if p_kind == "x":
            res, rows = _run_x_social_subquery(
                sq, exclude_replies=exclude_replies, language=language,
                window_secs=window_secs, now_ts=now_ts, per_subquery=per_subquery, thread_key=thread_key,
            )
        else:
            res, rows = _run_li_social_subquery(sq, tw=tw, window_secs=window_secs, now_ts=now_ts, thread_key=thread_key)
        return p_kind, res, rows

    with ThreadPoolExecutor(max_workers=min(4, max(1, len(tasks)))) as pool:
        for p_kind, res, rows in pool.map(_exec, tasks):
            if res.get("credits_exhausted"):
                credits_err = res
                continue
            if res.get("ok"):
                ep_name = "anyapi.x.search.posts" if p_kind == "x" else "anyapi.linkedin.search.posts"
                if ep_name not in sources:
                    sources.append(ep_name)
                total_cost += float(res.get("actual_cost_usd") or 0.0)
                (x_raw if p_kind == "x" else li_raw).extend(rows)
            else:
                errors.append(f"{'X' if p_kind == 'x' else 'LinkedIn'} search: {res.get('error', 'failed')}")
    return x_raw, li_raw, sources, errors, total_cost, credits_err


def _interleave_social_rows(x_rows: list[dict[str, Any]], li_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    interleaved: list[dict[str, Any]] = []
    for i in range(max(len(x_rows), len(li_rows))):
        if i < len(x_rows):
            interleaved.append(x_rows[i])
        if i < len(li_rows):
            interleaved.append(li_rows[i])
    return interleaved


def _score_and_persist_social_leads(
    *,
    working: list[dict[str, Any]],
    stage1_leads: list[dict[str, Any]],
    active_icp: dict[str, Any] | None,
    icp_slot: str,
    used_clusters: list[str],
    raw_queries: list[str],
    query: str,
    score_leads: bool,
    intent_context: str,
    min_score: int,
    lim: int,
    mark_seen: bool,
    mark_rejected_seen: bool,
    plat: str,
    tw: str,
    append: bool,
    thread_key: str,
) -> tuple[list[dict[str, Any]], dict[str, Any], int]:
    if score_leads and stage1_leads:
        effective_goal = intent_context or (f"Clusters: {', '.join(used_clusters)}" if used_clusters else "; ".join(raw_queries[:4]))
        max_score = max(60, min(150, len(stage1_leads)))
        final_leads, score_meta = score_social_leads_with_llm(
            stage1_leads, icp=active_icp, intent_context=effective_goal,
            min_score=min_score, max_to_score=max_score,
        )
    else:
        final_leads = list(stage1_leads)
        score_meta = {"scored": False, "evaluated": 0, "qualified": len(final_leads), "dropped_by_llm": {}}

    final_leads = final_leads[:lim]
    if mark_seen and working:
        qualified_urls = {str(r.get("post_url") or "") for r in final_leads if r.get("post_url")}
        if final_leads:
            mark_leads_seen(final_leads, icp_slot=icp_slot)
        if mark_rejected_seen:
            non_qual = [r for r in working if str(r.get("post_url") or "") not in qualified_urls]
            if non_qual:
                mark_leads_seen(non_qual, icp_slot=icp_slot, verdict="filtered_out")

    query_label = ", ".join(used_clusters) if used_clusters else ("; ".join(raw_queries[:3]) if raw_queries else query)
    saved_total = len(final_leads)
    if final_leads:
        saved_meta = save_active_list(
            thread_key=thread_key,
            list_name=f"Qualified Social Leads ({len(final_leads)})",
            list_kind="people",
            rows=final_leads,
            source_query=f"[{plat}/{tw}] {query_label}",
            append=append,
        )
        saved_total = int(saved_meta.get("count") or len(final_leads))
    return final_leads, score_meta, saved_total


def _format_social_search_response(
    *,
    plat: str,
    tw: str,
    sources: list[str],
    used_clusters: list[str],
    x_queries: list[str],
    li_queries: list[str],
    raw_fetched_count: int,
    stage1_stats: dict[str, Any],
    score_meta: dict[str, Any],
    final_leads: list[dict[str, Any]],
    saved_total: int,
    total_cost: float,
    errors: list[str],
    credits_err: dict[str, Any] | None,
) -> dict[str, Any]:
    inline_cap = 25
    out: dict[str, Any] = {
        "ok": True,
        "platform": plat,
        "time_window": tw,
        "sources": sources,
        "clusters_used": used_clusters,
        "compiled_queries": {"x": x_queries, "linkedin": li_queries},
        "raw_fetched": raw_fetched_count,
        "filter_stats": stage1_stats,
        "scoring": score_meta,
        "count": len(final_leads),
        "total_saved_in_list": saved_total,
        "has_more_pages": saved_total > inline_cap,
        "csv_recommended": saved_total > 100,
        "x_count": sum(1 for r in final_leads if r.get("platform") == "x"),
        "linkedin_count": sum(1 for r in final_leads if r.get("platform") == "linkedin"),
        "actual_cost_usd": round(total_cost, 5),
        "leads": final_leads[:inline_cap],
        "note": (
            "Qualified leads saved to the active list. Present up to 20 leads inline with clickable "
            "[Name](profile_url) and [Post](post_url), fit score, brief reason, and outreach opener. "
            "Do NOT export a CSV file unless total leads > 100 or the user explicitly asks for a CSV. "
            "Never fabricate URLs."
        ),
    }
    if errors:
        out["warnings"] = errors
    if credits_err is not None:
        out["credits_exhausted"] = True
        out["provider"] = "treg.to"
        out["billing_url"] = TREG_BILLING_URL
    return out


def _has_explicit_social_scope(
    query: str,
    queries: list[str] | None,
    use_icp_clusters: bool,
    cluster_names: list[str] | None,
) -> bool:
    if (query or "").strip() or use_icp_clusters:
        return True
    if queries and any(str(q).strip() for q in queries):
        return True
    return bool(cluster_names and any(str(c).strip() for c in cluster_names))


def _clean_plan_queries(items: list[str], *, allow: bool) -> list[str]:
    if not allow:
        return []
    return [q.strip() for q in items if q.strip()][:6]


def _merge_social_scope_plan(
    plan: Any,
    *,
    has_explicit_scope: bool,
    nl_prompt: str,
    query: str,
    queries: list[str] | None,
    use_icp_clusters: bool,
    cluster_names: list[str] | None,
    platform: str,
    time_window: str,
    intent_context: str,
    verified_only: bool,
    language: str,
) -> tuple[str, list[str] | None, bool, list[str] | None, str, str, str, bool, str, list[str], list[str]]:
    eff_use_clusters = use_icp_clusters or (not has_explicit_scope and bool(plan.use_icp_clusters))
    eff_clusters = cluster_names or (list(plan.cluster_names) if eff_use_clusters and plan.cluster_names else None)
    use_custom_plan_q = not has_explicit_scope and not eff_use_clusters
    eff_intent = (intent_context or "").strip() or plan.intent_context or nl_prompt[:300]
    eff_lang = (language or "").strip() or (plan.language or "").strip()
    return (
        query,
        queries,
        eff_use_clusters,
        eff_clusters,
        platform or plan.platform or "both",
        time_window or plan.time_window or "7d",
        eff_intent,
        verified_only or bool(plan.verified_only),
        eff_lang,
        _clean_plan_queries(plan.x_queries, allow=use_custom_plan_q),
        _clean_plan_queries(plan.linkedin_queries, allow=use_custom_plan_q),
    )


def _resolve_llm_social_scope(
    *,
    user_prompt: str,
    query: str,
    queries: list[str] | None,
    use_icp_clusters: bool,
    cluster_names: list[str] | None,
    platform: str,
    time_window: str,
    intent_context: str,
    verified_only: bool,
    language: str,
    active_icp: dict[str, Any] | None,
) -> tuple[str, list[str] | None, bool, list[str] | None, str, str, str, bool, str, list[str], list[str]]:
    """Use LLM scope planning when user_prompt is supplied or scope is expressed only via natural language."""
    has_explicit_scope = _has_explicit_social_scope(query, queries, use_icp_clusters, cluster_names)
    nl_prompt = (user_prompt or "").strip() or ("" if has_explicit_scope else (intent_context or "").strip())
    default_tuple = (
        query, queries, use_icp_clusters, cluster_names,
        platform or "both", time_window or "7d", intent_context,
        verified_only, language, [], [],
    )
    if not nl_prompt:
        return default_tuple
    plan = build_social_search_scope_with_llm(
        nl_prompt, active_icp=active_icp,
        explicit_platform=platform, explicit_time_window=time_window,
    )
    if plan is None:
        return default_tuple
    return _merge_social_scope_plan(
        plan,
        has_explicit_scope=has_explicit_scope,
        nl_prompt=nl_prompt,
        query=query,
        queries=queries,
        use_icp_clusters=use_icp_clusters,
        cluster_names=cluster_names,
        platform=platform,
        time_window=time_window,
        intent_context=intent_context,
        verified_only=verified_only,
        language=language,
    )


def _merge_llm_compiled_queries(
    plat: str,
    x_queries: list[str],
    li_queries: list[str],
    llm_x_queries: list[str],
    llm_li_queries: list[str],
) -> tuple[list[str], list[str]]:
    if plat in {"both", "x"} and llm_x_queries:
        seen_x = {q.lower() for q in x_queries}
        for q in compile_social_queries(llm_x_queries, platform="x", max_per_platform=6)["x"]:
            if q.lower() not in seen_x and len(x_queries) < 6:
                x_queries.append(q)
                seen_x.add(q.lower())
    if plat in {"both", "linkedin"} and llm_li_queries:
        seen_li = {q.lower() for q in li_queries}
        for q in compile_social_queries(llm_li_queries, platform="linkedin", max_per_platform=6)["linkedin"]:
            if q.lower() not in seen_li and len(li_queries) < 6:
                li_queries.append(q)
                seen_li.add(q.lower())
    return x_queries, li_queries


def _filter_and_dedupe_social_rows(
    x_raw: list[dict[str, Any]],
    li_raw: list[dict[str, Any]],
    *,
    verified_only: bool,
    dedupe_seen: bool,
    seen_lookback_days: int,
    exclude_company_pages: bool,
    exclude_hiring: bool,
    exclude_vendor_bait: bool,
    icp_geos: list[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    deduped_raw = merge_lead_rows([], _interleave_social_rows(x_raw, li_raw))
    dropped_unverified = 0
    if verified_only and deduped_raw:
        before_ver = len(deduped_raw)
        deduped_raw = [r for r in deduped_raw if bool(r.get("verified"))]
        dropped_unverified = before_ver - len(deduped_raw)
    working, dropped_seen = (
        filter_unseen_leads(deduped_raw, lookback_days=seen_lookback_days)
        if dedupe_seen and deduped_raw
        else (deduped_raw, 0)
    )
    stage1_leads, stage1_stats = deterministic_prefilter_leads(
        working,
        exclude_company_pages=exclude_company_pages,
        exclude_hiring=exclude_hiring,
        exclude_vendor_bait=exclude_vendor_bait,
        icp_geos=icp_geos,
    )
    stage1_stats["dropped_seen"] = dropped_seen
    stage1_stats["dropped_unverified"] = dropped_unverified
    return deduped_raw, working, stage1_leads, stage1_stats


def social_search(
    *,
    user_prompt: str = "",
    query: str = "",
    queries: list[str] | None = None,
    use_icp_clusters: bool = False,
    cluster_names: list[str] | None = None,
    platform: str = "",
    time_window: str = "",
    exclude_replies: bool = True,
    exclude_company_pages: bool = True,
    exclude_hiring: bool = True,
    exclude_vendor_bait: bool = True,
    score_leads: bool = True,
    min_score: int = 55,
    intent_context: str = "",
    dedupe_seen: bool = False,
    mark_seen: bool = False,
    mark_rejected_seen: bool = False,
    verified_only: bool = False,
    seen_lookback_days: int = 30,
    append: bool = False,
    language: str = "",
    limit: int = 30,
    thread_key: str = "default",
) -> dict[str, Any]:
    """Search recent posts & active authors on X (Twitter) and/or LinkedIn via treg.to,
    with LLM natural-language scope planning, platform-native query compilation, multi-query batching,
    Stage-1 deterministic noise filtering, optional seen_leads deduplication, and Stage-2 AI scoring.
    """
    active_icp_data = list_icps() or {}
    active_icp = active_icp_data.get("active_icp") if isinstance(active_icp_data, dict) else None
    icp_slot = str((active_icp or {}).get("slot_id") or "")
    icp_geos = list((active_icp or {}).get("geos") or []) if isinstance(active_icp, dict) else []

    (
        query, queries, use_icp_clusters, cluster_names,
        eff_platform, eff_tw, intent_context,
        verified_only, language, llm_x_queries, llm_li_queries,
    ) = _resolve_llm_social_scope(
        user_prompt=user_prompt, query=query, queries=queries,
        use_icp_clusters=use_icp_clusters, cluster_names=cluster_names,
        platform=platform, time_window=time_window, intent_context=intent_context,
        verified_only=verified_only, language=language, active_icp=active_icp,
    )
    plat, tw = _normalize_social_params(eff_platform, eff_tw)

    raw_queries, x_queries, li_queries, used_clusters = _compile_social_query_plan(
        query=query, queries=queries, use_icp_clusters=use_icp_clusters,
        cluster_names=cluster_names, active_icp=active_icp, plat=plat,
    )
    x_queries, li_queries = _merge_llm_compiled_queries(plat, x_queries, li_queries, llm_x_queries, llm_li_queries)
    if not x_queries and not li_queries:
        return {
            "ok": False,
            "error": (
                "Missing search scope. Provide user_prompt, query/queries, or use_icp_clusters=true "
                "(with platform and time_window) so the right posts are searched."
            ),
        }

    lim = max(1, min(150, int(limit or 30)))
    window_secs = {"24h": 86400, "2d": 2 * 86400, "3d": 3 * 86400, "7d": 7 * 86400, "30d": 30 * 86400}.get(tw, 0)
    x_raw, li_raw, sources, errors, total_cost, credits_err = _execute_social_subqueries(
        x_queries, li_queries, tw=tw, exclude_replies=exclude_replies, language=language,
        window_secs=window_secs, now_ts=time.time(), per_subquery=max(15, min(40, lim)), thread_key=thread_key,
    )
    if credits_err is not None and not x_raw and not li_raw:
        return credits_err
    if not sources and errors:
        return {"ok": False, "error": "; ".join(errors)}

    deduped_raw, working, stage1_leads, stage1_stats = _filter_and_dedupe_social_rows(
        x_raw,
        li_raw,
        verified_only=verified_only,
        dedupe_seen=dedupe_seen,
        seen_lookback_days=seen_lookback_days,
        exclude_company_pages=exclude_company_pages,
        exclude_hiring=exclude_hiring,
        exclude_vendor_bait=exclude_vendor_bait,
        icp_geos=icp_geos,
    )
    final_leads, score_meta, saved_total = _score_and_persist_social_leads(
        working=working, stage1_leads=stage1_leads, active_icp=active_icp, icp_slot=icp_slot,
        used_clusters=used_clusters, raw_queries=raw_queries or llm_x_queries or llm_li_queries,
        query=query or user_prompt[:120],
        score_leads=score_leads, intent_context=intent_context, min_score=min_score,
        lim=lim, mark_seen=mark_seen, mark_rejected_seen=mark_rejected_seen,
        plat=plat, tw=tw, append=append, thread_key=thread_key,
    )
    return _format_social_search_response(
        plat=plat, tw=tw, sources=sources, used_clusters=used_clusters,
        x_queries=x_queries, li_queries=li_queries, raw_fetched_count=len(deduped_raw),
        stage1_stats=stage1_stats, score_meta=score_meta, final_leads=final_leads,
        saved_total=saved_total, total_cost=total_cost, errors=errors, credits_err=credits_err,
    )
