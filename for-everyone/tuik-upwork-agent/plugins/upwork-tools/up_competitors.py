"""Competitor profile storage, rate comparison, 20-skill gap map, hook analysis, and client review mining."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import re
from typing import Any

from up_http_utils import sanitize_untrusted_text
from up_store import (
    COMPETITOR_CACHE_TTL_SEC,
    get_latest_profile_snapshot,
    list_competitors,
    upsert_competitor,
)

MAX_UPWORK_SKILLS = 20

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


def _normalize_peer_input(raw: dict[str, Any], niche: str) -> dict[str, Any]:
    """Accept raw Upwork find_freelancers / get_freelancer_work shapes or simplified dicts."""
    if not isinstance(raw, dict):
        return {}
    personal = raw.get("personalData") if isinstance(raw.get("personalData"), dict) else {}
    stats = raw.get("stats") if isinstance(raw.get("stats"), dict) else {}
    rate_obj = raw.get("hourlyRate") or raw.get("rate") or personal.get("hourlyRate")
    if isinstance(rate_obj, dict):
        rate_val = rate_obj.get("amount") or rate_obj.get("value") or 0.0
    else:
        rate_val = raw.get("hourly_rate") if raw.get("hourly_rate") is not None else rate_obj

    earn_obj = raw.get("totalEarnings") or raw.get("earnings") or stats.get("totalEarnings")
    if isinstance(earn_obj, dict):
        earn_val = earn_obj.get("amount") or earn_obj.get("value") or 0.0
    else:
        earn_val = raw.get("total_earnings") if raw.get("total_earnings") is not None else earn_obj

    skills_raw = raw.get("skills") or personal.get("skills") or []
    reviews_raw = (
        raw.get("reviews")
        or raw.get("workHistory")
        or raw.get("feedback")
        or raw.get("assignments")
        or []
    )
    portfolio_raw = raw.get("portfolio") or raw.get("portfolioItems") or []
    badges_raw = raw.get("badges") or raw.get("topRatedStatus") or []
    if isinstance(badges_raw, str):
        badges_raw = [badges_raw] if badges_raw.strip() else []

    return {
        "freelancer_id": (
            raw.get("freelancer_id")
            or raw.get("ciphertext")
            or raw.get("id")
            or raw.get("uid")
            or ""
        ),
        "niche": niche or raw.get("niche") or "General",
        "name": raw.get("name") or raw.get("shortName") or personal.get("name") or "Top Freelancer",
        "title": raw.get("title") or personal.get("title") or "",
        "overview": raw.get("overview") or raw.get("description") or personal.get("description") or "",
        "hourly_rate": rate_val or 0.0,
        "total_earnings": earn_val or 0.0,
        "jss": raw.get("jss") if raw.get("jss") is not None else (raw.get("jobSuccessScore") or stats.get("jobSuccessScore")),
        "badges": badges_raw,
        "skills": skills_raw,
        "boosted": bool(raw.get("boosted") or raw.get("isBoosted") or raw.get("availabilityBadge")),
        "portfolio": portfolio_raw if isinstance(portfolio_raw, list) else [],
        "reviews": reviews_raw if isinstance(reviews_raw, list) else [],
    }


def analyze_competitors(
    *,
    action: str = "analyze",
    niche: str = "",
    peers: list[dict[str, Any]] | None = None,
    your_rate: float | None = None,
    your_skills: list[str] | None = None,
    only_fresh: bool = True,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Store (optional) and analyze 5-12 peer freelancer profiles for rates, 20-skill gaps, hooks, and review themes."""
    act = (action or "analyze").strip().lower()
    clean_niche = sanitize_untrusted_text(niche, max_len=100)

    saved_count = 0
    if peers and act in {"save", "save_and_analyze", "analyze", "upsert"}:
        for raw_peer in peers[:15]:
            norm = _normalize_peer_input(raw_peer, clean_niche)
            if norm.get("name") or norm.get("title"):
                upsert_competitor(norm, niche=clean_niche or norm.get("niche") or "General", db_path=db_path)
                saved_count += 1

    stored_peers = list_competitors(
        niche=clean_niche,
        only_fresh=only_fresh,
        max_age_sec=COMPETITOR_CACHE_TTL_SEC,
        db_path=db_path,
    )
    if not stored_peers and clean_niche:
        stored_peers = list_competitors(niche="", only_fresh=only_fresh, db_path=db_path)

    if act == "list":
        return {
            "ok": True,
            "niche": clean_niche or (stored_peers[0]["niche"] if stored_peers else ""),
            "peer_count": len(stored_peers),
            "saved_count": saved_count,
            "peers": [
                {
                    "freelancer_id": p["freelancer_id"],
                    "name": p["name"],
                    "title": p["title"],
                    "hourly_rate": p["hourly_rate"],
                    "total_earnings": p["total_earnings"],
                    "jss": p["jss"],
                    "badges": p["badges"],
                    "skills_count": len(p["skills"]),
                }
                for p in stored_peers
            ],
        }

    if not stored_peers:
        return {
            "ok": True,
            "has_peers": False,
            "peer_count": 0,
            "niche": clean_niche,
            "message": "No saved peer profiles yet. Fetch 5 to 12 strong freelancers in your niche and pass them here to compare rates, skills, and client reviews.",
        }

    profile_snap = get_latest_profile_snapshot(db_path=db_path) or {}
    my_rate = float(your_rate) if your_rate is not None and your_rate > 0 else float(profile_snap.get("hourly_rate") or 0.0)
    my_skills_raw = list(your_skills) if your_skills is not None else list(profile_snap.get("skills") or [])
    my_skills_clean = [sanitize_untrusted_text(s, max_len=60) for s in my_skills_raw if str(s).strip()]
    my_skills_low = {s.lower(): s for s in my_skills_clean}

    # 1. Rate ranges (plain-English low / typical / top)
    rates = sorted(p["hourly_rate"] for p in stored_peers if p["hourly_rate"] > 0)
    rate_low = _quantile_simple(rates, 0.25) if rates else 0.0
    rate_typical = _quantile_simple(rates, 0.50) if rates else 0.0
    rate_top = _quantile_simple(rates, 0.85) if rates else 0.0

    if not rates:
        rate_note = "Hourly rates were not listed on the saved peer profiles."
    elif my_rate <= 0:
        rate_note = f"Peers in this field typically charge around ${rate_typical:.0f}/hr (low end ${rate_low:.0f}/hr, top end ${rate_top:.0f}/hr)."
    elif my_rate < rate_low:
        rate_note = (
            f"Your rate (${my_rate:.0f}/hr) is below the lower end of peers (${rate_low:.0f} to ${rate_top:.0f}/hr). "
            "You likely have room to raise your rate."
        )
    elif my_rate <= rate_top:
        rate_note = (
            f"Your rate (${my_rate:.0f}/hr) sits right in the normal peer range (${rate_low:.0f} to ${rate_top:.0f}/hr, typical ${rate_typical:.0f}/hr)."
        )
    else:
        rate_note = (
            f"Your rate (${my_rate:.0f}/hr) is above most peers (typical ${rate_typical:.0f}/hr, top end ${rate_top:.0f}/hr). "
            "Make sure your portfolio proof clearly backs up premium pricing."
        )

    # 2. 20-skill gap map
    skill_counts: Counter[str] = Counter()
    canonical_name: dict[str, str] = {}
    for p in stored_peers:
        seen_peer_skills: set[str] = set()
        for sk in p.get("skills") or []:
            k = sk.strip().lower()
            if k and k not in seen_peer_skills:
                seen_peer_skills.add(k)
                skill_counts[k] += 1
                canonical_name.setdefault(k, sk.strip())

    min_must_have = 2 if len(stored_peers) >= 3 else 1
    must_have_skills: list[dict[str, Any]] = []
    missing_skills: list[dict[str, Any]] = []
    for k, cnt in skill_counts.most_common(30):
        label = canonical_name[k]
        you_have = k in my_skills_low
        row = {"skill": label, "peer_count": cnt, "you_have": you_have}
        if cnt >= min_must_have and len(must_have_skills) < MAX_UPWORK_SKILLS:
            must_have_skills.append(row)
        if not you_have and len(missing_skills) < MAX_UPWORK_SKILLS:
            missing_skills.append(row)

    drop_candidates = [
        orig for low_k, orig in my_skills_low.items() if low_k not in skill_counts
    ][:MAX_UPWORK_SKILLS]

    suggested_20: list[str] = []
    for item in must_have_skills:
        if item["you_have"] and item["skill"] not in suggested_20:
            suggested_20.append(item["skill"])
    for item in missing_skills:
        if len(suggested_20) >= MAX_UPWORK_SKILLS:
            break
        if item["skill"] not in suggested_20:
            suggested_20.append(item["skill"])
    for sk in my_skills_clean:
        if len(suggested_20) >= MAX_UPWORK_SKILLS:
            break
        if sk.lower() not in {x.lower() for x in suggested_20}:
            suggested_20.append(sk)

    # 3. Opening hook breakdown
    hook_style_counts: Counter[str] = Counter()
    hook_samples: list[dict[str, Any]] = []
    for p in stored_peers[:12]:
        hook = " ".join(str(p.get("overview") or "").split())[:200]
        style = _classify_hook_style(hook)
        hook_style_counts[style] += 1
        if hook:
            hook_samples.append({
                "name": p["name"],
                "hourly_rate": p["hourly_rate"],
                "style": style,
                "opening_hook": hook,
            })

    hook_breakdown = [
        {"style": st, "count": cnt} for st, cnt in hook_style_counts.most_common()
    ]

    # 4. Client review mining
    clients_love, clients_complain, review_count = _mine_reviews(stored_peers)

    resolved_niche = clean_niche or (stored_peers[0].get("niche") if stored_peers else "Your Field")
    return {
        "ok": True,
        "has_peers": True,
        "niche": resolved_niche,
        "saved_count": saved_count,
        "peer_count": len(stored_peers),
        "reviews_analyzed": review_count,
        "rates": {
            "your_rate": my_rate,
            "low": rate_low,
            "typical": rate_typical,
            "top": rate_top,
            "position_note": rate_note,
        },
        "skills_gap": {
            "your_skill_count": len(my_skills_clean),
            "max_skills": MAX_UPWORK_SKILLS,
            "must_have": must_have_skills[:15],
            "missing": missing_skills[:15],
            "drop_candidates": drop_candidates,
            "suggested_20_skills": suggested_20[:MAX_UPWORK_SKILLS],
        },
        "opening_hooks": {
            "style_counts": hook_breakdown,
            "samples": hook_samples[:6],
        },
        "review_insights": {
            "clients_love": clients_love,
            "clients_complain": clients_complain,
        },
        "peers": [
            {
                "freelancer_id": p["freelancer_id"],
                "name": p["name"],
                "title": p["title"],
                "hourly_rate": p["hourly_rate"],
                "total_earnings": p["total_earnings"],
                "jss": p["jss"],
                "badges": p["badges"],
                "skills": p["skills"][:12],
                "opening_hook": " ".join(str(p.get("overview") or "").split())[:200],
            }
            for p in stored_peers[:12]
        ],
    }
