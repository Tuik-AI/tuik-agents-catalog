"""SQLite store for Celeste's multi-person chart directory, geocode cache, and live source cache."""

from __future__ import annotations

from datetime import UTC, datetime
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from typing import Any
from zoneinfo import ZoneInfo

PROFILE_DIR = Path(__file__).resolve().parents[2]
RUNTIME_DIR = PROFILE_DIR / "runtime"
DB_PATH = RUNTIME_DIR / "astro.db"
IMAGE_CACHE_DIR = PROFILE_DIR / "cache" / "images"

_OWNER_ALIASES = frozenset({"me", "self", "owner", "my", "eu", "proprio", "próprio", "meu", "yo", "moi"})
_STYLE_ALIASES = {
    "pratico": "practical",
    "practico": "practical",
    "pratique": "practical",
    "practical": "practical",
    "profundo": "deep",
    "profond": "deep",
    "deep": "deep",
}


def get_env_var(key: str, default: str = "") -> str:
    multiplex = False
    try:
        from agent.secret_scope import current_secret_scope, is_multiplex_active

        multiplex = bool(is_multiplex_active())
        scope = current_secret_scope()
        scoped = str((scope or {}).get(key) or "").strip()
        if scoped:
            return scoped
    except Exception:
        multiplex = False

    env_file = PROFILE_DIR / ".env"
    if env_file.is_file():
        try:
            for raw in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() == key:
                    val = v.strip().strip("'\"")
                    if val:
                        return val
        except OSError:
            pass
    return default if multiplex else (os.environ.get(key, "").strip() or default)


def _connect() -> sqlite3.Connection:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(DB_PATH), timeout=5.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=5000")
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slug TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            is_owner INTEGER NOT NULL DEFAULT 0,
            relation TEXT NOT NULL DEFAULT 'other',
            sun_sign_hint TEXT DEFAULT '',
            birth_date TEXT DEFAULT '',
            birth_time TEXT DEFAULT '',
            birth_time_known INTEGER NOT NULL DEFAULT 0,
            birth_city TEXT DEFAULT '',
            birth_country TEXT DEFAULT '',
            birth_lat REAL,
            birth_lon REAL,
            birth_tz TEXT DEFAULT '',
            current_city TEXT DEFAULT '',
            current_country TEXT DEFAULT '',
            current_lat REAL,
            current_lon REAL,
            current_tz TEXT DEFAULT 'UTC',
            house_system TEXT NOT NULL DEFAULT 'P',
            reading_style TEXT NOT NULL DEFAULT 'practical',
            notes TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS geocode_cache (
            query_key TEXT PRIMARY KEY,
            city TEXT NOT NULL,
            country TEXT NOT NULL,
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            tz TEXT NOT NULL,
            cached_at REAL NOT NULL
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS source_cache (
            cache_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            fetched_at REAL NOT NULL
        )
        """
    )
    con.commit()
    return con


def slugify_name(name: str) -> str:
    from astro_constants import strip_accents

    s = re.sub(r"[^a-z0-9]+", "-", strip_accents(name)).strip("-")
    return s or "person"


def _pick_profile_field(data: dict[str, Any], existing: sqlite3.Row | None, key: str, default: Any = "") -> Any:
    if key in data and data[key] is not None and data[key] != "":
        return data[key]
    if existing is not None and existing[key] is not None:
        return existing[key]
    return default


def _build_profile_row(data: dict[str, Any], existing: sqlite3.Row | None, slug: str, name: str, now_iso: str) -> dict[str, Any]:
    is_owner = 1 if data.get("is_owner") else 0

    def pick(key: str, default: Any = "") -> Any:
        return _pick_profile_field(data, existing, key, default)

    birth_time = str(pick("birth_time", "") or "").strip()
    if "birth_time_known" in data and data["birth_time_known"] is not None:
        birth_time_known = 1 if data["birth_time_known"] else 0
    else:
        birth_time_known = 1 if birth_time else (int(existing["birth_time_known"]) if existing else 0)
    raw_style = str(pick("reading_style", "practical") or "practical").strip().lower()
    return {
        "slug": slug,
        "name": name,
        "is_owner": is_owner if "is_owner" in data else (int(existing["is_owner"]) if existing else 0),
        "relation": str(pick("relation", "self" if is_owner else "other")).strip().lower(),
        "sun_sign_hint": str(pick("sun_sign_hint", "")).strip(),
        "birth_date": str(pick("birth_date", "")).strip(),
        "birth_time": birth_time,
        "birth_time_known": birth_time_known,
        "birth_city": str(pick("birth_city", "")).strip(),
        "birth_country": str(pick("birth_country", "")).strip(),
        "birth_lat": pick("birth_lat", None),
        "birth_lon": pick("birth_lon", None),
        "birth_tz": str(pick("birth_tz", "")).strip(),
        "current_city": str(pick("current_city", "")).strip(),
        "current_country": str(pick("current_country", "")).strip(),
        "current_lat": pick("current_lat", None),
        "current_lon": pick("current_lon", None),
        "current_tz": str(pick("current_tz", "UTC") or "UTC").strip(),
        "house_system": str(pick("house_system", "P") or "P").strip().upper()[:1],
        "reading_style": _STYLE_ALIASES.get(raw_style, "practical"),
        "notes": str(pick("notes", "")).strip(),
        "created_at": existing["created_at"] if existing else now_iso,
        "updated_at": now_iso,
    }


def upsert_profile(data: dict[str, Any]) -> dict[str, Any]:
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError("A name is required to save a profile.")
    slug = str(data.get("slug") or slugify_name(name)).strip().lower()
    now_iso = datetime.now(UTC).isoformat()

    con = _connect()
    try:
        existing = con.execute("SELECT * FROM profiles WHERE slug = ?", (slug,)).fetchone()
        if data.get("is_owner"):
            con.execute("UPDATE profiles SET is_owner = 0 WHERE slug != ?", (slug,))
        row_vals = _build_profile_row(data, existing, slug, name, now_iso)

        con.execute(
            """
            INSERT INTO profiles (
                slug, name, is_owner, relation, sun_sign_hint,
                birth_date, birth_time, birth_time_known,
                birth_city, birth_country, birth_lat, birth_lon, birth_tz,
                current_city, current_country, current_lat, current_lon, current_tz,
                house_system, reading_style, notes, created_at, updated_at
            ) VALUES (
                :slug, :name, :is_owner, :relation, :sun_sign_hint,
                :birth_date, :birth_time, :birth_time_known,
                :birth_city, :birth_country, :birth_lat, :birth_lon, :birth_tz,
                :current_city, :current_country, :current_lat, :current_lon, :current_tz,
                :house_system, :reading_style, :notes, :created_at, :updated_at
            )
            ON CONFLICT(slug) DO UPDATE SET
                name=excluded.name,
                is_owner=excluded.is_owner,
                relation=excluded.relation,
                sun_sign_hint=excluded.sun_sign_hint,
                birth_date=excluded.birth_date,
                birth_time=excluded.birth_time,
                birth_time_known=excluded.birth_time_known,
                birth_city=excluded.birth_city,
                birth_country=excluded.birth_country,
                birth_lat=excluded.birth_lat,
                birth_lon=excluded.birth_lon,
                birth_tz=excluded.birth_tz,
                current_city=excluded.current_city,
                current_country=excluded.current_country,
                current_lat=excluded.current_lat,
                current_lon=excluded.current_lon,
                current_tz=excluded.current_tz,
                house_system=excluded.house_system,
                reading_style=excluded.reading_style,
                notes=excluded.notes,
                updated_at=excluded.updated_at
            """,
            row_vals,
        )
        con.commit()
        row = con.execute("SELECT * FROM profiles WHERE slug = ?", (slug,)).fetchone()
        return dict(row) if row else row_vals
    finally:
        con.close()


def get_profile(identifier: str = "") -> dict[str, Any] | None:
    ident = (identifier or "").strip()
    con = _connect()
    try:
        if not ident or ident.lower() in _OWNER_ALIASES:
            row = con.execute("SELECT * FROM profiles WHERE is_owner = 1 LIMIT 1").fetchone()
            if row:
                return dict(row)
            if not ident:
                return None
        slug = slugify_name(ident)
        row = con.execute("SELECT * FROM profiles WHERE slug = ? LIMIT 1", (slug,)).fetchone()
        if row:
            return dict(row)
        row = con.execute("SELECT * FROM profiles WHERE LOWER(name) LIKE ? LIMIT 1", (f"%{ident.lower()}%",)).fetchone()
        return dict(row) if row else None
    finally:
        con.close()


def list_profiles() -> list[dict[str, Any]]:
    con = _connect()
    try:
        rows = con.execute("SELECT * FROM profiles ORDER BY is_owner DESC, name ASC").fetchall()
        return [dict(r) for r in rows]
    finally:
        con.close()


def delete_profile(identifier: str) -> bool:
    prof = get_profile(identifier)
    if not prof:
        return False
    con = _connect()
    try:
        cur = con.execute("DELETE FROM profiles WHERE slug = ?", (prof["slug"],))
        con.commit()
        return cur.rowcount > 0
    finally:
        con.close()


def get_geocode_cache(query_key: str) -> dict[str, Any] | None:
    con = _connect()
    try:
        row = con.execute("SELECT * FROM geocode_cache WHERE query_key = ?", (query_key,)).fetchone()
        return dict(row) if row else None
    finally:
        con.close()


def set_geocode_cache(query_key: str, city: str, country: str, lat: float, lon: float, tz: str) -> None:
    con = _connect()
    try:
        con.execute(
            """
            INSERT OR REPLACE INTO geocode_cache (query_key, city, country, lat, lon, tz, cached_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (query_key, city, country, float(lat), float(lon), tz, time.time()),
        )
        con.commit()
    finally:
        con.close()


def get_source_cache(cache_key: str, ttl_seconds: float = 7200.0) -> Any | None:
    con = _connect()
    try:
        row = con.execute("SELECT payload_json, fetched_at FROM source_cache WHERE cache_key = ?", (cache_key,)).fetchone()
        if not row:
            return None
        if (time.time() - float(row["fetched_at"])) > ttl_seconds:
            return None
        return json.loads(row["payload_json"])
    except Exception:
        return None
    finally:
        con.close()


def set_source_cache(cache_key: str, payload: Any) -> None:
    con = _connect()
    try:
        con.execute(
            "INSERT OR REPLACE INTO source_cache (cache_key, payload_json, fetched_at) VALUES (?, ?, ?)",
            (cache_key, json.dumps(payload, ensure_ascii=False), time.time()),
        )
        con.commit()
    finally:
        con.close()


def _format_owner_context(owner: dict[str, Any] | None) -> str:
    if not owner:
        return (
            "No primary profile saved yet. If the user is starting fresh or asking for personal readings, "
            "warmly invite them to set up their profile (name, birth date or sun sign, optional birth time, "
            "birth city, current city, and optional scheduled briefings), while always answering what they asked first."
        )
    sign_bit = owner.get("sun_sign_hint") or "pending"
    bdate = owner.get("birth_date") or "no birth date yet"
    btime = owner.get("birth_time") if owner.get("birth_time_known") else "birth time unknown"
    cur_city = owner.get("current_city") or owner.get("birth_city") or "not set"
    house_lbl = "Placidus" if owner.get("house_system", "P") == "P" else "Whole Sign"
    return (
        f"Primary user: {owner['name']} (sign: {sign_bit}, born: {bdate} {btime} in "
        f"{owner.get('birth_city') or '?'}, lives in: {cur_city}, style: {owner.get('reading_style', 'practical')}, "
        f"houses: {house_lbl})."
    )


def build_silent_context_line() -> str:
    """Inject live local clock, owner profile status, and saved directory summary pre-LLM."""
    profiles = list_profiles()
    owner = next((p for p in profiles if p.get("is_owner")), None)
    tz_name = (owner or {}).get("current_tz") or "UTC"
    try:
        now_local = datetime.now(ZoneInfo(tz_name))
    except Exception:
        tz_name = "UTC"
        now_local = datetime.now(ZoneInfo(tz_name))

    date_str = now_local.strftime("%Y-%m-%d %H:%M")
    default_lang = get_env_var("TUIK_AGENT_LANG", "en-US") or "en-US"
    parts = [
        f"[SILENT CONTEXT: Local time is {date_str} ({tz_name}). Default language: {default_lang}.",
        _format_owner_context(owner),
    ]
    if profiles:
        summary = ", ".join(f"{p['name']} ({p['relation']})" for p in profiles[:10])
        parts.append(f"Saved directory ({len(profiles)}): {summary}.")
    parts.append("]")
    return " ".join(parts)
