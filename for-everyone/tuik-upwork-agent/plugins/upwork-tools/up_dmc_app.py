"""Interactive Upwork-themed HTML Analytics Report app built with Dash and DMC.

Serves a private, multi-tab freelancer analytics report strictly at ``/r/<token>``
with authentic Upwork Dark (default) and Light themes, native charts, print support,
and an automatic 2-hour idle shutdown watchdog when run as a local child server.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
from datetime import datetime, UTC
import hmac
import io
import json
import logging
import os
from pathlib import Path
import signal
import sys
import threading
import time
from typing import Any
from urllib.parse import parse_qs

logger = logging.getLogger(__name__)

import dash
from dash import Input, Output, State, dcc, html
import dash_mantine_components as dmc
from flask import abort, jsonify, make_response, request

_PLUGIN_DIR = str(Path(__file__).resolve().parent)
if _PLUGIN_DIR not in sys.path:
    sys.path.insert(0, _PLUGIN_DIR)

# Authentic Upwork 10-shade green scale anchored on Signature Green (#14A800).
UPWORK_GREEN_SCALE: list[str] = [
    "#E8F5E3",  # 0 soft tint
    "#CBEBC1",  # 1 light tint
    "#A2DC91",  # 2 pale green
    "#75CC5E",  # 3 mid bright
    "#4ADE80",  # 4 bright dark-mode accent
    "#22C55E",  # 5 vivid dark-mode green
    "#14A800",  # 6 Upwork Signature Green
    "#108A00",  # 7 Upwork hover green
    "#0B6600",  # 8 deep green
    "#001E00",  # 9 Upwork Forest Black
]

# Authentic Upwork dark surfaces (#0B0F0B background, #131913 cards, #232E23 borders).
UPWORK_DARK_SCALE: list[str] = [
    "#F4F8F4",  # 0 primary dark-mode text
    "#DCE6DC",  # 1 secondary text
    "#A6B8A6",  # 2 muted text
    "#6E826E",  # 3 subtle labels
    "#232E23",  # 4 card and divider borders
    "#1A241A",  # 5 subtle elevated surface
    "#131913",  # 6 dark card surface
    "#0B0F0B",  # 7 deep dark page background
    "#070A07",  # 8 deepest dark
    "#001E00",  # 9 Upwork Forest Black
]

DONUT_PALETTE: list[str] = [
    "#14A800",
    "#22C55E",
    "#4ADE80",
    "#0B6600",
    "#75CC5E",
    "#3B82F6",
    "#64748B",
    "#94A3B8",
]

VALID_TABS: tuple[str, ...] = ("overview", "proposals", "clients", "competitors", "page", "invoices")

TAB_ALIASES: dict[str, str] = {
    "overview": "overview",
    "summary": "overview",
    "home": "overview",
    "earnings": "overview",
    "proposals": "proposals",
    "connects": "proposals",
    "funnel": "proposals",
    "proposals_and_connects": "proposals",
    "clients": "clients",
    "income": "clients",
    "clients_and_income": "clients",
    "competitors": "competitors",
    "rates": "competitors",
    "peers": "competitors",
    "top_freelancers": "competitors",
    "market": "competitors",
    "page": "page",
    "profile": "page",
    "upwork_page": "page",
    "checkup": "page",
    "skills": "page",
    "invoices": "invoices",
    "transactions": "invoices",
    "invoices_and_transactions": "invoices",
    "invoices_transactions": "invoices",
    "billing": "invoices",
    "fees": "invoices",
    "finances": "invoices",
    "ledger": "invoices",
    "tax": "invoices",
    "taxes": "invoices",
    "payouts": "invoices",
}

TAB_LABELS: dict[str, str] = {
    "overview": "Overview",
    "proposals": "Proposals & Connects",
    "clients": "Clients & Income",
    "competitors": "Top Freelancers & Rates",
    "page": "Your Upwork Page",
    "invoices": "Invoices & Transactions",
}

_NOT_FOUND_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<meta name="robots" content="noindex, nofollow, noarchive" />
<title>Page Not Found</title>
<style>
  body {
    margin: 0;
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    background: #0B0F0B;
    color: #F4F8F4;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }
  .box {
    text-align: center;
    padding: 36px 28px;
    border-radius: 16px;
    background: #131913;
    border: 1px solid #232E23;
    max-width: 400px;
  }
  .code {
    font-size: 42px;
    font-weight: 800;
    color: #22C55E;
    margin: 0 0 8px 0;
  }
  h1 {
    font-size: 20px;
    margin: 0 0 10px 0;
  }
  p {
    font-size: 14px;
    color: #A6B8A6;
    margin: 0;
    line-height: 1.5;
  }
</style>
</head>
<body>
  <div class="box">
    <div class="code">404</div>
    <h1>Page not found</h1>
    <p>This report link is missing, expired, or no longer active. Request a fresh link from your Upwork Copilot.</p>
  </div>
</body>
</html>
"""

_INDEX_STRING = """<!DOCTYPE html>
<html lang="en" data-mantine-color-scheme="dark" data-upwork-scheme="dark">
<head>
  {%metas%}
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="robots" content="noindex, nofollow, noarchive" />
  <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='14' fill='%2314A800'/%3E%3Ctext x='50%25' y='54%25' dominant-baseline='middle' text-anchor='middle' fill='%23FFFFFF' font-family='Arial,sans-serif' font-weight='800' font-size='30'%3EUp%3C/text%3E%3C/svg%3E" />
  <title>{%title%}</title>
  {%css%}
  <style>
    :root,
    [data-mantine-color-scheme="dark"],
    [data-upwork-scheme="dark"] {
      --up-bg: #0B0F0B;
      --up-card: #131913;
      --up-card-soft: #182118;
      --up-border: #232E23;
      --up-text: #FFFFFF;
      --up-muted: #A6B8A6;
      --up-green: #14A800;
      --up-green-hover: #108A00;
      --up-green-accent: #22C55E;
      --up-green-bright: #4ADE80;
      --up-tint: rgba(20, 168, 0, 0.16);
      --up-header-bg: rgba(11, 15, 11, 0.94);
    }

    [data-mantine-color-scheme="light"],
    [data-upwork-scheme="light"] {
      --up-bg: #F4F8F4;
      --up-card: #FFFFFF;
      --up-card-soft: #F4F8F4;
      --up-border: #DCE6DC;
      --up-text: #001E00;
      --up-muted: #4A5D4A;
      --up-green: #14A800;
      --up-green-hover: #108A00;
      --up-green-accent: #14A800;
      --up-green-bright: #108A00;
      --up-tint: #E8F5E3;
      --up-header-bg: rgba(255, 255, 255, 0.95);
    }

    html, body {
      margin: 0;
      padding: 0;
      background-color: var(--up-bg) !important;
      color: var(--up-text);
      font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      -webkit-font-smoothing: antialiased;
    }

    .up-shell {
      background-color: var(--up-bg);
      min-height: 100vh;
    }

    .up-header {
      background-color: var(--up-header-bg) !important;
      border-bottom: 1px solid var(--up-border) !important;
      backdrop-filter: blur(10px);
    }

    .up-card {
      background-color: var(--up-card) !important;
      border: 1px solid var(--up-border) !important;
      transition: border-color 140ms ease, transform 140ms ease;
    }

    .up-card-kpi:hover {
      border-color: var(--up-green-accent) !important;
      transform: translateY(-1px);
    }

    .up-card-accent {
      border-top: 3px solid var(--up-green) !important;
    }

    .up-card-soft {
      background-color: var(--up-card-soft) !important;
      border: 1px solid var(--up-border) !important;
    }

    .up-search-preview {
      background-color: var(--up-card-soft) !important;
      border: 1px solid var(--up-green) !important;
    }

    .up-num {
      font-variant-numeric: tabular-nums;
      letter-spacing: -0.02em;
    }

    .up-muted {
      color: var(--up-muted) !important;
    }

    .up-brand-mark {
      width: 36px;
      height: 36px;
      border-radius: 10px;
      background: linear-gradient(135deg, #14A800 0%, #108A00 100%);
      color: #FFFFFF;
      font-weight: 800;
      font-size: 16px;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      letter-spacing: -0.04em;
      flex-shrink: 0;
      box-shadow: 0 2px 10px rgba(20, 168, 0, 0.28);
    }

    .up-tab-list {
      border-bottom: 1px solid var(--up-border);
      padding-bottom: 8px;
      overflow-x: auto;
      flex-wrap: nowrap;
    }

    .up-table-wrap {
      overflow-x: auto;
      width: 100%;
    }

    @media print {
      html, body, .up-shell {
        background: #FFFFFF !important;
        color: #001E00 !important;
      }
      .up-no-print {
        display: none !important;
      }
      .up-header {
        position: static !important;
        background: #FFFFFF !important;
        border-bottom: 2px solid #14A800 !important;
      }
      .up-card, .up-card-soft, .up-search-preview {
        background: #FFFFFF !important;
        color: #001E00 !important;
        border: 1px solid #DCE6DC !important;
        break-inside: avoid;
        page-break-inside: avoid;
      }
      .up-muted {
        color: #4A5D4A !important;
      }
    }
  </style>
</head>
<body>
  {%app_entry%}
  <footer>
    {%config%}
    {%scripts%}
    {%renderer%}
  </footer>
</body>
</html>
"""


def _configure_react_version() -> None:
    """Safely configure React 19 for Dash 4.x and DMC >= 3.0."""
    renderer = getattr(dash, "_dash_renderer", None)
    setter = getattr(renderer, "_set_react_version", None) if renderer is not None else None
    if callable(setter):
        try:
            setter("19.2.4")
        except Exception as exc:
            logger.debug("React version override skipped: %s", exc)


_configure_react_version()


def normalize_tab_name(tab: str | None) -> str:
    key = str(tab or "overview").strip().lower().replace(" ", "_").replace("-", "_")
    return TAB_ALIASES.get(key, "overview")


def _safe_float(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return default
    try:
        num = float(val)
        return num if num == num else default
    except (TypeError, ValueError):
        return default


def _safe_int(val: Any, default: int = 0) -> int:
    if val is None or isinstance(val, bool):
        return default
    try:
        return int(round(float(val)))
    except (TypeError, ValueError):
        return default


def _clean_text(val: Any, fallback: str = "") -> str:
    if val is None:
        return fallback
    text = str(val).strip()
    if not text:
        return fallback
    # Strip any em/en dashes defensively so UI stays strictly clean.
    text = text.replace("\u2014", " - ").replace("\u2013", "-")
    return text


def _fmt_money(amount: Any, decimals: int = 0) -> str:
    val = _safe_float(amount, 0.0)
    if abs(val) < 1e-9:
        val = 0.0
    sign = "-" if val < 0 else ""
    abs_val = abs(val)
    if decimals > 0:
        return f"{sign}${abs_val:,.{decimals}f}"
    return f"{sign}${abs_val:,.0f}"


def _fmt_compact_money(amount: Any) -> str:
    val = _safe_float(amount, 0.0)
    if abs(val) < 1e-9:
        val = 0.0
    sign = "-" if val < 0 else ""
    abs_val = abs(val)
    if abs_val >= 1_000_000:
        return f"{sign}${abs_val / 1_000_000:.1f}M"
    if abs_val >= 1_000:
        return f"{sign}${abs_val / 1_000:.1f}k"
    return f"{sign}${abs_val:,.0f}"


def _fmt_pct(val: Any) -> str:
    num = _safe_float(val, 0.0)
    if num == int(num):
        return f"{int(num)}%"
    return f"{num:.1f}%"


def _fmt_rate(val: Any) -> str:
    num = _safe_float(val, 0.0)
    if num <= 0:
        return "$0/hr"
    if num == int(num):
        return f"${int(num)}/hr"
    return f"${num:.2f}/hr"


def _friendly_timestamp(iso_str: str | None, label: str | None = None) -> str:
    if label and str(label).strip():
        return _clean_text(label)
    if iso_str:
        try:
            raw = str(iso_str).strip().replace("Z", "+00:00")
            dt = datetime.fromisoformat(raw)
            return dt.strftime("Updated %b %d, %Y at %I:%M %p UTC").replace(" 0", " ")
        except (ValueError, TypeError) as exc:
            logger.debug("Invalid timestamp %r: %s", iso_str, exc)
    now = datetime.now(UTC)
    return now.strftime("Updated %b %d, %Y at %I:%M %p UTC").replace(" 0", " ")


def _initials(name: str) -> str:
    parts = [p for p in _clean_text(name, "You").split() if p]
    if not parts:
        return "UP"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def default_empty_payload() -> dict[str, Any]:
    """Return a clean starter report payload when no Upwork data is saved yet."""
    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "generated_at": now_iso,
        "generated_label": _friendly_timestamp(now_iso),
        "has_real_data": False,
        "data_sources": [],
        "overview": {
            "freelancer_name": "Your Upwork Account",
            "profile_title": "",
            "total_earned": 0.0,
            "total_gross": 0.0,
            "total_fees": 0.0,
            "total_hours": 0.0,
            "real_hourly_pay": 0.0,
            "listed_hourly_rate": 0.0,
            "proposals_sent": 0,
            "proposals_opened": 0,
            "proposals_opened_pct": 0.0,
            "proposals_replied": 0,
            "jobs_won": 0,
            "win_rate_pct": 0.0,
            "active_contracts": 0,
            "closed_contracts": 0,
            "job_success_score": 0.0,
            "connects_spent": 0,
            "connects_cost_usd": 0.0,
            "money_earned_per_connect": 0.0,
            "period_label": "No earnings synced yet",
        },
        "monthly_series": [],
        "proposals_funnel": {
            "stages": [],
            "sent": 0,
            "opened": 0,
            "replied": 0,
            "hired": 0,
            "open_rate_pct": 0.0,
            "reply_rate_pct": 0.0,
            "hire_rate_pct": 0.0,
            "biggest_drop": "No proposals tracked yet",
            "drop_advice": (
                "Ask your Upwork Copilot to pull your recent proposals so you can see "
                "where clients stop reading and which openers win replies."
            ),
            "connects_spent": 0,
            "connects_cost_usd": 0.0,
            "earned_from_hires": 0.0,
            "connects_summary": "Once proposals and earnings are synced, you will see how much money each Connect brings back.",
        },
        "boost_comparison": {
            "rows": [],
            "verdict": "Track a mix of boosted and regular proposals to see whether boosting pays off for you.",
        },
        "opening_styles": [],
        "clients_breakdown": {
            "top_clients": [],
            "repeat_vs_new": {
                "repeat_clients": 0,
                "new_clients": 0,
                "repeat_income": 0.0,
                "new_income": 0.0,
                "repeat_share_pct": 0.0,
            },
            "contract_mix": [],
            "top_client_share_pct": 0.0,
            "concentration_warning": False,
            "concentration_note": "",
            "total_clients": 0,
        },
        "competitors_data": {
            "niche": "",
            "peer_count": 0,
            "your_rate": 0.0,
            "rate_low": 0.0,
            "rate_typical": 0.0,
            "rate_top": 0.0,
            "rate_position_note": "Ask your Upwork Copilot to look up 5 to 10 top freelancers in your field to benchmark your rate.",
            "filter_summary": "",
            "filter_pills": [],
            "rate_chart_rows": [],
            "peers": [],
            "must_have_skills": [],
            "missing_skills": [],
            "drop_candidates": [],
            "clients_love": [],
            "clients_complain": [],
        },
        "page_checkup": {
            "current_title": "",
            "suggested_title": "",
            "current_title_len": 0,
            "suggested_title_len": 0,
            "title_max_len": 70,
            "current_overview": "",
            "suggested_overview": "",
            "current_hook": "",
            "suggested_hook": "",
            "hook_max_len": 200,
            "current_skills": [],
            "missing_skills": [],
            "skills_count": 0,
            "skills_max": 20,
            "skills_fill_pct": 0.0,
            "portfolio_tips": [
                {
                    "item": "Keep your title clear and specific within 70 characters",
                    "done": False,
                    "category": "Profile Basics",
                },
                {
                    "item": "Make your first 200 characters speak directly to client results",
                    "done": False,
                    "category": "Search Hook",
                },
                {
                    "item": "Fill all 20 skill slots so clients find you in search",
                    "done": False,
                    "category": "Skills",
                },
                {
                    "item": "Add 3 strong portfolio case studies with real outcomes",
                    "done": False,
                    "category": "Portfolio",
                },
                {
                    "item": "Publish at least 1 clear fixed-price Project Catalog offer",
                    "done": False,
                    "category": "Project Catalog",
                },
                {
                    "item": "Record a friendly 45 to 60 second intro video",
                    "done": False,
                    "category": "Intro Video",
                },
            ],
            "updated_at": now_iso,
        },
        "invoices_transactions": {
            "available_balance": 0.0,
            "pending_amount": 0.0,
            "total_gross": 0.0,
            "total_fees": 0.0,
            "total_net": 0.0,
            "connects_cost_usd": 0.0,
            "fee_rate_pct": 0.0,
            "transaction_count": 0,
            "invoice_count": 0,
            "monthly_finance": [],
            "client_invoices": [],
            "transactions": [],
        },
        "action_items": [
            {
                "priority": "High Impact",
                "title": "Sync your Upwork profile and recent proposals",
                "detail": "Ask your Upwork Copilot to check your account so your earnings, win rate, and proposals fill in here automatically.",
                "tab": "overview",
            },
            {
                "priority": "Quick Win",
                "title": "Upload your Upwork Transaction History file",
                "detail": "Drop your Upwork earnings CSV or Stats screenshot in chat to unlock your real hourly pay and client breakdown.",
                "tab": "clients",
            },
            {
                "priority": "Good Next Step",
                "title": "Compare your rate with top freelancers in your field",
                "detail": "Let your Copilot study 5 to 10 top peers to uncover rate upside, missing skills, and what clients love most.",
                "tab": "competitors",
            },
        ],
    }


def _normalize_skill_entries(items: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    if not isinstance(items, list):
        return result
    for entry in items:
        if isinstance(entry, dict):
            name = _clean_text(entry.get("skill") or entry.get("name"))
            if name:
                result.append(
                    {
                        "skill": name,
                        "peer_count": _safe_int(entry.get("peer_count"), 0),
                        "you_have": bool(entry.get("you_have", False)),
                    }
                )
        elif isinstance(entry, str) and entry.strip():
            result.append({"skill": _clean_text(entry), "peer_count": 0, "you_have": False})
    return result


def _norm_overview(raw: dict[str, Any], out: dict[str, Any]) -> None:
    ov_in = raw.get("overview") if isinstance(raw.get("overview"), dict) else {}
    ov = out["overview"]
    ov["freelancer_name"] = _clean_text(ov_in.get("freelancer_name") or raw.get("freelancer_name"), "Your Upwork Account")
    ov["profile_title"] = _clean_text(ov_in.get("profile_title"), "")
    ov["total_earned"] = _safe_float(ov_in.get("total_earned", ov_in.get("total_earnings")), 0.0)
    ov["total_gross"] = _safe_float(ov_in.get("total_gross"), ov["total_earned"])
    ov["total_fees"] = _safe_float(ov_in.get("total_fees"), max(0.0, ov["total_gross"] - ov["total_earned"]))
    ov["total_hours"] = _safe_float(ov_in.get("total_hours"), 0.0)
    ov["real_hourly_pay"] = _safe_float(
        ov_in.get("real_hourly_pay", ov_in.get("effective_hourly_rate")),
        round(ov["total_earned"] / ov["total_hours"], 2) if ov["total_hours"] > 0 else 0.0,
    )
    ov["listed_hourly_rate"] = _safe_float(ov_in.get("listed_hourly_rate"), 0.0)
    for k in ("proposals_sent", "proposals_opened", "proposals_replied", "jobs_won", "active_contracts", "closed_contracts", "connects_spent"):
        ov[k] = _safe_int(ov_in.get(k), 0)
    ov["proposals_opened_pct"] = _safe_float(
        ov_in.get("proposals_opened_pct"),
        round((ov["proposals_opened"] / ov["proposals_sent"]) * 100.0, 1) if ov["proposals_sent"] > 0 else 0.0,
    )
    ov["win_rate_pct"] = _safe_float(
        ov_in.get("win_rate_pct"),
        round((ov["jobs_won"] / ov["proposals_sent"]) * 100.0, 1) if ov["proposals_sent"] > 0 else 0.0,
    )
    ov["job_success_score"] = _safe_float(ov_in.get("job_success_score"), 0.0)
    ov["connects_cost_usd"] = _safe_float(ov_in.get("connects_cost_usd"), round(ov["connects_spent"] * 0.15, 2))
    ov["money_earned_per_connect"] = _safe_float(
        ov_in.get("money_earned_per_connect"),
        round(ov["total_earned"] / ov["connects_spent"], 2) if ov["connects_spent"] > 0 else 0.0,
    )
    ov["period_label"] = _clean_text(
        ov_in.get("period_label"),
        "All tracked activity" if out["has_real_data"] else "No earnings synced yet",
    )


def _norm_monthly_series(raw: dict[str, Any]) -> list[dict[str, Any]]:
    ms_in = raw.get("monthly_series") if isinstance(raw.get("monthly_series"), list) else []
    rows: list[dict[str, Any]] = []
    for item in ms_in:
        if not isinstance(item, dict):
            continue
        label = _clean_text(item.get("label") or item.get("month"))
        if not label:
            continue
        rows.append({
            "month": _clean_text(item.get("month"), label),
            "label": label,
            "earned": round(_safe_float(item.get("earned"), 0.0), 2),
            "gross": round(_safe_float(item.get("gross"), item.get("earned", 0.0)), 2),
            "fees": round(_safe_float(item.get("fees"), 0.0), 2),
            "hours": round(_safe_float(item.get("hours"), 0.0), 1),
            "hourly_pay": round(_safe_float(item.get("hourly_pay"), 0.0), 2),
            "connects_spent": _safe_int(item.get("connects_spent"), 0),
            "proposals_sent": _safe_int(item.get("proposals_sent"), 0),
            "jobs_won": _safe_int(item.get("jobs_won"), 0),
        })
    return rows


def _norm_proposals_funnel(raw: dict[str, Any], out: dict[str, Any]) -> None:
    ov = out["overview"]
    pf_in = raw.get("proposals_funnel") if isinstance(raw.get("proposals_funnel"), dict) else {}
    pf = out["proposals_funnel"]
    pf["sent"] = _safe_int(pf_in.get("sent"), ov["proposals_sent"])
    pf["opened"] = _safe_int(pf_in.get("opened"), ov["proposals_opened"])
    pf["replied"] = _safe_int(pf_in.get("replied"), ov["proposals_replied"])
    pf["hired"] = _safe_int(pf_in.get("hired"), ov["jobs_won"])
    pf["open_rate_pct"] = _safe_float(pf_in.get("open_rate_pct"), round((pf["opened"] / pf["sent"]) * 100.0, 1) if pf["sent"] > 0 else 0.0)
    pf["reply_rate_pct"] = _safe_float(pf_in.get("reply_rate_pct"), round((pf["replied"] / pf["opened"]) * 100.0, 1) if pf["opened"] > 0 else 0.0)
    pf["hire_rate_pct"] = _safe_float(pf_in.get("hire_rate_pct"), round((pf["hired"] / pf["sent"]) * 100.0, 1) if pf["sent"] > 0 else 0.0)
    stages_in = pf_in.get("stages")
    if isinstance(stages_in, list) and stages_in:
        pf["stages"] = [
            {"stage": _clean_text(s.get("stage"), "Step"), "count": _safe_int(s.get("count"), 0), "pct": _safe_float(s.get("pct"), 0.0)}
            for s in stages_in if isinstance(s, dict)
        ]
    elif pf["sent"] > 0:
        sent = max(1, pf["sent"])
        pf["stages"] = [
            {"stage": "Sent", "count": pf["sent"], "pct": 100.0},
            {"stage": "Opened", "count": pf["opened"], "pct": round(pf["opened"] * 100.0 / sent, 1)},
            {"stage": "Replied", "count": pf["replied"], "pct": round(pf["replied"] * 100.0 / sent, 1)},
            {"stage": "Hired", "count": pf["hired"], "pct": round(pf["hired"] * 100.0 / sent, 1)},
        ]
    else:
        pf["stages"] = []

    if pf_in.get("biggest_drop") or pf_in.get("leak_title"):
        pf["biggest_drop"] = _clean_text(pf_in.get("biggest_drop") or pf_in.get("leak_title"))
    elif pf["sent"] > 0:
        if pf["open_rate_pct"] < 30.0:
            pf["biggest_drop"] = "Clients are scrolling past your first two lines"
        elif pf["reply_rate_pct"] < 35.0:
            pf["biggest_drop"] = "Clients open your proposal, then stop before replying"
        elif pf["replied"] > 0 and (pf["hired"] / max(1, pf["replied"])) < 0.35:
            pf["biggest_drop"] = "Clients reply, but fewer turn into hired contracts"
        else:
            pf["biggest_drop"] = "Your proposal funnel looks healthy across every step"

    if pf_in.get("drop_advice") or pf_in.get("leak_advice"):
        pf["drop_advice"] = _clean_text(pf_in.get("drop_advice") or pf_in.get("leak_advice"))
    elif pf["sent"] > 0:
        if pf["open_rate_pct"] < 30.0:
            pf["drop_advice"] = "Lead with a specific observation about the client's project in your first 200 characters and apply early to fresh job posts."
        elif pf["reply_rate_pct"] < 35.0:
            pf["drop_advice"] = "Show one quick, relevant past result and end with a simple low-pressure question that is easy for the client to answer."
        else:
            pf["drop_advice"] = "Keep using your winning message structure and focus on clients with strong hiring history."

    pf["connects_spent"] = _safe_int(pf_in.get("connects_spent"), ov["connects_spent"])
    pf["connects_cost_usd"] = _safe_float(pf_in.get("connects_cost_usd"), ov["connects_cost_usd"] if ov["connects_cost_usd"] else round(pf["connects_spent"] * 0.15, 2))
    pf["earned_from_hires"] = _safe_float(pf_in.get("earned_from_hires", pf_in.get("money_earned")), ov["total_earned"])
    if pf_in.get("connects_summary"):
        pf["connects_summary"] = _clean_text(pf_in.get("connects_summary"))
    elif pf["connects_spent"] > 0 and pf["earned_from_hires"] > 0:
        per_connect = pf["earned_from_hires"] / pf["connects_spent"]
        pf["connects_summary"] = (
            f"You earned {_fmt_money(per_connect, 2)} for every Connect spent "
            f"({_fmt_money(pf['earned_from_hires'])} earned from {pf['connects_spent']} Connects)."
        )


def _norm_boost_and_styles(raw: dict[str, Any], base: dict[str, Any], out: dict[str, Any]) -> None:
    bc_in = raw.get("boost_comparison")
    bc_verdict = base["boost_comparison"]["verdict"]
    if isinstance(bc_in, dict):
        bc_rows_raw = bc_in.get("rows") if isinstance(bc_in.get("rows"), list) else []
        if bc_in.get("verdict"):
            bc_verdict = _clean_text(bc_in.get("verdict"))
    else:
        bc_rows_raw = bc_in if isinstance(bc_in, list) else []
    bc_rows: list[dict[str, Any]] = []
    for row in bc_rows_raw:
        if not isinstance(row, dict):
            continue
        sent, opened, replied, hired = (
            _safe_int(row.get("sent"), 0), _safe_int(row.get("opened"), 0),
            _safe_int(row.get("replied"), 0), _safe_int(row.get("hired"), 0),
        )
        bc_rows.append({
            "group": _clean_text(row.get("group"), "Proposals"),
            "sent": sent, "opened": opened, "replied": replied, "hired": hired,
            "open_rate_pct": _safe_float(row.get("open_rate_pct"), round(opened * 100.0 / sent, 1) if sent > 0 else 0.0),
            "reply_rate_pct": _safe_float(row.get("reply_rate_pct"), round(replied * 100.0 / sent, 1) if sent > 0 else 0.0),
            "hire_rate_pct": _safe_float(row.get("hire_rate_pct"), round(hired * 100.0 / sent, 1) if sent > 0 else 0.0),
            "connects_used": _safe_int(row.get("connects_used", row.get("connects_spent")), 0),
        })
    out["boost_comparison"] = {"rows": bc_rows, "verdict": bc_verdict}

    os_in = raw.get("opening_styles") if isinstance(raw.get("opening_styles"), list) else []
    styles_rows: list[dict[str, Any]] = []
    for item in os_in:
        if not isinstance(item, dict):
            continue
        label = _clean_text(item.get("style_label") or item.get("style") or item.get("style_key"))
        if not label:
            continue
        sent, opened, replied, hired = (
            _safe_int(item.get("sent"), 0), _safe_int(item.get("opened"), 0),
            _safe_int(item.get("replied"), 0), _safe_int(item.get("hired"), 0),
        )
        styles_rows.append({
            "style_key": _clean_text(item.get("style_key"), label.lower().replace(" ", "_")),
            "style_label": label, "sent": sent, "opened": opened, "replied": replied, "hired": hired,
            "open_rate_pct": _safe_float(item.get("open_rate_pct"), round(opened * 100.0 / sent, 1) if sent > 0 else 0.0),
            "reply_rate_pct": _safe_float(item.get("reply_rate_pct"), round(replied * 100.0 / sent, 1) if sent > 0 else 0.0),
            "hire_rate_pct": _safe_float(item.get("hire_rate_pct"), round(hired * 100.0 / sent, 1) if sent > 0 else 0.0),
        })
    styles_rows.sort(key=lambda r: (r["reply_rate_pct"], r["open_rate_pct"], r["sent"]), reverse=True)
    out["opening_styles"] = styles_rows


def _norm_clients_breakdown(raw: dict[str, Any], out: dict[str, Any]) -> None:
    cb_in = raw.get("clients_breakdown") if isinstance(raw.get("clients_breakdown"), dict) else {}
    cb = out["clients_breakdown"]
    top_clients_raw = cb_in.get("top_clients") if isinstance(cb_in.get("top_clients"), list) else []
    total_client_earned = sum(_safe_float(c.get("earned"), 0.0) for c in top_clients_raw if isinstance(c, dict))
    top_clients: list[dict[str, Any]] = []
    for idx, c in enumerate(top_clients_raw):
        if not isinstance(c, dict):
            continue
        earned = _safe_float(c.get("earned"), 0.0)
        share = _safe_float(c.get("share_pct"), round(earned * 100.0 / total_client_earned, 1) if total_client_earned > 0 else 0.0)
        top_clients.append({
            "name": _clean_text(c.get("name"), f"Client {idx + 1}"),
            "earned": round(earned, 2), "share_pct": round(share, 1),
            "hours": round(_safe_float(c.get("hours"), 0.0), 1),
            "hourly_pay": round(_safe_float(c.get("hourly_pay"), 0.0), 2),
            "contract_type": _clean_text(c.get("contract_type"), "Mixed"),
            "is_repeat": bool(c.get("is_repeat", c.get("repeat", False))),
            "transactions": _safe_int(c.get("transactions", c.get("contracts")), 1),
            "color": _clean_text(c.get("color")) or DONUT_PALETTE[idx % len(DONUT_PALETTE)],
        })
    cb["top_clients"] = top_clients
    cb["total_clients"] = _safe_int(cb_in.get("total_clients"), len(top_clients))

    rvn_in = cb_in.get("repeat_vs_new") if isinstance(cb_in.get("repeat_vs_new"), dict) else {}
    repeat_income = _safe_float(rvn_in.get("repeat_income"), sum(c["earned"] for c in top_clients if c["is_repeat"]))
    new_income = _safe_float(rvn_in.get("new_income"), sum(c["earned"] for c in top_clients if not c["is_repeat"]))
    total_rvn_income = repeat_income + new_income
    cb["repeat_vs_new"] = {
        "repeat_clients": _safe_int(rvn_in.get("repeat_clients"), sum(1 for c in top_clients if c["is_repeat"])),
        "new_clients": _safe_int(rvn_in.get("new_clients"), sum(1 for c in top_clients if not c["is_repeat"])),
        "repeat_income": round(repeat_income, 2),
        "new_income": round(new_income, 2),
        "repeat_share_pct": round(
            _safe_float(rvn_in.get("repeat_share_pct", cb_in.get("repeat_pct")), round(repeat_income * 100.0 / total_rvn_income, 1) if total_rvn_income > 0 else 0.0),
            1,
        ),
    }

    cm_in = cb_in.get("contract_mix") if isinstance(cb_in.get("contract_mix"), list) else []
    contract_mix = [
        {"type": _clean_text(item.get("type"), "Contract"), "earned": round(_safe_float(item.get("earned"), 0.0), 2), "share_pct": round(_safe_float(item.get("share_pct"), 0.0), 1), "count": _safe_int(item.get("count"), 0)}
        for item in cm_in if isinstance(item, dict)
    ]
    if not contract_mix and (cb_in.get("hourly_earned") or cb_in.get("fixed_earned")):
        h_e, f_e = _safe_float(cb_in.get("hourly_earned"), 0.0), _safe_float(cb_in.get("fixed_earned"), 0.0)
        tot = max(1.0, h_e + f_e)
        contract_mix = [
            {"type": "Hourly", "earned": h_e, "share_pct": round(h_e * 100.0 / tot, 1), "count": 0},
            {"type": "Fixed-Price", "earned": f_e, "share_pct": round(f_e * 100.0 / tot, 1), "count": 0},
        ]
    cb["contract_mix"] = contract_mix
    top_share = _safe_float(cb_in.get("top_client_share_pct"), top_clients[0]["share_pct"] if top_clients else 0.0)
    cb["top_client_share_pct"] = round(top_share, 1)
    cb["concentration_warning"] = bool(cb_in.get("concentration_warning", top_share > 50.0))
    top_name = _clean_text(cb_in.get("top_client_name"), top_clients[0]["name"] if top_clients else "your biggest client")
    cb["concentration_note"] = _clean_text(
        cb_in.get("concentration_note"),
        f"{top_name} makes up {_fmt_pct(top_share)} of your tracked income. Adding 1 or 2 more steady clients helps protect your monthly earnings if one project pauses."
        if cb["concentration_warning"] else "",
    )


def _norm_competitors_data(raw: dict[str, Any], base: dict[str, Any], out: dict[str, Any]) -> None:
    ov = out["overview"]
    cd_in = raw.get("competitors_data") if isinstance(raw.get("competitors_data"), dict) else {}
    cd = out["competitors_data"]
    cd["niche"] = _clean_text(cd_in.get("niche") or raw.get("niche"), "")
    cd["your_rate"] = _safe_float(cd_in.get("your_rate"), ov["listed_hourly_rate"])
    cd["rate_low"] = _safe_float(cd_in.get("rate_low", cd_in.get("niche_low_rate")), 0.0)
    cd["rate_typical"] = _safe_float(cd_in.get("rate_typical", cd_in.get("niche_typical_rate")), 0.0)
    cd["rate_top"] = _safe_float(cd_in.get("rate_top", cd_in.get("niche_top_rate")), 0.0)
    cd["rate_position_note"] = _clean_text(cd_in.get("rate_position_note"), base["competitors_data"]["rate_position_note"])
    raw_filter_summary = _clean_text(cd_in.get("filter_summary"), "")
    raw_filter_pills = cd_in.get("filter_pills")
    if isinstance(raw_filter_pills, list):
        filter_pills = [_clean_text(p) for p in raw_filter_pills if _clean_text(p)]
    elif raw_filter_summary:
        filter_pills = [_clean_text(p) for p in raw_filter_summary.split(" · ") if _clean_text(p)]
    else:
        filter_pills = []
    cd["filter_pills"] = filter_pills
    cd["filter_summary"] = raw_filter_summary or (" · ".join(filter_pills) if filter_pills else "")

    peers_raw = cd_in.get("peers") if isinstance(cd_in.get("peers"), list) else []
    rows_raw = cd_in.get("rate_chart_rows") if isinstance(cd_in.get("rate_chart_rows"), list) else []
    chart_rows: list[dict[str, Any]] = []
    has_you = False
    for idx, p in enumerate(rows_raw or peers_raw):
        if not isinstance(p, dict):
            continue
        is_you = bool(p.get("is_you", False)) or _clean_text(p.get("name")).lower() == "you"
        has_you = has_you or is_you
        rate = _safe_float(p.get("hourly_rate"), 0.0)
        if rate <= 0 and not is_you:
            continue
        chart_rows.append({
            "name": "You" if is_you else _clean_text(p.get("name"), f"Peer {idx + 1}"),
            "hourly_rate": round(rate, 2),
            "total_earnings": _safe_float(p.get("total_earnings"), 0.0),
            "jss": _safe_float(p.get("jss"), 0.0),
            "is_you": is_you,
            "title": _clean_text(p.get("title"), ""),
        })
    if not has_you and cd["your_rate"] > 0 and chart_rows:
        chart_rows.append({"name": "You", "hourly_rate": round(cd["your_rate"], 2), "total_earnings": ov["total_earned"], "jss": ov["job_success_score"], "is_you": True, "title": ov["profile_title"]})
    chart_rows.sort(key=lambda r: r["hourly_rate"], reverse=True)
    cd["rate_chart_rows"] = chart_rows

    norm_peers: list[dict[str, Any]] = []
    for idx, p in enumerate(peers_raw):
        if not isinstance(p, dict):
            continue
        raw_badges = p.get("badges")
        if isinstance(raw_badges, str):
            badges_list = [_clean_text(raw_badges)] if _clean_text(raw_badges) else []
        elif isinstance(raw_badges, list):
            badges_list = [_clean_text(b) for b in raw_badges if _clean_text(b)]
        else:
            badges_list = []
        jss_raw = p.get("jss")
        jss_num: float | None = None
        if jss_raw not in (None, "") and not isinstance(jss_raw, bool):
            parsed_jss = _safe_float(jss_raw, -1.0)
            if parsed_jss >= 0:
                jss_num = round(parsed_jss, 1)
        norm_peers.append({
            "freelancer_id": _clean_text(p.get("freelancer_id"), f"peer_{idx + 1}"),
            "name": _clean_text(p.get("name"), f"Peer {idx + 1}"),
            "title": _clean_text(p.get("title"), ""),
            "hourly_rate": round(_safe_float(p.get("hourly_rate"), 0.0), 2),
            "total_earnings": round(_safe_float(p.get("total_earnings"), 0.0), 2),
            "total_jobs": max(0, _safe_int(p.get("total_jobs"), 0)),
            "hours_billed": round(max(0.0, _safe_float(p.get("hours_billed"), 0.0)), 1),
            "country": _clean_text(p.get("country"), ""),
            "talent_type": _clean_text(p.get("talent_type"), "freelancer").lower(),
            "jss": jss_num,
            "badges": badges_list,
            "skills": [_clean_text(s) for s in (p.get("skills") or []) if _clean_text(s)],
            "opening_hook": _clean_text(p.get("opening_hook"), ""),
        })
    cd["peers"] = norm_peers
    cd["peer_count"] = _safe_int(cd_in.get("peer_count"), len(norm_peers) or sum(1 for r in chart_rows if not r["is_you"]))
    cd["must_have_skills"] = _normalize_skill_entries(cd_in.get("must_have_skills"))
    cd["missing_skills"] = _normalize_skill_entries(cd_in.get("missing_skills"))
    cd["drop_candidates"] = [_clean_text(s) for s in (cd_in.get("drop_candidates") or []) if _clean_text(s)]
    cd["clients_love"] = [_clean_text(x) for x in (cd_in.get("clients_love") or cd_in.get("client_loves") or []) if _clean_text(x)]
    cd["clients_complain"] = [_clean_text(x) for x in (cd_in.get("clients_complain") or cd_in.get("client_complaints") or []) if _clean_text(x)]


def _norm_page_checkup_and_actions(raw: dict[str, Any], out: dict[str, Any]) -> None:
    ov = out["overview"]
    pc_in = raw.get("page_checkup") if isinstance(raw.get("page_checkup"), dict) else {}
    pc = out["page_checkup"]
    pc["current_title"] = _clean_text(pc_in.get("current_title"), ov["profile_title"])
    pc["suggested_title"] = _clean_text(pc_in.get("suggested_title"), "")
    pc["title_max_len"] = _safe_int(pc_in.get("title_max_len"), 70)
    pc["current_title_len"] = _safe_int(pc_in.get("current_title_len"), len(pc["current_title"]))
    pc["suggested_title_len"] = _safe_int(pc_in.get("suggested_title_len"), len(pc["suggested_title"]))
    pc["current_overview"] = _clean_text(pc_in.get("current_overview"), "")
    pc["suggested_overview"] = _clean_text(pc_in.get("suggested_overview"), "")
    pc["hook_max_len"] = _safe_int(pc_in.get("hook_max_len"), 200)
    pc["current_hook"] = _clean_text(pc_in.get("current_hook"), pc["current_overview"][: pc["hook_max_len"]])
    pc["suggested_hook"] = _clean_text(pc_in.get("suggested_hook"), pc["suggested_overview"][: pc["hook_max_len"]])
    pc["current_skills"] = [_clean_text(s) for s in (pc_in.get("current_skills") or []) if _clean_text(s)]
    missing_pc = pc_in.get("missing_skills") or pc_in.get("suggested_add_skills") or []
    pc["missing_skills"] = [_clean_text(s["skill"] if isinstance(s, dict) else s) for s in missing_pc if _clean_text(s["skill"] if isinstance(s, dict) else s)]
    pc["skills_max"] = _safe_int(pc_in.get("skills_max", pc_in.get("max_skills")), 20)
    pc["skills_count"] = _safe_int(pc_in.get("skills_count"), len(pc["current_skills"]))
    pc["skills_fill_pct"] = _safe_float(pc_in.get("skills_fill_pct"), min(100.0, round(pc["skills_count"] * 100.0 / max(1, pc["skills_max"]), 1)))
    tips_in = pc_in.get("portfolio_tips") or pc_in.get("checklist")
    if isinstance(tips_in, list) and tips_in:
        cleaned_tips: list[dict[str, Any]] = []
        for t in tips_in:
            if isinstance(t, dict) and _clean_text(t.get("item") or t.get("title")):
                cleaned_tips.append({"item": _clean_text(t.get("item") or t.get("title")), "done": bool(t.get("done", False)), "category": _clean_text(t.get("category") or t.get("tip"), "Profile Tip")})
            elif isinstance(t, str) and t.strip():
                cleaned_tips.append({"item": _clean_text(t), "done": False, "category": "Profile Tip"})
        if cleaned_tips:
            pc["portfolio_tips"] = cleaned_tips

    ai_in = raw.get("action_items") if isinstance(raw.get("action_items"), list) else []
    cleaned_actions = [
        {"priority": _clean_text(item.get("priority"), "Next Step"), "title": _clean_text(item.get("title")), "detail": _clean_text(item.get("detail") or item.get("impact"), ""), "tab": normalize_tab_name(item.get("tab"))}
        for item in ai_in if isinstance(item, dict) and _clean_text(item.get("title"))
    ]
    if cleaned_actions:
        out["action_items"] = cleaned_actions


def _norm_invoices_transactions(raw: dict[str, Any], out: dict[str, Any]) -> None:
    inv_in = raw.get("invoices_transactions") if isinstance(raw.get("invoices_transactions"), dict) else {}
    inv = out["invoices_transactions"]
    ov = out["overview"]

    inv["available_balance"] = round(_safe_float(inv_in.get("available_balance"), 0.0), 2)
    inv["pending_amount"] = round(_safe_float(inv_in.get("pending_amount"), 0.0), 2)
    inv["total_gross"] = round(_safe_float(inv_in.get("total_gross"), ov["total_gross"]), 2)
    inv["total_fees"] = round(_safe_float(inv_in.get("total_fees"), ov["total_fees"]), 2)
    inv["total_net"] = round(
        _safe_float(inv_in.get("total_net"), max(0.0, inv["total_gross"] - inv["total_fees"])),
        2,
    )
    inv["connects_cost_usd"] = round(_safe_float(inv_in.get("connects_cost_usd"), ov["connects_cost_usd"]), 2)
    inv["fee_rate_pct"] = round(
        _safe_float(
            inv_in.get("fee_rate_pct"),
            round((inv["total_fees"] / inv["total_gross"]) * 100.0, 1) if inv["total_gross"] > 0 else 0.0,
        ),
        1,
    )

    mf_in = inv_in.get("monthly_finance") if isinstance(inv_in.get("monthly_finance"), list) else []
    mf_rows: list[dict[str, Any]] = []
    for item in mf_in:
        if not isinstance(item, dict):
            continue
        label = _clean_text(item.get("label") or item.get("month"))
        if not label:
            continue
        mf_rows.append({
            "month": _clean_text(item.get("month"), label),
            "label": label,
            "gross": round(_safe_float(item.get("gross"), 0.0), 2),
            "fees": round(_safe_float(item.get("fees"), 0.0), 2),
            "net": round(_safe_float(item.get("net", item.get("earned")), 0.0), 2),
        })
    if not mf_rows and out["monthly_series"]:
        mf_rows = [
            {
                "month": m["month"],
                "label": m["label"],
                "gross": round(_safe_float(m.get("gross"), m.get("earned", 0.0)), 2),
                "fees": round(_safe_float(m.get("fees"), 0.0), 2),
                "net": round(_safe_float(m.get("earned"), 0.0), 2),
            }
            for m in out["monthly_series"]
            if _safe_float(m.get("gross"), 0.0) > 0 or _safe_float(m.get("earned"), 0.0) > 0
        ]
    inv["monthly_finance"] = mf_rows

    ci_in = inv_in.get("client_invoices") if isinstance(inv_in.get("client_invoices"), list) else []
    ci_rows: list[dict[str, Any]] = []
    for item in ci_in:
        if not isinstance(item, dict):
            continue
        cname = _clean_text(item.get("client") or item.get("name"))
        if not cname:
            continue
        gross = round(_safe_float(item.get("gross"), 0.0), 2)
        fees = round(_safe_float(item.get("fees"), 0.0), 2)
        net = round(_safe_float(item.get("net"), max(0.0, gross - fees)), 2)
        ci_rows.append({
            "client": cname,
            "count": _safe_int(item.get("count"), 0),
            "gross": gross,
            "fees": fees,
            "net": net,
            "hours": round(_safe_float(item.get("hours"), 0.0), 2),
        })
    inv["client_invoices"] = ci_rows

    tx_in = inv_in.get("transactions") if isinstance(inv_in.get("transactions"), list) else []
    tx_rows: list[dict[str, Any]] = []
    for item in tx_in[:200]:
        if not isinstance(item, dict):
            continue
        tx_rows.append({
            "date": _clean_text(item.get("date") or item.get("tx_date"), ""),
            "client": _clean_text(item.get("client") or item.get("client_name"), "Upwork"),
            "type": _clean_text(item.get("type") or item.get("tx_type"), "Other"),
            "invoice_ref": _clean_text(item.get("invoice_ref"), ""),
            "description": _clean_text(item.get("description"), ""),
            "hours": round(_safe_float(item.get("hours"), 0.0), 2),
            "gross": round(_safe_float(item.get("gross", item.get("gross_amount")), 0.0), 2),
            "fee": round(_safe_float(item.get("fee", item.get("fee_amount")), 0.0), 2),
            "net": round(_safe_float(item.get("net", item.get("net_amount")), 0.0), 2),
            "status": _clean_text(item.get("status"), "Paid"),
        })
    inv["transactions"] = tx_rows
    inv["transaction_count"] = _safe_int(inv_in.get("transaction_count"), len(tx_rows))
    inv["invoice_count"] = _safe_int(
        inv_in.get("invoice_count"),
        sum(c["count"] for c in ci_rows) if ci_rows else 0,
    )


def build_transactions_csv_from_payload(payload: dict[str, Any]) -> str:
    """Build an accountant-ready UTF-8 CSV directly from the live report payload."""
    inv = payload.get("invoices_transactions") if isinstance(payload.get("invoices_transactions"), dict) else {}
    txs = inv.get("transactions") if isinstance(inv.get("transactions"), list) else []
    totals = {
        "total_billed": _safe_float(inv.get("total_gross"), 0.0),
        "upwork_fees_paid": _safe_float(inv.get("total_fees"), 0.0),
        "connects_cost_usd": _safe_float(inv.get("connects_cost_usd"), 0.0),
        "net_take_home": _safe_float(inv.get("total_net"), 0.0),
        "total_hours": sum(_safe_float(t.get("hours"), 0.0) for t in txs if isinstance(t, dict)),
        "invoice_count": _safe_int(inv.get("invoice_count"), 0),
    }
    try:
        import up_analytics  # type: ignore

        fmt_fn = getattr(up_analytics, "format_transactions_csv", None)
        if callable(fmt_fn):
            return str(fmt_fn(txs, totals=totals))
    except Exception:
        pass

    def _safe_cell(val: Any) -> str:
        s = _clean_text(val, "")
        return ("'" + s) if s and s[0] in ("=", "+", "-", "@", "\t", "\r") else s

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
    for t in txs:
        if not isinstance(t, dict):
            continue
        writer.writerow([
            _safe_cell(t.get("date")),
            _safe_cell(t.get("client") or "Upwork"),
            _safe_cell(t.get("type") or "Other"),
            _safe_cell(t.get("invoice_ref")),
            _safe_cell(t.get("description")),
            f"{_safe_float(t.get('hours'), 0.0):.2f}",
            f"{_safe_float(t.get('gross'), 0.0):.2f}",
            f"{_safe_float(t.get('fee'), 0.0):.2f}",
            f"{_safe_float(t.get('net'), 0.0):.2f}",
            _safe_cell(t.get("status") or "Paid"),
        ])
    writer.writerow([
        "TOTALS",
        f"{totals['invoice_count']} invoices",
        "",
        "",
        f"Connects Cost: ${totals['connects_cost_usd']:.2f}",
        f"{totals['total_hours']:.2f}",
        f"{totals['total_billed']:.2f}",
        f"{totals['upwork_fees_paid']:.2f}",
        f"{totals['net_take_home']:.2f}",
        "",
    ])
    return buf.getvalue()


def normalize_report_payload(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize any live, partial, or empty payload into a safe render schema."""
    base = default_empty_payload()
    if not isinstance(raw, dict):
        return base

    out = json.loads(json.dumps(base))
    out["generated_at"] = _clean_text(raw.get("generated_at"), base["generated_at"])
    out["generated_label"] = _friendly_timestamp(out["generated_at"], raw.get("generated_label"))
    out["has_real_data"] = bool(raw.get("has_real_data", False))
    if isinstance(raw.get("data_sources"), list):
        out["data_sources"] = [_clean_text(s) for s in raw["data_sources"] if _clean_text(s)]

    _norm_overview(raw, out)
    out["monthly_series"] = _norm_monthly_series(raw)
    _norm_proposals_funnel(raw, out)
    _norm_boost_and_styles(raw, base, out)
    _norm_clients_breakdown(raw, out)
    _norm_competitors_data(raw, base, out)
    _norm_page_checkup_and_actions(raw, out)
    _norm_invoices_transactions(raw, out)
    return out


def load_report_payload(db_path: str | None = None) -> dict[str, Any]:
    """Load the freshest report payload from mock file override or live workspace store."""
    payload_override = os.environ.get("UPWORK_REPORT_PAYLOAD_FILE", "").strip()
    if payload_override:
        override_path = Path(payload_override)
        if override_path.is_file():
            try:
                raw = json.loads(override_path.read_text(encoding="utf-8"))
                return normalize_report_payload(raw)
            except Exception as exc:
                logger.debug("Payload override load failed: %s", exc)

    target_db = db_path or os.environ.get("UPWORK_REPORT_DB_PATH", "").strip() or None
    for module_name in ("up_analytics", "up_store"):
        try:
            mod = __import__(module_name)
            builder = getattr(mod, "build_report_payload", None)
            if callable(builder):
                raw = builder(db_path=target_db)
                return normalize_report_payload(raw)
        except Exception as exc:
            logger.debug("Report payload module %s skipped: %s", module_name, exc)
            continue

    return default_empty_payload()


# ---------------------------------------------------------------------------
# UI helper builders (DMC 3.x)
# ---------------------------------------------------------------------------

def _empty_panel_note(title: str, subtitle: str) -> Any:
    return dmc.Paper(
        className="up-card-soft",
        radius="md",
        p="lg",
        children=dmc.Stack(
            gap=4,
            align="center",
            ta="center",
            children=[
                dmc.Text(title, fw=600, size="sm"),
                dmc.Text(subtitle, size="xs", className="up-muted", maw=460),
            ],
        ),
    )


def _kpi_card(label: str, value: str, subtext: str, accent: bool = False) -> Any:
    cls = "up-card up-card-kpi up-card-accent" if accent else "up-card up-card-kpi"
    return dmc.Card(
        className=cls,
        radius="md",
        padding="md",
        withBorder=True,
        children=dmc.Stack(
            gap=4,
            children=[
                dmc.Text(label, size="xs", fw=600, tt="uppercase", className="up-muted"),
                dmc.Text(
                    value,
                    size="xl",
                    fw=800,
                    className="up-num",
                    **({"c": "upworkGreen.5"} if accent else {}),
                ),
                dmc.Text(subtext, size="xs", className="up-muted", lineClamp=2),
            ],
        ),
    )


def _priority_badge_color(priority: str) -> str:
    low = priority.lower()
    if "high" in low or "top" in low or "urgent" in low:
        return "upworkGreen"
    if "quick" in low or "win" in low:
        return "teal"
    return "gray"


def _build_overview_tab(payload: dict[str, Any]) -> Any:
    ov = payload["overview"]
    monthly = payload["monthly_series"]
    actions = payload["action_items"]

    opened_sub = (
        f"{ov['proposals_opened']} of {ov['proposals_sent']} proposals viewed"
        if ov["proposals_sent"] > 0
        else "No proposals synced yet"
    )
    rate_sub = (
        f"Listed rate: {_fmt_rate(ov['listed_hourly_rate'])}"
        if ov["listed_hourly_rate"] > 0
        else "Take-home pay per hour worked"
    )
    won_sub = (
        f"{_fmt_pct(ov['win_rate_pct'])} win rate"
        if ov["proposals_sent"] > 0
        else (
            f"Job Success: {_fmt_pct(ov['job_success_score'])}"
            if ov["job_success_score"] > 0
            else "Confirmed client hires"
        )
    )
    contracts_sub = (
        f"{ov['total_hours']:,.1f} hours logged"
        if ov["total_hours"] > 0
        else f"{ov['closed_contracts']} completed contracts"
        if ov["closed_contracts"] > 0
        else "Ongoing Upwork contracts"
    )

    kpis = dmc.SimpleGrid(
        cols={"base": 1, "xs": 2, "sm": 3, "lg": 5},
        spacing="md",
        children=[
            _kpi_card("Total Earned", _fmt_money(ov["total_earned"]), ov["period_label"], accent=True),
            _kpi_card("Real Hourly Pay", _fmt_rate(ov["real_hourly_pay"]), rate_sub),
            _kpi_card("Proposals Opened", _fmt_pct(ov["proposals_opened_pct"]), opened_sub),
            _kpi_card("Jobs Won", f"{ov['jobs_won']:,}", won_sub),
            _kpi_card("Active Contracts", f"{ov['active_contracts']:,}", contracts_sub),
        ],
    )

    if monthly:
        earnings_chart = dmc.AreaChart(
            h=270,
            data=monthly,
            dataKey="label",
            series=[{"name": "earned", "label": "Take-Home Pay ($)", "color": "upworkGreen.6"}],
            curveType="monotone",
            withGradient=True,
            withDots=True,
            unit="$",
            gridAxis="x",
            strokeWidth=2,
            fillOpacity=0.28,
        )
        has_hours = any(row.get("hours", 0) > 0 for row in monthly)
        side_series = (
            [{"name": "hours", "label": "Hours Worked", "color": "upworkGreen.4"}]
            if has_hours
            else [{"name": "jobs_won", "label": "Jobs Won", "color": "upworkGreen.4"}]
        )
        side_title = "Hours Worked Each Month" if has_hours else "Jobs Won Each Month"
        side_sub = "Steady hours help keep monthly income predictable" if has_hours else "Monthly client hires over time"
        side_unit = "h" if has_hours else ""
        secondary_chart = dmc.LineChart(
            h=270,
            data=monthly,
            dataKey="label",
            series=side_series,
            curveType="monotone",
            withDots=True,
            unit=side_unit,
            gridAxis="x",
            strokeWidth=2,
        )
    else:
        earnings_chart = _empty_panel_note(
            "No monthly earnings history yet",
            "Upload your Upwork Transaction History CSV or ask your Copilot to sync recent earnings to see your monthly trend.",
        )
        side_title = "Monthly Activity Trend"
        side_sub = "Hours and job wins appear here once your history is synced"
        secondary_chart = _empty_panel_note(
            "Waiting for your first monthly data",
            "Once you sync contracts or timesheets, your monthly pace will plot automatically.",
        )

    charts_grid = dmc.Grid(
        gap="md",
        children=[
            dmc.GridCol(
                span={"base": 12, "md": 8},
                children=dmc.Card(
                    className="up-card",
                    radius="md",
                    padding="lg",
                    withBorder=True,
                    children=dmc.Stack(
                        gap="sm",
                        children=[
                            dmc.Group(
                                justify="space-between",
                                align="center",
                                children=[
                                    dmc.Stack(
                                        gap=2,
                                        children=[
                                            dmc.Title("Monthly Earnings", order=4),
                                            dmc.Text(
                                                "Your take-home Upwork income month by month",
                                                size="xs",
                                                className="up-muted",
                                            ),
                                        ],
                                    ),
                                    dmc.Badge(
                                        f"Net: {_fmt_money(ov['total_earned'])}",
                                        color="upworkGreen",
                                        variant="light",
                                        radius="sm",
                                    ),
                                ],
                            ),
                            earnings_chart,
                        ],
                    ),
                ),
            ),
            dmc.GridCol(
                span={"base": 12, "md": 4},
                children=dmc.Card(
                    className="up-card",
                    radius="md",
                    padding="lg",
                    withBorder=True,
                    h="100%",
                    children=dmc.Stack(
                        gap="sm",
                        children=[
                            dmc.Stack(
                                gap=2,
                                children=[
                                    dmc.Title(side_title, order=4),
                                    dmc.Text(side_sub, size="xs", className="up-muted"),
                                ],
                            ),
                            secondary_chart,
                        ],
                    ),
                ),
            ),
        ],
    )

    action_cards = dmc.SimpleGrid(
        cols={"base": 1, "md": 3},
        spacing="md",
        children=[
            dmc.Card(
                className="up-card",
                radius="md",
                padding="md",
                withBorder=True,
                children=dmc.Stack(
                    gap="xs",
                    children=[
                        dmc.Group(
                            justify="space-between",
                            children=[
                                dmc.Badge(
                                    act["priority"],
                                    color=_priority_badge_color(act["priority"]),
                                    variant="light",
                                    radius="sm",
                                ),
                                dmc.Badge(
                                    TAB_LABELS.get(act["tab"], "Overview"),
                                    color="gray",
                                    variant="outline",
                                    radius="sm",
                                    size="xs",
                                ),
                            ],
                        ),
                        dmc.Text(act["title"], fw=700, size="sm"),
                        dmc.Text(act["detail"], size="xs", className="up-muted"),
                    ],
                ),
            )
            for act in actions[:6]
        ],
    )

    return dmc.Stack(
        gap="lg",
        children=[
            kpis,
            charts_grid,
            dmc.Stack(
                gap="sm",
                children=[
                    dmc.Title("What to Improve Next", order=4),
                    dmc.Text(
                        "Simple, high-leverage next steps based on your Upwork numbers",
                        size="xs",
                        className="up-muted",
                    ),
                    action_cards,
                ],
            ),
        ],
    )


def _build_proposals_tab(payload: dict[str, Any]) -> Any:
    pf = payload["proposals_funnel"]
    bc = payload["boost_comparison"]
    styles = payload["opening_styles"]

    # Funnel chart + leak diagnosis
    if pf["stages"]:
        funnel_chart = dmc.BarChart(
            h=240,
            data=pf["stages"],
            dataKey="stage",
            series=[{"name": "count", "label": "Proposals", "color": "upworkGreen.6"}],
            orientation="vertical",
            withBarValueLabel=True,
            gridAxis="y",
            barProps={"radius": 6},
        )
        funnel_rates = dmc.SimpleGrid(
            cols={"base": 3},
            spacing="xs",
            children=[
                dmc.Paper(
                    className="up-card-soft",
                    p="xs",
                    radius="sm",
                    ta="center",
                    children=[
                        dmc.Text("Open Rate", size="xs", className="up-muted"),
                        dmc.Text(_fmt_pct(pf["open_rate_pct"]), fw=700, size="md", className="up-num"),
                    ],
                ),
                dmc.Paper(
                    className="up-card-soft",
                    p="xs",
                    radius="sm",
                    ta="center",
                    children=[
                        dmc.Text("Reply Rate", size="xs", className="up-muted"),
                        dmc.Text(_fmt_pct(pf["reply_rate_pct"]), fw=700, size="md", className="up-num"),
                    ],
                ),
                dmc.Paper(
                    className="up-card-soft",
                    p="xs",
                    radius="sm",
                    ta="center",
                    children=[
                        dmc.Text("Hire Rate", size="xs", className="up-muted"),
                        dmc.Text(_fmt_pct(pf["hire_rate_pct"]), fw=700, size="md", className="up-num", c="upworkGreen.5"),
                    ],
                ),
            ],
        )
    else:
        funnel_chart = _empty_panel_note(
            "No proposal funnel data yet",
            "Ask your Copilot to pull your sent, viewed, active, and hired proposals to map your full funnel.",
        )
        funnel_rates = html.Div()

    # Connects Spent vs Money Earned card
    connects_spent = pf["connects_spent"]
    earned_hires = pf["earned_from_hires"]
    per_connect = (earned_hires / connects_spent) if connects_spent > 0 else 0.0
    if per_connect >= 40:
        eff_label, eff_val = "Strong return on Connects", 90
    elif per_connect >= 15:
        eff_label, eff_val = "Healthy return on Connects", 65
    elif connects_spent > 0:
        eff_label, eff_val = "Room to tighten job selection", 35
    else:
        eff_label, eff_val = "Sync proposals and earnings to measure return", 0

    connects_card = dmc.Card(
        className="up-card up-card-accent",
        radius="md",
        padding="lg",
        withBorder=True,
        children=dmc.Stack(
            gap="sm",
            children=[
                dmc.Group(
                    justify="space-between",
                    children=[
                        dmc.Title("Connects Spent vs Money Earned", order=4),
                        dmc.Badge(eff_label, color="upworkGreen", variant="light", radius="sm"),
                    ],
                ),
                dmc.SimpleGrid(
                    cols={"base": 1, "sm": 3},
                    spacing="md",
                    children=[
                        dmc.Paper(
                            className="up-card-soft",
                            p="sm",
                            radius="md",
                            children=[
                                dmc.Text("Connects Used", size="xs", className="up-muted"),
                                dmc.Text(f"{connects_spent:,}", fw=800, size="lg", className="up-num"),
                                dmc.Text(
                                    f"Approx. {_fmt_money(pf['connects_cost_usd'], 2)} value",
                                    size="xs",
                                    className="up-muted",
                                ),
                            ],
                        ),
                        dmc.Paper(
                            className="up-card-soft",
                            p="sm",
                            radius="md",
                            children=[
                                dmc.Text("Money Earned", size="xs", className="up-muted"),
                                dmc.Text(_fmt_money(earned_hires), fw=800, size="lg", className="up-num", c="upworkGreen.5"),
                                dmc.Text("From tracked contracts", size="xs", className="up-muted"),
                            ],
                        ),
                        dmc.Paper(
                            className="up-card-soft",
                            p="sm",
                            radius="md",
                            children=[
                                dmc.Text("Earned per Connect", size="xs", className="up-muted"),
                                dmc.Text(
                                    _fmt_money(per_connect, 2) if connects_spent > 0 else "$0",
                                    fw=800,
                                    size="lg",
                                    className="up-num",
                                ),
                                dmc.Text("Higher means better targeting", size="xs", className="up-muted"),
                            ],
                        ),
                    ],
                ),
                dmc.Progress(value=eff_val, color="upworkGreen.6", size="md", radius="xl"),
                dmc.Text(pf["connects_summary"], size="xs", className="up-muted"),
            ],
        ),
    )

    # Boosted vs Regular
    bc_rows = bc["rows"]
    if bc_rows:
        boost_chart = dmc.BarChart(
            h=230,
            data=bc_rows,
            dataKey="group",
            series=[
                {"name": "open_rate_pct", "label": "Opened (%)", "color": "upworkGreen.6"},
                {"name": "hire_rate_pct", "label": "Hired (%)", "color": "upworkGreen.4"},
            ],
            withLegend=True,
            withBarValueLabel=True,
            unit="%",
            barProps={"radius": 6},
        )
    else:
        boost_chart = _empty_panel_note(
            "No boost comparison yet",
            "Once you have both boosted and regular proposals logged, you can see here whether extra Connects actually raise your hire rate.",
        )

    # Opening styles
    if styles:
        top_style = styles[0]["style_label"]
        styles_chart = dmc.BarChart(
            h=230,
            data=styles[:6],
            dataKey="style_label",
            series=[
                {"name": "open_rate_pct", "label": "Opened (%)", "color": "gray.5"},
                {"name": "reply_rate_pct", "label": "Replied (%)", "color": "upworkGreen.6"},
            ],
            withLegend=True,
            withBarValueLabel=True,
            unit="%",
            barProps={"radius": 6},
        )
        style_badge = dmc.Badge(f"Best Opener: {top_style}", color="upworkGreen", variant="light", radius="sm")
    else:
        styles_chart = _empty_panel_note(
            "No opening styles tracked yet",
            "Log your proposals with your Upwork Copilot to see which opening style gets the most client replies.",
        )
        style_badge = dmc.Badge("Waiting for data", color="gray", variant="light", radius="sm")

    return dmc.Stack(
        gap="lg",
        children=[
            dmc.Grid(
                gap="md",
                children=[
                    dmc.GridCol(
                        span={"base": 12, "md": 7},
                        children=dmc.Card(
                            className="up-card",
                            radius="md",
                            padding="lg",
                            withBorder=True,
                            children=dmc.Stack(
                                gap="sm",
                                children=[
                                    dmc.Title("Proposal Funnel", order=4),
                                    dmc.Text(
                                        "How many proposals move from Sent to Opened, Replied, and Hired",
                                        size="xs",
                                        className="up-muted",
                                    ),
                                    funnel_chart,
                                    funnel_rates,
                                ],
                            ),
                        ),
                    ),
                    dmc.GridCol(
                        span={"base": 12, "md": 5},
                        children=dmc.Card(
                            className="up-card up-card-accent",
                            radius="md",
                            padding="lg",
                            withBorder=True,
                            h="100%",
                            children=dmc.Stack(
                                gap="md",
                                justify="space-between",
                                children=[
                                    dmc.Stack(
                                        gap="xs",
                                        children=[
                                            dmc.Badge("Plain-English Diagnosis", color="upworkGreen", variant="light"),
                                            dmc.Title("Where Proposals Drop Off", order=4),
                                            dmc.Text(pf["biggest_drop"], fw=700, size="md"),
                                            dmc.Text(pf["drop_advice"], size="sm", className="up-muted"),
                                        ],
                                    ),
                                    dmc.Paper(
                                        className="up-card-soft",
                                        p="sm",
                                        radius="md",
                                        children=dmc.Stack(
                                            gap=4,
                                            children=[
                                                dmc.Text("Healthy Targets to Aim For", fw=600, size="xs"),
                                                dmc.Text("Opened: 35% or higher", size="xs", className="up-muted"),
                                                dmc.Text("Replied (of opened): 30% or higher", size="xs", className="up-muted"),
                                                dmc.Text("Hired (of sent): 10% or higher", size="xs", className="up-muted"),
                                            ],
                                        ),
                                    ),
                                ],
                            ),
                        ),
                    ),
                ],
            ),
            connects_card,
            dmc.SimpleGrid(
                cols={"base": 1, "md": 2},
                spacing="md",
                children=[
                    dmc.Card(
                        className="up-card",
                        radius="md",
                        padding="lg",
                        withBorder=True,
                        children=dmc.Stack(
                            gap="sm",
                            children=[
                                dmc.Title("Boosted vs Regular Proposals", order=4),
                                dmc.Text(bc["verdict"], size="xs", className="up-muted"),
                                boost_chart,
                            ],
                        ),
                    ),
                    dmc.Card(
                        className="up-card",
                        radius="md",
                        padding="lg",
                        withBorder=True,
                        children=dmc.Stack(
                            gap="sm",
                            children=[
                                dmc.Group(
                                    justify="space-between",
                                    align="center",
                                    children=[
                                        dmc.Title("Best Opening Style", order=4),
                                        style_badge,
                                    ],
                                ),
                                dmc.Text(
                                    "Compare which opening approach earns the highest reply rate",
                                    size="xs",
                                    className="up-muted",
                                ),
                                styles_chart,
                            ],
                        ),
                    ),
                ],
            ),
        ],
    )


def _build_clients_tab(payload: dict[str, Any]) -> Any:
    cb = payload["clients_breakdown"]
    top_clients = cb["top_clients"]
    rvn = cb["repeat_vs_new"]
    contract_mix = cb["contract_mix"]

    children: list[Any] = []

    if cb["concentration_warning"] and cb["top_client_share_pct"] > 50.0:
        children.append(
            dmc.Alert(
                color="yellow",
                variant="light",
                radius="md",
                title=f"Heads up: One client makes up {_fmt_pct(cb['top_client_share_pct'])} of your income",
                children=dmc.Text(cb["concentration_note"], size="sm"),
            )
        )

    # Top Clients DonutChart
    if top_clients:
        total_top = sum(c["earned"] for c in top_clients)
        donut_data = [
            {
                "name": c["name"],
                "value": round(c["earned"], 2),
                "color": c["color"],
            }
            for c in top_clients[:7]
            if c["earned"] > 0
        ]
        donut_section = dmc.Group(
            align="center",
            justify="space-around",
            gap="lg",
            wrap="wrap",
            children=[
                dmc.DonutChart(
                    data=donut_data,
                    size=210,
                    thickness=30,
                    withLabels=False,
                    withTooltip=True,
                    chartLabel=_fmt_compact_money(total_top),
                    paddingAngle=2,
                ),
                dmc.Stack(
                    gap="xs",
                    miw=210,
                    children=[
                        dmc.Group(
                            justify="space-between",
                            gap="md",
                            children=[
                                dmc.Group(
                                    gap="xs",
                                    children=[
                                        html.Span(
                                            style={
                                                "width": "10px",
                                                "height": "10px",
                                                "borderRadius": "999px",
                                                "backgroundColor": c["color"],
                                                "display": "inline-block",
                                            }
                                        ),
                                        dmc.Text(c["name"], size="xs", fw=600),
                                    ],
                                ),
                                dmc.Text(
                                    f"{_fmt_money(c['earned'])} ({_fmt_pct(c['share_pct'])})",
                                    size="xs",
                                    className="up-num up-muted",
                                ),
                            ],
                        )
                        for c in top_clients[:7]
                    ],
                ),
            ],
        )
    else:
        donut_section = _empty_panel_note(
            "No client earnings logged yet",
            "Sync your contracts or upload your Upwork Transaction History CSV to see your top clients here.",
        )

    # Repeat vs New ring
    repeat_pct = min(100.0, max(0.0, _safe_float(rvn["repeat_share_pct"], 0.0)))
    repeat_card = dmc.Card(
        className="up-card",
        radius="md",
        padding="md",
        withBorder=True,
        children=dmc.Group(
            align="center",
            gap="md",
            wrap="nowrap",
            children=[
                dmc.RingProgress(
                    size=110,
                    thickness=12,
                    roundCaps=True,
                    sections=[{"value": repeat_pct, "color": "upworkGreen.6"}],
                    label=dmc.Text(_fmt_pct(repeat_pct), ta="center", fw=800, size="sm", className="up-num"),
                ),
                dmc.Stack(
                    gap=4,
                    children=[
                        dmc.Title("Repeat vs New Clients", order=5),
                        dmc.Text(
                            f"Repeat clients: {rvn['repeat_clients']} ({_fmt_money(rvn['repeat_income'])})",
                            size="xs",
                            fw=600,
                        ),
                        dmc.Text(
                            f"New clients: {rvn['new_clients']} ({_fmt_money(rvn['new_income'])})",
                            size="xs",
                            className="up-muted",
                        ),
                        dmc.Text(
                            "Repeat clients cost zero Connects and stabilize your monthly pay.",
                            size="xs",
                            className="up-muted",
                        ),
                    ],
                ),
            ],
        ),
    )

    # Hourly vs Fixed-Price card
    if contract_mix:
        mix_rows = [
            dmc.Stack(
                gap=4,
                children=[
                    dmc.Group(
                        justify="space-between",
                        children=[
                            dmc.Text(item["type"], size="xs", fw=600),
                            dmc.Text(
                                f"{_fmt_money(item['earned'])} ({_fmt_pct(item['share_pct'])})",
                                size="xs",
                                className="up-num up-muted",
                            ),
                        ],
                    ),
                    dmc.Progress(
                        value=min(100.0, max(0.0, _safe_float(item["share_pct"], 0.0))),
                        color="upworkGreen.6" if idx == 0 else "upworkGreen.4",
                        size="md",
                        radius="xl",
                    ),
                ],
            )
            for idx, item in enumerate(contract_mix[:4])
        ]
    else:
        mix_rows = [
            dmc.Text(
                "Hourly vs fixed-price breakdown will appear once earnings are synced.",
                size="xs",
                className="up-muted",
            )
        ]

    contract_mix_card = dmc.Card(
        className="up-card",
        radius="md",
        padding="md",
        withBorder=True,
        children=dmc.Stack(
            gap="sm",
            children=[
                dmc.Title("Hourly vs Fixed-Price Work", order=5),
                *mix_rows,
            ],
        ),
    )

    # Client summary table
    if top_clients:
        table_rows = [
            dmc.TableTr(
                children=[
                    dmc.TableTd(dmc.Text(c["name"], fw=600, size="sm")),
                    dmc.TableTd(dmc.Text(_fmt_money(c["earned"]), fw=700, size="sm", className="up-num")),
                    dmc.TableTd(dmc.Text(_fmt_pct(c["share_pct"]), size="sm", className="up-num")),
                    dmc.TableTd(dmc.Text(c["contract_type"], size="sm")),
                    dmc.TableTd(
                        dmc.Badge(
                            "Repeat" if c["is_repeat"] else "New",
                            color="upworkGreen" if c["is_repeat"] else "gray",
                            variant="light",
                            radius="sm",
                            size="sm",
                        )
                    ),
                    dmc.TableTd(
                        dmc.Text(
                            f"{c['hours']:,.1f} hrs" if c["hours"] > 0 else f"{c['transactions']} payments",
                            size="xs",
                            className="up-muted up-num",
                        )
                    ),
                ]
            )
            for c in top_clients
        ]
        client_table = html.Div(
            className="up-table-wrap",
            children=dmc.Table(
                striped=True,
                highlightOnHover=True,
                withTableBorder=True,
                horizontalSpacing="md",
                verticalSpacing="sm",
                children=[
                    dmc.TableThead(
                        dmc.TableTr(
                            [
                                dmc.TableTh("Client"),
                                dmc.TableTh("Total Paid"),
                                dmc.TableTh("Share of Income"),
                                dmc.TableTh("Work Type"),
                                dmc.TableTh("Relationship"),
                                dmc.TableTh("Activity"),
                            ]
                        )
                    ),
                    dmc.TableTbody(table_rows),
                ],
            ),
        )
    else:
        client_table = _empty_panel_note(
            "Your client summary table is ready",
            "Sync your Upwork contracts or drop an Upwork earnings CSV into chat to populate every client row.",
        )

    children.extend(
        [
            dmc.Grid(
                gap="md",
                children=[
                    dmc.GridCol(
                        span={"base": 12, "md": 7},
                        children=dmc.Card(
                            className="up-card",
                            radius="md",
                            padding="lg",
                            withBorder=True,
                            h="100%",
                            children=dmc.Stack(
                                gap="md",
                                children=[
                                    dmc.Group(
                                        justify="space-between",
                                        children=[
                                            dmc.Stack(
                                                gap=2,
                                                children=[
                                                    dmc.Title("Top Clients by Income", order=4),
                                                    dmc.Text(
                                                        "How your earnings are spread across your clients",
                                                        size="xs",
                                                        className="up-muted",
                                                    ),
                                                ],
                                            ),
                                            dmc.Badge(
                                                f"{cb['total_clients']} clients",
                                                color="upworkGreen",
                                                variant="light",
                                            ),
                                        ],
                                    ),
                                    donut_section,
                                ],
                            ),
                        ),
                    ),
                    dmc.GridCol(
                        span={"base": 12, "md": 5},
                        children=dmc.Stack(gap="md", children=[repeat_card, contract_mix_card]),
                    ),
                ],
            ),
            dmc.Card(
                className="up-card",
                radius="md",
                padding="lg",
                withBorder=True,
                children=dmc.Stack(
                    gap="sm",
                    children=[
                        dmc.Title("Client Summary", order=4),
                        dmc.Text(
                            "Every tracked client ordered by total earnings",
                            size="xs",
                            className="up-muted",
                        ),
                        client_table,
                    ],
                ),
            ),
        ]
    )

    return dmc.Stack(gap="lg", children=children)


def _peer_badge_style(badge: str) -> tuple[str, str]:
    low = (badge or "").strip().lower()
    if "top rated plus" in low:
        return "upworkGreen", "filled"
    if "top rated" in low:
        return "upworkGreen", "light"
    if "rising talent" in low:
        return "teal", "light"
    if "expert" in low:
        return "indigo", "light"
    return "gray", "light"


def _build_competitors_tab(payload: dict[str, Any]) -> Any:
    cd = payload["competitors_data"]
    rows = cd["rate_chart_rows"]
    peers = cd.get("peers") or []
    filter_pills = cd.get("filter_pills") or []
    missing = cd["missing_skills"]
    must_have = cd["must_have_skills"]
    loves = cd["clients_love"]
    complains = cd["clients_complain"]

    rate_strip = dmc.SimpleGrid(
        cols={"base": 2, "sm": 4},
        spacing="md",
        children=[
            _kpi_card("Your Rate", _fmt_rate(cd["your_rate"]), "Current listed hourly rate", accent=True),
            _kpi_card("Lower End", _fmt_rate(cd["rate_low"]), "Entry tier in your field"),
            _kpi_card("Typical Rate", _fmt_rate(cd["rate_typical"]), "Middle of top peers"),
            _kpi_card("Top Earners", _fmt_rate(cd["rate_top"]), "Premium peers in your field"),
        ],
    )

    # BarChart comparing "You" in Upwork Green (#14A800) against peers in slate gray
    if rows:
        bar_data = [
            {
                "name": r["name"][:18],
                "you_rate": r["hourly_rate"] if r["is_you"] else 0,
                "peer_rate": 0 if r["is_you"] else r["hourly_rate"],
            }
            for r in rows[:12]
        ]
        rate_bar = dmc.BarChart(
            h=270,
            data=bar_data,
            dataKey="name",
            type="stacked",
            series=[
                {"name": "you_rate", "label": "You ($/hr)", "color": "upworkGreen.6"},
                {"name": "peer_rate", "label": "Top Freelancers ($/hr)", "color": "gray.5"},
            ],
            withLegend=True,
            unit="$/hr",
            barProps={"radius": 6},
        )

        # ScatterChart: Rate vs Job Success (or Earnings $k if JSS is absent)
        has_jss = any(r.get("jss", 0) > 0 for r in rows)
        you_pts = []
        peer_pts = []
        for r in rows:
            y_val = round(r["jss"], 1) if has_jss else round(r["total_earnings"] / 1000.0, 1)
            pt = {"rate": round(r["hourly_rate"], 1), "metric": y_val}
            if r["is_you"]:
                you_pts.append(pt)
            else:
                peer_pts.append(pt)
        scatter_series: list[dict[str, Any]] = []
        if peer_pts:
            scatter_series.append({"color": "gray.5", "name": "Top Freelancers", "data": peer_pts})
        if you_pts:
            scatter_series.append({"color": "upworkGreen.6", "name": "You", "data": you_pts})

        scatter_title = "Rate vs Job Success" if has_jss else "Rate vs Career Earnings"
        scatter_y_label = "Job Success" if has_jss else "Earnings ($k)"
        scatter_y_unit = "%" if has_jss else "k"
        rate_scatter = (
            dmc.ScatterChart(
                h=270,
                data=scatter_series,
                dataKey={"x": "rate", "y": "metric"},
                unit={"x": "$/hr", "y": scatter_y_unit},
                labels={"x": "Hourly Rate", "y": scatter_y_label},
                xAxisLabel="Hourly Rate ($/hr)",
                yAxisLabel=scatter_y_label,
                withLegend=True,
            )
            if scatter_series
            else _empty_panel_note("No peer comparison points yet", "Add peers to compare rates side by side.")
        )
    else:
        rate_bar = _empty_panel_note(
            "No freelancer comparisons saved yet",
            "Ask your Upwork Copilot to study 5 to 10 top freelancers in your niche to unlock rate charts.",
        )
        scatter_title = "Rate vs Track Record"
        rate_scatter = _empty_panel_note(
            "Peer positioning chart waiting for data",
            "Your spot in Upwork Green will stand out right beside top peers once you run a peer check.",
        )

    # Missing Skills badge cloud
    missing_badges = [
        dmc.Badge(
            f"+ {s['skill']}" + (f" ({s['peer_count']} peers)" if s["peer_count"] > 0 else ""),
            color="upworkGreen",
            variant="light",
            size="md",
            radius="sm",
            style={"flexShrink": 0},
        )
        for s in missing[:20]
    ]
    must_badges = [
        dmc.Badge(
            s["skill"],
            color="upworkGreen" if s["you_have"] else "gray",
            variant="filled" if s["you_have"] else "outline",
            size="sm",
            radius="sm",
            style={"flexShrink": 0},
        )
        for s in must_have[:20]
    ]

    # Active Comparison Filters strip (shown at top of Tab 4 whenever filter_pills are present)
    filters_strip: Any = None
    if filter_pills:
        filters_strip = dmc.Paper(
            className="up-card-soft",
            radius="md",
            p="sm",
            style={"borderLeft": "3px solid #14A800"},
            children=dmc.Group(
                gap="xs",
                align="center",
                wrap="wrap",
                children=[
                    dmc.Text(
                        "Active Comparison Filters",
                        size="xs",
                        fw=700,
                        tt="uppercase",
                        className="up-muted",
                        style={"flexShrink": 0},
                    ),
                    *[
                        dmc.Badge(
                            pill,
                            color="upworkGreen",
                            variant="light",
                            size="sm",
                            radius="sm",
                            style={
                                "flexShrink": 0,
                                "border": "1px solid rgba(20, 168, 0, 0.35)",
                            },
                        )
                        for pill in filter_pills
                    ],
                ],
            ),
        )

    # Compared Freelancers table card
    if peers:
        peer_table_rows: list[Any] = []
        for p in peers:
            p_name = p.get("name") or "Freelancer"
            p_title = p.get("title") or ""
            p_country = p.get("country") or ""
            p_is_agency = str(p.get("talent_type") or "").lower() == "agency"
            meta_parts: list[str] = []
            if p_country:
                meta_parts.append(p_country)
            if p_is_agency:
                meta_parts.append("Agency")
            meta_line = " · ".join(meta_parts)

            name_children: list[Any] = [dmc.Text(p_name, fw=600, size="sm")]
            if p_title:
                name_children.append(dmc.Text(p_title, size="xs", className="up-muted", lineClamp=1))
            if meta_line:
                name_children.append(dmc.Text(meta_line, size="xs", className="up-muted"))

            p_badges = p.get("badges") or []
            if p_badges:
                badge_cell: Any = dmc.Group(
                    gap=4,
                    wrap="wrap",
                    children=[
                        dmc.Badge(
                            b,
                            color=_peer_badge_style(b)[0],
                            variant=_peer_badge_style(b)[1],
                            size="xs",
                            radius="sm",
                            style={"flexShrink": 0},
                        )
                        for b in p_badges[:3]
                    ],
                )
            else:
                badge_cell = dmc.Text("-", size="xs", className="up-muted")

            p_rate = _safe_float(p.get("hourly_rate"), 0.0)
            rate_txt = _fmt_rate(p_rate) if p_rate > 0 else "-"

            p_earned = _safe_float(p.get("total_earnings"), 0.0)
            earned_txt = _fmt_money(p_earned)

            p_jobs = max(0, _safe_int(p.get("total_jobs"), 0))
            p_hours = max(0.0, _safe_float(p.get("hours_billed"), 0.0))
            if p_hours > 0:
                jobs_cell: Any = dmc.Stack(
                    gap=1,
                    children=[
                        dmc.Text(f"{p_jobs:,}", size="sm", fw=600, className="up-num"),
                        dmc.Text(f"{p_hours:,.0f} hrs", size="xs", className="up-muted up-num"),
                    ],
                )
            else:
                jobs_cell = dmc.Text(f"{p_jobs:,}", size="sm", className="up-num")

            p_jss = p.get("jss")
            if p_jss is not None and _safe_float(p_jss, 0.0) > 0:
                jss_val = _safe_float(p_jss, 0.0)
                jss_kwargs: dict[str, Any] = {"c": "upworkGreen.5"} if jss_val >= 90 else {}
                jss_cell: Any = dmc.Text(_fmt_pct(jss_val), size="sm", fw=700, className="up-num", **jss_kwargs)
            else:
                jss_cell = dmc.Text("-", size="xs", className="up-muted")

            peer_table_rows.append(
                dmc.TableTr(
                    children=[
                        dmc.TableTd(dmc.Stack(gap=1, children=name_children)),
                        dmc.TableTd(badge_cell),
                        dmc.TableTd(dmc.Text(rate_txt, size="sm", fw=700, className="up-num")),
                        dmc.TableTd(dmc.Text(earned_txt, size="sm", className="up-num")),
                        dmc.TableTd(jobs_cell),
                        dmc.TableTd(jss_cell),
                    ]
                )
            )
        compared_peers_table: Any = html.Div(
            className="up-table-wrap",
            children=dmc.Table(
                striped=True,
                highlightOnHover=True,
                withTableBorder=True,
                horizontalSpacing="md",
                verticalSpacing="sm",
                children=[
                    dmc.TableThead(
                        dmc.TableTr(
                            [
                                dmc.TableTh("Freelancer"),
                                dmc.TableTh("Badge"),
                                dmc.TableTh("Hourly Rate"),
                                dmc.TableTh("Total Earned"),
                                dmc.TableTh("Jobs Completed"),
                                dmc.TableTh("Job Success"),
                            ]
                        )
                    ),
                    dmc.TableTbody(peer_table_rows),
                ],
            ),
        )
    else:
        compared_peers_table = _empty_panel_note(
            "No freelancers compared yet",
            "Ask your Upwork Copilot to compare top freelancers in your field to see every profile behind your benchmark here.",
        )

    compared_peers_card = dmc.Card(
        className="up-card",
        radius="md",
        padding="lg",
        withBorder=True,
        children=dmc.Stack(
            gap="sm",
            children=[
                dmc.Group(
                    justify="space-between",
                    align="center",
                    wrap="wrap",
                    children=[
                        dmc.Stack(
                            gap=2,
                            children=[
                                dmc.Title("Compared Freelancers", order=4),
                                dmc.Text(
                                    "The exact profiles your rate and skills are benchmarked against",
                                    size="xs",
                                    className="up-muted",
                                ),
                            ],
                        ),
                        dmc.Badge(
                            f"{len(peers)} profiles",
                            color="upworkGreen" if peers else "gray",
                            variant="light",
                            radius="sm",
                            style={"flexShrink": 0},
                        ),
                    ],
                ),
                compared_peers_table,
            ],
        ),
    )

    skills_card = dmc.Card(
        className="up-card",
        radius="md",
        padding="lg",
        withBorder=True,
        children=dmc.Stack(
            gap="md",
            children=[
                dmc.Group(
                    justify="space-between",
                    children=[
                        dmc.Stack(
                            gap=2,
                            children=[
                                dmc.Title("Skills Top Freelancers Highlight", order=4),
                                dmc.Text(
                                    "Skills that appear often on top pages in your field that are missing from yours",
                                    size="xs",
                                    className="up-muted",
                                ),
                            ],
                        ),
                        dmc.Badge(
                            f"{len(missing)} missing skills",
                            color="upworkGreen" if missing else "gray",
                            variant="light",
                            style={"flexShrink": 0},
                        ),
                    ],
                ),
                (
                    dmc.Group(gap="xs", wrap="wrap", children=missing_badges)
                    if missing_badges
                    else dmc.Text(
                        "No missing skills flagged yet. Run a peer check to spot keyword gaps.",
                        size="xs",
                        className="up-muted",
                    )
                ),
                (
                    dmc.Stack(
                        gap="xs",
                        children=[
                            dmc.Divider(),
                            dmc.Text("Most Common Skills in Your Field (green = already on your page)", size="xs", fw=600, className="up-muted"),
                            dmc.Group(gap="xs", wrap="wrap", children=must_badges),
                        ],
                    )
                    if must_badges
                    else html.Div()
                ),
            ],
        ),
    )

    # What Clients Love vs What Clients Complain About
    love_card = dmc.Card(
        className="up-card up-card-accent",
        radius="md",
        padding="lg",
        withBorder=True,
        children=dmc.Stack(
            gap="sm",
            children=[
                dmc.Group(
                    justify="space-between",
                    children=[
                        dmc.Title("What Clients Love", order=4),
                        dmc.Badge("Use in Proposals", color="upworkGreen", variant="light", style={"flexShrink": 0}),
                    ],
                ),
                dmc.Text(
                    "Qualities buyers praise most often in top reviews",
                    size="xs",
                    className="up-muted",
                ),
                (
                    dmc.List(
                        spacing="xs",
                        size="sm",
                        children=[dmc.ListItem(item) for item in loves[:8]],
                    )
                    if loves
                    else dmc.Text(
                        "Run a top-freelancer review check to see what clients praise most in your field.",
                        size="xs",
                        className="up-muted",
                    )
                ),
            ],
        ),
    )

    complain_card = dmc.Card(
        className="up-card",
        radius="md",
        padding="lg",
        withBorder=True,
        style={"borderTop": "3px solid #F59E0B"},
        children=dmc.Stack(
            gap="sm",
            children=[
                dmc.Group(
                    justify="space-between",
                    children=[
                        dmc.Title("What Clients Complain About", order=4),
                        dmc.Badge("Easy Way to Stand Out", color="yellow", variant="light", style={"flexShrink": 0}),
                    ],
                ),
                dmc.Text(
                    "Common frustrations you can promise to avoid right in your opening lines",
                    size="xs",
                    className="up-muted",
                ),
                (
                    dmc.List(
                        spacing="xs",
                        size="sm",
                        children=[dmc.ListItem(item) for item in complains[:8]],
                    )
                    if complains
                    else dmc.Text(
                        "Run a top-freelancer review check to uncover what clients complain about most.",
                        size="xs",
                        className="up-muted",
                    )
                ),
            ],
        ),
    )

    niche_banner = (
        dmc.Group(
            justify="space-between",
            align="center",
            children=[
                dmc.Group(
                    gap="xs",
                    children=[
                        dmc.Text("Field:", size="sm", fw=600),
                        dmc.Badge(cd["niche"] or "General Freelancing", color="upworkGreen", variant="light", style={"flexShrink": 0}),
                        dmc.Badge(f"{cd['peer_count']} peers compared", color="gray", variant="outline", style={"flexShrink": 0}),
                    ],
                ),
                dmc.Text(cd["rate_position_note"], size="xs", className="up-muted"),
            ],
        )
    )

    tab_children: list[Any] = [niche_banner]
    if filters_strip is not None:
        tab_children.append(filters_strip)
    tab_children.extend([
        rate_strip,
        dmc.SimpleGrid(
            cols={"base": 1, "md": 2},
            spacing="md",
            children=[
                dmc.Card(
                    className="up-card",
                    radius="md",
                    padding="lg",
                    withBorder=True,
                    children=dmc.Stack(
                        gap="sm",
                        children=[
                            dmc.Title("Hourly Rate Comparison", order=4),
                            dmc.Text(
                                "You (highlighted in Upwork Green) beside top freelancers in your field",
                                size="xs",
                                className="up-muted",
                            ),
                            rate_bar,
                        ],
                    ),
                ),
                dmc.Card(
                    className="up-card",
                    radius="md",
                    padding="lg",
                    withBorder=True,
                    children=dmc.Stack(
                        gap="sm",
                        children=[
                            dmc.Title(scatter_title, order=4),
                            dmc.Text(
                                "See how your hourly rate lines up with top performers",
                                size="xs",
                                className="up-muted",
                            ),
                            rate_scatter,
                        ],
                    ),
                ),
            ],
        ),
        compared_peers_card,
        skills_card,
        dmc.SimpleGrid(cols={"base": 1, "md": 2}, spacing="md", children=[love_card, complain_card]),
    ])

    return dmc.Stack(gap="lg", children=tab_children)


def _build_page_tab(payload: dict[str, Any]) -> Any:
    ov = payload["overview"]
    pc = payload["page_checkup"]
    cd = payload["competitors_data"]

    cur_title = pc["current_title"] or "Add your Upwork headline to preview it here"
    sug_title = pc["suggested_title"]
    cur_hook = pc["current_hook"] or (
        "Your first 200 characters show up right in Upwork search results before a client even clicks your page."
    )
    sug_hook = pc["suggested_hook"]
    title_max = pc["title_max_len"] or 70
    hook_max = pc["hook_max_len"] or 200
    cur_title_len = len(pc["current_title"])
    title_over = cur_title_len > title_max

    # Realistic "How Clients See You in Search" preview card
    search_preview_card = dmc.Card(
        className="up-card up-search-preview",
        radius="md",
        padding="lg",
        withBorder=True,
        children=dmc.Stack(
            gap="sm",
            children=[
                dmc.Group(
                    justify="space-between",
                    align="center",
                    children=[
                        dmc.Badge("How Clients See You in Search", color="upworkGreen", variant="filled", radius="sm"),
                        dmc.Group(
                            gap="xs",
                            children=[
                                dmc.Badge(
                                    f"Title: {cur_title_len}/{title_max} chars",
                                    color="red" if title_over else "upworkGreen",
                                    variant="light",
                                    radius="sm",
                                ),
                                dmc.Badge(
                                    f"Opening hook: {min(len(pc['current_hook']), hook_max)}/{hook_max} chars",
                                    color="gray",
                                    variant="light",
                                    radius="sm",
                                ),
                            ],
                        ),
                    ],
                ),
                dmc.Group(
                    align="flex-start",
                    gap="md",
                    wrap="nowrap",
                    children=[
                        dmc.Avatar(
                            _initials(ov["freelancer_name"]),
                            radius="xl",
                            size="lg",
                            color="upworkGreen",
                            variant="filled",
                        ),
                        dmc.Stack(
                            gap=4,
                            style={"flex": 1},
                            children=[
                                dmc.Group(
                                    justify="space-between",
                                    align="center",
                                    wrap="wrap",
                                    children=[
                                        dmc.Stack(
                                            gap=0,
                                            children=[
                                                dmc.Text(ov["freelancer_name"], fw=700, size="md"),
                                                dmc.Text(
                                                    cur_title[:title_max] + ("..." if title_over else ""),
                                                    fw=700,
                                                    size="sm",
                                                    c="upworkGreen.5",
                                                ),
                                            ],
                                        ),
                                        dmc.Group(
                                            gap="xs",
                                            children=[
                                                dmc.Badge(
                                                    _fmt_rate(ov["listed_hourly_rate"]) if ov["listed_hourly_rate"] > 0 else "Rate not set",
                                                    color="upworkGreen",
                                                    variant="light",
                                                ),
                                                (
                                                    dmc.Badge(
                                                        f"{_fmt_pct(ov['job_success_score'])} Job Success",
                                                        color="upworkGreen",
                                                        variant="outline",
                                                    )
                                                    if ov["job_success_score"] > 0
                                                    else html.Div()
                                                ),
                                            ],
                                        ),
                                    ],
                                ),
                                dmc.Text(
                                    cur_hook[:hook_max] + ("... more" if len(pc["current_overview"]) > hook_max else ""),
                                    size="sm",
                                    className="up-muted",
                                    mt=4,
                                ),
                                (
                                    dmc.Group(
                                        gap=6,
                                        mt=6,
                                        wrap="wrap",
                                        children=[
                                            dmc.Badge(s, color="gray", variant="light", size="xs", radius="xl")
                                            for s in pc["current_skills"][:6]
                                        ],
                                    )
                                    if pc["current_skills"]
                                    else html.Div()
                                ),
                            ],
                        ),
                    ],
                ),
            ],
        ),
    )

    # Side-by-side Current vs Suggested wording
    current_wording_card = dmc.Card(
        className="up-card",
        radius="md",
        padding="lg",
        withBorder=True,
        children=dmc.Stack(
            gap="sm",
            children=[
                dmc.Group(
                    justify="space-between",
                    children=[
                        dmc.Title("Current Wording", order=4),
                        dmc.Badge("Live on Upwork", color="gray", variant="light"),
                    ],
                ),
                dmc.Stack(
                    gap=4,
                    children=[
                        dmc.Text("Profile Title", size="xs", fw=700, tt="uppercase", className="up-muted"),
                        dmc.Paper(
                            className="up-card-soft",
                            p="sm",
                            radius="sm",
                            children=dmc.Text(pc["current_title"] or "Not synced yet.", size="sm", fw=600),
                        ),
                    ],
                ),
                dmc.Stack(
                    gap=4,
                    children=[
                        dmc.Text("First 200 Characters (Search Preview)", size="xs", fw=700, tt="uppercase", className="up-muted"),
                        dmc.Paper(
                            className="up-card-soft",
                            p="sm",
                            radius="sm",
                            children=dmc.Text(
                                pc["current_hook"] or "Sync your Upwork page to inspect your current opening lines.",
                                size="sm",
                                className="up-muted",
                            ),
                        ),
                    ],
                ),
            ],
        ),
    )

    suggested_wording_card = dmc.Card(
        className="up-card up-card-accent",
        radius="md",
        padding="lg",
        withBorder=True,
        children=dmc.Stack(
            gap="sm",
            children=[
                dmc.Group(
                    justify="space-between",
                    children=[
                        dmc.Title("Suggested Upgrade", order=4),
                        dmc.Badge("Ready to Apply", color="upworkGreen", variant="light"),
                    ],
                ),
                dmc.Stack(
                    gap=4,
                    children=[
                        dmc.Group(
                            justify="space-between",
                            children=[
                                dmc.Text("Suggested Title", size="xs", fw=700, tt="uppercase", className="up-muted"),
                                dmc.Text(
                                    f"{len(sug_title)}/{title_max} chars" if sug_title else "",
                                    size="xs",
                                    c="upworkGreen.5",
                                    className="up-num",
                                ),
                            ],
                        ),
                        dmc.Paper(
                            className="up-card-soft",
                            p="sm",
                            radius="sm",
                            children=dmc.Text(
                                sug_title or "Ask your Upwork Copilot to run a page checkup for a tailored 70-character title.",
                                size="sm",
                                fw=600,
                            ),
                        ),
                    ],
                ),
                dmc.Stack(
                    gap=4,
                    children=[
                        dmc.Group(
                            justify="space-between",
                            children=[
                                dmc.Text("Suggested First 200 Characters", size="xs", fw=700, tt="uppercase", className="up-muted"),
                                dmc.Text(
                                    f"{len(sug_hook)}/{hook_max} chars" if sug_hook else "",
                                    size="xs",
                                    c="upworkGreen.5",
                                    className="up-num",
                                ),
                            ],
                        ),
                        dmc.Paper(
                            className="up-card-soft",
                            p="sm",
                            radius="sm",
                            children=dmc.Text(
                                sug_hook or "Your Copilot can rewrite your opening lines in your own natural voice so more clients click.",
                                size="sm",
                            ),
                        ),
                    ],
                ),
            ],
        ),
    )

    # 20-Skill Checkup RingProgress + badges
    skills_count = pc["skills_count"]
    skills_max = pc["skills_max"] or 20
    skills_pct = min(100.0, max(0.0, _safe_float(pc["skills_fill_pct"], 0.0)))
    drop_skills = cd.get("drop_candidates") or []

    skills_checkup_card = dmc.Card(
        className="up-card",
        radius="md",
        padding="lg",
        withBorder=True,
        children=dmc.Stack(
            gap="md",
            children=[
                dmc.Group(
                    align="center",
                    gap="lg",
                    wrap="wrap",
                    children=[
                        dmc.RingProgress(
                            size=118,
                            thickness=12,
                            roundCaps=True,
                            sections=[{"value": skills_pct, "color": "upworkGreen.6"}],
                            label=dmc.Stack(
                                gap=0,
                                align="center",
                                children=[
                                    dmc.Text(f"{skills_count}/{skills_max}", fw=800, size="md", className="up-num"),
                                    dmc.Text("skills", size="xs", className="up-muted"),
                                ],
                            ),
                        ),
                        dmc.Stack(
                            gap=4,
                            style={"flex": 1, "minWidth": "220px"},
                            children=[
                                dmc.Title("20-Skill Checkup", order=4),
                                dmc.Text(
                                    "Upwork lets you pick up to 20 skills on your unified profile. Filling all 20 with high-demand terms helps clients find you faster.",
                                    size="xs",
                                    className="up-muted",
                                ),
                                dmc.Progress(value=skills_pct, color="upworkGreen.6", size="sm", radius="xl", mt=4),
                            ],
                        ),
                    ],
                ),
                dmc.Stack(
                    gap="xs",
                    children=[
                        dmc.Text("Your Current Skills", size="xs", fw=700, tt="uppercase", className="up-muted"),
                        (
                            dmc.Group(
                                gap=6,
                                wrap="wrap",
                                children=[
                                    dmc.Badge(s, color="gray", variant="light", size="sm", radius="sm")
                                    for s in pc["current_skills"]
                                ],
                            )
                            if pc["current_skills"]
                            else dmc.Text("No skills synced yet.", size="xs", className="up-muted")
                        ),
                    ],
                ),
                (
                    dmc.Stack(
                        gap="xs",
                        children=[
                            dmc.Text("Suggested Skills to Add", size="xs", fw=700, tt="uppercase", className="up-muted"),
                            dmc.Group(
                                gap=6,
                                wrap="wrap",
                                children=[
                                    dmc.Badge(f"+ {s}", color="upworkGreen", variant="light", size="sm", radius="sm")
                                    for s in pc["missing_skills"][:15]
                                ],
                            ),
                        ],
                    )
                    if pc["missing_skills"]
                    else html.Div()
                ),
                (
                    dmc.Stack(
                        gap="xs",
                        children=[
                            dmc.Text("Skills You Could Swap Out", size="xs", fw=700, tt="uppercase", className="up-muted"),
                            dmc.Group(
                                gap=6,
                                wrap="wrap",
                                children=[
                                    dmc.Badge(s, color="yellow", variant="outline", size="sm", radius="sm")
                                    for s in drop_skills[:10]
                                ],
                            ),
                        ],
                    )
                    if drop_skills
                    else html.Div()
                ),
            ],
        ),
    )

    # Portfolio & Project Catalog checklist
    tips = pc["portfolio_tips"]
    done_count = sum(1 for t in tips if t.get("done"))
    checklist_card = dmc.Card(
        className="up-card",
        radius="md",
        padding="lg",
        withBorder=True,
        children=dmc.Stack(
            gap="sm",
            children=[
                dmc.Group(
                    justify="space-between",
                    children=[
                        dmc.Stack(
                            gap=2,
                            children=[
                                dmc.Title("Portfolio & Project Catalog Checklist", order=4),
                                dmc.Text(
                                    "Key trust builders that turn profile visitors into direct invites",
                                    size="xs",
                                    className="up-muted",
                                ),
                            ],
                        ),
                        dmc.Badge(
                            f"{done_count} of {len(tips)} complete",
                            color="upworkGreen" if done_count == len(tips) and tips else "gray",
                            variant="light",
                            style={"flexShrink": 0},
                        ),
                    ],
                ),
                dmc.Stack(
                    gap="xs",
                    children=[
                        dmc.Paper(
                            className="up-card-soft",
                            p="sm",
                            radius="sm",
                            children=dmc.Group(
                                justify="space-between",
                                align="center",
                                gap="sm",
                                wrap="nowrap",
                                children=[
                                    dmc.Group(
                                        gap="sm",
                                        align="center",
                                        wrap="nowrap",
                                        style={"minWidth": 0, "flex": 1},
                                        children=[
                                            dmc.Badge(
                                                "Done" if tip.get("done") else "To Do",
                                                color="upworkGreen" if tip.get("done") else "gray",
                                                variant="filled" if tip.get("done") else "outline",
                                                size="sm",
                                                radius="sm",
                                                style={"flexShrink": 0},
                                            ),
                                            dmc.Text(
                                                tip["item"],
                                                size="sm",
                                                fw=500,
                                                style={"minWidth": 0, "flex": 1},
                                            ),
                                        ],
                                    ),
                                    dmc.Badge(
                                        tip.get("category", "Profile"),
                                        color="gray",
                                        variant="light",
                                        size="xs",
                                        radius="sm",
                                        style={"flexShrink": 0},
                                    ),
                                ],
                            ),
                        )
                        for tip in tips
                    ],
                ),
            ],
        ),
    )

    return dmc.Stack(
        gap="lg",
        children=[
            search_preview_card,
            dmc.SimpleGrid(
                cols={"base": 1, "md": 2},
                spacing="md",
                children=[current_wording_card, suggested_wording_card],
            ),
            dmc.SimpleGrid(
                cols={"base": 1, "md": 2},
                spacing="md",
                children=[skills_checkup_card, checklist_card],
            ),
        ],
    )


def _tx_status_badge_color(status: str) -> str:
    low = (status or "paid").strip().lower()
    if low in {"paid", "completed", "settled"}:
        return "upworkGreen"
    if low in {"pending", "escrow", "in review", "in_review", "open"}:
        return "yellow"
    if low in {"overdue", "refunded"}:
        return "red"
    return "gray"


def _build_invoices_tab(payload: dict[str, Any]) -> Any:
    inv = payload["invoices_transactions"]
    monthly_finance = inv["monthly_finance"]
    client_invoices = inv["client_invoices"]
    transactions = inv["transactions"]

    billed_sub = (
        f"{inv['invoice_count']:,} billed items"
        if inv["invoice_count"] > 0
        else "Gross client billing"
    )
    fees_sub = f"{_fmt_pct(inv['fee_rate_pct'])} of total billed"
    if inv["connects_cost_usd"] > 0:
        fees_sub += f" (+ {_fmt_money(inv['connects_cost_usd'], 2)} Connects)"

    kpis = dmc.SimpleGrid(
        cols={"base": 1, "xs": 2, "sm": 3, "lg": 5},
        spacing="md",
        children=[
            _kpi_card(
                "Available to Withdraw",
                _fmt_money(inv["available_balance"], 2),
                "Ready to transfer to your bank",
                accent=True,
            ),
            _kpi_card(
                "Total Billed",
                _fmt_money(inv["total_gross"], 2),
                billed_sub,
            ),
            _kpi_card(
                "Upwork Fees Paid",
                _fmt_money(inv["total_fees"], 2),
                fees_sub,
            ),
            _kpi_card(
                "Net Take-Home",
                _fmt_money(inv["total_net"], 2),
                "After Upwork service fees",
                accent=True,
            ),
            _kpi_card(
                "Pending / Escrow",
                _fmt_money(inv["pending_amount"], 2),
                "In review or funded milestones",
            ),
        ],
    )

    if monthly_finance:
        monthly_chart = dmc.BarChart(
            h=270,
            data=monthly_finance,
            dataKey="label",
            series=[
                {"name": "gross", "label": "Total Billed ($)", "color": "gray.4"},
                {"name": "fees", "label": "Upwork Fees ($)", "color": "gray.6"},
                {"name": "net", "label": "Net Take-Home ($)", "color": "upworkGreen.6"},
            ],
            withLegend=True,
            unit="$",
            gridAxis="x",
            barProps={"radius": 5},
        )
    else:
        monthly_chart = _empty_panel_note(
            "No monthly billing breakdown yet",
            "Sync your Upwork finances or upload an invoice PDF or Transaction History sheet to compare gross billing, Upwork fees, and net pay each month.",
        )

    monthly_card = dmc.Card(
        className="up-card",
        radius="md",
        padding="lg",
        withBorder=True,
        children=dmc.Stack(
            gap="sm",
            children=[
                dmc.Group(
                    justify="space-between",
                    align="center",
                    wrap="wrap",
                    children=[
                        dmc.Stack(
                            gap=2,
                            children=[
                                dmc.Title("Monthly Gross vs Fees vs Net Take-Home", order=4),
                                dmc.Text(
                                    "Compare what you billed, what Upwork charged in service fees, and what you kept each month",
                                    size="xs",
                                    className="up-muted",
                                ),
                            ],
                        ),
                        dmc.Badge(
                            f"Avg fee: {_fmt_pct(inv['fee_rate_pct'])}",
                            color="upworkGreen",
                            variant="light",
                            radius="sm",
                            style={"flexShrink": 0},
                        ),
                    ],
                ),
                monthly_chart,
            ],
        ),
    )

    if client_invoices:
        client_rows = [
            dmc.TableTr(
                children=[
                    dmc.TableTd(dmc.Text(ci["client"], fw=600, size="sm")),
                    dmc.TableTd(
                        dmc.Text(
                            f"{ci['count']:,}" + (f" ({ci['hours']:,.1f} hrs)" if ci["hours"] > 0 else ""),
                            size="sm",
                            className="up-num up-muted",
                        )
                    ),
                    dmc.TableTd(dmc.Text(_fmt_money(ci["gross"], 2), size="sm", className="up-num")),
                    dmc.TableTd(dmc.Text(_fmt_money(ci["fees"], 2), size="sm", className="up-num up-muted")),
                    dmc.TableTd(
                        dmc.Text(
                            _fmt_money(ci["net"], 2),
                            fw=700,
                            size="sm",
                            c="upworkGreen.5",
                            className="up-num",
                        )
                    ),
                ]
            )
            for ci in client_invoices
        ]
        client_rollup_table = html.Div(
            className="up-table-wrap",
            children=dmc.Table(
                striped=True,
                highlightOnHover=True,
                withTableBorder=True,
                horizontalSpacing="md",
                verticalSpacing="sm",
                children=[
                    dmc.TableThead(
                        dmc.TableTr(
                            [
                                dmc.TableTh("Client"),
                                dmc.TableTh("Payments"),
                                dmc.TableTh("Total Billed"),
                                dmc.TableTh("Upwork Fees"),
                                dmc.TableTh("Net Take-Home"),
                            ]
                        )
                    ),
                    dmc.TableTbody(client_rows),
                ],
            ),
        )
    else:
        client_rollup_table = _empty_panel_note(
            "No client invoices recorded yet",
            "Ask your Upwork Copilot to pull your recent Upwork finances or upload client invoice PDFs to see per-client totals here.",
        )

    client_rollup_card = dmc.Card(
        className="up-card",
        radius="md",
        padding="lg",
        withBorder=True,
        children=dmc.Stack(
            gap="sm",
            children=[
                dmc.Group(
                    justify="space-between",
                    align="center",
                    wrap="wrap",
                    children=[
                        dmc.Stack(
                            gap=2,
                            children=[
                                dmc.Title("Per-Client Invoice Rollup", order=4),
                                dmc.Text(
                                    "Total billed, Upwork fees, and net take-home grouped by client",
                                    size="xs",
                                    className="up-muted",
                                ),
                            ],
                        ),
                        dmc.Badge(
                            f"{len(client_invoices)} clients",
                            color="upworkGreen",
                            variant="light",
                            radius="sm",
                            style={"flexShrink": 0},
                        ),
                    ],
                ),
                client_rollup_table,
            ],
        ),
    )

    if transactions:
        ledger_rows = []
        for tx in transactions:
            net_val = _safe_float(tx.get("net"), 0.0)
            net_kwargs: dict[str, Any] = {"c": "upworkGreen.5"} if net_val > 0 else {}
            ref_txt = tx.get("invoice_ref") or "-"
            desc_txt = tx.get("description") or ""
            ref_cell = (
                dmc.Stack(
                    gap=1,
                    children=[
                        dmc.Text(ref_txt, size="xs", fw=600, className="up-num"),
                        dmc.Text(desc_txt, size="xs", className="up-muted", lineClamp=1),
                    ],
                )
                if desc_txt
                else dmc.Text(ref_txt, size="xs", className="up-num up-muted")
            )
            ledger_rows.append(
                dmc.TableTr(
                    children=[
                        dmc.TableTd(dmc.Text(tx.get("date") or "-", size="xs", className="up-num")),
                        dmc.TableTd(dmc.Text(tx.get("client") or "Upwork", fw=600, size="sm")),
                        dmc.TableTd(dmc.Text(tx.get("type") or "Other", size="xs")),
                        dmc.TableTd(ref_cell),
                        dmc.TableTd(dmc.Text(_fmt_money(tx.get("gross"), 2), size="xs", className="up-num")),
                        dmc.TableTd(dmc.Text(_fmt_money(tx.get("fee"), 2), size="xs", className="up-num up-muted")),
                        dmc.TableTd(
                            dmc.Text(
                                _fmt_money(net_val, 2),
                                fw=700,
                                size="xs",
                                className="up-num",
                                **net_kwargs,
                            )
                        ),
                        dmc.TableTd(
                            dmc.Badge(
                                tx.get("status") or "Paid",
                                color=_tx_status_badge_color(str(tx.get("status") or "Paid")),
                                variant="light",
                                radius="sm",
                                size="xs",
                                style={"flexShrink": 0},
                            )
                        ),
                    ]
                )
            )
        ledger_table = html.Div(
            className="up-table-wrap",
            children=dmc.Table(
                striped=True,
                highlightOnHover=True,
                withTableBorder=True,
                horizontalSpacing="sm",
                verticalSpacing="xs",
                children=[
                    dmc.TableThead(
                        dmc.TableTr(
                            [
                                dmc.TableTh("Date"),
                                dmc.TableTh("Client"),
                                dmc.TableTh("Type"),
                                dmc.TableTh("Invoice / Ref #"),
                                dmc.TableTh("Gross"),
                                dmc.TableTh("Fee"),
                                dmc.TableTh("Net"),
                                dmc.TableTh("Status"),
                            ]
                        )
                    ),
                    dmc.TableTbody(ledger_rows),
                ],
            ),
        )
    else:
        ledger_table = _empty_panel_note(
            "Your transactions ledger is ready",
            "Sync your Upwork account finances or upload an invoice PDF or Transaction History sheet, then click Download CSV anytime for your accountant.",
        )

    ledger_card = dmc.Card(
        className="up-card up-card-accent",
        radius="md",
        padding="lg",
        withBorder=True,
        children=dmc.Stack(
            gap="sm",
            children=[
                dmc.Group(
                    justify="space-between",
                    align="center",
                    wrap="wrap",
                    gap="sm",
                    children=[
                        dmc.Stack(
                            gap=2,
                            children=[
                                dmc.Title("Transactions & Invoices Ledger", order=4),
                                dmc.Text(
                                    "Every recorded invoice, payment, Upwork service fee, and payout ready for your accountant",
                                    size="xs",
                                    className="up-muted",
                                ),
                            ],
                        ),
                        dmc.Group(
                            gap="xs",
                            align="center",
                            wrap="nowrap",
                            children=[
                                dmc.Badge(
                                    f"{inv['transaction_count']:,} entries",
                                    color="upworkGreen",
                                    variant="light",
                                    radius="sm",
                                    style={"flexShrink": 0},
                                ),
                                dmc.Button(
                                    "Download CSV",
                                    id="upwork-download-csv-btn",
                                    color="upworkGreen",
                                    variant="filled",
                                    size="xs",
                                    radius="md",
                                    className="up-no-print",
                                ),
                            ],
                        ),
                    ],
                ),
                ledger_table,
            ],
        ),
    )

    return dmc.Stack(
        gap="lg",
        children=[
            kpis,
            monthly_card,
            client_rollup_card,
            ledger_card,
        ],
    )


def _build_all_panels(payload: dict[str, Any]) -> tuple[Any, Any, Any, Any, Any, Any, Any]:
    starter_banner = (
        html.Div()
        if payload.get("has_real_data")
        else dmc.Alert(
            color="upworkGreen",
            variant="light",
            radius="md",
            title="Your report is ready for your numbers",
            children=dmc.Text(
                "This page is showing a clean starter view. Ask your Upwork Copilot to sync your profile, "
                "check recent proposals, or upload an Upwork Transaction History file, then click Refresh.",
                size="sm",
            ),
        )
    )
    return (
        starter_banner,
        _build_overview_tab(payload),
        _build_proposals_tab(payload),
        _build_clients_tab(payload),
        _build_competitors_tab(payload),
        _build_page_tab(payload),
        _build_invoices_tab(payload),
    )


def build_report_layout(payload: dict[str, Any], initial_tab: str = "overview") -> Any:
    """Build the full DMC MantineProvider + AppShell multi-tab Upwork report layout."""
    tab_val = normalize_tab_name(initial_tab)
    ov = payload["overview"]
    starter_banner, p_overview, p_proposals, p_clients, p_comp, p_page, p_invoices = _build_all_panels(payload)

    return dmc.MantineProvider(
        id="upwork-mantine-provider",
        defaultColorScheme="dark",
        forceColorScheme="dark",
        theme={
            "primaryColor": "upworkGreen",
            "primaryShade": {"light": 6, "dark": 6},
            "fontFamily": 'Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif',
            "defaultRadius": "md",
            "colors": {
                "upworkGreen": UPWORK_GREEN_SCALE,
                "dark": UPWORK_DARK_SCALE,
            },
        },
        children=[
            dcc.Location(id="upwork-url", refresh=False),
            dcc.Download(id="upwork-transactions-csv-download"),
            html.Div(id="upwork-print-sink", style={"display": "none"}),
            dmc.AppShell(
                className="up-shell",
                header={"height": 72},
                padding="md",
                children=[
                    dmc.AppShellHeader(
                        className="up-header",
                        px="md",
                        children=dmc.Container(
                            size="xl",
                            h="100%",
                            px=0,
                            children=dmc.Group(
                                h="100%",
                                justify="space-between",
                                align="center",
                                wrap="nowrap",
                                children=[
                                    dmc.Group(
                                        gap="sm",
                                        align="center",
                                        wrap="nowrap",
                                        children=[
                                            html.Div("Up", className="up-brand-mark"),
                                            dmc.Stack(
                                                gap=0,
                                                children=[
                                                    dmc.Group(
                                                        gap="xs",
                                                        align="center",
                                                        children=[
                                                            dmc.Title("Upwork Performance Report", order=4),
                                                            (
                                                                dmc.Badge(
                                                                    ov["freelancer_name"],
                                                                    color="upworkGreen",
                                                                    variant="light",
                                                                    size="sm",
                                                                    visibleFrom="sm",
                                                                )
                                                                if ov["freelancer_name"] != "Your Upwork Account"
                                                                else html.Div()
                                                            ),
                                                        ],
                                                    ),
                                                    dmc.Text(
                                                        payload["generated_label"],
                                                        id="upwork-updated-label",
                                                        size="xs",
                                                        className="up-muted",
                                                    ),
                                                ],
                                            ),
                                        ],
                                    ),
                                    dmc.Group(
                                        gap="xs",
                                        align="center",
                                        className="up-no-print",
                                        wrap="nowrap",
                                        children=[
                                            dmc.Button(
                                                "Refresh",
                                                id="upwork-refresh-btn",
                                                variant="subtle",
                                                color="upworkGreen",
                                                size="xs",
                                                radius="md",
                                            ),
                                            dmc.SegmentedControl(
                                                id="upwork-theme-toggle",
                                                value="dark",
                                                size="xs",
                                                radius="md",
                                                color="upworkGreen",
                                                data=[
                                                    {"label": "Dark", "value": "dark"},
                                                    {"label": "Light", "value": "light"},
                                                ],
                                            ),
                                            dmc.Button(
                                                "Save / Print Report",
                                                id="upwork-print-btn",
                                                color="upworkGreen",
                                                variant="filled",
                                                size="xs",
                                                radius="md",
                                            ),
                                        ],
                                    ),
                                ],
                            ),
                        ),
                    ),
                    dmc.AppShellMain(
                        children=dmc.Container(
                            size="xl",
                            py="md",
                            px=0,
                            children=dmc.Stack(
                                gap="md",
                                children=[
                                    html.Div(starter_banner, id="upwork-starter-banner"),
                                    dmc.Tabs(
                                        id="upwork-tabs",
                                        value=tab_val,
                                        color="upworkGreen",
                                        variant="pills",
                                        radius="md",
                                        children=[
                                            dmc.TabsList(
                                                className="up-tab-list up-no-print",
                                                mb="md",
                                                children=[
                                                    dmc.TabsTab("Overview", value="overview"),
                                                    dmc.TabsTab("Proposals & Connects", value="proposals"),
                                                    dmc.TabsTab("Clients & Income", value="clients"),
                                                    dmc.TabsTab("Top Freelancers & Rates", value="competitors"),
                                                    dmc.TabsTab("Your Upwork Page", value="page"),
                                                    dmc.TabsTab("Invoices & Transactions", value="invoices"),
                                                ],
                                            ),
                                            dmc.TabsPanel(p_overview, id="upwork-panel-overview", value="overview"),
                                            dmc.TabsPanel(p_proposals, id="upwork-panel-proposals", value="proposals"),
                                            dmc.TabsPanel(p_clients, id="upwork-panel-clients", value="clients"),
                                            dmc.TabsPanel(p_comp, id="upwork-panel-competitors", value="competitors"),
                                            dmc.TabsPanel(p_page, id="upwork-panel-page", value="page"),
                                            dmc.TabsPanel(p_invoices, id="upwork-panel-invoices", value="invoices"),
                                        ],
                                    ),
                                    dmc.Divider(my="sm"),
                                    dmc.Group(
                                        justify="space-between",
                                        align="center",
                                        wrap="wrap",
                                        children=[
                                            dmc.Text(
                                                "Prepared by your Upwork Copilot. Numbers stay private to this link.",
                                                size="xs",
                                                className="up-muted",
                                            ),
                                            dmc.Text(
                                                "Tip: Use Save / Print Report to keep a clean copy.",
                                                size="xs",
                                                className="up-muted up-no-print",
                                            ),
                                        ],
                                    ),
                                ],
                            ),
                        )
                    ),
                ],
            ),
        ],
    )


def create_dash_app(
    token: str,
    db_path: str | None = None,
    state_file: str | None = None,
    activity_tracker: dict[str, float] | None = None,
) -> dash.Dash:
    """Create the token-guarded Dash + DMC analytics report application."""
    if not token or "/" in token or len(token) < 8:
        raise ValueError("A strong URL-safe report access token is required.")

    prefix = f"/r/{token}/"
    exact_no_slash = f"/r/{token}"
    health_path = f"/r/{token}/_health"
    touch_path = f"/r/{token}/_touch"

    app = dash.Dash(
        __name__,
        url_base_pathname=prefix,
        suppress_callback_exceptions=True,
        title="Your Upwork Report",
        update_title=None,
    )
    app.index_string = _INDEX_STRING
    server = app.server
    server.config["PROPAGATE_EXCEPTIONS"] = False

    def _record_activity() -> None:
        now_mono = time.monotonic()
        if activity_tracker is not None:
            activity_tracker["last_access"] = now_mono
        if state_file:
            _touch_state_timestamp(Path(state_file))

    @server.before_request
    def _enforce_private_token() -> None:
        path = request.path or "/"
        authorized = False
        if path == exact_no_slash:
            authorized = True
        elif path.startswith("/r/"):
            rest = path[3:]
            candidate = rest.split("/", 1)[0]
            if hmac.compare_digest(candidate, token):
                authorized = True
        if not authorized:
            abort(404)

        if path == health_path and request.args.get("probe") == "1":
            return None
        _record_activity()
        return None

    @server.after_request
    def _apply_privacy_headers(resp: Any) -> Any:
        resp.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        resp.headers["Cache-Control"] = "no-store, private"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        return resp

    @server.route(exact_no_slash)
    def _serve_no_trailing_slash() -> Any:
        return app.index()

    @server.route(health_path)
    def _serve_health() -> Any:
        return jsonify({"ok": True})

    @server.route(touch_path, methods=["GET", "POST"])
    def _serve_touch() -> Any:
        _record_activity()
        return jsonify({"ok": True})

    @server.errorhandler(404)
    def _handle_404(_err: Any) -> Any:
        resp = make_response(_NOT_FOUND_HTML, 404)
        resp.headers["Content-Type"] = "text/html; charset=utf-8"
        return resp

    @server.errorhandler(500)
    def _handle_500(_err: Any) -> Any:
        resp = make_response(_NOT_FOUND_HTML.replace("404", "Oops").replace("Page not found", "Report temporarily unavailable"), 500)
        resp.headers["Content-Type"] = "text/html; charset=utf-8"
        return resp

    def _dynamic_layout() -> Any:
        payload = load_report_payload(db_path=db_path)
        return build_report_layout(payload, initial_tab="overview")

    app.layout = _dynamic_layout

    # 1-click Dark / Light toggle (clientside for instant response with zero flicker)
    app.clientside_callback(
        """
        function(scheme) {
            var next = (scheme === 'light') ? 'light' : 'dark';
            try {
                document.documentElement.setAttribute('data-mantine-color-scheme', next);
                document.documentElement.setAttribute('data-upwork-scheme', next);
            } catch (e) {}
            return next;
        }
        """,
        Output("upwork-mantine-provider", "forceColorScheme"),
        Input("upwork-theme-toggle", "value"),
    )

    # Save / Print Report button
    app.clientside_callback(
        """
        function(n_clicks) {
            if (n_clicks && n_clicks > 0) {
                try { window.print(); } catch (e) {}
            }
            return '';
        }
        """,
        Output("upwork-print-sink", "children"),
        Input("upwork-print-btn", "n_clicks"),
        prevent_initial_call=True,
    )

    # Sync initial tab from ?tab=... query parameter on load
    @app.callback(
        Output("upwork-tabs", "value"),
        Input("upwork-url", "search"),
        State("upwork-tabs", "value"),
    )
    def _sync_focus_tab(search: str | None, current: str | None) -> str:
        if search:
            qs = parse_qs(search.lstrip("?"))
            raw_tab = (qs.get("tab") or [""])[0]
            if raw_tab:
                return normalize_tab_name(raw_tab)
        return normalize_tab_name(current)

    # Live data refresh button re-reads upwork.db without restarting the server
    @app.callback(
        Output("upwork-starter-banner", "children"),
        Output("upwork-panel-overview", "children"),
        Output("upwork-panel-proposals", "children"),
        Output("upwork-panel-clients", "children"),
        Output("upwork-panel-competitors", "children"),
        Output("upwork-panel-page", "children"),
        Output("upwork-panel-invoices", "children"),
        Output("upwork-updated-label", "children"),
        Input("upwork-refresh-btn", "n_clicks"),
        prevent_initial_call=True,
    )
    def _refresh_live_data(_n_clicks: int | None) -> tuple[Any, ...]:
        payload = load_report_payload(db_path=db_path)
        panels = _build_all_panels(payload)
        return (*panels, payload["generated_label"])

    # 1-Click Download CSV for Invoices & Transactions tab
    @app.callback(
        Output("upwork-transactions-csv-download", "data"),
        Input("upwork-download-csv-btn", "n_clicks"),
        prevent_initial_call=True,
    )
    def _download_transactions_csv(n_clicks: int | None) -> Any:
        if not n_clicks:
            return dash.no_update
        payload = load_report_payload(db_path=db_path)
        csv_text = build_transactions_csv_from_payload(payload)
        stamp = datetime.now(UTC).strftime("%Y%m%d")
        return dcc.send_string(csv_text, f"upwork-transactions-{stamp}.csv")

    return app


def _touch_state_timestamp(state_path: Path) -> None:
    """Best-effort update of last_access_at in workspace/.report_server.json."""
    try:
        if not state_path.is_file():
            return
        data = json.loads(state_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return
        now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        data["last_access_at"] = now_iso
        tmp = state_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        with contextlib.suppress(OSError):
            os.chmod(tmp, 0o600)
        os.replace(tmp, state_path)
    except Exception as exc:
        logger.debug("State touch failed: %s", exc)


_TUNNEL_PID_TOKENS: tuple[str, ...] = ("cloudflared", "ssh", "serveo", "localhost.run")


def _is_zombie_pid(pid: int) -> bool:
    """Return True when the Linux process table marks pid as a zombie/dead state."""
    proc_stat = Path(f"/proc/{pid}/stat")
    if not proc_stat.is_file():
        return False
    try:
        raw = proc_stat.read_text(encoding="utf-8", errors="ignore")
        rparen = raw.rfind(")")
        if rparen != -1:
            after = raw[rparen + 1 :].strip()
            return bool(after and after[0] in ("Z", "X"))
    except OSError:
        return False
    return False


def _terminate_pid(pid: Any, expected_tokens: tuple[str, ...] = _TUNNEL_PID_TOKENS) -> bool:
    """Safely terminate a verified sibling tunnel process by PID."""
    if not isinstance(pid, int) or pid <= 1:
        return False
    if Path("/proc").is_dir():
        if _is_zombie_pid(pid):
            return False
        proc_cmd = Path(f"/proc/{pid}/cmdline")
        if not proc_cmd.is_file():
            return False
        try:
            low = proc_cmd.read_bytes().decode("utf-8", errors="ignore").replace("\x00", " ").lower()
        except OSError:
            return False
        if not any(tok.lower() in low for tok in expected_tokens):
            return False
    with contextlib.suppress(OSError):
        os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        if _is_zombie_pid(pid):
            return True
        try:
            os.kill(pid, 0)
        except OSError:
            return True
        time.sleep(0.05)
    with contextlib.suppress(OSError):
        os.kill(pid, signal.SIGKILL)
    return True


def _cleanup_on_idle(state_file: str | None) -> None:
    """Terminate sibling tunnel process (if still active) and remove state file on idle shutdown."""
    if not state_file:
        return
    state_path = Path(state_file)
    try:
        if state_path.is_file():
            data = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("pid") == os.getpid():
                _terminate_pid(data.get("tunnel_pid"), _TUNNEL_PID_TOKENS)
                state_path.unlink(missing_ok=True)
    except Exception as exc:
        logger.debug("Idle cleanup failed: %s", exc)


def _start_idle_watchdog(
    activity_tracker: dict[str, float],
    idle_seconds: int,
    state_file: str | None,
) -> threading.Thread:
    timeout = max(60, int(idle_seconds))

    def _watch() -> None:
        while True:
            time.sleep(min(30, max(5, timeout // 10)))
            idle_for = time.monotonic() - activity_tracker.get("last_access", time.monotonic())
            if idle_for >= timeout:
                _cleanup_on_idle(state_file)
                os._exit(0)

    thread = threading.Thread(target=_watch, name="upwork-report-idle-watchdog", daemon=True)
    thread.start()
    return thread


def run_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8050,
    token: str,
    db_path: str | None = None,
    state_file: str | None = None,
    idle_seconds: int = 7200,
) -> None:
    """Run the token-guarded Dash server bound strictly to loopback with an idle watchdog."""
    bind_host = "127.0.0.1" if host not in ("127.0.0.1", "::1") else host
    activity_tracker: dict[str, float] = {"last_access": time.monotonic()}

    # Silence noisy Werkzeug request banners to keep logs compact and token-safe.
    logging.getLogger("werkzeug").setLevel(logging.ERROR)

    def _handle_stop(_signum: int, _frame: Any) -> None:
        _cleanup_on_idle(state_file)
        os._exit(0)

    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)

    app = create_dash_app(
        token=token,
        db_path=db_path,
        state_file=state_file,
        activity_tracker=activity_tracker,
    )
    _start_idle_watchdog(activity_tracker, idle_seconds=idle_seconds, state_file=state_file)

    app.run(
        host=bind_host,
        port=int(port),
        debug=False,
        use_reloader=False,
    )


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the private Upwork analytics report server.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--db-path", default="")
    parser.add_argument("--state-file", default="")
    parser.add_argument("--idle-seconds", type=int, default=7200)
    args = parser.parse_args(argv)

    token = os.environ.get("UPWORK_REPORT_TOKEN", "").strip()
    if not token:
        sys.stderr.write("Missing UPWORK_REPORT_TOKEN environment variable.\n")
        return 2

    run_server(
        host=args.host,
        port=args.port,
        token=token,
        db_path=args.db_path or None,
        state_file=args.state_file or None,
        idle_seconds=args.idle_seconds,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
