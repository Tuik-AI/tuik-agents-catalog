"""Constants, labels, callback prompts, and regex patterns for Celeste on Telegram."""

from __future__ import annotations

from pathlib import Path
import re
import sys

PROFILE_DIR = Path(__file__).resolve().parents[2]
CELESTE_PROFILE = PROFILE_DIR.name

# Ensure sibling astro-tools modules are importable cleanly
_ASTRO_TOOLS_PATH = str(PROFILE_DIR / "plugins" / "astro-tools")
if _ASTRO_TOOLS_PATH not in sys.path:
    sys.path.insert(0, _ASTRO_TOOLS_PATH)

CALLBACK_PATTERN = r"^(?:cel:|rem_)"
RESET_BANNER_MARKER = "started a fresh conversation"

SLOW_TURN_DELAY_S = 2.0

STATUS_FALLBACK_STEPS: tuple[str, ...] = (
    "🌙 Reading the sky...",
    "✨ Putting your reading together...",
    "🪐 Almost ready...",
)

TOOL_PHASE_LABELS: dict[str, str] = {
    "astro_manage_profile": "👥 Updating your saved profiles...",
    "astro_natal_chart": "🗺️ Calculating the birth chart...",
    "astro_sky_and_transits": "☀️ Checking today's transits...",
    "astro_yearly_forecast": "📅 Calculating your Solar Return and yearly forecast...",
    "astro_synastry": "💫 Comparing both birth charts...",
    "astro_lunar_calendar": "🌙 Checking Moon phases and upcoming eclipses...",
    "astro_electional_windows": "🧭 Scanning favorable dates...",
    "astro_live_sources": "📰 Checking live astrology sources...",
    "astro_render_wheel": "🎨 Drawing your watercolor chart wheel...",
    "image_generate": "🎨 Painting your illustration...",
    "web_search": "🔍 Looking up astrology references...",
    "web_extract": "📖 Reading astrology notes...",
    "vision_analyze": "👁️ Looking closely at your image...",
    "skill_view": "✨ Preparing your reading...",
    "skills_list": "✨ Preparing your reading...",
    "schedule_cronjob": "🔔 Setting up your scheduled briefing...",
    "cronjob_manage": "🔔 Updating your scheduled briefings...",
    "cronjob": "🔔 Managing your scheduled briefings...",
    "remove_cronjob": "🔔 Removing scheduled briefing...",
}

SIGN_CALLBACK_NAMES: tuple[tuple[str, str, str], ...] = (
    ("aries", "♈", "Aries"),
    ("taurus", "♉", "Taurus"),
    ("gemini", "♊", "Gemini"),
    ("cancer", "♋", "Cancer"),
    ("leo", "♌", "Leo"),
    ("virgo", "♍", "Virgo"),
    ("libra", "♎", "Libra"),
    ("scorpio", "♏", "Scorpio"),
    ("sagittarius", "♐", "Sagittarius"),
    ("capricorn", "♑", "Capricorn"),
    ("aquarius", "♒", "Aquarius"),
    ("pisces", "♓", "Pisces"),
)

ACTION_PROMPTS: dict[str, str] = {
    "cel:onboard": (
        "I want to set up my main astrology profile. Guide me step by step briefly "
        "(name, birth date or sun sign, optional birth time, birth city, current city, and optional scheduled briefings)."
    ),
    "cel:add_person": (
        "I want to save another person's profile in my directory (family, partner, friend, or client). "
        "Ask briefly for what you need."
    ),
    "cel:chart": "Calculate and read my full natal chart, including the watercolor chart wheel on a pure white background.",
    "cel:today": "How is my sky looking today, and what are my personal transits this week?",
    "cel:year": "Build my full yearly forecast for the year ahead (Solar Return in my current city, Annual Profection, eclipses, and quarters).",
    "cel:moon": "What phase is the Moon in right now, and when are the next New Moons, Full Moons, and Eclipses in my chart?",
    "cel:synastry": "I want to do a synastry reading (compatibility between two charts). Ask me who I want to compare with.",
    "cel:news": "Bring me the freshest astrology news and transit highlights today plus the general sky mood.",
    "cel:art": "Create a storybook astrological illustration on a pure white background inspired by my chart or today's sky.",
    "cel:art_year": "Create an illustrated yearly forecast cover on a pure white background based on my upcoming yearly forecast.",
    "cel:timing": "I want to pick good dates over the next few weeks. Ask me what goal or event I am planning for.",
    "cel:no_birth_time": "I do not know my birth time. Save my profile with birth time unknown and move to the next onboarding step.",
    "cel:same_city": "I currently live in the same city where I was born. Save that in my profile and move to the next step.",
    "cel:style_practical": "I prefer practical, everyday, direct readings. Save that preference in my profile.",
    "cel:style_deep": "I prefer deeper, more reflective readings. Save that preference in my profile.",
    "cel:rem_both": (
        "I want to activate both scheduled briefings: 1) General Sky Briefing (all 12 signs and astrology news) "
        "and 2) Personal Briefing for my chart. Ask me only what time and frequency (daily or weekly) I prefer."
    ),
    "cel:rem_general": (
        "I want to set up a General Sky Briefing (all 12 signs, Moon phases, and astrology news). "
        "Ask me only what time and frequency (daily or weekly) I prefer."
    ),
    "cel:rem_personal": (
        "I want to set up a Personal Briefing focused on my sign and transits. "
        "Ask me only what time and frequency (daily or weekly) I prefer."
    ),
    "cel:rem_none": "Not right now for scheduled briefings. Confirm my saved profile and show what we can explore next.",
}

for _slug, _glyph, _en_name in SIGN_CALLBACK_NAMES:
    ACTION_PROMPTS[f"cel:sign:{_slug}"] = (
        f"Give me today's fresh horoscope for {_en_name} ({_glyph}) grounded in today's sky and live astrology sources."
    )

# Deterministic anti-loop backstop: opting out of a preset never re-triggers the same preset menu
SUPPRESSED_MODE_FOR_PROMPT: dict[str, str] = {
    ACTION_PROMPTS["cel:rem_none"]: "reminders_offer",
    ACTION_PROMPTS["cel:no_birth_time"]: "birth_time_offer",
    ACTION_PROMPTS["cel:same_city"]: "residence_offer",
    ACTION_PROMPTS["cel:style_practical"]: "style_offer",
    ACTION_PROMPTS["cel:style_deep"]: "style_offer",
}

FRIENDLY_CREDITS_MSG = (
    "Your AI credits are temporarily out right now 🙏 "
    "You can top up at [Top up AI credits on OpenRouter](https://openrouter.ai/settings/credits) and message me again."
)

CREDITS_ERR_RE = re.compile(
    r"(?i)(?:error\s*code:\s*402|http\s*402|insufficient\s+credits|credits_exhausted|more\s+credits\s+required)",
)
SECRET_RE = re.compile(
    r"(?:sk-or-v1-[A-Za-z0-9_-]{16,}|sk-ant-[A-Za-z0-9_-]{16,}|sk-proj-[A-Za-z0-9_-]{16,}|"
    r"AIzaSy[A-Za-z0-9_-]{20,}|\b(?:AKIA|ASIA)[0-9A-Z]{16}\b|"
    r"gh[pos]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"xox[abps]-[A-Za-z0-9-]{16,}|\b\d{8,12}:AA[A-Za-z0-9_-]{20,}\b|Bearer\s+[A-Za-z0-9._-]{20,})"
)
MEDIA_LINE_RE = re.compile(r"(?m)^[ \t]*MEDIA:[^\n]+$")
URL_TOKEN_RE = re.compile(r"https?://[^\s<>)\]]+")
RECOVERED_PREFIX_RE = re.compile(r"(?im)^\[recovered[^\]]*\]\s*")
CRON_WRAP_RE = re.compile(r"(?im)^(?:cronjob|cron)\s+response:\s*|^\[(?:scheduled|cron)[^\]]*\]\s*")
SESSION_RESET_BANNER_RE = re.compile(r"(?is)^\s*✨?\s*(?:session\s+reset|new\s+session\s+started|started\s+a\s+fresh)")
HERMES_RESET_META_RE = re.compile(r"(?im)(?:◆\s*(?:Model|Provider|Context):|✦\s*Tip:|^(?:Model|Provider|Context|Tip):\s+)")
HEX12_LEAK_RE = re.compile(r"\b(?:session|job|run)_[0-9a-f]{8,16}\b", re.IGNORECASE)
INTERNAL_NAMES_RE = re.compile(
    r"\b(?:astro_manage_profile|astro_natal_chart|astro_sky_and_transits|astro_yearly_forecast|"
    r"astro_synastry|astro_lunar_calendar|astro_electional_windows|astro_live_sources|"
    r"astro_render_wheel|openrouter_everything|openrouter-everything|celeste-telegram|astro-tools|"
    r"tuik-ops-commands|guard-astrology(?:\.py)?|guard-celeste(?:\.py)?|skill_view|web_extract|"
    r"onboarding-and-profiles|zodiac-signs-guide|natal-chart|transits-and-horoscope|"
    r"yearly-forecast|synastry-and-compatibility|lunar-cycles-and-eclipses|"
    r"electional-timing|astrology-news-and-briefings|astrological-illustration)\b",
    re.IGNORECASE,
)
LEAK_DEFENSE_RE = re.compile(
    r"(?:/(?:root|home/[^/\s]+)/\.(?:hermes|ssh|aws|gnupg)/|/(?:etc|proc|sys|var/log|usr/local/lib/hermes-agent)/[A-Za-z0-9._/-]+|"
    r"Traceback \(most recent call last\):|"
    r'File "/(?:root|home|Users)/[^"]+", line \d+|PermissionError:|sqlite3\.OperationalError:)'
)
