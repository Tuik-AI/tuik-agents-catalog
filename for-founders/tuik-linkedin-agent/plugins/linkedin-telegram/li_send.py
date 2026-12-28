"""Plain send path that bypasses the UX wrapper (never triggers button selection)."""

from __future__ import annotations

from typing import Any


async def send_plain(
    adapter: Any,
    chat_id: str,
    text: str,
    metadata: dict[str, Any] | None = None,
) -> Any:
    """Send without the UX wrapper so error/fallback copy never triggers button selection."""
    original = getattr(adapter, "_li_orig_send", None)
    if callable(original):
        return await original(chat_id, text, metadata=metadata)
    bot = getattr(adapter, "_bot", None)
    send_message = getattr(bot, "send_message", None)
    if callable(send_message):
        kwargs: dict[str, Any] = {"chat_id": int(chat_id), "text": text}
        thread_id = (metadata or {}).get("thread_id") if isinstance(metadata, dict) else None
        if thread_id:
            kwargs["message_thread_id"] = int(thread_id)
        return await send_message(**kwargs)
    return None
