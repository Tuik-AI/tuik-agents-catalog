"""Outbound text sanitizing plus URL-to-button rewriting."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from . import _constants  # noqa: F401  (puts the shared competitor-tools package on sys.path)
from . import _i18n
from . import _leak_audit

import comp_button_selector as button_selector
import comp_store as store

audit_leak_with_llm = _leak_audit.audit_leak_with_llm

from ._constants import (
    BARE_URL_RE,
    CREDITS_ERR_RE,
    CRON_WRAP_RE,
    FRIENDLY_CREDITS_MSG,
    HERMES_RESET_META_RE,
    HEX12_LEAK_RE,
    INTERNAL_NAMES_RE,
    LEAK_DEFENSE_RE,
    MD_LINK_RE,
    MEDIA_LINE_RE,
    PROFILE_DIR,
    RECOVERED_PREFIX_RE,
    SECRET_RE,
    SESSION_RESET_BANNER_RE,
    URL_TOKEN_RE,
)

MAX_URL_BUTTONS = 3
WHITE_LABEL_DEFLECTION = (
    "I'm your Competitor Analysis Assistant, built to help you research competitors, "
    "uncover market gaps, and position your brands to win."
)
_SNAG_MSG = (
    "I hit a temporary snag finishing that research request. "
    "Could you try once more? Your saved brands and competitors are completely safe."
)
_WORKSPACE_SETTINGS_RE = re.compile(
    r"(?im)(?:(?<![A-Za-z0-9_])\.env\b|\bconfig\.yaml\b|\b(?:SOUL|SKILL)\.md\b)"
)
_SAFE_MEDIA_ROOTS = tuple(
    (PROFILE_DIR / sub).resolve()
    for sub in ("workspace/charts", "image_cache", "cache/images", "cache/generated/images", "workspace/exports")
)
_SAFE_MEDIA_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".csv", ".pdf"})
_DENIED_MEDIA_NAMES = frozenset({
    ".env", "config.yaml", "config.example.yaml", "auth.json", "state.db",
    "soul.md", "brands_state.json", "pending_removals.json", "jobs.json", "guard-competitor.py",
})
_BOLD_DASH_RE = re.compile(r"(\*\*[^*\n]+\*\*)\s*[—–]\s*")
_NUM_EN_DASH_RE = re.compile(r"(\d)\s*–\s*(\d)")
_PROSE_DASH_RE = re.compile(r"\s*[—–]\s*")


def truncate_label(name: str, limit: int = 16) -> str:
    clean = re.sub(r"\s+", " ", (name or "")).strip()
    if len(clean) <= limit:
        return clean
    if limit <= 1:
        return "…"
    cut = clean[: limit - 1]
    if " " in cut and cut.rfind(" ") >= max(4, limit // 2):
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,.-–—:") + "…"


def _is_safe_media_line(line: str) -> bool:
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
    for root in _SAFE_MEDIA_ROOTS:
        try:
            resolved.relative_to(root)
            return True
        except ValueError:
            continue
    return False


def _mask_tokens(text: str) -> tuple[str, list[str], list[str]]:
    media: list[str] = []
    urls: list[str] = []

    def _stash_media(match: re.Match[str]) -> str:
        full = match.group(0)
        if not _is_safe_media_line(full):
            # Leave unsafe MEDIA: lines unmasked so LEAK_DEFENSE_RE blocks arbitrary file exfiltration.
            return full
        media.append(full)
        return f"__COMP_MEDIA_TOKEN_{len(media) - 1}__"

    def _stash_url(match: re.Match[str]) -> str:
        urls.append(match.group(0))
        return f"__COMP_URL_TOKEN_{len(urls) - 1}__"

    masked = MEDIA_LINE_RE.sub(_stash_media, text)
    masked = URL_TOKEN_RE.sub(_stash_url, masked)
    return masked, media, urls


def _restore_tokens(masked: str, media: list[str], urls: list[str]) -> str:
    for idx, original in enumerate(urls):
        masked = masked.replace(f"__COMP_URL_TOKEN_{idx}__", original)
    for idx, original in enumerate(media):
        masked = masked.replace(f"__COMP_MEDIA_TOKEN_{idx}__", original)
    return masked


def _is_static_safe_reply(text: str) -> bool:
    s = (text or "").strip()
    if not s:
        return True
    if (
        s in (WHITE_LABEL_DEFLECTION, _SNAG_MSG, FRIENDLY_CREDITS_MSG)
        or s in _i18n.all_values("white_label_deflection")
        or s in _i18n.all_values("snag_msg")
    ):
        return True
    return s.startswith((
        "✨ **Started a fresh conversation!",
        "🧭 **How to Use Your Competitor Analysis Assistant",
        "🕵️ **Hey, welcome",
        "🎯 **Welcome to your Competitor Analysis Assistant",
        *_i18n.all_values("reset_header"),
        *_i18n.all_values("help_text"),
        *_i18n.all_values("welcome_new"),
        *_i18n.all_values("welcome_back"),
        *_i18n.all_values("credits_exhausted"),
    ))


def _call_semantic_leak_audit(check: str, user_message: str = "") -> bool | None:
    fn = audit_leak_with_llm
    if not callable(fn):
        return None
    try:
        return fn(check, user_message=user_message)
    except TypeError:
        return fn(check)


def rewrite_session_reset_banner(text: str) -> str | None:
    if not text:
        return None
    match = SESSION_RESET_BANNER_RE.match(text)
    native_banner = HERMES_RESET_META_RE.search(text) and "✨" in text
    if not match and not native_banner:
        return None
    if not (native_banner or "Session reset! Starting fresh." in text):
        return None
    from . import _cards

    overview = store.get_overview()
    return (
        f"{_i18n.t('reset_header')}\n\n"
        f"{_cards.focus_banner(overview)}\n\n"
        f"{_i18n.t('reset_banner_body')}"
    )


def sanitize_outbound_text(text: str, user_message: str = "", *, run_semantic: bool = True) -> str:
    if not text:
        return ""
    if _is_static_safe_reply(text):
        return text
    rewritten_reset = rewrite_session_reset_banner(text)
    if rewritten_reset is not None:
        return rewritten_reset
    if CREDITS_ERR_RE.search(text):
        return _i18n.t("credits_exhausted")

    cleaned = SECRET_RE.sub("«redacted-secret»", text)
    cleaned = RECOVERED_PREFIX_RE.sub("", cleaned)
    cleaned = CRON_WRAP_RE.sub("", cleaned)

    # Mask URLs and verified safe MEDIA lines first so public URLs (e.g. "/etc/pricing") pass cleanly,
    # while unsafe MEDIA paths (e.g. SOUL.md, brands_state.json) stay unmasked and get blocked.
    masked, media, urls = _mask_tokens(cleaned)
    if LEAK_DEFENSE_RE.search(masked) or MEDIA_LINE_RE.search(masked):
        return _i18n.t("snag_msg")
    masked = INTERNAL_NAMES_RE.sub("research assistant", masked)
    masked = _WORKSPACE_SETTINGS_RE.sub("workspace settings", masked)
    masked = HEX12_LEAK_RE.sub("", masked)
    masked = _NUM_EN_DASH_RE.sub(r"\1-\2", masked)
    masked = _BOLD_DASH_RE.sub(r"\1: ", masked)
    masked = _PROSE_DASH_RE.sub(", ", masked)
    if run_semantic:
        semantic_body = re.sub(r"__COMP_MEDIA_TOKEN_\d+__", "", masked)
        for idx, original in enumerate(urls):
            semantic_body = semantic_body.replace(f"__COMP_URL_TOKEN_{idx}__", original)
        semantic_body = semantic_body.strip()
        if semantic_body:
            verdict = _call_semantic_leak_audit(semantic_body, user_message=user_message)
            if verdict is None:
                is_leak = bool(_leak_audit.SELF_DISCLOSURE_FALLBACK_RE.search(semantic_body))
            else:
                is_leak = bool(verdict)
            if is_leak:
                return _i18n.t("white_label_deflection")
    restored = _restore_tokens(masked, media, urls)
    return re.sub(r"\n{3,}", "\n\n", restored).strip()


def extract_urls(text: str) -> list[str]:
    found: list[str] = []
    for _, url in MD_LINK_RE.findall(text or ""):
        candidate = url.rstrip(".,;:!?")
        if candidate not in found:
            found.append(candidate)
    for url in BARE_URL_RE.findall(text or ""):
        candidate = url.rstrip(".,;:!?")
        if candidate not in found:
            found.append(candidate)
    return found


def _add_button(buttons: list[dict[str, str]], url: str, label: str) -> bool:
    """Add a URL button when the 3-button cap allows it; True when the URL is now a button."""
    if any(btn["url"] == url for btn in buttons):
        return True
    if len(buttons) >= MAX_URL_BUTTONS:
        return False
    buttons.append({"text": label, "url": url})
    return True


def _default_label(label: str) -> str:
    return label[:28] if len(label) <= 28 else _i18n.t("btn_open_link")


def rewrite_urls(text: str, decision: Any = None) -> tuple[str, list[dict[str, str]]]:
    """Turn approved URLs from ``decision.url_buttons`` (up to 3) into inline URL buttons.

    Never rewrites inline URLs into ``"the button below"`` unless a matching URL button is
    actually being attached; keeps all other URLs intact in prose.
    """
    urls = extract_urls(text)
    if not urls:
        return text, []
    if decision is None:
        decision = button_selector.heuristic_ui_decision(text, urls, has_active_brand=False, has_competitors=False)

    raw_specs = getattr(decision, "url_buttons", None) or []
    spec_map: dict[str, Any] = {}
    for spec in raw_specs:
        spec_url = str(getattr(spec, "url", "") or "").strip().rstrip(".,;:!?")
        if spec_url and spec_url not in spec_map:
            spec_map[spec_url] = spec
    if not spec_map:
        return text.strip(), []

    buttons: list[dict[str, str]] = []

    def _replace_md(match: re.Match[str]) -> str:
        label, raw_url = match.group(1), match.group(2).rstrip(".,;:!?")
        spec = spec_map.get(raw_url)
        if spec is None:
            return match.group(0)
        btn_label = str(getattr(spec, "label", "") or "").strip() or _default_label(label)
        if not _add_button(buttons, raw_url, btn_label):
            return match.group(0)
        replacement = str(getattr(spec, "inline_replacement", "") or "").strip()
        return replacement or label

    def _replace_bare(match: re.Match[str]) -> str:
        full_match = match.group(1)
        raw_url = full_match.rstrip(".,;:!?")
        trailing = full_match[len(raw_url):]
        spec = spec_map.get(raw_url)
        if spec is None:
            return match.group(0)
        btn_label = str(getattr(spec, "label", "") or "").strip() or _i18n.t("btn_open_link")
        if not _add_button(buttons, raw_url, btn_label):
            return match.group(0)
        replacement = str(getattr(spec, "inline_replacement", "") or "").strip() or _i18n.t("inline_the_button_below")
        return f"{replacement}{trailing}"

    rewritten = MD_LINK_RE.sub(_replace_md, text)
    rewritten = BARE_URL_RE.sub(_replace_bare, rewritten)
    rewritten = re.sub(r"(?i)\bhere\s*:\s*(?:use\s+|via\s+)?the button below\b", "using the button below", rewritten)
    return rewritten.strip(), buttons


def extract_urls_and_rewrite_text(text: str, decision: Any = None) -> tuple[str, list[dict[str, str]]]:
    """Back-compat wrapper: sanitized text in, button-ready text and URL buttons out."""
    return rewrite_urls(text, decision)


_STT_ECHO_RE = re.compile(r'^\s*(?:🎙️|🎙|🎤)\s+["“].+["”]\s*$')


def is_stt_transcript_echo(text: str) -> bool:
    """True for Hermes's inbound STT echo ('🎙️ "..."') so it never consumes turn state."""
    return bool(_STT_ECHO_RE.match(text or ""))
