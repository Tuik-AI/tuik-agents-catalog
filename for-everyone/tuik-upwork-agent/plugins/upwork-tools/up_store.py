"""WAL SQLite workspace storage for upwork-tools.

Stores user profile snapshots, voice examples, 7-day competitor cache, job watchlist,
proposal history, client contacts, analytics snapshots, transaction history,
page checkup suggestions, live activity progress, and contact-lookup cache/spend.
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

from up_http_utils import normalize_domain, sanitize_untrusted_text

PROFILE_DIR = Path(__file__).resolve().parents[2]
WORKSPACE_DIR = PROFILE_DIR / "workspace"
DEFAULT_DB_PATH = WORKSPACE_DIR / "upwork.db"

COMPETITOR_CACHE_TTL_SEC = 7 * 86400
TTL_EMAIL_SEC = 180 * 86400
TTL_PHONE_SEC = 90 * 86400
TTL_PROFILE_SEC = 365 * 86400
MAX_VOICE_EXAMPLES = 4
MAX_VOICE_ANTI_EXAMPLES = 2


def utc_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def today_utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def get_db_path(db_path: str | Path | None = None) -> Path:
    if db_path is not None and str(db_path).strip():
        return Path(db_path).expanduser()
    override = os.environ.get("UPWORK_AGENT_DB_PATH", "").strip()
    if override:
        return Path(override).expanduser()
    return DEFAULT_DB_PATH


_SCHEMA_TABLES = frozenset({
    "user_profile_snapshots",
    "voice_profile",
    "competitors",
    "jobs_watchlist",
    "proposals_log",
    "contacts",
    "analytics_snapshots",
    "transactions_log",
    "page_audit",
    "activity_status",
    "enrichment_cache",
    "spend_ledger",
})
_IDENT_RE = re.compile(r"^[a-z_][a-z0-9_]*$")


def _ensure_columns(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
    if table not in _SCHEMA_TABLES:
        raise ValueError(f"Unsupported schema table: {table}")
    existing = {str(r["name"]) for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    for col_name, col_ddl in columns.items():
        if not _IDENT_RE.match(col_name):
            raise ValueError(f"Unsupported column name: {col_name}")
        if col_name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_ddl}")


def _init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS user_profile_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_json TEXT NOT NULL DEFAULT '{}',
            title TEXT DEFAULT '',
            overview TEXT DEFAULT '',
            hourly_rate REAL DEFAULT 0.0,
            skills_json TEXT DEFAULT '[]',
            jss REAL,
            total_earnings REAL DEFAULT 0.0,
            captured_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS voice_profile (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            examples_json TEXT DEFAULT '[]',
            anti_examples_json TEXT DEFAULT '[]',
            tone_notes TEXT DEFAULT '',
            profile_json TEXT DEFAULT '{}',
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS competitors (
            freelancer_id TEXT PRIMARY KEY,
            niche TEXT DEFAULT '',
            name TEXT DEFAULT '',
            title TEXT DEFAULT '',
            overview TEXT DEFAULT '',
            hourly_rate REAL DEFAULT 0.0,
            total_earnings REAL DEFAULT 0.0,
            total_jobs INTEGER DEFAULT 0,
            hours_billed REAL DEFAULT 0,
            country TEXT DEFAULT '',
            talent_type TEXT DEFAULT 'freelancer',
            filter_summary TEXT DEFAULT '',
            jss REAL,
            badges_json TEXT DEFAULT '[]',
            skills_json TEXT DEFAULT '[]',
            boosted INTEGER DEFAULT 0,
            portfolio_json TEXT DEFAULT '[]',
            reviews_json TEXT DEFAULT '[]',
            fetched_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS jobs_watchlist (
            job_id TEXT PRIMARY KEY,
            title TEXT DEFAULT '',
            client_name TEXT DEFAULT '',
            company_name TEXT DEFAULT '',
            quality_score INTEGER DEFAULT 0,
            red_flags_json TEXT DEFAULT '[]',
            budget TEXT DEFAULT '',
            hire_rate REAL,
            total_spend REAL DEFAULT 0.0,
            posted_at TEXT DEFAULT '',
            raw_json TEXT DEFAULT '{}',
            saved_at TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS proposals_log (
            proposal_id TEXT PRIMARY KEY,
            job_id TEXT DEFAULT '',
            job_title TEXT DEFAULT '',
            status TEXT DEFAULT 'sent',
            viewed_by_client INTEGER DEFAULT 0,
            boosted INTEGER DEFAULT 0,
            connects_bid INTEGER DEFAULT 0,
            opening_style TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            raw_json TEXT DEFAULT '{}'
        );

        CREATE TABLE IF NOT EXISTS contacts (
            contact_key TEXT PRIMARY KEY,
            name TEXT DEFAULT '',
            company TEXT DEFAULT '',
            upwork_room_id TEXT DEFAULT '',
            source TEXT DEFAULT '',
            linkedin_url TEXT DEFAULT '',
            work_email TEXT DEFAULT '',
            email_status TEXT DEFAULT '',
            phone TEXT DEFAULT '',
            company_domain TEXT DEFAULT '',
            company_summary TEXT DEFAULT '',
            crm_synced_json TEXT DEFAULT '{}',
            first_seen_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS analytics_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            period_label TEXT NOT NULL,
            source TEXT NOT NULL,
            metrics_json TEXT NOT NULL DEFAULT '{}',
            available_balance REAL,
            pending_amount REAL,
            captured_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS transactions_log (
            tx_id TEXT PRIMARY KEY,
            tx_date TEXT NOT NULL,
            tx_type TEXT DEFAULT '',
            client_name TEXT DEFAULT '',
            contract_type TEXT DEFAULT '',
            gross_amount REAL DEFAULT 0.0,
            fee_amount REAL DEFAULT 0.0,
            net_amount REAL DEFAULT 0.0,
            connects_delta INTEGER DEFAULT 0,
            hours REAL DEFAULT 0.0,
            invoice_ref TEXT DEFAULT '',
            status TEXT DEFAULT 'paid',
            description TEXT DEFAULT '',
            raw_json TEXT DEFAULT '{}'
        );

        CREATE TABLE IF NOT EXISTS page_audit (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            current_title TEXT DEFAULT '',
            suggested_title TEXT DEFAULT '',
            current_overview TEXT DEFAULT '',
            suggested_overview TEXT DEFAULT '',
            current_skills_json TEXT DEFAULT '[]',
            missing_skills_json TEXT DEFAULT '[]',
            portfolio_tips_json TEXT DEFAULT '[]',
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS activity_status (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            phase TEXT DEFAULT 'idle',
            message TEXT DEFAULT '',
            progress_pct INTEGER DEFAULT 0,
            started_at TEXT DEFAULT '',
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS enrichment_cache (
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
            created_at REAL NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_competitors_niche ON competitors(niche, fetched_at);
        CREATE INDEX IF NOT EXISTS idx_proposals_status ON proposals_log(status, created_at);
        CREATE INDEX IF NOT EXISTS idx_transactions_date ON transactions_log(tx_date);
        CREATE INDEX IF NOT EXISTS idx_contacts_email ON contacts(work_email);
        CREATE INDEX IF NOT EXISTS idx_analytics_source ON analytics_snapshots(source, captured_at);
        """
    )
    _ensure_columns(conn, "voice_profile", {"profile_json": "TEXT DEFAULT '{}'"})
    _ensure_columns(conn, "jobs_watchlist", {"saved_at": "TEXT NOT NULL DEFAULT ''"})
    _ensure_columns(
        conn,
        "analytics_snapshots",
        {
            "available_balance": "REAL",
            "pending_amount": "REAL",
        },
    )
    _ensure_columns(
        conn,
        "transactions_log",
        {
            "invoice_ref": "TEXT DEFAULT ''",
            "status": "TEXT DEFAULT 'paid'",
            "description": "TEXT DEFAULT ''",
        },
    )
    _ensure_columns(
        conn,
        "competitors",
        {
            "total_jobs": "INTEGER DEFAULT 0",
            "hours_billed": "REAL DEFAULT 0",
            "country": "TEXT DEFAULT ''",
            "talent_type": "TEXT DEFAULT 'freelancer'",
            "filter_summary": "TEXT DEFAULT ''",
        },
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_transactions_invoice_ref ON transactions_log(invoice_ref)")
    conn.commit()


def get_connection(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = get_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    _init_schema(conn)
    return conn


def init_db(db_path: str | Path | None = None) -> Path:
    path = get_db_path(db_path)
    with get_connection(path):
        pass
    return path


def _safe_json_loads(raw: Any, default: Any) -> Any:
    if isinstance(raw, (dict, list)):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, type(default)):
                return parsed
        except (json.JSONDecodeError, TypeError, ValueError):
            return default
    return default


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


def _to_opt_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        return float(val)
    cleaned = re.sub(r"[^0-9.\-]", "", str(val))
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


def _to_int(val: Any, default: int = 0) -> int:
    if val is None or val == "":
        return default
    try:
        return int(round(_to_float(val, float(default))))
    except Exception:
        return default


# ---- Activity Status (non-interrupting live progress) ----

def set_activity_status(
    phase: str,
    message: str = "",
    *,
    progress_pct: int = 0,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    now = utc_iso()
    pct = max(0, min(100, int(progress_pct or 0)))
    clean_phase = (phase or "idle").strip()[:60]
    clean_msg = sanitize_untrusted_text(message, max_len=240)
    with get_connection(db_path) as conn:
        existing = conn.execute("SELECT started_at FROM activity_status WHERE id = 1").fetchone()
        started_at = (
            now
            if clean_phase == "idle" or not existing or not str(existing["started_at"] or "").strip()
            else str(existing["started_at"])
        )
        conn.execute(
            """
            INSERT INTO activity_status (id, phase, message, progress_pct, started_at, updated_at)
            VALUES (1, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                phase = excluded.phase,
                message = excluded.message,
                progress_pct = excluded.progress_pct,
                started_at = excluded.started_at,
                updated_at = excluded.updated_at
            """,
            (clean_phase, clean_msg, pct, started_at, now),
        )
        conn.commit()
    return {
        "phase": clean_phase,
        "message": clean_msg,
        "progress_pct": pct,
        "started_at": started_at,
        "updated_at": now,
    }


def get_activity_status(db_path: str | Path | None = None) -> dict[str, Any]:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM activity_status WHERE id = 1").fetchone()
    if not row:
        return {"phase": "idle", "message": "", "progress_pct": 0, "started_at": "", "updated_at": ""}
    return dict(row)


# ---- User Profile Snapshots ----

def save_profile_snapshot(
    *,
    profile: dict[str, Any] | None = None,
    title: str = "",
    overview: str = "",
    hourly_rate: float = 0.0,
    skills: list[str] | None = None,
    jss: float | None = None,
    total_earnings: float = 0.0,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    now = utc_iso()
    prof = dict(profile or {})
    clean_title = sanitize_untrusted_text(title or prof.get("title") or "", max_len=160)
    clean_overview = sanitize_untrusted_text(
        overview or prof.get("overview") or prof.get("description") or "",
        max_len=6000,
        preserve_lines=True,
    )
    rate_val = _to_float(hourly_rate if hourly_rate else prof.get("hourly_rate"), 0.0)
    jss_val = _to_opt_float(jss if jss is not None else prof.get("jss"))
    earn_val = _to_float(total_earnings if total_earnings else prof.get("total_earnings"), 0.0)
    raw_skills = skills if skills is not None else prof.get("skills") or []
    clean_skills: list[str] = []
    for sk in raw_skills:
        s_name = sk.get("prettyName") or sk.get("name") or "" if isinstance(sk, dict) else str(sk or "")
        s_clean = sanitize_untrusted_text(s_name, max_len=80)
        if s_clean and s_clean not in clean_skills:
            clean_skills.append(s_clean)

    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO user_profile_snapshots
                (profile_json, title, overview, hourly_rate, skills_json, jss, total_earnings, captured_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                json.dumps(prof, ensure_ascii=False),
                clean_title,
                clean_overview,
                rate_val,
                json.dumps(clean_skills, ensure_ascii=False),
                jss_val,
                earn_val,
                now,
            ),
        )
        conn.commit()
        row_id = cur.lastrowid
    return {
        "id": row_id,
        "title": clean_title,
        "overview": clean_overview,
        "hourly_rate": rate_val,
        "skills": clean_skills,
        "jss": jss_val,
        "total_earnings": earn_val,
        "captured_at": now,
    }


def get_latest_profile_snapshot(db_path: str | Path | None = None) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM user_profile_snapshots ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if not row:
        return None
    return {
        "id": row["id"],
        "profile": _safe_json_loads(row["profile_json"], {}),
        "title": row["title"] or "",
        "overview": row["overview"] or "",
        "hourly_rate": float(row["hourly_rate"] or 0.0),
        "skills": _safe_json_loads(row["skills_json"], []),
        "jss": row["jss"],
        "total_earnings": float(row["total_earnings"] or 0.0),
        "captured_at": row["captured_at"] or "",
    }


# ---- Voice Profile ----

def get_voice_row(db_path: str | Path | None = None) -> dict[str, Any]:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM voice_profile WHERE id = 1").fetchone()
    if not row:
        return {
            "examples": [],
            "anti_examples": [],
            "tone_notes": "",
            "profile": {},
            "updated_at": "",
        }
    return {
        "examples": _safe_json_loads(row["examples_json"], []),
        "anti_examples": _safe_json_loads(row["anti_examples_json"], []),
        "tone_notes": row["tone_notes"] or "",
        "profile": _safe_json_loads(row["profile_json"], {}),
        "updated_at": row["updated_at"] or "",
    }


def save_voice_row(
    *,
    examples: list[dict[str, Any]],
    anti_examples: list[dict[str, Any]],
    tone_notes: str,
    profile: dict[str, Any] | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    now = utc_iso()
    ex_trim = list(examples)[:MAX_VOICE_EXAMPLES]
    anti_trim = list(anti_examples)[:MAX_VOICE_ANTI_EXAMPLES]
    prof_dict = dict(profile or {})
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO voice_profile (id, examples_json, anti_examples_json, tone_notes, profile_json, updated_at)
            VALUES (1, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                examples_json = excluded.examples_json,
                anti_examples_json = excluded.anti_examples_json,
                tone_notes = excluded.tone_notes,
                profile_json = excluded.profile_json,
                updated_at = excluded.updated_at
            """,
            (
                json.dumps(ex_trim, ensure_ascii=False),
                json.dumps(anti_trim, ensure_ascii=False),
                (tone_notes or "").strip()[:2000],
                json.dumps(prof_dict, ensure_ascii=False),
                now,
            ),
        )
        conn.commit()
    return {
        "examples": ex_trim,
        "anti_examples": anti_trim,
        "tone_notes": (tone_notes or "").strip()[:2000],
        "profile": prof_dict,
        "updated_at": now,
    }


# ---- Competitors (7-day cache) ----

def upsert_competitor(comp: dict[str, Any], *, niche: str = "", db_path: str | Path | None = None) -> dict[str, Any]:
    now_ts = time.time()
    fid = str(
        comp.get("freelancer_id")
        or comp.get("id")
        or comp.get("ciphertext")
        or comp.get("uid")
        or ""
    ).strip()
    name = sanitize_untrusted_text(comp.get("name") or comp.get("full_name") or "", max_len=120)
    if not fid:
        slug = re.sub(r"[^a-z0-9]+", "_", f"{niche}_{name}".lower()).strip("_")
        fid = slug or f"peer_{int(now_ts)}"
    clean_niche = sanitize_untrusted_text(niche or comp.get("niche") or "General", max_len=100)
    title = sanitize_untrusted_text(comp.get("title") or "", max_len=180)
    overview = sanitize_untrusted_text(comp.get("overview") or comp.get("description") or "", max_len=5000, preserve_lines=True)
    hourly_rate = _to_float(comp.get("hourly_rate") or comp.get("rate"), 0.0)
    total_earnings = _to_float(comp.get("total_earnings") or comp.get("earnings"), 0.0)
    total_jobs = max(
        0,
        _to_int(
            comp.get("total_jobs") if comp.get("total_jobs") is not None else comp.get("jobs_completed"),
            0,
        ),
    )
    hours_billed = max(
        0.0,
        _to_float(
            comp.get("hours_billed") if comp.get("hours_billed") is not None else comp.get("total_hours"),
            0.0,
        ),
    )
    country = sanitize_untrusted_text(comp.get("country") or "", max_len=100)
    talent_type_raw = sanitize_untrusted_text(comp.get("talent_type") or "freelancer", max_len=40).lower()
    talent_type = "agency" if "agency" in talent_type_raw else "freelancer"
    filter_summary = sanitize_untrusted_text(comp.get("filter_summary") or "", max_len=400)
    jss = _to_opt_float(comp.get("jss") if comp.get("jss") is not None else comp.get("job_success_score"))
    boosted = 1 if comp.get("boosted") else 0

    def _clean_str_list(raw: Any, cap: int = 30) -> list[str]:
        if not isinstance(raw, list):
            return []
        out: list[str] = []
        for item in raw[:cap]:
            val = item.get("prettyName") or item.get("name") or item.get("label") or "" if isinstance(item, dict) else str(item or "")
            s = sanitize_untrusted_text(val, max_len=80)
            if s and s not in out:
                out.append(s)
        return out

    badges = _clean_str_list(comp.get("badges"), 15)
    skills = _clean_str_list(comp.get("skills"), 30)
    portfolio = comp.get("portfolio") if isinstance(comp.get("portfolio"), list) else []
    reviews = comp.get("reviews") if isinstance(comp.get("reviews"), list) else []

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO competitors
                (freelancer_id, niche, name, title, overview, hourly_rate, total_earnings,
                 total_jobs, hours_billed, country, talent_type, filter_summary,
                 jss, badges_json, skills_json, boosted, portfolio_json, reviews_json, fetched_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(freelancer_id) DO UPDATE SET
                niche = excluded.niche,
                name = excluded.name,
                title = excluded.title,
                overview = excluded.overview,
                hourly_rate = excluded.hourly_rate,
                total_earnings = excluded.total_earnings,
                total_jobs = excluded.total_jobs,
                hours_billed = excluded.hours_billed,
                country = excluded.country,
                talent_type = excluded.talent_type,
                filter_summary = excluded.filter_summary,
                jss = excluded.jss,
                badges_json = excluded.badges_json,
                skills_json = excluded.skills_json,
                boosted = excluded.boosted,
                portfolio_json = excluded.portfolio_json,
                reviews_json = excluded.reviews_json,
                fetched_at = excluded.fetched_at
            """,
            (
                fid,
                clean_niche,
                name,
                title,
                overview,
                hourly_rate,
                total_earnings,
                total_jobs,
                hours_billed,
                country,
                talent_type,
                filter_summary,
                jss,
                json.dumps(badges, ensure_ascii=False),
                json.dumps(skills, ensure_ascii=False),
                boosted,
                json.dumps(portfolio[:20], ensure_ascii=False),
                json.dumps(reviews[:30], ensure_ascii=False),
                now_ts,
            ),
        )
        conn.commit()
    return {
        "freelancer_id": fid,
        "niche": clean_niche,
        "name": name,
        "title": title,
        "overview": overview,
        "hourly_rate": hourly_rate,
        "total_earnings": total_earnings,
        "total_jobs": total_jobs,
        "hours_billed": hours_billed,
        "country": country,
        "talent_type": talent_type,
        "filter_summary": filter_summary,
        "jss": jss,
        "badges": badges,
        "skills": skills,
        "boosted": bool(boosted),
        "portfolio": portfolio[:20],
        "reviews": reviews[:30],
        "fetched_at": now_ts,
    }


def clear_competitors_for_niche(niche: str, db_path: str | Path | None = None) -> int:
    clean_niche = sanitize_untrusted_text(niche or "", max_len=100)
    if not clean_niche:
        return 0
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "DELETE FROM competitors WHERE LOWER(niche) = LOWER(?)",
            (clean_niche,),
        )
        conn.commit()
        return int(cur.rowcount or 0)


def list_competitors(
    *,
    niche: str = "",
    only_fresh: bool = True,
    max_age_sec: int = COMPETITOR_CACHE_TTL_SEC,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    cutoff = time.time() - max_age_sec if only_fresh else 0.0
    with get_connection(db_path) as conn:
        if niche.strip():
            rows = conn.execute(
                """
                SELECT * FROM competitors
                WHERE LOWER(niche) = LOWER(?) AND fetched_at >= ?
                ORDER BY hourly_rate DESC, total_earnings DESC
                """,
                (niche.strip(), cutoff),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM competitors
                WHERE fetched_at >= ?
                ORDER BY fetched_at DESC, hourly_rate DESC
                """,
                (cutoff,),
            ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        out.append({
            "freelancer_id": r["freelancer_id"],
            "niche": r["niche"] or "",
            "name": r["name"] or "",
            "title": r["title"] or "",
            "overview": r["overview"] or "",
            "hourly_rate": float(r["hourly_rate"] or 0.0),
            "total_earnings": float(r["total_earnings"] or 0.0),
            "total_jobs": int(r["total_jobs"] or 0),
            "hours_billed": float(r["hours_billed"] or 0.0),
            "country": r["country"] or "",
            "talent_type": r["talent_type"] or "freelancer",
            "filter_summary": r["filter_summary"] or "",
            "jss": r["jss"],
            "badges": _safe_json_loads(r["badges_json"], []),
            "skills": _safe_json_loads(r["skills_json"], []),
            "boosted": bool(r["boosted"]),
            "portfolio": _safe_json_loads(r["portfolio_json"], []),
            "reviews": _safe_json_loads(r["reviews_json"], []),
            "fetched_at": float(r["fetched_at"] or 0.0),
        })
    return out


# ---- Jobs Watchlist ----

def upsert_watchlist_job(job: dict[str, Any], *, db_path: str | Path | None = None) -> dict[str, Any]:
    now = utc_iso()
    job_id = str(job.get("job_id") or job.get("id") or "").strip()
    if not job_id:
        title_slug = re.sub(r"[^a-z0-9]+", "_", str(job.get("title") or "job").lower()).strip("_")[:40]
        job_id = f"job_{title_slug}_{int(time.time())}"
    title = sanitize_untrusted_text(job.get("title") or "", max_len=200)
    client_name = sanitize_untrusted_text(job.get("client_name") or "", max_len=120)
    company_name = sanitize_untrusted_text(job.get("company_name") or "", max_len=120)
    quality_score = max(0, min(100, _to_int(job.get("quality_score"), 0)))
    red_flags = [sanitize_untrusted_text(f, max_len=180) for f in (job.get("red_flags") or []) if str(f).strip()]
    budget = sanitize_untrusted_text(str(job.get("budget") or ""), max_len=80)
    hire_rate = _to_opt_float(job.get("hire_rate"))
    total_spend = _to_float(job.get("total_spend"), 0.0)
    posted_at = str(job.get("posted_at") or "")[:40]
    raw_obj = job.get("raw") if isinstance(job.get("raw"), dict) else {}

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO jobs_watchlist
                (job_id, title, client_name, company_name, quality_score, red_flags_json,
                 budget, hire_rate, total_spend, posted_at, raw_json, saved_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(job_id) DO UPDATE SET
                title = excluded.title,
                client_name = excluded.client_name,
                company_name = excluded.company_name,
                quality_score = excluded.quality_score,
                red_flags_json = excluded.red_flags_json,
                budget = excluded.budget,
                hire_rate = excluded.hire_rate,
                total_spend = excluded.total_spend,
                posted_at = excluded.posted_at,
                raw_json = excluded.raw_json,
                saved_at = excluded.saved_at
            """,
            (
                job_id,
                title,
                client_name,
                company_name,
                quality_score,
                json.dumps(red_flags, ensure_ascii=False),
                budget,
                hire_rate,
                total_spend,
                posted_at,
                json.dumps(raw_obj, ensure_ascii=False),
                now,
            ),
        )
        conn.commit()
    return {
        "job_id": job_id,
        "title": title,
        "client_name": client_name,
        "company_name": company_name,
        "quality_score": quality_score,
        "red_flags": red_flags,
        "budget": budget,
        "hire_rate": hire_rate,
        "total_spend": total_spend,
        "posted_at": posted_at,
        "saved_at": now,
    }


def list_watchlist_jobs(limit: int = 50, *, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM jobs_watchlist ORDER BY quality_score DESC, saved_at DESC LIMIT ?",
            (max(1, min(200, int(limit or 50))),),
        ).fetchall()
    return [
        {
            "job_id": r["job_id"],
            "title": r["title"] or "",
            "client_name": r["client_name"] or "",
            "company_name": r["company_name"] or "",
            "quality_score": int(r["quality_score"] or 0),
            "red_flags": _safe_json_loads(r["red_flags_json"], []),
            "budget": r["budget"] or "",
            "hire_rate": r["hire_rate"],
            "total_spend": float(r["total_spend"] or 0.0),
            "posted_at": r["posted_at"] or "",
            "saved_at": r["saved_at"] or "",
        }
        for r in rows
    ]


# ---- Proposals Log ----

def upsert_proposal(prop: dict[str, Any], *, db_path: str | Path | None = None) -> dict[str, Any]:
    now = utc_iso()
    pid = str(prop.get("proposal_id") or prop.get("id") or "").strip()
    if not pid:
        pid = f"prop_{int(time.time() * 1000)}"
    job_id = str(prop.get("job_id") or "").strip()
    job_title = sanitize_untrusted_text(prop.get("job_title") or prop.get("title") or "", max_len=200)
    status = str(prop.get("status") or "sent").strip().lower()
    viewed = 1 if prop.get("viewed_by_client") or status in {"viewed", "replied", "interview", "offer", "hired"} else 0
    boosted = 1 if prop.get("boosted") else 0
    connects_bid = max(0, _to_int(prop.get("connects_bid") or prop.get("connects"), 0))
    opening_style = sanitize_untrusted_text(prop.get("opening_style") or "", max_len=60).lower().replace(" ", "_")
    created_at = str(prop.get("created_at") or now)[:40]
    raw_obj = prop.get("raw") if isinstance(prop.get("raw"), dict) else {}

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO proposals_log
                (proposal_id, job_id, job_title, status, viewed_by_client, boosted,
                 connects_bid, opening_style, created_at, updated_at, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(proposal_id) DO UPDATE SET
                job_id = CASE WHEN excluded.job_id != '' THEN excluded.job_id ELSE proposals_log.job_id END,
                job_title = CASE WHEN excluded.job_title != '' THEN excluded.job_title ELSE proposals_log.job_title END,
                status = excluded.status,
                viewed_by_client = MAX(proposals_log.viewed_by_client, excluded.viewed_by_client),
                boosted = MAX(proposals_log.boosted, excluded.boosted),
                connects_bid = CASE WHEN excluded.connects_bid > 0 THEN excluded.connects_bid ELSE proposals_log.connects_bid END,
                opening_style = CASE WHEN excluded.opening_style != '' THEN excluded.opening_style ELSE proposals_log.opening_style END,
                updated_at = excluded.updated_at,
                raw_json = excluded.raw_json
            """,
            (
                pid,
                job_id,
                job_title,
                status,
                viewed,
                boosted,
                connects_bid,
                opening_style,
                created_at,
                now,
                json.dumps(raw_obj, ensure_ascii=False),
            ),
        )
        conn.commit()
    return {
        "proposal_id": pid,
        "job_id": job_id,
        "job_title": job_title,
        "status": status,
        "viewed_by_client": bool(viewed),
        "boosted": bool(boosted),
        "connects_bid": connects_bid,
        "opening_style": opening_style,
        "created_at": created_at,
        "updated_at": now,
    }


def list_proposals(limit: int = 500, *, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM proposals_log ORDER BY created_at DESC LIMIT ?",
            (max(1, min(2000, int(limit or 500))),),
        ).fetchall()
    return [
        {
            "proposal_id": r["proposal_id"],
            "job_id": r["job_id"] or "",
            "job_title": r["job_title"] or "",
            "status": r["status"] or "sent",
            "viewed_by_client": bool(r["viewed_by_client"]),
            "boosted": bool(r["boosted"]),
            "connects_bid": int(r["connects_bid"] or 0),
            "opening_style": r["opening_style"] or "",
            "created_at": r["created_at"] or "",
            "updated_at": r["updated_at"] or "",
            "raw": _safe_json_loads(r["raw_json"], {}),
        }
        for r in rows
    ]


# ---- Contacts ----

def make_contact_key(
    *,
    name: str = "",
    company: str = "",
    work_email: str = "",
    linkedin_url: str = "",
    upwork_room_id: str = "",
) -> str:
    email = (work_email or "").strip().lower()
    if email:
        return f"em:{email}"
    li = (linkedin_url or "").strip().lower().rstrip("/")
    if li:
        return f"li:{li}"
    clean_name = re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()
    clean_co = re.sub(r"[^a-z0-9]+", " ", (company or "").lower()).strip()
    if clean_name and clean_co:
        return f"nc:{clean_name}|{clean_co}"
    if upwork_room_id.strip():
        return f"rm:{upwork_room_id.strip()}"
    if clean_name:
        return f"nm:{clean_name}"
    if clean_co:
        return f"co:{clean_co}"
    return f"ct:{int(time.time() * 1000)}"


_CONTACT_MERGE_FIELDS: tuple[str, ...] = (
    "name",
    "company",
    "upwork_room_id",
    "linkedin_url",
    "work_email",
    "email_status",
    "phone",
    "company_domain",
    "company_summary",
)


def _normalize_contact_payload(contact: dict[str, Any]) -> dict[str, Any]:
    name = sanitize_untrusted_text(contact.get("name") or contact.get("full_name") or "", max_len=120)
    company = sanitize_untrusted_text(contact.get("company") or contact.get("company_name") or "", max_len=120)
    room_id = str(contact.get("upwork_room_id") or contact.get("room_id") or "").strip()[:120]
    linkedin_url = str(contact.get("linkedin_url") or "").strip()[:300]
    work_email = str(contact.get("work_email") or contact.get("email") or "").strip().lower()[:160]
    ckey = str(contact.get("contact_key") or "").strip() or make_contact_key(
        name=name,
        company=company,
        work_email=work_email,
        linkedin_url=linkedin_url,
        upwork_room_id=room_id,
    )
    return {
        "contact_key": ckey,
        "name": name,
        "company": company,
        "upwork_room_id": room_id,
        "source": sanitize_untrusted_text(contact.get("source") or "upwork_chat", max_len=60),
        "linkedin_url": linkedin_url,
        "work_email": work_email,
        "email_status": str(contact.get("email_status") or "").strip().lower()[:40],
        "phone": str(contact.get("phone") or "").strip()[:60],
        "company_domain": normalize_domain(str(contact.get("company_domain") or contact.get("domain") or "")),
        "company_summary": sanitize_untrusted_text(contact.get("company_summary") or "", max_len=500),
        "crm_synced": contact.get("crm_synced") if isinstance(contact.get("crm_synced"), dict) else {},
    }


def upsert_contact(contact: dict[str, Any], *, db_path: str | Path | None = None) -> dict[str, Any]:
    now = utc_iso()
    norm = _normalize_contact_payload(contact)
    ckey = norm["contact_key"]

    with get_connection(db_path) as conn:
        existing = conn.execute("SELECT * FROM contacts WHERE contact_key = ?", (ckey,)).fetchone()
        if existing:
            prev_crm = _safe_json_loads(existing["crm_synced_json"], {})
            prev_crm.update(norm["crm_synced"])
            merged: dict[str, Any] = {
                "contact_key": ckey,
                "source": existing["source"] or norm["source"],
                "crm_synced": prev_crm,
                "first_seen_at": existing["first_seen_at"] or now,
                "updated_at": now,
            }
            for field in _CONTACT_MERGE_FIELDS:
                merged[field] = norm[field] or existing[field] or ""
            conn.execute(
                """
                UPDATE contacts SET
                    name = ?, company = ?, upwork_room_id = ?, source = ?,
                    linkedin_url = ?, work_email = ?, email_status = ?, phone = ?,
                    company_domain = ?, company_summary = ?, crm_synced_json = ?, updated_at = ?
                WHERE contact_key = ?
                """,
                (
                    merged["name"],
                    merged["company"],
                    merged["upwork_room_id"],
                    merged["source"],
                    merged["linkedin_url"],
                    merged["work_email"],
                    merged["email_status"],
                    merged["phone"],
                    merged["company_domain"],
                    merged["company_summary"],
                    json.dumps(prev_crm, ensure_ascii=False),
                    now,
                    ckey,
                ),
            )
            conn.commit()
            return merged

        conn.execute(
            """
            INSERT INTO contacts
                (contact_key, name, company, upwork_room_id, source, linkedin_url,
                 work_email, email_status, phone, company_domain, company_summary,
                 crm_synced_json, first_seen_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ckey,
                norm["name"],
                norm["company"],
                norm["upwork_room_id"],
                norm["source"],
                norm["linkedin_url"],
                norm["work_email"],
                norm["email_status"],
                norm["phone"],
                norm["company_domain"],
                norm["company_summary"],
                json.dumps(norm["crm_synced"], ensure_ascii=False),
                now,
                now,
            ),
        )
        conn.commit()
    return {**norm, "first_seen_at": now, "updated_at": now}


def list_contacts(
    *,
    query: str = "",
    limit: int = 100,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    q = (query or "").strip().lower()
    with get_connection(db_path) as conn:
        if q:
            like = f"%{q}%"
            rows = conn.execute(
                """
                SELECT * FROM contacts
                WHERE LOWER(name) LIKE ? OR LOWER(company) LIKE ? OR LOWER(work_email) LIKE ?
                ORDER BY updated_at DESC LIMIT ?
                """,
                (like, like, like, max(1, min(500, int(limit or 100)))),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM contacts ORDER BY updated_at DESC LIMIT ?",
                (max(1, min(500, int(limit or 100))),),
            ).fetchall()
    return [
        {
            "contact_key": r["contact_key"],
            "name": r["name"] or "",
            "company": r["company"] or "",
            "upwork_room_id": r["upwork_room_id"] or "",
            "source": r["source"] or "",
            "linkedin_url": r["linkedin_url"] or "",
            "work_email": r["work_email"] or "",
            "email_status": r["email_status"] or "",
            "phone": r["phone"] or "",
            "company_domain": r["company_domain"] or "",
            "company_summary": r["company_summary"] or "",
            "crm_synced": _safe_json_loads(r["crm_synced_json"], {}),
            "first_seen_at": r["first_seen_at"] or "",
            "updated_at": r["updated_at"] or "",
        }
        for r in rows
    ]


def mark_contact_crm_synced(
    contact_key: str,
    app_slug: str,
    record_id: str = "",
    *,
    db_path: str | Path | None = None,
) -> None:
    if not contact_key:
        return
    now = utc_iso()
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT crm_synced_json FROM contacts WHERE contact_key = ?", (contact_key,)).fetchone()
        if not row:
            return
        synced = _safe_json_loads(row["crm_synced_json"], {})
        synced[app_slug] = {"synced_at": now, "record_id": str(record_id or "")}
        conn.execute(
            "UPDATE contacts SET crm_synced_json = ?, updated_at = ? WHERE contact_key = ?",
            (json.dumps(synced, ensure_ascii=False), now, contact_key),
        )
        conn.commit()


# ---- Analytics Snapshots & Transactions ----

def save_analytics_snapshot(
    *,
    period_label: str,
    source: str,
    metrics: dict[str, Any] | None = None,
    available_balance: float | None = None,
    pending_amount: float | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    clean_source = (source or "mcp").strip().lower()
    if clean_source not in {"mcp", "csv", "screenshot", "pdf", "invoice"}:
        clean_source = "mcp"
    clean_period = sanitize_untrusted_text(period_label or "Recent activity", max_len=100)
    metrics_obj = dict(metrics or {})

    avail_val = _to_opt_float(available_balance)
    if avail_val is None:
        for key in ("available_balance", "availableBalance", "available"):
            if key in metrics_obj and metrics_obj.get(key) not in (None, ""):
                avail_val = _to_opt_float(metrics_obj.get(key))
                break
    pend_val = _to_opt_float(pending_amount)
    if pend_val is None:
        for key in ("pending_amount", "pendingAmount", "pending_balance", "pendingBalance", "pending"):
            if key in metrics_obj and metrics_obj.get(key) not in (None, ""):
                pend_val = _to_opt_float(metrics_obj.get(key))
                break

    if avail_val is not None:
        avail_val = round(avail_val, 2)
        metrics_obj["available_balance"] = avail_val
    if pend_val is not None:
        pend_val = round(pend_val, 2)
        metrics_obj["pending_amount"] = pend_val

    now = utc_iso()
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO analytics_snapshots
                (period_label, source, metrics_json, available_balance, pending_amount, captured_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                clean_period,
                clean_source,
                json.dumps(metrics_obj, ensure_ascii=False),
                avail_val,
                pend_val,
                now,
            ),
        )
        conn.commit()
        row_id = cur.lastrowid
    return {
        "id": row_id,
        "period_label": clean_period,
        "source": clean_source,
        "metrics": metrics_obj,
        "available_balance": avail_val,
        "pending_amount": pend_val,
        "captured_at": now,
    }


def list_analytics_snapshots(limit: int = 50, *, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM analytics_snapshots ORDER BY id DESC LIMIT ?",
            (max(1, min(200, int(limit or 50))),),
        ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        metrics = _safe_json_loads(r["metrics_json"], {})
        col_keys = set(r.keys())
        avail = _to_opt_float(r["available_balance"]) if "available_balance" in col_keys else None
        if avail is None and metrics.get("available_balance") not in (None, ""):
            avail = _to_opt_float(metrics.get("available_balance"))
        pend = _to_opt_float(r["pending_amount"]) if "pending_amount" in col_keys else None
        if pend is None and metrics.get("pending_amount") not in (None, ""):
            pend = _to_opt_float(metrics.get("pending_amount"))
        if avail is not None and "available_balance" not in metrics:
            metrics["available_balance"] = round(avail, 2)
        if pend is not None and "pending_amount" not in metrics:
            metrics["pending_amount"] = round(pend, 2)
        out.append({
            "id": r["id"],
            "period_label": r["period_label"] or "",
            "source": r["source"] or "mcp",
            "metrics": metrics,
            "available_balance": round(avail, 2) if avail is not None else None,
            "pending_amount": round(pend, 2) if pend is not None else None,
            "captured_at": r["captured_at"] or "",
        })
    return out


def upsert_transactions(txs: list[dict[str, Any]], *, db_path: str | Path | None = None) -> int:
    if not txs:
        return 0
    saved = 0
    with get_connection(db_path) as conn:
        for tx in txs:
            tx_id = str(tx.get("tx_id") or "").strip()
            tx_date = str(tx.get("tx_date") or "").strip()[:20]
            if not tx_id or not tx_date:
                continue
            raw_obj = tx.get("raw") if isinstance(tx.get("raw"), dict) else {}
            tx_type = sanitize_untrusted_text(tx.get("tx_type") or "other", max_len=40).lower() or "other"
            invoice_ref = sanitize_untrusted_text(
                tx.get("invoice_ref") or tx.get("ref_id") or tx.get("reference_id") or "",
                max_len=80,
            )
            status = sanitize_untrusted_text(tx.get("status") or "paid", max_len=40).lower() or "paid"
            description = sanitize_untrusted_text(
                tx.get("description")
                or raw_obj.get("description")
                or raw_obj.get("memo")
                or raw_obj.get("title")
                or "",
                max_len=300,
            )

            # Idempotent dedupe by invoice_ref when tx_id is newly generated for the same invoice
            if invoice_ref:
                existing_id = conn.execute(
                    "SELECT tx_id FROM transactions_log WHERE tx_id = ? LIMIT 1",
                    (tx_id,),
                ).fetchone()
                if not existing_id:
                    existing_ref = conn.execute(
                        "SELECT tx_id FROM transactions_log WHERE LOWER(invoice_ref) = LOWER(?) AND tx_type = ? LIMIT 1",
                        (invoice_ref, tx_type),
                    ).fetchone()
                    if not existing_ref and tx_id.startswith("inv_"):
                        existing_ref = conn.execute(
                            "SELECT tx_id FROM transactions_log WHERE LOWER(invoice_ref) = LOWER(?) "
                            "AND tx_type NOT IN ('fee', 'connects', 'withdrawal') LIMIT 1",
                            (invoice_ref,),
                        ).fetchone()
                    if existing_ref:
                        tx_id = str(existing_ref["tx_id"])

            conn.execute(
                """
                INSERT INTO transactions_log
                    (tx_id, tx_date, tx_type, client_name, contract_type,
                     gross_amount, fee_amount, net_amount, connects_delta, hours,
                     invoice_ref, status, description, raw_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(tx_id) DO UPDATE SET
                    tx_date = excluded.tx_date,
                    tx_type = excluded.tx_type,
                    client_name = CASE WHEN excluded.client_name != '' THEN excluded.client_name ELSE transactions_log.client_name END,
                    contract_type = excluded.contract_type,
                    gross_amount = excluded.gross_amount,
                    fee_amount = excluded.fee_amount,
                    net_amount = excluded.net_amount,
                    connects_delta = excluded.connects_delta,
                    hours = excluded.hours,
                    invoice_ref = CASE WHEN excluded.invoice_ref != '' THEN excluded.invoice_ref ELSE transactions_log.invoice_ref END,
                    status = CASE WHEN excluded.status != '' THEN excluded.status ELSE transactions_log.status END,
                    description = CASE WHEN excluded.description != '' THEN excluded.description ELSE transactions_log.description END,
                    raw_json = excluded.raw_json
                """,
                (
                    tx_id,
                    tx_date,
                    tx_type,
                    sanitize_untrusted_text(tx.get("client_name") or "", max_len=140),
                    sanitize_untrusted_text(tx.get("contract_type") or "other", max_len=40).lower(),
                    _to_float(tx.get("gross_amount"), 0.0),
                    _to_float(tx.get("fee_amount"), 0.0),
                    _to_float(tx.get("net_amount"), 0.0),
                    _to_int(tx.get("connects_delta"), 0),
                    _to_float(tx.get("hours"), 0.0),
                    invoice_ref,
                    status,
                    description,
                    json.dumps(raw_obj, ensure_ascii=False),
                ),
            )
            saved += 1
        conn.commit()
    return saved


_LIST_TX_SQL_ASC = """
SELECT * FROM transactions_log
WHERE (? = '' OR tx_date >= ?)
  AND (? = '' OR tx_date <= ?)
  AND (? = '' OR LOWER(client_name) LIKE ?)
  AND (
      ? = ''
      OR (? = '__invoices__' AND tx_type IN ('hourly', 'fixed', 'bonus'))
      OR (? != '__invoices__' AND LOWER(tx_type) = ?)
  )
ORDER BY tx_date ASC, tx_id ASC
LIMIT ?
"""

_LIST_TX_SQL_DESC = """
SELECT * FROM transactions_log
WHERE (? = '' OR tx_date >= ?)
  AND (? = '' OR tx_date <= ?)
  AND (? = '' OR LOWER(client_name) LIKE ?)
  AND (
      ? = ''
      OR (? = '__invoices__' AND tx_type IN ('hourly', 'fixed', 'bonus'))
      OR (? != '__invoices__' AND LOWER(tx_type) = ?)
  )
ORDER BY tx_date DESC, tx_id DESC
LIMIT ?
"""

_TX_TYPE_FILTER_ALIASES: dict[str, str] = {
    "invoice": "__invoices__",
    "invoices": "__invoices__",
    "earnings": "__invoices__",
    "income": "__invoices__",
    "fees": "fee",
    "service_fee": "fee",
    "payout": "withdrawal",
    "payouts": "withdrawal",
    "withdrawals": "withdrawal",
}


def _row_to_transaction(r: sqlite3.Row) -> dict[str, Any]:
    col_keys = set(r.keys())
    raw_obj = _safe_json_loads(r["raw_json"], {}) if "raw_json" in col_keys else {}
    desc = (
        (r["description"] if "description" in col_keys else "")
        or raw_obj.get("description")
        or raw_obj.get("memo")
        or raw_obj.get("title")
        or ""
    )
    return {
        "tx_id": r["tx_id"],
        "tx_date": r["tx_date"] or "",
        "tx_type": r["tx_type"] or "",
        "client_name": r["client_name"] or "",
        "contract_type": r["contract_type"] or "",
        "gross_amount": float(r["gross_amount"] or 0.0),
        "fee_amount": float(r["fee_amount"] or 0.0),
        "net_amount": float(r["net_amount"] or 0.0),
        "connects_delta": int(r["connects_delta"] or 0),
        "hours": float(r["hours"] or 0.0),
        "invoice_ref": str((r["invoice_ref"] if "invoice_ref" in col_keys else "") or ""),
        "status": str((r["status"] if "status" in col_keys else "") or "paid"),
        "description": str(desc),
    }


def list_transactions(
    limit: int = 2000,
    *,
    start_date: str = "",
    end_date: str = "",
    client: str = "",
    tx_type: str = "",
    order_desc: bool = False,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    s_date = start_date.strip()[:10]
    e_date = end_date.strip()[:10]
    client_low = client.strip().lower()
    client_like = f"%{client_low}%" if client_low else ""
    t_raw = tx_type.strip().lower()
    t_norm = _TX_TYPE_FILTER_ALIASES.get(t_raw, t_raw)
    cap = max(1, min(10000, int(limit or 2000)))

    sql = _LIST_TX_SQL_DESC if order_desc else _LIST_TX_SQL_ASC
    params = (s_date, s_date, e_date, e_date, client_low, client_like, t_norm, t_norm, t_norm, t_norm, cap)
    with get_connection(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_row_to_transaction(r) for r in rows]


# ---- Page Audit ----

def save_page_audit(
    *,
    current_title: str = "",
    suggested_title: str = "",
    current_overview: str = "",
    suggested_overview: str = "",
    current_skills: list[str] | None = None,
    missing_skills: list[str] | None = None,
    portfolio_tips: list[Any] | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    now = utc_iso()
    existing = get_page_audit(db_path=db_path) or {}
    c_title = sanitize_untrusted_text(current_title or existing.get("current_title") or "", max_len=160)
    s_title = sanitize_untrusted_text(suggested_title or existing.get("suggested_title") or "", max_len=160)
    c_over = sanitize_untrusted_text(
        current_overview or existing.get("current_overview") or "",
        max_len=6000,
        preserve_lines=True,
    )
    s_over = sanitize_untrusted_text(
        suggested_overview or existing.get("suggested_overview") or "",
        max_len=6000,
        preserve_lines=True,
    )
    c_skills = [sanitize_untrusted_text(s, max_len=60) for s in (current_skills if current_skills is not None else existing.get("current_skills") or []) if str(s).strip()][:20]
    m_skills = [sanitize_untrusted_text(s, max_len=60) for s in (missing_skills if missing_skills is not None else existing.get("missing_skills") or []) if str(s).strip()][:20]

    raw_tips = portfolio_tips if portfolio_tips is not None else existing.get("portfolio_tips") or []
    clean_tips: list[dict[str, Any]] = []
    for tip in raw_tips[:15]:
        if isinstance(tip, dict):
            item_text = sanitize_untrusted_text(tip.get("item") or tip.get("text") or "", max_len=240)
            if item_text:
                clean_tips.append({
                    "item": item_text,
                    "done": bool(tip.get("done", False)),
                    "category": sanitize_untrusted_text(tip.get("category") or "Portfolio", max_len=40),
                })
        elif str(tip or "").strip():
            clean_tips.append({
                "item": sanitize_untrusted_text(str(tip), max_len=240),
                "done": False,
                "category": "Portfolio",
            })

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO page_audit
                (id, current_title, suggested_title, current_overview, suggested_overview,
                 current_skills_json, missing_skills_json, portfolio_tips_json, updated_at)
            VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                current_title = excluded.current_title,
                suggested_title = excluded.suggested_title,
                current_overview = excluded.current_overview,
                suggested_overview = excluded.suggested_overview,
                current_skills_json = excluded.current_skills_json,
                missing_skills_json = excluded.missing_skills_json,
                portfolio_tips_json = excluded.portfolio_tips_json,
                updated_at = excluded.updated_at
            """,
            (
                c_title,
                s_title,
                c_over,
                s_over,
                json.dumps(c_skills, ensure_ascii=False),
                json.dumps(m_skills, ensure_ascii=False),
                json.dumps(clean_tips, ensure_ascii=False),
                now,
            ),
        )
        conn.commit()
    return {
        "current_title": c_title,
        "suggested_title": s_title,
        "current_overview": c_over,
        "suggested_overview": s_over,
        "current_skills": c_skills,
        "missing_skills": m_skills,
        "portfolio_tips": clean_tips,
        "updated_at": now,
    }


def get_page_audit(db_path: str | Path | None = None) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM page_audit WHERE id = 1").fetchone()
    if not row:
        return None
    return {
        "current_title": row["current_title"] or "",
        "suggested_title": row["suggested_title"] or "",
        "current_overview": row["current_overview"] or "",
        "suggested_overview": row["suggested_overview"] or "",
        "current_skills": _safe_json_loads(row["current_skills_json"], []),
        "missing_skills": _safe_json_loads(row["missing_skills_json"], []),
        "portfolio_tips": _safe_json_loads(row["portfolio_tips_json"], []),
        "updated_at": row["updated_at"] or "",
    }


# ---- Enrichment Cache & Spend Ledger ----

def make_cache_key(
    kind: str,
    *,
    linkedin_url: str = "",
    domain: str = "",
    full_name: str = "",
    company_name: str = "",
) -> str:
    li = (linkedin_url or "").strip().lower().rstrip("/")
    if li:
        return f"{kind}:li:{li}"
    dom = normalize_domain(domain)
    nm = re.sub(r"[^a-z0-9]+", " ", (full_name or "").lower()).strip()
    co = re.sub(r"[^a-z0-9]+", " ", (company_name or "").lower()).strip()
    if nm and dom:
        return f"{kind}:nd:{nm}|{dom}"
    if nm and co:
        return f"{kind}:nc:{nm}|{co}"
    if dom:
        return f"{kind}:dm:{dom}"
    return f"{kind}:raw:{nm or co}"


def cache_get(cache_key: str, *, db_path: str | Path | None = None) -> dict[str, Any] | None:
    if not cache_key:
        return None
    now = time.time()
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT payload_json, expires_at FROM enrichment_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
        if not row:
            return None
        if float(row["expires_at"] or 0.0) < now:
            conn.execute("DELETE FROM enrichment_cache WHERE cache_key = ?", (cache_key,))
            conn.commit()
            return None
    data = _safe_json_loads(row["payload_json"], {})
    return data if isinstance(data, dict) and data else None


def cache_put(
    cache_key: str,
    kind: str,
    payload: dict[str, Any],
    *,
    ttl_sec: int = TTL_EMAIL_SEC,
    db_path: str | Path | None = None,
) -> None:
    if not cache_key or not isinstance(payload, dict):
        return
    now = time.time()
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO enrichment_cache (cache_key, kind, payload_json, expires_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                kind = excluded.kind,
                payload_json = excluded.payload_json,
                expires_at = excluded.expires_at,
                updated_at = excluded.updated_at
            """,
            (
                cache_key,
                kind,
                json.dumps(payload, ensure_ascii=False),
                now + max(60, int(ttl_sec)),
                now,
            ),
        )
        conn.commit()


def record_spend(
    endpoint: str,
    *,
    estimated_usd: float = 0.0,
    actual_usd: float = 0.0,
    db_path: str | Path | None = None,
) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO spend_ledger (day_utc, endpoint, estimated_usd, actual_usd, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (today_utc(), endpoint, float(estimated_usd or 0.0), float(actual_usd or 0.0), time.time()),
        )
        conn.commit()


def get_actual_spend_since(since_ts: float, *, db_path: str | Path | None = None) -> float:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(CASE WHEN actual_usd > 0 THEN actual_usd ELSE estimated_usd END), 0.0) AS total "
            "FROM spend_ledger WHERE created_at >= ?",
            (float(since_ts),),
        ).fetchone()
    return round(float(row["total"] or 0.0), 6) if row else 0.0


def build_report_payload(db_path: str | Path | None = None) -> dict[str, Any]:
    """Build the complete plain-English report payload for the live interactive report."""
    from up_analytics import build_report_payload as _build_payload

    return _build_payload(db_path=db_path)
