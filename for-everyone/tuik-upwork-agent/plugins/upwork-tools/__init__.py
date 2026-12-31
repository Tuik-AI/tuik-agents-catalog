"""Register Upwork Copilot core tools and live report tools in Hermes's upwork_tools toolset."""
from __future__ import annotations

import json
import logging
from pathlib import Path
import sys
from typing import Any

_DIR = str(Path(__file__).resolve().parent)
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

import up_analytics as _analytics  # noqa: E402
import up_competitors as _competitors  # noqa: E402
import up_composio_client as _composio  # noqa: E402
import up_store as _store  # noqa: E402
import up_treg_client as _treg  # noqa: E402
import up_upwork_oauth as _upwork_oauth  # noqa: E402
import up_voice as _voice  # noqa: E402

logger = logging.getLogger("upwork_tools")
TOOLSET = "upwork_tools"


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False)


def _handle_upwork_auth_start(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    return _json(_upwork_oauth.up_upwork_auth_start())


def _handle_upwork_auth_complete(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    return _json(_upwork_oauth.up_upwork_auth_complete(str(a.get("redirect_url") or "")))


def _handle_connect_app(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    return _json(_composio.connect_app(str(a.get("app") or "")))


def _handle_list_connections(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    return _json(_composio.list_connections(category=str(a.get("category") or "all")))


def _handle_crm_sync_contact(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    _store.set_activity_status("syncing_contacts", "Syncing contacts to your connected app...", progress_pct=40)
    try:
        res = _composio.crm_sync_contact(
            app=str(a.get("app") or ""),
            contacts=a.get("contacts") if isinstance(a.get("contacts"), list) else None,
            use_saved_contacts=bool(a.get("use_saved_contacts", False)),
            title=str(a.get("title") or "Upwork Client Contacts"),
            spreadsheet_id=str(a.get("spreadsheet_id") or ""),
            parent_page_id=str(a.get("parent_page_id") or ""),
            base_id=str(a.get("base_id") or ""),
            table_name=str(a.get("table_name") or "Contacts"),
            dedupe=bool(a.get("dedupe", True)),
            limit=int(a.get("limit") or 25),
        )
        return _json(res)
    finally:
        _store.set_activity_status("idle", "", progress_pct=0)


def _handle_send_email(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    return _json(_composio.send_email(
        action=str(a.get("action") or "draft"),
        provider=str(a.get("provider") or "auto"),
        to=str(a.get("to") or ""),
        subject=str(a.get("subject") or ""),
        body=str(a.get("body") or ""),
        is_html=bool(a.get("is_html", False)),
    ))


def _handle_calendar_action(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    return _json(_composio.calendar_action(
        action=str(a.get("action") or "list_events"),
        provider=str(a.get("provider") or "auto"),
        start_time=str(a.get("start_time") or ""),
        end_time=str(a.get("end_time") or ""),
        timezone=str(a.get("timezone") or "UTC"),
        title=str(a.get("title") or ""),
        description=str(a.get("description") or ""),
        location=str(a.get("location") or ""),
        attendees=a.get("attendees") if isinstance(a.get("attendees"), list) else None,
        event_id=str(a.get("event_id") or ""),
        duration_minutes=int(a.get("duration_minutes") or 30),
        calendar_id=str(a.get("calendar_id") or "primary"),
        limit=int(a.get("limit") or 20),
    ))


def _handle_meeting_notes(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    return _json(_composio.meeting_notes(
        action=str(a.get("action") or "list_recent"),
        provider=str(a.get("provider") or "auto"),
        meeting_id=str(a.get("meeting_id") or ""),
        query=str(a.get("query") or ""),
        limit=int(a.get("limit") or 10),
        save_contacts=bool(a.get("save_contacts", True)),
    ))


def _handle_enrich_contacts(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    _store.set_activity_status("enriching_contacts", "Looking up client contact details...", progress_pct=35)
    try:
        res = _treg.enrich_contacts(
            action=str(a.get("action") or "enrich_contacts"),
            contacts=a.get("contacts") if isinstance(a.get("contacts"), list) else None,
            use_saved_contacts=bool(a.get("use_saved_contacts", False)),
            find_email=bool(a.get("find_email", True)),
            find_phone=bool(a.get("find_phone", False)),
            verify_email=bool(a.get("verify_email", True)),
            find_linkedin=bool(a.get("find_linkedin", True)),
            enrich_company_info=bool(a.get("enrich_company", False)),
            domain=str(a.get("domain") or ""),
            company_name=str(a.get("company_name") or ""),
            estimate_only=bool(a.get("estimate_only", False)),
            limit=int(a.get("limit") or 10),
        )
        return _json(res)
    finally:
        _store.set_activity_status("idle", "", progress_pct=0)


def _handle_extract_contacts(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    rooms = a.get("rooms") if isinstance(a.get("rooms"), list) else None
    reviews = a.get("reviews") if isinstance(a.get("reviews"), list) else None
    transcripts = a.get("transcripts") if isinstance(a.get("transcripts"), list) else None
    res = _analytics.extract_contacts(
        rooms=rooms,
        reviews=reviews,
        transcripts=transcripts,
        self_name=str(a.get("self_name") or ""),
        save=bool(a.get("save", True)),
    )
    if not rooms and not reviews and not transcripts:
        up_status = _upwork_oauth.upwork_connection_status()
        res["upwork_connected"] = bool(up_status.get("connected"))
        if not up_status.get("connected"):
            res["hint"] = (
                "No rooms, reviews, or transcripts were passed, and Upwork sign-in has expired. "
                "Call up_upwork_auth_start immediately to send a 1-tap Upwork reconnect link instead of retrying."
            )
        else:
            res["hint"] = (
                "Pass rooms from upwork__get_messages, reviews from upwork__find_jobs, "
                "or transcripts from up_meeting_notes into this tool rather than calling it empty."
            )
    return _json(res)


def _handle_voice_manage(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    return _json(_voice.manage_voice(
        action=str(a.get("action") or "get"),
        text=str(a.get("text") or ""),
        title=str(a.get("title") or ""),
        kind=str(a.get("kind") or "proposal"),
        reason=str(a.get("reason") or ""),
        slot=a.get("slot"),
        tone_notes=str(a.get("tone_notes") or ""),
        never_say=a.get("never_say") if isinstance(a.get("never_say"), list) else None,
        signature_phrases=a.get("signature_phrases") if isinstance(a.get("signature_phrases"), list) else None,
        author_name=str(a.get("author_name") or ""),
        language=str(a.get("language") or ""),
        clear_examples=bool(a.get("clear_examples", True)),
        clear_anti_examples=bool(a.get("clear_anti_examples", False)),
        clear_tone_notes=bool(a.get("clear_tone_notes", False)),
    ))


def _handle_check_draft(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    return _json(_voice.check_draft(
        text=str(a.get("text") or ""),
        kind=str(a.get("kind") or "proposal"),
        title=str(a.get("title") or ""),
        allow_example_reuse=bool(a.get("allow_example_reuse", False)),
    ))


def _opt_float(val: Any) -> float | None:
    if val in (None, "") or isinstance(val, bool):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _opt_int(val: Any) -> int | None:
    num = _opt_float(val)
    return int(round(num)) if num is not None else None


def _handle_competitor_analyze(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    raw_badges = a.get("badges")
    badges_arg: list[str] | str | None = (
        raw_badges if isinstance(raw_badges, (list, str)) else None
    )
    _store.set_activity_status("analyzing_peers", "Comparing top freelancers in your field...", progress_pct=45)
    try:
        return _json(_competitors.analyze_competitors(
            action=str(a.get("action") or "analyze"),
            niche=str(a.get("niche") or ""),
            peers=a.get("peers") if isinstance(a.get("peers"), list) else None,
            your_rate=_opt_float(a.get("your_rate")),
            your_skills=a.get("your_skills") if isinstance(a.get("your_skills"), list) else None,
            only_fresh=bool(a.get("only_fresh", True)),
            earnings_min=_opt_float(a.get("earnings_min")),
            earnings_max=_opt_float(a.get("earnings_max")),
            badges=badges_arg,
            total_jobs_min=_opt_int(a.get("total_jobs_min")),
            total_jobs_max=_opt_int(a.get("total_jobs_max")),
            hours_billed_min=_opt_float(a.get("hours_billed_min")),
            rate_min=_opt_float(a.get("rate_min")),
            rate_max=_opt_float(a.get("rate_max")),
            job_success_min=_opt_float(a.get("job_success_min")),
            country=str(a.get("country") or ""),
            talent_type=str(a.get("talent_type") or ""),
            replace_niche_cache=bool(a.get("replace_niche_cache", False)),
        ))
    finally:
        _store.set_activity_status("idle", "", progress_pct=0)


def _handle_score_job(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    job_payload = a.get("job") if isinstance(a.get("job"), dict) else a
    return _json(_analytics.score_job(
        job_payload,
        your_hourly_rate=float(a["your_hourly_rate"]) if a.get("your_hourly_rate") not in (None, "") else None,
        save_to_watchlist=bool(a.get("save_to_watchlist", True)),
    ))


def _handle_ingest_stats(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    return _json(_analytics.ingest_stats(
        source=str(a.get("source") or "mcp"),
        period_label=str(a.get("period_label") or "Recent activity"),
        profile=a.get("profile") if isinstance(a.get("profile"), dict) else None,
        proposals=a.get("proposals") if isinstance(a.get("proposals"), list) else None,
        contracts=a.get("contracts") if isinstance(a.get("contracts"), list) else None,
        timesheets=a.get("timesheets") if isinstance(a.get("timesheets"), list) else None,
        transactions=a.get("transactions") if isinstance(a.get("transactions"), list) else None,
        invoices=a.get("invoices") if isinstance(a.get("invoices"), list) else None,
        milestones=a.get("milestones") if isinstance(a.get("milestones"), list) else None,
        financials=a.get("financials") if isinstance(a.get("financials"), dict) else None,
        available_balance=float(a["available_balance"]) if a.get("available_balance") not in (None, "") else None,
        pending_amount=float(a["pending_amount"]) if a.get("pending_amount") not in (None, "") else None,
        metrics=a.get("metrics") if isinstance(a.get("metrics"), dict) else None,
        csv_path=str(a.get("csv_path") or ""),
        csv_text=str(a.get("csv_text") or ""),
    ))


def _handle_read_invoice_file(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    return _json(_analytics.up_read_invoice_file(
        file_path=str(a.get("file_path") or ""),
        default_client=str(a.get("default_client") or ""),
    ))


def _handle_export_transactions_csv(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    return _json(_analytics.up_export_transactions_csv(
        start_date=str(a.get("start_date") or ""),
        end_date=str(a.get("end_date") or ""),
        client=str(a.get("client") or ""),
        tx_type=str(a.get("tx_type") or ""),
        period_label=str(a.get("period_label") or ""),
    ))


def _handle_page_audit(args: dict[str, Any] | None = None, **_kw: Any) -> str:
    a = args or {}
    return _json(_analytics.manage_page_audit(
        action=str(a.get("action") or "get"),
        current_title=str(a.get("current_title") or ""),
        suggested_title=str(a.get("suggested_title") or ""),
        current_overview=str(a.get("current_overview") or ""),
        suggested_overview=str(a.get("suggested_overview") or ""),
        current_skills=a.get("current_skills") if isinstance(a.get("current_skills"), list) else None,
        missing_skills=a.get("missing_skills") if isinstance(a.get("missing_skills"), list) else None,
        portfolio_tips=a.get("portfolio_tips") if isinstance(a.get("portfolio_tips"), list) else None,
    ))


_SUPPORTED_APP_ENUM = [
    "upwork",
    "gmail", "outlook", "hubspot", "pipedrive", "attio", "salesforce", "zoho",
    "notion", "airtable", "googlesheets", "googledocs",
    "googlecalendar", "calendly", "cal",
    "granola_mcp", "fireflies", "fathom", "otter_mcp", "gong", "zoom",
]

TOOL_SPECS: tuple[tuple[str, str, dict[str, Any], Any], ...] = (
    (
        "up_upwork_auth_start",
        "Start in-chat Upwork sign-in or reconnect and return a 1-tap Upwork sign-in link valid for 15 minutes.",
        {
            "type": "object",
            "properties": {},
        },
        _handle_upwork_auth_start,
    ),
    (
        "up_upwork_auth_complete",
        "Finish Upwork sign-in with the redirect web address the user pasted after allowing access on Upwork.",
        {
            "type": "object",
            "properties": {
                "redirect_url": {
                    "type": "string",
                    "description": "The full redirect web address or query string pasted by the user after signing in on Upwork.",
                },
            },
            "required": ["redirect_url"],
        },
        _handle_upwork_auth_complete,
    ),
    (
        "up_connect_app",
        "Create a 1-click sign-in link to connect Upwork or your email, calendar, CRM, notes, or meeting transcript app.",
        {
            "type": "object",
            "properties": {
                "app": {
                    "type": "string",
                    "enum": _SUPPORTED_APP_ENUM,
                    "description": "App to connect (for example upwork, gmail, outlook, hubspot, notion, googlecalendar, granola_mcp, fireflies).",
                },
            },
            "required": ["app"],
        },
        _handle_connect_app,
    ),
    (
        "up_list_connections",
        "Check whether Upwork is connected along with your email, CRM, spreadsheet, calendar, and meeting notes apps.",
        {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "enum": ["all", "upwork", "email", "crm", "docs_sheets", "calendar", "meeting_notes"],
                    "description": "Filter by app category or show all.",
                },
            },
        },
        _handle_list_connections,
    ),
    (
        "up_crm_sync_contact",
        "Save client contacts without duplicates into HubSpot, Pipedrive, Attio, Salesforce, Zoho CRM, Notion, Airtable, Google Sheets, or Google Docs (confirm-first).",
        {
            "type": "object",
            "properties": {
                "app": {
                    "type": "string",
                    "enum": ["hubspot", "pipedrive", "attio", "salesforce", "zoho", "notion", "airtable", "googlesheets", "googledocs"],
                },
                "contacts": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "contact_key": {"type": "string"},
                            "name": {"type": "string"},
                            "company": {"type": "string"},
                            "work_email": {"type": "string"},
                            "phone": {"type": "string"},
                            "linkedin_url": {"type": "string"},
                            "company_domain": {"type": "string"},
                            "notes": {"type": "string"},
                        },
                    },
                },
                "use_saved_contacts": {"type": "boolean"},
                "title": {"type": "string"},
                "spreadsheet_id": {"type": "string"},
                "parent_page_id": {"type": "string"},
                "base_id": {"type": "string"},
                "table_name": {"type": "string"},
                "dedupe": {"type": "boolean"},
                "limit": {"type": "integer"},
            },
            "required": ["app"],
        },
        _handle_crm_sync_contact,
    ),
    (
        "up_send_email",
        "Draft (default), list drafts, or send (confirm-first) client follow-up emails via connected Gmail or Microsoft Outlook.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["draft", "send", "list_drafts"]},
                "provider": {"type": "string", "enum": ["auto", "gmail", "outlook"]},
                "to": {"type": "string"},
                "subject": {"type": "string"},
                "body": {"type": "string"},
                "is_html": {"type": "boolean"},
            },
            "required": ["action"],
        },
        _handle_send_email,
    ),
    (
        "up_calendar_action",
        "List upcoming events, find open meeting times, or book/update/cancel client calls across Google Calendar, Outlook, Calendly, and Cal.com.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list_events", "find_slots", "create_event", "update_event", "delete_event"]},
                "provider": {"type": "string", "enum": ["auto", "googlecalendar", "outlook", "calendly", "cal"]},
                "start_time": {"type": "string", "description": "Start date and time (for example 2026-05-12T14:00:00Z)."},
                "end_time": {"type": "string", "description": "End date and time."},
                "timezone": {"type": "string"},
                "title": {"type": "string"},
                "description": {"type": "string"},
                "location": {"type": "string"},
                "attendees": {"type": "array", "items": {"type": "string"}},
                "event_id": {"type": "string"},
                "duration_minutes": {"type": "integer"},
                "calendar_id": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["action"],
        },
        _handle_calendar_action,
    ),
    (
        "up_meeting_notes",
        "List recent client calls, read a meeting transcript, or search notes across Granola, Fireflies.ai, Fathom, Otter.ai, Gong, and Zoom.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list_recent", "get_transcript", "search"]},
                "provider": {"type": "string", "enum": ["auto", "granola_mcp", "fireflies", "fathom", "otter_mcp", "gong", "zoom"]},
                "meeting_id": {"type": "string"},
                "query": {"type": "string"},
                "limit": {"type": "integer"},
                "save_contacts": {"type": "boolean"},
            },
            "required": ["action"],
        },
        _handle_meeting_notes,
    ),
    (
        "up_enrich_contacts",
        "Estimate lookup cost (free) or find verified work emails, LinkedIn profiles, phone numbers, and company details for client contacts.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["estimate", "enrich_contacts", "enrich_company", "find_linkedin"]},
                "contacts": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "contact_key": {"type": "string"},
                            "name": {"type": "string"},
                            "company": {"type": "string"},
                            "company_domain": {"type": "string"},
                            "linkedin_url": {"type": "string"},
                            "work_email": {"type": "string"},
                        },
                    },
                },
                "use_saved_contacts": {"type": "boolean"},
                "find_email": {"type": "boolean"},
                "find_phone": {"type": "boolean"},
                "verify_email": {"type": "boolean"},
                "find_linkedin": {"type": "boolean"},
                "enrich_company": {"type": "boolean"},
                "domain": {"type": "string"},
                "company_name": {"type": "string"},
                "estimate_only": {"type": "boolean"},
                "limit": {"type": "integer"},
            },
        },
        _handle_enrich_contacts,
    ),
    (
        "up_extract_contacts",
        "Pull client names and company names from Upwork message rooms, job reviews, or meeting transcripts and save them locally.",
        {
            "type": "object",
            "properties": {
                "rooms": {"type": "array", "items": {"type": "object"}},
                "reviews": {"type": "array", "items": {}},
                "transcripts": {"type": "array", "items": {}},
                "self_name": {"type": "string", "description": "Your own name so it is filtered out of consultation rooms."},
                "save": {"type": "boolean"},
            },
        },
        _handle_extract_contacts,
    ),
    (
        "up_voice_manage",
        "View, save, or reset your personal writing samples (up to 4 real examples, up to 2 avoid-this examples, and tone notes).",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["get", "add_example", "add_anti_example", "set_tone", "reset"]},
                "text": {"type": "string"},
                "title": {"type": "string"},
                "kind": {"type": "string", "enum": ["proposal", "profile", "message", "email", "sample"]},
                "reason": {"type": "string"},
                "slot": {"type": "integer"},
                "tone_notes": {"type": "string"},
                "never_say": {"type": "array", "items": {"type": "string"}},
                "signature_phrases": {"type": "array", "items": {"type": "string"}},
                "author_name": {"type": "string"},
                "language": {"type": "string"},
                "clear_examples": {"type": "boolean"},
                "clear_anti_examples": {"type": "boolean"},
                "clear_tone_notes": {"type": "boolean"},
            },
            "required": ["action"],
        },
        _handle_voice_manage,
    ),
    (
        "up_check_draft",
        "Check a proposal, Upwork title, overview, or client message for robotic wording, long dashes, 70-character title length, and 200-character opening hook strength.",
        {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "kind": {"type": "string", "enum": ["proposal", "overview", "title", "message", "email"]},
                "title": {"type": "string"},
                "allow_example_reuse": {"type": "boolean"},
            },
            "required": ["text"],
        },
        _handle_check_draft,
    ),
    (
        "up_competitor_analyze",
        "Save, filter, and compare 5 to 12 top freelancers in your field by earnings, Upwork badges, completed jobs, hours billed, hourly rate, Job Success Score, location, and solo vs agency type for rate ranges, 20-skill gaps, opening hooks, and client review themes.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["save_and_analyze", "analyze", "list"]},
                "niche": {"type": "string"},
                "peers": {"type": "array", "items": {"type": "object"}},
                "your_rate": {"type": "number"},
                "your_skills": {"type": "array", "items": {"type": "string"}},
                "only_fresh": {"type": "boolean"},
                "earnings_min": {"type": "number", "description": "Minimum total Upwork earnings in USD (for example 50000 for $50k+)."},
                "earnings_max": {"type": "number", "description": "Maximum total Upwork earnings in USD."},
                "badges": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Upwork talent badges to match (for example Top Rated Plus, Top Rated, Rising Talent, Expert-Vetted).",
                },
                "total_jobs_min": {"type": "integer", "description": "Minimum number of completed Upwork jobs."},
                "total_jobs_max": {"type": "integer", "description": "Maximum number of completed Upwork jobs."},
                "hours_billed_min": {"type": "number", "description": "Minimum total Upwork hours billed."},
                "rate_min": {"type": "number", "description": "Minimum hourly rate in USD."},
                "rate_max": {"type": "number", "description": "Maximum hourly rate in USD."},
                "job_success_min": {"type": "number", "description": "Minimum Job Success Score from 0 to 100 (for example 90)."},
                "country": {"type": "string", "description": "Country or region to match (for example United States or Europe)."},
                "talent_type": {
                    "type": "string",
                    "enum": ["freelancer", "agency", ""],
                    "description": "Match solo freelancers, agencies, or leave blank for either.",
                },
                "replace_niche_cache": {
                    "type": "boolean",
                    "description": "When true and new peer profiles are provided, replace older saved peers in this field so benchmarks reflect only this filtered group.",
                },
            },
        },
        _handle_competitor_analyze,
    ),
    (
        "up_score_job",
        "Score an Upwork job from 0 to 100 for client quality, list plain-English red flags, give Boost vs Skip advice, and save it to your watchlist.",
        {
            "type": "object",
            "properties": {
                "job": {"type": "object", "description": "Job posting details (title, description, budget, client spend, hire rate, rating, proposals count, connects)."},
                "job_id": {"type": "string"},
                "title": {"type": "string"},
                "description": {"type": "string"},
                "budget": {"type": "string"},
                "payment_verified": {"type": "boolean"},
                "total_spend": {"type": "number"},
                "hire_rate": {"type": "number"},
                "client_rating": {"type": "number"},
                "proposals_count": {"type": "integer"},
                "interviewing_count": {"type": "integer"},
                "connects_required": {"type": "integer"},
                "boost_top_bid": {"type": "integer"},
                "your_hourly_rate": {"type": "number"},
                "save_to_watchlist": {"type": "boolean"},
            },
        },
        _handle_score_job,
    ),
    (
        "up_ingest_stats",
        "Save Upwork profile snapshots, proposals, contracts, timesheets, live balances, itemized transactions/invoices, CSV exports, or Stats screenshot numbers for your live report.",
        {
            "type": "object",
            "properties": {
                "source": {"type": "string", "enum": ["mcp", "csv", "screenshot", "pdf", "invoice"]},
                "period_label": {"type": "string"},
                "profile": {"type": "object"},
                "proposals": {"type": "array", "items": {"type": "object"}},
                "contracts": {"type": "array", "items": {"type": "object"}},
                "timesheets": {"type": "array", "items": {"type": "object"}},
                "transactions": {"type": "array", "items": {"type": "object"}},
                "invoices": {"type": "array", "items": {"type": "object"}},
                "milestones": {"type": "array", "items": {"type": "object"}},
                "financials": {"type": "object"},
                "available_balance": {"type": "number"},
                "pending_amount": {"type": "number"},
                "metrics": {"type": "object"},
                "csv_path": {"type": "string"},
                "csv_text": {"type": "string"},
            },
        },
        _handle_ingest_stats,
    ),
    (
        "up_read_invoice_file",
        "Read an uploaded Upwork invoice PDF, Transaction History CSV, or billing text file, extract plain-English totals and fees, and save it to your ledger.",
        {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Path to the uploaded invoice PDF, CSV, or TXT file inside your workspace, media, documents, or downloads folder.",
                },
                "default_client": {
                    "type": "string",
                    "description": "Optional fallback client name if the invoice does not list one clearly.",
                },
            },
            "required": ["file_path"],
        },
        _handle_read_invoice_file,
    ),
    (
        "up_export_transactions_csv",
        "Export your Upwork transactions, invoices, Upwork fees, Connects costs, and net take-home into a clean accountant-ready spreadsheet (CSV) with optional date, client, or type filters.",
        {
            "type": "object",
            "properties": {
                "start_date": {"type": "string", "description": "Optional start date filter (YYYY-MM-DD)."},
                "end_date": {"type": "string", "description": "Optional end date filter (YYYY-MM-DD)."},
                "client": {"type": "string", "description": "Optional client name filter."},
                "tx_type": {"type": "string", "description": "Optional type filter (hourly, fixed, bonus, fee, connects, withdrawal, refund, or invoices)."},
                "period_label": {"type": "string", "description": "Optional friendly label for the filename and summary (for example Q1 2026 or 2026 Taxes)."},
            },
        },
        _handle_export_transactions_csv,
    ),
    (
        "up_page_audit",
        "Save or view your Upwork page checkup comparing current vs suggested title, overview, 20 skills, and portfolio checklist.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["get", "save"]},
                "current_title": {"type": "string"},
                "suggested_title": {"type": "string"},
                "current_overview": {"type": "string"},
                "suggested_overview": {"type": "string"},
                "current_skills": {"type": "array", "items": {"type": "string"}},
                "missing_skills": {"type": "array", "items": {"type": "string"}},
                "portfolio_tips": {"type": "array", "items": {}},
            },
            "required": ["action"],
        },
        _handle_page_audit,
    ),
)


def register(ctx: Any) -> None:
    """Register all Upwork Copilot core tools and safely register live report tools if available."""
    for name, desc, params, handler in TOOL_SPECS:
        ctx.register_tool(
            name=name,
            toolset=TOOLSET,
            schema={"name": name, "description": desc, "parameters": params},
            handler=handler,
            check_fn=lambda: True,
            description=desc,
        )

    try:
        _upwork_oauth.start_proactive_refresh_loop()
    except Exception as exc:
        logger.debug("Could not start proactive Upwork token refresh loop: %s", exc)

    try:
        import up_report_server  # noqa: E402

        reg_fn = getattr(up_report_server, "register_report_tools", None)
        if callable(reg_fn):
            reg_fn(ctx)
    except ImportError:
        logger.debug("up_report_server is not available yet; skipping report tool registration.")
    except Exception as exc:
        logger.warning("Could not register live report tools from up_report_server: %s", exc)
