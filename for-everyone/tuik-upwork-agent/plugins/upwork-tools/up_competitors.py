"""Competitor profile storage, exact cohort filtering, rate comparison, 20-skill gap map, hook analysis, and client review mining."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import re
from typing import Any

from up_http_utils import sanitize_untrusted_text
from up_store import (
    COMPETITOR_CACHE_TTL_SEC,
    clear_competitors_for_niche,
    get_latest_profile_snapshot,
    list_competitors,
    upsert_competitor,
)

MAX_UPWORK_SKILLS = 20

_CANONICAL_BADGES: dict[str, str] = {
    "top rated plus": "Top Rated Plus",
    "top rated": "Top Rated",
    "rising talent": "Rising Talent",
    "expert vetted": "Expert-Vetted",
}

_COUNTRY_ALIASES: dict[str, str] = {
    "us": "united states",
    "usa": "united states",
    "u.s.": "united states",
    "u.s.a.": "united states",
    "uk": "united kingdom",
    "gb": "united kingdom",
    "great britain": "united kingdom",
    "uae": "united arab emirates",
}

_REGION_COUNTRIES: dict[str, frozenset[str]] = {
    "europe": frozenset({
        "albania", "armenia", "austria", "belgium", "bosnia and herzegovina",
        "bulgaria", "croatia", "cyprus", "czech republic", "czechia",
        "denmark", "estonia", "finland", "france", "georgia", "germany",
        "greece", "hungary", "iceland", "ireland", "italy", "latvia",
        "lithuania", "luxembourg", "malta", "moldova", "montenegro",
        "netherlands", "north macedonia", "norway", "poland", "portugal",
        "romania", "serbia", "slovakia", "slovenia", "spain", "sweden",
        "switzerland", "turkey", "ukraine", "united kingdom",
    }),
    "north america": frozenset({"united states", "canada", "mexico"}),
    "latin america": frozenset({
        "argentina", "bolivia", "brazil", "chile", "colombia", "costa rica",
        "dominican republic", "ecuador", "el salvador", "guatemala",
        "honduras", "mexico", "nicaragua", "panama", "paraguay", "peru",
        "uruguay", "venezuela",
    }),
    "south america": frozenset({
        "argentina", "bolivia", "brazil", "chile", "colombia", "ecuador",
        "paraguay", "peru", "uruguay", "venezuela",
    }),
    "asia": frozenset({
        "bangladesh", "china", "hong kong", "india", "indonesia", "israel",
        "japan", "kazakhstan", "malaysia", "nepal", "pakistan", "philippines",
        "singapore", "south korea", "sri lanka", "taiwan", "thailand",
        "united arab emirates", "vietnam",
    }),
}
_REGION_COUNTRIES["latam"] = _REGION_COUNTRIES["latin america"]
_REGION_COUNTRIES["apac"] = _REGION_COUNTRIES["asia"] | frozenset({"australia", "new zealand"})

_COMPACT_NUM_RE = re.compile(r"([0-9][0-9,]*(?:\.[0-9]+)?)\s*([kKmMbB])(?:\+|\b|$)")

_LOVE_THEMES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Fast, clear communication", ("communicat", "responsive", "quick to respond", "kept us updated", "clear update", "easy to reach")),
    ("Delivers on time and reliably", ("on time", "ahead of schedule", "deadline", "reliable", "dependable", "prompt", "fast turnaround")),
    ("High quality and attention to detail", ("high quality", "clean code", "attention to detail", "thorough", "polished", "top notch", "well structured")),
    ("Thinks ahead and solves problems independently", ("proactive", "self-starter", "problem solver", "suggested improvements", "minimal guidance", "took ownership", "independent")),
    ("Understands business goals, not just tasks", ("business", "roi", "conversion", "results", "understood our needs", "strategic", "practical")),
    ("Easy and pleasant to work with", ("pleasure to work with", "friendly", "patient", "collaborative", "professional", "great attitude")),
    ("Clear handoff and documentation", ("documentation", "documented", "walkthrough", "loom", "easy to maintain", "clean handoff")),
)

_COMPLAINT_THEMES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Slow replies or radio silence", ("slow to respond", "communication", "hard to reach", "disappeared", "unresponsive", "late reply", "ghosted")),
    ("Missed deadlines or took longer than quoted", ("late", "missed deadline", "delay", "behind schedule", "took longer", "slow delivery")),
    ("Needed extra revisions or missed requirements", ("revision", "missed requirements", "did not follow", "didn't follow", "rework", "bugs", "incomplete")),
    ("Scope or pricing confusion", ("scope", "over budget", "extra cost", "unexpected hours", "unclear estimate", "expensive")),
    ("Poor handoff or hard to maintain", ("no documentation", "hard to maintain", "messy", "handoff", "not explained")),
)


def _quantile_simple(sorted_vals: list[float], frac: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 2)
    pos = frac * (len(sorted_vals) - 1)
    lo = int(pos)
    hi = min(len(sorted_vals) - 1, lo + 1)
    weight = pos - lo
    return round(sorted_vals[lo] * (1.0 - weight) + sorted_vals[hi] * weight, 2)


def _badge_key(val: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[_\-]+", " ", (val or "").strip().lower())).strip()


def _canonicalize_badge(raw: Any) -> str:
    if isinstance(raw, dict):
        text = raw.get("label") or raw.get("prettyName") or raw.get("name") or ""
    else:
        text = str(raw or "")
    cleaned = sanitize_untrusted_text(text, max_len=80)
    if not cleaned:
        return ""
    return _CANONICAL_BADGES.get(_badge_key(cleaned), cleaned)


def _parse_money_val(val: Any) -> float | None:
    if val is None or val == "" or isinstance(val, bool):
        return None
    if isinstance(val, dict):
        for k in ("amount", "value", "rawValue"):
            if k in val and val.get(k) not in (None, ""):
                return _parse_money_val(val.get(k))
        return None
    if isinstance(val, (int, float)):
        num = float(val)
        return num if num == num else None
    s = str(val).strip()
    if not s:
        return None
    match = _COMPACT_NUM_RE.search(s)
    if match:
        base = float(match.group(1).replace(",", ""))
        unit = match.group(2).lower()
        mult = 1_000.0 if unit == "k" else (1_000_000.0 if unit == "m" else 1_000_000_000.0)
        sign = -1.0 if s.startswith("-") else 1.0
        return sign * base * mult
    cleaned = re.sub(r"[^0-9.\-]", "", s)
    if not cleaned or cleaned in {"-", ".", "-."}:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _parse_opt_int(val: Any) -> int | None:
    parsed = _parse_money_val(val)
    return int(round(parsed)) if parsed is not None else None


def _first_present(candidates: tuple[Any, ...]) -> Any:
    for item in candidates:
        if item is not None and item != "" and not isinstance(item, bool):
            return item
    return None


def _fmt_compact_usd(val: float) -> str:
    v = max(0.0, float(val))
    if v >= 1_000_000:
        scaled = v / 1_000_000.0
        return f"${int(scaled)}M" if scaled == int(scaled) else f"${scaled:.1f}M"
    if v >= 1_000:
        scaled = v / 1_000.0
        return f"${int(scaled)}k" if scaled == int(scaled) else f"${scaled:.1f}k"
    return f"${int(round(v)):,}"


def _fmt_rate_num(val: float) -> str:
    v = max(0.0, float(val))
    return f"${int(v)}" if v == int(v) else f"${v:.2f}"


def _normalize_active_filters(
    *,
    earnings_min: float | None = None,
    earnings_max: float | None = None,
    badges: list[str] | str | None = None,
    total_jobs_min: int | None = None,
    total_jobs_max: int | None = None,
    hours_billed_min: float | None = None,
    rate_min: float | None = None,
    rate_max: float | None = None,
    job_success_min: float | None = None,
    country: str = "",
    talent_type: str = "",
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(badges, str):
        raw_badges = [b.strip() for b in badges.split(",") if b.strip()]
    elif isinstance(badges, list):
        raw_badges = badges
    else:
        raw_badges = []
    clean_badges: list[str] = []
    for b in raw_badges:
        cb = _canonicalize_badge(b)
        if cb and _badge_key(cb) not in {_badge_key(x) for x in clean_badges}:
            clean_badges.append(cb)
    if clean_badges:
        out["badges"] = clean_badges

    emin = _parse_money_val(earnings_min)
    emax = _parse_money_val(earnings_max)
    if emin is not None and emin >= 0:
        out["earnings_min"] = round(emin, 2)
    if emax is not None and emax >= 0:
        out["earnings_max"] = round(emax, 2)

    jmin = _parse_opt_int(total_jobs_min)
    jmax = _parse_opt_int(total_jobs_max)
    if jmin is not None and jmin >= 0:
        out["total_jobs_min"] = jmin
    if jmax is not None and jmax >= 0:
        out["total_jobs_max"] = jmax

    hmin = _parse_money_val(hours_billed_min)
    if hmin is not None and hmin >= 0:
        out["hours_billed_min"] = round(hmin, 2)

    jss_min = _parse_money_val(job_success_min)
    if jss_min is not None and jss_min >= 0:
        out["job_success_min"] = round(min(100.0, jss_min), 1)

    rmin = _parse_money_val(rate_min)
    rmax = _parse_money_val(rate_max)
    if rmin is not None and rmin >= 0:
        out["rate_min"] = round(rmin, 2)
    if rmax is not None and rmax >= 0:
        out["rate_max"] = round(rmax, 2)

    clean_country = sanitize_untrusted_text(country or "", max_len=100)
    if clean_country:
        out["country"] = clean_country

    clean_tt = sanitize_untrusted_text(talent_type or "", max_len=40).lower()
    if clean_tt in {"freelancer", "solo", "individual"}:
        out["talent_type"] = "freelancer"
    elif clean_tt == "agency" or "agency" in clean_tt:
        out["talent_type"] = "agency"

    return out


def build_filter_pills(filters: dict[str, Any] | None) -> list[str]:
    """Build plain-English filter pills from a filter criteria dict."""
    if not isinstance(filters, dict) or not filters:
        return []

    norm = _normalize_active_filters(
        earnings_min=filters.get("earnings_min"),
        earnings_max=filters.get("earnings_max"),
        badges=filters.get("badges"),
        total_jobs_min=filters.get("total_jobs_min"),
        total_jobs_max=filters.get("total_jobs_max"),
        hours_billed_min=filters.get("hours_billed_min"),
        rate_min=filters.get("rate_min"),
        rate_max=filters.get("rate_max"),
        job_success_min=filters.get("job_success_min"),
        country=str(filters.get("country") or ""),
        talent_type=str(filters.get("talent_type") or ""),
    )
    pills: list[str] = []

    for b in norm.get("badges") or []:
        pills.append(b)

    emin, emax = norm.get("earnings_min"), norm.get("earnings_max")
    if emin is not None and emax is not None:
        pills.append(f"{_fmt_compact_usd(emin)}-{_fmt_compact_usd(emax)} earned")
    elif emin is not None:
        pills.append(f"{_fmt_compact_usd(emin)}+ earned")
    elif emax is not None:
        pills.append(f"Up to {_fmt_compact_usd(emax)} earned")

    jmin, jmax = norm.get("total_jobs_min"), norm.get("total_jobs_max")
    if jmin is not None and jmax is not None:
        pills.append(f"{jmin:,}-{jmax:,} jobs")
    elif jmin is not None:
        pills.append(f"{jmin:,}+ jobs")
    elif jmax is not None:
        pills.append(f"Up to {jmax:,} jobs")

    hmin = norm.get("hours_billed_min")
    if hmin is not None:
        h_lbl = f"{int(hmin):,}" if hmin == int(hmin) else f"{hmin:,.1f}"
        pills.append(f"{h_lbl}+ hours billed")

    jss_min = norm.get("job_success_min")
    if jss_min is not None:
        j_lbl = f"{int(jss_min)}" if jss_min == int(jss_min) else f"{jss_min:.1f}"
        pills.append(f"{j_lbl}%+ Job Success")

    rmin, rmax = norm.get("rate_min"), norm.get("rate_max")
    if rmin is not None and rmax is not None:
        pills.append(f"{_fmt_rate_num(rmin)}-{_fmt_rate_num(rmax)}/hr")
    elif rmin is not None:
        pills.append(f"{_fmt_rate_num(rmin)}+/hr")
    elif rmax is not None:
        pills.append(f"Up to {_fmt_rate_num(rmax)}/hr")

    if norm.get("country"):
        pills.append(str(norm["country"]))

    tt = norm.get("talent_type")
    if tt == "agency":
        pills.append("Agencies only")
    elif tt == "freelancer":
        pills.append("Solo freelancers")

    return pills


def format_filter_summary(filters: dict[str, Any] | None) -> str:
    """Format active comparison filters as a plain-English summary string."""
    pills = build_filter_pills(filters)
    return " · ".join(pills)


def _split_filter_summary(summary: str) -> list[str]:
    clean = sanitize_untrusted_text(summary or "", max_len=400)
    if not clean:
        return []
    return [p.strip() for p in clean.split(" · ") if p.strip()]


def _country_matches(peer_country: str, req_country: str) -> bool:
    req = (req_country or "").strip().lower()
    if not req:
        return True
    peer = (peer_country or "").strip().lower()
    if not peer:
        return False
    req_norm = _COUNTRY_ALIASES.get(req, req)
    peer_norm = _COUNTRY_ALIASES.get(peer, peer)
    if peer_norm == req_norm:
        return True
    region_set = _REGION_COUNTRIES.get(req_norm)
    if region_set and peer_norm in region_set:
        return True
    if len(req_norm) >= 4 and req_norm in peer_norm:
        return True
    return False


def _peer_matches_filters(peer: dict[str, Any], filters: dict[str, Any]) -> bool:
    if not filters:
        return True

    earnings = float(peer.get("total_earnings") or 0.0)
    if filters.get("earnings_min") is not None and earnings < float(filters["earnings_min"]):
        return False
    if filters.get("earnings_max") is not None and earnings > float(filters["earnings_max"]):
        return False

    req_badges = filters.get("badges") or []
    if req_badges:
        req_keys = {_badge_key(b) for b in req_badges if _badge_key(b)}
        peer_keys = {_badge_key(b) for b in (peer.get("badges") or []) if _badge_key(b)}
        if not (peer_keys & req_keys):
            return False

    jobs = int(peer.get("total_jobs") or 0)
    if filters.get("total_jobs_min") is not None and jobs < int(filters["total_jobs_min"]):
        return False
    if filters.get("total_jobs_max") is not None and jobs > int(filters["total_jobs_max"]):
        return False

    hours = float(peer.get("hours_billed") or 0.0)
    if filters.get("hours_billed_min") is not None and hours < float(filters["hours_billed_min"]):
        return False

    rate = float(peer.get("hourly_rate") or 0.0)
    if filters.get("rate_min") is not None and rate < float(filters["rate_min"]):
        return False
    if filters.get("rate_max") is not None and (rate <= 0 or rate > float(filters["rate_max"])):
        return False

    if filters.get("job_success_min") is not None:
        jss = peer.get("jss")
        if jss is None or float(jss) < float(filters["job_success_min"]):
            return False

    if filters.get("country") and not _country_matches(str(peer.get("country") or ""), str(filters["country"])):
        return False

    req_tt = str(filters.get("talent_type") or "").strip().lower()
    if req_tt:
        peer_tt_raw = str(peer.get("talent_type") or "freelancer").strip().lower()
        peer_tt = "agency" if "agency" in peer_tt_raw else "freelancer"
        if peer_tt != req_tt:
            return False

    return True


def _classify_hook_style(hook: str) -> str:
    h = (hook or "").strip()
    if not h:
        return "No opening text"
    low = h.lower()
    if re.search(r"(\$\d|\d+%|\d+x|\d+\+?\s*(?:clients|projects|companies|brands|users|hours))", low):
        return "Proof and numbers first"
    if re.search(r"\b(help|helping|build|turn|grow|fix|cut|save|launch|automate|scale)\b", low[:90]):
        return "Client outcome first"
    if "?" in h[:140]:
        return "Client question first"
    if re.search(r"\b(\d+\+?\s*years|senior|expert|specialist|certified|top rated)\b", low[:100]):
        return "Experience and credentials first"
    return "General introduction"


def _mine_reviews(peers: list[dict[str, Any]]) -> tuple[list[str], list[str], int]:
    love_counts: Counter[str] = Counter()
    complain_counts: Counter[str] = Counter()
    total_reviews = 0

    for peer in peers:
        reviews = peer.get("reviews") or []
        for rev in reviews:
            if isinstance(rev, dict):
                text = sanitize_untrusted_text(
                    rev.get("comment") or rev.get("feedback") or rev.get("text") or rev.get("review") or "",
                    max_len=600,
                )
                rating_raw = rev.get("rating") if rev.get("rating") is not None else rev.get("score")
                try:
                    rating = float(rating_raw) if rating_raw not in (None, "") else None
                except (TypeError, ValueError):
                    rating = None
            else:
                text = sanitize_untrusted_text(str(rev or ""), max_len=600)
                rating = None
            if not text:
                continue
            total_reviews += 1
            low = text.lower()
            is_negative = (rating is not None and rating < 4.5) or any(
                w in low for w in ("unfortunately", "however", "wish ", "could have been better", "issue", "problem", "disappoint", "late", "slow")
            )
            if not is_negative:
                for label, needles in _LOVE_THEMES:
                    if any(n in low for n in needles):
                        love_counts[label] += 1
            if is_negative or (rating is not None and rating <= 4.7):
                for label, needles in _COMPLAINT_THEMES:
                    if any(n in low for n in needles):
                        complain_counts[label] += 1
            else:
                # Even 5-star reviews sometimes contain "only minor note was..."
                for label, needles in _COMPLAINT_THEMES:
                    if any(n in low for n in needles) and any(c in low for c in ("only ", "minor ", "but ", "however", "wish ")):
                        complain_counts[label] += 1

    def _fmt_theme(label: str, cnt: int) -> str:
        noun = "review" if cnt == 1 else "reviews"
        return f"{label} (mentioned in {cnt} {noun})"

    clients_love = [_fmt_theme(label, cnt) for label, cnt in love_counts.most_common(5)]
    clients_complain = [_fmt_theme(label, cnt) for label, cnt in complain_counts.most_common(5)]

    if not clients_love and total_reviews > 0:
        clients_love = ["Clients value reliable delivery and clear project updates."]
    if not clients_complain and total_reviews > 0:
        clients_complain = ["No strong complaint pattern stood out across these saved reviews."]
    return clients_love, clients_complain, total_reviews


def _extract_amount(obj: Any, fallback: Any) -> float:
    parsed = _parse_money_val(obj)
    if parsed is not None:
        return parsed
    fb_parsed = _parse_money_val(fallback)
    return fb_parsed if fb_parsed is not None else 0.0


def _normalize_peer_input(raw: dict[str, Any], niche: str) -> dict[str, Any]:
    """Accept raw Upwork find_freelancers / get_freelancer_work shapes or simplified dicts."""
    if not isinstance(raw, dict):
        return {}
    raw_personal = raw.get("personalData")
    personal: dict[str, Any] = raw_personal if isinstance(raw_personal, dict) else {}
    raw_stats = raw.get("stats")
    stats: dict[str, Any] = raw_stats if isinstance(raw_stats, dict) else {}
    raw_location = raw.get("location")
    location: dict[str, Any] = raw_location if isinstance(raw_location, dict) else {}
    personal_loc_raw = personal.get("location")
    personal_loc: dict[str, Any] = personal_loc_raw if isinstance(personal_loc_raw, dict) else {}

    rate_val = _extract_amount(
        _first_present((raw.get("hourly_rate"), raw.get("hourlyRate"), raw.get("rate"), personal.get("hourlyRate"))),
        0.0,
    )
    earn_val = _extract_amount(
        _first_present((raw.get("total_earnings"), raw.get("totalEarnings"), raw.get("earnings"), stats.get("totalEarnings"))),
        0.0,
    )

    jobs_raw = _first_present((
        raw.get("total_jobs"),
        raw.get("totalJobs"),
        raw.get("jobsCompleted"),
        stats.get("totalJobs"),
        raw.get("completedJobs"),
        stats.get("total_jobs"),
        stats.get("jobsCompleted"),
        stats.get("completedJobs"),
        raw.get("jobs_completed"),
        raw.get("totalJobsWorked"),
        stats.get("totalJobsWorked"),
    ))
    work_history = raw.get("workHistory")
    if jobs_raw is not None:
        total_jobs = max(0, _parse_opt_int(jobs_raw) or 0)
    elif isinstance(work_history, list):
        total_jobs = len(work_history)
    else:
        total_jobs = 0

    hours_raw = _first_present((
        raw.get("hours_billed"),
        raw.get("totalHours"),
        raw.get("hoursBilled"),
        stats.get("totalHours"),
        stats.get("hours_billed"),
        stats.get("hoursBilled"),
        raw.get("total_hours"),
    ))
    hours_billed = max(0.0, _parse_money_val(hours_raw) or 0.0) if hours_raw is not None else 0.0

    country_raw = _first_present((
        raw.get("country"),
        location.get("country"),
        personal.get("country"),
        personal_loc.get("country"),
    ))
    country = sanitize_untrusted_text(country_raw or "", max_len=100)

    tt_raw = _first_present((
        raw.get("talent_type"),
        raw.get("talentType"),
        personal.get("talent_type"),
        personal.get("talentType"),
    ))
    if tt_raw is not None:
        talent_type = "agency" if "agency" in str(tt_raw).strip().lower() else "freelancer"
    elif raw.get("isAgency") is True or raw.get("is_agency") is True:
        talent_type = "agency"
    else:
        talent_type = "freelancer"

    reviews_raw = raw.get("reviews") or raw.get("workHistory") or raw.get("feedback") or raw.get("assignments") or []
    portfolio_raw = raw.get("portfolio") or raw.get("portfolioItems") or []

    badges_in = raw.get("badges") or raw.get("topRatedStatus") or stats.get("topRatedStatus") or []
    if isinstance(badges_in, str):
        badges_list: list[Any] = [badges_in] if badges_in.strip() else []
    elif isinstance(badges_in, list):
        badges_list = list(badges_in)
    else:
        badges_list = []

    flag_map = (
        (("top_rated_plus", "topRatedPlus"), "Top Rated Plus"),
        (("top_rated", "topRated"), "Top Rated"),
        (("rising_talent", "risingTalent"), "Rising Talent"),
        (("expert_vetted", "expertVetted"), "Expert-Vetted"),
    )
    for keys, label in flag_map:
        if any(raw.get(k) is True or stats.get(k) is True for k in keys):
            badges_list.append(label)

    clean_badges: list[str] = []
    seen_badge_keys: set[str] = set()
    for b in badges_list:
        cb = _canonicalize_badge(b)
        bk = _badge_key(cb)
        if cb and bk not in seen_badge_keys:
            seen_badge_keys.add(bk)
            clean_badges.append(cb)

    fid = next((raw[k] for k in ("freelancer_id", "ciphertext", "id", "uid") if raw.get(k)), "")
    jss_raw = _first_present((
        raw.get("jss"),
        raw.get("jobSuccessScore"),
        raw.get("job_success_score"),
        stats.get("jobSuccessScore"),
        stats.get("jss"),
    ))
    jss = _parse_money_val(jss_raw) if jss_raw is not None else None

    return {
        "freelancer_id": fid,
        "niche": niche or raw.get("niche") or "General",
        "name": raw.get("name") or raw.get("shortName") or personal.get("name") or "Top Freelancer",
        "title": raw.get("title") or personal.get("title") or "",
        "overview": raw.get("overview") or raw.get("description") or personal.get("description") or "",
        "hourly_rate": max(0.0, rate_val),
        "total_earnings": max(0.0, earn_val),
        "total_jobs": total_jobs,
        "hours_billed": round(hours_billed, 2),
        "country": country,
        "talent_type": talent_type,
        "filter_summary": sanitize_untrusted_text(raw.get("filter_summary") or "", max_len=400),
        "jss": round(jss, 1) if jss is not None else None,
        "badges": clean_badges,
        "skills": raw.get("skills") or personal.get("skills") or [],
        "boosted": bool(raw.get("boosted") or raw.get("isBoosted") or raw.get("availabilityBadge")),
        "portfolio": portfolio_raw if isinstance(portfolio_raw, list) else [],
        "reviews": reviews_raw if isinstance(reviews_raw, list) else [],
    }


def _compute_rate_summary(stored_peers: list[dict[str, Any]], my_rate: float) -> dict[str, Any]:
    rates = sorted(p["hourly_rate"] for p in stored_peers if p["hourly_rate"] > 0)
    rate_low = _quantile_simple(rates, 0.25) if rates else 0.0
    rate_typical = _quantile_simple(rates, 0.50) if rates else 0.0
    rate_top = _quantile_simple(rates, 0.85) if rates else 0.0
    if not rates:
        rate_note = "Hourly rates were not listed on the saved peer profiles."
    elif my_rate <= 0:
        rate_note = f"Peers in this field typically charge around ${rate_typical:.0f}/hr (low end ${rate_low:.0f}/hr, top end ${rate_top:.0f}/hr)."
    elif my_rate < rate_low:
        rate_note = f"Your rate (${my_rate:.0f}/hr) is below the lower end of peers (${rate_low:.0f} to ${rate_top:.0f}/hr). You likely have room to raise your rate."
    elif my_rate <= rate_top:
        rate_note = f"Your rate (${my_rate:.0f}/hr) sits right in the normal peer range (${rate_low:.0f} to ${rate_top:.0f}/hr, typical ${rate_typical:.0f}/hr)."
    else:
        rate_note = f"Your rate (${my_rate:.0f}/hr) is above most peers (typical ${rate_typical:.0f}/hr, top end ${rate_top:.0f}/hr). Make sure your portfolio proof clearly backs up premium pricing."
    return {"your_rate": my_rate, "low": rate_low, "typical": rate_typical, "top": rate_top, "position_note": rate_note}


def _compute_skills_gap(stored_peers: list[dict[str, Any]], my_skills_clean: list[str]) -> dict[str, Any]:
    my_skills_low = {s.lower(): s for s in my_skills_clean}
    skill_counts: Counter[str] = Counter()
    canonical_name: dict[str, str] = {}
    for p in stored_peers:
        seen: set[str] = set()
        for sk in p.get("skills") or []:
            k = sk.strip().lower()
            if k and k not in seen:
                seen.add(k)
                skill_counts[k] += 1
                canonical_name.setdefault(k, sk.strip())

    min_must_have = 2 if len(stored_peers) >= 3 else 1
    must_have_skills: list[dict[str, Any]] = []
    missing_skills: list[dict[str, Any]] = []
    for k, cnt in skill_counts.most_common(30):
        you_have = k in my_skills_low
        row = {"skill": canonical_name[k], "peer_count": cnt, "you_have": you_have}
        if cnt >= min_must_have and len(must_have_skills) < MAX_UPWORK_SKILLS:
            must_have_skills.append(row)
        if not you_have and len(missing_skills) < MAX_UPWORK_SKILLS:
            missing_skills.append(row)

    drop_candidates = [orig for low_k, orig in my_skills_low.items() if low_k not in skill_counts][:MAX_UPWORK_SKILLS]
    suggested_20: list[str] = []
    for skill_name in (
        [item["skill"] for item in must_have_skills if item["you_have"]]
        + [item["skill"] for item in missing_skills]
        + my_skills_clean
    ):
        if len(suggested_20) >= MAX_UPWORK_SKILLS:
            break
        if skill_name.lower() not in {x.lower() for x in suggested_20}:
            suggested_20.append(skill_name)
    return {
        "your_skill_count": len(my_skills_clean),
        "max_skills": MAX_UPWORK_SKILLS,
        "must_have": must_have_skills[:15],
        "missing": missing_skills[:15],
        "drop_candidates": drop_candidates,
        "suggested_20_skills": suggested_20[:MAX_UPWORK_SKILLS],
    }


def _resolve_stored_filter_summary(stored_peers: list[dict[str, Any]]) -> str:
    if not stored_peers:
        return ""
    latest = max(stored_peers, key=lambda p: float(p.get("fetched_at") or 0.0))
    latest_summary = sanitize_untrusted_text(latest.get("filter_summary") or "", max_len=400)
    if latest_summary:
        return latest_summary
    summaries = {
        sanitize_untrusted_text(p.get("filter_summary") or "", max_len=400)
        for p in stored_peers
        if str(p.get("filter_summary") or "").strip()
    }
    return next(iter(summaries)) if len(summaries) == 1 and len(stored_peers) == sum(
        1 for p in stored_peers if str(p.get("filter_summary") or "").strip()
    ) else ""


def analyze_competitors(
    *,
    action: str = "analyze",
    niche: str = "",
    peers: list[dict[str, Any]] | None = None,
    your_rate: float | None = None,
    your_skills: list[str] | None = None,
    only_fresh: bool = True,
    earnings_min: float | None = None,
    earnings_max: float | None = None,
    badges: list[str] | str | None = None,
    total_jobs_min: int | None = None,
    total_jobs_max: int | None = None,
    hours_billed_min: float | None = None,
    rate_min: float | None = None,
    rate_max: float | None = None,
    job_success_min: float | None = None,
    country: str = "",
    talent_type: str = "",
    replace_niche_cache: bool = False,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Store (optional), filter, and analyze peer freelancer profiles for rates, 20-skill gaps, hooks, and review themes."""
    act = (action or "analyze").strip().lower()
    clean_niche = sanitize_untrusted_text(niche, max_len=100)

    active_filters = _normalize_active_filters(
        earnings_min=earnings_min,
        earnings_max=earnings_max,
        badges=badges,
        total_jobs_min=total_jobs_min,
        total_jobs_max=total_jobs_max,
        hours_billed_min=hours_billed_min,
        rate_min=rate_min,
        rate_max=rate_max,
        job_success_min=job_success_min,
        country=country,
        talent_type=talent_type,
    )
    computed_pills = build_filter_pills(active_filters)
    computed_summary = format_filter_summary(active_filters)

    saved_count = 0
    ingested_excluded = 0
    inferred_niches: list[str] = []

    if peers and act in {"save", "save_and_analyze", "analyze", "upsert"}:
        normalized_batch: list[dict[str, Any]] = []
        for raw_peer in peers[:25]:
            norm = _normalize_peer_input(raw_peer, clean_niche)
            if norm.get("name") or norm.get("title"):
                normalized_batch.append(norm)
                peer_niche = sanitize_untrusted_text(clean_niche or norm.get("niche") or "General", max_len=100)
                if peer_niche and peer_niche.lower() not in {x.lower() for x in inferred_niches}:
                    inferred_niches.append(peer_niche)

        if replace_niche_cache and normalized_batch:
            niches_to_clear = [clean_niche] if clean_niche else (inferred_niches or ["General"])
            for target_niche in niches_to_clear:
                clear_competitors_for_niche(target_niche, db_path=db_path)

        for norm in normalized_batch:
            if active_filters and not _peer_matches_filters(norm, active_filters):
                ingested_excluded += 1
                continue
            norm["filter_summary"] = computed_summary
            upsert_competitor(norm, niche=clean_niche or norm.get("niche") or "General", db_path=db_path)
            saved_count += 1

    query_niche = clean_niche
    if not query_niche and replace_niche_cache and len(inferred_niches) == 1:
        query_niche = inferred_niches[0]

    stored_peers = list_competitors(
        niche=query_niche,
        only_fresh=only_fresh,
        max_age_sec=COMPETITOR_CACHE_TTL_SEC,
        db_path=db_path,
    )
    if not stored_peers and query_niche and not peers and not replace_niche_cache and not active_filters:
        stored_peers = list_competitors(niche="", only_fresh=only_fresh, db_path=db_path)

    cached_excluded = 0
    if active_filters and stored_peers:
        matched_peers = [p for p in stored_peers if _peer_matches_filters(p, active_filters)]
        cached_excluded = len(stored_peers) - len(matched_peers)
        stored_peers = matched_peers

    excluded_count = ingested_excluded + cached_excluded
    resolved_filter_summary = computed_summary if active_filters else _resolve_stored_filter_summary(stored_peers)
    resolved_filter_pills = computed_pills if active_filters else _split_filter_summary(resolved_filter_summary)

    if act == "list":
        return {
            "ok": True,
            "niche": query_niche or (stored_peers[0]["niche"] if stored_peers else ""),
            "peer_count": len(stored_peers),
            "saved_count": saved_count,
            "excluded_count": excluded_count,
            "active_filters": active_filters,
            "filter_summary": resolved_filter_summary,
            "filter_pills": resolved_filter_pills,
            "peers": [
                {
                    "freelancer_id": p["freelancer_id"],
                    "name": p["name"],
                    "title": p["title"],
                    "hourly_rate": p["hourly_rate"],
                    "total_earnings": p["total_earnings"],
                    "total_jobs": p["total_jobs"],
                    "hours_billed": p["hours_billed"],
                    "country": p["country"],
                    "talent_type": p["talent_type"],
                    "jss": p["jss"],
                    "badges": p["badges"],
                    "filter_summary": p.get("filter_summary") or "",
                    "skills_count": len(p["skills"]),
                }
                for p in stored_peers
            ],
        }

    if not stored_peers:
        if excluded_count > 0:
            msg = (
                f"None of the {excluded_count} checked freelancer profiles matched all of your active filters "
                f"({resolved_filter_summary or 'selected criteria'}). Try loosening one filter or pulling more profiles."
            )
        else:
            msg = "No saved peer profiles yet. Fetch 5 to 12 strong freelancers in your niche and pass them here to compare rates, skills, and client reviews."
        return {
            "ok": True,
            "has_peers": False,
            "peer_count": 0,
            "saved_count": saved_count,
            "excluded_count": excluded_count,
            "niche": query_niche,
            "active_filters": active_filters,
            "filter_summary": resolved_filter_summary,
            "filter_pills": resolved_filter_pills,
            "message": msg,
        }

    profile_snap = get_latest_profile_snapshot(db_path=db_path) or {}
    my_rate = float(your_rate) if your_rate is not None and your_rate > 0 else float(profile_snap.get("hourly_rate") or 0.0)
    my_skills_raw = list(your_skills) if your_skills is not None else list(profile_snap.get("skills") or [])
    my_skills_clean = [sanitize_untrusted_text(s, max_len=60) for s in my_skills_raw if str(s).strip()]

    hook_style_counts: Counter[str] = Counter()
    hook_samples: list[dict[str, Any]] = []
    for p in stored_peers[:12]:
        hook = " ".join(str(p.get("overview") or "").split())[:200]
        style = _classify_hook_style(hook)
        hook_style_counts[style] += 1
        if hook:
            hook_samples.append({"name": p["name"], "hourly_rate": p["hourly_rate"], "style": style, "opening_hook": hook})

    clients_love, clients_complain, review_count = _mine_reviews(stored_peers)
    resolved_niche = query_niche or (stored_peers[0].get("niche") if stored_peers else "Your Field")
    return {
        "ok": True,
        "has_peers": True,
        "niche": resolved_niche,
        "saved_count": saved_count,
        "excluded_count": excluded_count,
        "peer_count": len(stored_peers),
        "reviews_analyzed": review_count,
        "active_filters": active_filters,
        "filter_summary": resolved_filter_summary,
        "filter_pills": resolved_filter_pills,
        "rates": _compute_rate_summary(stored_peers, my_rate),
        "skills_gap": _compute_skills_gap(stored_peers, my_skills_clean),
        "opening_hooks": {
            "style_counts": [{"style": st, "count": cnt} for st, cnt in hook_style_counts.most_common()],
            "samples": hook_samples[:6],
        },
        "review_insights": {"clients_love": clients_love, "clients_complain": clients_complain},
        "peers": [
            {
                "freelancer_id": p["freelancer_id"],
                "name": p["name"],
                "title": p["title"],
                "hourly_rate": p["hourly_rate"],
                "total_earnings": p["total_earnings"],
                "total_jobs": p["total_jobs"],
                "hours_billed": p["hours_billed"],
                "country": p["country"],
                "talent_type": p["talent_type"],
                "jss": p["jss"],
                "badges": p["badges"],
                "filter_summary": p.get("filter_summary") or "",
                "skills": p["skills"][:12],
                "opening_hook": " ".join(str(p.get("overview") or "").split())[:200],
            }
            for p in stored_peers[:12]
        ],
    }
