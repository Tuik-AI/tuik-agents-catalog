"""Per-profile gateway command hook for tuikbrain-agent."""

from __future__ import annotations

from typing import Any

COMMAND_MENU: tuple[tuple[str, str], ...] = (
    ("new", "Start a fresh conversation"),
    ("summary", "Daily summary of synced notes, meetings & follow-ups"),
    ("search", "Search notes, meetings, contacts & images"),
    ("loops", "View your open follow-ups and commitments"),
    ("reminders", "View, pause, or remove your personal scheduled reminders (up to 5)"),
    ("revert", "Undo your last save, edit, archive, or follow-up update (alias: /undo)"),
    ("sync", "Sync your connected apps and notes right now"),
    ("customize", "View or customize your brain categories"),
    ("connect", "Connect Granola, Notion, Fireflies, Google, Outlook, Slack & more"),
    ("labels", "View or rename labels on your connected apps & accounts"),
    ("credits", "View daily, weekly, or monthly spend & OpenRouter billing (alias: /billing)"),
)

HELP_MESSAGE = (
    "🧠 *Tuik Brain Commands*\n\n"
    + "\n".join(f"• /{cmd}: {desc}" for cmd, desc in COMMAND_MENU)
    + "\n\nYou can also message naturally anytime. Send a note, photo, voice note, reminder request, or question."
)

ALLOWED_PASSTHROUGH = {
    *{cmd for cmd, _ in COMMAND_MENU},
    "undo",
    "billing",
    "keys",
    "apikeys",
    "reset",
    "stop",
    "start",
}


async def handle(_event_type: str, context: dict[str, Any]) -> dict[str, Any] | None:
    cmd = str(context.get("command") or "").strip().lower()
    if cmd in {"help", "commands"}:
        return {"decision": "handled", "message": HELP_MESSAGE}
    if cmd and cmd not in ALLOWED_PASSTHROUGH:
        return {
            "decision": "handled",
            "message": "That command isn't used here. Send /help to see your Tuik Brain commands.",
        }
    return None
