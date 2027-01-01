"""Upwork stats ingestion (Upwork account, CSV exports, PDF/text invoices, Stats screenshots), accountant CSV exports, job quality scoring, contact mining, page checkup, and live report payload builder."""
from __future__ import annotations

from collections import defaultdict
import contextlib
import csv
from datetime import datetime, UTC
import hashlib
import io
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any
import zlib

logger = logging.getLogger(__name__)

from up_competitors import MAX_UPWORK_SKILLS, analyze_competitors
from up_http_utils import normalize_domain, sanitize_untrusted_text, strip_untrusted_tags
from up_store import (
    PROFILE_DIR,
    WORKSPACE_DIR,
    get_latest_profile_snapshot,
    get_page_audit,
    list_analytics_snapshots,
    list_competitors,
    list_contacts,
    list_proposals,
    list_transactions,
    save_analytics_snapshot,
    save_page_audit,
    save_profile_snapshot,
    today_utc,
    upsert_contact,
    upsert_proposal,
    upsert_transactions,
    upsert_watchlist_job,
    utc_iso,
)

CONNECT_PRICE_USD = 0.15

_CLIENT_CHART_COLORS = (
    "#14A800",
    "#22C55E",
    "#16A34A",
    "#4ADE80",
    "#86EFAC",
    "#0D9488",
    "#64748B",
)

_OPENING_STYLE_LABELS: dict[str, str] = {
    "direct_answer": "Direct Answer First",
    "quick_audit": "Quick Audit or Tip",
    "past_result": "Relevant Past Result",
    "question_lead": "Smart Question Lead",
    "short_intro": "Short Personal Intro",
    "other": "Other Opening",
}

_NON_COMPANY_SLOTS = frozenset({
    "upwork", "upwork support", "interview", "consultation", "freelancer",
    "personal", "unknown", "support", "team", "client", "group", "chat",
    "direct contract", "project catalog", "talent", "agency", "n/a", "none",
})

_COMPANY_HINT_WORDS = (
    "inc", "llc", "ltd", "corp", "co", "gmbh", "sarl", "pty", "plc", "studio",
    "labs", "media", "digital", "agency", "group", "ventures", "capital",
    "partners", "solutions", "systems", "technologies", "tech", "software",
    "consulting", "design", "marketing", "health", "ai", "cloud", "works",
    "collective", "holdings", "network", "services", "academy", "creative",
)

_EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")


def _to_float(val: Any, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    if isinstance(val, (int, float)):
        return float(val)
    cleaned = re.sub(r"[^0-9.\-]", "", str(val))
    try:
        return float(cleaned) if cleaned else default
    except ValueError:
        return default


def _to_int(val: Any, default: int = 0) -> int:
    if val is None or val == "":
        return default
    try:
        return int(round(_to_float(val, float(default))))
    except Exception:
        return default


def _parse_date_ymd(raw: str) -> str:
    s = strip_untrusted_tags(raw).strip()
    if not s:
        return ""
    m_iso = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})", s)
    if m_iso:
        try:
            return datetime(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))).strftime("%Y-%m-%d")
        except ValueError:
            pass
    s_clean = re.sub(r"\s+", " ", s)[:28].strip(" ,.;")
    for fmt in (
        "%b %d, %Y",
        "%B %d, %Y",
        "%b %d %Y",
        "%B %d %Y",
        "%d %b %Y",
        "%d %B %Y",
        "%m/%d/%Y",
        "%m/%d/%y",
        "%d/%m/%Y",
        "%Y/%m/%d",
        "%d-%b-%Y",
        "%d-%B-%Y",
    ):
        try:
            return datetime.strptime(s_clean, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _month_label(ym: str) -> str:
    try:
        return datetime.strptime(ym, "%Y-%m").strftime("%b %Y")
    except ValueError:
        return ym


def _friendly_generated_label(iso_ts: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        return dt.strftime("Updated %b %d, %Y at %H:%M UTC")
    except ValueError:
        return "Updated just now"


def _normalize_proposal_status(raw: str) -> str:
    s = (raw or "sent").strip().lower()
    if any(w in s for w in ("hired", "accepted", "contract", "won")):
        return "hired"
    if "offer" in s:
        return "offer"
    if any(w in s for w in ("interview", "replied", "active", "messaged", "shortlist")):
        return "replied"
    if any(w in s for w in ("view", "opened", "seen")):
        return "viewed"
    if any(w in s for w in ("withdraw", "declin", "archiv", "expired", "closed")):
        return "archived"
    return "sent"


# ---- 1. Job Quality Scorer (0-100 + Red Flags + Boost vs Skip) ----

def _parse_job_budget(job: dict[str, Any]) -> tuple[float, str, float]:
    budget_raw = job.get("budget")
    if isinstance(budget_raw, dict):
        budget_amount = _to_float(budget_raw.get("amount"), 0.0)
        budget_label = f"${budget_amount:,.0f}" if budget_amount > 0 else ""
    else:
        budget_amount = _to_float(budget_raw, 0.0)
        budget_label = str(budget_raw or "").strip()
    hourly_min, hourly_max = _to_float(job.get("hourly_min"), 0.0), _to_float(job.get("hourly_max"), 0.0)
    if not budget_label and (hourly_min > 0 or hourly_max > 0):
        budget_label = f"${hourly_min:.0f} to ${hourly_max:.0f}/hr" if hourly_max > 0 else f"${hourly_min:.0f}/hr"
    return budget_amount, budget_label, hourly_max


def _pick_job_field(job: dict[str, Any], client: dict[str, Any], job_key: str, *client_keys: str) -> Any:
    if job.get(job_key) is not None:
        return job.get(job_key)
    for ck in client_keys:
        if ck in client and client.get(ck) is not None:
            return client.get(ck)
    return None


def _extract_job_signals(job: dict[str, Any]) -> dict[str, Any]:
    client: dict[str, Any] = job.get("client") if isinstance(job.get("client"), dict) else {}
    hire_rate_raw = _pick_job_field(job, client, "hire_rate", "hireRate", "hire_rate")
    hire_rate = _to_float(hire_rate_raw, -1.0) if hire_rate_raw not in (None, "") else None
    if hire_rate is not None and 0.0 < hire_rate <= 1.0:
        hire_rate = round(hire_rate * 100.0, 1)
    rating_raw = _pick_job_field(job, client, "client_rating", "rating", "totalFeedback")
    budget_amount, budget_label, hourly_max = _parse_job_budget(job)
    return {
        "title": sanitize_untrusted_text(job.get("title") or "Untitled Job", max_len=200),
        "desc": sanitize_untrusted_text(job.get("description") or job.get("snippet") or "", max_len=3000),
        "job_id": str(job.get("job_id") or job.get("id") or "").strip(),
        "client_name": sanitize_untrusted_text(job.get("client_name") or client.get("name") or "", max_len=120),
        "company_name": sanitize_untrusted_text(job.get("company_name") or client.get("companyName") or "", max_len=120),
        "payment_verified": _pick_job_field(job, client, "payment_verified", "paymentVerified", "payment_verified"),
        "total_spend": _to_float(_pick_job_field(job, client, "total_spend", "totalSpent", "total_spend"), 0.0),
        "hire_rate": hire_rate,
        "jobs_posted": _to_int(_pick_job_field(job, client, "jobs_posted", "jobsPosted", "totalPostedJobs"), 0),
        "client_rating": _to_float(rating_raw, -1.0) if rating_raw not in (None, "") else None,
        "avg_hourly_paid": _to_float(_pick_job_field(job, client, "avg_hourly_paid", "avgHourlyRatePaid"), 0.0),
        "proposals_count": _to_int(job.get("proposals_count") if job.get("proposals_count") is not None else job.get("totalApplicants"), -1),
        "interviewing": _to_int(job.get("interviewing_count") if job.get("interviewing_count") is not None else job.get("interviewing"), 0),
        "connects_required": _to_int(job.get("connects_required") or job.get("connects"), 0),
        "boost_top_bid": _to_int(job.get("boost_top_bid"), 0),
        "budget_amount": budget_amount,
        "budget_label": budget_label,
        "hourly_max": hourly_max,
    }


def _score_client_history(sig: dict[str, Any], green_flags: list[str], red_flags: list[str]) -> int:
    delta = 0
    if sig["payment_verified"] is True:
        delta += 12
        green_flags.append("Payment method is verified.")
    elif sig["payment_verified"] is False:
        delta -= 18
        red_flags.append("Payment method is not verified yet.")

    total_spend, jobs_posted = sig["total_spend"], sig["jobs_posted"]
    if total_spend >= 20000:
        delta += 14
        green_flags.append(f"Proven buyer with ${total_spend:,.0f} spent on Upwork.")
    elif total_spend >= 2000:
        delta += 8
        green_flags.append(f"Established client with ${total_spend:,.0f} spent.")
    elif total_spend == 0 and jobs_posted >= 4:
        delta -= 14
        red_flags.append(f"Posted {jobs_posted} jobs with $0 spent so far.")

    hire_rate = sig["hire_rate"]
    if hire_rate is not None:
        if hire_rate >= 65:
            delta += 12
            green_flags.append(f"Strong hire rate ({hire_rate:.0f}% of posted jobs turn into hires).")
        elif hire_rate >= 45:
            delta += 5
        elif hire_rate < 25 and jobs_posted >= 3:
            delta -= 18
            red_flags.append(f"Very low hire rate ({hire_rate:.0f}%). This client posts often without hiring.")
        elif hire_rate < 40 and jobs_posted >= 3:
            delta -= 8
            red_flags.append(f"Below-average hire rate ({hire_rate:.0f}%).")

    rating = sig["client_rating"]
    if rating is not None and rating > 0:
        if rating >= 4.8:
            delta += 8
            green_flags.append(f"High freelancer rating ({rating:.2f} out of 5).")
        elif rating < 4.3:
            delta -= 16
            red_flags.append(f"Low rating from past freelancers ({rating:.2f} out of 5).")
    return delta


def _score_rate_competition_and_scope(sig: dict[str, Any], my_rate: float, green_flags: list[str], red_flags: list[str]) -> int:
    delta = 0
    avg_paid, hourly_max = sig["avg_hourly_paid"], sig["hourly_max"]
    if my_rate > 0:
        if avg_paid > 0:
            if avg_paid >= my_rate * 0.85:
                delta += 6
                green_flags.append(f"Past hourly pay (${avg_paid:.0f}/hr) fits your rate.")
            elif avg_paid < my_rate * 0.5:
                delta -= 12
                red_flags.append(f"Past average pay (${avg_paid:.0f}/hr) is far below your rate (${my_rate:.0f}/hr).")
        elif 0 < hourly_max < my_rate * 0.6:
            delta -= 10
            red_flags.append(f"Listed top rate (${hourly_max:.0f}/hr) is well below your rate (${my_rate:.0f}/hr).")

    proposals_count, interviewing = sig["proposals_count"], sig["interviewing"]
    if 0 <= proposals_count < 10 and interviewing <= 1:
        delta += 6
        green_flags.append("Early window with low competition.")
    elif proposals_count >= 50:
        delta -= 12
        red_flags.append("Very crowded listing (50+ proposals already sent).")
    elif proposals_count >= 25:
        delta -= 6
        red_flags.append("High competition (25+ proposals already sent).")
    if interviewing >= 5:
        delta -= 10
        red_flags.append(f"Client is already interviewing {interviewing} people.")

    desc_words = len(sig["desc"].split()) if sig["desc"] else 0
    if desc_words >= 40:
        delta += 4
        green_flags.append("Clear, detailed job brief.")
    elif 0 < desc_words < 15:
        delta -= 6
        red_flags.append("Very vague job post with almost no details.")
    return delta


def _choose_boost_guidance(final_score: int, sig: dict[str, Any]) -> tuple[str, str]:
    proposals_count, interviewing = sig["proposals_count"], sig["interviewing"]
    boost_top_bid, connects_required = sig["boost_top_bid"], sig["connects_required"]
    if final_score < 60:
        return "Skip boosting", "Client signals are not strong enough to spend extra Connects."
    if 0 <= proposals_count < 10 and interviewing == 0:
        return "Apply normally (no boost needed)", "Competition is still light, so a strong first two lines will be seen without boosting."
    if boost_top_bid > 0 and boost_top_bid > max(30, connects_required * 3):
        return (
            "Apply normally (boost bid is overpriced)",
            f"The top boost bid ({boost_top_bid} Connects, about ${boost_top_bid * CONNECT_PRICE_USD:.2f}) is steep compared to a normal submission.",
        )
    if final_score >= 78 and (sig["total_spend"] >= 10000 or sig["budget_amount"] >= 1500):
        return "Consider a modest boost", "High-quality client with real budget. A small boost can help if 15+ proposals are already in."
    return "Apply normally (skip boost)", "Save your Connects for standout, high-budget clients."


def score_job(
    job: dict[str, Any],
    *,
    your_hourly_rate: float | None = None,
    save_to_watchlist: bool = True,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Compute a 0-100 plain-English Client Quality Score, red flags, and Boost vs Skip advice."""
    if not isinstance(job, dict):
        return {"ok": False, "error": "Please pass the job details to score."}

    sig = _extract_job_signals(job)
    profile = get_latest_profile_snapshot(db_path=db_path) or {}
    my_rate = float(your_hourly_rate) if your_hourly_rate else float(profile.get("hourly_rate") or 0.0)

    green_flags: list[str] = []
    red_flags: list[str] = []
    raw_score = 52 + _score_client_history(sig, green_flags, red_flags) + _score_rate_competition_and_scope(sig, my_rate, green_flags, red_flags)
    final_score = max(0, min(100, int(round(raw_score))))
    verdict = (
        "Great fit, apply soon" if final_score >= 80
        else ("Good option, worth a tailored proposal" if final_score >= 60
              else ("Mixed signals, weigh Connects carefully" if final_score >= 40 else "Skip this one"))
    )
    boost_decision, boost_reason = _choose_boost_guidance(final_score, sig)

    saved_entry: dict[str, Any] | None = None
    if save_to_watchlist:
        saved_entry = upsert_watchlist_job(
            {
                "job_id": sig["job_id"],
                "title": sig["title"],
                "client_name": sig["client_name"],
                "company_name": sig["company_name"],
                "quality_score": final_score,
                "red_flags": red_flags,
                "budget": sig["budget_label"],
                "hire_rate": sig["hire_rate"],
                "total_spend": sig["total_spend"],
                "posted_at": str(job.get("posted_at") or job.get("createdDateTime") or ""),
                "raw": {"verdict": verdict, "boost_decision": boost_decision},
            },
            db_path=db_path,
        )

    connects_required = sig["connects_required"]
    return {
        "ok": True,
        "job_id": saved_entry["job_id"] if saved_entry else sig["job_id"],
        "title": sig["title"],
        "quality_score": final_score,
        "verdict": verdict,
        "green_flags": green_flags,
        "red_flags": red_flags,
        "boost_guidance": {
            "recommendation": boost_decision,
            "reason": boost_reason,
            "connects_required": connects_required,
            "estimated_connects_cost_usd": round(connects_required * CONNECT_PRICE_USD, 2) if connects_required else 0.0,
        },
        "client_summary": {
            "client_name": sig["client_name"],
            "company_name": sig["company_name"],
            "payment_verified": sig["payment_verified"],
            "total_spend": sig["total_spend"],
            "hire_rate": sig["hire_rate"],
            "client_rating": sig["client_rating"],
            "budget": sig["budget_label"],
        },
    }


# ---- 2. Contact Mining (Chat Rooms, Job Reviews, Meeting Transcripts) ----

def _looks_like_person_name(text: str) -> bool:
    parts = [p for p in re.split(r"\s+", text.strip()) if p]
    if not (1 <= len(parts) <= 3):
        return False
    low = text.lower()
    if any(re.search(rf"\b{re.escape(w)}\b", low) for w in _COMPANY_HINT_WORDS):
        return False
    return all(re.match(r"^[A-Z][a-z'\-]+(?:\.)?$", p) for p in parts)


def _is_valid_company_slot(company: str, person: str, *, num_users: int = 2) -> bool:
    c = company.strip()
    if not c or len(c) < 2:
        return False
    clow = c.lower()
    if clow in _NON_COMPANY_SLOTS:
        return False
    if person and (clow == person.lower() or clow in person.lower() or person.lower() in clow):
        return False
    if "/" in c or " - " in c:
        return False
    # In multi-user group rooms, the comma-separated second slot is often a second person, not a company
    if num_users > 2 and _looks_like_person_name(c):
        return False
    # Also filter obvious 2-word human names without any company indicator
    return not (_looks_like_person_name(c) and len(c.split()) == 2 and not any(ch.isdigit() for ch in c))


def _parse_upwork_room_name(room_name: str, *, self_name: str = "", num_users: int = 2) -> tuple[str, str]:
    clean = strip_untrusted_tags(room_name)
    if not clean:
        return "", ""
    self_low = strip_untrusted_tags(self_name).lower()

    # Consultation format: "Alice / Bob - 30 min consultation" or "Alice/Bob - Topic"
    if " - " in clean and "/" in clean.split(" - ", 1)[0]:
        pair_part = clean.split(" - ", 1)[0]
        candidates = [p.strip() for p in pair_part.split("/") if p.strip()]
        others = [c for c in candidates if not self_low or self_low not in c.lower()]
        return (others[0] if others else ""), ""

    # Standard client room format: "Person, Company"
    if "," in clean:
        left, right = [p.strip() for p in clean.split(",", 1)]
        person = "" if (self_low and self_low in left.lower()) else left
        company = right if _is_valid_company_slot(right, person, num_users=num_users) else ""
        return person, company

    # Solo interview room: "Person"
    if self_low and self_low in clean.lower():
        return "", ""
    if clean.lower() in _NON_COMPANY_SLOTS:
        return "", ""
    return clean, ""


_FREE_EMAIL_DOMAINS = frozenset({"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "icloud.com"})


def _extract_contacts_from_reviews(reviews: list[Any], add_candidate: Any) -> None:
    for rev in reviews:
        if not isinstance(rev, dict):
            continue
        found_name = sanitize_untrusted_text(rev.get("client_name") or "", max_len=80)
        found_comp = sanitize_untrusted_text(rev.get("company_name") or "", max_len=80)
        if found_name or found_comp:
            add_candidate({"name": found_name, "company": found_comp, "source": "job_review"})


def _extract_contacts_from_transcripts(transcripts: list[Any], add_candidate: Any) -> None:
    for tr in transcripts:
        if isinstance(tr, dict):
            for att in tr.get("attendees") or tr.get("participants") or []:
                if not isinstance(att, dict):
                    continue
                nm = sanitize_untrusted_text(att.get("name") or "", max_len=100)
                em = str(att.get("email") or "").strip().lower()
                co = sanitize_untrusted_text(att.get("company") or "", max_len=100)
                dom = em.split("@", 1)[1] if "@" in em else ""
                dom = "" if dom in _FREE_EMAIL_DOMAINS else dom
                if nm or em:
                    add_candidate({"name": nm, "company": co, "work_email": em, "company_domain": dom, "source": "meeting_notes"})
            body = sanitize_untrusted_text(tr.get("transcript") or tr.get("summary") or tr.get("text") or "", max_len=4000)
        else:
            body = sanitize_untrusted_text(str(tr or ""), max_len=4000)
        if not body:
            continue
        for em in _EMAIL_RE.findall(body)[:10]:
            dom = em.lower().split("@", 1)[1]
            add_candidate({"work_email": em.lower(), "company_domain": "" if dom in _FREE_EMAIL_DOMAINS else dom, "source": "meeting_notes"})


def extract_contacts(
    *,
    rooms: list[dict[str, Any]] | None = None,
    reviews: list[Any] | None = None,
    transcripts: list[Any] | None = None,
    self_name: str = "",
    save: bool = True,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Mine client Name and Company from Upwork chat rooms, job client_feedback reviews, and meeting transcripts."""
    extracted: list[dict[str, Any]] = []
    seen_local: set[str] = set()
    skipped_group_or_noise = 0

    def _add_candidate(entry: dict[str, Any]) -> None:
        nm = sanitize_untrusted_text(entry.get("name") or "", max_len=100)
        co = sanitize_untrusted_text(entry.get("company") or "", max_len=100)
        em = str(entry.get("work_email") or "").strip().lower()
        if not (nm or co or em):
            return
        dedupe = f"{nm.lower()}|{co.lower()}|{em}"
        if dedupe in seen_local:
            return
        seen_local.add(dedupe)
        row = {
            "name": nm, "company": co,
            "upwork_room_id": str(entry.get("upwork_room_id") or "").strip(),
            "source": str(entry.get("source") or "upwork_chat"),
            "work_email": em,
            "company_domain": normalize_domain(str(entry.get("company_domain") or "")),
        }
        extracted.append(upsert_contact(row, db_path=db_path) if save else row)

    for rm in rooms or []:
        if not isinstance(rm, dict):
            continue
        room_id = str(rm.get("roomId") or rm.get("id") or rm.get("room_id") or "").strip()
        num_users = _to_int(rm.get("numUsers") or rm.get("num_users"), 2)
        person, company = _parse_upwork_room_name(str(rm.get("roomName") or rm.get("name") or ""), self_name=self_name, num_users=num_users)
        if not person and not company:
            skipped_group_or_noise += 1
            continue
        _add_candidate({"name": person, "company": company, "upwork_room_id": room_id, "source": "upwork_chat"})

    _extract_contacts_from_reviews(reviews or [], _add_candidate)
    _extract_contacts_from_transcripts(transcripts or [], _add_candidate)

    return {
        "ok": True,
        "extracted_count": len(extracted),
        "skipped_non_client_rooms": skipped_group_or_noise,
        "saved_to_contacts": bool(save),
        "contacts": extracted[:50],
        "total_saved_contacts": len(list_contacts(limit=500, db_path=db_path)),
    }


# ---- 3. Stats & CSV / Screenshot Ingestion ----

def _classify_csv_tx_type(raw_type: str, desc: str) -> tuple[str, str]:
    rt = re.sub(r"[^a-z0-9]+", " ", (raw_type or "").lower()).strip()
    if rt:
        if re.search(r"\bconnects?\b", rt):
            return "connects", "other"
        if re.search(r"\bfee\b", rt) or "service fee" in rt or "membership fee" in rt:
            return "fee", "other"
        if re.search(r"\b(?:withdraw|withdrawal|payout)\b", rt):
            return "withdrawal", "other"
        if re.search(r"\brefund\b", rt):
            return "refund", "other"
        if re.search(r"\b(?:consultation|catalog)\b", rt):
            return "fixed", "consultation"
        if re.search(r"\b(?:hourly|timesheet)\b", rt):
            return "hourly", "hourly"
        if re.search(r"\bbonus\b", rt):
            return "bonus", "fixed"
        if re.search(r"\b(?:fixed|milestone)\b", rt):
            return "fixed", "fixed"

    d = re.sub(r"[^a-z0-9]+", " ", (desc or "").lower()).strip()
    if not d:
        return "other", "other"
    if re.search(r"\bconnects\b", d):
        return "connects", "other"
    if re.search(r"\b(?:upwork\s+)?(?:service|membership)\s+fee\b", d):
        return "fee", "other"
    if re.search(r"\b(?:withdrawal|withdraw\s+funds|bank\s+transfer|direct\s+to\s+local\s+bank)\b", d):
        return "withdrawal", "other"
    if re.search(r"\b(?:client\s+)?refund\b", d) and not re.search(
        r"\b(?:flow|api|endpoint|feature|module|system|page|screen|ui)\b", d
    ):
        return "refund", "other"
    if re.search(r"\b(?:consultation|project\s+catalog)\b", d):
        return "fixed", "consultation"
    if re.search(r"\b(?:hourly|timesheet)\b", d):
        return "hourly", "hourly"
    if re.search(r"\bbonus\b", d):
        return "bonus", "fixed"
    if re.search(r"\b(?:fixed\s+price|milestone)\b", d):
        return "fixed", "fixed"
    return "other", "other"


_TX_TYPE_LABELS: dict[str, str] = {
    "hourly": "Hourly",
    "fixed": "Fixed Price",
    "bonus": "Bonus",
    "fee": "Service Fee",
    "connects": "Connects",
    "withdrawal": "Withdrawal",
    "refund": "Refund",
    "other": "Other",
}

_TX_STATUS_LABELS: dict[str, str] = {
    "paid": "Paid",
    "pending": "Pending",
    "escrow": "Escrow",
    "in_review": "In Review",
    "open": "Open",
    "overdue": "Overdue",
    "refunded": "Refunded",
    "withdrawn": "Withdrawn",
    "void": "Void",
}

_DENIED_INVOICE_FILENAMES = frozenset({
    ".env", ".env.example", "config.yaml", "config.example.yaml", "auth.json",
    "state.db", "upwork.db", "write_gate.json", "pending_confirmations.json",
    "soul.md", "skill.md", "guard-upwork.py", "jobs.json", "plugin.yaml",
    "profile.yaml", "shell-hooks-allowlist.json",
})

_DENIED_INTERNAL_DIR_PARTS = frozenset({
    "plugins", "agent-hooks", "skills", "hooks", "cron", "sessions",
    "mcp-tokens", ".git", ".ssh",
})

_DENIED_SYSTEM_PREFIXES = ("/etc", "/proc", "/sys", "/var", "/usr", "/boot")
_SAFE_INVOICE_EXTS = frozenset({".pdf", ".csv", ".txt"})
_MAX_INVOICE_FILE_BYTES = 20 * 1024 * 1024


def _resolve_workspace_dir(db_path: str | Path | None = None) -> Path:
    if db_path is not None and str(db_path).strip():
        return Path(db_path).expanduser().resolve().parent
    override = os.environ.get("UPWORK_WORKSPACE_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    db_override = os.environ.get("UPWORK_AGENT_DB_PATH", "").strip()
    if db_override:
        return Path(db_override).expanduser().resolve().parent
    return WORKSPACE_DIR.resolve()


def _normalize_tx_status(raw: str, *, tx_type: str = "", default: str = "paid") -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (raw or "").strip().lower()).strip("_")
    if s in {"paid", "completed", "settled", "approved", "released", "cleared"}:
        return "paid"
    if s in {"in_review", "review", "submitted", "under_review"}:
        return "in_review"
    if s in {"escrow", "in_escrow", "funded", "active"}:
        return "escrow"
    if s in {"pending", "processing", "in_progress"}:
        return "pending"
    if s in {"open", "unpaid", "invoiced", "net30", "net_30", "due"}:
        return "open"
    if s in {"overdue", "past_due", "late"}:
        return "overdue"
    if s in {"refunded", "reversed", "chargeback"}:
        return "refunded"
    if s in {"withdrawn", "payout", "transferred"}:
        return "withdrawn"
    if s in {"void", "canceled", "cancelled"}:
        return "void"
    if tx_type == "withdrawal":
        return "withdrawn"
    if tx_type == "refund":
        return "refunded"
    return default


def _friendly_tx_type(raw: str) -> str:
    key = (raw or "other").strip().lower()
    return _TX_TYPE_LABELS.get(key, key.replace("_", " ").title() or "Other")


def _friendly_tx_status(raw: str) -> str:
    key = (raw or "paid").strip().lower()
    return _TX_STATUS_LABELS.get(key, key.replace("_", " ").title() or "Paid")


def _money_field(val: Any) -> float | None:
    if val is None or val == "" or isinstance(val, bool):
        return None
    if isinstance(val, dict):
        for k in ("rawValue", "amount", "value", "usd", "total"):
            if k in val and val.get(k) not in (None, ""):
                return _money_field(val.get(k))
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    neg = (s.startswith("(") and s.endswith(")")) or s.startswith("-")
    cleaned = re.sub(r"[^0-9.]", "", s)
    if not cleaned:
        return None
    try:
        num = float(cleaned)
        return -num if neg else num
    except ValueError:
        return None


def _csv_safe_cell(val: Any) -> str:
    text = str(val if val is not None else "").replace("\u2014", " - ").replace("\u2013", "-").strip()
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def _first_nonempty(row: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for k in keys:
        v = row.get(k)
        if v not in (None, ""):
            return v
    return ""


def _compute_csv_amounts(tx_type: str, amount: float, desc: str) -> tuple[float, float, float, int]:
    if tx_type == "fee":
        return 0.0, abs(amount), -abs(amount), 0
    if tx_type == "connects":
        m_conn = re.search(r"(\d+)\s+connects?", desc, re.IGNORECASE)
        cdelta = -int(m_conn.group(1)) if m_conn else -max(1, int(round(abs(amount) / CONNECT_PRICE_USD)))
        return 0.0, abs(amount), -abs(amount), cdelta
    if tx_type in {"hourly", "fixed", "bonus"}:
        val = max(0.0, amount)
        return val, 0.0, val, 0
    if tx_type in {"withdrawal", "refund"}:
        return 0.0, 0.0, -abs(amount), 0
    return 0.0, 0.0, 0.0, 0


def _parse_csv_row(raw_row: dict[str, Any], idx: int) -> dict[str, Any] | None:
    row = {str(k or "").strip().lower(): str(v or "").strip() for k, v in raw_row.items()}
    tx_date = _parse_date_ymd(str(_first_nonempty(row, ("date", "date worked", "dateworkedon", "tx_date"))))
    if not tx_date:
        return None
    raw_type = row.get("type") or row.get("transaction type") or ("Hourly" if "hours" in row else "")
    desc = str(_first_nonempty(row, ("description", "summary", "memo", "contract")))
    client_name = sanitize_untrusted_text(
        _first_nonempty(row, ("team", "account name", "client", "client name", "company")), max_len=140,
    )
    if not client_name and desc:
        m_cl = re.search(r"(?:for|from|with)\s+([A-Z][A-Za-z0-9 &.\-]{2,50})", desc)
        if m_cl:
            client_name = sanitize_untrusted_text(m_cl.group(1), max_len=100)
    amount = _to_float(_first_nonempty(row, ("amount", "total charges", "charges", "net")), 0.0)
    hours = _to_float(_first_nonempty(row, ("hours", "total hours", "totalhoursworked")), 0.0)
    tx_type, contract_type = _classify_csv_tx_type(raw_type, desc)
    gross, fee, net, connects_delta = _compute_csv_amounts(tx_type, amount, desc)
    ref_raw = _first_nonempty(row, ("ref id", "reference id", "invoice #", "invoice number", "invoice ref", "id"))
    invoice_ref = sanitize_untrusted_text(ref_raw, max_len=80)
    status = _normalize_tx_status(row.get("status") or "", tx_type=tx_type, default="paid")
    clean_desc = sanitize_untrusted_text(desc, max_len=240)
    ref_id = invoice_ref or f"csv_{tx_date}_{hashlib.sha256(f'{tx_date}|{tx_type}|{client_name}|{amount}|{hours}|{idx}'.encode()).hexdigest()[:12]}"
    return {
        "tx_id": str(ref_id), "tx_date": tx_date, "tx_type": tx_type,
        "client_name": client_name, "contract_type": contract_type,
        "gross_amount": round(gross, 2), "fee_amount": round(fee, 2), "net_amount": round(net, 2),
        "connects_delta": connects_delta, "hours": round(hours, 2),
        "invoice_ref": invoice_ref, "status": status, "description": clean_desc,
        "raw": {"type": raw_type, "description": clean_desc},
    }


def _parse_upwork_csv_text(csv_text: str) -> list[dict[str, Any]]:
    text = (csv_text or "").lstrip("\ufeff").strip()
    if not text:
        return []
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return []
    txs: list[dict[str, Any]] = []
    for idx, raw_row in enumerate(reader):
        if isinstance(raw_row, dict):
            parsed = _parse_csv_row(raw_row, idx)
            if parsed is not None:
                txs.append(parsed)
    return txs


def _timesheet_to_tx(ts: dict[str, Any], idx: int) -> dict[str, Any] | None:
    d_ymd = _parse_date_ymd(str(ts.get("dateWorkedOn") or ts.get("date") or ""))
    if not d_ymd:
        return None
    hrs = _to_float(ts.get("totalHoursWorked") or ts.get("hours"), 0.0)
    charges = _to_float(ts.get("totalCharges") or ts.get("amount"), 0.0)
    contract_obj: dict[str, Any] = ts.get("contract") if isinstance(ts.get("contract"), dict) else {}
    client_name = sanitize_untrusted_text(ts.get("client_name") or contract_obj.get("title") or "Hourly Client", max_len=140)
    memo = sanitize_untrusted_text(ts.get("memo") or "", max_len=160)
    digest = hashlib.sha256(f"ts|{d_ymd}|{client_name}|{hrs}|{charges}|{memo}|{idx}".encode()).hexdigest()[:12]
    return {
        "tx_id": f"ts_{d_ymd}_{digest}", "tx_date": d_ymd, "tx_type": "hourly",
        "client_name": client_name, "contract_type": "hourly",
        "gross_amount": round(charges, 2), "fee_amount": 0.0, "net_amount": round(charges, 2),
        "connects_delta": 0, "hours": round(hrs, 2),
        "invoice_ref": "", "status": "paid", "description": memo or "Hourly work",
        "raw": {"memo": memo},
    }


def _contract_to_tx(c: dict[str, Any]) -> dict[str, Any] | None:
    amt = _to_float(c.get("total_earned") or c.get("totalCharges") or c.get("amount"), 0.0)
    d_ymd = _parse_date_ymd(str(c.get("endDate") or c.get("createDate") or c.get("date") or ""))
    if amt <= 0 or not d_ymd:
        return None
    client_org: dict[str, Any] = c.get("clientOrganization") if isinstance(c.get("clientOrganization"), dict) else {}
    cname = sanitize_untrusted_text(c.get("client_name") or client_org.get("name") or c.get("title") or "Client", max_len=140)
    model = str(c.get("deliveryModel") or c.get("contract_type") or "").lower()
    ctype = "consultation" if ("catalog" in model or "consult" in model) else ("hourly" if "hour" in model else "fixed")
    cid = str(c.get("id") or c.get("contract_id") or "")
    ctitle = sanitize_untrusted_text(c.get("title") or "", max_len=140)
    return {
        "tx_id": f"ct_{cid or d_ymd}_{hashlib.sha256(cname.encode('utf-8')).hexdigest()[:8]}",
        "tx_date": d_ymd, "tx_type": "hourly" if ctype == "hourly" else "fixed",
        "client_name": cname, "contract_type": ctype,
        "gross_amount": round(amt, 2), "fee_amount": 0.0, "net_amount": round(amt, 2),
        "connects_delta": 0, "hours": round(_to_float(c.get("hours"), 0.0), 2),
        "invoice_ref": cid, "status": "paid", "description": ctitle,
        "raw": {"title": ctitle},
    }


def _ingest_timesheets_and_contracts(
    timesheets: list[dict[str, Any]] | None,
    contracts: list[dict[str, Any]] | None,
    metrics: dict[str, Any] | None,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    tx_batch: list[dict[str, Any]] = [
        tx for idx, ts in enumerate(timesheets or [])
        if isinstance(ts, dict) and (tx := _timesheet_to_tx(ts, idx)) is not None
    ]
    if isinstance(contracts, list):
        active_cnt = closed_cnt = 0
        for c in contracts:
            if not isinstance(c, dict):
                continue
            st = str(c.get("status") or "").upper()
            active_cnt += int(st == "ACTIVE")
            closed_cnt += int(st == "CLOSED")
            tx = _contract_to_tx(c)
            if tx is not None:
                tx_batch.append(tx)
        metrics = dict(metrics or {})
        metrics.setdefault("active_contracts", active_cnt)
        metrics.setdefault("closed_contracts", closed_cnt)
    return tx_batch, metrics


_TX_DATE_KEYS = ("tx_date", "date", "transactionDate", "invoiceDate", "paidDate", "createdDateTime", "dueDate", "dateWorkedOn", "timestamp")
_TX_CLIENT_KEYS = ("client_name", "clientName", "client", "company", "companyName", "team", "accountName", "counterparty")
_TX_DESC_KEYS = ("description", "memo", "summary", "milestoneTitle", "title", "notes")
_TX_REF_KEYS = ("invoice_ref", "invoiceRef", "invoiceNumber", "invoice_number", "ref_id", "refId", "referenceId", "reference_id", "accountingId", "recordId", "receiptNumber")
_TX_GROSS_KEYS = ("gross_amount", "grossAmount", "gross", "totalBilled", "billed", "totalCharges", "amount", "depositAmount", "fundedAmount")
_TX_FEE_KEYS = ("fee_amount", "feeAmount", "fee", "serviceFee", "service_fee", "upworkFee", "upwork_fee")
_TX_NET_KEYS = ("net_amount", "netAmount", "net", "netPayout", "payout", "takeHome")


def _first_money(item: dict[str, Any], keys: tuple[str, ...]) -> float | None:
    for k in keys:
        if k in item and item.get(k) not in (None, ""):
            val = _money_field(item.get(k))
            if val is not None:
                return val
    return None


def _resolve_tx_type_and_contract(raw_type: str, description: str, kind: str, hours: float) -> tuple[str, str]:
    if raw_type.strip():
        return _classify_csv_tx_type(raw_type, description)
    if kind == "milestone":
        return "fixed", "fixed"
    if kind == "invoice":
        t = "hourly" if hours > 0 else "fixed"
        return t, t
    tx_type, contract_type = _classify_csv_tx_type("", description)
    if tx_type == "other":
        t = "hourly" if hours > 0 else "fixed"
        return t, t
    return tx_type, contract_type


def _compute_incoming_tx_money(
    tx_type: str,
    gross_opt: float | None,
    fee_opt: float | None,
    net_opt: float | None,
    connects_delta: int,
) -> tuple[float, float, float, int]:
    if tx_type in {"fee", "connects"}:
        fee = abs(fee_opt if fee_opt is not None else (gross_opt if gross_opt is not None else (net_opt or 0.0)))
        if tx_type == "connects":
            if connects_delta == 0 and fee > 0:
                connects_delta = -max(1, int(round(fee / CONNECT_PRICE_USD)))
            elif connects_delta > 0:
                connects_delta = -connects_delta
        return 0.0, fee, -fee, connects_delta
    if tx_type == "withdrawal":
        return 0.0, abs(fee_opt or 0.0), -abs(net_opt if net_opt is not None else (gross_opt or 0.0)), connects_delta
    if tx_type == "refund":
        return 0.0, 0.0, -abs(net_opt if net_opt is not None else (gross_opt or 0.0)), connects_delta

    fee = abs(fee_opt) if fee_opt is not None else 0.0
    if gross_opt is not None and net_opt is not None:
        gross, net = max(0.0, gross_opt), net_opt
        if fee_opt is None and gross >= net:
            fee = max(0.0, gross - net)
        return gross, fee, net, connects_delta
    if gross_opt is not None:
        gross = max(0.0, gross_opt)
        return gross, fee, max(0.0, gross - fee), connects_delta
    if net_opt is not None:
        net = max(0.0, net_opt)
        return net + fee, fee, net, connects_delta
    return 0.0, fee, 0.0, connects_delta


def _resolve_tx_id(
    item: dict[str, Any], *, invoice_ref: str, kind: str, tx_date: str, tx_type: str,
    client_name: str, gross: float, fee: float, net: float, description: str, idx: int,
) -> str:
    explicit_id = str(_first_nonempty(item, ("tx_id", "transactionId", "id"))).strip()
    if explicit_id:
        return explicit_id
    if invoice_ref:
        ref_slug = re.sub(r"[^a-z0-9]+", "_", invoice_ref.lower()).strip("_")[:48]
        return f"inv_{ref_slug}" if tx_type not in {"fee", "connects", "withdrawal"} else f"inv_{ref_slug}_{tx_type}"
    sig = f"{kind}|{tx_date}|{tx_type}|{client_name}|{gross:.2f}|{fee:.2f}|{net:.2f}|{description}|{idx}"
    return f"tx_{tx_date}_{hashlib.sha256(sig.encode('utf-8')).hexdigest()[:12]}"


def _normalize_incoming_tx_item(item: dict[str, Any], idx: int, *, kind: str = "transaction") -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    tx_date = _parse_date_ymd(str(_first_nonempty(item, _TX_DATE_KEYS)))
    if not tx_date:
        if kind in {"milestone", "invoice"}:
            tx_date = today_utc()
        else:
            return None

    raw_contract = item.get("contract") if isinstance(item.get("contract"), dict) else {}
    raw_org = raw_contract.get("clientOrganization") if isinstance(raw_contract.get("clientOrganization"), dict) else {}
    client_raw = _first_nonempty(item, _TX_CLIENT_KEYS) or raw_org.get("name") or raw_contract.get("title") or ""
    client_name = sanitize_untrusted_text(client_raw, max_len=140)
    description = sanitize_untrusted_text(_first_nonempty(item, _TX_DESC_KEYS), max_len=280)
    invoice_ref = sanitize_untrusted_text(_first_nonempty(item, _TX_REF_KEYS), max_len=80)
    hours = _to_float(_first_nonempty(item, ("hours", "totalHours", "totalHoursWorked", "billedHours")), 0.0)
    raw_type = str(_first_nonempty(item, ("tx_type", "type", "transactionType", "subtype", "category")))
    tx_type, contract_type = _resolve_tx_type_and_contract(raw_type, description, kind, hours)

    gross, fee, net, connects_delta = _compute_incoming_tx_money(
        tx_type,
        _first_money(item, _TX_GROSS_KEYS),
        _first_money(item, _TX_FEE_KEYS),
        _first_money(item, _TX_NET_KEYS),
        _to_int(item.get("connects_delta") or item.get("connects"), 0),
    )
    raw_status = str(_first_nonempty(item, ("status", "state", "paymentStatus", "milestoneState")))
    status = _normalize_tx_status(raw_status, tx_type=tx_type, default="escrow" if kind == "milestone" else "paid")
    tx_id = _resolve_tx_id(
        item, invoice_ref=invoice_ref, kind=kind, tx_date=tx_date, tx_type=tx_type,
        client_name=client_name, gross=gross, fee=fee, net=net, description=description, idx=idx,
    )
    return {
        "tx_id": tx_id, "tx_date": tx_date, "tx_type": tx_type,
        "client_name": client_name, "contract_type": contract_type,
        "gross_amount": round(gross, 2), "fee_amount": round(fee, 2), "net_amount": round(net, 2),
        "connects_delta": connects_delta, "hours": round(max(0.0, hours), 2),
        "invoice_ref": invoice_ref, "status": status, "description": description,
        "raw": {"kind": kind, "raw_type": raw_type, "description": description},
    }


def _ingest_financial_items(
    transactions: list[dict[str, Any]] | None,
    invoices: list[dict[str, Any]] | None,
    milestones: list[dict[str, Any]] | None,
    financials: dict[str, Any] | None,
) -> tuple[list[dict[str, Any]], float | None, float | None]:
    tx_batch: list[dict[str, Any]] = []
    avail_out: float | None = None
    pend_out: float | None = None

    if isinstance(financials, dict) and financials:
        for k in ("available_balance", "availableBalance", "available", "availableToWithdraw"):
            if k in financials and financials.get(k) not in (None, ""):
                avail_out = _money_field(financials.get(k))
                if avail_out is not None:
                    break
        pend_parts: list[float] = []
        for k in ("pending_amount", "pendingAmount", "pending_balance", "pendingBalance", "pending"):
            if k in financials and financials.get(k) not in (None, ""):
                v = _money_field(financials.get(k))
                if v is not None:
                    pend_out = v
                    break
        if pend_out is None:
            for k in ("inReview", "in_review", "inEscrow", "in_escrow", "escrow_amount", "workInProgress"):
                v = _money_field(financials.get(k))
                if v is not None and v > 0:
                    pend_parts.append(v)
            if pend_parts:
                pend_out = round(sum(pend_parts), 2)

        for list_key, kind in (
            ("transactions", "transaction"),
            ("entries", "transaction"),
            ("records", "transaction"),
            ("invoices", "invoice"),
            ("milestones", "milestone"),
        ):
            sub_list = financials.get(list_key)
            if isinstance(sub_list, list):
                for idx, entry in enumerate(sub_list):
                    parsed = _normalize_incoming_tx_item(entry, idx, kind=kind)
                    if parsed is not None:
                        tx_batch.append(parsed)

    for items, kind in ((transactions, "transaction"), (invoices, "invoice"), (milestones, "milestone")):
        for idx, entry in enumerate(items or []):
            parsed = _normalize_incoming_tx_item(entry, idx, kind=kind)
            if parsed is not None:
                tx_batch.append(parsed)

    return tx_batch, avail_out, pend_out


def _read_safe_csv_file(csv_path: str, *, db_path: str | Path | None = None) -> tuple[str, dict[str, Any] | None]:
    resolved, err = _validate_invoice_file_path(csv_path, db_path=db_path)
    if err is not None or resolved is None:
        return "", {"ok": False, "error": err or "Could not find that CSV file. Please upload or paste it again."}
    if resolved.suffix.lower() not in {".csv", ".txt"}:
        return "", {"ok": False, "error": "Only .csv export files can be imported here."}
    return resolved.read_text(encoding="utf-8", errors="replace"), None


def _save_single_proposal_entry(p: dict[str, Any], db_path: str | Path | None) -> None:
    status = _normalize_proposal_status(str(p.get("status") or "sent"))
    upsert_proposal(
        {
            "proposal_id": _first_nonempty(p, ("proposal_id", "id", "uid")),
            "job_id": _first_nonempty(p, ("job_id", "jobId")),
            "job_title": _first_nonempty(p, ("job_title", "title")),
            "status": status,
            "viewed_by_client": bool(p.get("viewed_by_client") or p.get("viewed") or status in {"viewed", "replied", "offer", "hired"}),
            "boosted": bool(p.get("boosted") or p.get("isBoosted") or p.get("is_boosted")),
            "connects_bid": _to_int(_first_nonempty(p, ("connects_bid", "connects", "bid")), 0),
            "opening_style": str(p.get("opening_style") or ""),
            "created_at": str(_first_nonempty(p, ("created_at", "createdDateTime")) or utc_iso()),
            "raw": p,
        },
        db_path=db_path,
    )


def _ingest_profile_and_proposals(
    profile: dict[str, Any] | None,
    proposals: list[dict[str, Any]] | None,
    db_path: str | Path | None,
) -> tuple[int, int]:
    profile_saved = 0
    if isinstance(profile, dict) and profile:
        personal: dict[str, Any] = profile.get("personalData") if isinstance(profile.get("personalData"), dict) else {}
        save_profile_snapshot(
            profile=profile,
            title=str(profile.get("title") or personal.get("title") or ""),
            overview=str(profile.get("overview") or profile.get("description") or personal.get("description") or ""),
            hourly_rate=_to_float(profile.get("hourly_rate") or profile.get("hourlyRate"), 0.0),
            skills=profile.get("skills") if isinstance(profile.get("skills"), list) else None,
            jss=profile.get("jss") if profile.get("jss") is not None else profile.get("jobSuccessScore"),
            total_earnings=_to_float(profile.get("total_earnings") or profile.get("totalEarnings"), 0.0),
            db_path=db_path,
        )
        profile_saved = 1

    proposals_saved = 0
    for p in (proposals if isinstance(proposals, list) else []):
        if isinstance(p, dict):
            _save_single_proposal_entry(p, db_path)
            proposals_saved += 1
    return profile_saved, proposals_saved


def ingest_stats(
    *,
    source: str = "mcp",
    period_label: str = "Recent activity",
    profile: dict[str, Any] | None = None,
    proposals: list[dict[str, Any]] | None = None,
    contracts: list[dict[str, Any]] | None = None,
    timesheets: list[dict[str, Any]] | None = None,
    transactions: list[dict[str, Any]] | None = None,
    invoices: list[dict[str, Any]] | None = None,
    milestones: list[dict[str, Any]] | None = None,
    financials: dict[str, Any] | None = None,
    available_balance: float | None = None,
    pending_amount: float | None = None,
    metrics: dict[str, Any] | None = None,
    csv_path: str = "",
    csv_text: str = "",
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Ingest Upwork account snapshots, live transactions/invoices/balances, CSV exports, or screenshot stats."""
    clean_source = (source or "mcp").strip().lower()
    if clean_source not in {"mcp", "csv", "screenshot", "pdf", "invoice"}:
        clean_source = "mcp"

    prof_saved, prop_saved = _ingest_profile_and_proposals(profile, proposals, db_path)
    counts = {"profile_saved": prof_saved, "proposals_saved": prop_saved, "transactions_saved": 0, "snapshots_saved": 0}

    tx_batch, metrics = _ingest_timesheets_and_contracts(timesheets, contracts, metrics)
    fin_batch, fin_avail, fin_pend = _ingest_financial_items(transactions, invoices, milestones, financials)
    tx_batch.extend(fin_batch)

    raw_csv = csv_text
    if csv_path.strip() and not raw_csv.strip():
        raw_csv, err = _read_safe_csv_file(csv_path, db_path=db_path)
        if err is not None:
            return err
        clean_source = "csv"

    if raw_csv.strip():
        tx_batch.extend(_parse_upwork_csv_text(raw_csv))
        clean_source = "csv"

    if tx_batch:
        counts["transactions_saved"] = upsert_transactions(tx_batch, db_path=db_path)

    avail_val = _money_field(available_balance) if available_balance is not None else fin_avail
    pend_val = _money_field(pending_amount) if pending_amount is not None else fin_pend

    metrics_obj = dict(metrics or {})
    if avail_val is None and "available_balance" in metrics_obj:
        avail_val = _money_field(metrics_obj.get("available_balance"))
    if pend_val is None and "pending_amount" in metrics_obj:
        pend_val = _money_field(metrics_obj.get("pending_amount"))

    if metrics_obj or avail_val is not None or pend_val is not None:
        save_analytics_snapshot(
            period_label=period_label or "Recent activity",
            source=clean_source,
            metrics=metrics_obj,
            available_balance=avail_val,
            pending_amount=pend_val,
            db_path=db_path,
        )
        counts["snapshots_saved"] = 1

    return {
        "ok": True,
        "source": clean_source,
        "period_label": period_label,
        "available_balance": round(avail_val, 2) if avail_val is not None else None,
        "pending_amount": round(pend_val, 2) if pend_val is not None else None,
        **counts,
        "message": (
            f"Saved your Upwork stats ({counts['transactions_saved']} earnings/invoice entries, "
            f"{counts['proposals_saved']} proposals, {counts['snapshots_saved']} summary snapshot)."
        ),
    }


# ---- 3B. Invoice PDF / Billing File Reader & Accountant CSV Export ----

def _allowed_invoice_roots(db_path: str | Path | None = None) -> tuple[Path, ...]:
    profile_root = Path(os.environ.get("UPWORK_AGENT_PROFILE_DIR") or PROFILE_DIR).expanduser().resolve()
    ws_root = _resolve_workspace_dir(db_path=db_path)
    home = Path.home()
    candidates = [
        ws_root,
        WORKSPACE_DIR.resolve(),
        profile_root / "workspace",
        profile_root / "media",
        profile_root / "documents",
        profile_root / "downloads",
        profile_root / "cache",
        profile_root / "document_cache",
        profile_root / "image_cache",
        home / ".hermes" / "media",
        home / ".hermes" / "documents",
        home / ".hermes" / "downloads",
        home / ".hermes" / "cache",
        home / ".hermes" / "document_cache",
        home / "Documents",
        home / "Downloads",
    ]
    roots: list[Path] = []
    for cand in candidates:
        try:
            r = cand.resolve()
        except OSError:
            continue
        if r not in roots:
            roots.append(r)
    return tuple(roots)


def _validate_invoice_file_path(file_path: str, *, db_path: str | Path | None = None) -> tuple[Path | None, str | None]:
    raw = str(file_path or "").strip()
    if not raw or "\x00" in raw:
        return None, "Please share a valid invoice file path (.pdf, .csv, or .txt)."

    norm_raw = raw.replace("\\", "/")
    if ".." in norm_raw.split("/"):
        return None, "That file path is not allowed. Please upload the invoice into your workspace, media, documents, or downloads folder."

    p = Path(os.path.expanduser(raw))
    if not p.is_absolute():
        p = _resolve_workspace_dir(db_path=db_path) / p

    try:
        resolved = p.resolve()
    except OSError:
        return None, "Could not locate that file. Please upload it again."

    resolved_posix = resolved.as_posix()
    for sys_pref in _DENIED_SYSTEM_PREFIXES:
        if resolved_posix == sys_pref or resolved_posix.startswith(sys_pref + "/"):
            return None, "System folders cannot be read. Please upload the invoice file in chat."

    if any(part.lower() in _DENIED_INTERNAL_DIR_PARTS for part in resolved.parts):
        return None, "Internal folders cannot be read. Please upload the invoice file in chat."

    low_name = resolved.name.lower()
    if low_name.startswith(".") or low_name in _DENIED_INVOICE_FILENAMES:
        return None, "Configuration and hidden files cannot be read here."

    if resolved.suffix.lower() not in _SAFE_INVOICE_EXTS:
        return None, "Only .pdf, .csv, and .txt invoice or billing files are supported."

    allowed_roots = _allowed_invoice_roots(db_path=db_path)
    if not any(resolved.is_relative_to(root) for root in allowed_roots):
        return None, "Please place or upload the invoice inside your workspace, media, documents, or downloads folder first."

    if not resolved.is_file():
        return None, "Could not find that invoice file. Please upload it again."

    try:
        if resolved.stat().st_size > _MAX_INVOICE_FILE_BYTES:
            return None, "That file is larger than the 20 MB invoice limit."
    except OSError:
        return None, "Could not read that invoice file."

    return resolved, None


def _decode_pdf_literal_string(raw: str) -> str:
    out: list[str] = []
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            if nxt in "nrtbf":
                out.append({"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f"}[nxt])
                i += 2
            elif nxt in ("\\", "(", ")"):
                out.append(nxt)
                i += 2
            elif nxt in ("\n", "\r"):
                i += 2
                if nxt == "\r" and i < n and raw[i] == "\n":
                    i += 1
            elif "0" <= nxt <= "7":
                oct_digits = nxt
                j = i + 2
                while j < n and len(oct_digits) < 3 and "0" <= raw[j] <= "7":
                    oct_digits += raw[j]
                    j += 1
                out.append(chr(int(oct_digits, 8)))
                i = j
            else:
                out.append(nxt)
                i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _extract_pdf_text_from_stream(stream_text: str) -> list[str]:
    lines: list[str] = []
    cur: list[str] = []
    i = 0
    n = len(stream_text)

    def _flush() -> None:
        line = "".join(cur).strip()
        if line:
            lines.append(line)
        cur.clear()

    def _read_paren(pos: int) -> tuple[str, int]:
        depth = 1
        start = pos + 1
        j = start
        while j < n and depth > 0:
            c = stream_text[j]
            if c == "\\":
                j += 2
                continue
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if depth == 0:
                    return _decode_pdf_literal_string(stream_text[start:j]), j + 1
            j += 1
        return _decode_pdf_literal_string(stream_text[start:j]), j

    while i < n:
        ch = stream_text[i]
        if ch == "(":
            txt, i = _read_paren(i)
            cur.append(txt)
            continue
        if ch == "[":
            i += 1
            arr_parts: list[str] = []
            while i < n and stream_text[i] != "]":
                if stream_text[i] == "(":
                    piece, i = _read_paren(i)
                    arr_parts.append(piece)
                else:
                    m_num = re.match(r"[-+]?\d+(?:\.\d+)?", stream_text[i:])
                    if m_num:
                        try:
                            if float(m_num.group(0)) < -120.0:
                                arr_parts.append(" ")
                        except ValueError:
                            pass
                        i += len(m_num.group(0))
                    else:
                        i += 1
            if i < n and stream_text[i] == "]":
                i += 1
            if arr_parts:
                cur.append("".join(arr_parts))
            continue
        if stream_text.startswith(("T*", "Td", "TD", "Tm", "ET"), i):
            prev_ok = i == 0 or not stream_text[i - 1].isalnum()
            end_pos = i + 2
            next_ok = end_pos >= n or not stream_text[end_pos].isalnum()
            if prev_ok and next_ok:
                _flush()
                i = end_pos
                continue
        i += 1
    _flush()
    return lines


def _extract_pdf_text_pure_python(raw_bytes: bytes) -> str:
    """Pure-Python fallback PDF text extractor supporting uncompressed and FlateDecode streams."""
    extracted_lines: list[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\n?endstream", raw_bytes, re.DOTALL):
        chunk = match.group(1)
        decoded_bytes = chunk
        for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
            try:
                decoded_bytes = zlib.decompress(chunk, wbits)
                break
            except zlib.error:
                continue
        stream_str = decoded_bytes.decode("latin-1", errors="ignore")
        if "Tj" in stream_str or "TJ" in stream_str or "BT" in stream_str:
            extracted_lines.extend(_extract_pdf_text_from_stream(stream_str))

    if not extracted_lines:
        whole = raw_bytes.decode("latin-1", errors="ignore")
        if "Tj" in whole or "TJ" in whole:
            extracted_lines.extend(_extract_pdf_text_from_stream(whole))

    return "\n".join(extracted_lines).strip()


def _extract_pdf_text(resolved_path: Path) -> tuple[str, str]:
    pdftotext_bin = "/usr/bin/pdftotext" if Path("/usr/bin/pdftotext").is_file() else (shutil.which("pdftotext") or "")
    if pdftotext_bin:
        try:
            proc = subprocess.run(  # noqa: S603
                [pdftotext_bin, "-layout", str(resolved_path), "-"],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout and proc.stdout.strip():
                return proc.stdout, "pdftotext"
        except Exception as exc:
            logger.debug("pdftotext failed, falling back to pure-Python extractor: %s", exc)
    raw_bytes = resolved_path.read_bytes()
    return _extract_pdf_text_pure_python(raw_bytes), "python_fallback"


def _clean_invoice_field(val: str, max_len: int = 120) -> str:
    cleaned = sanitize_untrusted_text(val, max_len=max_len)
    cleaned = cleaned.replace("\u2014", " - ").replace("\u2013", "-")
    return " ".join(cleaned.split()).strip(" :;-")


def _extract_invoice_ref(text: str) -> str:
    patterns = (
        r"(?i)\bInvoice\s*(?:Number|No\.?|#|ID)\s*[:#]?\s*([A-Z0-9][A-Z0-9\-_/]{2,35})",
        r"(?i)\bRef(?:erence)?\.?\s*(?:Number|No\.?|#|ID)\s*[:#]?\s*([A-Z0-9][A-Z0-9\-_/]{2,35})",
        r"(?i)\bTransaction\s*(?:ID|No\.?|#)\s*[:#]?\s*([A-Z0-9][A-Z0-9\-_/]{2,35})",
        r"(?i)\bReceipt\s*(?:Number|No\.?|#)\s*[:#]?\s*([A-Z0-9][A-Z0-9\-_/]{2,35})",
    )
    skip_words = {"date", "total", "amount", "summary", "period", "status", "billed", "paid", "from", "to"}
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            cand = m.group(1).strip(" .,:;")
            if cand.lower() not in skip_words and any(ch.isdigit() for ch in cand):
                return _clean_invoice_field(cand, max_len=60)
    return ""


def _extract_invoice_date_and_period(text: str) -> tuple[str, str]:
    date_tok = (
        r"(?:[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4}"
        r"|\d{4}[-/]\d{1,2}[-/]\d{1,2}"
        r"|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}"
        r"|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})"
    )
    tx_date = ""
    for pat in (
        rf"(?i)\b(?:Invoice\s+Date|Date\s+Issued|Issue\s+Date|Payment\s+Date|Paid\s+Date|Transaction\s+Date|Statement\s+Date|Date)\s*[:\-]?\s*({date_tok})",
        rf"({date_tok})",
    ):
        m = re.search(pat, text)
        if m:
            parsed = _parse_date_ymd(m.group(1))
            if parsed:
                tx_date = parsed
                break
    if not tx_date:
        tx_date = today_utc()

    billing_period = ""
    m_per = re.search(
        r"(?i)\b(?:Billing\s+Period|Service\s+Period|Work\s+Period|Period|Week\s+Ending|For\s+Period)\s*[:\-]\s*([^\n]{5,80})",
        text,
    )
    if m_per:
        seg = re.split(r"\s{3,}", m_per.group(1).strip())[0]
        billing_period = _clean_invoice_field(seg, max_len=80)
    if not billing_period:
        m_rng = re.search(
            r"([A-Za-z]{3,9}\s+\d{1,2}(?:,\s*\d{4})?\s*(?:to|-|\u2013|\u2014)\s*[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4}"
            r"|\d{4}-\d{2}-\d{2}\s*(?:to|-)\s*\d{4}-\d{2}-\d{2})",
            text,
        )
        if m_rng:
            billing_period = _clean_invoice_field(m_rng.group(1), max_len=80)
    return tx_date, billing_period


def _extract_invoice_client(lines: list[str], default_client: str = "") -> str:
    label_re = re.compile(
        r"(?i)^\s*(?:Bill\s+To|Billed\s+To|Client(?:\s+Name)?|Company|Account\s+Name|Customer|Team|Sold\s+To)\s*[:\-]?\s*(.*)$"
    )
    col_split_re = re.compile(r"\s{3,}|\b(?:Invoice|Billing\s+Period|Date|Due|Ref|Status|Amount)\b", re.IGNORECASE)
    skip_clients = {"upwork", "upwork global inc", "upwork global inc.", "freelancer", "none", "n/a", ""}

    for idx, line in enumerate(lines):
        m = label_re.match(line)
        if not m:
            continue
        rest = col_split_re.split(m.group(1).strip(), maxsplit=1)[0].strip(" :,-")
        if rest and rest.lower() not in skip_clients:
            return _clean_invoice_field(rest, max_len=120)
        # Check next non-empty line for multi-line Bill To blocks
        for nxt in lines[idx + 1 : idx + 4]:
            cand = col_split_re.split(nxt.strip(), maxsplit=1)[0].strip(" :,-")
            if cand and cand.lower() not in skip_clients and not re.match(r"^(?:invoice|date|period|status|total|subtotal|hours|description)", cand, re.IGNORECASE):
                return _clean_invoice_field(cand, max_len=120)
    return _clean_invoice_field(default_client, max_len=120)


_INVOICE_AMT_PAT = r"[-(\s]*(?:USD\s*)?\$\s*([\d,]+(?:\.\d{2})?)\)?|\bUSD\s*([\d,]+(?:\.\d{2})?)"
_INVOICE_SUMMARY_SKIP_RE = re.compile(
    r"(?i)\b(?:sub\s*-?\s*total|gross|service\s+fee|platform\s+fee|upwork\s+fee|net\s+payout|net\s+amount|"
    r"net\s+take|take\s*-?\s*home|total\s+billed|total\s+payout|invoice\s+total|grand\s+total|amount\s+due|balance\s+due|tax|vat)\b"
)


def _find_labeled_invoice_amount(lines: list[str], label_regex: str) -> float | None:
    for ln in lines:
        if re.search(label_regex, ln, re.IGNORECASE):
            matches = re.findall(_INVOICE_AMT_PAT, ln, re.IGNORECASE)
            if matches:
                last = matches[-1][0] or matches[-1][1]
                val = _money_field(last)
                if val is not None:
                    return abs(val)
    return None


def _extract_invoice_line_items(lines: list[str]) -> tuple[list[dict[str, Any]], float]:
    line_items: list[dict[str, Any]] = []
    item_hours_sum = 0.0
    for ln in lines:
        stripped = ln.strip()
        if not stripped or _INVOICE_SUMMARY_SKIP_RE.search(stripped):
            continue
        if re.match(r"(?i)^(?:description|item|service|hours|rate|amount)\b", stripped):
            continue
        money_hits = re.findall(r"\$\s*([\d,]+\.\d{2}|\d[\d,]*)", stripped)
        if not money_hits:
            continue
        item_amt = _money_field(money_hits[-1])
        if item_amt is None or item_amt <= 0:
            continue
        desc_part = re.split(r"\s{2,}|\$", stripped, maxsplit=1)[0].strip(" -|:")
        if len(desc_part) < 3 or re.match(r"(?i)^(?:bill\s+to|invoice|date|status|client|period)", desc_part):
            continue
        m_lh = re.search(r"(\d+(?:\.\d+)?)\s*(?:hrs?|hours?)\b", stripped, re.IGNORECASE) or re.search(r"\s{2,}(\d+(?:\.\d{1,2})?)\s{2,}\$", stripped)
        item_hrs = _to_float(m_lh.group(1), 0.0) if m_lh else 0.0
        item_hours_sum += item_hrs
        line_items.append({
            "description": _clean_invoice_field(desc_part, max_len=140),
            "hours": round(item_hrs, 2),
            "amount": round(item_amt, 2),
        })
    return line_items[:25], item_hours_sum


def _reconcile_invoice_totals(
    gross: float | None, fee: float | None, net: float | None, hours: float, full_text: str, line_items: list[dict[str, Any]]
) -> dict[str, Any]:
    is_fee_only = bool(
        re.search(r"(?i)\b(?:service\s+fee\s+invoice|freelancer\s+service\s+fee\s+statement|credit\s+note\s+for\s+service\s+fee)\b", full_text)
        and (gross is None or (fee is not None and abs(gross - fee) < 0.01 and net is None))
    )
    if is_fee_only:
        fee_val = round(abs(fee if fee is not None else (gross or 0.0)), 2)
        return {"tx_type": "fee", "contract_type": "other", "gross": 0.0, "fee": fee_val, "net": round(-fee_val, 2), "hours": 0.0, "line_items": line_items}

    fee_val = round(abs(fee), 2) if fee is not None else 0.0
    if gross is not None and net is not None:
        gross_val, net_val = round(max(0.0, gross), 2), round(net, 2)
        if fee is None and gross_val >= net_val:
            fee_val = round(gross_val - net_val, 2)
    elif gross is not None:
        gross_val = round(max(0.0, gross), 2)
        net_val = round(max(0.0, gross_val - fee_val), 2)
    elif net is not None:
        net_val = round(max(0.0, net), 2)
        gross_val = round(net_val + fee_val, 2)
    else:
        gross_val = net_val = 0.0

    low_full = full_text.lower()
    if "refund" in low_full and gross_val == 0 and net_val > 0:
        tx_type, contract_type, net_val = "refund", "other", -abs(net_val)
    elif hours > 0 or "hourly" in low_full or "timesheet" in low_full:
        tx_type, contract_type = "hourly", "hourly"
    elif "bonus" in low_full:
        tx_type, contract_type = "bonus", "fixed"
    elif "consultation" in low_full or "project catalog" in low_full:
        tx_type, contract_type = "fixed", "consultation"
    else:
        tx_type, contract_type = "fixed", "fixed"

    return {
        "tx_type": tx_type, "contract_type": contract_type,
        "gross": gross_val, "fee": fee_val, "net": net_val,
        "hours": round(max(0.0, hours), 2), "line_items": line_items,
    }


def _extract_invoice_amounts_and_items(lines: list[str], full_text: str) -> dict[str, Any]:
    gross = _find_labeled_invoice_amount(
        lines,
        r"\b(?:Gross(?:\s+(?:Billed|Amount|Total|Earnings))?|Sub\s*-?\s*Total|Total\s+(?:Billed|Charges|Invoice(?:\s+Amount)?|Amount\s+Due)|Amount\s+Billed|Invoice\s+Total)\b",
    )
    fee = _find_labeled_invoice_amount(
        lines,
        r"\b(?:Upwork\s+Service\s+Fee|Freelancer\s+Service\s+Fee|Service\s+Fee|Platform\s+Fee|Upwork\s+Fee)\b",
    )
    net = _find_labeled_invoice_amount(
        lines,
        r"\b(?:Net\s+(?:Payout|Amount|Total|Earnings|Proceeds|Take\s*-?\s*Home)|Take\s*-?\s*Home(?:\s+Pay)?|Total\s+Payout|Amount\s+Paid\s+to\s+Freelancer|You\s+Receive)\b",
    )
    if gross is None and net is None:
        gross = _find_labeled_invoice_amount(lines, r"(?:^|\s)(?:Total|Amount\s+Due|Balance\s+Due|Grand\s+Total)\b")

    m_hrs = re.search(
        r"(?i)\b(?:Total\s+Hours|Hours\s+Worked|Hours\s+Billed|Billed\s+Hours|Hours)\s*[:\-]?\s*(\d+(?:\.\d+)?)\b",
        full_text,
    )
    hours = _to_float(m_hrs.group(1), 0.0) if m_hrs else 0.0
    line_items, item_hours_sum = _extract_invoice_line_items(lines)
    if hours <= 0 and item_hours_sum > 0:
        hours = item_hours_sum
    if gross is None and net is None and line_items:
        gross = round(sum(it["amount"] for it in line_items), 2)
    return _reconcile_invoice_totals(gross, fee, net, hours, full_text, line_items)


def _parse_invoice_text(text: str, *, default_client: str = "", file_name: str = "") -> dict[str, Any]:
    norm_text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [ln for ln in norm_text.split("\n") if ln.strip()]
    invoice_ref = _extract_invoice_ref(norm_text)
    tx_date, billing_period = _extract_invoice_date_and_period(norm_text)
    client_name = _extract_invoice_client(lines, default_client=default_client)
    amounts = _extract_invoice_amounts_and_items(lines, norm_text)

    m_status = re.search(
        r"(?i)\bStatus\s*[:\-]\s*(Paid|Pending|In\s+Review|In\s+Escrow|Escrow|Open|Unpaid|Overdue|Refunded|Void|Settled|Completed)\b",
        norm_text,
    )
    status = _normalize_tx_status(m_status.group(1) if m_status else "", tx_type=amounts["tx_type"], default="paid")

    desc_bits: list[str] = []
    if amounts["line_items"]:
        desc_bits.append(amounts["line_items"][0]["description"])
    if billing_period:
        desc_bits.append(f"Period: {billing_period}")
    if not desc_bits:
        desc_bits.append(f"Invoice {invoice_ref}" if invoice_ref else (file_name or "Upwork invoice"))
    description = _clean_invoice_field(" | ".join(desc_bits), max_len=240)

    if invoice_ref:
        ref_slug = re.sub(r"[^a-z0-9]+", "_", invoice_ref.lower()).strip("_")[:48]
        tx_id = f"inv_{ref_slug}" if amounts["tx_type"] != "fee" else f"inv_{ref_slug}_fee"
    else:
        sig = f"inv|{tx_date}|{client_name}|{amounts['gross']:.2f}|{amounts['fee']:.2f}|{amounts['net']:.2f}|{file_name}"
        tx_id = f"inv_{tx_date}_{hashlib.sha256(sig.encode('utf-8')).hexdigest()[:12]}"

    return {
        "tx_id": tx_id,
        "invoice_ref": invoice_ref,
        "tx_date": tx_date,
        "client_name": client_name,
        "billing_period": billing_period,
        "hours": amounts["hours"],
        "gross_amount": amounts["gross"],
        "fee_amount": amounts["fee"],
        "net_amount": amounts["net"],
        "status": status,
        "tx_type": amounts["tx_type"],
        "contract_type": amounts["contract_type"],
        "description": description,
        "line_items": amounts["line_items"],
    }


def up_read_invoice_file(
    file_path: str,
    default_client: str = "",
    *,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Read an uploaded Upwork invoice PDF, Transaction History CSV, or billing text file and save it cleanly."""
    resolved, err = _validate_invoice_file_path(file_path, db_path=db_path)
    if err is not None or resolved is None:
        return {"ok": False, "error": err or "Could not open that invoice file."}

    ext = resolved.suffix.lower()
    if ext == ".csv":
        csv_text = resolved.read_text(encoding="utf-8", errors="replace")
        txs = _parse_upwork_csv_text(csv_text)
        if default_client.strip():
            clean_def = _clean_invoice_field(default_client, max_len=120)
            for tx in txs:
                if not tx.get("client_name"):
                    tx["client_name"] = clean_def
        saved_count = upsert_transactions(txs, db_path=db_path) if txs else 0
        totals = _compute_tx_totals(txs)
        summary = (
            f"Imported {saved_count} entries from {resolved.name}: "
            f"${totals['total_billed']:,.2f} billed, ${totals['upwork_fees_paid']:,.2f} in Upwork fees, "
            f"and ${totals['net_take_home']:,.2f} net take-home."
            if saved_count
            else f"Read {resolved.name}, but no dated Upwork transactions were found inside."
        )
        return {
            "ok": True,
            "file_name": resolved.name,
            "file_type": "csv",
            "extraction_method": "csv",
            "rows_imported": saved_count,
            "totals": totals,
            "summary": summary,
        }

    if ext == ".pdf":
        raw_text, method = _extract_pdf_text(resolved)
    else:
        raw_text = resolved.read_text(encoding="utf-8", errors="replace")
        method = "text"

    if not raw_text.strip():
        return {
            "ok": False,
            "file_name": resolved.name,
            "file_type": ext.lstrip("."),
            "error": "No readable text was found in that file. If it is a scanned image, send a clear screenshot instead.",
        }

    parsed = _parse_invoice_text(raw_text, default_client=default_client, file_name=resolved.name)
    saved_count = 0
    if parsed["gross_amount"] > 0 or parsed["fee_amount"] > 0 or parsed["net_amount"] != 0:
        saved_count = upsert_transactions(
            [{
                "tx_id": parsed["tx_id"],
                "tx_date": parsed["tx_date"],
                "tx_type": parsed["tx_type"],
                "client_name": parsed["client_name"],
                "contract_type": parsed["contract_type"],
                "gross_amount": parsed["gross_amount"],
                "fee_amount": parsed["fee_amount"],
                "net_amount": parsed["net_amount"],
                "connects_delta": 0,
                "hours": parsed["hours"],
                "invoice_ref": parsed["invoice_ref"],
                "status": parsed["status"],
                "description": parsed["description"],
                "raw": {
                    "file_name": resolved.name,
                    "billing_period": parsed["billing_period"],
                    "line_items": parsed["line_items"],
                },
            }],
            db_path=db_path,
        )

    ref_part = f" {parsed['invoice_ref']}" if parsed["invoice_ref"] else ""
    client_part = f" for {parsed['client_name']}" if parsed["client_name"] else ""
    hours_part = f" ({parsed['hours']:.1f} hours)" if parsed["hours"] > 0 else ""
    if parsed["tx_type"] == "fee":
        summary = (
            f"Read service fee invoice{ref_part} dated {parsed['tx_date']}: "
            f"${parsed['fee_amount']:,.2f} Upwork service fee. Saved to your transactions ledger."
        )
    else:
        summary = (
            f"Read invoice{ref_part}{client_part} dated {parsed['tx_date']}: "
            f"${parsed['gross_amount']:,.2f} billed, ${parsed['fee_amount']:,.2f} Upwork service fee, "
            f"${parsed['net_amount']:,.2f} net take-home{hours_part}. "
            + ("Saved to your transactions ledger." if saved_count else "No dollar totals were detected to save.")
        )

    return {
        "ok": True,
        "file_name": resolved.name,
        "file_type": ext.lstrip("."),
        "extraction_method": method,
        "invoice_ref": parsed["invoice_ref"],
        "date": parsed["tx_date"],
        "client_name": parsed["client_name"],
        "billing_period": parsed["billing_period"],
        "hours": parsed["hours"],
        "gross_amount": parsed["gross_amount"],
        "fee_amount": parsed["fee_amount"],
        "net_amount": parsed["net_amount"],
        "status": _friendly_tx_status(parsed["status"]),
        "tx_type": _friendly_tx_type(parsed["tx_type"]),
        "description": parsed["description"],
        "line_items": parsed["line_items"],
        "saved_tx_id": parsed["tx_id"] if saved_count else "",
        "saved_count": saved_count,
        "summary": summary,
    }


read_invoice_file = up_read_invoice_file


_HOURS_HM_RE = re.compile(r"\b(\d{1,3}):(\d{2})\s*hrs?\b", re.IGNORECASE)
_HOURS_DEC_RE = re.compile(r"\b(\d{1,3}(?:\.\d{1,2})?)\s*hrs?\b", re.IGNORECASE)


def _tx_description_text(tx: dict[str, Any]) -> str:
    raw_val = tx.get("raw")
    raw: dict[str, Any] = raw_val if isinstance(raw_val, dict) else {}
    return " ".join(
        str(x or "").strip()
        for x in (tx.get("description"), raw.get("description"), raw.get("type"), tx.get("invoice_ref"))
        if str(x or "").strip()
    )


def _is_period_summary_row(tx: dict[str, Any]) -> bool:
    raw_val = tx.get("raw")
    raw: dict[str, Any] = raw_val if isinstance(raw_val, dict) else {}
    if str(raw.get("row_kind") or tx.get("row_kind") or "").lower() == "period_summary":
        return True
    desc = _tx_description_text(tx).lower()
    client = str(tx.get("client_name") or "").strip().lower()
    if desc.startswith("summary ") or client.startswith("summary "):
        return True
    return bool(re.search(r"\bsummary\s+[a-z]{3,9}\s+(?:to|-|–)\s+[a-z]{3,9}\b", desc))


def _is_connects_row(tx: dict[str, Any]) -> bool:
    t_type = str(tx.get("tx_type") or "").strip().lower()
    if t_type == "connects":
        return True
    desc = _tx_description_text(tx).lower()
    return "connects" in desc and t_type in {"fee", "other", "connects", ""}


def _is_tax_fee_row(tx: dict[str, Any]) -> bool:
    t_type = str(tx.get("tx_type") or "").strip().lower()
    desc = _tx_description_text(tx).lower()
    return t_type in {"fee", "tax", "vat"} and any(k in desc for k in ("vat", "tax", "gst", "iva"))


def _effective_hours_for_tx(tx: dict[str, Any]) -> float:
    hrs = float(tx.get("hours") or 0.0)
    if hrs > 0:
        return hrs
    desc = _tx_description_text(tx)
    if not desc:
        return 0.0
    m_hm = _HOURS_HM_RE.search(desc)
    if m_hm:
        return round(int(m_hm.group(1)) + int(m_hm.group(2)) / 60.0, 2)
    m_dec = _HOURS_DEC_RE.search(desc)
    if m_dec:
        return round(float(m_dec.group(1)), 2)
    return 0.0


def _filter_period_summaries(txs: list[dict[str, Any]], *, date_bounded: bool) -> list[dict[str, Any]]:
    """Exclude multi-month cumulative summary rows whenever itemized entries exist in a date-bounded range."""
    if not txs:
        return []
    itemized = [tx for tx in txs if not _is_period_summary_row(tx)]
    if itemized and (date_bounded or len(itemized) < len(txs)):
        return itemized
    return list(txs)


def _compute_tx_totals(txs: list[dict[str, Any]]) -> dict[str, Any]:
    total_billed = 0.0
    service_fees_usd = 0.0
    tax_on_fees_usd = 0.0
    connects_cost_usd = 0.0
    refunds_total = 0.0
    total_hours = 0.0
    invoice_count = 0

    for tx in txs:
        status = str(tx.get("status") or "paid").strip().lower()
        if status in {"void", "canceled", "cancelled"}:
            continue
        t_type = str(tx.get("tx_type") or "").strip().lower()
        gross = float(tx.get("gross_amount") or 0.0)
        fee = float(tx.get("fee_amount") or 0.0)
        net = float(tx.get("net_amount") or 0.0)
        hrs = _effective_hours_for_tx(tx)

        if _is_connects_row(tx):
            connects_cost_usd += abs(fee or net or gross)
        elif _is_tax_fee_row(tx):
            tax_on_fees_usd += abs(fee or net or gross)
        elif t_type == "fee":
            service_fees_usd += abs(fee or net or gross)
        elif t_type == "refund":
            refunds_total += abs(net or gross)
        elif t_type == "withdrawal":
            continue
        else:
            amt = gross if gross > 0 else max(0.0, net)
            if amt > 0 or hrs > 0:
                total_billed += amt
                service_fees_usd += max(0.0, abs(fee))
                total_hours += max(0.0, hrs)
                if t_type in {"hourly", "fixed", "bonus"} or (str(tx.get("invoice_ref") or "").strip() and amt > 0):
                    invoice_count += 1

    total_fees_and_tax = service_fees_usd + tax_on_fees_usd
    net_after_fees_and_tax = max(0.0, total_billed - total_fees_and_tax - refunds_total)
    return {
        "total_billed": round(total_billed, 2),
        "gross_billed_usd": round(total_billed, 2),
        "service_fees_usd": round(service_fees_usd, 2),
        "tax_on_fees_usd": round(tax_on_fees_usd, 2),
        "upwork_fees_paid": round(total_fees_and_tax, 2),
        "connects_cost_usd": round(connects_cost_usd, 2),
        "net_take_home": round(net_after_fees_and_tax, 2),
        "net_after_fees_and_tax_usd": round(net_after_fees_and_tax, 2),
        "total_hours": round(total_hours, 2),
        "invoice_count": int(invoice_count),
    }


def format_transactions_csv(rows: list[dict[str, Any]], totals: dict[str, Any] | None = None) -> str:
    """Format normalized transaction rows into an accountant-ready UTF-8 CSV string."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Date",
        "Client",
        "Type",
        "Invoice / Ref #",
        "Description",
        "Hours",
        "Gross Billed (USD)",
        "Upwork Fee (USD)",
        "Net Take-Home (USD)",
        "Status",
    ])
    for r in rows:
        dt = r.get("tx_date") or r.get("date") or ""
        cl = r.get("client_name") or r.get("client") or "Upwork"
        raw_tp = r.get("tx_type") or r.get("type") or "Other"
        tp_label = _friendly_tx_type(raw_tp) if str(raw_tp).islower() else str(raw_tp)
        ref = r.get("invoice_ref") or ""
        desc = r.get("description") or ""
        hrs = _effective_hours_for_tx(r)
        gross = float(r.get("gross_amount") if "gross_amount" in r else (r.get("gross") or 0.0))
        fee = float(r.get("fee_amount") if "fee_amount" in r else (r.get("fee") or 0.0))
        net = float(r.get("net_amount") if "net_amount" in r else (r.get("net") or 0.0))
        raw_st = r.get("status") or "Paid"
        st_label = _friendly_tx_status(raw_st) if str(raw_st).islower() else str(raw_st)
        writer.writerow([
            _csv_safe_cell(dt),
            _csv_safe_cell(cl),
            _csv_safe_cell(tp_label),
            _csv_safe_cell(ref),
            _csv_safe_cell(desc),
            f"{hrs:.2f}",
            f"{gross:.2f}",
            f"{fee:.2f}",
            f"{net:.2f}",
            _csv_safe_cell(st_label),
        ])

    if totals:
        writer.writerow([
            "TOTALS",
            f"{int(totals.get('invoice_count', 0))} invoices",
            "",
            "",
            f"Connects Cost: ${float(totals.get('connects_cost_usd', 0.0)):.2f}",
            f"{float(totals.get('total_hours', 0.0)):.2f}",
            f"{float(totals.get('total_billed', 0.0)):.2f}",
            f"{float(totals.get('upwork_fees_paid', 0.0)):.2f}",
            f"{float(totals.get('net_take_home', 0.0)):.2f}",
            "",
        ])
    return buf.getvalue()


def up_export_transactions_csv(
    start_date: str = "",
    end_date: str = "",
    client: str = "",
    tx_type: str = "",
    period_label: str = "",
    *,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Export filtered Upwork transactions and invoices into an accountant-ready UTF-8 CSV file."""
    clean_start = _parse_date_ymd(start_date) if start_date.strip() else ""
    clean_end = _parse_date_ymd(end_date) if end_date.strip() else ""
    clean_client = sanitize_untrusted_text(client, max_len=120)
    clean_type = sanitize_untrusted_text(tx_type, max_len=40).lower()
    clean_period = sanitize_untrusted_text(period_label, max_len=80)

    matched_raw = list_transactions(
        limit=10000,
        start_date=clean_start,
        end_date=clean_end,
        client=clean_client,
        tx_type=clean_type,
        order_desc=True,
        db_path=db_path,
    )
    matched = _filter_period_summaries(matched_raw, date_bounded=bool(clean_start or clean_end))
    totals = _compute_tx_totals(matched)
    csv_content = format_transactions_csv(matched, totals=totals)

    raw_slug = (
        clean_period
        or clean_client
        or (f"{clean_start}-to-{clean_end}" if clean_start and clean_end else (clean_start or clean_end))
        or clean_type
        or "all"
    )
    slug = re.sub(r"[^a-z0-9]+", "-", raw_slug.lower()).strip("-")[:40] or "all"
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    file_name = f"upwork-transactions-{slug}-{stamp}.csv"

    exports_dir = _resolve_workspace_dir(db_path=db_path) / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    out_path = exports_dir / file_name
    fd, tmp_name = tempfile.mkstemp(dir=str(exports_dir), prefix=".export.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with contextlib.suppress(OSError):
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(csv_content)
        os.replace(tmp_path, out_path)
    except Exception:
        with contextlib.suppress(OSError):
            tmp_path.unlink(missing_ok=True)
        raise

    scope_desc = clean_period or (
        f"{clean_start} to {clean_end}" if clean_start and clean_end
        else (f"from {clean_start}" if clean_start else (f"through {clean_end}" if clean_end else "all recorded activity"))
    )
    if clean_client:
        scope_desc += f" for {clean_client}"

    summary = (
        f"Exported {len(matched)} entries ({totals['invoice_count']} invoices) covering {scope_desc}: "
        f"${totals['total_billed']:,.2f} billed, ${totals['upwork_fees_paid']:,.2f} Upwork fees, "
        f"${totals['connects_cost_usd']:,.2f} Connects cost, ${totals['net_take_home']:,.2f} net take-home "
        f"({totals['total_hours']:,.1f} hours)."
    )

    return {
        "ok": True,
        "csv_path": str(out_path),
        "file_name": file_name,
        "media_tag": f"MEDIA:{out_path}",
        "row_count": len(matched),
        "totals": totals,
        "filters": {
            "start_date": clean_start,
            "end_date": clean_end,
            "client": clean_client,
            "tx_type": clean_type,
            "period_label": clean_period,
        },
        "summary": summary,
    }


export_transactions_csv = up_export_transactions_csv


# ---- 4. Page Checkup (page_audit table) ----

def manage_page_audit(
    *,
    action: str = "get",
    current_title: str = "",
    suggested_title: str = "",
    current_overview: str = "",
    suggested_overview: str = "",
    current_skills: list[str] | None = None,
    missing_skills: list[str] | None = None,
    portfolio_tips: list[Any] | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Read or update your Upwork page checkup (title, first 200-char hook, 20 skills, portfolio tips)."""
    act = (action or "get").strip().lower()
    profile = get_latest_profile_snapshot(db_path=db_path) or {}
    if act in {"get", "show", "read"}:
        audit = get_page_audit(db_path=db_path)
        if not audit:
            return {
                "ok": True,
                "has_audit": False,
                "current_title": profile.get("title") or "",
                "current_overview": profile.get("overview") or "",
                "current_skills": profile.get("skills") or [],
                "message": "No page checkup saved yet. Pull your profile or run a peer comparison to build one.",
            }
        return {"ok": True, "has_audit": True, **audit}

    c_title = current_title or str(profile.get("title") or "")
    c_over = current_overview or str(profile.get("overview") or "")
    c_skills = current_skills if current_skills is not None else list(profile.get("skills") or [])

    m_skills = missing_skills
    if m_skills is None:
        comp_res = analyze_competitors(action="analyze", your_skills=c_skills, db_path=db_path)
        if comp_res.get("has_peers"):
            m_skills = [item["skill"] for item in (comp_res.get("skills_gap") or {}).get("missing") or []][:10]

    saved = save_page_audit(
        current_title=c_title,
        suggested_title=suggested_title,
        current_overview=c_over,
        suggested_overview=suggested_overview,
        current_skills=c_skills,
        missing_skills=m_skills,
        portfolio_tips=portfolio_tips,
        db_path=db_path,
    )
    warnings: list[str] = []
    if saved["suggested_title"] and len(saved["suggested_title"]) > 70:
        warnings.append(f"Suggested title is {len(saved['suggested_title'])} characters (keep it 70 or fewer).")
    if len(saved["current_skills"]) < 12:
        warnings.append(f"You are only using {len(saved['current_skills'])} of Upwork's 20 skill slots.")
    return {
        "ok": True,
        "has_audit": True,
        "warnings": warnings,
        **saved,
        "message": "Saved your updated Upwork page checkup.",
    }


# ---- 5. Live Interactive Report Payload Builder ----

def _merge_snapshot_metrics(snapshots: list[dict[str, Any]]) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for snap in reversed(snapshots):
        m = snap.get("metrics") or {}
        if isinstance(m, dict):
            for k, v in m.items():
                if v not in (None, "", []):
                    merged[k] = v
    return merged


def _tally_proposal_group(items: list[dict[str, Any]]) -> tuple[int, int, int, int, int]:
    sent = len(items)
    opened = sum(1 for p in items if p["viewed_by_client"] or p["status"] in {"viewed", "replied", "offer", "hired"})
    replied = sum(1 for p in items if p["status"] in {"replied", "offer", "hired"})
    hired = sum(1 for p in items if p["status"] == "hired")
    conn = sum(int(p.get("connects_bid") or 0) for p in items)
    return sent, opened, replied, hired, conn


def _build_boost_and_opening_styles(
    proposals: list[dict[str, Any]], snap_metrics: dict[str, Any]
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    boost_rows: list[dict[str, Any]] = []
    for label, flag, pref in (("Boosted", True, "boosted"), ("Regular", False, "regular")):
        grp = [p for p in proposals if bool(p["boosted"]) is flag]
        g_sent, g_open, g_rep, g_hire, g_conn = _tally_proposal_group(grp)
        if not proposals and snap_metrics.get(f"{pref}_sent"):
            g_sent = _to_int(snap_metrics.get(f"{pref}_sent"), 0)
            g_open = _to_int(snap_metrics.get(f"{pref}_viewed") or snap_metrics.get(f"{pref}_opened"), 0)
            g_rep = _to_int(snap_metrics.get(f"{pref}_replied"), 0)
            g_hire = _to_int(snap_metrics.get(f"{pref}_hired"), 0)
        boost_rows.append({
            "group": label, "sent": g_sent, "opened": g_open, "replied": g_rep, "hired": g_hire,
            "open_rate_pct": round((g_open / g_sent) * 100.0, 1) if g_sent else 0.0,
            "reply_rate_pct": round((g_rep / g_sent) * 100.0, 1) if g_sent else 0.0,
            "hire_rate_pct": round((g_hire / g_sent) * 100.0, 1) if g_sent else 0.0,
            "connects_used": g_conn,
        })

    b_row, r_row = boost_rows[0], boost_rows[1]
    if b_row["sent"] == 0 and r_row["sent"] == 0:
        boost_verdict = "Track a few boosted and regular proposals to see whether boosting pays off for you."
    elif b_row["sent"] == 0:
        boost_verdict = "All tracked proposals were regular (unboosted). No extra Connects spent on boosting."
    elif b_row["hire_rate_pct"] > r_row["hire_rate_pct"] + 4 or b_row["open_rate_pct"] > r_row["open_rate_pct"] + 15:
        boost_verdict = "Boosted proposals are getting noticeably more attention right now. Keep boosting only on standout clients."
    else:
        boost_verdict = "Regular proposals are matching or beating boosted ones. Save your Connects for top-tier jobs only."

    style_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in proposals:
        style_groups[(p.get("opening_style") or "").strip().lower() or "other"].append(p)
    opening_styles: list[dict[str, Any]] = []
    for sk, items in sorted(style_groups.items(), key=lambda kv: len(kv[1]), reverse=True):
        s_cnt, o_cnt, r_cnt, h_cnt, _ = _tally_proposal_group(items)
        opening_styles.append({
            "style_key": sk, "style_label": _OPENING_STYLE_LABELS.get(sk, sk.replace("_", " ").title()),
            "sent": s_cnt, "opened": o_cnt, "replied": r_cnt, "hired": h_cnt,
            "open_rate_pct": round((o_cnt / s_cnt) * 100.0, 1) if s_cnt else 0.0,
            "reply_rate_pct": round((r_cnt / s_cnt) * 100.0, 1) if s_cnt else 0.0,
            "hire_rate_pct": round((h_cnt / s_cnt) * 100.0, 1) if s_cnt else 0.0,
        })
    return {"rows": boost_rows, "verdict": boost_verdict}, opening_styles


def _build_proposals_section(
    proposals: list[dict[str, Any]],
    snap_metrics: dict[str, Any],
    total_earned: float,
    tx_connects_spent: int,
    tx_connects_cost: float,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    if proposals:
        sent = len(proposals)
        opened = sum(1 for p in proposals if p["viewed_by_client"] or p["status"] in {"viewed", "replied", "offer", "hired"})
        replied = sum(1 for p in proposals if p["status"] in {"replied", "offer", "hired"})
        hired = sum(1 for p in proposals if p["status"] == "hired")
        prop_connects = sum(int(p.get("connects_bid") or 0) for p in proposals)
    else:
        sent = _to_int(snap_metrics.get("proposals_sent"), 0)
        opened = _to_int(snap_metrics.get("proposals_viewed") or snap_metrics.get("proposals_opened"), 0)
        replied = _to_int(snap_metrics.get("proposals_replied") or snap_metrics.get("interviews"), 0)
        hired = _to_int(snap_metrics.get("jobs_won") or snap_metrics.get("hires"), 0)
        prop_connects = _to_int(snap_metrics.get("connects_spent"), 0)

    open_rate = round((opened / sent) * 100.0, 1) if sent > 0 else 0.0
    reply_rate = round((replied / sent) * 100.0, 1) if sent > 0 else 0.0
    hire_rate = round((hired / sent) * 100.0, 1) if sent > 0 else 0.0

    connects_spent = max(tx_connects_spent, prop_connects)
    connects_cost = round(tx_connects_cost if tx_connects_cost > 0 else connects_spent * CONNECT_PRICE_USD, 2)

    if sent == 0:
        biggest_drop, drop_advice = "No proposals logged yet", "Sync your recent proposals or upload a Stats screenshot to see where proposals drop off."
    elif open_rate < 30:
        biggest_drop, drop_advice = "Most proposals are not getting opened", "Rewrite your first 2 lines (under 200 characters) to answer the client's main problem right away."
    elif opened > 0 and (replied / opened) < 0.35:
        biggest_drop, drop_advice = "Clients open your proposals, but few reply", "Add one clear past result and finish with a simple, low-friction question about their project."
    elif replied > 0 and (hired / replied) < 0.35:
        biggest_drop, drop_advice = "Good replies, but fewer turning into hires", "Offer a clear first step or short kickoff call with a concrete milestone plan."
    else:
        biggest_drop, drop_advice = "Healthy proposal funnel overall", "Keep focusing on high-quality clients and track which opening style wins the most replies."

    if connects_spent > 0 and total_earned > 0:
        connects_summary = f"You spent {connects_spent} Connects (about ${connects_cost:,.2f}) and earned ${total_earned:,.0f}, averaging ${round(total_earned / connects_spent, 2):,.2f} earned per Connect."
    elif connects_spent > 0:
        connects_summary = f"You spent {connects_spent} Connects (about ${connects_cost:,.2f}). Import your earnings history to compare money earned per Connect."
    else:
        connects_summary = "No Connects spend recorded yet."

    funnel = {
        "stages": [
            {"stage": "Sent", "count": sent, "pct": 100.0 if sent else 0.0},
            {"stage": "Opened", "count": opened, "pct": open_rate},
            {"stage": "Replied", "count": replied, "pct": reply_rate},
            {"stage": "Hired", "count": hired, "pct": hire_rate},
        ],
        "sent": sent, "opened": opened, "replied": replied, "hired": hired,
        "open_rate_pct": open_rate, "reply_rate_pct": reply_rate, "hire_rate_pct": hire_rate,
        "biggest_drop": biggest_drop, "drop_advice": drop_advice,
        "connects_spent": connects_spent, "connects_cost_usd": connects_cost,
        "earned_from_hires": round(total_earned, 2), "connects_summary": connects_summary,
    }
    boost_comparison, opening_styles = _build_boost_and_opening_styles(proposals, snap_metrics)
    return funnel, boost_comparison, opening_styles


def _build_clients_breakdown_dict(
    client_buckets: dict[str, dict[str, Any]],
    contract_totals: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    client_total = sum(v["earned"] for v in client_buckets.values())
    sorted_clients = sorted(client_buckets.items(), key=lambda kv: kv[1]["earned"], reverse=True)
    top_clients: list[dict[str, Any]] = []
    repeat_clients = new_clients = 0
    repeat_income = new_income = 0.0
    for idx, (cname, cdata) in enumerate(sorted_clients):
        earned, hrs = round(cdata["earned"], 2), round(cdata["hours"], 2)
        is_repeat = len(cdata["months"]) >= 2 or cdata["transactions"] >= 3
        if is_repeat:
            repeat_clients += 1
            repeat_income += earned
        else:
            new_clients += 1
            new_income += earned
        dom_type = max(cdata["types"].items(), key=lambda kv: kv[1])[0] if cdata["types"] else "Fixed Price"
        if idx < 10:
            top_clients.append({
                "name": cname, "earned": earned,
                "share_pct": round((earned / client_total) * 100.0, 1) if client_total > 0 else 0.0,
                "hours": hrs, "hourly_pay": round(earned / hrs, 2) if hrs > 0 else 0.0,
                "contract_type": dom_type, "is_repeat": is_repeat,
                "transactions": int(cdata["transactions"]),
                "color": _CLIENT_CHART_COLORS[idx % len(_CLIENT_CHART_COLORS)],
            })

    top_client_share = top_clients[0]["share_pct"] if top_clients else 0.0
    top_client_name = top_clients[0]["name"] if top_clients else ""
    concentration_warning = bool(sorted_clients and top_client_share > 50.0 and client_total > 0)
    concentration_note = (
        f"{top_client_name} makes up {top_client_share:.0f}% of your recorded income. "
        "Adding 1 or 2 steady clients will protect your income if their project pauses."
        if concentration_warning else ""
    )
    mix_total = sum(v["earned"] for v in contract_totals.values())
    contract_mix = [
        {
            "type": ctype, "earned": round(cinfo["earned"], 2),
            "share_pct": round((cinfo["earned"] / mix_total) * 100.0, 1) if mix_total > 0 else 0.0,
            "count": int(cinfo["count"]),
        }
        for ctype, cinfo in contract_totals.items()
        if cinfo["earned"] > 0 or ctype in ("Hourly", "Fixed Price")
    ]
    return {
        "top_clients": top_clients,
        "top_client_name": top_client_name,
        "repeat_vs_new": {
            "repeat_clients": repeat_clients, "new_clients": new_clients,
            "repeat_income": round(repeat_income, 2), "new_income": round(new_income, 2),
            "repeat_share_pct": round((repeat_income / client_total) * 100.0, 1) if client_total > 0 else 0.0,
        },
        "contract_mix": contract_mix,
        "top_client_share_pct": top_client_share,
        "concentration_warning": concentration_warning,
        "concentration_note": concentration_note,
        "total_clients": len(sorted_clients),
    }


def _accumulate_tx_into_buckets(
    tx: dict[str, Any],
    month_buckets: dict[str, dict[str, Any]],
    client_buckets: dict[str, dict[str, Any]],
    contract_totals: dict[str, dict[str, Any]],
    totals_acc: dict[str, float],
) -> None:
    ym = str(tx.get("tx_date") or "")[:7]
    if len(ym) != 7:
        return
    t_type = str(tx.get("tx_type") or "")
    gross, fee, net = float(tx.get("gross_amount") or 0.0), float(tx.get("fee_amount") or 0.0), float(tx.get("net_amount") or 0.0)
    hrs, cdelta = float(tx.get("hours") or 0.0), int(tx.get("connects_delta") or 0)
    if t_type == "connects":
        totals_acc["tx_connects_spent"] += abs(cdelta)
        totals_acc["tx_connects_cost"] += abs(fee or net)
        month_buckets[ym]["connects_spent"] += abs(cdelta)
    elif t_type == "fee":
        totals_acc["total_fees"] += abs(fee or net)
        month_buckets[ym]["fees"] += abs(fee or net)
    elif t_type != "withdrawal" and (gross > 0 or net > 0):
        amt = gross if gross > 0 else net
        earned_net = max(0.0, amt - fee)
        totals_acc["total_gross"] += amt
        totals_acc["total_fees"] += max(0.0, fee)
        totals_acc["total_hours"] += max(0.0, hrs)
        month_buckets[ym]["gross"] += amt
        month_buckets[ym]["fees"] += max(0.0, fee)
        month_buckets[ym]["earned"] += earned_net
        month_buckets[ym]["hours"] += max(0.0, hrs)
        cname = str(tx.get("client_name") or "").strip() or "Other Clients"
        ctype_raw = str(tx.get("contract_type") or t_type).lower()
        ctype_label = "Consultations" if "consult" in ctype_raw else ("Hourly" if "hour" in ctype_raw else "Fixed Price")
        cb = client_buckets[cname]
        cb["earned"] += earned_net
        cb["hours"] += max(0.0, hrs)
        cb["transactions"] += 1
        cb["months"].add(ym)
        cb["types"][ctype_label] += earned_net
        contract_totals[ctype_label]["earned"] += earned_net
        contract_totals[ctype_label]["count"] += 1


def _build_clients_and_monthly(
    txs: list[dict[str, Any]],
    proposals: list[dict[str, Any]],
    snap_metrics: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, float]]:
    month_buckets: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"earned": 0.0, "gross": 0.0, "fees": 0.0, "hours": 0.0, "connects_spent": 0, "proposals_sent": 0, "jobs_won": 0}
    )
    client_buckets: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"earned": 0.0, "hours": 0.0, "transactions": 0, "months": set(), "types": defaultdict(float)}
    )
    contract_totals: dict[str, dict[str, Any]] = {
        "Hourly": {"earned": 0.0, "count": 0},
        "Fixed Price": {"earned": 0.0, "count": 0},
        "Consultations": {"earned": 0.0, "count": 0},
    }
    totals_acc = {"total_gross": 0.0, "total_fees": 0.0, "total_hours": 0.0, "tx_connects_spent": 0.0, "tx_connects_cost": 0.0}

    for tx in txs:
        _accumulate_tx_into_buckets(tx, month_buckets, client_buckets, contract_totals, totals_acc)

    for p in proposals:
        ym = str(p.get("created_at") or "")[:7]
        if len(ym) == 7 and ym[4] == "-":
            month_buckets[ym]["proposals_sent"] += 1
            if p.get("status") == "hired":
                month_buckets[ym]["jobs_won"] += 1

    if not month_buckets and isinstance(snap_metrics.get("monthly_breakdown"), list):
        for row in snap_metrics["monthly_breakdown"]:
            if isinstance(row, dict) and row.get("month"):
                ym = str(row["month"])[:7]
                month_buckets[ym]["earned"] = _to_float(row.get("earned"), 0.0)
                month_buckets[ym]["gross"] = _to_float(row.get("gross") or row.get("earned"), 0.0)
                month_buckets[ym]["hours"] = _to_float(row.get("hours"), 0.0)
                month_buckets[ym]["jobs_won"] = _to_int(row.get("jobs_won"), 0)

    monthly_series = [
        {
            "month": ym, "label": _month_label(ym),
            "earned": (net_m := round(max(0.0, b["gross"] - b["fees"]) if b["gross"] > 0 else max(0.0, b["earned"]), 2)),
            "gross": round(b["gross"], 2), "fees": round(b["fees"], 2), "hours": (hrs := round(b["hours"], 2)),
            "hourly_pay": round(net_m / hrs, 2) if hrs > 0 else 0.0,
            "connects_spent": int(b["connects_spent"]),
            "proposals_sent": int(b["proposals_sent"]),
            "jobs_won": int(b["jobs_won"]),
        }
        for ym in sorted(month_buckets.keys())
        for b in (month_buckets[ym],)
    ]

    clients_breakdown = _build_clients_breakdown_dict(client_buckets, contract_totals)
    totals = {
        "total_gross": round(totals_acc["total_gross"], 2),
        "total_fees": round(totals_acc["total_fees"], 2),
        "total_net": round(max(0.0, totals_acc["total_gross"] - totals_acc["total_fees"]), 2),
        "total_hours": round(totals_acc["total_hours"], 2),
        "tx_connects_spent": float(totals_acc["tx_connects_spent"]),
        "tx_connects_cost": round(totals_acc["tx_connects_cost"], 2),
    }
    return monthly_series, clients_breakdown, totals


def _build_action_items(
    *,
    has_real_data: bool,
    overview: dict[str, Any],
    proposals_funnel: dict[str, Any],
    clients_breakdown: dict[str, Any],
    competitors_data: dict[str, Any],
    page_checkup: dict[str, Any],
) -> list[dict[str, str]]:
    if not has_real_data:
        return [
            {
                "priority": "Quick Win",
                "title": "Pull your Upwork profile and recent stats",
                "detail": "Ask your copilot to review your Upwork page or drop in your Transaction History export to fill this report with your live numbers.",
                "tab": "page",
            },
            {
                "priority": "High",
                "title": "Compare 5 to 10 top freelancers in your field",
                "detail": "See what top earners charge, which skills they list in their 20 slots, and what clients praise in their reviews.",
                "tab": "competitors",
            },
            {
                "priority": "Medium",
                "title": "Save 2 to 4 samples of your real writing",
                "detail": "Share past messages or proposals you wrote so every future draft sounds like you instead of a generic template.",
                "tab": "proposals",
            },
        ]

    items: list[dict[str, str]] = []
    if page_checkup["current_title_len"] > 70:
        items.append({
            "priority": "Quick Win",
            "title": "Trim your Upwork title to 70 characters or fewer",
            "detail": f"Your current title is {page_checkup['current_title_len']} characters and gets cut off in client search results.",
            "tab": "page",
        })
    if page_checkup["skills_count"] < 15 and page_checkup["missing_skills"]:
        top_missing = ", ".join(page_checkup["missing_skills"][:4])
        items.append({
            "priority": "Quick Win",
            "title": f"Fill your remaining skill slots ({page_checkup['skills_count']} of 20 used)",
            "detail": f"Top freelancers in your field commonly list: {top_missing}.",
            "tab": "page",
        })
    if proposals_funnel["sent"] >= 5 and proposals_funnel["open_rate_pct"] < 35:
        items.append({
            "priority": "High",
            "title": "Strengthen the first 2 lines of your proposals",
            "detail": f"Only {proposals_funnel['open_rate_pct']:.0f}% of your proposals are being opened. Lead with the client's main goal in the first 200 characters.",
            "tab": "proposals",
        })
    if clients_breakdown["concentration_warning"]:
        items.append({
            "priority": "Medium",
            "title": "Reduce single-client income risk",
            "detail": clients_breakdown["concentration_note"],
            "tab": "clients",
        })
    if competitors_data["peer_count"] > 0 and competitors_data["your_rate"] > 0 and competitors_data["your_rate"] < competitors_data["rate_low"]:
        items.append({
            "priority": "High",
            "title": "Test a higher hourly rate for new clients",
            "detail": competitors_data["rate_position_note"],
            "tab": "competitors",
        })

    if not items:
        items.append({
            "priority": "Medium",
            "title": "Keep your numbers fresh each week",
            "detail": "Log new proposals or drop in your latest Upwork export whenever you want an updated checkup.",
            "tab": "overview",
        })
    return items[:5]


def _build_competitors_report_section(
    *, listed_rate: float, total_earned: float, jss_val: Any, profile_title: str, db_path: str | Path | None
) -> dict[str, Any]:
    comp_analysis = analyze_competitors(action="analyze", only_fresh=False, db_path=db_path)
    if not comp_analysis.get("has_peers"):
        return {
            "niche": "", "peer_count": 0, "your_rate": round(listed_rate, 2),
            "rate_low": 0.0, "rate_typical": 0.0, "rate_top": 0.0,
            "rate_position_note": "Ask your copilot to compare 5 to 10 top freelancers in your field to see rate benchmarks here.",
            "filter_summary": "", "filter_pills": [],
            "rate_chart_rows": [], "peers": [], "must_have_skills": [], "missing_skills": [],
            "drop_candidates": [], "clients_love": [], "clients_complain": [],
        }
    rates, sgap, rev_ins = comp_analysis["rates"], comp_analysis["skills_gap"], comp_analysis["review_insights"]
    peers_list = [
        {
            "freelancer_id": p.get("freelancer_id") or "",
            "name": p.get("name") or "Top Freelancer",
            "title": p.get("title") or "",
            "hourly_rate": float(p.get("hourly_rate") or 0.0),
            "total_earnings": float(p.get("total_earnings") or 0.0),
            "total_jobs": int(p.get("total_jobs") or 0),
            "hours_billed": float(p.get("hours_billed") or 0.0),
            "country": str(p.get("country") or ""),
            "talent_type": str(p.get("talent_type") or "freelancer"),
            "jss": p.get("jss"),
            "badges": list(p.get("badges") or []),
            "skills": list(p.get("skills") or []),
            "opening_hook": str(p.get("opening_hook") or ""),
        }
        for p in comp_analysis["peers"]
    ]
    chart_rows = [
        {"name": p["name"], "hourly_rate": float(p["hourly_rate"]), "total_earnings": float(p["total_earnings"]), "jss": p["jss"], "is_you": False, "color": "#64748B", "title": p["title"]}
        for p in peers_list if p["hourly_rate"] > 0
    ]
    if listed_rate > 0:
        chart_rows.append({"name": "You", "hourly_rate": round(listed_rate, 2), "total_earnings": round(total_earned, 2), "jss": jss_val, "is_you": True, "color": "#14A800", "title": profile_title or "Your Upwork Page"})
    chart_rows.sort(key=lambda r: r["hourly_rate"])
    return {
        "niche": comp_analysis["niche"], "peer_count": comp_analysis["peer_count"],
        "your_rate": float(rates["your_rate"]), "rate_low": float(rates["low"]),
        "rate_typical": float(rates["typical"]), "rate_top": float(rates["top"]),
        "rate_position_note": rates["position_note"],
        "filter_summary": str(comp_analysis.get("filter_summary") or ""),
        "filter_pills": list(comp_analysis.get("filter_pills") or []),
        "rate_chart_rows": chart_rows, "peers": peers_list,
        "must_have_skills": sgap["must_have"], "missing_skills": sgap["missing"], "drop_candidates": sgap["drop_candidates"],
        "clients_love": rev_ins["clients_love"], "clients_complain": rev_ins["clients_complain"],
    }


def _build_page_checkup_section(
    profile: dict[str, Any] | None, audit: dict[str, Any] | None, competitors_data: dict[str, Any]
) -> dict[str, Any]:
    c_title = str((audit.get("current_title") if audit else "") or (profile.get("title") if profile else "") or "")
    s_title = str((audit.get("suggested_title") if audit else "") or "")
    c_over = str((audit.get("current_overview") if audit else "") or (profile.get("overview") if profile else "") or "")
    s_over = str((audit.get("suggested_overview") if audit else "") or "")
    c_skills = list((audit.get("current_skills") if audit and audit.get("current_skills") else (profile.get("skills") if profile else [])) or [])
    raw_missing = (
        audit.get("missing_skills")
        if audit and isinstance(audit.get("missing_skills"), list)
        else [item["skill"] for item in competitors_data["missing_skills"][:10]]
    )
    m_skills = list(raw_missing or [])
    tips_list = (audit.get("portfolio_tips") if audit and audit.get("portfolio_tips") else None) or [
        {"item": "Keep your title 70 characters or fewer with your main client outcome", "done": 0 < len(c_title) <= 70, "category": "Title"},
        {"item": "Make your first 200 overview characters speak directly to client problems", "done": len(c_over) >= 200, "category": "Overview"},
        {"item": "Fill 15 to 20 relevant skill slots matching top peers", "done": len(c_skills) >= 15, "category": "Skills"},
        {"item": "Add 3 before-and-after portfolio case studies with concrete results", "done": False, "category": "Portfolio"},
        {"item": "Publish 1 or 2 fixed-price Project Catalog offers for quick buys", "done": False, "category": "Project Catalog"},
        {"item": "Record a friendly 45 to 60 second intro video", "done": False, "category": "Intro Video"},
    ]
    return {
        "current_title": c_title, "suggested_title": s_title,
        "current_title_len": len(c_title), "suggested_title_len": len(s_title), "title_max_len": 70,
        "current_overview": c_over, "suggested_overview": s_over,
        "current_hook": " ".join(c_over.split())[:200], "suggested_hook": " ".join(s_over.split())[:200], "hook_max_len": 200,
        "current_skills": list(c_skills)[:MAX_UPWORK_SKILLS], "missing_skills": list(m_skills)[:MAX_UPWORK_SKILLS],
        "skills_count": min(MAX_UPWORK_SKILLS, len(c_skills)), "skills_max": MAX_UPWORK_SKILLS,
        "skills_fill_pct": round((min(MAX_UPWORK_SKILLS, len(c_skills)) / MAX_UPWORK_SKILLS) * 100.0, 1),
        "portfolio_tips": tips_list,
        "updated_at": (audit.get("updated_at") if audit else "") or (profile.get("captured_at") if profile else ""),
    }


def _resolve_snapshot_balances(
    snapshots: list[dict[str, Any]], snap_metrics: dict[str, Any]
) -> tuple[float | None, float | None]:
    avail_balance: float | None = None
    pend_amount: float | None = None
    for snap in snapshots:
        if avail_balance is None and snap.get("available_balance") is not None:
            avail_balance = _money_field(snap.get("available_balance"))
        if pend_amount is None and snap.get("pending_amount") is not None:
            pend_amount = _money_field(snap.get("pending_amount"))
        if avail_balance is not None and pend_amount is not None:
            break
    if avail_balance is None and snap_metrics.get("available_balance") not in (None, ""):
        avail_balance = _money_field(snap_metrics.get("available_balance"))
    if pend_amount is None and snap_metrics.get("pending_amount") not in (None, ""):
        pend_amount = _money_field(snap_metrics.get("pending_amount"))
    return avail_balance, pend_amount


def _aggregate_client_invoices(txs: list[dict[str, Any]]) -> tuple[float, list[dict[str, Any]]]:
    derived_pending = 0.0
    client_inv_buckets: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"count": 0, "gross": 0.0, "fees": 0.0, "hours": 0.0}
    )
    for tx in txs:
        status = str(tx.get("status") or "paid").strip().lower()
        if status in {"void", "canceled", "cancelled"}:
            continue
        t_type = str(tx.get("tx_type") or "").strip().lower()
        gross = float(tx.get("gross_amount") or 0.0)
        fee = float(tx.get("fee_amount") or 0.0)
        net = float(tx.get("net_amount") or 0.0)
        hrs = float(tx.get("hours") or 0.0)
        cname = str(tx.get("client_name") or "").strip()

        if status in {"pending", "escrow", "in_review", "open", "overdue"} and t_type not in {"fee", "connects", "withdrawal", "refund"}:
            derived_pending += max(0.0, gross if gross > 0 else net)
        if t_type == "fee":
            if cname:
                client_inv_buckets[cname]["fees"] += abs(fee or net)
        elif t_type not in {"connects", "withdrawal", "refund"}:
            amt = gross if gross > 0 else max(0.0, net)
            if amt > 0 or hrs > 0:
                cb = client_inv_buckets[cname or "Other Clients"]
                cb["count"] += 1
                cb["gross"] += amt
                cb["fees"] += max(0.0, abs(fee))
                cb["hours"] += max(0.0, hrs)

    client_invoices = [
        {
            "client": cname, "count": int(data["count"]),
            "gross": round(data["gross"], 2), "fees": round(data["fees"], 2),
            "net": round(max(0.0, data["gross"] - data["fees"]), 2), "hours": round(data["hours"], 2),
        }
        for cname, data in sorted(client_inv_buckets.items(), key=lambda kv: kv[1]["gross"], reverse=True)
        if data["gross"] > 0 or data["fees"] > 0
    ]
    return round(derived_pending, 2), client_invoices


def _format_invoice_ledger_rows(txs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sorted_txs = sorted(txs, key=lambda t: (str(t.get("tx_date") or ""), str(t.get("tx_id") or "")), reverse=True)
    return [
        {
            "date": str(t.get("tx_date") or ""),
            "client": str(t.get("client_name") or "").strip() or "Upwork",
            "type": _friendly_tx_type(str(t.get("tx_type") or "other")),
            "invoice_ref": str(t.get("invoice_ref") or ""),
            "description": str(t.get("description") or "").replace("\u2014", " - ").replace("\u2013", "-"),
            "hours": round(float(t.get("hours") or 0.0), 2),
            "gross": round(float(t.get("gross_amount") or 0.0), 2),
            "fee": round(float(t.get("fee_amount") or 0.0), 2),
            "net": round(float(t.get("net_amount") or 0.0), 2),
            "status": _friendly_tx_status(str(t.get("status") or "paid")),
        }
        for t in sorted_txs[:200]
    ]


def _build_invoices_transactions_section(
    txs: list[dict[str, Any]],
    snapshots: list[dict[str, Any]],
    monthly_series: list[dict[str, Any]],
    snap_metrics: dict[str, Any],
) -> dict[str, Any]:
    avail_balance, pend_amount = _resolve_snapshot_balances(snapshots, snap_metrics)
    totals = _compute_tx_totals(txs)
    total_gross = totals["total_billed"]
    total_fees = totals["upwork_fees_paid"]
    derived_pending, client_invoices = _aggregate_client_invoices(txs)

    monthly_finance = [
        {
            "month": m["month"], "label": m["label"],
            "gross": round(float(m.get("gross") or 0.0), 2),
            "fees": round(float(m.get("fees") or 0.0), 2),
            "net": round(float(m.get("earned") or 0.0), 2),
        }
        for m in monthly_series
        if float(m.get("gross") or 0.0) > 0 or float(m.get("fees") or 0.0) > 0 or float(m.get("earned") or 0.0) > 0
    ]
    return {
        "available_balance": round(max(0.0, avail_balance if avail_balance is not None else 0.0), 2),
        "pending_amount": round(max(0.0, pend_amount if pend_amount is not None else derived_pending), 2),
        "total_gross": round(total_gross, 2),
        "total_fees": round(total_fees, 2),
        "total_net": round(totals["net_take_home"], 2),
        "connects_cost_usd": round(totals["connects_cost_usd"], 2),
        "fee_rate_pct": round((total_fees / total_gross) * 100.0, 1) if total_gross > 0 else 0.0,
        "transaction_count": len(txs),
        "invoice_count": int(totals["invoice_count"]),
        "monthly_finance": monthly_finance,
        "client_invoices": client_invoices,
        "transactions": _format_invoice_ledger_rows(txs),
    }


def _detect_report_data_sources(
    profile: dict[str, Any] | None,
    snapshots: list[dict[str, Any]],
    txs: list[dict[str, Any]],
    peers_raw: list[dict[str, Any]],
) -> list[str]:
    source_labels: list[str] = []
    if profile or any(s["source"] == "mcp" for s in snapshots):
        source_labels.append("Upwork account")
    if any(s["source"] == "csv" for s in snapshots) or any(str(t["tx_id"]).startswith("csv_") for t in txs):
        source_labels.append("Uploaded history sheet")
    if any(str(t["tx_id"]).startswith("inv_") for t in txs) or any(s["source"] in {"pdf", "invoice"} for s in snapshots):
        source_labels.append("Invoice files")
    if any(s["source"] == "screenshot" for s in snapshots):
        source_labels.append("Stats screenshot")
    if peers_raw:
        source_labels.append("Peer research")
    return source_labels


def _resolve_overview_identity(
    profile: dict[str, Any] | None,
    audit: dict[str, Any] | None,
    snapshots: list[dict[str, Any]],
    monthly_series: list[dict[str, Any]],
    snap_metrics: dict[str, Any],
) -> tuple[str, str, str, float | None]:
    jss_val = profile.get("jss") if (profile and profile.get("jss") is not None) else snap_metrics.get("jss")
    jss_out = round(_to_float(jss_val, 0.0), 1) if jss_val is not None else None
    prof_inner = (profile.get("profile") if profile and isinstance(profile.get("profile"), dict) else {}) or {}
    freelancer_name = sanitize_untrusted_text(
        prof_inner.get("name") or prof_inner.get("full_name") or snap_metrics.get("freelancer_name") or "You", max_len=80,
    )
    profile_title = (profile.get("title") if profile else "") or (audit.get("current_title") if audit else "")
    period_label = (snapshots[0]["period_label"] if snapshots else "") or (
        f"{monthly_series[0]['label']} to {monthly_series[-1]['label']}" if len(monthly_series) >= 2 else "All recorded activity"
    )
    return freelancer_name, profile_title, period_label, jss_out


def build_report_payload(db_path: str | Path | None = None) -> dict[str, Any]:
    """Build the complete plain-English JSON-serializable payload consumed by up_dmc_app.py."""
    now_iso = utc_iso()
    profile = get_latest_profile_snapshot(db_path=db_path)
    proposals = list_proposals(limit=1000, db_path=db_path)
    txs = list_transactions(limit=5000, db_path=db_path)
    snapshots = list_analytics_snapshots(limit=50, db_path=db_path)
    peers_raw = list_competitors(only_fresh=False, db_path=db_path)
    audit = get_page_audit(db_path=db_path)

    has_real_data = bool(profile or proposals or txs or snapshots or peers_raw or audit)
    snap_metrics = _merge_snapshot_metrics(snapshots)
    source_labels = _detect_report_data_sources(profile, snapshots, txs, peers_raw)

    monthly_series, clients_breakdown, tx_totals = _build_clients_and_monthly(txs, proposals, snap_metrics)
    total_earned = tx_totals["total_net"] if tx_totals["total_net"] > 0 else _to_float(
        snap_metrics.get("total_earnings") or (profile.get("total_earnings") if profile else 0.0), 0.0
    )
    total_gross = tx_totals["total_gross"] if tx_totals["total_gross"] > 0 else total_earned
    total_hours = tx_totals["total_hours"] if tx_totals["total_hours"] > 0 else _to_float(snap_metrics.get("total_hours"), 0.0)
    listed_rate = float(profile.get("hourly_rate") or 0.0) if profile else _to_float(snap_metrics.get("hourly_rate"), 0.0)
    real_hourly = round(total_earned / total_hours, 2) if total_hours > 0 else listed_rate

    proposals_funnel, boost_comparison, opening_styles = _build_proposals_section(
        proposals, snap_metrics, total_earned, int(tx_totals["tx_connects_spent"]), tx_totals["tx_connects_cost"],
    )
    freelancer_name, profile_title, period_label, jss_val = _resolve_overview_identity(
        profile, audit, snapshots, monthly_series, snap_metrics,
    )
    c_spent = int(proposals_funnel["connects_spent"])

    overview = {
        "freelancer_name": freelancer_name, "profile_title": profile_title,
        "total_earned": round(total_earned, 2), "total_gross": round(total_gross, 2),
        "total_fees": round(tx_totals["total_fees"], 2), "total_hours": round(total_hours, 2),
        "real_hourly_pay": round(real_hourly, 2), "listed_hourly_rate": round(listed_rate, 2),
        "proposals_sent": int(proposals_funnel["sent"]), "proposals_opened": int(proposals_funnel["opened"]),
        "proposals_opened_pct": float(proposals_funnel["open_rate_pct"]),
        "proposals_replied": int(proposals_funnel["replied"]), "jobs_won": int(proposals_funnel["hired"]),
        "win_rate_pct": float(proposals_funnel["hire_rate_pct"]),
        "active_contracts": _to_int(snap_metrics.get("active_contracts"), 0),
        "closed_contracts": _to_int(snap_metrics.get("closed_contracts"), 0),
        "job_success_score": jss_val, "connects_spent": c_spent,
        "connects_cost_usd": float(proposals_funnel["connects_cost_usd"]),
        "money_earned_per_connect": round(total_earned / c_spent, 2) if c_spent > 0 else 0.0,
        "period_label": period_label,
    }

    competitors_data = _build_competitors_report_section(
        listed_rate=listed_rate, total_earned=total_earned, jss_val=jss_val, profile_title=profile_title, db_path=db_path,
    )
    page_checkup = _build_page_checkup_section(profile, audit, competitors_data)
    invoices_transactions = _build_invoices_transactions_section(txs, snapshots, monthly_series, snap_metrics)
    action_items = _build_action_items(
        has_real_data=has_real_data, overview=overview, proposals_funnel=proposals_funnel,
        clients_breakdown=clients_breakdown, competitors_data=competitors_data, page_checkup=page_checkup,
    )
    return {
        "generated_at": now_iso,
        "generated_label": _friendly_generated_label(now_iso),
        "has_real_data": has_real_data,
        "freelancer_name": freelancer_name,
        "niche": competitors_data["niche"],
        "data_sources": source_labels,
        "overview": overview,
        "monthly_series": monthly_series,
        "proposals_funnel": proposals_funnel,
        "boost_comparison": boost_comparison,
        "opening_styles": opening_styles,
        "clients_breakdown": clients_breakdown,
        "competitors_data": competitors_data,
        "page_checkup": page_checkup,
        "invoices_transactions": invoices_transactions,
        "action_items": action_items,
    }
