"""Lightweight SQLite & cron-job state helpers for seo-telegram cards and callbacks.

Reads from `runtime/seo.db` (matching the 16-table schema) without ever writing
test rows on import, and integrates cleanly with `seo_store` when available.
"""

from __future__ import annotations

import contextlib
from datetime import datetime, timedelta, UTC
import json
import os
from pathlib import Path
import sqlite3
from typing import Any

from ._constants import CRON_JOBS_FILE, HEX12_LEAK_RE, MAX_USER_CRONS, SEO_DB_PATH


def _db_path(override: Path | str | None = None) -> Path:
    if override:
        return Path(override)
    env_override = os.environ.get("SEO_DB_PATH", "").strip()
    return Path(env_override) if env_override else SEO_DB_PATH


def _connect(path: Path, *, readonly: bool = False) -> sqlite3.Connection | None:
    if readonly and not path.exists():
        return None
    if not readonly:
        path.parent.mkdir(parents=True, exist_ok=True)
    uri = f"file:{path}?mode=ro" if readonly else str(path)
    con = sqlite3.connect(uri, uri=readonly, timeout=5.0)
    con.row_factory = sqlite3.Row
    with contextlib.suppress(Exception):
        con.execute("PRAGMA busy_timeout = 5000")
        if not readonly:
            con.execute("PRAGMA journal_mode = WAL")
            con.execute("PRAGMA foreign_keys = ON")
    return con


def _table_exists(con: sqlite3.Connection, name: str) -> bool:
    row = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ? LIMIT 1",
        (name,),
    ).fetchone()
    return row is not None


def _ensure_chat_state_table(con: sqlite3.Connection) -> None:
    # Ensure projects exists if seo_store hasn't run yet; otherwise preserve existing FK.
    if _table_exists(con, "telegram_chat_state"):
        return
    if _table_exists(con, "projects"):
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS telegram_chat_state (
                chat_id             TEXT PRIMARY KEY,
                active_project_id   INTEGER REFERENCES projects(id) ON DELETE SET NULL,
                ux_mode             TEXT NOT NULL DEFAULT 'simple' CHECK (ux_mode IN ('simple', 'pro')),
                updated_at          TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """
        )
    else:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS telegram_chat_state (
                chat_id             TEXT PRIMARY KEY,
                active_project_id   INTEGER,
                ux_mode             TEXT NOT NULL DEFAULT 'simple' CHECK (ux_mode IN ('simple', 'pro')),
                updated_at          TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """
        )
    con.commit()


def get_ux_mode(chat_id: str, *, db_path: Path | str | None = None) -> str:
    cid = str(chat_id or "").strip()
    if not cid:
        return "simple"
    path = _db_path(db_path)
    con = _connect(path, readonly=True)
    if con is None:
        return "simple"
    try:
        if not _table_exists(con, "telegram_chat_state"):
            return "simple"
        row = con.execute(
            "SELECT ux_mode FROM telegram_chat_state WHERE chat_id = ? LIMIT 1",
            (cid,),
        ).fetchone()
        mode = str(row["ux_mode"] or "simple").strip().lower() if row else "simple"
        return mode if mode in {"simple", "pro"} else "simple"
    except Exception:
        return "simple"
    finally:
        con.close()


def set_ux_mode(chat_id: str, mode: str, *, db_path: Path | str | None = None) -> str:
    cid = str(chat_id or "").strip()
    clean = "pro" if str(mode or "").strip().lower() == "pro" else "simple"
    if not cid:
        return clean
    path = _db_path(db_path)
    con = _connect(path, readonly=False)
    if con is None:
        return clean
    try:
        _ensure_chat_state_table(con)
        con.execute(
            """
            INSERT INTO telegram_chat_state (chat_id, ux_mode, updated_at)
            VALUES (?, ?, datetime('now'))
            ON CONFLICT(chat_id) DO UPDATE SET
                ux_mode = excluded.ux_mode,
                updated_at = datetime('now')
            """,
            (cid, clean),
        )
        con.commit()
    finally:
        con.close()
    return clean


def list_projects(*, db_path: Path | str | None = None) -> list[dict[str, Any]]:
    path = _db_path(db_path)
    con = _connect(path, readonly=True)
    if con is None:
        return []
    try:
        if not _table_exists(con, "projects"):
            return []
        rows = con.execute(
            "SELECT * FROM projects WHERE is_active = 1 ORDER BY id ASC"
        ).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []
    finally:
        con.close()


def get_active_project(chat_id: str, *, db_path: Path | str | None = None) -> dict[str, Any] | None:
    projects = list_projects(db_path=db_path)
    if not projects:
        return None
    cid = str(chat_id or "").strip()
    path = _db_path(db_path)
    selected_id: int | None = None
    if cid:
        con = _connect(path, readonly=True)
        if con is not None:
            try:
                if _table_exists(con, "telegram_chat_state"):
                    row = con.execute(
                        "SELECT active_project_id FROM telegram_chat_state WHERE chat_id = ? LIMIT 1",
                        (cid,),
                    ).fetchone()
                    if row and row["active_project_id"] is not None:
                        selected_id = int(row["active_project_id"])
            except Exception:
                selected_id = None
            finally:
                con.close()
    if selected_id is not None:
        for proj in projects:
            if int(proj["id"]) == selected_id:
                return proj
    return projects[0]


def set_active_project(chat_id: str, project_ref: int | str, *, db_path: Path | str | None = None) -> dict[str, Any] | None:
    projects = list_projects(db_path=db_path)
    if not projects:
        return None
    ref_s = str(project_ref or "").strip().lower()
    matched: dict[str, Any] | None = None
    for proj in projects:
        if ref_s in {
            str(proj.get("id") or "").lower(),
            str(proj.get("slug") or "").lower(),
            str(proj.get("domain") or "").lower(),
            str(proj.get("name") or "").lower(),
        }:
            matched = proj
            break
    if matched is None:
        return None
    cid = str(chat_id or "").strip()
    if cid:
        path = _db_path(db_path)
        con = _connect(path, readonly=False)
        if con is not None:
            try:
                _ensure_chat_state_table(con)
                con.execute(
                    """
                    INSERT INTO telegram_chat_state (chat_id, active_project_id, updated_at)
                    VALUES (?, ?, datetime('now'))
                    ON CONFLICT(chat_id) DO UPDATE SET
                        active_project_id = excluded.active_project_id,
                        updated_at = datetime('now')
                    """,
                    (cid, int(matched["id"])),
                )
                con.commit()
            finally:
                con.close()
    return matched


def get_missions(project_id: int, *, db_path: Path | str | None = None) -> list[dict[str, Any]]:
    path = _db_path(db_path)
    con = _connect(path, readonly=True)
    if con is None:
        return []
    try:
        for table, sql in (
            ("missions_and_assets", "SELECT * FROM missions_and_assets WHERE project_id = ? ORDER BY id DESC LIMIT 5"),
            ("weekly_missions", "SELECT * FROM weekly_missions WHERE project_id = ? ORDER BY id DESC LIMIT 5"),
        ):
            if not _table_exists(con, table):
                continue
            rows = con.execute(sql, (int(project_id),)).fetchall()
            return [dict(r) for r in rows]
        return []
    except Exception:
        return []
    finally:
        con.close()


def get_latest_score(project_id: int, *, db_path: Path | str | None = None) -> dict[str, Any] | None:
    path = _db_path(db_path)
    con = _connect(path, readonly=True)
    if con is None:
        return None
    try:
        for table, sql in (
            ("momentum_scores", "SELECT * FROM momentum_scores WHERE project_id = ? ORDER BY id DESC LIMIT 1"),
            ("momentum_snapshots", "SELECT * FROM momentum_snapshots WHERE project_id = ? ORDER BY id DESC LIMIT 1"),
        ):
            if not _table_exists(con, table):
                continue
            row = con.execute(sql, (int(project_id),)).fetchone()
            if row:
                return dict(row)
        return None
    except Exception:
        return None
    finally:
        con.close()


def get_spend_summary(project_id: int | None = None, *, db_path: Path | str | None = None) -> dict[str, float]:
    out = {"today_usd": 0.0, "week_usd": 0.0, "month_usd": 0.0}
    path = _db_path(db_path)
    con = _connect(path, readonly=True)
    if con is None:
        return out
    try:
        if not _table_exists(con, "treg_spend_ledger"):
            return out
        now = datetime.now(UTC).date()
        d_today = now.isoformat()
        d_7 = (now - timedelta(days=6)).isoformat()
        d_30 = (now - timedelta(days=29)).isoformat()

        def _sum(since: str) -> float:
            if project_id is not None:
                row = con.execute(
                    "SELECT COALESCE(SUM(cost_micro), 0) AS total FROM treg_spend_ledger WHERE date_utc >= ? AND (project_id = ? OR project_id IS NULL)",
                    (since, int(project_id)),
                ).fetchone()
            else:
                row = con.execute(
                    "SELECT COALESCE(SUM(cost_micro), 0) AS total FROM treg_spend_ledger WHERE date_utc >= ?",
                    (since,),
                ).fetchone()
            return round(float((row["total"] if row else 0) or 0) / 1_000_000.0, 4)

        out["today_usd"] = _sum(d_today)
        out["week_usd"] = _sum(d_7)
        out["month_usd"] = _sum(d_30)
        return out
    except Exception:
        return out
    finally:
        con.close()


def build_silent_context_line(chat_id: str, *, db_path: Path | str | None = None) -> str:
    """Compact context line injected silently before each LLM turn."""
    with contextlib.suppress(Exception):
        import seo_store  # type: ignore[import-not-found]

        fn = getattr(seo_store, "build_silent_context_line", None)
        if callable(fn):
            line = str(fn(chat_id) or "").strip()
            if line:
                return line
    mode = get_ux_mode(chat_id, db_path=db_path)
    proj = get_active_project(chat_id, db_path=db_path)
    mode_desc = "SIMPLE (plain English, zero unsolicited acronyms)" if mode == "simple" else "PRO (technical details allowed)"
    if proj:
        google_ok = "connected" if (proj.get("gsc_site_url") or proj.get("ga4_property_id")) else "not connected"
        cap = proj.get("daily_budget_usd")
        cap_str = f"user cap ${cap:.2f}/day" if cap else "no spending cap"
        return (
            f"[Tuik SEO Context] Active site: {proj.get('name')} ({proj.get('domain')}) | "
            f"Display mode: {mode_desc} | Google data: {google_ok} | Spend policy: {cap_str}"
        )
    return f"[Tuik SEO Context] No site saved yet | Display mode: {mode_desc} | Spend policy: no spending cap"


def _cron_path(override: Path | str | None = None) -> Path:
    return Path(override) if override else CRON_JOBS_FILE


def list_user_reminders(*, cron_file: Path | str | None = None) -> list[dict[str, Any]] | None:
    path = _cron_path(cron_file)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        return None
    return [
        job
        for job in data["jobs"]
        if isinstance(job, dict) and not str(job.get("name") or "").startswith("system_")
    ]


def mutate_user_reminder(op: str, job_id: str, *, cron_file: Path | str | None = None) -> tuple[bool, str]:
    path = _cron_path(cron_file)
    if not path.exists():
        return False, "No scheduled check-ins found yet."
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return False, "Could not read your scheduled check-ins."
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        return False, "Could not read your scheduled check-ins."

    jobs = data["jobs"]
    if op == "resume":
        other_active = sum(
            1
            for j in jobs
            if isinstance(j, dict)
            and str(j.get("id") or "") != str(job_id)
            and j.get("enabled", True) is not False
            and not str(j.get("name") or "").startswith("system_")
        )
        if other_active >= MAX_USER_CRONS:
            return False, f"You already have {MAX_USER_CRONS} active check-ins."

    new_jobs: list[dict[str, Any]] = []
    found = False
    target_name = ""
    for job in jobs:
        if not isinstance(job, dict):
            continue
        if str(job.get("id") or "") == str(job_id):
            if str(job.get("name") or "").startswith("system_"):
                return False, "Built-in maintenance jobs cannot be modified."
            found = True
            target_name = HEX12_LEAK_RE.sub("", str(job.get("name") or "Check-in")).strip() or "Check-in"
            if op == "remove":
                continue
            if op in {"pause", "resume"}:
                job["enabled"] = op == "resume"
                job["state"] = "active" if op == "resume" else "paused"
        new_jobs.append(job)

    if not found:
        return False, "That check-in was already removed."

    data["jobs"] = new_jobs
    tmp = path.with_suffix(".json.tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    finally:
        os.close(fd)
    os.replace(str(tmp), str(path))
    os.chmod(str(path), 0o600)

    verbs = {"pause": "Paused", "resume": "Resumed", "remove": "Deleted"}
    return True, f"{verbs.get(op, 'Updated')} '{target_name}'."
