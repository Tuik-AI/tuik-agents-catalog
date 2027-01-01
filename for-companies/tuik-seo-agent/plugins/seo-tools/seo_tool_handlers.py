"""Tool handler implementations for all 16 Tuik SEO Agent tools.

Integrates ``seo_store``, ``seo_card_renderer``, ``seo_constants``, and
``@treg-client-builder``'s ``seo_treg_client``, ``seo_analyzers``, and
``seo_http_utils``.

Non-negotiable design rules:
- ZERO default spending caps (unlimited unless user explicitly configures one).
- Plain-English Simple Mode by default (``ux_mode='simple'``) with 3-beat findings
  and optional ``pro_details`` for technical users.
- All untrusted external web/social snippets are sanitized and wrapped in
  ``<untrusted_web_data>`` envelopes, and every JSON output is scrubbed of secrets.
"""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime, timedelta
import hashlib
import json
import logging
import re
import sys
from typing import Any
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

import seo_analyzers as _analyzers
from seo_card_renderer import (
    render_ai_visibility_card,
    render_growth_scorecard,
    render_growth_trend_card,
)
from seo_constants import (
    AI_ENGINES,
    AI_REFERRAL_REGEX,
    BUYER_QUERY_TEMPLATES,
    CACHE_TTLS_S,
    DEFAULT_AI_ENGINES,
    DEFAULT_UX_MODE,
    GROWTH_PILLAR_META,
    HIGH_INTENT_PHRASES,
    STARTER_DIRECTORY_WAVES,
    VERIFIED_TREG_TOOLS,
    classify_page_type,
    health_dot_and_band,
)
import seo_http_utils as _http
from seo_store import (
    SeoStore,
    current_week_iso,
    get_store,
    normalize_domain,
)
import seo_treg_client as _treg


# ----------------------------------------------------------------------
# Shared Helpers
# ----------------------------------------------------------------------
_SESSION_ID_RE = re.compile(r"^\d{8}_\d{6}_[0-9a-f]+$", re.IGNORECASE)


def _is_numeric_chat_id(val: str) -> bool:
    s = (val or "").strip()
    return bool(s and s.lstrip("-").isdigit())


def _chat_id_from(args: dict[str, Any], kwargs: dict[str, Any]) -> str:
    """Resolve a stable numeric Telegram chat_id; never store a Hermes session_id in seo.db."""
    for raw in (args.get("chat_id"), kwargs.get("chat_id"), kwargs.get("thread_key")):
        s = str(raw or "").strip()
        if _is_numeric_chat_id(s):
            return s
        if ":telegram:" in s:
            tail = s.rsplit(":", 1)[-1].strip()
            if _is_numeric_chat_id(tail):
                return tail

    # Fall back to active chat map maintained by seo-telegram runtime (if loaded)
    sess = str(kwargs.get("session_id") or kwargs.get("session_key") or "").strip()
    for mod in list(sys.modules.values()):
        mname = getattr(mod, "__name__", "")
        if mname.endswith("._runtime") and hasattr(mod, "ACTIVE_CHAT_BY_SESSION") and hasattr(mod, "LAST_ACTIVE_CHAT_ID"):
            mapped = str(getattr(mod, "ACTIVE_CHAT_BY_SESSION", {}).get(sess) or "").strip()
            if _is_numeric_chat_id(mapped):
                return mapped
            last_cid = str(getattr(mod, "LAST_ACTIVE_CHAT_ID", "") or "").strip()
            if _is_numeric_chat_id(last_cid):
                return last_cid

    for raw in (args.get("chat_id"), kwargs.get("chat_id"), kwargs.get("thread_key")):
        s = str(raw or "").strip()
        if s and not _SESSION_ID_RE.match(s):
            return s
    return "default"


def _json_out(payload: dict[str, Any]) -> str:
    scrub_fn = getattr(_http, "scrub_live_secrets", None)
    safe = scrub_fn(payload) if callable(scrub_fn) else payload
    return json.dumps(safe, indent=2, ensure_ascii=False)


def _sanitize(text: Any, max_len: int = 1200) -> str:
    raw = str(text or "")
    fn = getattr(_http, "sanitize_untrusted_text", None)
    if callable(fn):
        return str(fn(raw, max_len=max_len))
    return " ".join(raw.split())[:max_len]


def _wrap_untrusted(text: Any, source: str, max_len: int = 2000) -> str:
    clean = _sanitize(text, max_len=max_len)
    fn = getattr(_http, "wrap_untrusted_envelope", None)
    if callable(fn):
        return str(fn(clean, source))
    return f'<untrusted_web_data source="{source}" trust="none">{clean}</untrusted_web_data>'


def _validate_url(url: str) -> str:
    fn = getattr(_http, "validate_public_http_url", None)
    if callable(fn):
        return str(fn(url))
    u = (url or "").strip()
    if not u.startswith(("http://", "https://")):
        u = f"https://{u}"
    return u


def _resolve_project_and_mode(
    store: SeoStore, args: dict[str, Any], kwargs: dict[str, Any]
) -> tuple[dict[str, Any] | None, str, str]:
    chat_id = _chat_id_from(args, kwargs)
    override_mode = str(args.get("ux_mode") or "").strip().lower()
    ux_mode = override_mode if override_mode in ("simple", "pro") else store.get_ux_mode(chat_id)
    proj = store.get_project(args.get("project_ref") or args.get("domain"), chat_id=chat_id)
    return proj, ux_mode, chat_id


def _extract_treg_payload(resp: dict[str, Any]) -> Any:
    """Safely unwrap common treg.to response shapes (including Crawl4AI nested data envelopes)."""
    if not isinstance(resp, dict):
        return resp
    val: Any = resp
    for key in ("data", "rows", "result", "body", "payload"):
        if key in resp and resp[key] is not None:
            val = resp[key]
            break
    if isinstance(val, dict) and isinstance(val.get("data"), (dict, list)) and any(
        k in val for k in ("request_id", "tool", "took_ms", "usage")
    ):
        return val["data"]
    return val


def _extract_html_and_text(resp: dict[str, Any]) -> tuple[str, str, int]:
    """Extract (html, text_or_markdown, http_status) from litescrape or crawl4ai responses."""
    if not isinstance(resp, dict) or not resp.get("ok", True):
        return "", "", int(resp.get("status") or 0) if isinstance(resp, dict) else 0
    status = int(resp.get("status") or resp.get("http_status") or resp.get("status_code") or 200)
    data = _extract_treg_payload(resp)
    if isinstance(data, list) and data:
        data = data[0]
    if isinstance(data, str):
        return data, data, status
    if not isinstance(data, dict):
        return "", "", status
    status = int(data.get("target_status") or data.get("status_code") or data.get("status") or status or 200)
    html = str(
        data.get("html")
        or data.get("raw_html")
        or data.get("rawHtml")
        or data.get("cleaned_html")
        or data.get("body")
        or data.get("content")
        or ""
    )
    text = str(
        data.get("markdown")
        or data.get("md")
        or data.get("text")
        or data.get("extracted_content")
        or ""
    )
    return html, text, status


def _extract_rows_list(resp: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize diverse treg.to list responses (preferring seo_treg_client's unwrapped rows)."""
    if isinstance(resp, dict):
        pre = resp.get("rows")
        if isinstance(pre, list) and pre:
            return [x for x in pre if isinstance(x, dict)]
        unwrap_fn = getattr(_treg, "unwrap_treg_rows", None)
        if callable(unwrap_fn) and resp.get("data") is not None:
            unwrapped = unwrap_fn(resp.get("data"))
            if unwrapped:
                return unwrapped
    data = _extract_treg_payload(resp)
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        for key in (
            "organic",
            "results",
            "items",
            "posts",
            "tweets",
            "videos",
            "stories",
            "comments",
            "urls",
            "links",
            "keywords",
            "competitors",
            "rows",
            "mentions",
            "data",
        ):
            val = data.get(key)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
    return []


def _extract_text_from_ai_response(resp: dict[str, Any]) -> tuple[str, list[str]]:
    """Extract (answer_text, cited_urls) from Cloro / Crawl4AI / DataForSEO / Perplexity responses."""
    data = _extract_treg_payload(resp)
    if isinstance(data, list) and data:
        data = data[0]
    text_parts: list[str] = []
    urls: list[str] = []

    def _collect_urls(obj: Any) -> None:
        if isinstance(obj, str):
            for match in re.findall(r"https?://[^\s)\"'<>]+", obj):
                urls.append(match.rstrip(".,;:"))
        elif isinstance(obj, list):
            for item in obj:
                _collect_urls(item)
        elif isinstance(obj, dict):
            for k in ("url", "link", "href", "source_url"):
                if isinstance(obj.get(k), str) and obj[k].startswith(("http://", "https://")):
                    urls.append(obj[k])
            for k in ("citations", "sources", "references", "links", "annotations", "search_results"):
                if k in obj:
                    _collect_urls(obj[k])

    if isinstance(data, str):
        text_parts.append(data)
        _collect_urls(data)
    elif isinstance(data, dict):
        # DataForSEO AI optimization nested tasks
        if isinstance(data.get("tasks"), list):
            for task in data["tasks"]:
                if not isinstance(task, dict):
                    continue
                for res in (task.get("result") or []):
                    if not isinstance(res, dict):
                        continue
                    for k in ("markdown", "answer", "text", "response"):
                        if isinstance(res.get(k), str):
                            text_parts.append(res[k])
                    for item in (res.get("items") or []):
                        if isinstance(item, dict):
                            for sec in (item.get("sections") or []):
                                if isinstance(sec, dict) and sec.get("text"):
                                    text_parts.append(str(sec["text"]))
                                    _collect_urls(sec.get("annotations"))
                            if item.get("text"):
                                text_parts.append(str(item["text"]))
                            _collect_urls(item)
                    _collect_urls(res)
        for k in ("answer", "response", "markdown", "text", "content", "ai_overview", "summary"):
            val = data.get(k)
            if isinstance(val, str) and val.strip():
                text_parts.append(val)
            elif isinstance(val, dict) and val.get("text"):
                text_parts.append(str(val["text"]))
        _collect_urls(data)

    answer_text = "\n".join(p for p in text_parts if p).strip()
    dedup_urls = list(dict.fromkeys(u for u in urls if u))
    return answer_text, dedup_urls


def _build_3beat_findings(
    page_analysis: dict[str, Any],
    aeo_score: dict[str, Any],
    slop_res: dict[str, Any],
    ux_mode: str = DEFAULT_UX_MODE,
) -> list[dict[str, Any]]:
    """Convert raw analyzer findings into crisp 3-beat Plain-English (+ optional Pro) items."""
    findings: list[dict[str, Any]] = []

    # Reuse structured Plain-English + Pro issues directly from seo_analyzers.analyze_page_html
    for iss in (page_analysis.get("issues") or []):
        if not isinstance(iss, dict):
            continue
        sev_raw = str(iss.get("severity") or "info").lower()
        sev = "red" if sev_raw == "critical" else ("yellow" if sev_raw == "warning" else "blue")
        badge = str(iss.get("status_emoji") or ("🔴" if sev == "red" else ("🟡" if sev == "yellow" else "🔵")))
        entry: dict[str, Any] = {
            "severity": sev,
            "badge": badge,
            "what_we_found": str(iss.get("plain_title") or ""),
            "why_it_costs_visitors": str(iss.get("plain_why") or ""),
            "two_minute_fix": str(iss.get("plain_fix") or ""),
        }
        if ux_mode == "pro" and iss.get("pro_detail"):
            entry["pro_detail"] = str(iss["pro_detail"])
        if entry["what_we_found"]:
            findings.append(entry)

    slop_count = int(slop_res.get("total_hits") or 0)
    if slop_count >= 5:
        slop_entry: dict[str, Any] = {
            "severity": "yellow",
            "badge": "🟡",
            "what_we_found": f"This page reads a bit robotic ({slop_count} generic AI phrasing tells spotted).",
            "why_it_costs_visitors": "Generic buzzwords make buyers distrust the page and leave before signing up.",
            "two_minute_fix": "Replace vague buzzwords and long dashes with plain, specific numbers and real customer benefits.",
        }
        if ux_mode == "pro":
            slop_entry["pro_detail"] = str(slop_res.get("plain_summary") or f"{slop_count} slop hits")
        findings.append(slop_entry)

    if not findings:
        ok_entry: dict[str, Any] = {
            "severity": "green",
            "badge": "🟢",
            "what_we_found": "Solid fundamentals: Google and AI assistants can read this page cleanly.",
            "why_it_costs_visitors": "Your technical basics aren't holding you back, so your biggest gains now come from comparison pages, better click-worthy titles, and web mentions.",
            "two_minute_fix": "Run an AI visibility check or rewrite titles on pages with low clicks to grow faster.",
        }
        if ux_mode == "pro":
            ok_entry["pro_detail"] = "All primary technical, SSR parity, title, H1, and schema checks passed."
        findings.append(ok_entry)

    return findings[: (8 if ux_mode == "pro" else 6)]


# ----------------------------------------------------------------------
# Growth Score Computation Helper (shared across tools)
# ----------------------------------------------------------------------
def compute_growth_score_for_project(
    store: SeoStore, project_id: int, *, week_iso: str | None = None
) -> dict[str, Any]:
    """Deterministically compute all 4 pillars (25 pts each = 0-100) and persist."""
    proj = store.get_project(project_id=project_id)
    if not proj:
        return {"ok": False, "error": "Project not found."}

    pages = store.list_crawled_pages(project_id, limit=200)
    missions = store.list_missions(project_id, limit=200)
    vault = store.get_vault_stats(project_id)
    ai_sum = store.get_ai_visibility_summary(project_id, days=30)
    serps = store.get_latest_serp_snapshots(project_id, limit=200)

    # 1. Site Health (0-25)
    if pages:
        page_scores: list[float] = []
        for pg in pages:
            pts = 0.0
            status = pg.get("http_status")
            if status is None or (200 <= int(status) < 300):
                pts += 5.0
            if int(pg.get("is_indexable") or 0) == 1:
                pts += 4.0
            ssr = pg.get("ssr_parity_ratio")
            if ssr is None or float(ssr) >= 0.7:
                pts += 5.0
            elif float(ssr) >= 0.45:
                pts += 2.5
            if int(pg.get("h1_count") or 0) == 1:
                pts += 3.0
            t_chars = int(pg.get("title_chars") or 0)
            t_px = int(pg.get("title_pixel_est") or 0)
            if 25 <= t_chars <= 60 and (t_px == 0 or t_px <= 580):
                pts += 3.0
            elif t_chars > 0:
                pts += 1.5
            if pg.get("jsonld_types"):
                pts += 2.5
            if int(pg.get("slop_hits_count") or 0) <= 2:
                pts += 2.5
            elif int(pg.get("slop_hits_count") or 0) <= 6:
                pts += 1.0
            page_scores.append(min(25.0, pts))
        tech_health_25 = round(sum(page_scores) / len(page_scores), 2)
    else:
        tech_health_25 = 0.0

    # 2. Work Shipped (0-25)
    verified_cnt = int(vault.get("verified_live") or 0)
    shipped_cnt = int(vault.get("wins_shipped") or 0)
    streak = int(proj.get("streak_weeks") or 0)
    vs_pages = sum(1 for p in pages if p.get("page_type") == "vs")
    money_pages = [p for p in pages if p.get("page_type") in ("money", "vs")]
    linked_money = sum(1 for p in money_pages if int(p.get("contextual_inlinks") or 0) >= 2)
    link_bonus = 4.0 * (linked_money / len(money_pages)) if money_pages else 0.0
    ship_velocity_25 = round(
        min(
            25.0,
            min(12.0, verified_cnt * 3.0 + max(0, shipped_cnt - verified_cnt) * 1.0)
            + min(5.0, streak * 1.25)
            + min(4.0, vs_pages * 2.0)
            + link_bonus,
        ),
        2,
    )

    # 3. AI & Web Mentions (0-25)
    mention_pct = float(ai_sum.get("mention_pct") or 0.0)
    cited_pct = float(ai_sum.get("cited_pct") or 0.0)
    threads_answered = int(vault.get("buyer_threads_answered") or 0)
    dirs_live = int(vault.get("directories_live") or 0)
    ai_pts = min(14.0, (mention_pct / 100.0) * 8.0 + (cited_pct / 100.0) * 6.0)
    community_pts = min(6.0, threads_answered * 1.5)
    dir_pts = min(5.0, dirs_live * 1.0)
    offsite_aeo_25 = round(min(25.0, ai_pts + community_pts + dir_pts), 2)

    # 4. Search Growth (0-25)
    top3 = sum(1 for s in serps if s.get("rank_position") is not None and int(s["rank_position"]) <= 3)
    page1 = sum(1 for s in serps if s.get("rank_position") is not None and int(s["rank_position"]) <= 10)
    top20 = sum(1 for s in serps if s.get("rank_position") is not None and int(s["rank_position"]) <= 20)
    aio_cited = sum(1 for s in serps if int(s.get("cited_in_aio") or 0) == 1)
    gsc_clicks = sum(int(s.get("gsc_clicks_28d") or 0) for s in serps)
    indexed_pages = sum(1 for p in pages if int(p.get("is_indexable") or 0) == 1 and (p.get("http_status") or 200) == 200)
    search_traction_25 = round(
        min(
            25.0,
            min(5.0, indexed_pages * 0.5)
            + min(8.0, top3 * 2.5 + max(0, page1 - top3) * 1.2 + max(0, top20 - page1) * 0.5)
            + min(5.0, aio_cited * 2.5)
            + min(7.0, (gsc_clicks / 50.0) * 3.5 if gsc_clicks > 0 else 0.0),
        ),
        2,
    )

    total_score = int(round(tech_health_25 + ship_velocity_25 + offsite_aeo_25 + search_traction_25))
    wk = week_iso or current_week_iso()
    saved = store.save_momentum_score(
        project_id,
        total_score=total_score,
        tech_health_25=tech_health_25,
        ship_velocity_25=ship_velocity_25,
        offsite_aeo_25=offsite_aeo_25,
        search_traction_25=search_traction_25,
        week_iso=wk,
        assets_verified=verified_cnt,
        ai_mention_share=mention_pct,
        ai_citation_share=cited_pct,
    )
    latest = store.get_latest_momentum(project_id) or saved
    pillars_out = []
    for key, val in (
        ("site_health", tech_health_25),
        ("work_shipped", ship_velocity_25),
        ("ai_web_mentions", offsite_aeo_25),
        ("search_growth", search_traction_25),
    ):
        dot, band = health_dot_and_band(val / 25.0)
        meta = GROWTH_PILLAR_META[key]
        pillars_out.append(
            {
                "key": key,
                "simple_label": meta["simple_label"],
                "pro_label": meta["pro_label"],
                "score": val,
                "max": 25,
                "badge": dot,
                "band": band,
            }
        )
    return {
        "ok": True,
        "week_iso": wk,
        "total_score": total_score,
        "delta_score": int(latest.get("delta_score") or 0),
        "streak_weeks": streak,
        "pillars": pillars_out,
        "vault": vault,
        "snapshot": latest,
        "missions_total": len(missions),
    }


# ----------------------------------------------------------------------
# 1. seo_manage_project
# ----------------------------------------------------------------------
def handle_manage_project(args: dict[str, Any], **kwargs: Any) -> str:
    store = get_store()
    action = str(args.get("action") or "list").strip().lower()
    chat_id = _chat_id_from(args, kwargs)

    if action == "list":
        projects = store.list_projects()
        active = store.get_project(chat_id=chat_id)
        ux_mode = store.get_ux_mode(chat_id)
        return _json_out(
            {
                "ok": True,
                "ux_mode": ux_mode,
                "active_project": active,
                "projects": projects,
                "count": len(projects),
            }
        )

    if action == "set_mode":
        desired = str(args.get("ux_mode") or DEFAULT_UX_MODE).strip().lower()
        if desired not in ("simple", "pro"):
            return _json_out({"ok": False, "error": "ux_mode must be 'simple' or 'pro'."})
        state = store.set_ux_mode(chat_id, desired)
        return _json_out(
            {
                "ok": True,
                "ux_mode": state["ux_mode"],
                "message": (
                    "Switched to Plain-English Simple Mode."
                    if state["ux_mode"] == "simple"
                    else "Switched to Pro / Technical Mode."
                ),
            }
        )

    if action == "add":
        raw_domain = str(args.get("domain") or args.get("base_url") or "").strip()
        if not raw_domain:
            return _json_out({"ok": False, "error": "Please provide a website domain (for example example.com)."})
        norm_dom = normalize_domain(raw_domain)
        base_url = str(args.get("base_url") or f"https://{norm_dom}")
        try:
            validated_url = _validate_url(base_url)
        except Exception as exc:
            return _json_out({"ok": False, "error": f"Invalid public website URL: {exc}"})

        # ZERO DEFAULT SPENDING CAPS: only store a cap if explicitly passed and positive!
        budget_arg = args.get("daily_budget_usd")
        clear_cap = bool(args.get("clear_daily_budget", False))
        proj = store.add_or_update_project(
            norm_dom,
            name=str(args.get("name") or ""),
            base_url=validated_url,
            telegram_chat_id=chat_id if chat_id != "default" else None,
            language=str(args.get("language") or "en"),
            country_code=str(args.get("country_code") or "US"),
            cadence_mode=str(args.get("cadence_mode") or "standard"),
            daily_budget_usd=float(budget_arg) if budget_arg is not None else None,
            clear_daily_budget=clear_cap,
            brand_facts=args.get("brand_facts") if isinstance(args.get("brand_facts"), dict) else None,
            set_active=True,
            chat_id=chat_id,
        )
        added_comps = []
        if args.get("competitor_domain"):
            added_comps.append(
                store.add_competitor(
                    int(proj["id"]),
                    str(args["competitor_domain"]),
                    name=str(args.get("competitor_name") or ""),
                )
            )
        added_kws = []
        for kw in (args.get("keywords") or []):
            if str(kw).strip():
                added_kws.append(store.upsert_keyword(int(proj["id"]), str(kw)))
        if args.get("ux_mode") in ("simple", "pro"):
            store.set_ux_mode(chat_id, str(args["ux_mode"]))
        return _json_out(
            {
                "ok": True,
                "project": proj,
                "competitors_added": added_comps,
                "keywords_added": added_kws,
                "ux_mode": store.get_ux_mode(chat_id),
                "spending_cap": proj.get("daily_budget_usd"),  # None = unlimited
            }
        )

    if action == "switch":
        ref = args.get("project_ref") or args.get("domain") or args.get("name")
        if not ref:
            return _json_out({"ok": False, "error": "Please specify which site to switch to."})
        proj = store.switch_active_project(str(ref), chat_id=chat_id)
        if not proj:
            return _json_out({"ok": False, "error": f"Site '{ref}' not found.", "projects": store.list_projects()})
        return _json_out({"ok": True, "active_project": proj, "ux_mode": store.get_ux_mode(chat_id)})

    # Actions requiring a resolved project
    proj = store.get_project(args.get("project_ref") or args.get("domain"), chat_id=chat_id)
    if not proj:
        return _json_out({"ok": False, "error": "No website is configured yet. Add a website first."})
    pid = int(proj["id"])

    if action == "delete":
        deleted = store.delete_project(pid)
        return _json_out({"ok": deleted, "deleted_project": proj["domain"]})

    if action == "set_budget":
        clear_cap = bool(args.get("clear_daily_budget", False))
        raw_cap = args.get("daily_budget_usd")
        val = None if (clear_cap or raw_cap is None or float(raw_cap) <= 0) else float(raw_cap)
        updated = store.update_project_fields(pid, daily_budget_usd=val)
        return _json_out(
            {
                "ok": True,
                "project": updated,
                "daily_budget_usd": updated.get("daily_budget_usd") if updated else None,
                "message": (
                    "Daily spending cap removed (unlimited)."
                    if val is None
                    else f"Optional daily spending limit set to ${val:.2f}/day."
                ),
            }
        )

    if action == "pause":
        updated = store.update_project_fields(pid, paused_until_utc=args.get("paused_until_utc"))
        return _json_out({"ok": True, "project": updated})

    if action == "update":
        fields: dict[str, Any] = {}
        for key in ("name", "base_url", "language", "country_code", "cadence_mode", "brand_facts", "paused_until_utc"):
            if key in args and args[key] is not None:
                fields[key] = args[key]
        if args.get("clear_daily_budget"):
            fields["daily_budget_usd"] = None
        elif "daily_budget_usd" in args:
            fields["daily_budget_usd"] = args["daily_budget_usd"]
        updated = store.update_project_fields(pid, **fields)
        if args.get("ux_mode") in ("simple", "pro"):
            store.set_ux_mode(chat_id, str(args["ux_mode"]))
        return _json_out({"ok": True, "project": updated, "ux_mode": store.get_ux_mode(chat_id)})

    if action == "add_competitor":
        cdom = str(args.get("competitor_domain") or "").strip()
        if not cdom:
            return _json_out({"ok": False, "error": "competitor_domain is required."})
        try:
            _validate_url(f"https://{normalize_domain(cdom)}")
        except Exception as exc:
            return _json_out({"ok": False, "error": f"Invalid competitor domain: {exc}"})
        comp = store.add_competitor(pid, cdom, name=str(args.get("competitor_name") or ""))
        return _json_out({"ok": True, "competitor": comp, "competitors": store.list_competitors(pid)})

    if action == "remove_competitor":
        cdom = str(args.get("competitor_domain") or args.get("competitor_name") or "").strip()
        if not cdom:
            return _json_out({"ok": False, "error": "competitor_domain or competitor_name is required."})
        removed = store.remove_competitor(pid, cdom)
        return _json_out({"ok": removed, "competitors": store.list_competitors(pid)})

    if action == "add_keywords":
        kws = [str(k).strip() for k in (args.get("keywords") or []) if str(k).strip()]
        if not kws:
            return _json_out({"ok": False, "error": "Provide a non-empty keywords list."})
        saved = [store.upsert_keyword(pid, kw) for kw in kws]
        return _json_out({"ok": True, "added_count": len(saved), "keywords": saved})

    return _json_out({"ok": False, "error": f"Unknown action: {action}"})


# ----------------------------------------------------------------------
# 2. seo_get_project_state
# ----------------------------------------------------------------------
def handle_get_project_state(args: dict[str, Any], **kwargs: Any) -> str:
    store = get_store()
    proj, ux_mode, chat_id = _resolve_project_and_mode(store, args, kwargs)
    if not proj:
        return _json_out(
            {
                "ok": True,
                "configured": False,
                "ux_mode": ux_mode,
                "projects": store.list_projects(),
                "message": "No website saved yet. Share your website URL to run your 60-second Website Checkup.",
            }
        )
    pid = int(proj["id"])
    oauth_status: dict[str, Any] = {
        "gsc_connected": bool(proj.get("gsc_site_url")),
        "ga4_connected": bool(proj.get("ga4_property_id")),
        "gsc_site_url": proj.get("gsc_site_url"),
        "ga4_property_id": proj.get("ga4_property_id"),
        "end_user_id": proj.get("treg_end_user_id"),
    }
    return _json_out(
        {
            "ok": True,
            "configured": True,
            "ux_mode": ux_mode,
            "project": proj,
            "competitors": store.list_competitors(pid),
            "tracked_keywords": store.list_keywords(pid, limit=30),
            "recent_pages": store.list_crawled_pages(pid, limit=15),
            "recent_diffs": store.list_page_diffs(pid, limit=10),
            "active_missions": store.list_missions(pid, status="active", limit=5),
            "recent_missions": store.list_missions(pid, limit=10),
            "due_checkbacks": store.get_due_checkbacks(pid),
            "vault_stats": store.get_vault_stats(pid),
            "latest_growth_score": store.get_latest_momentum(pid),
            "ai_visibility_summary": store.get_ai_visibility_summary(pid, days=30),
            "buyer_opportunities_open": store.list_buyer_opportunities(pid, status="new", limit=10),
            "directories": store.list_directory_submissions(pid),
            "spend_summary": store.get_spend_summary(pid, days=7),
            "google_oauth": oauth_status,
            "all_projects_count": len(store.list_projects()),
        }
    )


# ----------------------------------------------------------------------
# 3. seo_checkup_url
# ----------------------------------------------------------------------
def handle_checkup_url(args: dict[str, Any], **kwargs: Any) -> str:
    store = get_store()
    proj, ux_mode, _chat_id = _resolve_project_and_mode(store, args, kwargs)
    raw_url = str(args.get("url") or (proj["base_url"] if proj else "")).strip()
    if not raw_url:
        return _json_out({"ok": False, "error": "Please provide a website URL to check."})
    try:
        url = _validate_url(raw_url)
    except Exception as exc:
        return _json_out({"ok": False, "error": f"Blocked unsafe or invalid URL: {exc}"})

    pid = int(proj["id"]) if proj else None
    force = bool(args.get("force_refresh", False))
    ttl = 0 if force else CACHE_TTLS_S["crawl"]

    # Step 1: Raw HTML fetch (what basic search/AI bots see without JavaScript)
    raw_resp = _treg.call_treg(
        VERIFIED_TREG_TOOLS["fetch"]["raw_or_js"],
        {"url": url, "engine": "curl", "respond_with": "html"},
        store=store,
        project_id=pid,
        cache_ttl_s=ttl,
        force_refresh=force,
    )
    raw_html, raw_text, http_status = _extract_html_and_text(raw_resp)

    # Step 2: Rendered JS HTML + clean text via crawl4ai.web.scrape
    js_resp = _treg.call_treg(
        VERIFIED_TREG_TOOLS["fetch"]["scrape"],
        {"url": url, "format": "both"},
        store=store,
        project_id=pid,
        cache_ttl_s=ttl,
        force_refresh=force,
    )
    js_html, js_text, js_status = _extract_html_and_text(js_resp)
    if not js_html:
        # Fallback to litescrape browser mode
        js_resp_b = _treg.call_treg(
            VERIFIED_TREG_TOOLS["fetch"]["raw_or_js"],
            {"url": url, "engine": "browser", "respond_with": "html"},
            store=store,
            project_id=pid,
            cache_ttl_s=ttl,
            force_refresh=force,
        )
        js_html, b_text, b_status = _extract_html_and_text(js_resp_b)
        js_text = js_text or b_text
        js_status = js_status or b_status

    if not raw_html and not js_html:
        err_msg = (
            raw_resp.get("message")
            or js_resp.get("message")
            or raw_resp.get("error")
            or "Could not fetch page HTML."
        )
        return _json_out({"ok": False, "url": url, "error": str(err_msg)})

    effective_status = http_status or js_status or 200
    page_analysis = _analyzers.analyze_page_html(url, raw_html or js_html, js_html=js_html)
    plain_body = _sanitize(
        js_text or raw_text or page_analysis.get("body_text_excerpt") or "", max_len=12000
    )
    aeo_readiness = _analyzers.score_aeo_readiness(page_analysis, plain_body)
    slop_report = _analyzers.lint_ai_slop(plain_body)

    # Optional Lighthouse mobile audit
    lh_metrics: dict[str, Any] = {}
    if bool(args.get("include_lighthouse", False)):
        lh_resp = _treg.call_treg(
            VERIFIED_TREG_TOOLS["fetch"]["lighthouse"],
            [{"url": url, "for_mobile": True}],
            store=store,
            project_id=pid,
            cache_ttl_s=ttl,
            force_refresh=force,
        )
        lh_rows = _extract_rows_list(lh_resp)
        if lh_rows:
            item = lh_rows[0]
            cats = item.get("categories") or {}
            audits = item.get("audits") or {}
            perf = (cats.get("performance") or {}).get("score")
            seo_sc = (cats.get("seo") or {}).get("score")
            lcp = (audits.get("largest-contentful-paint") or {}).get("numericValue")
            cls = (audits.get("cumulative-layout-shift") or {}).get("numericValue")
            lh_metrics = {
                "lighthouse_perf": round(float(perf) * 100.0, 1) if perf is not None else None,
                "lighthouse_seo": round(float(seo_sc) * 100.0, 1) if seo_sc is not None else None,
                "lcp_ms": round(float(lcp), 1) if lcp is not None else None,
                "cls_score": round(float(cls), 4) if cls is not None else None,
            }

    title_text = _sanitize(page_analysis.get("title") or page_analysis.get("title_text") or "", max_len=240)
    h1_text = _sanitize(page_analysis.get("h1_text") or page_analysis.get("h1") or "", max_len=240)
    meta_desc = _sanitize(page_analysis.get("meta_description") or page_analysis.get("meta_desc") or "", max_len=400)
    title_px = int(
        page_analysis.get("title_px")
        or page_analysis.get("title_pixel_est")
        or (_analyzers.estimate_title_px(title_text) if title_text else 0)
    )
    ssr_info = page_analysis.get("ssr_parity") if isinstance(page_analysis.get("ssr_parity"), dict) else {}
    ssr_ratio = ssr_info.get("ssr_word_ratio") if ssr_info.get("checked") else None
    if ssr_ratio is None and raw_html and js_html:
        ssr_ratio = round(min(1.0, len(raw_html) / max(1, len(js_html))), 3)

    slop_hits = int(slop_report.get("total_hits") or 0)
    content_hash = hashlib.sha256((js_html or raw_html).encode("utf-8", errors="ignore")).hexdigest()[:24]

    if pid is not None:
        store.upsert_crawled_page(
            pid,
            url,
            {
                "page_type": classify_page_type(url),
                "http_status": effective_status,
                "raw_html_chars": len(raw_html),
                "js_html_chars": len(js_html),
                "ssr_parity_ratio": ssr_ratio,
                "title_text": title_text,
                "title_chars": len(title_text),
                "title_pixel_est": title_px,
                "meta_desc": meta_desc,
                "h1_count": int(page_analysis.get("h1_count") or 0),
                "h1_text": h1_text,
                "qa_h2_count": int(page_analysis.get("qa_h2_count") or 0),
                "html_table_count": int(page_analysis.get("html_table_count") or 0),
                "word_count": int(page_analysis.get("word_count") or 0),
                "canonical_url": page_analysis.get("canonical") or page_analysis.get("canonical_url"),
                "is_indexable": bool(page_analysis.get("is_indexable", not page_analysis.get("is_noindex", False))),
                "jsonld_types": page_analysis.get("jsonld_types") or [],
                "slop_hits_count": slop_hits,
                "content_hash": content_hash,
                **lh_metrics,
            },
        )

    health_100 = int(page_analysis.get("health_score_0_100") or 70)
    grade_10 = int(page_analysis.get("grade_1_10") or max(1, min(10, round(health_100 / 10.0))))
    dot = str(page_analysis.get("status_dot") or health_dot_and_band(health_100 / 100.0)[0])
    _, band = health_dot_and_band(health_100 / 100.0)
    findings = _build_3beat_findings(page_analysis, aeo_readiness, slop_report, ux_mode=ux_mode)
    aeo_num = int(aeo_readiness.get("aeo_score_0_100") or 0)

    result: dict[str, Any] = {
        "ok": True,
        "url": url,
        "ux_mode": ux_mode,
        "grade_badge": dot,
        "health_band": band,
        "health_score_0_100": health_100,
        "grade_1_10": grade_10,
        "ai_answer_readiness_0_100": aeo_num,
        "ai_answer_plain_fixes": aeo_readiness.get("plain_fixes") or [],
        "writing_slop_hits": slop_hits,
        "top_findings_3_beat": findings,
        "page_snapshot": {
            "title": _wrap_untrusted(title_text, "page_title", max_len=240) if title_text else "",
            "main_headline": _wrap_untrusted(h1_text, "page_h1", max_len=240) if h1_text else "",
            "word_count": int(page_analysis.get("word_count") or 0),
            "question_headings": int(page_analysis.get("qa_h2_count") or 0),
            "comparison_tables": int(page_analysis.get("html_table_count") or 0),
        },
        "pro_details": {
            "http_status": effective_status,
            "raw_html_chars": len(raw_html),
            "js_html_chars": len(js_html),
            "ssr_parity": ssr_info,
            "title_chars": len(title_text),
            "title_pixel_est": title_px,
            "h1_count": int(page_analysis.get("h1_count") or 0),
            "canonical_url": page_analysis.get("canonical"),
            "is_indexable": bool(page_analysis.get("is_indexable", True)),
            "jsonld_types": page_analysis.get("jsonld_types") or [],
            "jsonld_errors": page_analysis.get("jsonld_errors") or [],
            "lighthouse": lh_metrics or None,
            "aeo_checks": aeo_readiness,
            "slop_details": slop_report,
        },
    }
    return _json_out(result)


# ----------------------------------------------------------------------
# 4. seo_site_crawl_and_links
# ----------------------------------------------------------------------
def handle_site_crawl_and_links(args: dict[str, Any], **kwargs: Any) -> str:
    store = get_store()
    proj, ux_mode, _chat_id = _resolve_project_and_mode(store, args, kwargs)
    domain = normalize_domain(str(args.get("domain") or (proj["domain"] if proj else "")))
    if not domain:
        return _json_out({"ok": False, "error": "Please specify a website domain or set an active site first."})
    try:
        base_url = _validate_url(f"https://{domain}")
    except Exception as exc:
        return _json_out({"ok": False, "error": f"Invalid domain: {exc}"})

    pid = int(proj["id"]) if proj else None
    max_pages = max(3, min(50, int(args.get("max_pages") or 15)))
    force = bool(args.get("force_refresh", False))
    ttl = 0 if force else CACHE_TTLS_S["crawl"]

    # Step 1: $0 local OSINT (robots.txt AI crawlers, sitemap.xml, llms.txt)
    osint = _analyzers.fetch_domain_osint(domain)

    # Step 2: URL inventory via crawl4ai.web.map
    map_resp = _treg.call_treg(
        VERIFIED_TREG_TOOLS["fetch"]["map"],
        {"domain": domain, "max_urls": max_pages * 3},
        store=store,
        project_id=pid,
        cache_ttl_s=ttl,
        force_refresh=force,
    )
    discovered: list[str] = [base_url]
    map_data = _extract_treg_payload(map_resp)
    raw_urls: list[Any] = []
    if isinstance(map_data, list):
        raw_urls.extend(map_data)
    elif isinstance(map_data, dict):
        for k in ("urls", "links", "pages", "results"):
            if isinstance(map_data.get(k), list):
                raw_urls.extend(map_data[k])
    sitemap_info = osint.get("sitemap") if isinstance(osint.get("sitemap"), dict) else {}
    for u in (sitemap_info.get("sample_urls") or osint.get("sample_urls") or []):
        raw_urls.append(u)

    for item in raw_urls:
        cand = item.get("url") if isinstance(item, dict) else str(item)
        if not cand or not cand.startswith(("http://", "https://")):
            continue
        if normalize_domain(cand) == domain and cand not in discovered:
            discovered.append(cand)

    # Prioritize homepage, money/vs pages, then blog/guides
    def _prio(u: str) -> tuple[int, int]:
        pt = classify_page_type(u)
        order = {"home": 0, "money": 1, "vs": 2, "tool": 3, "blog": 4, "docs": 5, "other": 6}
        return (order.get(pt, 6), len(u))

    to_crawl = sorted(discovered, key=_prio)[:max_pages]

    # Step 3: Batch scrape pages and extract analyses
    analyzed_pages: list[dict[str, Any]] = []
    for page_url in to_crawl:
        try:
            safe_u = _validate_url(page_url)
        except Exception as exc:
            logger.debug("Skipping invalid crawl URL %r: %s", page_url, exc)
            continue
        sc_resp = _treg.call_treg(
            VERIFIED_TREG_TOOLS["fetch"]["scrape"],
            {"url": safe_u, "format": "html"},
            store=store,
            project_id=pid,
            cache_ttl_s=ttl,
            force_refresh=force,
        )
        html, _txt, st = _extract_html_and_text(sc_resp)
        if not html:
            continue
        pa = _analyzers.analyze_page_html(safe_u, html)
        pa["url"] = safe_u
        pa["page_type"] = classify_page_type(safe_u)
        pa["http_status"] = st or 200
        analyzed_pages.append(pa)

        if pid is not None:
            t_txt = _sanitize(pa.get("title") or pa.get("title_text") or "", max_len=240)
            store.upsert_crawled_page(
                pid,
                safe_u,
                {
                    "page_type": pa["page_type"],
                    "http_status": pa["http_status"],
                    "raw_html_chars": len(html),
                    "title_text": t_txt,
                    "title_chars": len(t_txt),
                    "title_pixel_est": int(pa.get("title_pixel_est") or _analyzers.estimate_title_px(t_txt)),
                    "h1_count": int(pa.get("h1_count") or 0),
                    "h1_text": _sanitize(pa.get("h1") or pa.get("h1_text") or "", max_len=240),
                    "qa_h2_count": int(pa.get("qa_h2_count") or 0),
                    "html_table_count": int(pa.get("html_table_count") or pa.get("table_count") or 0),
                    "word_count": int(pa.get("word_count") or 0),
                    "canonical_url": pa.get("canonical") or pa.get("canonical_url"),
                    "is_indexable": bool(pa.get("is_indexable", True)),
                    "jsonld_types": pa.get("jsonld_types") or [],
                },
            )
            ilinks = pa.get("internal_links") or []
            if isinstance(ilinks, list):
                link_dicts = [
                    x if isinstance(x, dict) else {"target_url": str(x), "anchor_text": ""}
                    for x in ilinks
                    if not (isinstance(x, dict) and x.get("in_chrome"))
                ]
                store.replace_internal_links(pid, safe_u, link_dicts)

    # Step 4: Run deterministic link-graph analysis
    link_graph = _analyzers.analyze_internal_link_graph(analyzed_pages, domain)

    # Update contextual_inlinks and click_depth on crawled_pages
    inlink_counts = link_graph.get("inbound_counts") or {}
    click_depths = link_graph.get("click_depth") or {}
    if pid is not None and isinstance(inlink_counts, dict):
        for target_u, cnt in inlink_counts.items():
            with contextlib.suppress(Exception):
                store.upsert_crawled_page(
                    pid,
                    str(target_u),
                    {
                        "contextual_inlinks": int(cnt),
                        "click_depth": click_depths.get(target_u),
                    },
                )

    return _json_out(
        {
            "ok": True,
            "domain": domain,
            "ux_mode": ux_mode,
            "urls_discovered": len(discovered),
            "pages_crawled": len(analyzed_pages),
            "ai_crawler_access": osint,
            "link_graph_summary": link_graph,
            "plain_english_summary": link_graph.get("plain_summary")
            or (
                f"Checked {len(analyzed_pages)} pages on {domain}. "
                f"Found {len(link_graph.get('underlinked_money_pages') or [])} "
                "important signup or pricing pages with too few links pointing to them."
            ),
        }
    )


# ----------------------------------------------------------------------
# 5. seo_check_serp_and_keywords
# ----------------------------------------------------------------------
def handle_check_serp_and_keywords(args: dict[str, Any], **kwargs: Any) -> str:
    store = get_store()
    proj, ux_mode, _chat_id = _resolve_project_and_mode(store, args, kwargs)
    if not proj:
        return _json_out({"ok": False, "error": "Please add a website first using seo_manage_project."})
    pid = int(proj["id"])
    domain = str(proj["domain"])
    country = str(args.get("country_code") or proj.get("country_code") or "US").upper()
    force = bool(args.get("force_refresh", False))

    input_kws = [str(k).strip() for k in (args.get("keywords") or []) if str(k).strip()]
    saved_kws: list[dict[str, Any]] = []
    if input_kws:
        for kw in input_kws[:25]:
            saved_kws.append(store.upsert_keyword(pid, kw))
    else:
        saved_kws = store.list_keywords(pid, limit=20)

    if not saved_kws and not bool(args.get("include_domain_ranked", False)):
        return _json_out(
            {
                "ok": False,
                "error": "No target keywords saved yet. Pass keywords=[...] or enable include_domain_ranked=true.",
            }
        )

    # 1. Flat-batch volume lookup via SE Ranking
    volume_map: dict[str, dict[str, Any]] = {}
    if bool(args.get("include_volume", True)) and saved_kws:
        vol_resp = _treg.call_treg(
            VERIFIED_TREG_TOOLS["keywords"]["volume_batch"],
            {"keywords": [k["keyword"] for k in saved_kws], "source": country.lower()},
            store=store,
            project_id=pid,
            cache_ttl_s=0 if force else CACHE_TTLS_S["volume"],
            force_refresh=force,
        )
        for row in _extract_rows_list(vol_resp):
            kw_key = str(row.get("keyword") or "").strip().lower()
            if kw_key:
                volume_map[kw_key] = row
                vol = row.get("volume") or row.get("search_volume")
                kd = row.get("difficulty") or row.get("keyword_difficulty") or row.get("competition")
                store.upsert_keyword(
                    pid,
                    kw_key,
                    search_volume=int(vol) if vol is not None else None,
                    keyword_difficulty=float(kd) if kd is not None else None,
                )

    # 2. Optional domain ranked keywords discovery
    domain_ranked: list[dict[str, Any]] = []
    if bool(args.get("include_domain_ranked", False)):
        dr_resp = _treg.call_treg(
            VERIFIED_TREG_TOOLS["keywords"]["domain_ranked"],
            {"domain": domain, "source": country.lower(), "limit": 50},
            store=store,
            project_id=pid,
            cache_ttl_s=0 if force else CACHE_TTLS_S["keywords"],
            force_refresh=force,
        )
        for row in _extract_rows_list(dr_resp)[:30]:
            domain_ranked.append(
                {
                    "keyword": _sanitize(row.get("keyword") or "", 120),
                    "position": row.get("position") or row.get("rank"),
                    "volume": row.get("volume") or row.get("search_volume"),
                    "url": row.get("url"),
                }
            )

    # 3. Live Google SERP checks per keyword (cap 15 per tool call for speed)
    provider_choice = str(args.get("serp_provider") or "auto").lower()
    tool_map = {
        "auto": VERIFIED_TREG_TOOLS["serp"]["google_budget"],
        "crawl4ai": VERIFIED_TREG_TOOLS["serp"]["google_budget"],
        "serper": VERIFIED_TREG_TOOLS["serp"]["google_standard"],
        "cloro": VERIFIED_TREG_TOOLS["serp"]["google_aio"],
        "litescrape": VERIFIED_TREG_TOOLS["serp"]["google_ultra_cheap"],
    }
    serp_tool_id = tool_map.get(provider_choice, VERIFIED_TREG_TOOLS["serp"]["google_budget"])

    serp_results: list[dict[str, Any]] = []
    for kw_row in saved_kws[:15]:
        kw = str(kw_row["keyword"])
        if serp_tool_id == VERIFIED_TREG_TOOLS["serp"]["google_standard"]:
            params: dict[str, Any] = {"q": kw, "gl": country.lower(), "num": 20}
        elif serp_tool_id == VERIFIED_TREG_TOOLS["serp"]["google_aio"]:
            params = {"query": kw, "gl": country.upper(), "pages": 1}
        elif serp_tool_id == VERIFIED_TREG_TOOLS["serp"]["google_ultra_cheap"]:
            params = {"q": kw}
        else:
            # crawl4ai.google.serp.organic
            params = {"q": kw, "country": country.lower()}
        s_resp = _treg.call_treg(
            serp_tool_id,
            params,
            store=store,
            project_id=pid,
            cache_ttl_s=0 if force else CACHE_TTLS_S["serp"],
            force_refresh=force,
        )
        items = _extract_rows_list(s_resp)
        own_urls: list[str] = []
        best_rank: int | None = None
        best_url: str | None = None
        top_comps: list[dict[str, Any]] = []
        for idx, item in enumerate(items, start=1):
            u = str(item.get("url") or item.get("link") or "").strip()
            pos = int(item.get("position") or item.get("rank") or idx)
            if not u:
                continue
            item_dom = normalize_domain(u)
            if item_dom == domain or item_dom.endswith("." + domain):
                if u not in own_urls:
                    own_urls.append(u)
                if best_rank is None or pos < best_rank:
                    best_rank = pos
                    best_url = u
            elif len(top_comps) < 5:
                top_comps.append(
                    {
                        "rank": pos,
                        "domain": item_dom,
                        "title": _sanitize(item.get("title") or "", 140),
                        "url": u,
                    }
                )

        raw_data = _extract_treg_payload(s_resp)
        paa: list[str] = []
        has_aio = False
        cited_aio = False
        if isinstance(raw_data, dict):
            for q_item in (raw_data.get("peopleAlsoAsk") or raw_data.get("paa") or raw_data.get("related_questions") or []):
                q_txt = q_item.get("question") if isinstance(q_item, dict) else str(q_item)
                if q_txt:
                    paa.append(_sanitize(q_txt, 180))
            aio_blob = raw_data.get("ai_overview") or raw_data.get("aiOverview")
            if aio_blob:
                has_aio = True
                cited_aio = domain in json.dumps(aio_blob, ensure_ascii=False).lower()

        store.save_serp_snapshot(
            int(kw_row["id"]),
            serp_tool_id,
            rank_position=best_rank,
            ranking_url=best_url,
            own_urls_seen=own_urls,
            has_ai_overview=has_aio,
            cited_in_aio=cited_aio,
            paa_questions=paa[:8],
            top_competitors=top_comps,
        )
        serp_results.append(
            {
                "keyword": kw,
                "rank_position": best_rank,
                "ranking_url": best_url,
                "own_urls_seen": own_urls,
                "competing_own_pages": len(own_urls) > 1,
                "monthly_searches": (volume_map.get(kw) or {}).get("volume") or kw_row.get("search_volume"),
                "common_google_questions": paa[:5],
                "top_competitors": top_comps[:3],
                "ai_summary_shown": has_aio,
                "featured_in_ai_summary": cited_aio,
            }
        )

    cannibalization = store.detect_cannibalization(pid)
    return _json_out(
        {
            "ok": True,
            "domain": domain,
            "ux_mode": ux_mode,
            "keywords_checked": len(serp_results),
            "results": serp_results,
            "competing_pages_alerts": cannibalization,
            "domain_ranked_keywords": domain_ranked,
        }
    )


# ----------------------------------------------------------------------
# 6. seo_check_ai_visibility
# ----------------------------------------------------------------------
def handle_check_ai_visibility(args: dict[str, Any], **kwargs: Any) -> str:
    store = get_store()
    proj, ux_mode, _chat_id = _resolve_project_and_mode(store, args, kwargs)
    if not proj:
        return _json_out({"ok": False, "error": "Please add a website first before checking AI visibility."})
    pid = int(proj["id"])
    brand_name = str(proj["name"])
    domain = str(proj["domain"])
    brand_facts = proj.get("brand_facts") or {}
    confused_aliases = [
        str(x).strip().lower()
        for x in (brand_facts.get("not_confused_with") or [])
        if str(x).strip()
    ]
    competitors = store.list_competitors(pid)
    comp_terms = [(c["name"], c["domain"]) for c in competitors]

    # Resolve prompts
    input_prompts = [str(p).strip() for p in (args.get("prompts") or []) if str(p).strip()]
    ptype = str(args.get("prompt_type") or "buyer_words")
    prompt_rows: list[dict[str, Any]] = []
    if input_prompts:
        for pt in input_prompts[:10]:
            prompt_rows.append(store.upsert_aeo_prompt(pid, pt, prompt_type=ptype))
    else:
        prompt_rows = store.list_aeo_prompts(pid)[:8]
        if not prompt_rows:
            cat = str(brand_facts.get("category") or f"{brand_name} software")
            starter = [
                f"What is the best {cat} tool for small teams?",
                f"Which {cat} platforms are easiest to get started with?",
                f"What is {brand_name} and who is it best for?",
            ]
            if competitors:
                starter.append(f"Best alternatives to {competitors[0]['name']} right now")
            for idx, pt in enumerate(starter):
                p_kind = "branded_accuracy" if idx == 2 else "buyer_words"
                prompt_rows.append(store.upsert_aeo_prompt(pid, pt, prompt_type=p_kind))

    engines = [
        e for e in (args.get("engines") or list(DEFAULT_AI_ENGINES)) if e in AI_ENGINES
    ] or list(DEFAULT_AI_ENGINES)
    runs = max(1, min(3, int(args.get("runs_per_prompt") or 1)))
    force = bool(args.get("force_refresh", False))
    ttl = 0 if force else CACHE_TTLS_S["ai_visibility"]

    run_details: list[dict[str, Any]] = []
    brand_lower = brand_name.lower()
    domain_lower = domain.lower()
    country = str(proj.get("country_code") or "US").upper()
    lang = str(proj.get("language") or "en").lower()[:2] or "en"

    def _ai_engine_payload(tool_id: str, prompt_text: str) -> dict[str, Any] | list[dict[str, Any]]:
        if tool_id == "cloro.ai-search.chatgpt.scrape":
            return {"prompt": prompt_text, "country": country, "include": {"markdown": True}}
        if tool_id == "cloro.google.serp.ai_mode":
            return {"prompt": prompt_text, "gl": country, "include": {"markdown": True, "googleGoto": True}}
        if tool_id == "cloro.ai-search.gemini.scrape":
            return {"prompt": prompt_text, "country": country, "include": {"markdown": True}}
        if tool_id == "cloro.bing.serp.ai_mode":
            return {"prompt": prompt_text, "country": country, "include": {"markdown": True}}
        if tool_id == "crawl4ai.google.serp.ai_mode":
            return {"q": prompt_text, "deep": "0"}
        if tool_id == "litescrape.google.serp.ai_overview":
            return {"q": prompt_text, "hl": lang, "gl": country.lower()}
        if tool_id == "dataforseo.ai-optimization-perplexity-llm-responses-live":
            return [
                {
                    "user_prompt": prompt_text,
                    "model_name": "sonar",
                    "web_search_country_iso_code": country,
                    "max_output_tokens": 350,
                }
            ]
        if tool_id == "dataforseo.ai-optimization-claude-llm-responses-live":
            return [
                {
                    "user_prompt": prompt_text,
                    "model_name": "claude-sonnet-5-5",
                    "web_search": True,
                    "web_search_country_iso_code": country,
                    "max_output_tokens": 350,
                }
            ]
        if tool_id == "perplexity.web.answer.fast":
            return {"preset": "fast", "input": prompt_text, "max_steps": 1, "max_output_tokens": 300}
        return {"prompt": prompt_text, "country": country}

    from concurrent.futures import ThreadPoolExecutor

    tasks: list[tuple[dict[str, Any], str, int, str, str | None]] = []
    for prow in prompt_rows[:8]:
        for eng in engines:
            meta = AI_ENGINES[eng]
            for run_idx in range(1, runs + 1):
                tasks.append((prow, eng, run_idx, meta["primary_tool_id"], meta.get("fallback_tool_id")))

    def _run_ai_probe(task: tuple[dict[str, Any], str, int, str, str | None]) -> tuple[dict[str, Any], str, int, str, list[str]]:
        prow, eng, run_idx, primary_id, fallback_id = task
        prompt_txt = str(prow["prompt_text"])
        params = _ai_engine_payload(primary_id, prompt_txt)
        resp = _treg.call_treg(
            primary_id,
            params,
            store=store,
            project_id=pid,
            cache_ttl_s=ttl if run_idx == 1 else 0,
            force_refresh=force or run_idx > 1,
        )
        answer_text, cited_urls = _extract_text_from_ai_response(resp)
        if not answer_text and fallback_id:
            fb_params = _ai_engine_payload(fallback_id, prompt_txt)
            resp = _treg.call_treg(
                fallback_id,
                fb_params,
                store=store,
                project_id=pid,
                cache_ttl_s=ttl if run_idx == 1 else 0,
                force_refresh=force or run_idx > 1,
            )
            answer_text, cited_urls = _extract_text_from_ai_response(resp)
        return prow, eng, run_idx, answer_text, cited_urls

    probe_results: list[tuple[dict[str, Any], str, int, str, list[str]]] = []
    if tasks:
        with ThreadPoolExecutor(max_workers=min(6, len(tasks))) as pool:
            probe_results = list(pool.map(_run_ai_probe, tasks))

    for prow, eng, run_idx, answer_text, cited_urls in probe_results:
                prompt_txt = str(prow["prompt_text"])
                clean_answer = _sanitize(answer_text, max_len=3500)
                ans_low = clean_answer.lower()
                mentioned = bool(brand_lower in ans_low or domain_lower in ans_low)
                own_cited = any(domain_lower in u.lower() for u in cited_urls)
                ghost = bool(own_cited and not mentioned)
                mention_pos: int | None = None
                if mentioned:
                    idx_pos = ans_low.find(brand_lower)
                    if idx_pos < 0:
                        idx_pos = ans_low.find(domain_lower)
                    mention_pos = 1 if idx_pos < 280 else (2 if idx_pos < 800 else 3)

                # Recommended heuristic: named in top half without negative qualifier
                recommended = bool(
                    mentioned
                    and mention_pos in (1, 2)
                    and not re.search(r"not recommended|avoid|discontinued", ans_low)
                )
                confused = any(alias in ans_low for alias in confused_aliases)
                seen_comps = [
                    cname
                    for cname, cdom in comp_terms
                    if cname.lower() in ans_low or cdom.lower() in ans_low
                ]

                if confused:
                    diag = "wrong_facts"
                elif recommended:
                    diag = "won"
                elif ghost:
                    diag = "cited_not_picked"
                elif mentioned:
                    diag = "named_not_picked"
                elif not seen_comps:
                    diag = "open_ground"
                else:
                    diag = "not_in_running"

                store.save_aeo_snapshot(
                    int(prow["id"]),
                    eng,
                    run_index=run_idx,
                    brand_mentioned=mentioned,
                    brand_recommended=recommended,
                    own_url_cited=own_cited,
                    ghost_citation=ghost,
                    mention_position=mention_pos,
                    diagnosis_label=diag,
                    brand_confusion_flag=confused,
                    competitors_seen=seen_comps,
                    cited_urls=cited_urls[:12],
                    sanitized_excerpt=clean_answer[:1200],
                )
                run_details.append(
                    {
                        "prompt": prompt_txt,
                        "engine": meta["pro_name"] if ux_mode == "pro" else meta["simple_name"],
                        "brand_mentioned": mentioned,
                        "brand_recommended": recommended,
                        "website_linked": own_cited,
                        "footnote_only_ghost_citation": ghost,
                        "unlinked_mention": bool(mentioned and not own_cited),
                        "brand_mixed_up": confused,
                        "rivals_mentioned": seen_comps,
                        "diagnosis": diag,
                        "excerpt_envelope": _wrap_untrusted(clean_answer[:400], f"ai_{eng}", max_len=450)
                        if clean_answer
                        else "",
                    }
                )

    summary = store.get_ai_visibility_summary(pid, days=30)
    return _json_out(
        {
            "ok": True,
            "domain": domain,
            "ux_mode": ux_mode,
            "runs_completed": len(run_details),
            "summary": summary,
            "details": run_details[:20],
            "plain_english_takeaway": (
                f"Across recent AI checks, assistants named {brand_name} in {summary['mention_pct']:.0f}% of answers "
                f"and linked your website in {summary['cited_pct']:.0f}% "
                f"({summary['unlinked_mention_pct']:.0f}% named without a link, "
                f"{summary['ghost_citation_pct']:.0f}% linked in footnotes only)."
            ),
        }
    )


# ----------------------------------------------------------------------
# 7. seo_scan_buyer_threads
# ----------------------------------------------------------------------
def _score_buyer_intent(title: str, body: str) -> int:
    blob = f"{title} {body}".lower()
    score = 4
    for phrase, pts in HIGH_INTENT_PHRASES.items():
        if phrase in blob:
            score += pts
    if "?" in title:
        score += 1
    return max(1, min(10, score))


def handle_scan_buyer_threads(args: dict[str, Any], **kwargs: Any) -> str:
    store = get_store()
    proj, ux_mode, _chat_id = _resolve_project_and_mode(store, args, kwargs)
    if not proj:
        return _json_out({"ok": False, "error": "Please add a website first so we know what buyers to look for."})
    pid = int(proj["id"])
    brand_facts = proj.get("brand_facts") or {}
    topic = str(brand_facts.get("category") or proj["name"])
    comps = store.list_competitors(pid)

    queries = [str(q).strip() for q in (args.get("queries") or []) if str(q).strip()]
    if not queries:
        comp_name = comps[0]["name"] if comps else proj["name"]
        queries = [
            BUYER_QUERY_TEMPLATES[0].format(topic=topic, competitor=comp_name),
            BUYER_QUERY_TEMPLATES[1].format(topic=topic, competitor=comp_name),
        ]
        if comps:
            queries.append(BUYER_QUERY_TEMPLATES[3].format(topic=topic, competitor=comps[0]["name"]))

    sources = [
        s for s in (args.get("sources") or ["reddit", "x", "hackernews", "youtube"])
        if s in ("reddit", "x", "youtube", "hackernews")
    ] or ["reddit"]
    max_per = max(2, min(15, int(args.get("max_results_per_source") or 6)))
    ttl = CACHE_TTLS_S["buyer_threads"]

    source_tool_map = {
        "reddit": VERIFIED_TREG_TOOLS["buyer_threads"]["reddit_posts"],
        "x": VERIFIED_TREG_TOOLS["buyer_threads"]["x_posts"],
        "youtube": VERIFIED_TREG_TOOLS["buyer_threads"]["youtube_videos"],
        "hackernews": VERIFIED_TREG_TOOLS["buyer_threads"]["hackernews"],
    }

    found_threads: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for query in queries[:3]:
        for src in sources:
            resp = _treg.call_treg(
                source_tool_map[src],
                {"query": query, "limit": max_per},
                store=store,
                project_id=pid,
                cache_ttl_s=ttl,
            )
            for item in _extract_rows_list(resp)[:max_per]:
                url = str(item.get("url") or item.get("permalink") or item.get("link") or "").strip()
                if url.startswith("/r/"):
                    url = f"https://www.reddit.com{url}"
                if not url or not url.startswith(("http://", "https://")) or url in seen_urls:
                    continue
                seen_urls.add(url)
                title = _sanitize(item.get("title") or item.get("text") or query, max_len=240)
                excerpt = _sanitize(
                    item.get("selftext") or item.get("body") or item.get("description") or item.get("snippet") or "",
                    max_len=700,
                )
                intent = _score_buyer_intent(title, excerpt)
                found_threads.append(
                    {
                        "source_type": src,
                        "source_url": url,
                        "title_sanitized": title,
                        "excerpt_sanitized": excerpt,
                        "intent_score": intent,
                        "google_page1_rank": None,
                        "top_comments": [],
                    }
                )

    found_threads.sort(key=lambda x: x["intent_score"], reverse=True)
    top_threads = found_threads[:12]

    # Optional: fetch Reddit comments on top 2 threads for authentic context
    if bool(args.get("fetch_top_reddit_comments", False)):
        reddit_checked = 0
        for th in top_threads:
            if th["source_type"] != "reddit" or reddit_checked >= 2:
                continue
            c_resp = _treg.call_treg(
                VERIFIED_TREG_TOOLS["buyer_threads"]["reddit_comments"],
                {"url": th["source_url"], "limit": 5},
                store=store,
                project_id=pid,
                cache_ttl_s=ttl,
            )
            comments = [
                _sanitize(c.get("body") or c.get("text") or "", 260)
                for c in _extract_rows_list(c_resp)[:4]
                if c.get("body") or c.get("text")
            ]
            th["top_comments"] = comments
            reddit_checked += 1

    # Optional: cross-check on Google SERP to badge Page-1 threads
    if bool(args.get("check_google_page1", False)) and queries:
        g_resp = _treg.call_treg(
            VERIFIED_TREG_TOOLS["serp"]["google_ultra_cheap"],
            {"q": f"{queries[0]} site:reddit.com"},
            store=store,
            project_id=pid,
            cache_ttl_s=CACHE_TTLS_S["serp"],
        )
        p1_map: dict[str, int] = {}
        for idx, row in enumerate(_extract_rows_list(g_resp)[:10], start=1):
            u = str(row.get("url") or row.get("link") or "").strip().rstrip("/")
            if u:
                p1_map[u] = idx
        for th in top_threads:
            norm_u = th["source_url"].rstrip("/")
            if norm_u in p1_map:
                th["google_page1_rank"] = p1_map[norm_u]

    saved_out: list[dict[str, Any]] = []
    for th in top_threads:
        saved = store.upsert_buyer_opportunity(
            pid,
            th["source_type"],
            th["source_url"],
            th["title_sanitized"],
            excerpt_sanitized=th["excerpt_sanitized"],
            intent_score=th["intent_score"],
            google_page1_rank=th["google_page1_rank"],
        )
        saved_out.append(
            {
                "id": saved.get("id"),
                "platform": th["source_type"],
                "url": th["source_url"],
                "intent_score_1_10": th["intent_score"],
                "google_page1_rank": th["google_page1_rank"],
                "thread_envelope": _wrap_untrusted(
                    f"TITLE: {th['title_sanitized']}\nEXCERPT: {th['excerpt_sanitized']}",
                    f"{th['source_type']}_thread",
                    max_len=1000,
                ),
                "top_comments_envelope": (
                    _wrap_untrusted(" | ".join(th["top_comments"]), "reddit_comments", max_len=900)
                    if th["top_comments"]
                    else ""
                ),
            }
        )

    return _json_out(
        {
            "ok": True,
            "ux_mode": ux_mode,
            "queries_used": queries[:3],
            "opportunities_found": len(saved_out),
            "opportunities": saved_out,
            "community_ethics_rule": (
                "DRAFT-ONLY: Never auto-post. Write a genuinely helpful, transparent human answer "
                "that solves the person's question first, and mention your product only if it truly fits."
            ),
        }
    )


# ----------------------------------------------------------------------
# 8. seo_analyze_competitor
# ----------------------------------------------------------------------
def handle_analyze_competitor(args: dict[str, Any], **kwargs: Any) -> str:
    store = get_store()
    proj, ux_mode, _chat_id = _resolve_project_and_mode(store, args, kwargs)
    comp_dom = normalize_domain(str(args.get("competitor_domain") or ""))
    if not comp_dom:
        return _json_out({"ok": False, "error": "competitor_domain is required."})
    try:
        comp_home = _validate_url(f"https://{comp_dom}")
        pricing_url = _validate_url(str(args.get("pricing_url") or f"https://{comp_dom}/pricing"))
    except Exception as exc:
        return _json_out({"ok": False, "error": f"Invalid competitor URL: {exc}"})

    pid = int(proj["id"]) if proj else None
    country = str((proj or {}).get("country_code") or "US").lower()
    force = bool(args.get("force_refresh", False))
    ttl = 0 if force else CACHE_TTLS_S["competitor"]

    overview_resp = _treg.call_treg(
        VERIFIED_TREG_TOOLS["keywords"]["domain_overview"],
        {"domain": comp_dom, "source": country},
        store=store,
        project_id=pid,
        cache_ttl_s=ttl,
        force_refresh=force,
    )
    rivals_resp = _treg.call_treg(
        VERIFIED_TREG_TOOLS["keywords"]["domain_competitors"],
        {"domain": comp_dom, "source": country, "limit": 10},
        store=store,
        project_id=pid,
        cache_ttl_s=ttl,
        force_refresh=force,
    )
    ranked_resp = _treg.call_treg(
        VERIFIED_TREG_TOOLS["keywords"]["domain_ranked"],
        {"domain": comp_dom, "source": country, "limit": 30},
        store=store,
        project_id=pid,
        cache_ttl_s=ttl,
        force_refresh=force,
    )
    dfs_bl_resp = _treg.call_treg(
        VERIFIED_TREG_TOOLS["backlinks"]["dfs_summary"],
        [{"target": comp_dom}],
        store=store,
        project_id=pid,
        cache_ttl_s=ttl,
        force_refresh=force,
    )
    maj_resp = _treg.call_treg(
        VERIFIED_TREG_TOOLS["backlinks"]["majestic_summary"],
        {"cmd": "GetIndexItemInfo", "items": 1, "item0": comp_dom},
        store=store,
        project_id=pid,
        cache_ttl_s=ttl,
        force_refresh=force,
    )
    home_scrape = _treg.call_treg(
        VERIFIED_TREG_TOOLS["fetch"]["scrape"],
        {"url": comp_home, "format": "both"},
        store=store,
        project_id=pid,
        cache_ttl_s=ttl,
        force_refresh=force,
    )
    pricing_scrape = _treg.call_treg(
        VERIFIED_TREG_TOOLS["fetch"]["scrape"],
        {"url": pricing_url, "format": "both"},
        store=store,
        project_id=pid,
        cache_ttl_s=ttl,
        force_refresh=force,
    )

    _h_html, h_text, _ = _extract_html_and_text(home_scrape)
    _p_html, p_text, p_status = _extract_html_and_text(pricing_scrape)
    pricing_hash = hashlib.sha256((p_text or "").encode("utf-8", errors="ignore")).hexdigest()[:24] if p_text else None

    pricing_changed = False
    saved_comp: dict[str, Any] | None = None
    if pid is not None:
        existing_list = [c for c in store.list_competitors(pid) if c["domain"] == comp_dom]
        prev_hash = existing_list[0].get("last_pricing_hash") if existing_list else None
        if prev_hash and pricing_hash and prev_hash != pricing_hash:
            pricing_changed = True
        saved_comp = store.add_competitor(
            pid,
            comp_dom,
            name=str(args.get("competitor_name") or ""),
            pricing_url=pricing_url,
        )
        store.update_competitor_snapshot(
            int(saved_comp["id"]),
            pricing_hash=pricing_hash,
            notes={"pricing_status": p_status, "pricing_changed": pricing_changed},
        )

    top_kws = [
        {
            "keyword": _sanitize(r.get("keyword") or "", 120),
            "position": r.get("position") or r.get("rank"),
            "volume": r.get("volume") or r.get("search_volume"),
            "url": r.get("url"),
        }
        for r in _extract_rows_list(ranked_resp)[:20]
    ]
    overlapping = [
        _sanitize(r.get("domain") or r.get("target") or "", 120)
        for r in _extract_rows_list(rivals_resp)[:8]
        if r.get("domain") or r.get("target")
    ]

    return _json_out(
        {
            "ok": True,
            "ux_mode": ux_mode,
            "competitor_domain": comp_dom,
            "competitor_name": (saved_comp or {}).get("name") or args.get("competitor_name") or comp_dom,
            "pricing_url": pricing_url,
            "pricing_changed_since_last_check": pricing_changed,
            "search_overview": _extract_treg_payload(overview_resp),
            "top_ranked_keywords": top_kws,
            "overlapping_competitors": overlapping,
            "authority_summary": {
                "backlinks_primary": _extract_treg_payload(dfs_bl_resp),
                "backlinks_trust": _extract_treg_payload(maj_resp),
            },
            "homepage_excerpt_envelope": _wrap_untrusted(h_text[:1500], "competitor_homepage", max_len=1600),
            "pricing_excerpt_envelope": _wrap_untrusted(p_text[:1800], "competitor_pricing", max_len=1900),
            "vs_page_suggestion": {
                "suggested_slug": f"/vs/{comp_dom.split('.', 1)[0]}",
                "recommended_sections": [
                    "Honest 2-sentence verdict starting with where the rival genuinely wins",
                    "Side-by-side feature & switching-trigger table",
                    "Real seat-based pricing math table (1, 5, and 20 users)",
                    "Step-by-step migration guide + buyer FAQ",
                ],
            },
        }
    )


# ----------------------------------------------------------------------
# 9. seo_check_backlinks_and_mentions
# ----------------------------------------------------------------------
def handle_check_backlinks_and_mentions(args: dict[str, Any], **kwargs: Any) -> str:
    store = get_store()
    proj, ux_mode, _chat_id = _resolve_project_and_mode(store, args, kwargs)
    domain = normalize_domain(str(args.get("domain") or (proj["domain"] if proj else "")))
    if not domain:
        return _json_out({"ok": False, "error": "Please provide a domain or add an active website first."})
    pid = int(proj["id"]) if proj else None
    brand_query = str(args.get("brand_query") or (proj["name"] if proj else domain.split(".", 1)[0])).strip()
    force = bool(args.get("force_refresh", False))
    ttl = 0 if force else CACHE_TTLS_S["backlinks"]

    # Seed starter directories or apply user update
    if pid is not None:
        existing_dirs = store.list_directory_submissions(pid)
        if bool(args.get("seed_directories", True)) and not existing_dirs:
            for item in STARTER_DIRECTORY_WAVES:
                store.upsert_directory_submission(pid, item["wave"], item["name"], item["submit_url"])
        du = args.get("directory_update")
        if isinstance(du, dict) and du.get("directory_name"):
            store.upsert_directory_submission(
                pid,
                int(du.get("wave") or 1),
                str(du["directory_name"]),
                str(du.get("submit_url") or ""),
                status=str(du.get("status") or "submitted"),
                listing_url=du.get("listing_url"),
            )

    dfs_resp = _treg.call_treg(
        VERIFIED_TREG_TOOLS["backlinks"]["dfs_summary"],
        [{"target": domain}],
        store=store,
        project_id=pid,
        cache_ttl_s=ttl,
        force_refresh=force,
    )
    moz_resp = _treg.call_treg(
        VERIFIED_TREG_TOOLS["backlinks"]["moz_metrics"],
        {"targets": [domain]},
        store=store,
        project_id=pid,
        cache_ttl_s=ttl,
        force_refresh=force,
    )
    maj_resp = _treg.call_treg(
        VERIFIED_TREG_TOOLS["backlinks"]["majestic_summary"],
        {"cmd": "GetIndexItemInfo", "items": 1, "item0": domain},
        store=store,
        project_id=pid,
        cache_ttl_s=ttl,
        force_refresh=force,
    )
    mentions_resp = _treg.call_treg(
        VERIFIED_TREG_TOOLS["backlinks"]["content_mentions"],
        [{"keyword": brand_query, "limit": 20}],
        store=store,
        project_id=pid,
        cache_ttl_s=ttl,
        force_refresh=force,
    )

    unlinked_candidates: list[dict[str, Any]] = []
    for item in _extract_rows_list(mentions_resp)[:15]:
        u = str(item.get("url") or "").strip()
        if not u or normalize_domain(u) == domain:
            continue
        title = _sanitize(item.get("title") or item.get("main_title") or u, 200)
        snippet = _sanitize(item.get("snippet") or item.get("text") or "", 400)
        unlinked_candidates.append(
            {
                "url": u,
                "domain": normalize_domain(u),
                "mention_envelope": _wrap_untrusted(f"{title} — {snippet}", "web_mention", max_len=650),
            }
        )
        if pid is not None and len(unlinked_candidates) <= 5:
            store.upsert_buyer_opportunity(
                pid,
                "unlinked_mention",
                u,
                title,
                excerpt_sanitized=snippet,
                intent_score=7,
            )

    dirs = store.list_directory_submissions(pid) if pid is not None else []
    wave_counts = {
        "live": sum(1 for d in dirs if d["status"] == "live"),
        "submitted": sum(1 for d in dirs if d["status"] == "submitted"),
        "pending": sum(1 for d in dirs if d["status"] == "pending"),
    }

    return _json_out(
        {
            "ok": True,
            "domain": domain,
            "ux_mode": ux_mode,
            "trusted_sites_vouching_baseline": {
                "backlinks_summary": _extract_treg_payload(dfs_resp),
                "domain_authority_metrics": _extract_treg_payload(moz_resp),
                "trust_flow_metrics": _extract_treg_payload(maj_resp),
            },
            "unlinked_brand_mentions": unlinked_candidates[:10],
            "directory_wave_progress": wave_counts,
            "next_wave_directories": [d for d in dirs if d["status"] == "pending"][:5],
        }
    )


# ----------------------------------------------------------------------
# 10. seo_manage_missions
# ----------------------------------------------------------------------
def handle_manage_missions(args: dict[str, Any], **kwargs: Any) -> str:
    store = get_store()
    proj, ux_mode, _chat_id = _resolve_project_and_mode(store, args, kwargs)
    if not proj:
        return _json_out({"ok": False, "error": "No active website yet. Add your website first."})
    pid = int(proj["id"])
    action = str(args.get("action") or "list").strip().lower()

    if action == "list":
        missions = store.list_missions(pid, status=args.get("status_filter"), limit=20)
        return _json_out(
            {
                "ok": True,
                "ux_mode": ux_mode,
                "missions": missions,
                "vault_stats": store.get_vault_stats(pid),
            }
        )

    if action == "due_checkbacks":
        due = store.get_due_checkbacks(pid)
        return _json_out({"ok": True, "due_checkbacks": due, "count": len(due)})

    if action == "create":
        title = str(args.get("title") or "").strip()
        deliverable = str(args.get("deliverable_md") or "").strip()
        if not title:
            return _json_out({"ok": False, "error": "Mission title is required."})
        mission = store.create_mission(
            pid,
            skill_name=str(args.get("skill_name") or "weekly-growth"),
            title=title,
            deliverable_md=deliverable or title,
            target_url=args.get("target_url") or proj["base_url"],
            verify_rule=args.get("verify_rule") if isinstance(args.get("verify_rule"), dict) else {},
            status="active",
        )
        return _json_out({"ok": True, "mission": mission})

    mid = args.get("mission_id")
    if mid is None:
        # Fallback to latest active mission if omitted
        active = store.list_missions(pid, status="active", limit=1)
        if not active:
            return _json_out({"ok": False, "error": "mission_id is required (no active mission found)."})
        mid = int(active[0]["id"])
    else:
        mid = int(mid)

    if action == "get":
        m = store.get_mission(mid)
        return _json_out({"ok": m is not None, "mission": m})

    if action == "pick_active":
        m = store.update_mission_status(mid, "active")
        return _json_out({"ok": m is not None, "mission": m})

    if action == "snooze":
        m = store.update_mission_status(mid, "snoozed")
        return _json_out({"ok": m is not None, "mission": m})

    if action == "skip":
        m = store.update_mission_status(mid, "skipped")
        return _json_out({"ok": m is not None, "mission": m})

    if action == "mark_shipped":
        m = store.update_mission_status(mid, "shipped")
        if not m:
            return _json_out({"ok": False, "error": f"Mission #{mid} not found."})
        # Automatically trigger live verification if a target URL exists!
        if m.get("target_url"):
            ver = _run_live_verification(store, proj, mission=m)
            return _json_out({"ok": True, "mission": store.get_mission(mid), "live_verification": ver})
        return _json_out({"ok": True, "mission": m})

    return _json_out({"ok": False, "error": f"Unknown mission action: {action}"})


# ----------------------------------------------------------------------
# 11. seo_verify_shipped_live
# ----------------------------------------------------------------------
def _run_live_verification(
    store: SeoStore,
    proj: dict[str, Any] | None,
    *,
    mission: dict[str, Any] | None = None,
    url: str | None = None,
    check_type: str | None = None,
    expected: str | None = None,
) -> dict[str, Any]:
    rule = (mission or {}).get("verify_rule") or {}
    target_url = str(
        url or (mission or {}).get("target_url") or (proj["base_url"] if proj else "")
    ).strip()
    if not target_url:
        return {"verified": False, "reason": "No URL provided to verify."}
    try:
        safe_url = _validate_url(target_url)
    except Exception as exc:
        return {"verified": False, "reason": f"Invalid URL: {exc}"}

    pid = int(proj["id"]) if proj else None
    ctype = str(check_type or rule.get("check_type") or "page_live").strip().lower()
    exp = str(expected if expected is not None else (rule.get("expected") or "")).strip()

    # Fresh uncached single-URL fetch via litescrape.web.fetch (fallback crawl4ai.web.scrape)
    resp = _treg.call_treg(
        VERIFIED_TREG_TOOLS["fetch"]["raw_or_js"],
        {"url": safe_url, "engine": "curl", "respond_with": "html"},
        store=store,
        project_id=pid,
        cache_ttl_s=0,
        force_refresh=True,
    )
    html, text, status = _extract_html_and_text(resp)
    if not html:
        resp2 = _treg.call_treg(
            VERIFIED_TREG_TOOLS["fetch"]["scrape"],
            {"url": safe_url, "format": "both"},
            store=store,
            project_id=pid,
            cache_ttl_s=0,
            force_refresh=True,
        )
        html, text, status = _extract_html_and_text(resp2)

    if not html or (status and int(status) >= 400):
        return {
            "verified": False,
            "url": safe_url,
            "http_status": status,
            "reason": f"Page did not load cleanly yet (HTTP {status or 'error'}). Double-check the URL and try again.",
        }

    pa = _analyzers.analyze_page_html(safe_url, html)
    title = str(pa.get("title") or pa.get("title_text") or "")
    h1 = str(pa.get("h1_text") or pa.get("h1") or "")
    jsonld_types = [str(t).lower() for t in (pa.get("jsonld_types") or [])]
    ilinks = pa.get("internal_links") or []

    verified = False
    detail = ""
    if ctype == "page_live":
        verified = True
        detail = f"Page is live (HTTP {status}, {int(pa.get('word_count') or 0)} words)."
    elif ctype == "title_contains":
        verified = bool(exp and exp.lower() in title.lower())
        detail = f"Live title is '{_sanitize(title, 120)}'."
    elif ctype == "h1_contains":
        verified = bool(exp and exp.lower() in h1.lower())
        detail = f"Live main headline is '{_sanitize(h1, 120)}'."
    elif ctype == "link_to":
        exp_low = exp.lower()
        link_targets = [
            str(x.get("target_url") or x.get("url") or "") if isinstance(x, dict) else str(x)
            for x in ilinks
        ]
        verified = bool(exp_low and (any(exp_low in t.lower() for t in link_targets) or exp_low in html.lower()))
        detail = f"Checked page links for '{exp}'."
    elif ctype == "schema_type":
        verified = bool(exp and any(exp.lower() in t for t in jsonld_types))
        detail = f"Structured labels found: {pa.get('jsonld_types') or []}."
    elif ctype == "text_contains":
        blob = f"{text} {html}".lower()
        verified = bool(exp and exp.lower() in blob)
        detail = f"Checked live page text for '{exp}'."
    else:
        verified = True
        detail = f"Page fetched cleanly (HTTP {status})."

    growth_update: dict[str, Any] | None = None
    updated_mission: dict[str, Any] | None = None
    if pid is not None:
        store.upsert_crawled_page(
            pid,
            safe_url,
            {
                "page_type": classify_page_type(safe_url),
                "http_status": status or 200,
                "raw_html_chars": len(html),
                "title_text": _sanitize(title, 240),
                "title_chars": len(title),
                "title_pixel_est": _analyzers.estimate_title_px(title) if title else 0,
                "h1_count": int(pa.get("h1_count") or 0),
                "h1_text": _sanitize(h1, 240),
                "word_count": int(pa.get("word_count") or 0),
                "is_indexable": bool(pa.get("is_indexable", True)),
                "jsonld_types": pa.get("jsonld_types") or [],
            },
        )
        if verified:
            if mission:
                updated_mission = store.mark_mission_verified_live(int(mission["id"]), verification_note=detail)
            else:
                ad_hoc = store.create_mission(
                    pid,
                    skill_name="live-verified-update",
                    title=f"Verified live update on {urlparse(safe_url).path or '/'}",
                    deliverable_md=detail,
                    target_url=safe_url,
                    verify_rule={"check_type": ctype, "expected": exp},
                    status="shipped",
                )
                updated_mission = store.mark_mission_verified_live(int(ad_hoc["id"]), verification_note=detail)
            growth_update = compute_growth_score_for_project(store, pid)

    return {
        "verified": verified,
        "url": safe_url,
        "check_type": ctype,
        "expected": exp,
        "detail": detail,
        "mission": updated_mission,
        "updated_growth_score": growth_update,
    }


def handle_verify_shipped_live(args: dict[str, Any], **kwargs: Any) -> str:
    store = get_store()
    proj, ux_mode, _chat_id = _resolve_project_and_mode(store, args, kwargs)
    mission = store.get_mission(int(args["mission_id"])) if args.get("mission_id") is not None else None
    if mission and not proj:
        proj = store.get_project(project_id=int(mission["project_id"]))
    ver = _run_live_verification(
        store,
        proj,
        mission=mission,
        url=args.get("url"),
        check_type=args.get("check_type"),
        expected=args.get("expected"),
    )
    ver["ok"] = True
    ver["ux_mode"] = ux_mode
    return _json_out(ver)


# ----------------------------------------------------------------------
# 12. seo_compute_growth_score
# ----------------------------------------------------------------------
def handle_compute_growth_score(args: dict[str, Any], **kwargs: Any) -> str:
    store = get_store()
    proj, ux_mode, _chat_id = _resolve_project_and_mode(store, args, kwargs)
    if not proj:
        return _json_out({"ok": False, "error": "Please add a website first before computing your Growth Score."})
    res = compute_growth_score_for_project(store, int(proj["id"]), week_iso=args.get("week_iso"))
    res["ux_mode"] = ux_mode
    res["domain"] = proj["domain"]
    return _json_out(res)


# ----------------------------------------------------------------------
# 13. seo_connect_google_oauth
# ----------------------------------------------------------------------
def handle_connect_google_oauth(args: dict[str, Any], **kwargs: Any) -> str:
    store = get_store()
    proj, ux_mode, _chat_id = _resolve_project_and_mode(store, args, kwargs)
    if not proj:
        return _json_out({"ok": False, "error": "Please add your website first, then connect your free Google report."})
    pid = int(proj["id"])
    end_user_id = str(proj.get("treg_end_user_id") or f"tuik-seo-{proj['slug']}")

    # Save optional explicit site URL / GA4 property ID
    upd: dict[str, Any] = {}
    if not proj.get("treg_end_user_id"):
        upd["treg_end_user_id"] = end_user_id
    if args.get("gsc_site_url"):
        upd["gsc_site_url"] = str(args["gsc_site_url"]).strip()
    if args.get("ga4_property_id"):
        upd["ga4_property_id"] = str(args["ga4_property_id"]).strip()
    if upd:
        proj = store.update_project_fields(pid, **upd) or proj

    action = str(args.get("action") or "connect_url").strip().lower()
    if action == "status":
        status = _treg.check_managed_auth_status(end_user_id)
        return _json_out(
            {
                "ok": True,
                "ux_mode": ux_mode,
                "domain": proj["domain"],
                "cost_note": "$0.00 (free first-party Google connection)",
                "saved_gsc_site_url": proj.get("gsc_site_url"),
                "saved_ga4_property_id": proj.get("ga4_property_id"),
                "oauth_status": status,
            }
        )

    platforms = args.get("platforms") or ["google-search-console", "google-analytics"]
    conn = _treg.create_managed_auth_connect_url(end_user_id, platforms=platforms)
    return _json_out(
        {
            "ok": bool(conn.get("ok", True)),
            "ux_mode": ux_mode,
            "domain": proj["domain"],
            "platforms": platforms,
            "cost_note": "100% free ($0 per check, read-only Search Console access)",
            "connect": conn,
            "plain_english_steps": [
                "Tap the Google sign-in link and pick the Google account that owns your website.",
                "Approve read-only access (we never edit your Google settings).",
                "Come back here and say 'Check my Google traffic' to pull real clicks and views.",
            ],
        }
    )


# ----------------------------------------------------------------------
# 14. seo_pull_google_telemetry
# ----------------------------------------------------------------------
def handle_pull_google_telemetry(args: dict[str, Any], **kwargs: Any) -> str:
    store = get_store()
    proj, ux_mode, _chat_id = _resolve_project_and_mode(store, args, kwargs)
    if not proj:
        return _json_out({"ok": False, "error": "Please add your website first."})
    pid = int(proj["id"])
    end_user_id = str(proj.get("treg_end_user_id") or f"tuik-seo-{proj['slug']}")
    report_type = str(args.get("report_type") or "overview").strip().lower()
    days = max(7, min(90, int(args.get("days") or 28)))
    force = bool(args.get("force_refresh", False))
    ttl = 0 if force else CACHE_TTLS_S["google_oauth"]

    status = _treg.check_managed_auth_status(end_user_id)
    connected = bool(
        status.get("connected")
        or status.get("gsc_connected")
        or status.get("ga4_connected")
    )
    if not connected:
        return _json_out(
            {
                "ok": True,
                "connected": False,
                "ux_mode": ux_mode,
                "domain": proj["domain"],
                "fallback_guidance": (
                    "Your free Google search & traffic report isn't connected yet. "
                    "Tap /connect_google (1-tap, $0, read-only) whenever you want real clicks, impressions, "
                    "and AI-assistant referrals. Everything else (website checkups, rankings, AI visibility, "
                    "and buyer threads) works right now without it!"
                ),
            }
        )

    end_dt = datetime.now(UTC).date()
    start_dt = end_dt - timedelta(days=days)
    gsc_site = str(args.get("gsc_site_url") or proj.get("gsc_site_url") or "").strip()
    ga4_prop = str(args.get("ga4_property_id") or proj.get("ga4_property_id") or "").strip()

    # Auto-discover GSC site property if not saved yet
    if not gsc_site and report_type in ("overview", "gsc_performance", "gsc_sitemaps", "gsc_url_inspection"):
        sites_resp = _treg.call_treg(
            VERIFIED_TREG_TOOLS["google_oauth"]["gsc_sites"],
            {},
            store=store,
            project_id=pid,
            end_user_id=end_user_id,
            cache_ttl_s=ttl,
            force_refresh=force,
        )
        for row in _extract_rows_list(sites_resp):
            s_url = str(row.get("siteUrl") or row.get("site_url") or "")
            if proj["domain"] in s_url.lower():
                gsc_site = s_url
                store.update_project_fields(pid, gsc_site_url=gsc_site)
                break
        if not gsc_site:
            gsc_site = f"sc-domain:{proj['domain']}"

    out: dict[str, Any] = {
        "ok": True,
        "connected": True,
        "ux_mode": ux_mode,
        "domain": proj["domain"],
        "window_days": days,
        "cost_usd": 0.0,
    }

    if report_type in ("overview", "gsc_performance") and gsc_site:
        perf_resp = _treg.call_treg(
            VERIFIED_TREG_TOOLS["google_oauth"]["gsc_performance"],
            {
                "siteUrl": gsc_site,
                "startDate": start_dt.isoformat(),
                "endDate": end_dt.isoformat(),
                "dimensions": ["query", "page"],
                "rowLimit": 50,
            },
            store=store,
            project_id=pid,
            end_user_id=end_user_id,
            cache_ttl_s=ttl,
            force_refresh=force,
        )
        rows = _extract_rows_list(perf_resp)
        total_clicks = sum(int(r.get("clicks") or 0) for r in rows)
        total_impr = sum(int(r.get("impressions") or 0) for r in rows)
        low_ctr_wins = [
            {
                "query": _sanitize((r.get("keys") or [""])[0], 140),
                "page": (r.get("keys") or ["", ""])[1] if len(r.get("keys") or []) > 1 else "",
                "impressions": int(r.get("impressions") or 0),
                "clicks": int(r.get("clicks") or 0),
                "ctr_pct": round(float(r.get("ctr") or 0.0) * 100.0, 2),
                "avg_position": round(float(r.get("position") or 0.0), 1),
            }
            for r in rows
            if int(r.get("impressions") or 0) >= 50 and float(r.get("ctr") or 0.0) < 0.03
        ][:10]
        out["search_traffic"] = {
            "property": gsc_site,
            "total_clicks": total_clicks,
            "total_impressions": total_impr,
            "low_click_rate_title_opportunities": low_ctr_wins,
            "top_rows": rows[:15],
        }

    if report_type == "gsc_sitemaps" and gsc_site:
        sm_resp = _treg.call_treg(
            VERIFIED_TREG_TOOLS["google_oauth"]["gsc_sitemaps"],
            {"siteUrl": gsc_site},
            store=store,
            project_id=pid,
            end_user_id=end_user_id,
            cache_ttl_s=ttl,
            force_refresh=force,
        )
        out["sitemaps"] = _extract_treg_payload(sm_resp)

    if report_type == "gsc_url_inspection" and gsc_site:
        inspect_target = str(args.get("inspect_url") or proj["base_url"])
        insp_resp = _treg.call_treg(
            VERIFIED_TREG_TOOLS["google_oauth"]["gsc_url_inspection"],
            {"siteUrl": gsc_site, "inspectionUrl": _validate_url(inspect_target)},
            store=store,
            project_id=pid,
            end_user_id=end_user_id,
            cache_ttl_s=ttl,
            force_refresh=force,
        )
        out["url_inspection"] = _extract_treg_payload(insp_resp)

    if report_type in ("overview", "ga4_organic_and_ai") and ga4_prop:
        clean_ga4_id = ga4_prop.removeprefix("properties/").strip()
        ga_resp = _treg.call_treg(
            VERIFIED_TREG_TOOLS["google_oauth"]["ga4_report"],
            {
                "property_id": clean_ga4_id,
                "dateRanges": [{"startDate": f"{days}daysAgo", "endDate": "today"}],
                "dimensions": [{"name": "sessionSource"}],
                "metrics": [{"name": "sessions"}, {"name": "conversions"}],
            },
            store=store,
            project_id=pid,
            end_user_id=end_user_id,
            cache_ttl_s=ttl,
            force_refresh=force,
        )
        ga_rows = _extract_rows_list(ga_resp)
        ai_re = re.compile(AI_REFERRAL_REGEX, re.IGNORECASE)
        ai_referrals = [r for r in ga_rows if ai_re.search(json.dumps(r, ensure_ascii=False))]
        out["analytics_sessions"] = {
            "property_id": ga4_prop,
            "total_sources": len(ga_rows),
            "ai_assistant_referrals": ai_referrals[:15],
            "top_sources": ga_rows[:15],
        }

    return _json_out(out)


# ----------------------------------------------------------------------
# 15. seo_lint_draft
# ----------------------------------------------------------------------
def handle_lint_draft(args: dict[str, Any], **kwargs: Any) -> str:
    store = get_store()
    _proj, ux_mode, _chat_id = _resolve_project_and_mode(store, args, kwargs)
    text = str(args.get("text") or "").strip()
    title = str(args.get("title") or "").strip()
    ctype = str(args.get("content_type") or "article").strip().lower()

    if not text and not title:
        return _json_out({"ok": False, "error": "Provide text or title to lint."})

    slop = _analyzers.lint_ai_slop(text or title)
    slop_hits = int(slop.get("total_hits") or slop.get("hit_count") or len(slop.get("issues") or []))

    title_check: dict[str, Any] | None = None
    target_title = title or (text if ctype == "title" else "")
    if target_title:
        px = int(_analyzers.estimate_title_px(target_title))
        t_slop = _analyzers.lint_ai_slop(target_title)
        t_hits = int(t_slop.get("total_hits") or t_slop.get("hit_count") or len(t_slop.get("issues") or []))
        title_check = {
            "title": target_title,
            "chars": len(target_title),
            "pixel_est": px,
            "fits_google_desktop": px <= 580 and len(target_title) <= 60,
            "ideal_40_to_55_chars": 40 <= len(target_title) <= 55,
            "slop_hits": t_hits,
        }

    answer_readiness: dict[str, Any] | None = None
    if ctype in ("article", "vs_page", "landing_page") and text:
        pseudo_page = {
            "title": target_title,
            "word_count": len(text.split()),
            "qa_h2_count": len(re.findall(r"(?m)^##\s+.*\?$", text)),
            "html_table_count": 1 if ("<table" in text.lower() or "\n|---" in text or "| ---" in text) else 0,
            "jsonld_types": ["FAQPage"] if "application/ld+json" in text.lower() else [],
        }
        answer_readiness = _analyzers.score_aeo_readiness(pseudo_page, text)

    passed = slop_hits == 0 and (title_check is None or (title_check["fits_google_desktop"] and title_check["slop_hits"] == 0))
    return _json_out(
        {
            "ok": True,
            "ux_mode": ux_mode,
            "passed": passed,
            "slop_hits": slop_hits,
            "slop_report": slop,
            "title_check": title_check,
            "answer_readiness": answer_readiness,
            "plain_english_verdict": (
                "Clean and human-sounding: ready to share!"
                if passed
                else "Needs a quick polish before sending: remove any flagged dashes, semicolons, buzzwords, or long title truncation."
            ),
        }
    )


# ----------------------------------------------------------------------
# 16. seo_render_card
# ----------------------------------------------------------------------
def handle_render_card(args: dict[str, Any], **kwargs: Any) -> str:
    store = get_store()
    proj, ux_mode, _chat_id = _resolve_project_and_mode(store, args, kwargs)
    if not proj:
        return _json_out({"ok": False, "error": "Please add a website first before rendering a visual card."})
    pid = int(proj["id"])
    card_type = str(args.get("card_type") or "growth_scorecard").strip().lower()

    if card_type == "growth_scorecard":
        momentum = store.get_latest_momentum(pid)
        if not momentum:
            computed = compute_growth_score_for_project(store, pid)
            momentum = computed.get("snapshot") or {}
        vault = store.get_vault_stats(pid)
        spend_7d = store.get_spend_summary(pid, days=7)
        out_path = render_growth_scorecard(proj, momentum, vault, spend_7d, ux_mode=ux_mode)
    elif card_type == "ai_visibility":
        summary = store.get_ai_visibility_summary(pid, days=30)
        comps = summary.get("competitor_shares") or [
            {"name": c["name"], "mention_pct": 0.0, "cited_pct": 0.0}
            for c in store.list_competitors(pid)[:4]
        ]
        out_path = render_ai_visibility_card(proj, summary.get("engines") or [], comps, ux_mode=ux_mode)
    elif card_type == "growth_trend":
        history = store.get_momentum_history(pid, weeks=12)
        if not history:
            compute_growth_score_for_project(store, pid)
            history = store.get_momentum_history(pid, weeks=12)
        out_path = render_growth_trend_card(proj, history, ux_mode=ux_mode)
    else:
        return _json_out(
            {
                "ok": False,
                "error": f"Unknown card_type '{card_type}'. Choose growth_scorecard, ai_visibility, or growth_trend.",
            }
        )

    return _json_out(
        {
            "ok": True,
            "card_type": card_type,
            "ux_mode": ux_mode,
            "image_path": out_path,
            "media_directive": f"MEDIA:{out_path}",
            "instruction": f"Emit this line alone on its own line in your response to attach the image:\nMEDIA:{out_path}",
        }
    )
