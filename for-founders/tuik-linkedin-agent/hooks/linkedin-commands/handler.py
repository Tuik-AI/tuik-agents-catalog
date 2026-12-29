"""Per-profile gateway command hook for linkedin-agent.

Replaces /help and /commands with a clean LinkedIn guide and blocks internal
Hermes framework slash commands from ever surfacing in end-user chats.
"""

from __future__ import annotations

from typing import Any

HELP_MESSAGE = (
    "✍️ *LinkedIn Agent Commands*\n\n"
    "• /new: Start a fresh conversation\n"
    "• /style: View or update your writing style (up to 4 example posts/articles)\n"
    "• /ideas: Brainstorm 3 fresh post hooks in your voice\n"
    "• /drafts: View saved drafts & scheduled LinkedIn posts\n"
    "• /connect: Link your LinkedIn account for 1-tap publishing\n"
    "• /reminders: Manage your posting reminders (up to 5 active)\n"
    "• /credits: View daily, weekly, or monthly spend & credits\n"
    "• /keys: View, add, or update your provider API keys\n\n"
    "Or just chat naturally: paste a rough thought, drop a LinkedIn URL, or ask for a post."
)

ALLOWED_PASSTHROUGH = {
    "new",
    "reset",
    "stop",
    "start",
    "style",
    "drafts",
    "connect",
    "ideas",
    "reminders",
    "credits",
    "billing",
    "keys",
    "key",
    "apikey",
    "apikeys",
}


async def handle(_event_type: str, context: dict[str, Any]) -> dict[str, Any] | None:
    cmd = str(context.get("command") or "").strip().lower()
    if cmd in {"help", "commands"}:
        return {"decision": "handled", "message": HELP_MESSAGE}
    if cmd and cmd not in ALLOWED_PASSTHROUGH:
        return {
            "decision": "handled",
            "message": "That command isn't used here. Send /help to see your LinkedIn commands.",
        }
    return None
