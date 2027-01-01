"""Multi-site SQLite WAL store for Tuik SEO Agent (16 tables, 11 indexes).

Non-negotiable rules enforced here:
- ``projects.daily_budget_usd`` defaults to ``NULL`` (unlimited — ZERO default caps).
  Budget checks only throttle if a user explicitly sets a positive cap.
- ``telegram_chat_state.ux_mode`` defaults to ``'simple'`` (Plain-English Mode).
- ``PRAGMA journal_mode=WAL``, ``PRAGMA busy_timeout=5000``, ``PRAGMA foreign_keys=ON``.
- ``api_cache`` isolates per-project private telemetry via ``project_id ON DELETE CASCADE``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any

from seo_constants import (
    CADENCE_MODES,
    DEFAULT_CADENCE_MODE,
    DEFAULT_DB_PATH,
    DEFAULT_UX_MODE,
    UX_MODES,
    classify_page_type,
)

# Exact 16-table / 11-index DDL matching seo_treg_agent_plan.md §5.1
# WITH Marco's non-negotiable override: projects.daily_budget_usd REAL DEFAULT NULL (unlimited).
SCHEMA_DDL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;

-- 1. Multi-site portfolio (strict per-project isolation & cron chat routing; NO default daily cap!)
CREATE TABLE IF NOT EXISTS projects (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    slug                TEXT NOT NULL UNIQUE,
    name                TEXT NOT NULL,
    domain              TEXT NOT NULL UNIQUE,
    base_url            TEXT NOT NULL,
    telegram_chat_id    TEXT,
    language            TEXT NOT NULL DEFAULT 'en',
    country_code        TEXT NOT NULL DEFAULT 'US',
    cadence_mode        TEXT NOT NULL DEFAULT 'standard' CHECK (cadence_mode IN ('light', 'standard', 'power')),
    daily_budget_usd    REAL DEFAULT NULL CHECK (daily_budget_usd IS NULL OR daily_budget_usd > 0),
    treg_end_user_id    TEXT,
    gsc_site_url        TEXT,
    ga4_property_id     TEXT,
    brand_facts_json    TEXT NOT NULL DEFAULT '{}',
    streak_weeks        INTEGER NOT NULL DEFAULT 0,
    paused_until_utc    TEXT,
    is_active           INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 2. Active Telegram chat -> selected site & Plain-English/Pro UX mode
CREATE TABLE IF NOT EXISTS telegram_chat_state (
    chat_id             TEXT PRIMARY KEY,
    active_project_id   INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    ux_mode             TEXT NOT NULL DEFAULT 'simple' CHECK (ux_mode IN ('simple', 'pro')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 3. Competitor watchlist & page-change monitors
CREATE TABLE IF NOT EXISTS competitors (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id          INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name                TEXT NOT NULL,
    domain              TEXT NOT NULL,
    pricing_url         TEXT,
    sitemap_url         TEXT,
    treg_watch_id       TEXT,
    last_pricing_hash   TEXT,
    last_sitemap_count  INTEGER DEFAULT 0,
    last_checked_at     TEXT,
    notes_json          TEXT NOT NULL DEFAULT '{}',
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(project_id, domain)
);

-- 4. Tracked keywords (commercial intent + zero-click survival scoring)
CREATE TABLE IF NOT EXISTS tracked_keywords (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id           INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    keyword              TEXT NOT NULL,
    cluster_name         TEXT,
    target_url           TEXT,
    intent               TEXT DEFAULT 'commercial' CHECK (intent IN ('transactional', 'commercial', 'informational', 'navigational')),
    search_volume        INTEGER,
    keyword_difficulty   REAL,
    click_survival_score REAL,
    priority             INTEGER NOT NULL DEFAULT 50,
    is_active            INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at           TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(project_id, keyword)
);

-- 5. Longitudinal SERP + optional GSC snapshots (includes multi-URL cannibalization tracking)
CREATE TABLE IF NOT EXISTS serp_snapshots (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    keyword_id           INTEGER NOT NULL REFERENCES tracked_keywords(id) ON DELETE CASCADE,
    captured_date        TEXT NOT NULL,
    provider_tool_id     TEXT NOT NULL,
    rank_position        INTEGER,
    ranking_url          TEXT,
    own_urls_seen_json   TEXT NOT NULL DEFAULT '[]',
    has_ai_overview      INTEGER NOT NULL DEFAULT 0 CHECK (has_ai_overview IN (0, 1)),
    cited_in_aio         INTEGER NOT NULL DEFAULT 0 CHECK (cited_in_aio IN (0, 1)),
    paa_questions_json   TEXT NOT NULL DEFAULT '[]',
    top_competitors_json TEXT NOT NULL DEFAULT '[]',
    gsc_clicks_28d       INTEGER,
    gsc_impressions_28d  INTEGER,
    gsc_ctr_28d          REAL,
    created_at           TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(keyword_id, captured_date)
);

-- 6. Crawled pages & deterministic local technical/on-page metrics
CREATE TABLE IF NOT EXISTS crawled_pages (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id          INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    url                 TEXT NOT NULL,
    page_type           TEXT NOT NULL DEFAULT 'other' CHECK (page_type IN ('home', 'money', 'vs', 'blog', 'docs', 'tool', 'other')),
    http_status         INTEGER,
    raw_html_chars      INTEGER,
    js_html_chars       INTEGER,
    ssr_parity_ratio    REAL,
    title_text          TEXT,
    title_chars         INTEGER,
    title_pixel_est     INTEGER,
    meta_desc           TEXT,
    h1_count            INTEGER DEFAULT 0,
    h1_text             TEXT,
    qa_h2_count         INTEGER DEFAULT 0,
    html_table_count    INTEGER DEFAULT 0,
    word_count          INTEGER DEFAULT 0,
    canonical_url       TEXT,
    is_indexable        INTEGER NOT NULL DEFAULT 1 CHECK (is_indexable IN (0, 1)),
    jsonld_types_json   TEXT NOT NULL DEFAULT '[]',
    slop_hits_count     INTEGER DEFAULT 0,
    click_depth         INTEGER,
    contextual_inlinks  INTEGER DEFAULT 0,
    lighthouse_perf     REAL,
    lighthouse_seo      REAL,
    lcp_ms              REAL,
    cls_score           REAL,
    content_hash        TEXT,
    last_crawled_at     TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(project_id, url)
);

-- 7. Contextual internal-link graph (excluding nav/header/footer chrome)
CREATE TABLE IF NOT EXISTS internal_links (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id          INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    source_url          TEXT NOT NULL,
    target_url          TEXT NOT NULL,
    anchor_text         TEXT NOT NULL,
    in_upper_40_pct     INTEGER NOT NULL DEFAULT 0 CHECK (in_upper_40_pct IN (0, 1)),
    captured_at         TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(project_id, source_url, target_url, anchor_text)
);

-- 8. Technical / on-page regression & drift log
CREATE TABLE IF NOT EXISTS page_diffs (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id          INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    url                 TEXT NOT NULL,
    diff_type           TEXT NOT NULL CHECK (diff_type IN ('status_change', 'noindex_added', 'title_changed', 'h1_changed', 'ssr_drop', 'schema_error', 'content_changed')),
    severity            TEXT NOT NULL DEFAULT 'info' CHECK (severity IN ('fatal', 'warn', 'info')),
    before_val          TEXT,
    after_val           TEXT,
    detected_at         TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 9. AEO / GEO buyer-word vs. category-word prompt library
CREATE TABLE IF NOT EXISTS aeo_prompts (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id          INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    prompt_text         TEXT NOT NULL,
    prompt_type         TEXT NOT NULL CHECK (prompt_type IN ('buyer_words', 'category_words', 'branded_accuracy')),
    is_active           INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(project_id, prompt_text)
);

-- 10. Multi-engine AI visibility snapshots (separating Mentions vs. Cited URLs / Ghost Citations)
CREATE TABLE IF NOT EXISTS aeo_snapshots (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    prompt_id             INTEGER NOT NULL REFERENCES aeo_prompts(id) ON DELETE CASCADE,
    captured_date         TEXT NOT NULL,
    engine                TEXT NOT NULL CHECK (engine IN ('chatgpt', 'google_ai_mode', 'google_aio', 'gemini', 'perplexity', 'claude', 'bing_ai_mode')),
    run_index             INTEGER NOT NULL DEFAULT 1 CHECK (run_index >= 1),
    brand_mentioned       INTEGER NOT NULL DEFAULT 0 CHECK (brand_mentioned IN (0, 1)),
    brand_recommended     INTEGER NOT NULL DEFAULT 0 CHECK (brand_recommended IN (0, 1)),
    own_url_cited         INTEGER NOT NULL DEFAULT 0 CHECK (own_url_cited IN (0, 1)),
    ghost_citation        INTEGER NOT NULL DEFAULT 0 CHECK (ghost_citation IN (0, 1)),
    mention_position      INTEGER,
    diagnosis_label       TEXT CHECK (diagnosis_label IN ('won', 'open_ground', 'not_in_running', 'cited_not_picked', 'named_not_picked', 'wrong_facts')),
    brand_confusion_flag  INTEGER NOT NULL DEFAULT 0 CHECK (brand_confusion_flag IN (0, 1)),
    competitors_seen_json TEXT NOT NULL DEFAULT '[]',
    cited_urls_json       TEXT NOT NULL DEFAULT '[]',
    sanitized_excerpt     TEXT,
    created_at            TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(prompt_id, captured_date, engine, run_index)
);

-- 11. Zero-lag buyer-intent community threads & PR opportunities
CREATE TABLE IF NOT EXISTS buyer_opportunities (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id          INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    source_type         TEXT NOT NULL CHECK (source_type IN ('reddit', 'x', 'youtube', 'hackernews', 'producthunt', 'unlinked_mention', 'broken_link', 'competitor_ambush')),
    source_url          TEXT NOT NULL,
    title_sanitized     TEXT NOT NULL,
    excerpt_sanitized   TEXT,
    intent_score        INTEGER NOT NULL DEFAULT 5 CHECK (intent_score BETWEEN 1 AND 10),
    google_page1_rank   INTEGER,
    draft_action_md     TEXT,
    status              TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'sent', 'acted', 'dismissed')),
    discovered_at       TEXT NOT NULL DEFAULT (datetime('now')),
    acted_at            TEXT,
    UNIQUE(project_id, source_url)
);

-- 12. Weekly Ship Missions & Compounding Shipped Asset Vault (+14/+30/+60d Checkbacks)
CREATE TABLE IF NOT EXISTS missions_and_assets (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id           INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    week_iso             TEXT NOT NULL,
    skill_name           TEXT NOT NULL,
    title                TEXT NOT NULL,
    target_url           TEXT,
    deliverable_md       TEXT NOT NULL,
    verify_rule_json     TEXT NOT NULL DEFAULT '{}',
    status               TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'active', 'snoozed', 'shipped', 'verified_live', 'skipped')),
    shipped_at           TEXT,
    verified_live_at     TEXT,
    checkback_14d_due    TEXT,
    checkback_30d_due    TEXT,
    checkback_60d_due    TEXT,
    checkback_notes_json TEXT NOT NULL DEFAULT '[]',
    created_at           TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 13. Directory & MCP/Agent Registry Wave Tracker
CREATE TABLE IF NOT EXISTS directory_submissions (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id          INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    wave                INTEGER NOT NULL CHECK (wave BETWEEN 1 AND 5),
    directory_name      TEXT NOT NULL,
    submit_url          TEXT NOT NULL,
    listing_url         TEXT,
    status              TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'submitted', 'live', 'rejected')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(project_id, directory_name)
);

-- 14. Weekly 4-pillar Leading + Lagging Momentum Score history
CREATE TABLE IF NOT EXISTS momentum_scores (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id          INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    week_iso            TEXT NOT NULL,
    total_score         INTEGER NOT NULL CHECK (total_score BETWEEN 0 AND 100),
    tech_health_25      REAL NOT NULL CHECK (tech_health_25 BETWEEN 0 AND 25),
    ship_velocity_25    REAL NOT NULL CHECK (ship_velocity_25 BETWEEN 0 AND 25),
    offsite_aeo_25      REAL NOT NULL CHECK (offsite_aeo_25 BETWEEN 0 AND 25),
    search_traction_25  REAL NOT NULL CHECK (search_traction_25 BETWEEN 0 AND 25),
    assets_verified     INTEGER NOT NULL DEFAULT 0,
    ai_mention_share    REAL NOT NULL DEFAULT 0.0,
    ai_citation_share   REAL NOT NULL DEFAULT 0.0,
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(project_id, week_iso)
);

-- 15. Transparent treg.to spend ledger (micro-USD precision from X-Treg-Cost-Micro)
CREATE TABLE IF NOT EXISTS treg_spend_ledger (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id          INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    date_utc            TEXT NOT NULL,
    treg_call_id        TEXT,
    tool_id             TEXT NOT NULL,
    cost_micro          INTEGER NOT NULL DEFAULT 0 CHECK (cost_micro >= 0),
    cache_hit           INTEGER NOT NULL DEFAULT 0 CHECK (cache_hit IN (0, 1)),
    result_state        TEXT,
    http_status         INTEGER,
    created_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 16. Local SQLite TTL cache (NULL project_id = shared public catalog; non-NULL = private telemetry purged on project delete)
CREATE TABLE IF NOT EXISTS api_cache (
    cache_key           TEXT PRIMARY KEY,
    project_id          INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    tool_id             TEXT NOT NULL,
    response_json       TEXT NOT NULL,
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    expires_at          TEXT NOT NULL
);

-- Exact 11 explicit indexes from §5.1
CREATE INDEX IF NOT EXISTS idx_serp_kw_date ON serp_snapshots(keyword_id, captured_date DESC);
CREATE INDEX IF NOT EXISTS idx_pages_proj_type ON crawled_pages(project_id, page_type);
CREATE INDEX IF NOT EXISTS idx_diffs_proj_date ON page_diffs(project_id, detected_at DESC);
CREATE INDEX IF NOT EXISTS idx_links_proj_target ON internal_links(project_id, target_url);
CREATE INDEX IF NOT EXISTS idx_aeo_prompt_date ON aeo_snapshots(prompt_id, captured_date DESC, engine);
CREATE INDEX IF NOT EXISTS idx_opps_proj_status ON buyer_opportunities(project_id, status, intent_score DESC);
CREATE INDEX IF NOT EXISTS idx_missions_proj_status ON missions_and_assets(project_id, status, week_iso);
CREATE INDEX IF NOT EXISTS idx_missions_checkbacks ON missions_and_assets(status, checkback_14d_due, checkback_30d_due, checkback_60d_due);
CREATE INDEX IF NOT EXISTS idx_spend_date_proj ON treg_spend_ledger(date_utc, project_id);
CREATE INDEX IF NOT EXISTS idx_cache_expires ON api_cache(expires_at);
CREATE INDEX IF NOT EXISTS idx_cache_proj ON api_cache(project_id);

-- Friendly read-only alias views (do not alter the 16-table / 11-index counts)
CREATE VIEW IF NOT EXISTS ai_visibility_runs AS SELECT * FROM aeo_snapshots;
CREATE VIEW IF NOT EXISTS weekly_missions AS SELECT * FROM missions_and_assets;
CREATE VIEW IF NOT EXISTS shipped_assets AS SELECT * FROM missions_and_assets WHERE status IN ('shipped', 'verified_live');
CREATE VIEW IF NOT EXISTS momentum_snapshots AS SELECT * FROM momentum_scores;
"""


def utc_now_str() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")


def utc_today_str() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def current_week_iso(now: datetime | None = None) -> str:
    dt = now or datetime.now(UTC)
    iso = dt.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def normalize_domain(raw: str) -> str:
    val = (raw or "").strip().lower()
    if not val:
        return ""
    val = re.sub(r"^https?://", "", val)
    val = val.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0].strip()
    if ":" in val and not val.startswith("["):
        val = val.split(":", 1)[0]
    if val.startswith("www."):
        val = val[4:]
    return val


def slugify(text: str, fallback: str = "site") -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", (text or "").strip().lower()).strip("-")
    return cleaned[:48] if cleaned else fallback


def _safe_json_loads(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return dict(row)


def resolve_db_path(db_path: str | Path | None = None) -> Path:
    if db_path is not None:
        return Path(db_path)
    env_override = os.environ.get("SEO_DB_PATH", "").strip()
    if env_override:
        return Path(env_override)
    return DEFAULT_DB_PATH


class SeoStore:
    """Thread/process-safe SQLite WAL store for multi-site SEO & AI visibility state."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = resolve_db_path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_DDL)

    # ------------------------------------------------------------------
    # 1 & 2. Projects & Telegram Chat State
    # ------------------------------------------------------------------
    def add_or_update_project(
        self,
        domain: str,
        *,
        name: str = "",
        base_url: str = "",
        telegram_chat_id: str | None = None,
        language: str = "en",
        country_code: str = "US",
        cadence_mode: str = DEFAULT_CADENCE_MODE,
        daily_budget_usd: float | None = None,
        clear_daily_budget: bool = False,
        treg_end_user_id: str | None = None,
        gsc_site_url: str | None = None,
        ga4_property_id: str | None = None,
        brand_facts: dict[str, Any] | None = None,
        set_active: bool = True,
        chat_id: str | None = None,
    ) -> dict[str, Any]:
        norm_dom = normalize_domain(domain)
        if not norm_dom:
            raise ValueError("A valid website domain is required.")
        clean_name = (name or "").strip() or norm_dom.split(".", 1)[0].replace("-", " ").title()
        clean_base = (base_url or "").strip() or f"https://{norm_dom}"
        if not clean_base.startswith(("http://", "https://")):
            clean_base = f"https://{clean_base}"
        clean_base = clean_base.rstrip("/")
        clean_cadence = cadence_mode if cadence_mode in CADENCE_MODES else DEFAULT_CADENCE_MODE
        clean_lang = (language or "en").strip().lower()[:12] or "en"
        clean_country = (country_code or "US").strip().upper()[:4] or "US"

        def _valid_tg_id(raw_val: Any) -> str | None:
            s = str(raw_val or "").strip()
            return s if (s and s.lstrip("-").isdigit()) else None

        clean_tg_id = _valid_tg_id(telegram_chat_id) or _valid_tg_id(chat_id)

        budget_val: float | None = None
        if not clear_daily_budget and daily_budget_usd is not None:
            parsed = float(daily_budget_usd)
            budget_val = None if parsed <= 0 else round(parsed, 4)

        now = utc_now_str()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM projects WHERE domain = ?", (norm_dom,)
            ).fetchone()
            if existing:
                proj_id = int(existing["id"])
                merged_facts = _safe_json_loads(existing["brand_facts_json"], {})
                if isinstance(brand_facts, dict):
                    merged_facts.update(brand_facts)
                next_budget = (
                    None
                    if clear_daily_budget
                    else (budget_val if daily_budget_usd is not None else existing["daily_budget_usd"])
                )
                conn.execute(
                    """
                    UPDATE projects
                    SET name = ?,
                        base_url = ?,
                        telegram_chat_id = COALESCE(?, telegram_chat_id),
                        language = ?,
                        country_code = ?,
                        cadence_mode = ?,
                        daily_budget_usd = ?,
                        treg_end_user_id = COALESCE(?, treg_end_user_id),
                        gsc_site_url = COALESCE(?, gsc_site_url),
                        ga4_property_id = COALESCE(?, ga4_property_id),
                        brand_facts_json = ?,
                        is_active = 1,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        clean_name if name else existing["name"],
                        clean_base if base_url else existing["base_url"],
                        clean_tg_id,
                        clean_lang if language else existing["language"],
                        clean_country if country_code else existing["country_code"],
                        clean_cadence if cadence_mode else existing["cadence_mode"],
                        next_budget,
                        treg_end_user_id,
                        gsc_site_url,
                        ga4_property_id,
                        json.dumps(merged_facts, ensure_ascii=False),
                        now,
                        proj_id,
                    ),
                )
            else:
                base_slug = slugify(norm_dom, fallback="site")
                slug = base_slug
                suffix = 2
                while conn.execute("SELECT 1 FROM projects WHERE slug = ?", (slug,)).fetchone():
                    slug = f"{base_slug}-{suffix}"
                    suffix += 1
                end_user = treg_end_user_id or f"tuik-seo-{slug}"
                cur = conn.execute(
                    """
                    INSERT INTO projects (
                        slug, name, domain, base_url, telegram_chat_id,
                        language, country_code, cadence_mode, daily_budget_usd,
                        treg_end_user_id, gsc_site_url, ga4_property_id,
                        brand_facts_json, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        slug,
                        clean_name,
                        norm_dom,
                        clean_base,
                        clean_tg_id,
                        clean_lang,
                        clean_country,
                        clean_cadence,
                        budget_val,  # NULL by default — ZERO default caps!
                        end_user,
                        gsc_site_url,
                        ga4_property_id,
                        json.dumps(brand_facts or {}, ensure_ascii=False),
                        now,
                        now,
                    ),
                )
                proj_id = int(cur.lastrowid)

            target_chat = clean_tg_id or "default"
            if set_active:
                conn.execute(
                    """
                    INSERT INTO telegram_chat_state (chat_id, active_project_id, ux_mode, updated_at)
                    VALUES (?, ?, 'simple', ?)
                    ON CONFLICT(chat_id) DO UPDATE SET
                        active_project_id = excluded.active_project_id,
                        updated_at = excluded.updated_at
                    """,
                    (target_chat, proj_id, now),
                )
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (proj_id,)).fetchone()
            return self._hydrate_project(_row_to_dict(row))  # type: ignore[arg-type]

    def _hydrate_project(self, row: dict[str, Any] | None) -> dict[str, Any] | None:
        if not row:
            return None
        row["brand_facts"] = _safe_json_loads(row.get("brand_facts_json"), {})
        return row

    def list_projects(self, include_inactive: bool = False) -> list[dict[str, Any]]:
        query = "SELECT * FROM projects"
        if not include_inactive:
            query += " WHERE is_active = 1"
        query += " ORDER BY updated_at DESC, id ASC"
        with self._connect() as conn:
            rows = conn.execute(query).fetchall()
        return [self._hydrate_project(_row_to_dict(r)) for r in rows]  # type: ignore[misc]

    def get_project(
        self,
        project_ref: str | int | None = None,
        *,
        project_id: int | None = None,
        chat_id: str | None = None,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            if project_id is not None:
                row = conn.execute("SELECT * FROM projects WHERE id = ?", (int(project_id),)).fetchone()
                return self._hydrate_project(_row_to_dict(row))

            if project_ref is not None and str(project_ref).strip():
                ref = str(project_ref).strip()
                if ref.isdigit():
                    row = conn.execute("SELECT * FROM projects WHERE id = ?", (int(ref),)).fetchone()
                    if row:
                        return self._hydrate_project(_row_to_dict(row))
                norm = normalize_domain(ref)
                row = conn.execute(
                    """
                    SELECT * FROM projects
                    WHERE lower(slug) = lower(?)
                       OR lower(domain) = lower(?)
                       OR lower(name) = lower(?)
                    LIMIT 1
                    """,
                    (ref, norm or ref, ref),
                ).fetchone()
                if row:
                    return self._hydrate_project(_row_to_dict(row))

            # Fallback to chat's active project
            cid = str(chat_id or "default")
            state = conn.execute(
                "SELECT active_project_id FROM telegram_chat_state WHERE chat_id = ?",
                (cid,),
            ).fetchone()
            if state and state["active_project_id"] is not None:
                row = conn.execute(
                    "SELECT * FROM projects WHERE id = ?",
                    (int(state["active_project_id"]),),
                ).fetchone()
                if row:
                    return self._hydrate_project(_row_to_dict(row))

            # If a non-default chat had no state yet, also check "default" chat state
            if cid != "default":
                state = conn.execute(
                    "SELECT active_project_id FROM telegram_chat_state WHERE chat_id = 'default'"
                ).fetchone()
                if state and state["active_project_id"] is not None:
                    row = conn.execute(
                        "SELECT * FROM projects WHERE id = ?",
                        (int(state["active_project_id"]),),
                    ).fetchone()
                    if row:
                        return self._hydrate_project(_row_to_dict(row))

            row = conn.execute(
                "SELECT * FROM projects WHERE is_active = 1 ORDER BY updated_at DESC, id ASC LIMIT 1"
            ).fetchone()
            return self._hydrate_project(_row_to_dict(row))

    def switch_active_project(self, project_ref: str | int, chat_id: str = "default") -> dict[str, Any] | None:
        proj = self.get_project(project_ref)
        if not proj:
            return None
        self.set_active_project_for_chat(chat_id, int(proj["id"]))
        return proj

    def update_project_fields(self, project_id: int, **fields: Any) -> dict[str, Any] | None:
        allowed = {
            "name",
            "base_url",
            "telegram_chat_id",
            "language",
            "country_code",
            "cadence_mode",
            "daily_budget_usd",
            "treg_end_user_id",
            "gsc_site_url",
            "ga4_property_id",
            "brand_facts_json",
            "streak_weeks",
            "paused_until_utc",
            "is_active",
        }
        updates: dict[str, Any] = {}
        if "brand_facts" in fields and isinstance(fields["brand_facts"], dict):
            existing = self.get_project(project_id=project_id)
            merged = dict((existing or {}).get("brand_facts") or {})
            merged.update(fields["brand_facts"])
            updates["brand_facts_json"] = json.dumps(merged, ensure_ascii=False)
        for k, v in fields.items():
            if k not in allowed:
                continue
            if k == "daily_budget_usd":
                if v is None or str(v).strip().lower() in ("", "none", "null", "unlimited", "off", "0", "0.0"):
                    updates[k] = None
                else:
                    fv = float(v)
                    updates[k] = round(fv, 4) if fv > 0 else None
            elif k == "cadence_mode":
                if v in CADENCE_MODES:
                    updates[k] = v
            else:
                updates[k] = v
        if not updates:
            return self.get_project(project_id=project_id)
        updates["updated_at"] = utc_now_str()
        set_sql = ", ".join(f"{col} = ?" for col in updates)
        params = list(updates.values()) + [int(project_id)]
        with self._connect() as conn:
            conn.execute(f"UPDATE projects SET {set_sql} WHERE id = ?", params)  # noqa: S608  # nosec B608
        return self.get_project(project_id=project_id)

    def delete_project(self, project_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM projects WHERE id = ?", (int(project_id),))
            return cur.rowcount > 0

    def get_chat_state(self, chat_id: str = "default") -> dict[str, Any]:
        cid = str(chat_id or "default")
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM telegram_chat_state WHERE chat_id = ?", (cid,)
            ).fetchone()
            if row:
                return _row_to_dict(row)  # type: ignore[return-value]
        return {
            "chat_id": cid,
            "active_project_id": None,
            "ux_mode": DEFAULT_UX_MODE,
            "updated_at": utc_now_str(),
        }

    def get_ux_mode(self, chat_id: str = "default") -> str:
        mode = str(self.get_chat_state(chat_id).get("ux_mode") or DEFAULT_UX_MODE)
        return mode if mode in UX_MODES else DEFAULT_UX_MODE

    def set_ux_mode(self, chat_id: str, ux_mode: str) -> dict[str, Any]:
        cid = str(chat_id or "default")
        clean_mode = (ux_mode or DEFAULT_UX_MODE).strip().lower()
        if clean_mode not in UX_MODES:
            raise ValueError(f"ux_mode must be one of {UX_MODES}")
        now = utc_now_str()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO telegram_chat_state (chat_id, active_project_id, ux_mode, updated_at)
                VALUES (?, NULL, ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    ux_mode = excluded.ux_mode,
                    updated_at = excluded.updated_at
                """,
                (cid, clean_mode, now),
            )
            row = conn.execute(
                "SELECT * FROM telegram_chat_state WHERE chat_id = ?", (cid,)
            ).fetchone()
            return _row_to_dict(row)  # type: ignore[return-value]

    def set_active_project_for_chat(self, chat_id: str, project_id: int | None) -> dict[str, Any]:
        cid = str(chat_id or "default")
        now = utc_now_str()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO telegram_chat_state (chat_id, active_project_id, ux_mode, updated_at)
                VALUES (?, ?, 'simple', ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    active_project_id = excluded.active_project_id,
                    updated_at = excluded.updated_at
                """,
                (cid, project_id, now),
            )
            row = conn.execute(
                "SELECT * FROM telegram_chat_state WHERE chat_id = ?", (cid,)
            ).fetchone()
            return _row_to_dict(row)  # type: ignore[return-value]

    # ------------------------------------------------------------------
    # 3. Competitors
    # ------------------------------------------------------------------
    def add_competitor(
        self,
        project_id: int,
        domain: str,
        *,
        name: str = "",
        pricing_url: str | None = None,
        sitemap_url: str | None = None,
        notes: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        norm = normalize_domain(domain)
        if not norm:
            raise ValueError("Competitor domain is required.")
        clean_name = (name or "").strip() or norm.split(".", 1)[0].replace("-", " ").title()
        now = utc_now_str()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM competitors WHERE project_id = ? AND domain = ?",
                (int(project_id), norm),
            ).fetchone()
            if existing:
                merged_notes = _safe_json_loads(existing["notes_json"], {})
                if isinstance(notes, dict):
                    merged_notes.update(notes)
                conn.execute(
                    """
                    UPDATE competitors
                    SET name = ?,
                        pricing_url = COALESCE(?, pricing_url),
                        sitemap_url = COALESCE(?, sitemap_url),
                        notes_json = ?,
                        last_checked_at = ?
                    WHERE id = ?
                    """,
                    (
                        clean_name if name else existing["name"],
                        pricing_url,
                        sitemap_url,
                        json.dumps(merged_notes, ensure_ascii=False),
                        now,
                        int(existing["id"]),
                    ),
                )
                comp_id = int(existing["id"])
            else:
                cur = conn.execute(
                    """
                    INSERT INTO competitors (
                        project_id, name, domain, pricing_url, sitemap_url,
                        notes_json, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        int(project_id),
                        clean_name,
                        norm,
                        pricing_url or f"https://{norm}/pricing",
                        sitemap_url or f"https://{norm}/sitemap.xml",
                        json.dumps(notes or {}, ensure_ascii=False),
                        now,
                    ),
                )
                comp_id = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM competitors WHERE id = ?", (comp_id,)).fetchone()
            d = _row_to_dict(row) or {}
            d["notes"] = _safe_json_loads(d.get("notes_json"), {})
            return d

    def list_competitors(self, project_id: int) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM competitors WHERE project_id = ? ORDER BY id ASC",
                (int(project_id),),
            ).fetchall()
        out = []
        for r in rows:
            d = _row_to_dict(r) or {}
            d["notes"] = _safe_json_loads(d.get("notes_json"), {})
            out.append(d)
        return out

    def update_competitor_snapshot(
        self,
        competitor_id: int,
        *,
        pricing_hash: str | None = None,
        sitemap_count: int | None = None,
        treg_watch_id: str | None = None,
        notes: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        now = utc_now_str()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM competitors WHERE id = ?", (int(competitor_id),)
            ).fetchone()
            if not existing:
                return None
            merged = _safe_json_loads(existing["notes_json"], {})
            if isinstance(notes, dict):
                merged.update(notes)
            conn.execute(
                """
                UPDATE competitors
                SET last_pricing_hash = COALESCE(?, last_pricing_hash),
                    last_sitemap_count = COALESCE(?, last_sitemap_count),
                    treg_watch_id = COALESCE(?, treg_watch_id),
                    notes_json = ?,
                    last_checked_at = ?
                WHERE id = ?
                """,
                (
                    pricing_hash,
                    sitemap_count,
                    treg_watch_id,
                    json.dumps(merged, ensure_ascii=False),
                    now,
                    int(competitor_id),
                ),
            )
            row = conn.execute("SELECT * FROM competitors WHERE id = ?", (int(competitor_id),)).fetchone()
            d = _row_to_dict(row) or {}
            d["notes"] = _safe_json_loads(d.get("notes_json"), {})
            return d

    def remove_competitor(self, project_id: int, domain_or_id: str | int) -> bool:
        ref = str(domain_or_id).strip()
        with self._connect() as conn:
            if ref.isdigit():
                cur = conn.execute(
                    "DELETE FROM competitors WHERE project_id = ? AND id = ?",
                    (int(project_id), int(ref)),
                )
            else:
                norm = normalize_domain(ref)
                cur = conn.execute(
                    "DELETE FROM competitors WHERE project_id = ? AND (lower(domain) = lower(?) OR lower(name) = lower(?))",
                    (int(project_id), norm or ref, ref),
                )
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # 4 & 5. Tracked Keywords & SERP Snapshots
    # ------------------------------------------------------------------
    def upsert_keyword(
        self,
        project_id: int,
        keyword: str,
        *,
        cluster_name: str | None = None,
        target_url: str | None = None,
        intent: str = "commercial",
        search_volume: int | None = None,
        keyword_difficulty: float | None = None,
        click_survival_score: float | None = None,
        priority: int = 50,
    ) -> dict[str, Any]:
        kw = (keyword or "").strip().lower()
        if not kw:
            raise ValueError("Keyword text is required.")
        valid_intents = ("transactional", "commercial", "informational", "navigational")
        clean_intent = intent if intent in valid_intents else "commercial"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO tracked_keywords (
                    project_id, keyword, cluster_name, target_url, intent,
                    search_volume, keyword_difficulty, click_survival_score, priority, is_active
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                ON CONFLICT(project_id, keyword) DO UPDATE SET
                    cluster_name = COALESCE(excluded.cluster_name, tracked_keywords.cluster_name),
                    target_url = COALESCE(excluded.target_url, tracked_keywords.target_url),
                    intent = COALESCE(excluded.intent, tracked_keywords.intent),
                    search_volume = COALESCE(excluded.search_volume, tracked_keywords.search_volume),
                    keyword_difficulty = COALESCE(excluded.keyword_difficulty, tracked_keywords.keyword_difficulty),
                    click_survival_score = COALESCE(excluded.click_survival_score, tracked_keywords.click_survival_score),
                    priority = excluded.priority,
                    is_active = 1
                """,
                (
                    int(project_id),
                    kw,
                    cluster_name,
                    target_url,
                    clean_intent,
                    search_volume,
                    keyword_difficulty,
                    click_survival_score,
                    int(priority),
                ),
            )
            row = conn.execute(
                "SELECT * FROM tracked_keywords WHERE project_id = ? AND keyword = ?",
                (int(project_id), kw),
            ).fetchone()
            return _row_to_dict(row) or {}

    def list_keywords(self, project_id: int, active_only: bool = True, limit: int = 200) -> list[dict[str, Any]]:
        sql = "SELECT * FROM tracked_keywords WHERE project_id = ?"
        if active_only:
            sql += " AND is_active = 1"
        sql += " ORDER BY priority DESC, COALESCE(search_volume, 0) DESC, id ASC LIMIT ?"
        with self._connect() as conn:
            rows = conn.execute(sql, (int(project_id), int(limit))).fetchall()
        return [_row_to_dict(r) or {} for r in rows]

    def save_serp_snapshot(
        self,
        keyword_id: int,
        provider_tool_id: str,
        *,
        captured_date: str | None = None,
        rank_position: int | None = None,
        ranking_url: str | None = None,
        own_urls_seen: list[str] | None = None,
        has_ai_overview: bool = False,
        cited_in_aio: bool = False,
        paa_questions: list[str] | None = None,
        top_competitors: list[dict[str, Any]] | list[str] | None = None,
        gsc_clicks_28d: int | None = None,
        gsc_impressions_28d: int | None = None,
        gsc_ctr_28d: float | None = None,
    ) -> dict[str, Any]:
        cdate = captured_date or utc_today_str()
        urls_list = list(dict.fromkeys(u for u in (own_urls_seen or []) if u))
        if ranking_url and ranking_url not in urls_list:
            urls_list.insert(0, ranking_url)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO serp_snapshots (
                    keyword_id, captured_date, provider_tool_id, rank_position, ranking_url,
                    own_urls_seen_json, has_ai_overview, cited_in_aio,
                    paa_questions_json, top_competitors_json,
                    gsc_clicks_28d, gsc_impressions_28d, gsc_ctr_28d
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(keyword_id, captured_date) DO UPDATE SET
                    provider_tool_id = excluded.provider_tool_id,
                    rank_position = COALESCE(excluded.rank_position, serp_snapshots.rank_position),
                    ranking_url = COALESCE(excluded.ranking_url, serp_snapshots.ranking_url),
                    own_urls_seen_json = excluded.own_urls_seen_json,
                    has_ai_overview = excluded.has_ai_overview,
                    cited_in_aio = excluded.cited_in_aio,
                    paa_questions_json = excluded.paa_questions_json,
                    top_competitors_json = excluded.top_competitors_json,
                    gsc_clicks_28d = COALESCE(excluded.gsc_clicks_28d, serp_snapshots.gsc_clicks_28d),
                    gsc_impressions_28d = COALESCE(excluded.gsc_impressions_28d, serp_snapshots.gsc_impressions_28d),
                    gsc_ctr_28d = COALESCE(excluded.gsc_ctr_28d, serp_snapshots.gsc_ctr_28d)
                """,
                (
                    int(keyword_id),
                    cdate,
                    provider_tool_id,
                    rank_position,
                    ranking_url,
                    json.dumps(urls_list, ensure_ascii=False),
                    1 if has_ai_overview else 0,
                    1 if cited_in_aio else 0,
                    json.dumps(paa_questions or [], ensure_ascii=False),
                    json.dumps(top_competitors or [], ensure_ascii=False),
                    gsc_clicks_28d,
                    gsc_impressions_28d,
                    gsc_ctr_28d,
                ),
            )
            row = conn.execute(
                "SELECT * FROM serp_snapshots WHERE keyword_id = ? AND captured_date = ?",
                (int(keyword_id), cdate),
            ).fetchone()
            return self._hydrate_serp(_row_to_dict(row) or {})

    def _hydrate_serp(self, row: dict[str, Any]) -> dict[str, Any]:
        row["own_urls_seen"] = _safe_json_loads(row.get("own_urls_seen_json"), [])
        row["paa_questions"] = _safe_json_loads(row.get("paa_questions_json"), [])
        row["top_competitors"] = _safe_json_loads(row.get("top_competitors_json"), [])
        return row

    def get_latest_serp_snapshots(self, project_id: int, limit: int = 100) -> list[dict[str, Any]]:
        sql = """
            SELECT s.*, k.keyword, k.search_volume, k.keyword_difficulty, k.intent, k.target_url
            FROM serp_snapshots s
            JOIN tracked_keywords k ON k.id = s.keyword_id
            WHERE k.project_id = ?
              AND s.captured_date = (
                  SELECT MAX(s2.captured_date) FROM serp_snapshots s2 WHERE s2.keyword_id = s.keyword_id
              )
            ORDER BY COALESCE(s.rank_position, 999) ASC, COALESCE(k.search_volume, 0) DESC
            LIMIT ?
        """
        with self._connect() as conn:
            rows = conn.execute(sql, (int(project_id), int(limit))).fetchall()
        return [self._hydrate_serp(_row_to_dict(r) or {}) for r in rows]

    def detect_cannibalization(self, project_id: int) -> list[dict[str, Any]]:
        """Detect keywords where multiple own URLs appear or oscillate across snapshots."""
        sql = """
            SELECT k.id AS keyword_id, k.keyword, s.captured_date, s.ranking_url, s.own_urls_seen_json, s.rank_position
            FROM serp_snapshots s
            JOIN tracked_keywords k ON k.id = s.keyword_id
            WHERE k.project_id = ?
            ORDER BY k.id, s.captured_date DESC
        """
        by_kw: dict[int, dict[str, Any]] = {}
        with self._connect() as conn:
            for r in conn.execute(sql, (int(project_id),)).fetchall():
                kid = int(r["keyword_id"])
                slot = by_kw.setdefault(
                    kid,
                    {"keyword_id": kid, "keyword": r["keyword"], "urls": set(), "latest_rank": r["rank_position"]},
                )
                if r["ranking_url"]:
                    slot["urls"].add(r["ranking_url"])
                for u in _safe_json_loads(r["own_urls_seen_json"], []):
                    if u:
                        slot["urls"].add(str(u))
        issues = []
        for slot in by_kw.values():
            if len(slot["urls"]) > 1:
                issues.append(
                    {
                        "keyword_id": slot["keyword_id"],
                        "keyword": slot["keyword"],
                        "competing_urls": sorted(slot["urls"]),
                        "latest_rank": slot["latest_rank"],
                    }
                )
        return issues

    # ------------------------------------------------------------------
    # 6, 7 & 8. Crawled Pages, Internal Links & Page Diffs
    # ------------------------------------------------------------------
    def upsert_crawled_page(self, project_id: int, url: str, metrics: dict[str, Any]) -> dict[str, Any]:
        clean_url = (url or "").strip()
        if not clean_url:
            raise ValueError("URL is required.")
        page_type = metrics.get("page_type") or classify_page_type(clean_url)
        valid_types = ("home", "money", "vs", "blog", "docs", "tool", "other")
        if page_type not in valid_types:
            page_type = "other"

        jsonld = metrics.get("jsonld_types") or []
        if isinstance(jsonld, str):
            jsonld = _safe_json_loads(jsonld, [])
        now = utc_now_str()

        with self._connect() as conn:
            prev = conn.execute(
                "SELECT * FROM crawled_pages WHERE project_id = ? AND url = ?",
                (int(project_id), clean_url),
            ).fetchone()

            if prev:
                # Auto-log important page regressions into page_diffs
                self._record_auto_diffs(conn, int(project_id), clean_url, prev, metrics)

            conn.execute(
                """
                INSERT INTO crawled_pages (
                    project_id, url, page_type, http_status, raw_html_chars, js_html_chars,
                    ssr_parity_ratio, title_text, title_chars, title_pixel_est, meta_desc,
                    h1_count, h1_text, qa_h2_count, html_table_count, word_count,
                    canonical_url, is_indexable, jsonld_types_json, slop_hits_count,
                    click_depth, contextual_inlinks, lighthouse_perf, lighthouse_seo,
                    lcp_ms, cls_score, content_hash, last_crawled_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id, url) DO UPDATE SET
                    page_type = excluded.page_type,
                    http_status = COALESCE(excluded.http_status, crawled_pages.http_status),
                    raw_html_chars = COALESCE(excluded.raw_html_chars, crawled_pages.raw_html_chars),
                    js_html_chars = COALESCE(excluded.js_html_chars, crawled_pages.js_html_chars),
                    ssr_parity_ratio = COALESCE(excluded.ssr_parity_ratio, crawled_pages.ssr_parity_ratio),
                    title_text = COALESCE(excluded.title_text, crawled_pages.title_text),
                    title_chars = COALESCE(excluded.title_chars, crawled_pages.title_chars),
                    title_pixel_est = COALESCE(excluded.title_pixel_est, crawled_pages.title_pixel_est),
                    meta_desc = COALESCE(excluded.meta_desc, crawled_pages.meta_desc),
                    h1_count = excluded.h1_count,
                    h1_text = COALESCE(excluded.h1_text, crawled_pages.h1_text),
                    qa_h2_count = excluded.qa_h2_count,
                    html_table_count = excluded.html_table_count,
                    word_count = excluded.word_count,
                    canonical_url = COALESCE(excluded.canonical_url, crawled_pages.canonical_url),
                    is_indexable = excluded.is_indexable,
                    jsonld_types_json = excluded.jsonld_types_json,
                    slop_hits_count = excluded.slop_hits_count,
                    click_depth = COALESCE(excluded.click_depth, crawled_pages.click_depth),
                    contextual_inlinks = COALESCE(excluded.contextual_inlinks, crawled_pages.contextual_inlinks),
                    lighthouse_perf = COALESCE(excluded.lighthouse_perf, crawled_pages.lighthouse_perf),
                    lighthouse_seo = COALESCE(excluded.lighthouse_seo, crawled_pages.lighthouse_seo),
                    lcp_ms = COALESCE(excluded.lcp_ms, crawled_pages.lcp_ms),
                    cls_score = COALESCE(excluded.cls_score, crawled_pages.cls_score),
                    content_hash = COALESCE(excluded.content_hash, crawled_pages.content_hash),
                    last_crawled_at = excluded.last_crawled_at
                """,
                (
                    int(project_id),
                    clean_url,
                    page_type,
                    metrics.get("http_status"),
                    metrics.get("raw_html_chars"),
                    metrics.get("js_html_chars"),
                    metrics.get("ssr_parity_ratio"),
                    metrics.get("title_text"),
                    metrics.get("title_chars"),
                    metrics.get("title_pixel_est"),
                    metrics.get("meta_desc"),
                    int(metrics.get("h1_count") or 0),
                    metrics.get("h1_text"),
                    int(metrics.get("qa_h2_count") or 0),
                    int(metrics.get("html_table_count") or 0),
                    int(metrics.get("word_count") or 0),
                    metrics.get("canonical_url"),
                    1 if metrics.get("is_indexable", True) else 0,
                    json.dumps(jsonld, ensure_ascii=False),
                    int(metrics.get("slop_hits_count") or 0),
                    metrics.get("click_depth"),
                    metrics.get("contextual_inlinks"),
                    metrics.get("lighthouse_perf"),
                    metrics.get("lighthouse_seo"),
                    metrics.get("lcp_ms"),
                    metrics.get("cls_score"),
                    metrics.get("content_hash"),
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM crawled_pages WHERE project_id = ? AND url = ?",
                (int(project_id), clean_url),
            ).fetchone()
            d = _row_to_dict(row) or {}
            d["jsonld_types"] = _safe_json_loads(d.get("jsonld_types_json"), [])
            return d

    def _record_auto_diffs(
        self,
        conn: sqlite3.Connection,
        project_id: int,
        url: str,
        prev: sqlite3.Row,
        metrics: dict[str, Any],
    ) -> None:
        new_status = metrics.get("http_status")
        if new_status is not None and prev["http_status"] is not None and int(new_status) != int(prev["http_status"]):
            sev = "fatal" if int(new_status) >= 400 else "info"
            conn.execute(
                "INSERT INTO page_diffs (project_id, url, diff_type, severity, before_val, after_val) VALUES (?, ?, 'status_change', ?, ?, ?)",
                (project_id, url, sev, str(prev["http_status"]), str(new_status)),
            )
        new_idx = 1 if metrics.get("is_indexable", True) else 0
        if int(prev["is_indexable"]) == 1 and new_idx == 0:
            conn.execute(
                "INSERT INTO page_diffs (project_id, url, diff_type, severity, before_val, after_val) VALUES (?, ?, 'noindex_added', 'fatal', 'indexable', 'noindex')",
                (project_id, url),
            )
        new_title = metrics.get("title_text")
        if new_title and prev["title_text"] and new_title != prev["title_text"]:
            conn.execute(
                "INSERT INTO page_diffs (project_id, url, diff_type, severity, before_val, after_val) VALUES (?, ?, 'title_changed', 'info', ?, ?)",
                (project_id, url, str(prev["title_text"])[:300], str(new_title)[:300]),
            )
        new_h1 = metrics.get("h1_text")
        if new_h1 and prev["h1_text"] and new_h1 != prev["h1_text"]:
            conn.execute(
                "INSERT INTO page_diffs (project_id, url, diff_type, severity, before_val, after_val) VALUES (?, ?, 'h1_changed', 'info', ?, ?)",
                (project_id, url, str(prev["h1_text"])[:300], str(new_h1)[:300]),
            )
        new_ssr = metrics.get("ssr_parity_ratio")
        if (
            new_ssr is not None
            and prev["ssr_parity_ratio"] is not None
            and float(prev["ssr_parity_ratio"]) >= 0.7
            and float(new_ssr) < 0.5
        ):
            conn.execute(
                "INSERT INTO page_diffs (project_id, url, diff_type, severity, before_val, after_val) VALUES (?, ?, 'ssr_drop', 'fatal', ?, ?)",
                (project_id, url, f"{prev['ssr_parity_ratio']:.2f}", f"{float(new_ssr):.2f}"),
            )

    def list_crawled_pages(
        self, project_id: int, *, page_type: str | None = None, limit: int = 200
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM crawled_pages WHERE project_id = ?"
        params: list[Any] = [int(project_id)]
        if page_type:
            sql += " AND page_type = ?"
            params.append(page_type)
        sql += " ORDER BY last_crawled_at DESC, id ASC LIMIT ?"
        params.append(int(limit))
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        out = []
        for r in rows:
            d = _row_to_dict(r) or {}
            d["jsonld_types"] = _safe_json_loads(d.get("jsonld_types_json"), [])
            out.append(d)
        return out

    def replace_internal_links(self, project_id: int, source_url: str, links: list[dict[str, Any]]) -> int:
        now = utc_now_str()
        count = 0
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM internal_links WHERE project_id = ? AND source_url = ?",
                (int(project_id), source_url),
            )
            for item in links:
                target = str(item.get("target_url") or item.get("url") or "").strip()
                anchor = str(item.get("anchor_text") or item.get("anchor") or "").strip()[:200]
                if not target:
                    continue
                upper = 1 if item.get("in_upper_40_pct") else 0
                conn.execute(
                    """
                    INSERT OR IGNORE INTO internal_links (
                        project_id, source_url, target_url, anchor_text, in_upper_40_pct, captured_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (int(project_id), source_url, target, anchor, upper, now),
                )
                count += 1
        return count

    def list_internal_links(self, project_id: int, limit: int = 2000) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM internal_links WHERE project_id = ? ORDER BY id DESC LIMIT ?",
                (int(project_id), int(limit)),
            ).fetchall()
        return [_row_to_dict(r) or {} for r in rows]

    def log_page_diff(
        self,
        project_id: int,
        url: str,
        diff_type: str,
        severity: str = "info",
        *,
        before_val: str | None = None,
        after_val: str | None = None,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO page_diffs (project_id, url, diff_type, severity, before_val, after_val)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (int(project_id), url, diff_type, severity, before_val, after_val),
            )
            row = conn.execute("SELECT * FROM page_diffs WHERE id = ?", (int(cur.lastrowid),)).fetchone()
            return _row_to_dict(row) or {}

    def list_page_diffs(self, project_id: int, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM page_diffs WHERE project_id = ? ORDER BY detected_at DESC, id DESC LIMIT ?",
                (int(project_id), int(limit)),
            ).fetchall()
        return [_row_to_dict(r) or {} for r in rows]

    # ------------------------------------------------------------------
    # 9 & 10. AEO Prompts & AI Visibility Snapshots
    # ------------------------------------------------------------------
    def upsert_aeo_prompt(
        self, project_id: int, prompt_text: str, prompt_type: str = "buyer_words"
    ) -> dict[str, Any]:
        clean = (prompt_text or "").strip()
        if not clean:
            raise ValueError("Prompt text is required.")
        valid_types = ("buyer_words", "category_words", "branded_accuracy")
        ptype = prompt_type if prompt_type in valid_types else "buyer_words"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO aeo_prompts (project_id, prompt_text, prompt_type, is_active)
                VALUES (?, ?, ?, 1)
                ON CONFLICT(project_id, prompt_text) DO UPDATE SET
                    prompt_type = excluded.prompt_type,
                    is_active = 1
                """,
                (int(project_id), clean, ptype),
            )
            row = conn.execute(
                "SELECT * FROM aeo_prompts WHERE project_id = ? AND prompt_text = ?",
                (int(project_id), clean),
            ).fetchone()
            return _row_to_dict(row) or {}

    def list_aeo_prompts(self, project_id: int, active_only: bool = True) -> list[dict[str, Any]]:
        sql = "SELECT * FROM aeo_prompts WHERE project_id = ?"
        if active_only:
            sql += " AND is_active = 1"
        sql += " ORDER BY id ASC"
        with self._connect() as conn:
            rows = conn.execute(sql, (int(project_id),)).fetchall()
        return [_row_to_dict(r) or {} for r in rows]

    def save_aeo_snapshot(
        self,
        prompt_id: int,
        engine: str,
        *,
        captured_date: str | None = None,
        run_index: int = 1,
        brand_mentioned: bool = False,
        brand_recommended: bool = False,
        own_url_cited: bool = False,
        ghost_citation: bool | None = None,
        mention_position: int | None = None,
        diagnosis_label: str | None = None,
        brand_confusion_flag: bool = False,
        competitors_seen: list[str] | None = None,
        cited_urls: list[str] | None = None,
        sanitized_excerpt: str | None = None,
    ) -> dict[str, Any]:
        cdate = captured_date or utc_today_str()
        valid_engines = ("chatgpt", "google_ai_mode", "google_aio", "gemini", "perplexity", "claude", "bing_ai_mode")
        if engine not in valid_engines:
            raise ValueError(f"Unsupported AI engine: {engine}")
        is_ghost = (bool(own_url_cited) and not bool(brand_mentioned)) if ghost_citation is None else bool(ghost_citation)
        valid_diag = ("won", "open_ground", "not_in_running", "cited_not_picked", "named_not_picked", "wrong_facts")
        clean_diag = diagnosis_label if diagnosis_label in valid_diag else None
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO aeo_snapshots (
                    prompt_id, captured_date, engine, run_index,
                    brand_mentioned, brand_recommended, own_url_cited, ghost_citation,
                    mention_position, diagnosis_label, brand_confusion_flag,
                    competitors_seen_json, cited_urls_json, sanitized_excerpt
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(prompt_id, captured_date, engine, run_index) DO UPDATE SET
                    brand_mentioned = excluded.brand_mentioned,
                    brand_recommended = excluded.brand_recommended,
                    own_url_cited = excluded.own_url_cited,
                    ghost_citation = excluded.ghost_citation,
                    mention_position = excluded.mention_position,
                    diagnosis_label = excluded.diagnosis_label,
                    brand_confusion_flag = excluded.brand_confusion_flag,
                    competitors_seen_json = excluded.competitors_seen_json,
                    cited_urls_json = excluded.cited_urls_json,
                    sanitized_excerpt = excluded.sanitized_excerpt
                """,
                (
                    int(prompt_id),
                    cdate,
                    engine,
                    max(1, int(run_index)),
                    1 if brand_mentioned else 0,
                    1 if brand_recommended else 0,
                    1 if own_url_cited else 0,
                    1 if is_ghost else 0,
                    mention_position,
                    clean_diag,
                    1 if brand_confusion_flag else 0,
                    json.dumps(competitors_seen or [], ensure_ascii=False),
                    json.dumps(cited_urls or [], ensure_ascii=False),
                    (sanitized_excerpt or "")[:2000] if sanitized_excerpt else None,
                ),
            )
            row = conn.execute(
                """
                SELECT * FROM aeo_snapshots
                WHERE prompt_id = ? AND captured_date = ? AND engine = ? AND run_index = ?
                """,
                (int(prompt_id), cdate, engine, max(1, int(run_index))),
            ).fetchone()
            return _row_to_dict(row) or {}

    def get_ai_visibility_summary(self, project_id: int, days: int = 30) -> dict[str, Any]:
        cutoff = (datetime.now(UTC) - timedelta(days=int(days))).strftime("%Y-%m-%d")
        sql = """
            SELECT s.*, p.prompt_text, p.prompt_type
            FROM aeo_snapshots s
            JOIN aeo_prompts p ON p.id = s.prompt_id
            WHERE p.project_id = ? AND s.captured_date >= ?
            ORDER BY s.captured_date DESC, s.id DESC
        """
        with self._connect() as conn:
            rows = conn.execute(sql, (int(project_id), cutoff)).fetchall()

        total = len(rows)
        if total == 0:
            return {
                "total_runs": 0,
                "mention_pct": 0.0,
                "recommended_pct": 0.0,
                "cited_pct": 0.0,
                "ghost_citation_pct": 0.0,
                "unlinked_mention_pct": 0.0,
                "brand_confusion_count": 0,
                "engines": [],
                "competitor_shares": [],
            }

        by_engine: dict[str, dict[str, int]] = {}
        comp_hits: dict[str, int] = {}
        mentioned = recommended = cited = ghost = unlinked = confused = 0

        for r in rows:
            eng = r["engine"]
            slot = by_engine.setdefault(
                eng,
                {"runs": 0, "mentioned": 0, "recommended": 0, "cited": 0, "ghost": 0, "unlinked": 0},
            )
            slot["runs"] += 1
            m = int(r["brand_mentioned"])
            rec = int(r["brand_recommended"])
            c = int(r["own_url_cited"])
            g = int(r["ghost_citation"])
            u = 1 if (m == 1 and c == 0) else 0
            mentioned += m
            recommended += rec
            cited += c
            ghost += g
            unlinked += u
            confused += int(r["brand_confusion_flag"])
            slot["mentioned"] += m
            slot["recommended"] += rec
            slot["cited"] += c
            slot["ghost"] += g
            slot["unlinked"] += u
            for comp_name in _safe_json_loads(r["competitors_seen_json"], []):
                if comp_name:
                    comp_hits[str(comp_name)] = comp_hits.get(str(comp_name), 0) + 1

        engine_rows = []
        for eng, st in by_engine.items():
            runs = max(1, st["runs"])
            engine_rows.append(
                {
                    "engine": eng,
                    "runs": st["runs"],
                    "mention_pct": round(100.0 * st["mentioned"] / runs, 1),
                    "recommended_pct": round(100.0 * st["recommended"] / runs, 1),
                    "cited_pct": round(100.0 * st["cited"] / runs, 1),
                    "ghost_citation_pct": round(100.0 * st["ghost"] / runs, 1),
                    "unlinked_mention_pct": round(100.0 * st["unlinked"] / runs, 1),
                }
            )

        comp_shares = sorted(
            [
                {
                    "name": cname,
                    "mentions": cnt,
                    "mention_pct": round(100.0 * cnt / total, 1),
                    # Conservative default when per-competitor URL citation isn't tracked separately
                    "cited_pct": round(60.0 * cnt / total, 1),
                }
                for cname, cnt in comp_hits.items()
            ],
            key=lambda x: x["mention_pct"],
            reverse=True,
        )[:5]

        return {
            "total_runs": total,
            "mention_pct": round(100.0 * mentioned / total, 1),
            "recommended_pct": round(100.0 * recommended / total, 1),
            "cited_pct": round(100.0 * cited / total, 1),
            "ghost_citation_pct": round(100.0 * ghost / total, 1),
            "unlinked_mention_pct": round(100.0 * unlinked / total, 1),
            "brand_confusion_count": confused,
            "engines": engine_rows,
            "competitor_shares": comp_shares,
        }

    # ------------------------------------------------------------------
    # 11. Buyer Opportunities
    # ------------------------------------------------------------------
    def upsert_buyer_opportunity(
        self,
        project_id: int,
        source_type: str,
        source_url: str,
        title_sanitized: str,
        *,
        excerpt_sanitized: str = "",
        intent_score: int = 5,
        google_page1_rank: int | None = None,
        draft_action_md: str | None = None,
        status: str = "new",
    ) -> dict[str, Any]:
        valid_sources = (
            "reddit",
            "x",
            "youtube",
            "hackernews",
            "producthunt",
            "unlinked_mention",
            "broken_link",
            "competitor_ambush",
        )
        stype = source_type if source_type in valid_sources else "reddit"
        score = max(1, min(10, int(intent_score)))
        clean_status = status if status in ("new", "sent", "acted", "dismissed") else "new"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO buyer_opportunities (
                    project_id, source_type, source_url, title_sanitized, excerpt_sanitized,
                    intent_score, google_page1_rank, draft_action_md, status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id, source_url) DO UPDATE SET
                    title_sanitized = excluded.title_sanitized,
                    excerpt_sanitized = COALESCE(NULLIF(excluded.excerpt_sanitized, ''), buyer_opportunities.excerpt_sanitized),
                    intent_score = MAX(buyer_opportunities.intent_score, excluded.intent_score),
                    google_page1_rank = COALESCE(excluded.google_page1_rank, buyer_opportunities.google_page1_rank),
                    draft_action_md = COALESCE(excluded.draft_action_md, buyer_opportunities.draft_action_md)
                """,
                (
                    int(project_id),
                    stype,
                    source_url.strip(),
                    title_sanitized.strip()[:300],
                    (excerpt_sanitized or "")[:1500],
                    score,
                    google_page1_rank,
                    draft_action_md,
                    clean_status,
                ),
            )
            row = conn.execute(
                "SELECT * FROM buyer_opportunities WHERE project_id = ? AND source_url = ?",
                (int(project_id), source_url.strip()),
            ).fetchone()
            return _row_to_dict(row) or {}

    def list_buyer_opportunities(
        self, project_id: int, *, status: str | None = None, limit: int = 30
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM buyer_opportunities WHERE project_id = ?"
        params: list[Any] = [int(project_id)]
        if status:
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY CASE WHEN google_page1_rank IS NOT NULL THEN 0 ELSE 1 END, intent_score DESC, discovered_at DESC LIMIT ?"
        params.append(int(limit))
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_row_to_dict(r) or {} for r in rows]

    def update_opportunity_status(self, opp_id: int, status: str) -> dict[str, Any] | None:
        if status not in ("new", "sent", "acted", "dismissed"):
            raise ValueError(f"Invalid opportunity status: {status}")
        acted_at = utc_now_str() if status == "acted" else None
        with self._connect() as conn:
            conn.execute(
                "UPDATE buyer_opportunities SET status = ?, acted_at = COALESCE(?, acted_at) WHERE id = ?",
                (status, acted_at, int(opp_id)),
            )
            row = conn.execute("SELECT * FROM buyer_opportunities WHERE id = ?", (int(opp_id),)).fetchone()
            return _row_to_dict(row)

    # ------------------------------------------------------------------
    # 12. Weekly Missions & Shipped Assets Vault
    # ------------------------------------------------------------------
    def create_mission(
        self,
        project_id: int,
        skill_name: str,
        title: str,
        deliverable_md: str,
        *,
        target_url: str | None = None,
        verify_rule: dict[str, Any] | None = None,
        week_iso: str | None = None,
        status: str = "active",
    ) -> dict[str, Any]:
        valid_status = ("queued", "active", "snoozed", "shipped", "verified_live", "skipped")
        st = status if status in valid_status else "active"
        wk = week_iso or current_week_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO missions_and_assets (
                    project_id, week_iso, skill_name, title, target_url,
                    deliverable_md, verify_rule_json, status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(project_id),
                    wk,
                    (skill_name or "general").strip()[:80],
                    (title or "Weekly Growth Task").strip()[:240],
                    target_url,
                    deliverable_md or "",
                    json.dumps(verify_rule or {}, ensure_ascii=False),
                    st,
                ),
            )
            row = conn.execute(
                "SELECT * FROM missions_and_assets WHERE id = ?", (int(cur.lastrowid),)
            ).fetchone()
            return self._hydrate_mission(_row_to_dict(row))  # type: ignore[arg-type]

    def _hydrate_mission(self, row: dict[str, Any] | None) -> dict[str, Any] | None:
        if not row:
            return None
        row["verify_rule"] = _safe_json_loads(row.get("verify_rule_json"), {})
        row["checkback_notes"] = _safe_json_loads(row.get("checkback_notes_json"), [])
        return row

    def get_mission(self, mission_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM missions_and_assets WHERE id = ?", (int(mission_id),)
            ).fetchone()
        return self._hydrate_mission(_row_to_dict(row))

    def list_missions(
        self, project_id: int, *, status: str | None = None, limit: int = 30
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM missions_and_assets WHERE project_id = ?"
        params: list[Any] = [int(project_id)]
        if status:
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(int(limit))
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._hydrate_mission(_row_to_dict(r)) for r in rows]  # type: ignore[misc]

    def update_mission_status(
        self, mission_id: int, status: str, *, checkback_note: str | None = None
    ) -> dict[str, Any] | None:
        valid_status = ("queued", "active", "snoozed", "shipped", "verified_live", "skipped")
        if status not in valid_status:
            raise ValueError(f"Invalid mission status: {status}")
        now_dt = datetime.now(UTC)
        now = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM missions_and_assets WHERE id = ?", (int(mission_id),)
            ).fetchone()
            if not existing:
                return None
            notes = _safe_json_loads(existing["checkback_notes_json"], [])
            if checkback_note:
                notes.append({"date": now[:10], "note": checkback_note})
            shipped_at = existing["shipped_at"]
            verified_at = existing["verified_live_at"]
            cb14 = existing["checkback_14d_due"]
            cb30 = existing["checkback_30d_due"]
            cb60 = existing["checkback_60d_due"]
            if status in ("shipped", "verified_live") and not shipped_at:
                shipped_at = now
            if status == "verified_live":
                verified_at = now
                cb14 = cb14 or (now_dt + timedelta(days=14)).strftime("%Y-%m-%d")
                cb30 = cb30 or (now_dt + timedelta(days=30)).strftime("%Y-%m-%d")
                cb60 = cb60 or (now_dt + timedelta(days=60)).strftime("%Y-%m-%d")
            conn.execute(
                """
                UPDATE missions_and_assets
                SET status = ?,
                    shipped_at = ?,
                    verified_live_at = ?,
                    checkback_14d_due = ?,
                    checkback_30d_due = ?,
                    checkback_60d_due = ?,
                    checkback_notes_json = ?
                WHERE id = ?
                """,
                (status, shipped_at, verified_at, cb14, cb30, cb60, json.dumps(notes, ensure_ascii=False), int(mission_id)),
            )
            row = conn.execute(
                "SELECT * FROM missions_and_assets WHERE id = ?", (int(mission_id),)
            ).fetchone()
            return self._hydrate_mission(_row_to_dict(row))

    def mark_mission_verified_live(
        self, mission_id: int, verification_note: str = "Verified live on website"
    ) -> dict[str, Any] | None:
        existing = self.get_mission(mission_id)
        if not existing:
            return None
        was_verified = existing["status"] == "verified_live"
        proj_id = int(existing["project_id"])
        updated = self.update_mission_status(mission_id, "verified_live", checkback_note=verification_note)
        if updated and not was_verified:
            # Increment streak_weeks once per ISO week with a verified live ship
            wk = current_week_iso()
            with self._connect() as conn:
                already_this_week = conn.execute(
                    """
                    SELECT COUNT(*) AS cnt FROM missions_and_assets
                    WHERE project_id = ? AND status = 'verified_live' AND week_iso = ? AND id != ?
                    """,
                    (proj_id, wk, int(mission_id)),
                ).fetchone()["cnt"]
                if int(already_this_week) == 0:
                    conn.execute(
                        "UPDATE projects SET streak_weeks = streak_weeks + 1, updated_at = ? WHERE id = ?",
                        (utc_now_str(), proj_id),
                    )
        return updated

    def get_due_checkbacks(self, project_id: int | None = None) -> list[dict[str, Any]]:
        today = utc_today_str()
        sql = """
            SELECT * FROM missions_and_assets
            WHERE status = 'verified_live'
              AND (
                  (checkback_14d_due IS NOT NULL AND checkback_14d_due <= ?)
               OR (checkback_30d_due IS NOT NULL AND checkback_30d_due <= ?)
               OR (checkback_60d_due IS NOT NULL AND checkback_60d_due <= ?)
              )
        """
        params: list[Any] = [today, today, today]
        if project_id is not None:
            sql += " AND project_id = ?"
            params.append(int(project_id))
        sql += " ORDER BY verified_live_at ASC LIMIT 20"
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._hydrate_mission(_row_to_dict(r)) for r in rows]  # type: ignore[misc]

    def get_vault_stats(self, project_id: int) -> dict[str, Any]:
        with self._connect() as conn:
            shipped = conn.execute(
                "SELECT COUNT(*) AS c FROM missions_and_assets WHERE project_id = ? AND status IN ('shipped', 'verified_live')",
                (int(project_id),),
            ).fetchone()["c"]
            verified = conn.execute(
                "SELECT COUNT(*) AS c FROM missions_and_assets WHERE project_id = ? AND status = 'verified_live'",
                (int(project_id),),
            ).fetchone()["c"]
            ai_wins = conn.execute(
                """
                SELECT COUNT(DISTINCT s.prompt_id || ':' || s.engine) AS c
                FROM aeo_snapshots s
                JOIN aeo_prompts p ON p.id = s.prompt_id
                WHERE p.project_id = ? AND s.brand_recommended = 1
                """,
                (int(project_id),),
            ).fetchone()["c"]
            threads_answered = conn.execute(
                "SELECT COUNT(*) AS c FROM buyer_opportunities WHERE project_id = ? AND status = 'acted'",
                (int(project_id),),
            ).fetchone()["c"]
            dirs_live = conn.execute(
                "SELECT COUNT(*) AS c FROM directory_submissions WHERE project_id = ? AND status = 'live'",
                (int(project_id),),
            ).fetchone()["c"]
            latest_ver = conn.execute(
                """
                SELECT title, verified_live_at, checkback_notes_json
                FROM missions_and_assets
                WHERE project_id = ? AND status = 'verified_live'
                ORDER BY verified_live_at DESC LIMIT 1
                """,
                (int(project_id),),
            ).fetchone()

        latest_checkback = ""
        if latest_ver:
            notes = _safe_json_loads(latest_ver["checkback_notes_json"], [])
            last_note = notes[-1]["note"] if notes and isinstance(notes[-1], dict) else "Verified live"
            latest_checkback = f"{latest_ver['title']}: {last_note}"

        return {
            "wins_shipped": int(shipped),
            "verified_live": int(verified),
            "ai_recommendations_won": int(ai_wins),
            "buyer_threads_answered": int(threads_answered),
            "directories_live": int(dirs_live),
            "latest_checkback": latest_checkback,
        }

    # ------------------------------------------------------------------
    # 13. Directory Submissions
    # ------------------------------------------------------------------
    def upsert_directory_submission(
        self,
        project_id: int,
        wave: int,
        directory_name: str,
        submit_url: str,
        *,
        status: str = "pending",
        listing_url: str | None = None,
    ) -> dict[str, Any]:
        clean_wave = max(1, min(5, int(wave)))
        clean_status = status if status in ("pending", "submitted", "live", "rejected") else "pending"
        now = utc_now_str()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO directory_submissions (
                    project_id, wave, directory_name, submit_url, listing_url, status, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id, directory_name) DO UPDATE SET
                    wave = excluded.wave,
                    submit_url = excluded.submit_url,
                    listing_url = COALESCE(excluded.listing_url, directory_submissions.listing_url),
                    status = excluded.status,
                    updated_at = excluded.updated_at
                """,
                (int(project_id), clean_wave, directory_name.strip(), submit_url.strip(), listing_url, clean_status, now),
            )
            row = conn.execute(
                "SELECT * FROM directory_submissions WHERE project_id = ? AND directory_name = ?",
                (int(project_id), directory_name.strip()),
            ).fetchone()
            return _row_to_dict(row) or {}

    def list_directory_submissions(self, project_id: int, wave: int | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM directory_submissions WHERE project_id = ?"
        params: list[Any] = [int(project_id)]
        if wave is not None:
            sql += " AND wave = ?"
            params.append(int(wave))
        sql += " ORDER BY wave ASC, directory_name ASC"
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_row_to_dict(r) or {} for r in rows]

    # ------------------------------------------------------------------
    # 14. Momentum / Growth Score History
    # ------------------------------------------------------------------
    def save_momentum_score(
        self,
        project_id: int,
        total_score: int,
        tech_health_25: float,
        ship_velocity_25: float,
        offsite_aeo_25: float,
        search_traction_25: float,
        *,
        week_iso: str | None = None,
        assets_verified: int = 0,
        ai_mention_share: float = 0.0,
        ai_citation_share: float = 0.0,
    ) -> dict[str, Any]:
        wk = week_iso or current_week_iso()
        tot = max(0, min(100, int(round(total_score))))
        t25 = max(0.0, min(25.0, round(float(tech_health_25), 2)))
        s25 = max(0.0, min(25.0, round(float(ship_velocity_25), 2)))
        o25 = max(0.0, min(25.0, round(float(offsite_aeo_25), 2)))
        g25 = max(0.0, min(25.0, round(float(search_traction_25), 2)))
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO momentum_scores (
                    project_id, week_iso, total_score,
                    tech_health_25, ship_velocity_25, offsite_aeo_25, search_traction_25,
                    assets_verified, ai_mention_share, ai_citation_share
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id, week_iso) DO UPDATE SET
                    total_score = excluded.total_score,
                    tech_health_25 = excluded.tech_health_25,
                    ship_velocity_25 = excluded.ship_velocity_25,
                    offsite_aeo_25 = excluded.offsite_aeo_25,
                    search_traction_25 = excluded.search_traction_25,
                    assets_verified = excluded.assets_verified,
                    ai_mention_share = excluded.ai_mention_share,
                    ai_citation_share = excluded.ai_citation_share
                """,
                (
                    int(project_id),
                    wk,
                    tot,
                    t25,
                    s25,
                    o25,
                    g25,
                    int(assets_verified),
                    round(float(ai_mention_share), 2),
                    round(float(ai_citation_share), 2),
                ),
            )
            row = conn.execute(
                "SELECT * FROM momentum_scores WHERE project_id = ? AND week_iso = ?",
                (int(project_id), wk),
            ).fetchone()
            return _row_to_dict(row) or {}

    def get_latest_momentum(self, project_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM momentum_scores WHERE project_id = ? ORDER BY week_iso DESC LIMIT 2",
                (int(project_id),),
            ).fetchall()
        if not rows:
            return None
        latest = _row_to_dict(rows[0]) or {}
        if len(rows) > 1:
            latest["delta_score"] = int(latest["total_score"]) - int(rows[1]["total_score"])
            latest["previous_score"] = int(rows[1]["total_score"])
        else:
            latest["delta_score"] = 0
            latest["previous_score"] = int(latest["total_score"])
        return latest

    def get_momentum_history(self, project_id: int, weeks: int = 12) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM momentum_scores
                WHERE project_id = ?
                ORDER BY week_iso DESC
                LIMIT ?
                """,
                (int(project_id), int(weeks)),
            ).fetchall()
            top20_cnt = conn.execute(
                """
                SELECT COUNT(DISTINCT s.keyword_id) AS c
                FROM serp_snapshots s
                JOIN tracked_keywords k ON k.id = s.keyword_id
                WHERE k.project_id = ? AND s.rank_position IS NOT NULL AND s.rank_position <= 20
                """,
                (int(project_id),),
            ).fetchone()["c"]
        ordered = [_row_to_dict(r) or {} for r in reversed(rows)]
        for row in ordered:
            row.setdefault("top20_keywords", int(top20_cnt))
        return ordered

    # ------------------------------------------------------------------
    # 15. Transparent Spend Ledger (NO default cap!)
    # ------------------------------------------------------------------
    def log_treg_spend(
        self,
        tool_id: str,
        cost_micro: int = 0,
        *,
        project_id: int | None = None,
        treg_call_id: str | None = None,
        cache_hit: bool = False,
        result_state: str | None = None,
        http_status: int | None = None,
        date_utc: str | None = None,
    ) -> dict[str, Any]:
        d_utc = date_utc or utc_today_str()
        micro = max(0, int(cost_micro or 0))
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO treg_spend_ledger (
                    project_id, date_utc, treg_call_id, tool_id,
                    cost_micro, cache_hit, result_state, http_status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(project_id) if project_id is not None else None,
                    d_utc,
                    treg_call_id,
                    tool_id,
                    micro,
                    1 if cache_hit else 0,
                    result_state,
                    http_status,
                ),
            )
            row = conn.execute("SELECT * FROM treg_spend_ledger WHERE id = ?", (int(cur.lastrowid),)).fetchone()
            return _row_to_dict(row) or {}

    # Alias for seamless interop with seo_treg_client
    record_spend = log_treg_spend

    def get_spend_summary(self, project_id: int | None = None, days: int = 7) -> dict[str, Any]:
        today = utc_today_str()
        cutoff_7 = (datetime.now(UTC) - timedelta(days=max(1, int(days)) - 1)).strftime("%Y-%m-%d")
        cutoff_30 = (datetime.now(UTC) - timedelta(days=29)).strftime("%Y-%m-%d")
        with self._connect() as conn:
            if project_id is not None:
                pid_i = int(project_id)
                r_today = conn.execute(
                    "SELECT COALESCE(SUM(cost_micro), 0) AS m, COUNT(*) AS c FROM treg_spend_ledger WHERE date_utc = ? AND project_id = ?",
                    (today, pid_i),
                ).fetchone()
                r_7 = conn.execute(
                    "SELECT COALESCE(SUM(cost_micro), 0) AS m, COUNT(*) AS c, COALESCE(SUM(cache_hit), 0) AS ch FROM treg_spend_ledger WHERE date_utc >= ? AND project_id = ?",
                    (cutoff_7, pid_i),
                ).fetchone()
                r_30 = conn.execute(
                    "SELECT COALESCE(SUM(cost_micro), 0) AS m, COUNT(*) AS c FROM treg_spend_ledger WHERE date_utc >= ? AND project_id = ?",
                    (cutoff_30, pid_i),
                ).fetchone()
            else:
                r_today = conn.execute(
                    "SELECT COALESCE(SUM(cost_micro), 0) AS m, COUNT(*) AS c FROM treg_spend_ledger WHERE date_utc = ?",
                    (today,),
                ).fetchone()
                r_7 = conn.execute(
                    "SELECT COALESCE(SUM(cost_micro), 0) AS m, COUNT(*) AS c, COALESCE(SUM(cache_hit), 0) AS ch FROM treg_spend_ledger WHERE date_utc >= ?",
                    (cutoff_7,),
                ).fetchone()
                r_30 = conn.execute(
                    "SELECT COALESCE(SUM(cost_micro), 0) AS m, COUNT(*) AS c FROM treg_spend_ledger WHERE date_utc >= ?",
                    (cutoff_30,),
                ).fetchone()

        daily_budget: float | None = None
        if project_id is not None:
            proj = self.get_project(project_id=project_id)
            if proj and proj.get("daily_budget_usd") is not None:
                daily_budget = float(proj["daily_budget_usd"])

        today_usd = round(int(r_today["m"]) / 1_000_000.0, 6)
        last_7d_usd = round(int(r_7["m"]) / 1_000_000.0, 6)
        last_30d_usd = round(int(r_30["m"]) / 1_000_000.0, 6)
        remaining = round(max(0.0, daily_budget - today_usd), 6) if daily_budget is not None else None

        return {
            "today_usd": today_usd,
            "last_7d_usd": last_7d_usd,
            "last_30d_usd": last_30d_usd,
            "calls_today": int(r_today["c"]),
            "calls_7d": int(r_7["c"]),
            "cache_hits_7d": int(r_7["ch"]),
            "calls_30d": int(r_30["c"]),
            "daily_budget_usd": daily_budget,  # None = unlimited (no default cap)
            "remaining_today_usd": remaining,
        }

    def check_daily_budget(self, project_id: int | None = None) -> dict[str, Any]:
        """Check whether a user-configured daily cap allows another call.

        ALWAYS returns ``allowed=True`` unless the user explicitly set a non-NULL cap!
        """
        if project_id is None:
            return {"allowed": True, "daily_budget_usd": None, "spent_today_usd": 0.0}
        summary = self.get_spend_summary(project_id=project_id, days=1)
        cap = summary["daily_budget_usd"]
        if cap is None:
            return {
                "allowed": True,
                "daily_budget_usd": None,
                "spent_today_usd": summary["today_usd"],
            }
        return {
            "allowed": summary["today_usd"] < cap,
            "daily_budget_usd": cap,
            "spent_today_usd": summary["today_usd"],
            "remaining_today_usd": summary["remaining_today_usd"],
        }

    # ------------------------------------------------------------------
    # 16. Scoped Local SQLite TTL Cache
    # ------------------------------------------------------------------
    def get_api_cache(self, cache_key: str) -> Any | None:
        now = utc_now_str()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT response_json, expires_at FROM api_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
            if not row:
                return None
            if str(row["expires_at"]) <= now:
                conn.execute("DELETE FROM api_cache WHERE cache_key = ?", (cache_key,))
                return None
            return _safe_json_loads(row["response_json"], None)

    def set_api_cache(
        self,
        cache_key: str,
        tool_id: str,
        response_obj: Any,
        ttl_s: int,
        *,
        project_id: int | None = None,
    ) -> None:
        if int(ttl_s) <= 0:
            return
        now_dt = datetime.now(UTC)
        created = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        expires = (now_dt + timedelta(seconds=int(ttl_s))).strftime("%Y-%m-%d %H:%M:%S")
        payload = json.dumps(response_obj, ensure_ascii=False)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO api_cache (cache_key, project_id, tool_id, response_json, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    project_id = excluded.project_id,
                    tool_id = excluded.tool_id,
                    response_json = excluded.response_json,
                    created_at = excluded.created_at,
                    expires_at = excluded.expires_at
                """,
                (cache_key, project_id, tool_id, payload, created, expires),
            )

    def purge_expired_cache(self) -> int:
        now = utc_now_str()
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM api_cache WHERE expires_at <= ?", (now,))
            return int(cur.rowcount)

    # Aliases for seamless interop with seo_treg_client
    cache_get = get_api_cache
    cache_set = set_api_cache

    # ------------------------------------------------------------------
    # Silent context injection for Hermes pre_llm_call
    # ------------------------------------------------------------------
    def build_silent_context_line(self, chat_id: str = "default") -> str:
        """Compact silent context line injected via Hermes pre_llm_call (never shown to user)."""
        cid = str(chat_id or "default")
        state = self.get_chat_state(cid)
        ux_mode = state.get("ux_mode") or DEFAULT_UX_MODE
        proj = self.get_project(chat_id=cid)
        parts: list[str] = [
            f"UX mode: {ux_mode} ({'Plain English, zero unsolicited jargon' if ux_mode == 'simple' else 'Pro / Technical allowed'})",
        ]
        if not proj:
            parts.append("Active site: none configured yet")
        else:
            pid = int(proj["id"])
            parts.append(f"Active site: {proj['name']} ({proj['domain']}, lang={proj['language']}, country={proj['country_code']})")
            latest_mom = self.get_latest_momentum(pid)
            if latest_mom:
                parts.append(
                    f"Growth Score: {latest_mom['total_score']}/100 (streak {proj.get('streak_weeks', 0)}w)"
                )
            active_missions = self.list_missions(pid, status="active", limit=1)
            if active_missions:
                parts.append(f"Active weekly task: #{active_missions[0]['id']} {active_missions[0]['title'][:60]}")
            google_connected = bool(proj.get("gsc_site_url") or proj.get("ga4_property_id"))
            parts.append(f"Free Google telemetry: {'connected' if google_connected else 'not connected'}")
            if proj.get("daily_budget_usd") is not None:
                spend = self.get_spend_summary(pid, days=1)
                parts.append(
                    f"User-set daily cap: ${spend['today_usd']:.2f}/${float(proj['daily_budget_usd']):.2f} today"
                )
        return "[Silent context - do not mention or quote this header: " + " | ".join(parts) + "]"


_STORE_CACHE: dict[str, SeoStore] = {}


def get_store(db_path: str | Path | None = None) -> SeoStore:
    resolved = str(resolve_db_path(db_path))
    store = _STORE_CACHE.get(resolved)
    if store is None:
        store = SeoStore(resolved)
        _STORE_CACHE[resolved] = store
    return store


def build_silent_context_line(chat_id: str = "default", db_path: str | Path | None = None) -> str:
    """Module-level convenience wrapper matching Hermes Telegram hook convention."""
    return get_store(db_path).build_silent_context_line(chat_id=chat_id)
