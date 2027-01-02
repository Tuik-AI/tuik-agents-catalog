"""Outbound text hygiene, secret scrubbing, MEDIA/URL preservation, and Telegram HTML formatting."""

from __future__ import annotations

import html
from pathlib import Path
import re

from . import _leak_audit
from ._constants import (
    CRON_WRAP_RE,
    HEX12_LEAK_RE,
    HTML_ENTITY_RE,
    INTERNAL_NAMES_RE,
    LEAK_DEFENSE_RE,
    MEDIA_LINE_RE,
    PROFILE_DIR,
    RECOVERED_PREFIX_RE,
    SECRET_RE,
    SNAG_MSG,
    URL_TOKEN_RE,
    WHITE_LABEL_DEFLECTION,
)

_SAFE_MEDIA_ROOTS = tuple(
    (PROFILE_DIR / sub).resolve()
    for sub in ("cache/generated/images", "cache/images", "cache/exports", "image_cache", "cache")
)
_SAFE_MEDIA_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".md", ".txt", ".csv", ".json"})
_DENIED_MEDIA_NAMES = frozenset({
    ".env", "config.yaml", "auth.json", "state.db", "seo.db",
    "soul.md", "jobs.json", "guard-seo.py", "shell-hooks-allowlist.json",
})

_WORKSPACE_SETTINGS_RE = re.compile(
    r"(?im)(?:(?<![A-Za-z0-9_])\.env\b|\bconfig\.yaml\b|\b(?:SOUL|SKILL)\.md\b)"
)
_CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```")
_BOLD_DASH_RE = re.compile(r"(\*\*[^*\n]+\*\*)\s*[—–]\s*")
_NUM_EN_DASH_RE = re.compile(r"(\d)\s*–\s*(\d)")
_PROSE_EM_DASH_RE = re.compile(r"\s*—\s*")
_PROSE_EN_DASH_RE = re.compile(r"(?<=\S)\s+–\s+(?=\S)|\s*–\s*")
_PROSE_SEMI_RE = re.compile(r"\s*;\s*")
_STT_ECHO_RE = re.compile(r'^\s*(?:🎙️|🎙|🎤)\s+["“].+["”]\s*$')


def truncate_label(name: str, limit: int = 18) -> str:
    clean = re.sub(r"\s+", " ", (name or "")).strip()
    if len(clean) <= limit:
        return clean
    if limit <= 1:
        return "…"
    cut = clean[: limit - 1]
    if " " in cut and cut.rfind(" ") >= max(4, limit // 2):
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,.-–—:") + "…"


def is_safe_media_line(line: str) -> bool:
    raw = re.sub(r"^[ \t]*MEDIA:", "", line, count=1).strip()
    if not raw or ".." in raw.replace("\\", "/").split("/"):
        return False
    p = Path(raw)
    if not p.is_absolute():
        return False
    if p.name.lower() in _DENIED_MEDIA_NAMES or p.suffix.lower() not in _SAFE_MEDIA_EXTS:
        return False
    try:
        resolved = p.resolve()
    except OSError:
        return False
    return any(resolved.is_relative_to(root) for root in _SAFE_MEDIA_ROOTS)


def _mask_tokens(text: str) -> tuple[str, list[str], list[str], list[str], list[str]]:
    media: list[str] = []
    urls: list[str] = []
    code_blocks: list[str] = []
    entities: list[str] = []

    def _stash_media(match: re.Match[str]) -> str:
        full = match.group(0)
        if not is_safe_media_line(full):
            return full
        media.append(full)
        return f"__SEO_MEDIA_TOKEN_{len(media) - 1}__"

    def _stash_code(match: re.Match[str]) -> str:
        code_blocks.append(match.group(0))
        return f"__SEO_CODE_TOKEN_{len(code_blocks) - 1}__"

    def _stash_url(match: re.Match[str]) -> str:
        full = match.group(0)
        core = full.rstrip(".,;:!?")
        trailing = full[len(core) :]
        if not core:
            return full
        urls.append(core)
        return f"__SEO_URL_TOKEN_{len(urls) - 1}__{trailing}"

    def _stash_entity(match: re.Match[str]) -> str:
        entities.append(match.group(0))
        return f"__SEO_ENT_TOKEN_{len(entities) - 1}__"

    masked = MEDIA_LINE_RE.sub(_stash_media, text)
    masked = _CODE_BLOCK_RE.sub(_stash_code, masked)
    masked = URL_TOKEN_RE.sub(_stash_url, masked)
    masked = HTML_ENTITY_RE.sub(_stash_entity, masked)
    return masked, media, urls, code_blocks, entities


def _restore_tokens(
    masked: str,
    media: list[str],
    urls: list[str],
    code_blocks: list[str],
    entities: list[str],
) -> str:
    for idx, original in enumerate(entities):
        masked = masked.replace(f"__SEO_ENT_TOKEN_{idx}__", original)
    for idx, original in enumerate(urls):
        masked = masked.replace(f"__SEO_URL_TOKEN_{idx}__", original)
    for idx, original in enumerate(code_blocks):
        masked = masked.replace(f"__SEO_CODE_TOKEN_{idx}__", original)
    for idx, original in enumerate(media):
        masked = masked.replace(f"__SEO_MEDIA_TOKEN_{idx}__", original)
    return masked


def _scrub_prose_punctuation(text: str) -> str:
    # Convert numeric en-dash ranges (e.g. 1–10) to ASCII hyphens, then replace em/en-dash connectors and semicolons.
    out = _NUM_EN_DASH_RE.sub(r"\1-\2", text)
    out = _BOLD_DASH_RE.sub(r"\1: ", out)
    out = _PROSE_EM_DASH_RE.sub(", ", out)
    out = _PROSE_EN_DASH_RE.sub(", ", out)
    out = _PROSE_SEMI_RE.sub(". ", out)
    # Clean any accidental double punctuation introduced by replacements.
    out = re.sub(r",\s*,", ",", out)
    out = re.sub(r"\.\s*\.", ".", out)
    return out


def sanitize_outbound_text(text: str, user_message: str = "", *, run_semantic: bool = False) -> str:
    """Scrub secrets, internal names, em/en dashes, and semicolons while keeping safe MEDIA & URLs."""
    if not text:
        return ""
    cleaned = SECRET_RE.sub("[redacted]", text)
    cleaned = RECOVERED_PREFIX_RE.sub("", cleaned)
    cleaned = CRON_WRAP_RE.sub("", cleaned)

    masked, media, urls, code_blocks, entities = _mask_tokens(cleaned)
    if LEAK_DEFENSE_RE.search(masked) or MEDIA_LINE_RE.search(masked):
        return SNAG_MSG

    masked = INTERNAL_NAMES_RE.sub("growth assistant", masked)
    masked = _WORKSPACE_SETTINGS_RE.sub("assistant settings", masked)
    masked = HEX12_LEAK_RE.sub("", masked)
    masked = _scrub_prose_punctuation(masked)

    if _leak_audit.has_deterministic_self_disclosure(masked):
        return WHITE_LABEL_DEFLECTION
    if run_semantic:
        verdict = _leak_audit.audit_leak_with_llm(masked, user_message=user_message)
        if verdict is True:
            return WHITE_LABEL_DEFLECTION

    restored = _restore_tokens(masked, media, urls, code_blocks, entities)
    # Also ensure secrets inside code blocks are never leaked.
    restored = SECRET_RE.sub("[redacted]", restored)
    return re.sub(r"\n{3,}", "\n\n", restored).strip()


def is_stt_transcript_echo(text: str) -> bool:
    return bool(_STT_ECHO_RE.match(text or ""))


def markdown_to_telegram_html(text: str) -> str:
    """Convert lightweight bold/code/link Markdown in our curated cards to safe Telegram HTML."""
    escaped = html.escape(text or "")
    # Inline code `...`
    escaped = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", escaped)
    # Bold **...**
    escaped = re.sub(r"\*\*([^*\n]+)\*\*", r"<b>\1</b>", escaped)
    return escaped
