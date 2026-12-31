"""Register Lead Sourcing Agent tools in Hermes's lead_sourcing_tools toolset."""
from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

_DIR = str(Path(__file__).resolve().parent)
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

import ls_composio_client as _comp  # noqa: E402
import ls_store as _store  # noqa: E402
import ls_treg_client as _treg  # noqa: E402
import ls_zernio_client as _zernio  # noqa: E402

TOOLSET = "lead_sourcing_tools"


def _thread_key(kwargs: dict[str, Any]) -> str:
    return str(kwargs.get("thread_key") or kwargs.get("session_id") or "default")


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False)


def _icp_upsert_action(a: dict[str, Any]) -> dict[str, Any]:
    return _store.upsert_icp(
        slot_id=str(a.get("slot_id") or ""),
        name=str(a.get("name") or ""),
        source_type=str(a.get("source_type") or "manual"),
        source_ref=str(a.get("source_ref") or ""),
        summary=str(a.get("summary") or ""),
        target_titles=a.get("target_titles"),
        adjacent_titles=a.get("adjacent_titles"),
        industries=a.get("industries"),
        headcount_bands=a.get("headcount_bands"),
        geos=a.get("geos"),
        exclusions=a.get("exclusions"),
        pain_points=a.get("pain_points"),
        intent_clusters=a.get("intent_clusters"),
        golden_examples=a.get("golden_examples"),
        disqualifiers=a.get("disqualifiers"),
        languages=a.get("languages"),
        brief=a.get("brief"),
        set_active=bool(a.get("set_active", True)),
    )


def _icp_get_brief_action(a: dict[str, Any]) -> dict[str, Any]:
    return _store.get_icp_brief(slot_id=str(a.get("slot_id") or ""))


def _icp_add_example_action(a: dict[str, Any]) -> dict[str, Any]:
    return _store.add_icp_golden_example(
        name=str(a.get("example_name") or a.get("name") or ""),
        url=str(a.get("example_url") or a.get("url") or ""),
        why_great=str(a.get("why_great") or a.get("learning") or ""),
        slot_id=str(a.get("slot_id") or ""),
    )


def _icp_add_disqualifier_action(a: dict[str, Any]) -> dict[str, Any]:
    return _store.add_icp_disqualifier(
        str(a.get("disqualifier") or a.get("pattern") or a.get("learning") or ""),
        slot_id=str(a.get("slot_id") or ""),
    )


def _icp_set_clusters_action(a: dict[str, Any]) -> dict[str, Any]:
    return _store.set_icp_intent_clusters(
        a.get("intent_clusters") or [],
        slot_id=str(a.get("slot_id") or ""),
        merge=bool(a.get("merge", False)),
    )


def _icp_list_action(_a: dict[str, Any]) -> dict[str, Any]:
    out = _store.list_icps()
    out["unit_cost_guide"] = _store.get_measured_unit_costs()
    return out


def _icp_switch_action(a: dict[str, Any]) -> dict[str, Any]:
    return _store.switch_active_icp(str(a.get("slot_id") or ""))


def _icp_add_learning_action(a: dict[str, Any]) -> dict[str, Any]:
    return _store.add_icp_learning(str(a.get("learning") or ""), slot_id=str(a.get("slot_id") or ""))


def _icp_forget_learning_action(a: dict[str, Any]) -> dict[str, Any]:
    return _store.forget_icp_learning(
        str(a.get("pattern") or a.get("learning") or ""),
        slot_id=str(a.get("slot_id") or ""),
    )


def _icp_delete_action(a: dict[str, Any]) -> dict[str, Any]:
    return _store.delete_icp(str(a.get("slot_id") or ""))


_ICP_ACTION_HANDLERS = {
    "get_all": _icp_list_action,
    "list": _icp_list_action,
    "get": _icp_list_action,
    "upsert": _icp_upsert_action,
    "save": _icp_upsert_action,
    "create": _icp_upsert_action,
    "update": _icp_upsert_action,
    "switch": _icp_switch_action,
    "add_learning": _icp_add_learning_action,
    "forget_learning": _icp_forget_learning_action,
    "add_example": _icp_add_example_action,
    "add_disqualifier": _icp_add_disqualifier_action,
    "set_intent_clusters": _icp_set_clusters_action,
    "get_brief": _icp_get_brief_action,
    "delete": _icp_delete_action,
}


def _handle_icp_manage(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    act = str(a.get("action") or "get_all").strip().lower()
    handler = _ICP_ACTION_HANDLERS.get(act)
    if handler is None:
        return _json({"ok": False, "error": f"Unknown ICP action: {act}"})
    return _json(handler(a))


def _handle_people_search(args: dict[str, Any] | None = None, **kw: Any) -> str:
    a = args or {}
    return _json(_treg.people_search(
        query=str(a.get("query") or ""),
        titles=a.get("titles"),
        exclude_titles=a.get("exclude_titles"),
        company_domain=str(a.get("company_domain") or ""),
        company_domains=a.get("company_domains") if isinstance(a.get("company_domains"), list) else None,
        company_name=str(a.get("company_name") or ""),
        industries=a.get("industries"),
        exclude_industries=a.get("exclude_industries"),
        headcount_bands=a.get("headcount_bands"),
        locations=a.get("locations"),
        countries=a.get("countries") if isinstance(a.get("countries"), list) else None,
        keywords=str(a.get("keywords") or ""),
        posted_on_linkedin=bool(a.get("posted_on_linkedin", False)),
        recently_changed_jobs=bool(a.get("recently_changed_jobs", False)),
        full_name=str(a.get("full_name") or ""),
        limit=int(a.get("limit") or 20),
        total_limit=int(a.get("total_limit") or 0),
        append=bool(a.get("append", False)),
        campaign=str(a.get("campaign") or ""),
        thread_key=_thread_key(kw),
    ))


def _handle_social_search(args: dict[str, Any] | None = None, **kw: Any) -> str:
    a = args or {}
    return _json(_treg.social_search(
        user_prompt=str(a.get("user_prompt") or ""),
        query=str(a.get("query") or ""),
        queries=a.get("queries") if isinstance(a.get("queries"), list) else None,
        use_icp_clusters=bool(a.get("use_icp_clusters", False)),
        cluster_names=a.get("cluster_names") if isinstance(a.get("cluster_names"), list) else None,
        platform=str(a.get("platform") or ""),
        time_window=str(a.get("time_window") or ""),
        exclude_replies=bool(a.get("exclude_replies", True)),
        exclude_company_pages=bool(a.get("exclude_company_pages", True)),
        exclude_hiring=bool(a.get("exclude_hiring", True)),
        exclude_vendor_bait=bool(a.get("exclude_vendor_bait", True)),
        score_leads=bool(a.get("score_leads", True)),
        min_score=int(a.get("min_score") if a.get("min_score") is not None else 55),
        intent_context=str(a.get("intent_context") or ""),
        dedupe_seen=bool(a.get("dedupe_seen", False)),
        mark_seen=bool(a.get("mark_seen", False)),
        mark_rejected_seen=bool(a.get("mark_rejected_seen", False)),
        verified_only=bool(a.get("verified_only", False)),
        seen_lookback_days=int(a.get("seen_lookback_days") or 30),
        append=bool(a.get("append", False)),
        language=str(a.get("language") or ""),
        limit=int(a.get("limit") or 30),
        thread_key=_thread_key(kw),
    ))


def _handle_company_search(args: dict[str, Any] | None = None, **kw: Any) -> str:
    a = args or {}
    return _json(_treg.company_search(
        query=str(a.get("query") or ""),
        industries=a.get("industries"),
        headcount_bands=a.get("headcount_bands"),
        locations=a.get("locations"),
        countries=a.get("countries") if isinstance(a.get("countries"), list) else None,
        technologies=a.get("technologies"),
        keywords=str(a.get("keywords") or ""),
        min_revenue_usd=a.get("min_revenue_usd"),
        max_revenue_usd=a.get("max_revenue_usd"),
        limit=int(a.get("limit") or 20),
        append=bool(a.get("append", False)),
        campaign=str(a.get("campaign") or ""),
        thread_key=_thread_key(kw),
    ))


def _handle_company_enrich(args: dict[str, Any] | None = None, **kw: Any) -> str:
    a = args or {}
    return _json(_treg.company_enrich(
        domain=str(a.get("domain") or ""),
        company_name=str(a.get("company_name") or ""),
        thread_key=_thread_key(kw),
    ))


def _handle_company_signals(args: dict[str, Any] | None = None, **kw: Any) -> str:
    a = args or {}
    return _json(_treg.company_signals(
        domain=str(a.get("domain") or ""),
        job_title=str(a.get("job_title") or ""),
        country=str(a.get("country") or ""),
        include_jobs=bool(a.get("include_jobs", True)),
        include_tech=bool(a.get("include_tech", True)),
        include_funding=bool(a.get("include_funding", True)),
        include_news=bool(a.get("include_news", True)),
        posted_within_days=int(a.get("posted_within_days") or 30),
        limit=int(a.get("limit") or 15),
        thread_key=_thread_key(kw),
    ))


def _handle_enrich_contacts(args: dict[str, Any] | None = None, **kw: Any) -> str:
    a = args or {}
    return _json(_treg.enrich_contacts(
        people=a.get("people"),
        use_active_list=bool(a.get("use_active_list", False)),
        find_email=bool(a.get("find_email", True)),
        find_phone=bool(a.get("find_phone", False)),
        verify_email=bool(a.get("verify_email", True)),
        limit=int(a.get("limit") or 25),
        offset=int(a.get("offset") or 0),
        skip_already_enriched=bool(a.get("skip_already_enriched", False)),
        campaign=str(a.get("campaign") or ""),
        list_key=str(a.get("list_key") or ""),
        thread_key=_thread_key(kw),
    ))


def _select_shortlist_rows(a: dict[str, Any], cur_rows: list[Any]) -> list[Any] | None:
    explicit_rows = a.get("rows") if isinstance(a.get("rows"), list) else None
    if explicit_rows is not None:
        return [r for r in explicit_rows if isinstance(r, dict)]
    keep_idx = a.get("keep_indices") if isinstance(a.get("keep_indices"), list) else None
    if keep_idx is not None and cur_rows:
        wanted = {int(i) for i in keep_idx if str(i).isdigit()}
        return [r for idx, r in enumerate(cur_rows, start=1) if idx in wanted]
    drop_idx = a.get("drop_indices") if isinstance(a.get("drop_indices"), list) else None
    if drop_idx is not None and cur_rows:
        dropped = {int(i) for i in drop_idx if str(i).isdigit()}
        return [r for idx, r in enumerate(cur_rows, start=1) if idx not in dropped]
    return None


def _save_active_shortlist(a: dict[str, Any], tkey: str, active: dict[str, Any] | None) -> str:
    cur_rows = list(active["rows"]) if active and active.get("rows") else []
    new_rows = _select_shortlist_rows(a, cur_rows)
    if new_rows is None:
        return _json({"ok": False, "error": "Provide rows, keep_indices, or drop_indices for save_shortlist."})
    saved = _store.save_active_list(
        thread_key=tkey,
        list_name=str(a.get("list_name") or f"Curated Shortlist ({len(new_rows)})"),
        list_kind=(active.get("list_kind") if active else "people") or "people",
        rows=new_rows,
        source_query=(active.get("source_query") if active else "curated") or "curated",
        append=False,
        replace=True,
    )
    return _json({"ok": True, **saved, "rows": new_rows[:25], "total_rows": len(new_rows), "csv_recommended": len(new_rows) > 100})


_COMPACT_LIST_KEYS = (
    "full_name", "name", "title", "company_name", "company", "company_domain", "domain",
    "location", "detected_geo", "geo_fit", "email", "email_status", "phone",
    "linkedin_url", "profile_url", "post_url", "score", "classification", "headcount",
    "industry", "why_fit",
)
_EXCLUDED_QUALIFIED_CLASSES = frozenset({"vendor", "recruiter", "noise", "diy_builder"})


def _filter_qualified_list_rows(rows: list[Any], *, only_qualified: bool) -> list[Any]:
    if not only_qualified:
        return list(rows)
    return [
        r for r in rows
        if isinstance(r, dict) and str(r.get("classification") or "").strip().lower() not in _EXCLUDED_QUALIFIED_CLASSES
    ]


def _format_active_list_page_rows(page_rows: list[Any], *, offset: int) -> list[dict[str, Any]]:
    compact = len(page_rows) > 15
    rendered_rows: list[dict[str, Any]] = []
    for idx_in_list, row in enumerate(page_rows, start=offset + 1):
        if not isinstance(row, dict):
            continue
        if not compact:
            rendered_rows.append({"index": idx_in_list, **row})
            continue
        item: dict[str, Any] = {"index": idx_in_list}
        for k in _COMPACT_LIST_KEYS:
            v = row.get(k)
            if v not in (None, "", []):
                item[k] = v[:180] if isinstance(v, str) and len(v) > 180 else v
        rendered_rows.append(item)
    return rendered_rows


def _handle_active_list_manage(args: dict[str, Any] | None = None, **kw: Any) -> str:
    a = args or {}
    act = str(a.get("action") or "get").strip().lower()
    tkey = _thread_key(kw)
    if act == "list":
        cid = _store.resolve_chat_id_for_thread(tkey)
        return _json({"ok": True, "lists": _store.list_saved_lists(limit=15, chat_id=cid)})
    list_key = str(a.get("list_key") or "").strip()
    campaign = str(a.get("campaign") or "").strip()
    if not list_key and campaign:
        list_key = _store.normalize_campaign_key(campaign, "")
    active = _store.get_active_list_for_chat(tkey, list_key=list_key)
    if act == "save_shortlist":
        return _save_active_shortlist(a, tkey, active)
    if not active:
        return _json({"ok": False, "error": "No active list in this thread or recent digest yet."})

    all_rows = _filter_qualified_list_rows(list(active.get("rows") or []), only_qualified=bool(a.get("only_qualified", False)))
    offset = max(0, int(a.get("offset") or 0))
    lim = max(1, min(100, int(a.get("limit") or 20)))
    page_rows = all_rows[offset : offset + lim]
    total_rows = len(all_rows)
    next_offset = offset + len(page_rows)
    rendered_rows = _format_active_list_page_rows(page_rows, offset=offset)
    return _json({
        "ok": True,
        "thread_key": active["thread_key"],
        "list_name": active["list_name"],
        "list_kind": active["list_kind"],
        "source_query": active["source_query"],
        "delivered_via": active.get("delivered_via", ""),
        "offset": offset,
        "limit": lim,
        "returned_count": len(rendered_rows),
        "total_rows": total_rows,
        "remaining_rows": max(0, total_rows - next_offset),
        "has_more": next_offset < total_rows,
        "next_offset": next_offset,
        "csv_recommended": total_rows > 100,
        "rows": rendered_rows,
    })


def _handle_export_csv(args: dict[str, Any] | None = None, **kw: Any) -> str:
    a = args or {}
    list_key = str(a.get("list_key") or "").strip()
    campaign = str(a.get("campaign") or "").strip()
    if not list_key and campaign:
        list_key = _store.normalize_campaign_key(campaign, "")
    return _json(_comp.export_csv(
        filename_prefix=str(a.get("filename_prefix") or "leads"),
        thread_key=_thread_key(kw),
        explicit_request=bool(a.get("explicit_request", False)),
        only_qualified=bool(a.get("only_qualified", True)),
        list_key=list_key,
    ))


def _handle_integrations_status(_args: dict[str, Any] | None = None, **_kw: Any) -> str:
    return _json(_comp.integrations_status())


def _handle_connect_integration(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    return _json(_comp.connect_integration(str(a.get("app") or "")))


def _handle_crm_read(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    return _json(_comp.crm_read(
        crm=str(a.get("crm") or "hubspot"),
        object_type=str(a.get("object_type") or "deals"),
        limit=int(a.get("limit") or 25),
    ))


def _handle_crm_push_leads(args: dict[str, Any] | None = None, **kw: Any) -> str:
    a = args or {}
    return _json(_comp.crm_push_leads(
        crm=str(a.get("crm") or "hubspot"),
        use_active_list=bool(a.get("use_active_list", True)),
        leads=a.get("leads"),
        limit=int(a.get("limit") or 25),
        thread_key=_thread_key(kw),
    ))


def _handle_sheets_export(args: dict[str, Any] | None = None, **kw: Any) -> str:
    a = args or {}
    return _json(_comp.sheets_export(
        title=str(a.get("title") or "Sourced Leads"),
        spreadsheet_id=str(a.get("spreadsheet_id") or ""),
        sheet_name=str(a.get("sheet_name") or ""),
        use_active_list=bool(a.get("use_active_list", True)),
        rows=a.get("rows"),
        thread_key=_thread_key(kw),
    ))


def _handle_docs_create(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    return _json(_comp.docs_create(
        title=str(a.get("title") or "Lead Sourcing Brief"),
        content=str(a.get("content") or ""),
    ))


def _handle_email_outreach(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    return _json(_comp.email_outreach(
        provider=str(a.get("provider") or "auto"),
        action=str(a.get("action") or "draft"),
        to=str(a.get("to") or ""),
        subject=str(a.get("subject") or ""),
        body=str(a.get("body") or ""),
        is_html=bool(a.get("is_html", False)),
    ))


def _handle_social_outreach(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    return _json(_zernio.social_outreach(
        action=str(a.get("action") or "list_accounts"),
        platform=str(a.get("platform") or "linkedin"),
        message=str(a.get("message") or ""),
        content=str(a.get("content") or ""),
        conversation_id=str(a.get("conversation_id") or ""),
        recipient_id=str(a.get("recipient_id") or ""),
        post_id=str(a.get("post_id") or ""),
        comment_id=str(a.get("comment_id") or ""),
        mode=str(a.get("mode") or "now"),
        scheduled_for=str(a.get("scheduled_for") or ""),
        first_comment=str(a.get("first_comment") or ""),
        account_id=str(a.get("account_id") or ""),
        scopes=str(a.get("scopes") or ""),
        redirect_url=str(a.get("redirect_url") or ""),
    ))


TOOL_SPECS = (
    (
        "ls_icp_manage",
        "Manage up to 3 saved ICP profiles, active ICP focus, intent clusters, golden examples, disqualifiers, and learnings.",
        {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "get_all",
                        "upsert",
                        "switch",
                        "add_learning",
                        "forget_learning",
                        "add_example",
                        "add_disqualifier",
                        "set_intent_clusters",
                        "get_brief",
                        "delete",
                    ],
                },
                "slot_id": {"type": "string"},
                "name": {"type": "string"},
                "source_type": {"type": "string", "enum": ["crm", "domain", "manual"]},
                "source_ref": {"type": "string"},
                "summary": {"type": "string"},
                "target_titles": {"type": "array", "items": {"type": "string"}},
                "adjacent_titles": {"type": "array", "items": {"type": "string"}},
                "industries": {"type": "array", "items": {"type": "string"}},
                "headcount_bands": {"type": "array", "items": {"type": "string"}},
                "geos": {"type": "array", "items": {"type": "string"}},
                "exclusions": {"type": "array", "items": {"type": "string"}},
                "pain_points": {"type": "array", "items": {"type": "string"}},
                "intent_clusters": {
                    "type": "array",
                    "description": "Structured search playbooks ({name, description, x_queries, linkedin_queries, platforms}).",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "description": "Short cluster label."},
                            "description": {"type": "string", "description": "Buyer pain or intent targeted."},
                            "x_queries": {"type": "array", "items": {"type": "string"}, "description": "2-3 concise X queries."},
                            "linkedin_queries": {"type": "array", "items": {"type": "string"}, "description": "2-3 concise LinkedIn queries."},
                            "platforms": {"type": "array", "items": {"type": "string"}, "description": "Platforms, e.g. ['x', 'linkedin']."},
                        },
                    },
                },
                "golden_examples": {
                    "type": "array",
                    "description": "Model buyer lead examples ({name, url, why_great}).",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "url": {"type": "string"},
                            "why_great": {"type": "string"},
                        },
                    },
                },
                "disqualifiers": {
                    "type": "array",
                    "description": "Explicit bad-fit patterns to exclude (e.g. vendors, recruiters, VA promos).",
                    "items": {"type": "string"},
                },
                "languages": {"type": "array", "items": {"type": "string"}},
                "example_name": {"type": "string", "description": "Author/lead name for action='add_example'."},
                "example_url": {"type": "string", "description": "Post or profile URL for action='add_example'."},
                "why_great": {"type": "string", "description": "Why this example is an ideal buyer for action='add_example'."},
                "disqualifier": {"type": "string", "description": "Bad-fit pattern to exclude for action='add_disqualifier'."},
                "merge": {"type": "boolean", "description": "When action='set_intent_clusters', merge with existing clusters instead of replacing."},
                "learning": {
                    "type": "string",
                    "description": "Durable ICP targeting rule to save when action='add_learning' (max 600 chars, e.g. 'Exclude staffing agencies').",
                },
                "pattern": {
                    "type": "string",
                    "description": "Case-insensitive substring used to match and remove saved learnings when action='forget_learning' (e.g. 'agencies').",
                },
                "brief": {
                    "type": "string",
                    "description": "Optional full verbatim campaign brief, link directory, or outreach rules (up to 64 KB, never truncated) stored on the ICP slot during action='upsert'.",
                },
                "set_active": {"type": "boolean"},
            },
            "required": ["action"],
        },
        _handle_icp_manage,
    ),
    (
        "ls_people_search",
        "Search B2B decision-makers via treg.to (supports titles, exclusions, headcount, recent job changes, and active LinkedIn posters).",
        {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Natural-language description for niche/semantic people search (e.g. 'GTM engineers at Series A fintech startups in Sydney' or 'executive directors of disability nonprofits in Ontario'). Fast (~0.8s, ~$0.007-$0.03), ideal when descriptive criteria fit better than rigid LinkedIn filters.",
                },
                "titles": {"type": "array", "items": {"type": "string"}, "description": "Target decision-maker titles (e.g. ['CEO', 'Executive Director', 'Founder'])."},
                "exclude_titles": {"type": "array", "items": {"type": "string"}},
                "company_domain": {"type": "string"},
                "company_domains": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Batch mode (fastest & cleanest for niche/regional/nonprofit orgs): up to 40 company domains discovered via web_search or company_search, looked up concurrently in ONE call, cached 24h and merged into the saved list.",
                },
                "company_name": {"type": "string"},
                "industries": {"type": "array", "items": {"type": "string"}, "description": "Industry names (e.g. 'Nonprofit Organization Management', 'Software Development', 'Real Estate', 'Hospitals and Health Care')."},
                "exclude_industries": {"type": "array", "items": {"type": "string"}},
                "headcount_bands": {"type": "array", "items": {"type": "string"}, "description": "Employee bands: '1-10', '2-10', '11-50', '51-200', '201-500', '501-1000', '1001-5000', '5001+'."},
                "locations": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "City, state/province, or up to 12 countries in ONE fast query (e.g. ['United States', 'United Kingdom', 'Canada'] with limit=100 fetches 100 total leads in 4 pages = ~$0.10, ideal for N-per-industry sweeps).",
                },
                "countries": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Batch mode: up to 25 countries searched concurrently in ONE call, cached 24h and merged into the saved list. Set total_limit when you want a combined cap spread evenly across countries (e.g. total_limit=100 across 13 countries); omit total_limit only when you want `limit` leads PER country (up to 50/country).",
                },
                "keywords": {"type": "string", "description": "2-4 concise keywords only (avoid long sentences)."},
                "posted_on_linkedin": {"type": "boolean"},
                "recently_changed_jobs": {"type": "boolean"},
                "full_name": {"type": "string"},
                "limit": {"type": "integer", "description": "Max leads to return (1-100 in single-query/locations mode; per-country cap up to 50 in countries batch mode unless total_limit is set)."},
                "total_limit": {"type": "integer", "description": "Optional total cap across ALL targets in batch mode (e.g. total_limit=100 across 13 countries fetches ~8-10 per country on 1 page and trims round-robin to 100 instead of 50x13=650)."},
                "append": {"type": "boolean", "description": "Append & dedupe into the active list instead of overwriting it."},
                "campaign": {"type": "string", "description": "Optional persistent campaign name (e.g. 'real_estate_global') so multi-wave results accumulate safely across turns."},
            },
        },
        _handle_people_search,
    ),
    (
        "ls_social_search",
        "Search recent posts & buyers on X (Twitter) and/or LinkedIn with LLM natural-language scope planning, platform-native query compilation, multi-query batching, deterministic noise filtering (hiring/company/vendor-bait), optional seen-lead deduplication, and AI buyer-intent scoring.",
        {
            "type": "object",
            "properties": {
                "user_prompt": {
                    "type": "string",
                    "description": "Optional natural-language user request; when passed, an LLM planner builds the exact treg.to JSON scope (platform, time_window, matching ICP clusters or platform-native queries, verified_only, language).",
                },
                "query": {"type": "string", "description": "Single search query or short OR phrase."},
                "queries": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of focused sub-queries to run together, merge, dedupe, and score in one pass.",
                },
                "use_icp_clusters": {
                    "type": "boolean",
                    "description": "If true, pull platform-tailored queries dynamically from the Active ICP's saved intent_clusters.",
                },
                "cluster_names": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional subset of intent_cluster names to run when use_icp_clusters=true.",
                },
                "platform": {"type": "string", "enum": ["both", "x", "linkedin"], "description": "Which platform(s) to search (default 'both')."},
                "time_window": {"type": "string", "enum": ["24h", "2d", "3d", "7d", "30d", "any"], "description": "Recency window (default '7d'; supports '2d'/'48h' and '3d')."},
                "verified_only": {"type": "boolean", "description": "Keep only verified authors BEFORE LLM scoring so unverified posts never consume scoring slots (default false)."},
                "exclude_replies": {"type": "boolean", "description": "Exclude X replies to focus on original posts (default true)."},
                "exclude_company_pages": {"type": "boolean", "description": "Drop LinkedIn company/showcase promo pages (default true)."},
                "exclude_hiring": {"type": "boolean", "description": "Drop full-time job postings and recruiter ads (default true)."},
                "score_leads": {"type": "boolean", "description": "Run AI buyer-vs-vendor scoring against intent_context / Active ICP (default true)."},
                "min_score": {"type": "integer", "description": "Minimum 0-100 buyer fit score to keep (default 55)."},
                "intent_context": {"type": "string", "description": "Short natural-language description of what the user wants to find in this run."},
                "dedupe_seen": {"type": "boolean", "description": "Skip posts already seen in previous runs/digests (ideal with 7d rolling cron runs)."},
                "mark_seen": {"type": "boolean", "description": "Record QUALIFIED posts in seen_leads so future dedupe_seen runs only surface brand-new leads."},
                "mark_rejected_seen": {"type": "boolean", "description": "Also mark rejected posts as seen (leave false during interactive query tuning so reruns can reconsider them)."},
                "append": {"type": "boolean", "description": "Append & dedupe qualified leads into the thread's active list instead of replacing."},
                "language": {"type": "string", "description": "Optional ISO language filter for X (e.g. 'en')."},
                "limit": {"type": "integer", "description": "Maximum qualified leads to keep (1-150, default 30)."},
            },
        },
        _handle_social_search,
    ),
    (
        "ls_company_search",
        "Discover target companies by industry, headcount, location, technology, keywords, or revenue.",
        {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Natural-language company description for niche/semantic discovery (e.g. 'AI agent startups in Europe' or 'independent dental clinics in Austin Texas'). Fast (~1s, ~$0.007-$0.03).",
                },
                "industries": {"type": "array", "items": {"type": "string"}},
                "headcount_bands": {"type": "array", "items": {"type": "string"}},
                "locations": {"type": "array", "items": {"type": "string"}},
                "countries": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Batch mode: up to 25 countries to discover companies concurrently in ONE call (24h cached).",
                },
                "technologies": {"type": "array", "items": {"type": "string"}},
                "keywords": {"type": "string"},
                "min_revenue_usd": {"type": "integer"},
                "max_revenue_usd": {"type": "integer"},
                "limit": {"type": "integer"},
                "append": {"type": "boolean"},
                "campaign": {"type": "string", "description": "Optional persistent campaign name for saving discovered companies across waves."},
            },
        },
        _handle_company_search,
    ),
    (
        "ls_company_enrich",
        "Enrich ONE specific company's firmographics by domain or name (cache-first). Reserve for 1-3 named accounts when deep company research is requested; NEVER call in a loop across 5+ companies returned by ls_people_search (ls_people_search already filters by headcount/industry and ls_enrich_contacts resolves domains automatically).",
        {
            "type": "object",
            "properties": {"domain": {"type": "string"}, "company_name": {"type": "string"}},
        },
        _handle_company_enrich,
    ),
    (
        "ls_company_signals",
        "Pull company buying signals (open job postings, tech stack, funding events, news) or discover companies hiring a target role.",
        {
            "type": "object",
            "properties": {
                "domain": {"type": "string"},
                "job_title": {"type": "string"},
                "country": {"type": "string"},
                "include_jobs": {"type": "boolean"},
                "include_tech": {"type": "boolean"},
                "include_funding": {"type": "boolean"},
                "include_news": {"type": "boolean"},
                "posted_within_days": {"type": "integer"},
                "limit": {"type": "integer"},
            },
        },
        _handle_company_signals,
    ),
    (
        "ls_enrich_contacts",
        "Find and verify work emails and optional phone numbers for saved list/campaign contacts or named people (cache-first). Prefer campaign, list_key, or use_active_list=true over passing inline people.",
        {
            "type": "object",
            "properties": {
                "people": {
                    "type": "array",
                    "description": "Optional explicit contacts to enrich. Prefer campaign/list_key/use_active_list=true for saved lists.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "full_name": {"type": "string", "description": "Full name of the contact."},
                            "first_name": {"type": "string"},
                            "last_name": {"type": "string"},
                            "title": {"type": "string"},
                            "company_name": {"type": "string"},
                            "company_domain": {"type": "string", "description": "Company website domain (e.g. 'acme.com')."},
                            "linkedin_url": {"type": "string", "description": "LinkedIn profile URL (/in/...)."},
                            "email": {"type": "string", "description": "Known email to verify, if any."},
                        },
                    },
                },
                "use_active_list": {"type": "boolean"},
                "find_email": {"type": "boolean"},
                "find_phone": {"type": "boolean"},
                "verify_email": {"type": "boolean"},
                "limit": {"type": "integer"},
                "offset": {"type": "integer", "description": "0-based offset into the active or campaign list when enriching in chunks."},
                "skip_already_enriched": {"type": "boolean", "description": "Skip rows that already have a verified/terminal email_status so chunked enrichment never double-spends."},
                "campaign": {"type": "string", "description": "Optional campaign name to enrich in place (merges results without dropping untouched rows)."},
                "list_key": {"type": "string", "description": "Optional saved list thread_key from ls_active_list_manage."},
            },
        },
        _handle_enrich_contacts,
    ),
    (
        "ls_active_list_manage",
        "Inspect, paginate, list, or curate the active sourced/enriched list (including recent cron digests delivered to this chat).",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["get", "list", "save_shortlist"]},
                "offset": {"type": "integer", "description": "0-based pagination offset for action='get' (default 0)."},
                "limit": {"type": "integer", "description": "Page size for action='get' (1-100, default 20)."},
                "list_key": {"type": "string", "description": "Optional thread_key from action='list' to inspect an earlier list or digest."},
                "campaign": {"type": "string", "description": "Optional campaign name (e.g. 'real_estate_global') to inspect/paginate."},
                "only_qualified": {"type": "boolean", "description": "Exclude vendor/recruiter/noise rows when paginating."},
                "keep_indices": {"type": "array", "items": {"type": "integer"}, "description": "1-based row numbers to keep when action='save_shortlist'."},
                "drop_indices": {"type": "array", "items": {"type": "integer"}, "description": "1-based row numbers to drop when action='save_shortlist'."},
                "list_name": {"type": "string"},
            },
        },
        _handle_active_list_manage,
    ),
    (
        "ls_export_csv",
        "Export the qualified active list to a clean CSV file ONLY when there are MORE than 100 leads, or when the user explicitly asks for a CSV download (set explicit_request=true).",
        {
            "type": "object",
            "properties": {
                "filename_prefix": {"type": "string"},
                "explicit_request": {
                    "type": "boolean",
                    "description": "Set true ONLY when the user explicitly asked for a CSV file despite having <= 100 leads.",
                },
                "only_qualified": {"type": "boolean", "description": "Exclude disqualified vendor/recruiter/noise rows (default true)."},
                "list_key": {"type": "string"},
                "campaign": {"type": "string", "description": "Optional campaign name to export directly."},
            },
        },
        _handle_export_csv,
    ),
    (
        "ls_integrations_status",
        "Check connection status for Gmail, Microsoft Outlook, HubSpot, Pipedrive, Attio, Google Sheets, and Google Docs.",
        {"type": "object", "properties": {}},
        _handle_integrations_status,
    ),
    (
        "ls_connect_integration",
        "Generate a 1-click sign-in link for Gmail, Microsoft Outlook, HubSpot, Pipedrive, Attio, Google Sheets, or Google Docs.",
        {
            "type": "object",
            "properties": {
                "app": {"type": "string", "enum": ["gmail", "outlook", "hubspot", "pipedrive", "attio", "googlesheets", "googledocs"]},
            },
            "required": ["app"],
        },
        _handle_connect_integration,
    ),
    (
        "ls_crm_read",
        "Read deals, contacts, or companies from a connected CRM (HubSpot, Pipedrive, Attio) for ICP discovery or dedupe.",
        {
            "type": "object",
            "properties": {
                "crm": {"type": "string", "enum": ["hubspot", "pipedrive", "attio"]},
                "object_type": {"type": "string", "enum": ["deals", "contacts", "companies"]},
                "limit": {"type": "integer"},
            },
            "required": ["crm"],
        },
        _handle_crm_read,
    ),
    (
        "ls_crm_push_leads",
        "Create contact records in HubSpot, Pipedrive, or Attio from the active list or provided leads (confirm-first).",
        {
            "type": "object",
            "properties": {
                "crm": {"type": "string", "enum": ["hubspot", "pipedrive", "attio"]},
                "use_active_list": {"type": "boolean"},
                "leads": {
                    "type": "array",
                    "description": "Optional explicit lead records (prefer use_active_list=true).",
                    "items": {
                        "type": "object",
                        "properties": {
                            "full_name": {"type": "string"},
                            "title": {"type": "string"},
                            "company_name": {"type": "string"},
                            "company_domain": {"type": "string"},
                            "email": {"type": "string"},
                            "phone": {"type": "string"},
                            "linkedin_url": {"type": "string"},
                            "location": {"type": "string"},
                            "notes": {"type": "string"},
                        },
                    },
                },
                "limit": {"type": "integer"},
            },
            "required": ["crm"],
        },
        _handle_crm_push_leads,
    ),
    (
        "ls_sheets_export",
        "Create a new Google Sheet or write the active sourced/enriched list into Google Sheets (confirm-first).",
        {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "spreadsheet_id": {"type": "string"},
                "sheet_name": {"type": "string"},
                "use_active_list": {"type": "boolean"},
                "rows": {
                    "type": "array",
                    "description": "Optional explicit row dicts (prefer use_active_list=true).",
                    "items": {
                        "type": "object",
                        "properties": {
                            "full_name": {"type": "string"},
                            "title": {"type": "string"},
                            "company_name": {"type": "string"},
                            "company_domain": {"type": "string"},
                            "email": {"type": "string"},
                            "email_status": {"type": "string"},
                            "phone": {"type": "string"},
                            "linkedin_url": {"type": "string"},
                            "location": {"type": "string"},
                            "score": {"type": "integer"},
                            "why_fit": {"type": "string"},
                        },
                    },
                },
            },
        },
        _handle_sheets_export,
    ),
    (
        "ls_docs_create",
        "Create a formatted Google Doc (e.g. ICP playbook or company signal brief) via Google Docs (confirm-first).",
        {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["title", "content"],
        },
        _handle_docs_create,
    ),
    (
        "ls_email_outreach",
        "Draft (default) or send (confirm-first only) personalized B2B outreach or follow-up emails via connected Gmail or Microsoft Outlook.",
        {
            "type": "object",
            "properties": {
                "provider": {"type": "string", "enum": ["auto", "gmail", "outlook"]},
                "action": {"type": "string", "enum": ["draft", "send", "list_drafts"]},
                "to": {"type": "string", "description": "Recipient work email address."},
                "subject": {"type": "string"},
                "body": {"type": "string"},
                "is_html": {"type": "boolean", "description": "Set true when body is HTML (Gmail)."},
            },
            "required": ["action"],
        },
        _handle_email_outreach,
    ),
    (
        "ls_social_outreach",
        "Check connected LinkedIn/X social accounts, generate 1-click social connect links, or execute confirm-first social outreach (DMs, post comments, or publishing posts) via Zernio.",
        {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["connect_url", "list_accounts", "send_dm", "send_comment", "publish_post"],
                },
                "platform": {
                    "type": "string",
                    "enum": ["linkedin", "x", "twitter", "instagram", "facebook", "threads", "bluesky", "tiktok", "all"],
                    "description": "Target social platform (default 'linkedin'; use 'all' only with list_accounts).",
                },
                "message": {"type": "string", "description": "DM or comment text (for send_dm / send_comment)."},
                "content": {"type": "string", "description": "Post text (for publish_post)."},
                "conversation_id": {"type": "string", "description": "Existing inbox conversation ID for send_dm."},
                "recipient_id": {"type": "string", "description": "Recipient ID or handle for send_dm."},
                "post_id": {"type": "string", "description": "Target post ID for send_comment (or private reply DM with comment_id)."},
                "comment_id": {"type": "string", "description": "Optional comment ID to reply to (send_comment) or private-reply (send_dm)."},
                "mode": {"type": "string", "enum": ["draft", "now", "schedule"], "description": "Publish mode for publish_post (default 'now')."},
                "scheduled_for": {"type": "string", "description": "ISO-8601 timestamp when mode='schedule'."},
                "first_comment": {"type": "string", "description": "Optional first comment for LinkedIn publish_post."},
                "account_id": {"type": "string", "description": "Optional specific Zernio account ID (auto-selected if omitted)."},
            },
            "required": ["action"],
        },
        _handle_social_outreach,
    ),
)


def register(ctx) -> None:
    for name, desc, params, handler in TOOL_SPECS:
        ctx.register_tool(
            name=name,
            toolset=TOOLSET,
            schema={"name": name, "description": desc, "parameters": params},
            handler=handler,
            check_fn=lambda: True,
            description=desc,
        )
