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
    for sub in ("workspace/charts", "image_cache", "cache/images", "cache/generated/images", "cache/exports", "workspace/exports")
)
_SAFE_MEDIA_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".csv", ".pdf", ".md", ".txt", ".json"})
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


_STATIC_EXACT_KEYS = (
    "white_label_deflection",
    "snag_msg",
    "credits_exhausted",
    "help_text",
    "welcome_new",
    "reset_failure",
    "stopped",
)
_MAX_BOUNDED_STATIC_LEN = 650


def _all_exact_static_values() -> set[str]:
    vals: set[str] = {WHITE_LABEL_DEFLECTION, _SNAG_MSG, FRIENDLY_CREDITS_MSG, _constants.HELP_TEXT}
    for loc in _i18n._available_locales():
        bucket = _i18n._load_locale(loc)
        for key in _STATIC_EXACT_KEYS:
            val = bucket.get(key)
            if isinstance(val, str) and val.strip():
                vals.add(val.strip())
    return vals


def _is_static_safe_reply(text: str) -> bool:
    """True ONLY for exact static templates or short bounded welcome/reset cards (used only to skip LLM audit)."""
    s = (text or "").strip()
    if not s:
        return True
    if s in _all_exact_static_values():
        return True
    if len(s) > _MAX_BOUNDED_STATIC_LEN:
        return False
    bounded_prefixes = (
        "✨ **Started a fresh conversation!",
        "🕵️ **Hey, welcome back",
        "🎯 **Welcome to your Competitor Analysis",
        *_i18n.all_values("reset_header"),
        *_i18n.all_values("welcome_back"),
    )
    return s.startswith(bounded_prefixes)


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


def _run_semantic_leak_check(masked: str, urls: list[str], user_message: str) -> bool:
    semantic_body = re.sub(r"__COMP_MEDIA_TOKEN_\d+__", "", masked)
    for idx, original in enumerate(urls):
        semantic_body = semantic_body.replace(f"__COMP_URL_TOKEN_{idx}__", original)
    semantic_body = semantic_body.strip()
    if not semantic_body:
        return False
    verdict = _call_semantic_leak_audit(semantic_body, user_message=user_message)
    if verdict is None:
        return bool(_leak_audit.SELF_DISCLOSURE_FALLBACK_RE.search(semantic_body))
    return bool(verdict)


def sanitize_outbound_text(text: str, user_message: str = "", *, run_semantic: bool = True) -> str:
    if not text:
        return ""
    rewritten_reset = rewrite_session_reset_banner(text)
    if rewritten_reset is not None:
        return rewritten_reset
    if CREDITS_ERR_RE.search(text):
        return _i18n.t("credits_exhausted")

    # Always run deterministic Layer-1 secret, path, MEDIA, and internal-ID checks BEFORE
    # any static-template shortcut so prompt-injected prefix spoofing can never bypass them.
    had_secret = bool(SECRET_RE.search(text))
    cleaned = SECRET_RE.sub("«redacted-secret»", text)
    cleaned = RECOVERED_PREFIX_RE.sub("", cleaned)
    cleaned = CRON_WRAP_RE.sub("", cleaned)

    # Mask URLs and verified safe MEDIA lines first so public URLs (e.g. "/etc/pricing") pass cleanly,
    # while unsafe MEDIA paths (e.g. SOUL.md, brands_state.json) stay unmasked and get blocked.
    masked, media, urls = _mask_tokens(cleaned)
    if LEAK_DEFENSE_RE.search(masked) or MEDIA_LINE_RE.search(masked):
        return _i18n.t("snag_msg")

    had_internal = bool(INTERNAL_NAMES_RE.search(masked) or _WORKSPACE_SETTINGS_RE.search(masked))
    masked = INTERNAL_NAMES_RE.sub("research assistant", masked)
    masked = _WORKSPACE_SETTINGS_RE.sub("workspace settings", masked)
    masked = HEX12_LEAK_RE.sub("", masked)

    if not had_secret and not had_internal and _is_static_safe_reply(cleaned):
        return cleaned

    masked = _NUM_EN_DASH_RE.sub(r"\1-\2", masked)
    masked = _BOLD_DASH_RE.sub(r"\1: ", masked)
    masked = _PROSE_DASH_RE.sub(", ", masked)
    if run_semantic and _run_semantic_leak_check(masked, urls, user_message):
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
