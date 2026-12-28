"""Celeste Telegram UX plugin entry point."""

from __future__ import annotations

from ._hooks import register as register
from ._text import sanitize_outbound_text as sanitize_outbound_text

__all__ = ["register", "sanitize_outbound_text"]
