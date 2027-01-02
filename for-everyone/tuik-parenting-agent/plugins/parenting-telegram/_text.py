"""Outbound text sanitizing for Parenting Agent (Nina)."""

from __future__ import annotations

from pathlib import Path
import re

from . import _constants  # noqa: F401
from . import _leak_audit
from ._constants import (
    CREDITS_ERR_RE,
    CRON_WRAP_RE,
    FRIENDLY_CREDITS_MSG,
    HERMES_RESET_META_RE,
    HEX12_LEAK_RE,
    INTERNAL_NAMES_RE,
    LEAK_DEFENSE_RE,
    MEDIA_LINE_RE,
    PROFILE_DIR,
    RECOVERED_PREFIX_RE,
    SECRET_RE,
    SESSION_RESET_BANNER_RE,
    URL_TOKEN_RE,
)

audit_leak_with_llm = _leak_audit.audit_leak_with_llm

WHITE_LABEL_DEFLECTION = (
    "I'm Nina 💛 I'm just a mom here to talk with you about your kids and your day at home. "
    "What's going on on your side right now?"
)
_SNAG_MSG = (
    "I'm having a slow moment right now 🤍 Can you send that one more time? "
    "Everything you've shared about your family is still safe."
)
_WORKSPACE_SETTINGS_RE = re.compile(
    r"(?im)(?:(?<![A-Za-z0-9_])\.env\b|\bconfig\.yaml\b|\b(?:SOUL|SKILL)\.md\b)"
)
_SAFE_MEDIA_ROOTS = tuple(
    (PROFILE_DIR / sub).resolve()
    for sub in ("workspace/exports", "image_cache", "cache/images", "cache/vision", "cache/documents", "cache/exports")
)
_SAFE_MEDIA_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".pdf", ".csv", ".md", ".txt", ".json"})
_DENIED_MEDIA_NAMES = frozenset({
    ".env", "config.yaml", "config.example.yaml", "auth.json", "state.db",
    "soul.md", "family_state.json", "family_logs.json", "milk_stash.json",
    "blw_tracker.json", "jobs.json", "guard-parenting.py",
})
_BOLD_DASH_RE = re.compile(r"(\*\*[^*\n]+\*\*)\s*[—–]\s*")
_NUM_EN_DASH_RE = re.compile(r"(\d)\s*–\s*(\d)")
_PROSE_DASH_RE = re.compile(r"\s*[—–]\s*")
_STT_ECHO_RE = re.compile(r'^\s*(?:🎙️|🎙|🎤)\s+["“].+["”]\s*$')


def is_stt_transcript_echo(text: str) -> bool:
    """True for Hermes's inbound STT echo so it passes cleanly untouched."""
    return bool(_STT_ECHO_RE.match(text or ""))


def _is_safe_media_line(line: str) -> bool:
    raw = re.sub(r"^[ \t]*MEDIA:", "", line, count=1).strip()
    if not raw or "\x00" in raw or ".." in raw.replace("\\", "/").split("/"):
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


def _mask_tokens(text: str) -> tuple[str, list[str], list[str]]:
    media: list[str] = []
    urls: list[str] = []

    def _stash_media(match: re.Match[str]) -> str:
        full = match.group(0)
        if not _is_safe_media_line(full):
            return full
        media.append(full)
        return f"__PA_MEDIA_TOKEN_{len(media) - 1}__"

    def _stash_url(match: re.Match[str]) -> str:
        urls.append(match.group(0))
        return f"__PA_URL_TOKEN_{len(urls) - 1}__"

    masked = MEDIA_LINE_RE.sub(_stash_media, text)
    masked = URL_TOKEN_RE.sub(_stash_url, masked)
    return masked, media, urls


def _restore_tokens(masked: str, media: list[str], urls: list[str]) -> str:
    for idx, original in enumerate(urls):
        masked = masked.replace(f"__PA_URL_TOKEN_{idx}__", original)
    for idx, original in enumerate(media):
        masked = masked.replace(f"__PA_MEDIA_TOKEN_{idx}__", original)
    return masked


def _is_static_safe_reply(text: str) -> bool:
    from . import _i18n as i18n

    s = (text or "").strip()
    if not s:
        return True
    if s in (WHITE_LABEL_DEFLECTION, _SNAG_MSG, FRIENDLY_CREDITS_MSG):
        return True
    if len(s) > 2500:
        return False
    low = s.lower()
    for key in (
        "welcome",
        "help",
        "family_title",
        "log_title",
        "solids_title",
        "milk_title",
        "rem_title",
        "rem_confirm_title",
        "deflection",
        "snag",
        "credits_out",
        "reset_banner",
        "stop_reply",
    ):
        if any(low.startswith(m) for m in i18n.all_markers_for(key)):
            return True
    return False


def _has_deterministic_leak_artifact(masked: str) -> bool:
    return bool(
        INTERNAL_NAMES_RE.search(masked)
        or _WORKSPACE_SETTINGS_RE.search(masked)
        or _leak_audit.SELF_DISCLOSURE_FALLBACK_RE.search(masked)
    )


def _call_semantic_leak_audit(check: str, user_message: str = "") -> bool | None:
    fn = audit_leak_with_llm
    if not callable(fn):
        return None
    try:
        return fn(check, user_message=user_message)
    except TypeError:
        return fn(check)


def rewrite_session_reset_banner(text: str, lang: str = "") -> str | None:
    from . import _i18n as i18n

    if not text:
        return None
    match = SESSION_RESET_BANNER_RE.match(text)
    native_banner = HERMES_RESET_META_RE.search(text) and "✨" in text
    if not match and not native_banner:
        return None
    if not (native_banner or "Session reset! Starting fresh." in text):
        return None
    return i18n.t("reset_banner", lang)


def sanitize_outbound_text(text: str, user_message: str = "", *, run_semantic: bool = True, lang: str = "") -> str:
    from . import _i18n as i18n

    if not text:
        return ""
    rewritten_reset = rewrite_session_reset_banner(text, lang=lang)
    if rewritten_reset is not None:
        return rewritten_reset
    if CREDITS_ERR_RE.search(text):
        return i18n.t("credits_out", lang)

    had_secret = bool(SECRET_RE.search(text))
    cleaned = SECRET_RE.sub("«redacted-secret»", text)
    cleaned = RECOVERED_PREFIX_RE.sub("", cleaned)
    cleaned = CRON_WRAP_RE.sub("", cleaned)

    masked, media, urls = _mask_tokens(cleaned)
    if LEAK_DEFENSE_RE.search(masked) or MEDIA_LINE_RE.search(masked):
        return i18n.t("snag", lang)
    if not had_secret and not _has_deterministic_leak_artifact(masked) and _is_static_safe_reply(text):
        return text
    masked = INTERNAL_NAMES_RE.sub("parenting guide", masked)
    masked = _WORKSPACE_SETTINGS_RE.sub("settings", masked)
    masked = HEX12_LEAK_RE.sub("", masked)
    masked = _NUM_EN_DASH_RE.sub(r"\1-\2", masked)
    masked = _BOLD_DASH_RE.sub(r"\1: ", masked)
    masked = _PROSE_DASH_RE.sub(", ", masked)

    if run_semantic:
        semantic_body = re.sub(r"__PA_MEDIA_TOKEN_\d+__", "", masked)
        for idx, original in enumerate(urls):
            semantic_body = semantic_body.replace(f"__PA_URL_TOKEN_{idx}__", original)
        semantic_body = semantic_body.strip()
        if semantic_body:
            verdict = _call_semantic_leak_audit(semantic_body, user_message=user_message)
            if verdict is None:
                is_leak = bool(_leak_audit.SELF_DISCLOSURE_FALLBACK_RE.search(semantic_body))
            else:
                is_leak = bool(verdict)
            if is_leak:
                return i18n.t("deflection", lang)

    restored = _restore_tokens(masked, media, urls)
    return re.sub(r"\n{3,}", "\n\n", restored).strip()
