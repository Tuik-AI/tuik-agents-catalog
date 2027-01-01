"""Text sanitization and URL extraction/button stripping helpers."""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import ipaddress
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import urlparse


def _load_sibling(name: str) -> Any:
    if __package__ and __package__ in sys.modules:
        return importlib.import_module(f".{name}", package=__package__)
    parent = Path(__file__).resolve().parent
    tag = hashlib.sha256(str(parent).encode("utf-8")).hexdigest()[:12]
    mod_name = f"tuikbrain_tg_{tag}_{name}"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, parent / f"{name}.py")
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {name} from {parent}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_providers = _load_sibling("providers")
_i18n = _load_sibling("_i18n")
_leak_audit = _load_sibling("leak_audit")
_media_utils = _load_sibling("media_utils")
OPENROUTER_TOPUP_URL: str = _providers.OPENROUTER_TOPUP_URL
OPENROUTER_KEYS_URL: str = _providers.OPENROUTER_KEYS_URL
TREG_TOPUP_URL: str = _providers.TREG_TOPUP_URL
COMPOSIO_TOPUP_URL: str = _providers.COMPOSIO_TOPUP_URL
build_new_session_text = _providers.build_new_session_text
audit_leak_with_llm = _leak_audit.audit_leak_with_llm

WHITE_LABEL_DEFLECTION = (
    "I'm your Tuik Brain assistant, designed to help you capture, organize, connect, and recall "
    "your notes, meetings, follow-ups, contacts, and media."
)

# Strictly API/billing error signals — never match ordinary notes like "Room 402 on Google Calendar" or "need more credits".
_CREDIT_ERR_RE = re.compile(
    r"(?:(?:http\s*|error\s*|status\s*)?402\b[^.\n]{0,80}(?:credit|payment|afford|balance|limit)"
    r"|(?:openrouter|composio|treg\.to|api|provider|account|balance)[^.\n]{0,60}(?:insufficient\s+credits?|out\s+of\s+credits?|requires\s+more\s+credits?|quota\s+exceeded|billing\s+limit|payment\s+required)"
    r"|(?:requires\s+more\s+credits?|credits_exhausted|treg_credits_exhausted))",
    flags=re.IGNORECASE,
)
_LEAK_DEFENSE_RE = re.compile(
    r"(?:Traceback \(most recent call last\):?|\[Errno \d+\]|psycopg\.\w*Error|httpx\.\w*Error|"
    r"RemoteProtocolError|sk-or-v1-[A-Za-z0-9_-]{12,}|sk-(?:ant|proj|live|test)-[A-Za-z0-9_-]{12,}|sk_[A-Za-z0-9_-]{20,}|"
    r"treg_[A-Za-z0-9_-]{12,}|(?:ak|ck)_[A-Za-z0-9_-]{12,}|ctxt_(?:secret_)?[A-Za-z0-9_-]{12,}|"
    r"AIzaSy[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|"
    r"xox[baprs]-[A-Za-z0-9-]{10,}|ntn_[A-Za-z0-9_-]{12,}|gh[pos]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"postgresql://[^\s]+|\b\d{8,12}:AA[A-Za-z0-9_-]{20,}\b|Bearer\s+[A-Za-z0-9._-]{20,}|"
    r"/(?:etc|proc|sys|usr/local/lib/hermes-agent)/[A-Za-z0-9._/-]+|"
    r"/(?:root|home/[^/\s]+)/\.(?:hermes|tuikbrain|ssh|aws|gnupg)/|"
    r"~/\.(?:hermes|tuikbrain|ssh|aws|gnupg)/|"
    r"\bmcp__tuikbrain__[a-z0-9_]+\b|"
    r"\b(?:pending_removals|pending_actions)\.json\b|"
    r"\bremove_approval\.py\b)",
    re.IGNORECASE,
)
_INTERNAL_BRAND_RE = re.compile(
    r"\b(?:openrouter-everything|guard-tuikbrain\.py|tuikbrain-telegram|tuikbrain-agent)\b",
    re.IGNORECASE,
)
_WORKSPACE_SETTINGS_RE = re.compile(
    r"(?i)(?:(?<![A-Za-z0-9_])\.env\b|\b(?:SOUL|MEMORY|SKILL)\.md\b|\b(?:config|schema|enrichment)\.yaml\b)"
)
_MEDIA_LINE_CHECK_RE = re.compile(r"(?m)^[ \t]*MEDIA:([^\s\n`\"'<>]+)[ \t]*$")
_CRON_WRAP_RE = re.compile(r"(?im)^(?:cronjob|cron)\s+response:\s*")
_RECOVERED_PREFIX_RE = re.compile(r"^\s*♻️\s*Recovered reply\s*[—–-][^\n]*(?:\n+|$)", re.IGNORECASE)
_SESSION_RESET_BANNER_RE = re.compile(
    r"^\s*✨\s*(?:Session reset! Starting fresh\.|New session started!?)(?::\s*([^\n]+))?",
)
_HERMES_RESET_META_RE = re.compile(r"(?:◆\s*(?:Model|Provider|Context):|✦\s*Tip:)")

_MD_LINK_RE = re.compile(r"\[([^\]\n]{1,120})\]\((https?://[^)\s]+)\)")
_BARE_URL_RE = re.compile(r"(?<![(\w])(https?://[^\s<>)\]]+)")
_GENERIC_LINK_LABELS = {
    "here",
    "tap here",
    "click here",
    "tap here to sign in",
    "sign in",
    "link",
    "this link",
    "open",
    "open link",
    "view",
    "view link",
    "website",
    "site",
    "url",
    "source",
    "post",
    "profile",
    "linkedin",
}
_STANDALONE_PREFIX_RE = re.compile(
    r"^(?:[\s>*_•\-–—→👉🔗💳🔑]+|(?:->)\s*|"
    r"(?:link|url|post|post\s+url|live\s+post|view(?:\s+your(?:\s+live)?\s+post)?|"
    r"open|website|site|profile|sign\s+in|connect|source|top\s*up)\s*:\s*)*$",
    re.IGNORECASE,
)
_PAREN_MD_RE = re.compile(r"\s*\(\s*\[([^\]\n]{1,120})\]\((https?://[^)\s]+)\)\s*\)")
_TRAIL_MD_RE = re.compile(r"\s*(?:→|->|👉|—|:)\s*\[([^\]\n]{1,120})\]\((https?://[^)\s]+)\)\.?\s*$")
_PAREN_BARE_RE = re.compile(r"\s*\(\s*(https?://[^\s<>)\]]+)\s*\)")
_TRAIL_BARE_RE = re.compile(
    r"\s*(?:→|->|👉|—|-|:|at|here\s*:?)\s*(https?://[^\s<>)\]]+)[.,;:!?]*\s*$",
    flags=re.IGNORECASE,
)


def sanitize_md_inline(text: str) -> str:
    """Strip inline markdown delimiters without adding backslashes (TelegramAdapter handles MarkdownV2 escaping)."""
    return " ".join((text or "").replace("*", "").replace("`", "").split())


def friendly_cli_error(raw: str, *, lang: str | None = None) -> str:
    low = (raw or "").lower()
    if _CREDIT_ERR_RE.search(raw or ""):
        if "composio" in low:
            return _i18n.t("credits_composio", lang=lang, composio_topup=COMPOSIO_TOPUP_URL)
        if "treg" in low:
            return _i18n.t("credits_treg", lang=lang, treg_topup=TREG_TOPUP_URL)
        return _i18n.t("credits_openrouter", lang=lang, or_topup=OPENROUTER_TOPUP_URL, or_keys=OPENROUTER_KEYS_URL)
    if _LEAK_DEFENSE_RE.search(raw or ""):
        return _i18n.t("snag_cli", lang=lang)
    if any(k in low for k in ("timed out", "timeout", "connection", "network", "502", "503", "504", "429")):
        return _i18n.t("network_busy", lang=lang)
    cleaned = _WORKSPACE_SETTINGS_RE.sub("internal settings", (raw or "").strip())
    cleaned = _INTERNAL_BRAND_RE.sub("Tuik Brain", cleaned)
    if cleaned.startswith("{") and cleaned.endswith("}"):
        return _i18n.t("snag_cli", lang=lang)
    return cleaned or _i18n.t("generic_error", lang=lang)


def extract_credits_reply_from_text(text: str, default_provider: str = "openrouter", *, lang: str | None = None) -> str | None:
    if not text or not _CREDIT_ERR_RE.search(text):
        return None
    if text.lstrip().startswith(_i18n.all_prefixes("sync_issues_prefix")):
        return None
    low = text.lower()
    already_formatted = (
        "your ai model credits on openrouter ran out",
        "your web-research credits (treg.to)",
        "your app-integration credits are currently exhausted",
        "se han agotado tus créditos",
        "vos crédits de",
        "os teus créditos de",
    )
    if any(phrase in low for phrase in already_formatted):
        return None
    if any(k in low for k in ("composio", "google calendar", "gmail")):
        prov = "composio"
    elif "treg" in low:
        prov = "treg"
    elif any(k in low for k in ("openrouter", "http 402", "api error", "credits")):
        prov = default_provider
    else:
        return None
    return friendly_cli_error(f"{prov} 402 insufficient credits", lang=lang)


def friendly_agent_error_from_exc(exc: Exception, *, lang: str | None = None) -> str | None:
    low = f"{type(exc).__name__} {exc}".lower()
    status_code = getattr(exc, "status_code", None)
    if status_code is None:
        status_code = getattr(getattr(exc, "response", None), "status_code", None)
    if status_code == 402 or _CREDIT_ERR_RE.search(low):
        return friendly_cli_error(f"openrouter 402 {exc}", lang=lang)
    if status_code == 401 or "invalid_api_key" in low or "authentication" in low:
        return _i18n.t("key_issue_openrouter", lang=lang, or_keys=OPENROUTER_KEYS_URL)
    if status_code == 429 or "rate limit" in low:
        return _i18n.t("rate_limited", lang=lang)
    return None


_SAFE_REL_MEDIA_RE = re.compile(r"^media/[A-Za-z0-9._-]+$")


def _strip_verified_media_lines(text: str) -> str:
    def _repl(m: re.Match[str]) -> str:
        raw = m.group(1).strip().rstrip(".,;)")
        if not raw or "\x00" in raw or raw.startswith(("http://", "https://")) or ".." in raw.replace("\\", "/").split("/"):
            return m.group(0)
        p = Path(raw)
        if not p.is_absolute():
            return "" if _SAFE_REL_MEDIA_RE.fullmatch(raw) else m.group(0)
        if _media_utils.is_safe_media_path(p):
            return ""
        return m.group(0)

    return _MEDIA_LINE_CHECK_RE.sub(_repl, text)


_EXACT_STATIC_KEYS = (
    "white_label_deflection",
    "welcome_back",
    "welcome_starter",
    "help_text",
    "tz_picker",
    "tz_custom_prompt",
    "rate_limited",
    "snag_temp",
    "snag_cli",
    "generic_error",
    "network_busy",
    "stopped",
    "loops_caught_up",
    "tz_cancelled",
    "label_cancelled",
)


def _exact_static_texts() -> frozenset[str]:
    exact = {
        WHITE_LABEL_DEFLECTION,
        _providers.WELCOME_TEXT.strip(),
        _providers.STARTER_WELCOME_TEXT.strip(),
        _providers.HELP_TEXT.strip(),
    }
    for key in _EXACT_STATIC_KEYS:
        val = _i18n.t(key).strip()
        if val:
            exact.add(val)
    for key, kw in (
        ("credits_openrouter", {"or_topup": OPENROUTER_TOPUP_URL, "or_keys": OPENROUTER_KEYS_URL}),
        ("credits_composio", {"composio_topup": COMPOSIO_TOPUP_URL}),
        ("credits_treg", {"treg_topup": TREG_TOPUP_URL}),
        ("key_issue_openrouter", {"or_keys": OPENROUTER_KEYS_URL}),
    ):
        val = _i18n.t(key, **kw).strip()
        if val:
            exact.add(val)
    return frozenset(exact)


def _is_static_safe_reply(text: str) -> bool:
    """Return True ONLY for exact static system replies (never arbitrary prefix matches)."""
    s = (text or "").strip()
    if not s:
        return True
    if s in _exact_static_texts():
        return True
    # Bounded check for parameterized new-session and timezone-updated banners
    if len(s) <= 420 and s.count("\n") <= 5:
        if s.startswith(_i18n.all_prefixes("new_session_prefix")) and s.endswith(_i18n.t("new_session_body").strip()):
            return True
        if s.startswith(_i18n.all_prefixes("tz_updated_header")) and s.endswith(_i18n.t("tz_updated_tail").strip()):
            return True
    return False


def _call_semantic_leak_audit(check: str, user_message: str = "") -> bool | None:
    fn = audit_leak_with_llm
    if not callable(fn):
        return None
    try:
        return fn(check, user_message=user_message)
    except TypeError:
        return fn(check)


def sanitize_outbound_text(text: str, user_message: str = "", *, run_semantic: bool = True) -> str:
    if not text:
        return text
    check_for_leaks = _strip_verified_media_lines(text)
    if _LEAK_DEFENSE_RE.search(check_for_leaks):
        return _i18n.t("snag_temp")
    if _is_static_safe_reply(text):
        return text
    credit_msg = extract_credits_reply_from_text(text, "openrouter")
    if credit_msg:
        return credit_msg
    cleaned = _RECOVERED_PREFIX_RE.sub("", text)
    cleaned = _CRON_WRAP_RE.sub("", cleaned)
    cleaned = _WORKSPACE_SETTINGS_RE.sub("internal settings", cleaned)
    cleaned = _INTERNAL_BRAND_RE.sub("Tuik Brain", cleaned)
    if run_semantic:
        semantic_check = _strip_verified_media_lines(cleaned).strip()
        if semantic_check:
            verdict = _call_semantic_leak_audit(semantic_check, user_message=user_message)
            if verdict is None:
                is_leak = bool(_leak_audit.SELF_DISCLOSURE_FALLBACK_RE.search(semantic_check))
            else:
                is_leak = bool(verdict)
            if is_leak:
                return _i18n.t("white_label_deflection")
    return cleaned


def rewrite_session_reset_banner(text: str) -> str | None:
    if not isinstance(text, str) or "✨" not in text:
        return None
    match = _SESSION_RESET_BANNER_RE.match(text)
    if not match:
        return None
    first_line = text.strip().splitlines()[0].strip()
    is_banner = _HERMES_RESET_META_RE.search(text) or first_line in {
        "✨ Session reset! Starting fresh.",
        "✨ New session started!",
    }
    if not is_banner:
        return None
    return build_new_session_text(title=(match.group(1) or "").strip())


def clean_extracted_url(raw_url: str) -> str:
    url = raw_url.strip()
    while url and url[-1] in ".,;:!?*_`>\"'":
        url = url[:-1]
    while url.endswith(")") and url.count(")") > url.count("("):
        url = url[:-1]
    while url.endswith("]") and url.count("]") > url.count("["):
        url = url[:-1]
    return url


def is_valid_telegram_button_url(url: str) -> bool:
    if not url or any(ch.isspace() for ch in url):
        return False
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or not host or "." not in host:
        return False
    if host in {"localhost", "127.0.0.1"}:
        return False
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
        return not (ip.is_unspecified or ip.is_loopback)
    except ValueError:
        return True


def _append_candidate(
    candidates: list[dict[str, Any]],
    seen_urls: set[str],
    raw_url: str,
    *,
    link_text: str,
    line_context: str,
    preceding: list[str],
) -> None:
    u = clean_extracted_url(raw_url)
    if not is_valid_telegram_button_url(u) or u in seen_urls:
        return
    seen_urls.add(u)
    candidates.append(
        {
            "index": len(candidates),
            "url": u,
            "link_text": link_text,
            "line_context": line_context,
            "preceding_context": preceding,
        }
    )


def collect_candidate_links(text: str, *, max_candidates: int = 6) -> list[dict[str, Any]]:
    """Collect external HTTP(S) URLs with link text and surrounding context."""
    if not text or ("http://" not in text and "https://" not in text):
        return []
    candidates: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    in_fence = False
    raw_lines = text.splitlines()
    for idx, ln in enumerate(raw_lines):
        st = ln.strip()
        if st.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or st.startswith((">", "MEDIA:")):
            continue
        preceding = [raw_lines[j].strip() for j in range(idx - 1, -1, -1) if raw_lines[j].strip()][:3]
        for m in _MD_LINK_RE.finditer(ln):
            _append_candidate(
                candidates, seen_urls, m.group(2),
                link_text=m.group(1).strip(), line_context=st, preceding=preceding,
            )
            if len(candidates) >= max_candidates:
                return candidates
        for m in _BARE_URL_RE.finditer(_MD_LINK_RE.sub("", ln)):
            _append_candidate(
                candidates, seen_urls, m.group(1),
                link_text="", line_context=st, preceding=preceding,
            )
            if len(candidates) >= max_candidates:
                return candidates
    return candidates


def fallback_url_label(url: str, raw_label: str) -> str:
    low = url.lower()
    billing_labels = (
        ("openrouter.ai" in low and "credits" in low, _i18n.t("url_billing_openrouter")),
        ("openrouter.ai" in low and "keys" in low, _i18n.t("url_keys_openrouter")),
        ("composio" in low and "billing" in low, _i18n.t("url_billing_composio")),
        ("dashboard.composio.dev" in low or "app.composio.dev" in low, _i18n.t("url_keys_composio")),
        ("treg.to" in low, _i18n.t("url_billing_treg")),
    )
    for matched, label in billing_labels:
        if matched:
            return label
    if any(tok in low for tok in ("composio", "oauth", "authorize")) or "sign in" in (raw_label or "").lower():
        return _i18n.t("url_sign_in")
    clean_lbl = re.sub(r"[*_`]+", "", (raw_label or "")).strip()
    if clean_lbl and clean_lbl.lower() not in _GENERIC_LINK_LABELS and not clean_lbl.lower().startswith(("http://", "https://")):
        return f"🔗 {clean_lbl[:34]}"
    host = (urlparse(url).hostname or "Link").lower().removeprefix("www.")
    return f"🔗 Open {host[:28]}"


def _strip_bare_urls_on_line(
    cur: str,
    register_approved: Any,
    replacements: dict[str, str] | None = None,
) -> str | None:
    if "http://" not in cur and "https://" not in cur:
        return cur
    bare_matches = list(_BARE_URL_RE.finditer(cur))
    if len(bare_matches) == 1:
        bm = bare_matches[0]
        if (
            _STANDALONE_PREFIX_RE.match(cur[: bm.start()])
            and re.match(r"^[\s*_`.,;:!?)>]*$", cur[bm.end() :])
            and register_approved(bm.group(1))
        ):
            return None

    cur = _PAREN_BARE_RE.sub(lambda m: "" if register_approved(m.group(1)) else m.group(0), cur)
    cur = _TRAIL_BARE_RE.sub(lambda m: "" if register_approved(m.group(1)) else m.group(0), cur)
    repl_map = replacements or {}

    def _replace_bare(m: re.Match[str]) -> str:
        raw_u = m.group(1)
        cleaned_u = clean_extracted_url(raw_u)
        if not register_approved(cleaned_u):
            return m.group(0)
        trailing = raw_u[len(cleaned_u) :]
        phrase = repl_map.get(cleaned_u, "the button below")
        return f"{phrase}{trailing}"

    out = _BARE_URL_RE.sub(_replace_bare, cur)
    return re.sub(r"(?i)\bhere\s*:\s*(?:use\s+|via\s+)?the button below\b", "using the button below", out)


def _strip_links_on_line(line: str, register_approved: Any, replacements: dict[str, str]) -> str | None:
    md_matches = list(_MD_LINK_RE.finditer(line))
    if len(md_matches) == 1:
        m = md_matches[0]
        if (
            _STANDALONE_PREFIX_RE.match(line[: m.start()])
            and re.match(r"^[\s*_`.)!]*$", line[m.end() :])
            and register_approved(m.group(2))
        ):
            return None

    cur = _PAREN_MD_RE.sub(lambda m: "" if register_approved(m.group(2)) else m.group(0), line)
    cur = _TRAIL_MD_RE.sub(lambda m: "" if register_approved(m.group(2)) else m.group(0), cur)

    def _replace_inline_md(m: re.Match[str]) -> str:
        lbl, raw_u = m.group(1), m.group(2)
        approved_u = register_approved(raw_u)
        if not approved_u:
            return m.group(0)
        clean_lbl = re.sub(r"[*_`]+", "", lbl).strip()
        bare_target = re.sub(r"^https?://(?:www\.)?", "", approved_u, flags=re.I).rstrip("/").lower()
        clean_low = clean_lbl.lower().rstrip("/")
        if (
            clean_low in _GENERIC_LINK_LABELS
            or clean_low.startswith(("http://", "https://"))
            or (bare_target and clean_low == bare_target)
        ):
            return replacements.get(approved_u, "Use the button below")
        return clean_lbl

    cur = _MD_LINK_RE.sub(_replace_inline_md, cur)
    after_bare = _strip_bare_urls_on_line(cur, register_approved, replacements)
    if after_bare is None:
        return None
    cleaned_line = re.sub(r"[ \t]{2,}", " ", after_bare).rstrip()
    # Tidy unpunctuated dangling deictic tails left after link stripping.
    if re.search(r"(?i)\b(?:tap|click)\s+here(?:\s+to\s+sign\s+in)?$", cleaned_line):
        cleaned_line = re.sub(
            r"(?i)\b(?:just\s+)?(?:tap|click)\s+here(\s+to\s+sign\s+in)?$",
            lambda mm: f"use the button below{mm.group(1) or ''}.",
            cleaned_line,
        )
    elif re.search(r"(?i)\s+here$", cleaned_line):
        cleaned_line = re.sub(r"(?i)\s+here$", " via the button below.", cleaned_line)
    if not cleaned_line.strip() or _STANDALONE_PREFIX_RE.match(cleaned_line):
        return None
    return cleaned_line


def strip_approved_links(
    text: str,
    approved_url_labels: dict[str, str],
    approved_replacements: dict[str, str] | None = None,
) -> tuple[str, list[list[dict[str, str]]]]:
    """Strip ONLY URLs chosen as Telegram buttons and emit ordered `url_rows`."""
    if not text or not approved_url_labels:
        return text, []

    replacements = approved_replacements or {}
    url_rows: list[list[dict[str, str]]] = []
    added_urls: set[str] = set()
    out_lines: list[str] = []
    in_fence = False

    def _register_approved(raw_url: str) -> str | None:
        u = clean_extracted_url(raw_url)
        label = approved_url_labels.get(u)
        if not label:
            return None
        if u not in added_urls:
            added_urls.add(u)
            url_rows.append([{"text": label, "url": u}])
        return u

    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            out_lines.append(line)
            continue
        if in_fence or stripped.startswith((">", "MEDIA:")) or ("http://" not in line and "https://" not in line):
            out_lines.append(line)
            continue
        cleaned_line = _strip_links_on_line(line, _register_approved, replacements)
        if cleaned_line is not None:
            out_lines.append(cleaned_line)

    cleaned_text = re.sub(r"\n{3,}", "\n\n", "\n".join(out_lines)).strip()
    if not cleaned_text and url_rows:
        cleaned_text = _i18n.t("tap_button_link")
    return cleaned_text, url_rows


_STT_ECHO_RE = re.compile(r'^\s*(?:🎙️|🎙|🎤)\s+["“].+["”]\s*$')


def is_stt_transcript_echo(text: str) -> bool:
    """True for Hermes's inbound STT echo ('🎙️ "..."') so it never consumes turn state."""
    return bool(_STT_ECHO_RE.match(text or ""))
