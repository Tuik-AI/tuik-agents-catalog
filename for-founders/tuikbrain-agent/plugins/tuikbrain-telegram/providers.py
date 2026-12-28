"""Canonical Tuik Brain provider catalog, command menu, and shared constants."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

PROFILE_DIR = Path(__file__).resolve().parents[2]
_DEFAULT_PROFILE = PROFILE_DIR.name if PROFILE_DIR.parent.name == "profiles" else "tuikbrain-agent"
TUIKBRAIN_PROFILE = os.environ.get("TUIKBRAIN_PROFILE", "").strip() or _DEFAULT_PROFILE

MAX_USER_CRONS = 5
PENDING_OAUTH_TTL_S = 900.0
SLOW_TURN_DELAY_S = 5.0

OPENROUTER_TOPUP_URL = "https://openrouter.ai/settings/credits"
OPENROUTER_KEYS_URL = "https://openrouter.ai/settings/keys"
TREG_TOPUP_URL = "https://treg.to"
COMPOSIO_TOPUP_URL = "https://app.composio.dev/settings/billing"
COMPOSIO_SETUP_URL = "https://app.composio.dev"
ZERNIO_SETUP_URL = "https://zernio.link/marco-rodrigues"
CONTEXT_DEV_SETUP_URL = "https://link.context.dev/marco-rodrigues"
TREG_SETUP_URL = "https://go.treg.to/marco"

OPTIONAL_INTEGRATION_CATALOG: dict[str, dict[str, object]] = {
    "composio": {
        "text": "🔗 Connect Composio",
        "url": COMPOSIO_SETUP_URL,
        "keywords": ("composio.dev", "connect.composio.dev"),
    },
    "zernio": {
        "text": "🚀 Connect Zernio",
        "url": ZERNIO_SETUP_URL,
        "keywords": ("zernio.link", "zernio.com"),
    },
    "context_dev": {
        "text": "🔍 Connect Context.dev",
        "url": CONTEXT_DEV_SETUP_URL,
        "keywords": ("link.context.dev", "context.dev"),
    },
    "treg": {
        "text": "⚡ Connect treg.to",
        "url": TREG_SETUP_URL,
        "keywords": ("go.treg.to", "treg.to"),
    },
}


@dataclass(frozen=True)
class ProviderSpec:
    slug: str
    label: str
    catalog_desc: str
    menu_num: str | None = None
    menu_desc: str = ""
    aliases: tuple[str, ...] = ()
    paste_oauth: bool = False
    oauth_port: str | None = None


PROVIDERS: tuple[ProviderSpec, ...] = (
    ProviderSpec(
        slug="gmail",
        label="Gmail",
        catalog_desc="Gmail (Google email & contacts, 1-click sign-in)",
        menu_num="1",
        menu_desc="Google email & contacts (1-click sign-in)",
        aliases=("gmail",),
    ),
    ProviderSpec(
        slug="googlecalendar",
        label="Google Calendar",
        catalog_desc="Google Calendar (meetings, calendar events & prep, 1-click sign-in)",
        menu_num="2",
        menu_desc="Meetings, calendar & pre-meeting prep (1-click sign-in)",
        aliases=("googlecalendar", "gcal", "calendar"),
    ),
    ProviderSpec(
        slug="google",
        label="Google",
        catalog_desc="Google (Gmail + Google Calendar together)",
        aliases=("google",),
        paste_oauth=True,
        oauth_port="41997",
    ),
    ProviderSpec(
        slug="outlook",
        label="Outlook / Microsoft 365",
        catalog_desc="Outlook / Microsoft 365 / Office 365 (mail, calendar & contacts)",
        menu_num="3",
        menu_desc="Outlook email, calendar & contacts (1-click sign-in)",
        aliases=("outlook", "microsoft365", "m365", "office365"),
    ),
    ProviderSpec(
        slug="googledrive",
        label="Google Drive",
        catalog_desc="Google Drive / Google Docs (Drive files, Docs & memos)",
        menu_num="4",
        menu_desc="Drive files & Google Docs (1-click sign-in)",
        aliases=("googledrive", "gdrive", "drive", "googledocs", "gdocs"),
    ),
    ProviderSpec(
        slug="notion",
        label="Notion",
        catalog_desc="Notion (workspace pages & notes)",
        menu_num="5",
        menu_desc="Pages & docs (1-click sign-in)",
        aliases=("notion",),
        paste_oauth=True,
        oauth_port="41999",
    ),
    ProviderSpec(
        slug="slack",
        label="Slack",
        catalog_desc="Slack (channels & messages)",
        menu_num="6",
        menu_desc="Channels & messages (1-click sign-in)",
        aliases=("slack",),
    ),
    ProviderSpec(
        slug="hubspot",
        label="HubSpot",
        catalog_desc="HubSpot (CRM contacts, companies & deals)",
        menu_num="7",
        menu_desc="CRM contacts, companies & deals (1-click sign-in)",
        aliases=("hubspot",),
    ),
    ProviderSpec(
        slug="clickup",
        label="ClickUp",
        catalog_desc="ClickUp (tasks, lists & projects)",
        menu_num="8",
        menu_desc="Tasks & lists (1-click sign-in)",
        aliases=("clickup",),
    ),
    ProviderSpec(
        slug="granola",
        label="Granola",
        catalog_desc="Granola (meeting notes, 1-click sign-in)",
        menu_num="9",
        menu_desc="Meeting notes (1-click sign-in)",
        aliases=("granola",),
        paste_oauth=True,
        oauth_port="41998",
    ),
    ProviderSpec(
        slug="fireflies",
        label="Fireflies",
        catalog_desc="Fireflies / Fireflies.ai (meeting transcripts, 1-click sign-in)",
        menu_num="10",
        menu_desc="Meeting transcripts (1-click sign-in)",
        aliases=("fireflies",),
        paste_oauth=True,
        oauth_port="42000",
    ),
)

PROVIDER_LABELS: dict[str, str] = {p.slug: p.label for p in PROVIDERS}
CONNECT_APP_CATALOG: dict[str, str] = {p.slug: p.catalog_desc for p in PROVIDERS}
CONNECT_ALIAS_NORM: dict[str, str] = {
    alias: p.slug for p in PROVIDERS for alias in p.aliases
}
CONNECT_MENU_APPS: list[tuple[str, str, str, str]] = [
    (p.menu_num, p.slug, p.label, p.menu_desc)
    for p in PROVIDERS
    if p.menu_num is not None
]
CONNECT_DIGITS: dict[str, tuple[str, str]] = {
    num: (slug, label) for num, slug, label, _ in CONNECT_MENU_APPS
}
PASTE_OAUTH_PROVIDERS: set[str] = {p.slug for p in PROVIDERS if p.paste_oauth}
LOCAL_OAUTH_PORT_PROVIDER: dict[str, tuple[str, str]] = {
    p.oauth_port: (p.slug, p.label)
    for p in PROVIDERS
    if p.oauth_port is not None
}

COMMAND_MENU: tuple[tuple[str, str, str], ...] = (
    ("new", "Start a fresh conversation", ""),
    ("summary", "Daily summary of synced notes, meetings & follow-ups", "Daily summary of notes & follow-ups"),
    ("search", "Search notes, meetings, contacts & images", "Search notes, meetings & contacts"),
    ("loops", "View your open follow-ups and commitments", "View open follow-ups and promises"),
    (
        "reminders",
        f"View, pause, or remove your personal scheduled reminders (up to {MAX_USER_CRONS})",
        "View, pause, or remove your personal scheduled reminders",
    ),
    (
        "revert",
        "Undo your last save, edit, archive, or follow-up update (alias: /undo)",
        "Undo your last save, edit, archive, or follow-up update",
    ),
    ("sync", "Sync your connected apps and notes right now", "Sync your connected apps right now"),
    ("customize", "View or customize your brain categories", "Customize your brain categories"),
    (
        "connect",
        "Connect Granola, Notion, Fireflies, Google, Outlook, Slack & more",
        "Connect Gmail, Google Calendar, Outlook, Slack, Notion & more",
    ),
    (
        "labels",
        "View or rename labels on your connected apps & accounts",
        "View or edit labels on connected Gmail, Calendar & other accounts",
    ),
    ("credits", "View daily, weekly, or monthly spend & OpenRouter billing (alias: /billing)", ""),
)

WELCOME_TEXT = (
    "🧠 **Hey, welcome back to your Second Brain!**\n\n"
    "Drop a note, hold the mic for a voice memo, forward a screenshot, or ask about anything you've saved before. "
    "I'll organize it and keep track of your follow-ups automatically.\n\n"
    "Want to connect Gmail, Calendar, Notion, or Slack, or get a quick brief? Just ask in plain words anytime (or type /help for shortcuts)."
)

STARTER_WELCOME_TEXT = (
    "🧠 **Hey, welcome to your Second Brain!**\n\n"
    "I'm here to remember the things you don't want to keep in your head, from quick voice notes and meeting notes to screenshots, contacts, and open follow-ups.\n\n"
    "Just message me like you'd text yourself, or tap one of the quick starts below."
)

HELP_TEXT = (
    "🧠 **Tuik Brain Shortcuts**\n\n"
    "You can always just talk to me in plain words. If you like quick commands, here are the ones available:\n"
    + "\n".join(f"• /{cmd}: {desc}" for cmd, desc, _ in COMMAND_MENU)
)

VOICE_STARTER_PROMPT = (
    "🎙️ Hold the mic button right now and tell me one thing on your mind. "
    "I'll transcribe it, pull out any follow-ups, and save it for you."
)

TIMEZONE_QUICK_PICKS: tuple[tuple[str, str], ...] = (
    ("🇺🇸 US Pacific (PT)", "America/Los_Angeles"),
    ("🇺🇸 US Eastern (ET)", "America/New_York"),
    ("🇺🇸 US Central (CT)", "America/Chicago"),
    ("🇬🇧 UK / London", "Europe/London"),
    ("🇪🇺 Central Europe", "Europe/Berlin"),
    ("🇦🇪 Dubai / Gulf", "Asia/Dubai"),
    ("🇸🇬 Singapore / HK", "Asia/Singapore"),
    ("🇯🇵 Tokyo", "Asia/Tokyo"),
    ("🇦🇺 Sydney", "Australia/Sydney"),
)


def build_new_session_text(title: str = "") -> str:
    clean_title = " ".join((title or "").split()).strip()
    header = (
        f"✨ **Fresh conversation started: {clean_title}**"
        if clean_title
        else "✨ **Fresh conversation started**"
    )
    return (
        f"{header}\n\n"
        "Your saved notes, meetings, contacts, and reminders are right where you left them.\n\n"
        "Send a note, voice memo, photo, or question anytime."
    )
