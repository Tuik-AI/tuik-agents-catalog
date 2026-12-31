"""SQLite + JSON workspace state for lead-sourcing-agent.

Stores:
- Up to 3 ICP profiles with an explicit Active Focus slot and bounded learnings (max 12 x 240 chars)
- Lightweight targeting normalization (size language -> standard headcount bands)
- Active sourced/enriched lead & company list per Slack thread/chat
- Identity cache (email 180d, phone 90d, person/company profile 365d) so repeat lookups cost $0
- Daily USD spend ledger for treg.to budget enforcement
"""
from __future__ import annotations

from datetime import datetime, UTC
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from typing import Any

from ls_http_utils import get_env_var, normalize_domain, sanitize_untrusted_text

PROFILE_DIR = Path(__file__).resolve().parents[2]
WORKSPACE_DIR = PROFILE_DIR / "workspace"
DB_PATH = WORKSPACE_DIR / "sourcing.db"

MAX_ICP_SLOTS = 3
MAX_LEARNINGS = 12
MAX_LEARNING_CHARS = 600
MAX_GOLDEN_EXAMPLES = 15
MAX_DISQUALIFIERS = 25
MAX_INTENT_CLUSTERS = 16
DEFAULT_DAILY_CAP_USD = 0.0

TTL_EMAIL_SEC = 180 * 86400
TTL_PHONE_SEC = 90 * 86400
TTL_PROFILE_SEC = 365 * 86400

_SIZE_SYNONYMS: dict[str, list[str]] = {
    "micro": ["1-10"],
    "early-stage": ["1-10", "11-50"],
    "early stage": ["1-10", "11-50"],
    "seed": ["1-10", "11-50"],
    "startup": ["1-10", "11-50", "51-200"],
    "startups": ["1-10", "11-50", "51-200"],
    "small": ["11-50", "51-200"],
    "smb": ["11-50", "51-200"],
    "mid-market": ["51-200", "201-500", "501-1000"],
    "mid market": ["51-200", "201-500", "501-1000"],
    "midsize": ["51-200", "201-500"],
    "growth": ["51-200", "201-500"],
    "enterprise": ["1001-5000", "5001-10000", "10001+"],
    "large": ["1001-5000", "5001-10000", "10001+"],
}

_TITLE_EXPANSIONS: dict[str, str] = {
    "cro": "Chief Revenue Officer",
    "cmo": "Chief Marketing Officer",
    "cto": "Chief Technology Officer",
    "cfo": "Chief Financial Officer",
    "ceo": "Chief Executive Officer",
    "coo": "Chief Operating Officer",
    "ciso": "Chief Information Security Officer",
    "vp sales": "VP of Sales",
    "vp marketing": "VP of Marketing",
    "vp ops": "VP of Operations",
    "revops": "Revenue Operations",
}


def _db_path() -> Path:
    override = os.environ.get("LEAD_SOURCING_DB_PATH", "").strip()
    return Path(override) if override else DB_PATH


def _connect() -> sqlite3.Connection:
    p = _db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    _init_schema(conn)
    return conn


def _ensure_columns(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
    existing = {str(r["name"]) for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    for col_name, col_ddl in columns.items():
        if col_name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_ddl}")


def _init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS icp_profiles (
            slot_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 0,
            source_type TEXT DEFAULT 'manual',
            source_ref TEXT DEFAULT '',
            summary TEXT DEFAULT '',
            target_titles TEXT DEFAULT '[]',
            adjacent_titles TEXT DEFAULT '[]',
            industries TEXT DEFAULT '[]',
            headcount_bands TEXT DEFAULT '[]',
            geos TEXT DEFAULT '[]',
            exclusions TEXT DEFAULT '[]',
            pain_points TEXT DEFAULT '[]',
            learnings TEXT DEFAULT '[]',
            intent_clusters TEXT DEFAULT '[]',
            golden_examples TEXT DEFAULT '[]',
            disqualifiers TEXT DEFAULT '[]',
            languages TEXT DEFAULT '[]',
            playbook_md TEXT DEFAULT '',
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS active_lists (
            thread_key TEXT PRIMARY KEY,
            list_name TEXT NOT NULL,
            list_kind TEXT NOT NULL,
            source_query TEXT DEFAULT '',
            rows_json TEXT NOT NULL,
            chat_id TEXT DEFAULT '',
            delivered_via TEXT DEFAULT '',
            updated_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS seen_leads (
            lead_key TEXT PRIMARY KEY,
            platform TEXT DEFAULT '',
            post_url TEXT DEFAULT '',
            profile_url TEXT DEFAULT '',
            author_name TEXT DEFAULT '',
            icp_slot TEXT DEFAULT '',
            verdict TEXT DEFAULT '',
            first_seen_at REAL NOT NULL,
            last_seen_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS identity_cache (
            cache_key TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            expires_at REAL NOT NULL,
            updated_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS spend_ledger (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            day_utc TEXT NOT NULL,
            endpoint TEXT NOT NULL,
            estimated_usd REAL NOT NULL DEFAULT 0.0,
            actual_usd REAL NOT NULL DEFAULT 0.0,
            thread_key TEXT DEFAULT '',
            created_at REAL NOT NULL
        );
        """
    )
    _ensure_columns(
        conn,
        "icp_profiles",
        {
            "intent_clusters": "TEXT DEFAULT '[]'",
            "golden_examples": "TEXT DEFAULT '[]'",
            "disqualifiers": "TEXT DEFAULT '[]'",
            "languages": "TEXT DEFAULT '[]'",
            "playbook_md": "TEXT DEFAULT ''",
        },
    )
    _ensure_columns(
        conn,
        "active_lists",
        {
            "chat_id": "TEXT DEFAULT ''",
            "delivered_via": "TEXT DEFAULT ''",
        },
    )
    conn.commit()


def _utc_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today_utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def normalize_headcount_bands(raw_sizes: list[str] | str | None) -> list[str]:
    if not raw_sizes:
        return []
    items = [raw_sizes] if isinstance(raw_sizes, str) else list(raw_sizes)
    out: list[str] = []
    for item in items:
        s = str(item or "").strip()
        if not s:
            continue
        low = s.lower()
        if low in _SIZE_SYNONYMS:
            for band in _SIZE_SYNONYMS[low]:
                if band not in out:
                    out.append(band)
        elif re.match(r"^\d+\s*[-\u2013]\s*\d+$", s) or s.endswith("+"):
            clean = s.replace("\u2013", "-").replace(" ", "")
            if clean not in out:
                out.append(clean)
        else:
            matched = False
            for k, bands in _SIZE_SYNONYMS.items():
                if k in low:
                    for band in bands:
                        if band not in out:
                            out.append(band)
                    matched = True
            if not matched and s not in out:
                out.append(s)
    return out


def normalize_titles(raw_titles: list[str] | str | None) -> list[str]:
    if not raw_titles:
        return []
    items = [raw_titles] if isinstance(raw_titles, str) else list(raw_titles)
    out: list[str] = []
    for t in items:
        clean = " ".join(str(t or "").split()).strip()
        if not clean:
            continue
        if clean not in out:
            out.append(clean)
        expanded = _TITLE_EXPANSIONS.get(clean.lower())
        if expanded and expanded not in out:
            out.append(expanded)
    return out


def _json_list(val: Any) -> list[Any]:
    if isinstance(val, list):
        return val
    if isinstance(val, str) and val.strip():
        try:
            parsed = json.loads(val)
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []
    return []


def _clean_query_list(items: Any) -> list[str]:
    return [sanitize_untrusted_text(str(q).strip(), 160) for q in (items or []) if str(q).strip()][:6]


def _normalize_single_cluster(item: dict[str, Any], seen: set[str]) -> dict[str, Any] | None:
    name = sanitize_untrusted_text(str(item.get("name") or "").strip(), 80)
    if not name or name.lower() in seen:
        return None
    seen.add(name.lower())
    desc = sanitize_untrusted_text(str(item.get("description") or "").strip(), 260)
    generic_q = _clean_query_list(item.get("queries"))
    x_q = _clean_query_list(item.get("x_queries")) or list(generic_q)
    li_q = _clean_query_list(item.get("linkedin_queries")) or list(generic_q)
    plats = [
        str(p).strip().lower()
        for p in (item.get("platforms") or ["x", "linkedin"])
        if str(p).strip().lower() in {"x", "linkedin"}
    ] or ["x", "linkedin"]
    return {"name": name, "description": desc, "x_queries": x_q, "linkedin_queries": li_q, "platforms": plats}


def _normalize_intent_clusters(raw: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if not raw:
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        cluster = _normalize_single_cluster(item, seen)
        if cluster is not None:
            out.append(cluster)
            if len(out) >= MAX_INTENT_CLUSTERS:
                break
    return out


def _normalize_golden_examples(raw: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if not raw:
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw:
        if isinstance(item, str) and item.strip():
            item = {"name": "", "url": "", "why_great": item.strip()}
        if not isinstance(item, dict):
            continue
        name = sanitize_untrusted_text(str(item.get("name") or "").strip(), 100)
        url = str(item.get("url") or item.get("post_url") or item.get("profile_url") or "").strip()[:300]
        why = sanitize_untrusted_text(str(item.get("why_great") or item.get("reason") or "").strip(), 320)
        if not (name or url or why):
            continue
        key = (url or f"{name}|{why[:80]}").lower()
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "name": name,
            "url": url,
            "why_great": why,
            "added_at": str(item.get("added_at") or _utc_iso()),
        })
    return out[-MAX_GOLDEN_EXAMPLES:]


MAX_BRIEF_CHARS = 65536


def _row_to_icp(row: sqlite3.Row) -> dict[str, Any]:
    keys = set(row.keys())
    brief = str(row["playbook_md"] or "") if "playbook_md" in keys else ""
    return {
        "slot_id": row["slot_id"],
        "name": row["name"],
        "is_active": bool(row["is_active"]),
        "source_type": row["source_type"],
        "source_ref": row["source_ref"],
        "summary": row["summary"],
        "target_titles": _json_list(row["target_titles"]),
        "adjacent_titles": _json_list(row["adjacent_titles"]),
        "industries": _json_list(row["industries"]),
        "headcount_bands": _json_list(row["headcount_bands"]),
        "geos": _json_list(row["geos"]),
        "exclusions": _json_list(row["exclusions"]),
        "pain_points": _json_list(row["pain_points"]),
        "learnings": _json_list(row["learnings"]),
        "intent_clusters": _json_list(row["intent_clusters"]) if "intent_clusters" in keys else [],
        "golden_examples": _json_list(row["golden_examples"]) if "golden_examples" in keys else [],
        "disqualifiers": _json_list(row["disqualifiers"]) if "disqualifiers" in keys else [],
        "languages": _json_list(row["languages"]) if "languages" in keys else [],
        "has_brief": bool(brief),
        "brief_chars": len(brief),
        "updated_at": row["updated_at"],
    }


def list_icps() -> dict[str, Any]:
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM icp_profiles ORDER BY slot_id").fetchall()
        icps = [_row_to_icp(r) for r in rows]
    active = next((i for i in icps if i["is_active"]), icps[0] if icps else None)
    return {
        "ok": True,
        "count": len(icps),
        "max_slots": MAX_ICP_SLOTS,
        "active_slot_id": active["slot_id"] if active else None,
        "active_icp": active,
        "icps": icps,
    }


def _clean_str_list(values: list[str] | None, fallback: list[str]) -> list[str]:
    src = values if values is not None else fallback
    return [str(x).strip() for x in src if str(x).strip()]


def _clean_sanitized_list(values: list[str] | None, fallback: list[str], max_len: int, limit: int | None = None) -> list[str]:
    src = values if values is not None else fallback
    items = [sanitize_untrusted_text(str(x), max_len) for x in src if str(x).strip()]
    return items[:limit] if limit is not None else items


def _resolve_target_icp_slot(existing_by_id: dict[str, dict[str, Any]], slot_id: str, name: str) -> str:
    target_slot = (slot_id or "").strip().lower()
    if target_slot:
        return target_slot
    norm_name = " ".join((name or "").lower().split())
    matched = next(
        (s["slot_id"] for s in existing_by_id.values() if norm_name and s["name"].lower() == norm_name),
        "",
    )
    if matched:
        return matched
    for idx in range(1, MAX_ICP_SLOTS + 1):
        cand = f"icp_{idx}"
        if cand not in existing_by_id:
            return cand
    return ""


def _build_icp_upsert_params(
    target_slot: str,
    active_flag: int,
    prev: dict[str, Any],
    prev_brief: str,
    *,
    name: str,
    source_type: str,
    source_ref: str,
    summary: str,
    target_titles: list[str] | None,
    adjacent_titles: list[str] | None,
    industries: list[str] | None,
    headcount_bands: list[str] | None,
    geos: list[str] | None,
    exclusions: list[str] | None,
    pain_points: list[str] | None,
    intent_clusters: list[dict[str, Any]] | None,
    golden_examples: list[dict[str, Any]] | None,
    disqualifiers: list[str] | None,
    languages: list[str] | None,
    brief: str | None,
) -> tuple[Any, ...]:
    final_name = sanitize_untrusted_text(name or prev.get("name") or f"ICP {target_slot}", 80)
    final_summary = sanitize_untrusted_text(summary or prev.get("summary") or "", 700)
    final_titles = normalize_titles(target_titles) if target_titles is not None else prev.get("target_titles", [])
    final_adj = normalize_titles(adjacent_titles) if adjacent_titles is not None else prev.get("adjacent_titles", [])
    final_ind = _clean_str_list(industries, prev.get("industries", []))
    final_hc = normalize_headcount_bands(headcount_bands) if headcount_bands is not None else prev.get("headcount_bands", [])
    final_geos = _clean_str_list(geos, prev.get("geos", []))
    final_excl = _clean_str_list(exclusions, prev.get("exclusions", []))
    final_pain = _clean_sanitized_list(pain_points, prev.get("pain_points", []), 220)
    final_clusters = _normalize_intent_clusters(intent_clusters) if intent_clusters is not None else prev.get("intent_clusters", [])
    final_examples = _normalize_golden_examples(golden_examples) if golden_examples is not None else prev.get("golden_examples", [])
    final_disq = _clean_sanitized_list(disqualifiers, prev.get("disqualifiers", []), 240, MAX_DISQUALIFIERS)
    final_langs = [s.lower()[:10] for s in _clean_str_list(languages, prev.get("languages", []))]
    final_brief = (
        str(brief).replace("\x00", "").strip()[:MAX_BRIEF_CHARS]
        if brief is not None
        else prev_brief
    )
    return (
        target_slot,
        final_name,
        active_flag,
        source_type or prev.get("source_type", "manual"),
        sanitize_untrusted_text(source_ref or prev.get("source_ref", ""), 160),
        final_summary,
        json.dumps(final_titles),
        json.dumps(final_adj),
        json.dumps(final_ind),
        json.dumps(final_hc),
        json.dumps(final_geos),
        json.dumps(final_excl),
        json.dumps(final_pain),
        json.dumps(prev.get("learnings", [])),
        json.dumps(final_clusters, ensure_ascii=False),
        json.dumps(final_examples, ensure_ascii=False),
        json.dumps(final_disq, ensure_ascii=False),
        json.dumps(final_langs, ensure_ascii=False),
        final_brief,
        _utc_iso(),
    )


def upsert_icp(
    *,
    slot_id: str = "",
    name: str = "",
    source_type: str = "manual",
    source_ref: str = "",
    summary: str = "",
    target_titles: list[str] | None = None,
    adjacent_titles: list[str] | None = None,
    industries: list[str] | None = None,
    headcount_bands: list[str] | None = None,
    geos: list[str] | None = None,
    exclusions: list[str] | None = None,
    pain_points: list[str] | None = None,
    intent_clusters: list[dict[str, Any]] | None = None,
    golden_examples: list[dict[str, Any]] | None = None,
    disqualifiers: list[str] | None = None,
    languages: list[str] | None = None,
    brief: str | None = None,
    set_active: bool = True,
) -> dict[str, Any]:
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM icp_profiles ORDER BY slot_id").fetchall()
        existing_by_id = {r["slot_id"]: _row_to_icp(r) for r in rows}
        prev_brief_by_id = {r["slot_id"]: str(r["playbook_md"] or "") for r in rows}

        target_slot = _resolve_target_icp_slot(existing_by_id, slot_id, name)
        if target_slot not in existing_by_id and len(existing_by_id) >= MAX_ICP_SLOTS:
            return {
                "ok": False,
                "error": f"You already have {MAX_ICP_SLOTS} ICP slots saved. Update or delete one slot first.",
                "icps": list(existing_by_id.values()),
            }

        prev = existing_by_id.get(target_slot, {})
        if set_active or not existing_by_id:
            conn.execute("UPDATE icp_profiles SET is_active = 0")
            active_flag = 1
        else:
            active_flag = 1 if prev.get("is_active") else 0

        params = _build_icp_upsert_params(
            target_slot,
            active_flag,
            prev,
            prev_brief_by_id.get(target_slot, ""),
            name=name,
            source_type=source_type,
            source_ref=source_ref,
            summary=summary,
            target_titles=target_titles,
            adjacent_titles=adjacent_titles,
            industries=industries,
            headcount_bands=headcount_bands,
            geos=geos,
            exclusions=exclusions,
            pain_points=pain_points,
            intent_clusters=intent_clusters,
            golden_examples=golden_examples,
            disqualifiers=disqualifiers,
            languages=languages,
            brief=brief,
        )
        conn.execute(
            """
            INSERT INTO icp_profiles (
                slot_id, name, is_active, source_type, source_ref, summary,
                target_titles, adjacent_titles, industries, headcount_bands,
                geos, exclusions, pain_points, learnings,
                intent_clusters, golden_examples, disqualifiers, languages,
                playbook_md, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(slot_id) DO UPDATE SET
                name=excluded.name,
                is_active=excluded.is_active,
                source_type=excluded.source_type,
                source_ref=excluded.source_ref,
                summary=excluded.summary,
                target_titles=excluded.target_titles,
                adjacent_titles=excluded.adjacent_titles,
                industries=excluded.industries,
                headcount_bands=excluded.headcount_bands,
                geos=excluded.geos,
                exclusions=excluded.exclusions,
                pain_points=excluded.pain_points,
                learnings=excluded.learnings,
                intent_clusters=excluded.intent_clusters,
                golden_examples=excluded.golden_examples,
                disqualifiers=excluded.disqualifiers,
                languages=excluded.languages,
                playbook_md=excluded.playbook_md,
                updated_at=excluded.updated_at
            """,
            params,
        )
        conn.commit()
    return {"ok": True, "slot_id": target_slot, **list_icps()}


def get_icp_brief(slot_id: str = "") -> dict[str, Any]:
    """Return the verbatim saved brief/notes (up to 64 KB) for an ICP slot."""
    with _connect() as conn:
        row = (
            conn.execute("SELECT slot_id, name, playbook_md FROM icp_profiles WHERE slot_id = ?", (slot_id.strip().lower(),)).fetchone()
            if slot_id
            else conn.execute("SELECT slot_id, name, playbook_md FROM icp_profiles WHERE is_active = 1 LIMIT 1").fetchone()
        )
        if not row:
            return {"ok": False, "error": "No matching ICP slot saved yet."}
        brief = str(row["playbook_md"] or "")
    return {"ok": True, "slot_id": row["slot_id"], "name": row["name"], "has_brief": bool(brief), "brief_chars": len(brief), "brief": brief}


def switch_active_icp(slot_id: str) -> dict[str, Any]:
    sid = (slot_id or "").strip().lower()
    with _connect() as conn:
        row = conn.execute("SELECT slot_id FROM icp_profiles WHERE slot_id = ?", (sid,)).fetchone()
        if not row:
            return {"ok": False, "error": f"ICP slot '{sid}' does not exist."}
        conn.execute("UPDATE icp_profiles SET is_active = 0")
        conn.execute("UPDATE icp_profiles SET is_active = 1, updated_at = ? WHERE slot_id = ?", (_utc_iso(), sid))
        conn.commit()
    return list_icps()


def delete_icp(slot_id: str) -> dict[str, Any]:
    sid = (slot_id or "").strip().lower()
    with _connect() as conn:
        row = conn.execute("SELECT slot_id, is_active FROM icp_profiles WHERE slot_id = ?", (sid,)).fetchone()
        if not row:
            return {"ok": False, "error": f"ICP slot '{sid}' was not found."}
        conn.execute("DELETE FROM icp_profiles WHERE slot_id = ?", (sid,))
        if row["is_active"]:
            nxt = conn.execute("SELECT slot_id FROM icp_profiles ORDER BY slot_id LIMIT 1").fetchone()
            if nxt:
                conn.execute("UPDATE icp_profiles SET is_active = 1 WHERE slot_id = ?", (nxt["slot_id"],))
        conn.commit()
    return {"ok": True, "deleted": sid, **list_icps()}


def add_icp_learning(learning: str, slot_id: str = "") -> dict[str, Any]:
    clean = sanitize_untrusted_text(learning, MAX_LEARNING_CHARS)
    if not clean:
        return {"ok": False, "error": "Learning text cannot be empty."}
    with _connect() as conn:
        if slot_id:
            row = conn.execute("SELECT * FROM icp_profiles WHERE slot_id = ?", (slot_id.strip().lower(),)).fetchone()
        else:
            row = conn.execute("SELECT * FROM icp_profiles WHERE is_active = 1 LIMIT 1").fetchone()
        if not row:
            return {"ok": False, "error": "No active ICP profile saved yet."}
        learnings: list[str] = json.loads(row["learnings"] or "[]")
        low = clean.lower()
        learnings = [l for l in learnings if l.lower() != low]
        learnings.append(clean)
        learnings = learnings[-MAX_LEARNINGS:]
        conn.execute(
            "UPDATE icp_profiles SET learnings = ?, updated_at = ? WHERE slot_id = ?",
            (json.dumps(learnings), _utc_iso(), row["slot_id"]),
        )
        conn.commit()
    return {"ok": True, "slot_id": row["slot_id"], "learnings": learnings}


def forget_icp_learning(pattern: str, slot_id: str = "") -> dict[str, Any]:
    pat = (pattern or "").strip().lower()
    if not pat:
        return {"ok": False, "error": "Provide text to remove from learnings."}
    with _connect() as conn:
        if slot_id:
            row = conn.execute("SELECT * FROM icp_profiles WHERE slot_id = ?", (slot_id.strip().lower(),)).fetchone()
        else:
            row = conn.execute("SELECT * FROM icp_profiles WHERE is_active = 1 LIMIT 1").fetchone()
        if not row:
            return {"ok": False, "error": "No active ICP profile saved yet."}
        learnings: list[str] = json.loads(row["learnings"] or "[]")
        kept = [l for l in learnings if pat not in l.lower()]
        conn.execute(
            "UPDATE icp_profiles SET learnings = ?, updated_at = ? WHERE slot_id = ?",
            (json.dumps(kept), _utc_iso(), row["slot_id"]),
        )
        conn.commit()
    return {"ok": True, "slot_id": row["slot_id"], "removed_count": len(learnings) - len(kept), "learnings": kept}


def add_icp_golden_example(
    *,
    name: str = "",
    url: str = "",
    why_great: str = "",
    slot_id: str = "",
) -> dict[str, Any]:
    entry = _normalize_golden_examples([{"name": name, "url": url, "why_great": why_great}])
    if not entry:
        return {"ok": False, "error": "Provide at least a name, url, or why_great description for the golden example."}
    with _connect() as conn:
        row = (
            conn.execute("SELECT * FROM icp_profiles WHERE slot_id = ?", (slot_id.strip().lower(),)).fetchone()
            if slot_id
            else conn.execute("SELECT * FROM icp_profiles WHERE is_active = 1 LIMIT 1").fetchone()
        )
        if not row:
            return {"ok": False, "error": "No active ICP profile saved yet."}
        existing = _json_list(row["golden_examples"])
        merged = _normalize_golden_examples([*existing, *entry])
        conn.execute(
            "UPDATE icp_profiles SET golden_examples = ?, updated_at = ? WHERE slot_id = ?",
            (json.dumps(merged, ensure_ascii=False), _utc_iso(), row["slot_id"]),
        )
        conn.commit()
    return {"ok": True, "slot_id": row["slot_id"], "golden_examples": merged}


def add_icp_disqualifier(pattern: str, slot_id: str = "") -> dict[str, Any]:
    clean = sanitize_untrusted_text(pattern, 240)
    if not clean:
        return {"ok": False, "error": "Disqualifier text cannot be empty."}
    with _connect() as conn:
        row = (
            conn.execute("SELECT * FROM icp_profiles WHERE slot_id = ?", (slot_id.strip().lower(),)).fetchone()
            if slot_id
            else conn.execute("SELECT * FROM icp_profiles WHERE is_active = 1 LIMIT 1").fetchone()
        )
        if not row:
            return {"ok": False, "error": "No active ICP profile saved yet."}
        existing: list[str] = [str(x) for x in _json_list(row["disqualifiers"]) if str(x).strip()]
        existing = [x for x in existing if x.lower() != clean.lower()]
        existing.append(clean)
        existing = existing[-MAX_DISQUALIFIERS:]
        conn.execute(
            "UPDATE icp_profiles SET disqualifiers = ?, updated_at = ? WHERE slot_id = ?",
            (json.dumps(existing, ensure_ascii=False), _utc_iso(), row["slot_id"]),
        )
        conn.commit()
    return {"ok": True, "slot_id": row["slot_id"], "disqualifiers": existing}


def set_icp_intent_clusters(clusters: list[dict[str, Any]], *, slot_id: str = "", merge: bool = False) -> dict[str, Any]:
    norm = _normalize_intent_clusters(clusters)
    with _connect() as conn:
        row = (
            conn.execute("SELECT * FROM icp_profiles WHERE slot_id = ?", (slot_id.strip().lower(),)).fetchone()
            if slot_id
            else conn.execute("SELECT * FROM icp_profiles WHERE is_active = 1 LIMIT 1").fetchone()
        )
        if not row:
            return {"ok": False, "error": "No active ICP profile saved yet."}
        dropped: list[str] = []
        if merge:
            existing = _json_list(row["intent_clusters"])
            by_name: dict[str, dict[str, Any]] = {}
            # Put newly supplied/updated clusters first so merging never silently truncates them.
            for c in norm:
                by_name[c["name"].lower()] = c
            for c in existing:
                if isinstance(c, dict) and c.get("name"):
                    key = str(c["name"]).lower()
                    if key not in by_name:
                        by_name[key] = c
            ordered = list(by_name.values())
            final = ordered[:MAX_INTENT_CLUSTERS]
            dropped = [str(c.get("name") or "") for c in ordered[MAX_INTENT_CLUSTERS:]]
        else:
            final = norm
        conn.execute(
            "UPDATE icp_profiles SET intent_clusters = ?, updated_at = ? WHERE slot_id = ?",
            (json.dumps(final, ensure_ascii=False), _utc_iso(), row["slot_id"]),
        )
        conn.commit()
    out: dict[str, Any] = {"ok": True, "slot_id": row["slot_id"], "intent_clusters": final}
    if dropped:
        out["dropped_clusters"] = dropped
    return out


# ── Active list per thread/chat & cron-to-chat bridge ────────────────────────────────────────

def _resolve_cron_origin_chat_id(title: str) -> str:
    jobs_path = PROFILE_DIR / "cron" / "jobs.json"
    if not jobs_path.exists():
        return ""
    data = json.loads(jobs_path.read_text(encoding="utf-8"))
    jobs = data.get("jobs", []) if isinstance(data, dict) else []
    title_low = title.lower()
    origin_cids: set[str] = set()
    for job in jobs:
        if not isinstance(job, dict):
            continue
        orig = job.get("origin") if isinstance(job.get("origin"), dict) else {}
        ocid = str(orig.get("chat_id") or "").strip()
        jname = str(job.get("name") or "").strip().lower()
        if jname and ocid and (title_low.startswith(jname) or jname in title_low):
            return ocid
        if ocid and job.get("enabled", True) is not False:
            origin_cids.add(ocid)
    return next(iter(origin_cids)) if len(origin_cids) == 1 else ""


def resolve_chat_id_for_thread(thread_key: str) -> str:
    """Resolve Telegram/Slack chat_id for an interactive or cron session (read-only state.db lookup)."""
    tkey = (thread_key or "").strip()
    if not tkey or tkey == "default" or os.environ.get("LEAD_SOURCING_DB_PATH", "").strip():
        return ""
    state_db = PROFILE_DIR / "state.db"
    if not state_db.exists():
        return ""
    try:
        conn = sqlite3.connect(f"file:{state_db}?mode=ro", uri=True, timeout=1.0)
        try:
            row = conn.execute(
                "SELECT source, chat_id, title FROM sessions WHERE id = ? LIMIT 1",
                (tkey,),
            ).fetchone()
        finally:
            conn.close()
        if not row:
            return ""
        src = str(row[0] or "").strip().lower()
        cid = str(row[1] or "").strip()
        if src != "cron" and cid and not cid.startswith("local-"):
            return cid
        return _resolve_cron_origin_chat_id(str(row[2] or "").strip())
    except Exception:
        return ""


def _canonical_url_key(url: str) -> str:
    u = (url or "").strip().lower().split("?", 1)[0].split("#", 1)[0].rstrip("/")
    u = re.sub(r"^https?://(?:[a-z]+\.)?linkedin\.com/", "https://linkedin.com/", u)
    u = re.sub(r"^https?://(?:www\.)?(?:twitter|x)\.com/", "https://x.com/", u)
    return u


def _row_merge_key(row: dict[str, Any]) -> str:
    purl = _canonical_url_key(str(row.get("post_url") or ""))
    if purl:
        return f"post:{purl}"
    li = _canonical_url_key(str(row.get("linkedin_url") or ""))
    if li:
        return f"li:{li}"
    handle = str(row.get("handle") or "").strip().lower().lstrip("@")
    if handle:
        return f"x:{handle}"
    em = str(row.get("email") or "").strip().lower()
    if em:
        return f"em:{em}"
    dom = normalize_domain(str(row.get("domain") or row.get("company_domain") or ""))
    nm = re.sub(r"\s+", " ", str(row.get("full_name") or row.get("name") or "").strip().lower())
    if dom or nm:
        return f"nm:{nm}|{dom}"
    return ""


def normalize_campaign_key(campaign: str, fallback_thread_key: str = "default") -> str:
    raw = (campaign or "").strip().lower()
    if not raw:
        return (fallback_thread_key or "default").strip() or "default"
    if raw.startswith("campaign:"):
        slug = re.sub(r"[^a-z0-9_-]+", "_", raw[len("campaign:"):]).strip("_")
    else:
        slug = re.sub(r"[^a-z0-9_-]+", "_", raw).strip("_")
    return f"campaign:{slug[:48]}" if slug else ((fallback_thread_key or "default").strip() or "default")


def _row_alias_keys(row: dict[str, Any]) -> list[str]:
    keys: list[str] = []
    primary = _row_merge_key(row)
    if primary:
        keys.append(primary)
    mem_li = _canonical_url_key(str(row.get("linkedin_member_url") or ""))
    if mem_li:
        mk = f"li:{mem_li}"
        if mk not in keys:
            keys.append(mk)
    return keys


def _merge_single_lead_row(
    prev: dict[str, Any],
    incoming: dict[str, Any],
    *,
    prefer_incoming: bool,
) -> dict[str, Any]:
    combined = dict(prev)
    for k, v in incoming.items():
        if v in (None, "", [], {}):
            continue
        if k == "fit_score":
            try:
                combined[k] = max(int(prev.get(k) or 0), int(v))
            except (TypeError, ValueError):
                combined[k] = v
        elif prefer_incoming or not prev.get(k):
            combined[k] = v
    return combined


def merge_lead_rows(
    existing: list[dict[str, Any]],
    incoming: list[dict[str, Any]],
    *,
    prefer_incoming: bool = False,
) -> list[dict[str, Any]]:
    """Merge and deduplicate two lead lists, preferring richer metadata and higher fit_score."""
    merged: dict[str, dict[str, Any]] = {}
    alias_to_canon: dict[str, str] = {}
    order: list[str] = []
    for idx, row in enumerate([*existing, *incoming]):
        if not isinstance(row, dict):
            continue
        aliases = _row_alias_keys(row)
        canon = next((alias_to_canon[a] for a in aliases if a in alias_to_canon), "")
        if not canon:
            canon = aliases[0] if aliases else f"anon:{idx}"
        for a in aliases:
            alias_to_canon[a] = canon
        if canon not in merged:
            merged[canon] = dict(row)
            order.append(canon)
        else:
            merged[canon] = _merge_single_lead_row(merged[canon], row, prefer_incoming=prefer_incoming)
    out = [merged[k] for k in order]
    if any(isinstance(r.get("fit_score"), (int, float)) for r in out):
        out.sort(key=lambda r: (int(r.get("fit_score") or 0), str(r.get("posted_at") or "")), reverse=True)
    return out


_AUTO_APPEND_WINDOW_SEC = 180.0


def _prepare_active_list_payload(
    prev: dict[str, Any] | None,
    rows: list[dict[str, Any]],
    *,
    list_name: str,
    list_kind: str,
    source_query: str,
    append: bool,
    replace: bool,
    prefer_incoming: bool,
    now: float,
) -> tuple[list[dict[str, Any]], str, str, bool]:
    has_prev_rows = bool(prev and prev.get("rows"))
    same_burst = (
        not replace
        and has_prev_rows
        and prev.get("list_kind") == list_kind
        and (now - float(prev.get("updated_at") or 0.0)) <= _AUTO_APPEND_WINDOW_SEC
    )
    do_merge = bool(append or same_burst)
    final_rows = list(rows)
    final_query = source_query
    if do_merge and has_prev_rows:
        final_rows = merge_lead_rows(prev["rows"], final_rows, prefer_incoming=prefer_incoming)
        prev_q = str(prev.get("source_query") or "").strip()
        if prev_q and source_query and source_query not in prev_q:
            final_query = f"{prev_q} + {source_query}"
    final_name = sanitize_untrusted_text(list_name or f"Leads ({len(final_rows)})", 80)
    if do_merge:
        base_label = re.sub(r"\s*\(\d+\)\s*$", "", final_name).strip() or "Leads"
        final_name = f"{base_label} ({len(final_rows)})"
    return final_rows, final_query, final_name, do_merge


def save_active_list(
    *,
    thread_key: str,
    list_name: str,
    list_kind: str,
    rows: list[dict[str, Any]],
    source_query: str = "",
    append: bool = False,
    replace: bool = False,
    prefer_incoming: bool = False,
    campaign: str = "",
    chat_id: str = "",
    delivered_via: str = "",
) -> dict[str, Any]:
    tkey = (thread_key or "default").strip() or "default"
    now = time.time()
    prev = get_active_list(tkey)
    final_rows, final_query, final_name, do_merge = _prepare_active_list_payload(
        prev,
        rows,
        list_name=list_name,
        list_kind=list_kind,
        source_query=source_query,
        append=append,
        replace=replace,
        prefer_incoming=prefer_incoming,
        now=now,
    )
    cid = (chat_id or "").strip() or resolve_chat_id_for_thread(tkey)
    dvia = (delivered_via or ("cron" if tkey.startswith("local-") else "chat")).strip()
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO active_lists (thread_key, list_name, list_kind, source_query, rows_json, chat_id, delivered_via, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(thread_key) DO UPDATE SET
                list_name=excluded.list_name,
                list_kind=excluded.list_kind,
                source_query=excluded.source_query,
                rows_json=excluded.rows_json,
                chat_id=CASE WHEN excluded.chat_id != '' THEN excluded.chat_id ELSE active_lists.chat_id END,
                delivered_via=CASE WHEN excluded.delivered_via != '' THEN excluded.delivered_via ELSE active_lists.delivered_via END,
                updated_at=excluded.updated_at
            """,
            (
                tkey,
                final_name,
                list_kind,
                sanitize_untrusted_text(final_query, 300),
                json.dumps(final_rows, ensure_ascii=False),
                cid,
                dvia,
                now,
            ),
        )
        conn.commit()
    campaign_key = normalize_campaign_key(campaign, "") if campaign else ""
    if campaign_key and campaign_key != tkey:
        save_active_list(
            thread_key=campaign_key,
            list_name=f"{campaign.strip()} ({len(rows)})",
            list_kind=list_kind,
            rows=rows,
            source_query=source_query,
            append=True,
            replace=False,
            prefer_incoming=prefer_incoming,
            campaign="",
            chat_id=cid,
            delivered_via=dvia,
        )
    return {
        "ok": True,
        "thread_key": tkey,
        "campaign_key": campaign_key,
        "chat_id": cid,
        "list_name": final_name,
        "list_kind": list_kind,
        "count": len(final_rows),
        "merged": do_merge,
    }


def _row_to_active_list(row: sqlite3.Row) -> dict[str, Any]:
    try:
        rows = json.loads(row["rows_json"] or "[]")
    except Exception:
        rows = []
    keys = set(row.keys())
    return {
        "thread_key": row["thread_key"],
        "list_name": row["list_name"],
        "list_kind": row["list_kind"],
        "source_query": row["source_query"],
        "chat_id": row["chat_id"] if "chat_id" in keys else "",
        "delivered_via": row["delivered_via"] if "delivered_via" in keys else "",
        "rows": rows if isinstance(rows, list) else [],
        "updated_at": row["updated_at"],
    }


def get_active_list(thread_key: str = "default", *, allow_fallback: bool = False) -> dict[str, Any] | None:
    tkey = (thread_key or "default").strip() or "default"
    with _connect() as conn:
        row = conn.execute("SELECT * FROM active_lists WHERE thread_key = ?", (tkey,)).fetchone()
        if not row and allow_fallback and tkey == "default":
            row = conn.execute("SELECT * FROM active_lists ORDER BY updated_at DESC LIMIT 1").fetchone()
    if not row:
        return None
    return _row_to_active_list(row)


def get_active_list_for_chat(
    thread_key: str = "default",
    *,
    chat_id: str = "",
    list_key: str = "",
) -> dict[str, Any] | None:
    """Resolve the most relevant active list for this thread OR a newer cron digest delivered to the same chat."""
    if list_key and list_key.strip():
        return get_active_list(list_key.strip())
    exact = get_active_list(thread_key)
    cid = (chat_id or "").strip() or resolve_chat_id_for_thread(thread_key)
    if not cid:
        return exact
    with _connect() as conn:
        chat_row = conn.execute(
            "SELECT * FROM active_lists WHERE chat_id = ? ORDER BY updated_at DESC LIMIT 1",
            (cid,),
        ).fetchone()
    if not chat_row:
        return exact
    latest_chat = _row_to_active_list(chat_row)
    if exact is None:
        return latest_chat
    if float(latest_chat.get("updated_at") or 0.0) > float(exact.get("updated_at") or 0.0):
        return latest_chat
    return exact


def list_saved_lists(limit: int = 10, *, chat_id: str = "") -> list[dict[str, Any]]:
    with _connect() as conn:
        if chat_id:
            rows = conn.execute(
                "SELECT thread_key, list_name, list_kind, source_query, rows_json, chat_id, delivered_via, updated_at "
                "FROM active_lists WHERE chat_id = ? OR chat_id = '' ORDER BY updated_at DESC LIMIT ?",
                (chat_id, int(limit)),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT thread_key, list_name, list_kind, source_query, rows_json, chat_id, delivered_via, updated_at "
                "FROM active_lists ORDER BY updated_at DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        try:
            count = len(json.loads(r["rows_json"] or "[]"))
        except Exception:
            count = 0
        out.append({
            "thread_key": r["thread_key"],
            "list_name": r["list_name"],
            "list_kind": r["list_kind"],
            "count": count,
            "source_query": r["source_query"],
            "delivered_via": r["delivered_via"] or "",
            "updated_at": r["updated_at"],
        })
    return out


# ── Cross-run seen_leads deduplication (for rolling 7d digests & repeat sweeps) ──────────────

def make_post_dedupe_key(row: dict[str, Any]) -> str:
    purl = _canonical_url_key(str(row.get("post_url") or ""))
    if purl:
        return f"post:{purl}"
    li = _canonical_url_key(str(row.get("linkedin_url") or row.get("profile_url") or ""))
    plat = str(row.get("platform") or "").strip().lower()
    txt_sig = re.sub(r"\s+", " ", str(row.get("post_text") or "").strip().lower())[:80]
    if li and txt_sig:
        return f"{plat}:li:{li}|{txt_sig}"
    handle = str(row.get("handle") or "").strip().lower().lstrip("@")
    if handle and txt_sig:
        return f"{plat}:x:{handle}|{txt_sig}"
    nm = re.sub(r"\s+", " ", str(row.get("full_name") or "").strip().lower())
    if nm and txt_sig:
        return f"{plat}:nm:{nm}|{txt_sig}"
    return ""


def filter_unseen_leads(rows: list[dict[str, Any]], *, lookback_days: int = 30) -> tuple[list[dict[str, Any]], int]:
    if not rows:
        return [], 0
    cutoff = time.time() - max(1, int(lookback_days)) * 86400
    keys = [make_post_dedupe_key(r) for r in rows]
    non_empty = [k for k in keys if k]
    if not non_empty:
        return list(rows), 0
    seen_set: set[str] = set()
    with _connect() as conn:
        for i in range(0, len(non_empty), 200):
            chunk = non_empty[i : i + 200]
            fetched = conn.execute(
                "SELECT lead_key FROM seen_leads WHERE last_seen_at >= ? AND lead_key IN (SELECT value FROM json_each(?))",
                (cutoff, json.dumps(chunk)),
            ).fetchall()
            for r in fetched:
                seen_set.add(str(r["lead_key"]))
    unseen: list[dict[str, Any]] = []
    skipped = 0
    for row, k in zip(rows, keys, strict=True):
        if k and k in seen_set:
            skipped += 1
        else:
            unseen.append(row)
    return unseen, skipped


def mark_leads_seen(rows: list[dict[str, Any]], *, icp_slot: str = "", verdict: str = "") -> int:
    if not rows:
        return 0
    now = time.time()
    count = 0
    with _connect() as conn:
        for row in rows:
            if not isinstance(row, dict):
                continue
            k = make_post_dedupe_key(row)
            if not k:
                continue
            conn.execute(
                """
                INSERT INTO seen_leads (lead_key, platform, post_url, profile_url, author_name, icp_slot, verdict, first_seen_at, last_seen_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(lead_key) DO UPDATE SET
                    verdict=CASE WHEN excluded.verdict != '' THEN excluded.verdict ELSE seen_leads.verdict END,
                    last_seen_at=excluded.last_seen_at
                """,
                (
                    k,
                    str(row.get("platform") or "")[:30],
                    str(row.get("post_url") or "")[:300],
                    str(row.get("profile_url") or row.get("linkedin_url") or "")[:300],
                    sanitize_untrusted_text(str(row.get("full_name") or ""), 120),
                    str(icp_slot or "")[:40],
                    str(verdict or row.get("classification") or "")[:40],
                    now,
                    now,
                ),
            )
            count += 1
        conn.commit()
    return count


# ── Identity cache (prevents re-charging treg.to) ─────────────────────────────────────────────

def make_identity_key(kind: str, *, linkedin_url: str = "", email: str = "", domain: str = "", full_name: str = "") -> str:
    li = (linkedin_url or "").strip().lower().rstrip("/")
    em = (email or "").strip().lower()
    dom = normalize_domain(domain)
    nm = re.sub(r"\s+", " ", (full_name or "").strip().lower())
    if li:
        return f"{kind}:li:{li}"
    if em:
        return f"{kind}:em:{em}"
    if dom and nm:
        return f"{kind}:dn:{dom}:{nm}"
    if dom:
        return f"{kind}:dom:{dom}"
    return f"{kind}:nm:{nm}"


def cache_get(cache_key: str) -> dict[str, Any] | None:
    if not cache_key:
        return None
    now = time.time()
    with _connect() as conn:
        row = conn.execute(
            "SELECT payload_json, expires_at FROM identity_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
        if not row:
            return None
        if float(row["expires_at"] or 0) <= now:
            conn.execute("DELETE FROM identity_cache WHERE cache_key = ?", (cache_key,))
            conn.commit()
            return None
        try:
            data = json.loads(row["payload_json"])
            return data if isinstance(data, dict) else None
        except Exception:
            return None


def cache_put(cache_key: str, kind: str, payload: dict[str, Any], ttl_sec: int = TTL_PROFILE_SEC) -> None:
    if not cache_key or not isinstance(payload, dict):
        return
    now = time.time()
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO identity_cache (cache_key, kind, payload_json, expires_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                payload_json=excluded.payload_json,
                expires_at=excluded.expires_at,
                updated_at=excluded.updated_at
            """,
            (cache_key, kind, json.dumps(payload, ensure_ascii=False), now + ttl_sec, now),
        )
        conn.commit()


# ── Daily spend ledger ────────────────────────────────────────────────────────────────────────

def daily_spend_cap_usd() -> float:
    raw = get_env_var("LEAD_SOURCING_DAILY_CAP_USD", "").strip().lower()
    if not raw or raw in {"0", "0.0", "0.00", "none", "off", "false", "unlimited"}:
        return 0.0
    try:
        val = float(raw)
        return val if val > 0.0 else 0.0
    except ValueError:
        return 0.0


def get_today_spend_usd() -> float:
    with _connect() as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(CASE WHEN actual_usd > 0 THEN actual_usd ELSE estimated_usd END), 0.0) AS total "
            "FROM spend_ledger WHERE day_utc = ?",
            (_today_utc(),),
        ).fetchone()
    return round(float(row["total"] if row else 0.0), 4)


def check_budget_allows(estimated_usd: float) -> tuple[bool, str]:
    cap = daily_spend_cap_usd()
    if cap <= 0.0:
        return True, ""
    spent = get_today_spend_usd()
    if spent + max(0.0, estimated_usd) > cap:
        return (
            False,
            f"Today's sourcing spend limit (${cap:.2f}/day) would be exceeded (used ${spent:.2f}, requested ~${estimated_usd:.2f}).",
        )
    return True, ""


def record_spend(endpoint: str, *, estimated_usd: float = 0.0, actual_usd: float = 0.0, thread_key: str = "") -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO spend_ledger (day_utc, endpoint, estimated_usd, actual_usd, thread_key, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (_today_utc(), endpoint, float(estimated_usd or 0.0), float(actual_usd or 0.0), thread_key, time.time()),
        )
        conn.commit()


def get_actual_spend_since(since_ts: float, *, thread_key: str = "") -> float:
    with _connect() as conn:
        if thread_key:
            row = conn.execute(
                "SELECT COALESCE(SUM(actual_usd), 0.0) FROM spend_ledger WHERE created_at >= ? AND thread_key = ?",
                (float(since_ts), thread_key),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT COALESCE(SUM(actual_usd), 0.0) FROM spend_ledger WHERE created_at >= ?",
                (float(since_ts),),
            ).fetchone()
    return round(float(row[0] or 0.0), 6) if row else 0.0


_CALIBRATED_UNIT_COSTS: dict[str, float] = {
    "harvestapi.linkedin.leads.search": 0.025,
    "treg.people.search": 0.02,
    "treg.companies.search": 0.02,
    "treg.people.enrich": 0.002,
    "treg.people.email.find": 0.008,
    "treg.people.phone.find": 0.03,
    "anyapi.x.search.posts": 0.0005,
    "anyapi.linkedin.search.posts": 0.0015,
}


def get_measured_unit_costs() -> dict[str, Any]:
    """Return calibrated per-call USD estimates using real measured spend_ledger averages when available."""
    rates = dict(_CALIBRATED_UNIT_COSTS)
    measured: dict[str, float] = {}
    with _connect() as conn:
        rows = conn.execute(
            "SELECT endpoint, AVG(actual_usd) AS avg_usd, COUNT(*) AS n "
            "FROM spend_ledger WHERE actual_usd > 0 GROUP BY endpoint"
        ).fetchall()
    for r in rows:
        ep = str(r["endpoint"] or "")
        avg = float(r["avg_usd"] or 0.0)
        if ep and avg > 0:
            rates[ep] = round(avg, 5)
            measured[ep] = round(avg, 5)
    li_page = rates["harvestapi.linkedin.leads.search"]
    email_total = round(rates["treg.people.enrich"] + rates["treg.people.email.find"], 4)
    return {
        "linkedin_25_leads_page_usd": round(li_page, 4),
        "linkedin_50_leads_country_usd": round(li_page * 2, 4),
        "email_find_and_verify_per_contact_usd": email_total,
        "phone_find_per_contact_usd": round(rates["treg.people.phone.find"], 4),
        "x_post_search_usd": round(rates["anyapi.x.search.posts"], 5),
        "linkedin_post_search_usd": round(rates["anyapi.linkedin.search.posts"], 5),
        "measured_endpoints": measured,
    }
