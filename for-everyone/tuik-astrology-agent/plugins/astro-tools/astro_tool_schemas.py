"""Tool schemas for Celeste's astro-tools Hermes plugin."""

from __future__ import annotations

MANAGE_PROFILE_SCHEMA = {
    "name": "astro_manage_profile",
    "description": (
        "Manage Celeste's multi-person astrological directory (owner plus family, partners, friends, clients). "
        "Actions: 'save' (creates/updates a person, auto-geocodes birth_city and current_city with historical timezone), "
        "'get' (fetches one saved person or owner), 'list' (lists everyone saved), 'delete' (removes a saved person; requires confirmed=true after explicit user confirmation)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["save", "get", "list", "delete"]},
            "name": {"type": "string", "description": "Person's name (or 'me' for owner on get)."},
            "confirmed": {"type": "boolean", "description": "Required true ONLY after explicit user confirmation when action='delete'."},
            "is_owner": {"type": "boolean", "description": "True if this is the primary user of the Telegram chat."},
            "relation": {"type": "string", "description": "Tag such as self, partner, family, friend, client, other."},
            "sun_sign_hint": {"type": "string", "description": "Optional zodiac sign if birth date is not given yet."},
            "birth_date": {"type": "string", "description": "YYYY-MM-DD birth date."},
            "birth_time": {"type": "string", "description": "HH:MM 24h local birth time, or empty if unknown."},
            "birth_time_known": {"type": "boolean", "description": "False if birth time is unknown."},
            "birth_city": {"type": "string", "description": "City of birth (e.g., London, New York, Lisbon)."},
            "birth_country": {"type": "string", "description": "Country of birth."},
            "current_city": {"type": "string", "description": "Current city of residence (used for Solar Return, local sky, and reminder timezone)."},
            "current_country": {"type": "string", "description": "Current country of residence."},
            "house_system": {"type": "string", "enum": ["P", "W"], "description": "P = Placidus (default), W = Whole Sign."},
            "reading_style": {"type": "string", "enum": ["practical", "deep"], "description": "practical (everyday and direct) or deep (reflective and psychological)."},
            "notes": {"type": "string", "description": "Optional short personal notes."},
        },
        "required": ["action"],
    },
}

NATAL_CHART_SCHEMA = {
    "name": "astro_natal_chart",
    "description": (
        "Calculate an exact natal chart via Swiss Ephemeris for a saved person (by name or 'me') OR ad-hoc birth data. "
        "Returns Big Three (Sun, Moon, Ascendant), all planets, retrogrades, 12 houses, aspects, elements, and modalities."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "person": {"type": "string", "description": "Saved person's name or 'me' for the owner."},
            "name": {"type": "string", "description": "Ad-hoc person name if not saved."},
            "birth_date": {"type": "string", "description": "Ad-hoc YYYY-MM-DD."},
            "birth_time": {"type": "string", "description": "Ad-hoc HH:MM (leave empty if unknown)."},
            "birth_time_known": {"type": "boolean"},
            "birth_city": {"type": "string", "description": "Ad-hoc birth city."},
            "birth_country": {"type": "string", "description": "Ad-hoc birth country."},
            "house_system": {"type": "string", "enum": ["P", "W"]},
        },
    },
}

SKY_AND_TRANSITS_SCHEMA = {
    "name": "astro_sky_and_transits",
    "description": (
        "Compute the live planetary sky (Sun season, Moon sign and phase, active retrogrades, sky aspects) "
        "AND optionally exact personal transits over a saved person's natal chart for today or the next N days."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "person": {"type": "string", "description": "Optional saved person name or 'me'. Omit for general sky only."},
            "target_date": {"type": "string", "description": "Optional YYYY-MM-DD (defaults to today)."},
            "days_ahead": {"type": "integer", "description": "Days to scan for upcoming exact transit hits (1-30, default 7)."},
            "tz_name": {"type": "string", "description": "Optional IANA timezone (defaults to owner's current_tz or UTC)."},
        },
    },
}

YEARLY_FORECAST_SCHEMA = {
    "name": "astro_yearly_forecast",
    "description": (
        "Compute a full yearly forecast (for the current, upcoming, or any requested year) for a saved person or ad-hoc birth data: "
        "exact Solar Return chart (relocated to current_city), Hellenistic Annual Profection and Lord of the Year, "
        "quarter-by-quarter outer planet transits, eclipses on natal houses, and all Mercury retrograde dates."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "person": {"type": "string", "description": "Saved person name or 'me'."},
            "target_year": {"type": "integer", "description": "Forecast year (defaults to current or upcoming year if omitted)."},
            "relocation_city": {"type": "string", "description": "Optional city where the person lives or spends their birthday."},
            "relocation_country": {"type": "string"},
            "birth_date": {"type": "string", "description": "Optional ad-hoc YYYY-MM-DD if person not saved."},
            "birth_time": {"type": "string"},
            "birth_city": {"type": "string"},
        },
    },
}

SYNASTRY_SCHEMA = {
    "name": "astro_synastry",
    "description": (
        "Calculate relationship synastry between two people (using saved directory names or ad-hoc birth dates and cities): "
        "cross-aspects, harmonic vs challenging balance, and house overlays."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "person_a": {"type": "string", "description": "First saved person name or 'me'."},
            "person_b": {"type": "string", "description": "Second saved person name."},
            "b_birth_date": {"type": "string", "description": "Optional ad-hoc YYYY-MM-DD for person B if not saved."},
            "b_birth_time": {"type": "string"},
            "b_birth_city": {"type": "string"},
        },
        "required": ["person_a", "person_b"],
    },
}

LUNAR_CALENDAR_SCHEMA = {
    "name": "astro_lunar_calendar",
    "description": (
        "Compute current Moon phase and sign plus exact upcoming New Moons, Full Moons, and Solar/Lunar Eclipses "
        "in local timezone, mapped to a saved person's natal houses if provided."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "person": {"type": "string", "description": "Optional saved person name or 'me' to map lunations to natal houses."},
            "start_date": {"type": "string", "description": "Optional YYYY-MM-DD (defaults to today)."},
            "days": {"type": "integer", "description": "Days ahead to scan (default 45, up to 365)."},
            "eclipses_only": {"type": "boolean", "description": "If true, return only Solar and Lunar eclipses."},
        },
    },
}

ELECTIONAL_WINDOWS_SCHEMA = {
    "name": "astro_electional_windows",
    "description": (
        "Scan the next 7 to 90 days to find favorable vs challenging date windows for launching a project, "
        "signing a contract, travel, or an important conversation."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "topic": {"type": "string", "description": "Goal or activity (e.g., launch project, sign contract, travel)."},
            "person": {"type": "string", "description": "Optional saved person name or 'me' for personalized timing."},
            "start_date": {"type": "string", "description": "Optional YYYY-MM-DD."},
            "days": {"type": "integer", "description": "Days to scan (7-90, default 30)."},
        },
    },
}

LIVE_SOURCES_SCHEMA = {
    "name": "astro_live_sources",
    "description": (
        "Fast parallel cached scraper of 16 verified astrology websites "
        "(Astro.com, Astro-Seek, Cafe Astrology, Astrology.com, AstrologyZone, Astrostyle, "
        "Astrology King, Astro Butterfly, Darkstar, Forever Conscious, The Astrology Podcast, SAPO Astral). "
        "Modes: 'cosmic_news' (latest articles and transits), 'sign_horoscope' (any of the 12 signs daily/weekly/monthly/yearly), "
        "'source_snapshot' (direct read of one vetted source key)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "mode": {"type": "string", "enum": ["cosmic_news", "sign_horoscope", "source_snapshot"]},
            "sign": {"type": "string", "description": "Any of the 12 zodiac signs (required for sign_horoscope)."},
            "timeframe": {"type": "string", "enum": ["daily", "weekly", "monthly", "yearly"], "description": "For sign_horoscope."},
            "topic": {"type": "string", "description": "Optional keyword filter for cosmic_news (e.g., eclipse, saturn, mercury, yearly)."},
            "source_key": {"type": "string", "description": "Specific source key for source_snapshot (e.g., astro_seek_transits, cafe_astrology)."},
            "max_items": {"type": "integer", "description": "Max items for cosmic_news (default 10)."},
            "force_refresh": {"type": "boolean", "description": "Bypass 2h cache if true."},
        },
        "required": ["mode"],
    },
}

RENDER_WHEEL_SCHEMA = {
    "name": "astro_render_wheel",
    "description": (
        "Render an exact, high-resolution watercolor astrological chart wheel PNG on a PURE WHITE (#FFFFFF) background. "
        "Supports chart_type: 'natal', 'solar_return', 'transit' (bi-wheel), or 'synastry' (bi-wheel). "
        "Returns the local file path to send to Telegram via MEDIA:<path> on its own line."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "chart_type": {"type": "string", "enum": ["natal", "solar_return", "transit", "synastry"]},
            "person": {"type": "string", "description": "Primary saved person name or 'me'."},
            "person_b": {"type": "string", "description": "Second saved person name (for synastry)."},
            "target_year": {"type": "integer", "description": "Year for solar_return (defaults to current or upcoming year if omitted)."},
            "target_date": {"type": "string", "description": "Optional YYYY-MM-DD for transit wheel."},
            "birth_date": {"type": "string", "description": "Optional ad-hoc YYYY-MM-DD if person not saved."},
            "birth_time": {"type": "string"},
            "birth_city": {"type": "string"},
        },
        "required": ["chart_type"],
    },
}
