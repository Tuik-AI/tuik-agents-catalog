"""Upwork stats ingestion (Upwork account, CSV exports, Stats screenshots), job quality scoring, contact mining, page checkup, and live report payload builder."""
from __future__ import annotations

from collections import defaultdict
import csv
from datetime import datetime
import hashlib
import io
from pathlib import Path
import re
from typing import Any

from up_competitors import MAX_UPWORK_SKILLS, analyze_competitors
from up_http_utils import normalize_domain, sanitize_untrusted_text, strip_untrusted_tags
from up_store import (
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

_SCAM_PATTERNS = (
    re.compile(r"\b(?:telegram|whatsapp|signal)\s*(?:me|us|at|@|:|\+)", re.IGNORECASE),
    re.compile(r"\b(?:cash\s+a\s+check|buy\s+equipment\s+with\s+my\s+check|pay\s+a\s+small\s+fee\s+to\s+start)\b", re.IGNORECASE),
    re.compile(r"\b(?:free\s+sample\s+project|unpaid\s+test\s+task|work\s+for\s+exposure)\b", re.IGNORECASE),
    re.compile(r"\b(?:contact\s+me\s+outside\s+upwork|off\s+upwork\s+before\s+contract)\b", re.IGNORECASE),
)

_REVIEW_NAME_PATTERNS = (
    re.compile(r"(?i:working\s+with|worked\s+with|thanks(?:,|!)?|thank\s+you(?:,|!)?|great\s+client(?:,|!)?)\s+([A-Z][a-z]{1,20}(?:\s+[A-Z][a-z]{1,20})?)"),
    re.compile(r"(?i:\b(?:from|at))\s+([A-Z][A-Za-z0-9&.\-]{2,30}(?:\s+[A-Z][A-Za-z0-9&.\-]{1,25}){0,2})"),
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
    if re.match(r"^\d{4}-\d{2}-\d{2}", s):
        return s[:10]
    for fmt in (
        "%b %d, %Y",
        "%B %d, %Y",
        "%m/%d/%Y",
        "%m/%d/%y",
        "%d/%m/%Y",
        "%Y/%m/%d",
        "%d-%b-%Y",
    ):
        try:
            return datetime.strptime(s[:20], fmt).strftime("%Y-%m-%d")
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

def _extract_job_signals(job: dict[str, Any]) -> dict[str, Any]:
    raw_client = job.get("client")
    client: dict[str, Any] = raw_client if isinstance(raw_client, dict) else {}
    payment_verified = job.get("payment_verified")
    if payment_verified is None:
        payment_verified = client.get("paymentVerified") if "paymentVerified" in client else client.get("payment_verified")
    total_spend = _to_float(job.get("total_spend") if job.get("total_spend") is not None else client.get("totalSpent") or client.get("total_spend"), 0.0)
    hire_rate_raw = job.get("hire_rate") if job.get("hire_rate") is not None else client.get("hireRate") or client.get("hire_rate")
    hire_rate = _to_float(hire_rate_raw, -1.0) if hire_rate_raw not in (None, "") else None
    if hire_rate is not None and 0.0 < hire_rate <= 1.0:
        hire_rate = round(hire_rate * 100.0, 1)
    rating_raw = job.get("client_rating") if job.get("client_rating") is not None else client.get("rating") or client.get("totalFeedback")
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
    return {
        "title": sanitize_untrusted_text(job.get("title") or "Untitled Job", max_len=200),
        "desc": sanitize_untrusted_text(job.get("description") or job.get("snippet") or "", max_len=3000),
        "job_id": str(job.get("job_id") or job.get("id") or "").strip(),
        "client_name": sanitize_untrusted_text(job.get("client_name") or client.get("name") or "", max_len=120),
        "company_name": sanitize_untrusted_text(job.get("company_name") or client.get("companyName") or "", max_len=120),
        "payment_verified": payment_verified,
        "total_spend": total_spend,
        "hire_rate": hire_rate,
        "jobs_posted": _to_int(job.get("jobs_posted") if job.get("jobs_posted") is not None else client.get("jobsPosted") or client.get("totalPostedJobs"), 0),
        "client_rating": _to_float(rating_raw, -1.0) if rating_raw not in (None, "") else None,
        "avg_hourly_paid": _to_float(job.get("avg_hourly_paid") if job.get("avg_hourly_paid") is not None else client.get("avgHourlyRatePaid"), 0.0),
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

    if any(pat.search(f"{sig['title']} {sig['desc']}") for pat in _SCAM_PATTERNS):
        delta -= 35
        red_flags.append("Warning: asks to move off Upwork, do unpaid test work, or handle suspicious payments.")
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
        raw_text = (
            rev.get("comment") or rev.get("feedback") or rev.get("client_feedback") or rev.get("text") or ""
            if isinstance(rev, dict)
            else str(rev or "")
        )
        clean = sanitize_untrusted_text(raw_text, max_len=1200)
        if not clean:
            continue
        found_name = sanitize_untrusted_text(rev.get("client_name") or "", max_len=80) if isinstance(rev, dict) else ""
        found_comp = sanitize_untrusted_text(rev.get("company_name") or "", max_len=80) if isinstance(rev, dict) else ""
        m_name = _REVIEW_NAME_PATTERNS[0].search(clean)
        if m_name and not found_name and m_name.group(1).strip().lower() not in _NON_COMPANY_SLOTS:
            found_name = m_name.group(1).strip()
        m_comp = _REVIEW_NAME_PATTERNS[1].search(clean)
        if m_comp and not found_comp:
            cand_c = m_comp.group(1).strip(" .,")
            if _is_valid_company_slot(cand_c, found_name, num_users=2):
                found_comp = cand_c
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
        m_intro = re.search(
            r"(?:I'm|I am|this is)\s+([A-Z][a-z]{1,20}(?:\s+[A-Z][a-z]{1,20})?)\s+(?:from|at|with)\s+([A-Z][A-Za-z0-9&.\-]{2,30}(?:\s+[A-Z][A-Za-z0-9&.\-]{1,20})?)",
            body,
        )
        if m_intro:
            add_candidate({"name": m_intro.group(1).strip(), "company": m_intro.group(2).strip(" .,"), "source": "meeting_notes"})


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
    low = f"{raw_type} {desc}".lower()
    if "connect" in low:
        return "connects", "other"
    if "service fee" in low or "membership fee" in low or "fee" in raw_type.lower():
        return "fee", "other"
    if "withdraw" in low or "payout" in low:
        return "withdrawal", "other"
    if "refund" in low:
        return "refund", "other"
    if "consultation" in low or "catalog" in low:
        return "fixed", "consultation"
    if "hourly" in low or "timesheet" in low:
        return "hourly", "hourly"
    if "bonus" in low:
        return "bonus", "fixed"
    if "fixed" in low or "milestone" in low:
        return "fixed", "fixed"
    return "other", "other"


def _parse_csv_row(raw_row: dict[str, Any], idx: int) -> dict[str, Any] | None:
    row = {str(k or "").strip().lower(): str(v or "").strip() for k, v in raw_row.items()}
    tx_date = _parse_date_ymd(next((row[k] for k in ("date", "date worked", "dateworkedon", "tx_date") if row.get(k)), ""))
    if not tx_date:
        return None
    raw_type = row.get("type") or row.get("transaction type") or ("Hourly" if "hours" in row else "")
    desc = next((row[k] for k in ("description", "summary", "memo", "contract") if row.get(k)), "")
    client_raw = next((row[k] for k in ("team", "account name", "client", "client name", "company") if row.get(k)), "")
    client_name = sanitize_untrusted_text(client_raw, max_len=140)
    if not client_name and desc:
        m_cl = re.search(r"(?:for|from|with)\s+([A-Z][A-Za-z0-9 &.\-]{2,50})", desc)
        if m_cl:
            client_name = sanitize_untrusted_text(m_cl.group(1), max_len=100)
    amount = _to_float(next((row[k] for k in ("amount", "total charges", "charges", "net") if row.get(k)), ""), 0.0)
    hours = _to_float(next((row[k] for k in ("hours", "total hours", "totalhoursworked") if row.get(k)), ""), 0.0)
    tx_type, contract_type = _classify_csv_tx_type(raw_type, desc)
    gross, fee, net, connects_delta = 0.0, 0.0, 0.0, 0
    if tx_type == "fee":
        fee, net = abs(amount), -abs(amount)
    elif tx_type == "connects":
        fee, net = abs(amount), -abs(amount)
        m_conn = re.search(r"(\d+)\s+connects?", desc, re.IGNORECASE)
        connects_delta = -int(m_conn.group(1)) if m_conn else -max(1, int(round(abs(amount) / CONNECT_PRICE_USD)))
    elif tx_type in {"hourly", "fixed", "bonus"}:
        gross = net = max(0.0, amount)
    elif tx_type == "refund":
        net = -abs(amount)
    ref_id = row.get("ref id") or row.get("reference id") or row.get("id") or ""
    if not ref_id:
        ref_id = f"csv_{tx_date}_{hashlib.sha256(f'{tx_date}|{tx_type}|{client_name}|{amount}|{hours}|{idx}'.encode()).hexdigest()[:12]}"
    return {
        "tx_id": str(ref_id), "tx_date": tx_date, "tx_type": tx_type,
        "client_name": client_name, "contract_type": contract_type,
        "gross_amount": round(gross, 2), "fee_amount": round(fee, 2), "net_amount": round(net, 2),
        "connects_delta": connects_delta, "hours": round(hours, 2),
        "raw": {"type": raw_type, "description": sanitize_untrusted_text(desc, max_len=240)},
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


def _ingest_timesheets_and_contracts(
    timesheets: list[dict[str, Any]] | None,
    contracts: list[dict[str, Any]] | None,
    metrics: dict[str, Any] | None,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    tx_batch: list[dict[str, Any]] = []
    for idx, ts in enumerate(timesheets or []):
        if not isinstance(ts, dict):
            continue
        d_ymd = _parse_date_ymd(str(ts.get("dateWorkedOn") or ts.get("date") or ""))
        if not d_ymd:
            continue
        hrs = _to_float(ts.get("totalHoursWorked") or ts.get("hours"), 0.0)
        charges = _to_float(ts.get("totalCharges") or ts.get("amount"), 0.0)
        raw_co = ts.get("contract")
        contract_obj: dict[str, Any] = raw_co if isinstance(raw_co, dict) else {}
        client_name = sanitize_untrusted_text(ts.get("client_name") or contract_obj.get("title") or "Hourly Client", max_len=140)
        memo = sanitize_untrusted_text(ts.get("memo") or "", max_len=160)
        digest = hashlib.sha256(f"ts|{d_ymd}|{client_name}|{hrs}|{charges}|{memo}|{idx}".encode()).hexdigest()[:12]
        tx_batch.append({
            "tx_id": f"ts_{d_ymd}_{digest}", "tx_date": d_ymd, "tx_type": "hourly",
            "client_name": client_name, "contract_type": "hourly",
            "gross_amount": round(charges, 2), "fee_amount": 0.0, "net_amount": round(charges, 2),
            "connects_delta": 0, "hours": round(hrs, 2), "raw": {"memo": memo},
        })

    if isinstance(contracts, list):
        active_cnt = closed_cnt = 0
        for c in contracts:
            if not isinstance(c, dict):
                continue
            st = str(c.get("status") or "").upper()
            active_cnt += int(st == "ACTIVE")
            closed_cnt += int(st == "CLOSED")
            amt = _to_float(c.get("total_earned") or c.get("totalCharges") or c.get("amount"), 0.0)
            d_ymd = _parse_date_ymd(str(c.get("endDate") or c.get("createDate") or c.get("date") or ""))
            if amt > 0 and d_ymd:
                raw_org = c.get("clientOrganization")
                client_org: dict[str, Any] = raw_org if isinstance(raw_org, dict) else {}
                cname = sanitize_untrusted_text(c.get("client_name") or client_org.get("name") or c.get("title") or "Client", max_len=140)
                model = str(c.get("deliveryModel") or c.get("contract_type") or "").lower()
                ctype = "consultation" if "catalog" in model or "consult" in model else ("hourly" if "hour" in model else "fixed")
                cid = str(c.get("id") or c.get("contract_id") or "")
                tx_batch.append({
                    "tx_id": f"ct_{cid or d_ymd}_{hashlib.sha256(cname.encode('utf-8')).hexdigest()[:8]}",
                    "tx_date": d_ymd, "tx_type": "hourly" if ctype == "hourly" else "fixed",
                    "client_name": cname, "contract_type": ctype,
                    "gross_amount": round(amt, 2), "fee_amount": 0.0, "net_amount": round(amt, 2),
                    "connects_delta": 0, "hours": round(_to_float(c.get("hours"), 0.0), 2),
                    "raw": {"title": sanitize_untrusted_text(c.get("title") or "", max_len=140)},
                })
        metrics = dict(metrics or {})
        metrics.setdefault("active_contracts", active_cnt)
        metrics.setdefault("closed_contracts", closed_cnt)
    return tx_batch, metrics


def _read_safe_csv_file(csv_path: str) -> tuple[str, dict[str, Any] | None]:
    import tempfile

    p = Path(csv_path.strip()).expanduser().resolve()
    ws_root = WORKSPACE_DIR.resolve()
    if not p.is_file():
        return "", {"ok": False, "error": "Could not find that CSV file. Please upload or paste it again."}
    if p.name.startswith(".") or p.suffix.lower() not in {".csv", ".txt"}:
        return "", {"ok": False, "error": "Only .csv export files can be imported here."}
    allowed_roots = (ws_root, (ws_root.parent / "cache").resolve(), Path(tempfile.gettempdir()).resolve())
    if not any(p.is_relative_to(root) for root in allowed_roots):
        return "", {"ok": False, "error": "Please place or upload the CSV file inside your workspace before importing."}
    return p.read_text(encoding="utf-8", errors="replace"), None


def _ingest_profile_and_proposals(
    profile: dict[str, Any] | None,
    proposals: list[dict[str, Any]] | None,
    db_path: str | Path | None,
) -> tuple[int, int]:
    profile_saved = 0
    if isinstance(profile, dict) and profile:
        raw_personal = profile.get("personalData")
        personal: dict[str, Any] = raw_personal if isinstance(raw_personal, dict) else {}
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
        if not isinstance(p, dict):
            continue
        status = _normalize_proposal_status(str(p.get("status") or "sent"))
        upsert_proposal(
            {
                "proposal_id": p.get("proposal_id") or p.get("id") or p.get("uid") or "",
                "job_id": p.get("job_id") or p.get("jobId") or "",
                "job_title": p.get("job_title") or p.get("title") or "",
                "status": status,
                "viewed_by_client": bool(p.get("viewed_by_client") or p.get("viewed") or status in {"viewed", "replied", "offer", "hired"}),
                "boosted": bool(p.get("boosted") or p.get("isBoosted") or p.get("is_boosted")),
                "connects_bid": _to_int(p.get("connects_bid") or p.get("connects") or p.get("bid"), 0),
                "opening_style": str(p.get("opening_style") or ""),
                "created_at": str(p.get("created_at") or p.get("createdDateTime") or utc_iso()),
                "raw": p,
            },
            db_path=db_path,
        )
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
    metrics: dict[str, Any] | None = None,
    csv_path: str = "",
    csv_text: str = "",
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Ingest Upwork account snapshots, Transaction History / Timesheets CSVs, or screenshot-extracted stats into upwork.db."""
    clean_source = (source or "mcp").strip().lower()
    if clean_source not in {"mcp", "csv", "screenshot"}:
        clean_source = "mcp"

    prof_saved, prop_saved = _ingest_profile_and_proposals(profile, proposals, db_path)
    counts = {"profile_saved": prof_saved, "proposals_saved": prop_saved, "transactions_saved": 0, "snapshots_saved": 0}

    tx_batch, metrics = _ingest_timesheets_and_contracts(timesheets, contracts, metrics)
    raw_csv = csv_text
    if csv_path.strip() and not raw_csv.strip():
        raw_csv, err = _read_safe_csv_file(csv_path)
        if err is not None:
            return err
        clean_source = "csv"

    if raw_csv.strip():
        tx_batch.extend(_parse_upwork_csv_text(raw_csv))
        clean_source = "csv"

    if tx_batch:
        counts["transactions_saved"] = upsert_transactions(tx_batch, db_path=db_path)

    if isinstance(metrics, dict) and metrics:
        save_analytics_snapshot(period_label=period_label or "Recent activity", source=clean_source, metrics=metrics, db_path=db_path)
        counts["snapshots_saved"] = 1

    return {
        "ok": True,
        "source": clean_source,
        "period_label": period_label,
        **counts,
        "message": (
            f"Saved your Upwork stats ({counts['transactions_saved']} earnings/time entries, "
            f"{counts['proposals_saved']} proposals, {counts['snapshots_saved']} summary snapshot)."
        ),
    }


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


def _build_boost_and_opening_styles(
    proposals: list[dict[str, Any]], snap_metrics: dict[str, Any]
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    boost_rows: list[dict[str, Any]] = []
    for label, flag, pref in (("Boosted", True, "boosted"), ("Regular", False, "regular")):
        grp = [p for p in proposals if bool(p["boosted"]) is flag]
        g_sent = len(grp)
        g_open = sum(1 for p in grp if p["viewed_by_client"] or p["status"] in {"viewed", "replied", "offer", "hired"})
        g_rep = sum(1 for p in grp if p["status"] in {"replied", "offer", "hired"})
        g_hire = sum(1 for p in grp if p["status"] == "hired")
        g_conn = sum(int(p.get("connects_bid") or 0) for p in grp)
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
        s_cnt = len(items)
        o_cnt = sum(1 for p in items if p["viewed_by_client"] or p["status"] in {"viewed", "replied", "offer", "hired"})
        r_cnt = sum(1 for p in items if p["status"] in {"replied", "offer", "hired"})
        h_cnt = sum(1 for p in items if p["status"] == "hired")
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
    total_gross = total_fees = total_hours = tx_connects_cost = 0.0
    tx_connects_spent = 0

    for tx in txs:
        ym = str(tx.get("tx_date") or "")[:7]
        if len(ym) != 7:
            continue
        t_type = str(tx.get("tx_type") or "")
        gross, fee, net = float(tx.get("gross_amount") or 0.0), float(tx.get("fee_amount") or 0.0), float(tx.get("net_amount") or 0.0)
        hrs, cdelta = float(tx.get("hours") or 0.0), int(tx.get("connects_delta") or 0)
        if t_type == "connects":
            tx_connects_spent += abs(cdelta)
            tx_connects_cost += abs(fee or net)
            month_buckets[ym]["connects_spent"] += abs(cdelta)
        elif t_type == "fee":
            total_fees += abs(fee or net)
            month_buckets[ym]["fees"] += abs(fee or net)
        elif t_type != "withdrawal" and (gross > 0 or net > 0):
            amt = gross if gross > 0 else net
            earned_net = max(0.0, amt - fee)
            total_gross += amt
            total_fees += max(0.0, fee)
            total_hours += max(0.0, hrs)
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

    monthly_series = []
    for ym in sorted(month_buckets.keys()):
        b = month_buckets[ym]
        net_month = round(max(0.0, b["gross"] - b["fees"]) if b["gross"] > 0 else max(0.0, b["earned"]), 2)
        hrs = round(b["hours"], 2)
        monthly_series.append({
            "month": ym, "label": _month_label(ym), "earned": net_month,
            "gross": round(b["gross"], 2), "fees": round(b["fees"], 2), "hours": hrs,
            "hourly_pay": round(net_month / hrs, 2) if hrs > 0 else 0.0,
            "connects_spent": int(b["connects_spent"]),
            "proposals_sent": int(b["proposals_sent"]),
            "jobs_won": int(b["jobs_won"]),
        })

    clients_breakdown = _build_clients_breakdown_dict(client_buckets, contract_totals)
    totals = {
        "total_gross": round(total_gross, 2),
        "total_fees": round(total_fees, 2),
        "total_net": round(max(0.0, total_gross - total_fees), 2),
        "total_hours": round(total_hours, 2),
        "tx_connects_spent": float(tx_connects_spent),
        "tx_connects_cost": round(tx_connects_cost, 2),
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
            "rate_chart_rows": [], "peers": [], "must_have_skills": [], "missing_skills": [],
            "drop_candidates": [], "clients_love": [], "clients_complain": [],
        }
    rates, sgap, rev_ins = comp_analysis["rates"], comp_analysis["skills_gap"], comp_analysis["review_insights"]
    peers_list = list(comp_analysis["peers"])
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
        "rate_position_note": rates["position_note"], "rate_chart_rows": chart_rows, "peers": peers_list,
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

    source_labels: list[str] = []
    if profile or any(s["source"] == "mcp" for s in snapshots):
        source_labels.append("Upwork account")
    if any(s["source"] == "csv" for s in snapshots) or any(str(t["tx_id"]).startswith("csv_") for t in txs):
        source_labels.append("Uploaded history sheet")
    if any(s["source"] == "screenshot" for s in snapshots):
        source_labels.append("Stats screenshot")
    if peers_raw:
        source_labels.append("Peer research")

    monthly_series, clients_breakdown, tx_totals = _build_clients_and_monthly(txs, proposals, snap_metrics)
    total_earned = tx_totals["total_net"] if tx_totals["total_net"] > 0 else _to_float(
        snap_metrics.get("total_earnings") or (profile.get("total_earnings") if profile else 0.0), 0.0
    )
    total_gross = tx_totals["total_gross"] if tx_totals["total_gross"] > 0 else total_earned
    total_fees = tx_totals["total_fees"]
    total_hours = tx_totals["total_hours"] if tx_totals["total_hours"] > 0 else _to_float(snap_metrics.get("total_hours"), 0.0)
    listed_rate = float(profile.get("hourly_rate") or 0.0) if profile else _to_float(snap_metrics.get("hourly_rate"), 0.0)
    real_hourly = round(total_earned / total_hours, 2) if total_hours > 0 else listed_rate

    proposals_funnel, boost_comparison, opening_styles = _build_proposals_section(
        proposals, snap_metrics, total_earned, int(tx_totals["tx_connects_spent"]), tx_totals["tx_connects_cost"],
    )

    jss_val = profile.get("jss") if (profile and profile.get("jss") is not None) else snap_metrics.get("jss")
    if jss_val is not None:
        jss_val = round(_to_float(jss_val, 0.0), 1)
    prof_inner = (profile.get("profile") if profile and isinstance(profile.get("profile"), dict) else {}) or {}
    freelancer_name = sanitize_untrusted_text(
        prof_inner.get("name") or prof_inner.get("full_name") or snap_metrics.get("freelancer_name") or "You", max_len=80,
    )
    profile_title = (profile.get("title") if profile else "") or (audit.get("current_title") if audit else "")
    period_label = (snapshots[0]["period_label"] if snapshots else "") or (
        f"{monthly_series[0]['label']} to {monthly_series[-1]['label']}" if len(monthly_series) >= 2 else "All recorded activity"
    )
    c_spent = int(proposals_funnel["connects_spent"])

    overview = {
        "freelancer_name": freelancer_name, "profile_title": profile_title,
        "total_earned": round(total_earned, 2), "total_gross": round(total_gross, 2),
        "total_fees": round(total_fees, 2), "total_hours": round(total_hours, 2),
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
        "action_items": action_items,
    }
