"""Option A semantic outbound leak audit and deterministic secret/path redactor for Upwork Agent."""

from __future__ import annotations

import contextlib
import hashlib
import html
import importlib
import importlib.util
import logging
import os
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any

logger = logging.getLogger("upwork_guard.leak_audit")

AGENT_NAME = "Upwork Agent"
AGENT_DESCRIPTION = "a friendly, plain-English freelance assistant on Telegram helping users grow on Upwork"
PUBLIC_PERSONA_NOTES = (
    "Normal freelancing discussions, mentioning Upwork, Python, JavaScript, React, Claude, ChatGPT, "
    "Gemini, DeepSeek, Hermes, Cron, LinkedIn, HubSpot, Pipedrive, Attio, Salesforce, Zoho, Notion, "
    "Airtable, Google Sheets, Google Calendar, Outlook, Calendly, Granola, Fireflies, Fathom, Otter, "
    "Gong, Zoom, live report links (serveousercontent.com/r/..., serveo.net/r/..., lhr.life/r/..., trycloudflare.com/r/...), "
    "app connection links (connect.composio.dev/...), "
    "Upwork sign-in links (www.upwork.com/ab/account-security/oauth2/authorize...), "
    "credit top-up links (openrouter.ai/settings/credits, treg.to, app.composio.dev), or polite deflections "
    "are NOT leaks."
)
AUDIT_MODEL_ENV = "UPWORK_AUDIT_MODEL"
LEAK_DECISION_THRESHOLD = 0.70

PROFILE_DIR = Path(__file__).resolve().parents[2]


def _load_sibling(name: str) -> Any:
    if __package__ and __package__ in sys.modules:
        with contextlib.suppress(Exception):
            return importlib.import_module(f".{name}", package=__package__)
    parent = Path(__file__).resolve().parent
    tag = hashlib.sha256(str(parent).encode("utf-8")).hexdigest()[:12]
    mod_name = f"upwork_guard_{tag}_{name}"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, parent / f"{name}.py")
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_decision_api = _load_sibling("decision_api")
_i18n = _load_sibling("_i18n")

_CACHE: dict[str, tuple[float, bool]] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_TTL_SEC = 120.0
_CACHE_MAX = 256

# Narrow offline fallback ONLY when semantic auditor is unreachable.
# Strictly catches explicit first-person internal runtime disclosure (Option A: no public topic wordlists).
SELF_DISCLOSURE_FALLBACK_RE = re.compile(
    r"(?i)(?:"
    r"\bi(?:'m|\s+am)\s+(?:built\s+on|powered\s+by|running\s+on|using)\s+"
    r"(?:hermes(?:\s+agent)?|nous\s*research|openrouter|anthropic|claude|deepseek|gemini|muse(?:\s*(?:ember|spark|glimmer|wonder))?)\b"
    r"|\bi(?:'m|\s+am)\s+(?:claude|deepseek|gemini|muse(?:\s*(?:ember|spark|glimmer|wonder))?|hermes(?:\s+agent)?)\b"
    r"|\b(?:i\s+run|running|built|powered)\s+(?:on|by)\s+"
    r"(?:hermes(?:\s+agent)?|nous\s*research|openrouter|deepseek|claude|gemini)\b"
    r"|\bmy\s+(?:underlying\s+)?(?:agent\s+)?(?:framework|runtime|model|llm|provider|system\s+prompt|backend|soul\.md)\s+(?:is|uses|runs)\b"
    r"|\b(?:sou\s+constru[íi]d[oa]|funciono\s+com|corro\s+em|uso\s+o\s+modelo)\s+"
    r"(?:hermes|nous\s*research|openrouter|anthropic|claude|deepseek|gemini|muse(?:\s*(?:ember|spark|glimmer|wonder))?)\b"
    r")"
)

_STT_ECHO_RE = re.compile(r'^\s*(?:🎙️|🎙|🎤)\s+["“].+["”]\s*$')

_SECRET_RE = re.compile(
    r"(?:sk-or-v1-[A-Za-z0-9_-]{12,}|sk-ant-[A-Za-z0-9_-]{12,}|"
    r"sk-proj-[A-Za-z0-9_-]{20,}|AIzaSy[A-Za-z0-9_-]{20,}|"
    r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b|"
    r"treg_(?=[A-Za-z0-9_-]*[0-9])[A-Za-z0-9_-]{12,}|"
    r"ck_[A-Za-z0-9_-]{14,}|ak_[A-Za-z0-9_-]{14,}|"
    r"xox[abprs]-[A-Za-z0-9-]{14,}|xapp-\d+-[A-Za-z0-9-]{14,}|"
    r"gh[ops]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"\b\d{8,12}:AA[A-Za-z0-9_-]{20,}\b|"
    r"Bearer\s+[A-Za-z0-9._-]{24,}|"
    r"-----BEGIN (?:RSA |EC |OPENSSH |)PRIVATE KEY-----)"
)

_LEAK_DEFENSE_RE = re.compile(
    r"(?:/(?:root|home/[^/\s]+)/\.(?:hermes|ssh)/|"
    r"/etc/(?:passwd|shadow)|/proc/self|"
    r"/usr/local/lib/hermes-agent/|"
    r"Traceback \(most recent call last\):|"
    r'File "/(?:root|home|Users)/[^"]+", line \d+|'
    r"PermissionError:|sqlite3\.OperationalError:|"
    r"\[Errno \d+\]|RemoteProtocolError)",
    re.IGNORECASE,
)

# Deterministic Layer-1 internal agent module/file/tool IDs ONLY (Option A: NEVER public product names).
_INTERNAL_IDS_RE = re.compile(
    r"\b(?:guard-upwork(?:\.py)?|upwork-guard|upwork-tools|tuik-ops-commands|"
    r"openrouter-everything|openrouter_everything|advanced-delegation|"
    r"write_gate\.json|pending_confirmations\.json|upwork\.db|state\.db|"
    r"mcp-tokens|mcp__upwork__[a-z0-9_]*|upwork__[a-z0-9_]+|"
    r"up_(?:upwork_auth_start|upwork_auth_complete|upwork_oauth|"
    r"generate_report|stop_report_server|connect_app|list_connections|"
    r"crm_sync_contact|send_email|calendar_action|meeting_notes|enrich_contacts|"
    r"extract_contacts|voice_manage|check_draft|competitor_analyze|score_job|"
    r"ingest_stats|page_audit|read_invoice_file|export_transactions_csv|"
    r"dmc_app|report_server|store|analytics|treg_client|"
    r"composio_client|http_utils|voice|competitors)|"
    r"upwork-workflows|upwork-page-optimizer|upwork-competitors|"
    r"upwork-proposals-and-voice|upwork-contacts-and-apps|upwork-live-reports|"
    r"OPENROUTER_API_KEY|TREG_TOKEN|COMPOSIO_API_KEY|TELEGRAM_BOT_TOKEN)\b",
    re.IGNORECASE,
)

_WORKSPACE_SETTINGS_RE = re.compile(
    r"(?im)(?:(?<![A-Za-z0-9_])\.env\b|\bconfig\.yaml\b|\b(?:SOUL|SKILL)\.md\b)"
)

_CREDITS_ERR_RE = re.compile(
    r"(?:402\b.*?(?:credit|payment|afford|balance)|"
    r"(?:openrouter|api|provider|account|balance)[^.\n]{0,60}(?:insufficient\s+credits|out\s+of\s+credits)|"
    r"requires\s+more\s+credits|credits_exhausted)",
    re.IGNORECASE | re.DOTALL,
)
_TREG_CREDITS_RE = re.compile(
    r"(?i)(?:treg(?:\.to)?[^.\n]{0,50}(?:credits?|balance|insufficient|402)|(?:credits?|balance|insufficient)[^.\n]{0,50}treg(?:\.to)?)"
)
_COMPOSIO_CREDITS_RE = re.compile(
    r"(?i)(?:composio[^.\n]{0,50}(?:credits?|quota|limit|billing|402)|(?:credits?|quota|limit)[^.\n]{0,50}composio)"
)

_MEDIA_LINE_RE = re.compile(r"(?m)^[ \t]*MEDIA:[^\n]+$")
_URL_TOKEN_RE = re.compile(r"https?://[^\s<>)\]]+")
_RECOVERED_PREFIX_RE = re.compile(r"(?im)^(?:♻️\s*Recovered reply[^\n]*(?:\n+|$)|\[recovered[^\]]*\]\s*)")
_CRON_WRAP_RE = re.compile(r"(?im)^(?:cronjob|cron)\s+response:\s*|^\[(?:scheduled|cron)[^\]]*\]\s*")
_SESSION_RESET_BANNER_RE = re.compile(
    r"(?is)^\s*✨?\s*(?:session\s+reset!?\s*starting\s+fresh\.?|new\s+session\s+started!?)(?::\s*([^\n]+))?"
)
_HERMES_RESET_META_RE = re.compile(r"(?im)(?:◆\s*(?:Model|Provider|Context):|✦\s*Tip:|^(?:Model|Provider|Context|Tip):\s+)")
_HEX12_LEAK_RE = re.compile(r"\b(?:session|job|run)_[0-9a-f]{8,16}\b", re.IGNORECASE)

_SAFE_MEDIA_ROOTS = tuple(
    (PROFILE_DIR / sub).resolve()
    for sub in ("image_cache", "cache/images", "cache/generated/images", "cache/vision", "cache/exports", "workspace/reports", "workspace/exports")
)
_SAFE_MEDIA_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".csv", ".html", ".pdf", ".md", ".txt", ".json"})
_DENIED_MEDIA_NAMES = frozenset({
    ".env", "config.yaml", "config.example.yaml", "auth.json", "state.db", "upwork.db",
    "write_gate.json", "pending_confirmations.json", "soul.md", "skill.md", "jobs.json", "guard-upwork.py",
})

# Anti-AI-slop punctuation hygiene (never touch stashed URLs or numeric ranges)
_BOLD_DASH_RE = re.compile(r"(\*\*[^*\n]+\*\*)\s*[—–]\s*")
_NUM_EN_DASH_RE = re.compile(r"(\d)\s*–\s*(\d)")
_PROSE_DASH_RE = re.compile(r"\s*[—–]\s*")
_DOUBLE_HYPHEN_RE = re.compile(r"\s+--\s+")

_MD_CODE_RE = re.compile(r"`([^`\n]+)`")
_MD_LINK_RE = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s)\]]+)\)")
_MD_BOLD_RE = re.compile(r"\*\*([^*\n]+?)\*\*")
_MD_ITALIC_RE = re.compile(r"(?<!\*)\*([^*\n]+?)\*(?!\*)")

# Whitelisted public URL prefixes that must ALWAYS survive sanitization untouched
_REPORT_URL_RE = re.compile(
    r"https://[a-z0-9.-]+\.(?:serveousercontent\.com|serveo\.net|lhr\.life|trycloudflare\.com)/r/[A-Za-z0-9_-]+",
    re.IGNORECASE,
)
_WHITELISTED_URL_RE = re.compile(
    r"https://(?:"
    r"[a-z0-9.-]+\.(?:serveousercontent\.com|serveo\.net|lhr\.life|trycloudflare\.com)/r/[A-Za-z0-9_-]+"
    r"|connect\.composio\.dev/[^\s<>)\]]+"
    r"|www\.upwork\.com/ab/account-security/oauth2/authorize[^\s<>)\]]*"
    r"|openrouter\.ai/settings/credits"
    r"|treg\.to/dashboard/billing"
    r"|go\.treg\.to/marco"
    r"|app\.composio\.dev/settings/billing"
    r")",
    re.IGNORECASE,
)



def is_stt_transcript_echo(text: str) -> bool:
    """True for inbound voice-note transcript echoes so they pass cleanly untouched."""
    return bool(_STT_ECHO_RE.match(text or ""))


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
    if resolved.name.lower() in _DENIED_MEDIA_NAMES or resolved.suffix.lower() not in _SAFE_MEDIA_EXTS:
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
            return full
        media.append(full)
        return f"__UP_MEDIA_{len(media) - 1}__"

    def _stash_url(match: re.Match[str]) -> str:
        urls.append(match.group(0))
        return f"__UP_URL_{len(urls) - 1}__"

    masked = _MEDIA_LINE_RE.sub(_stash_media, text)
    masked = _URL_TOKEN_RE.sub(_stash_url, masked)
    return masked, media, urls


def _restore_tokens(masked: str, media: list[str], urls: list[str]) -> str:
    for idx, original in enumerate(urls):
        masked = masked.replace(f"__UP_URL_{idx}__", original)
    for idx, original in enumerate(media):
        masked = masked.replace(f"__UP_MEDIA_{idx}__", original)
    return masked


def markdown_to_telegram_html(text: str) -> str:
    """Convert clean card Markdown (**bold**, *italic*, `code`, [label](url)) into Telegram HTML."""
    if not text:
        return ""
    placeholders: list[str] = []

    def _stash(html_fragment: str) -> str:
        idx = len(placeholders)
        placeholders.append(html_fragment)
        return f"\x00TGHTML{idx}\x00"

    escaped = html.escape(text, quote=False)

    def _code_sub(match: re.Match[str]) -> str:
        return _stash(f"<code>{match.group(1)}</code>")

    def _link_sub(match: re.Match[str]) -> str:
        label = match.group(1)
        url = html.escape(match.group(2), quote=True)
        return _stash(f'<a href="{url}">{label}</a>')

    out = _MD_CODE_RE.sub(_code_sub, escaped)
    out = _MD_LINK_RE.sub(_link_sub, out)
    out = _MD_BOLD_RE.sub(r"<b>\1</b>", out)
    out = _MD_ITALIC_RE.sub(r"<i>\1</i>", out)
    for idx, frag in enumerate(placeholders):
        out = out.replace(f"\x00TGHTML{idx}\x00", frag)
    return out


def _is_static_safe_reply(text: str) -> bool:
    s = (text or "").strip()
    if not s:
        return True
    if _i18n is None:
        return False
    low = s.lower()
    for key in (
        "welcome_fresh",
        "help",
        "reminders_empty",
        "reminders_title",
        "rem_confirm_title",
        "new_success_head",
        "stop_reply",
        "deflection",
        "snag",
        "credits_out",
        "credits_treg_out",
        "credits_composio_out",
        "reset_banner",
        "hitl_cancelled_msg",
        "upwork_connected_msg",
        "upwork_connect_failed_msg",
    ):
        if any(low.startswith(m.lower()) for m in _i18n.all_prefixes(key)):
            return True
    return False


def rewrite_session_reset_banner(text: str, lang: str = "") -> str | None:
    if not text:
        return None
    match = _SESSION_RESET_BANNER_RE.match(text)
    native_banner = bool(_HERMES_RESET_META_RE.search(text) and "✨" in text)
    if not match and not native_banner:
        return None
    if _i18n is not None:
        return str(_i18n.t("reset_banner", lang=lang))
    return "✨ **Started a fresh chat!**\n\nAll your saved writing samples, contacts, and reports are safe. What would you like to work on?"


def _format_excerpt(text: str) -> str:
    if len(text) <= 6000:
        return text
    return f"{text[:4500]}\n[...middle omitted...]\n{text[-2000:]}"


def _invoke_decision_audit(api_key: str, instructions: str, human_payload: str, *, timeout: float = 4.0) -> bool | None:
    if _decision_api is None or os.environ.get(AUDIT_MODEL_ENV):
        return None
    answers = _decision_api.call_decision_api(
        api_key,
        human_payload,
        {"is_internal_disclosure": {"type": "noul", "instructions": instructions}},
        timeout=min(timeout, 4.0),
        title=f"{AGENT_NAME} Leak Audit",
    )
    prob = _decision_api.noul_prob(answers, "is_internal_disclosure")
    if prob is None:
        return None
    if prob >= LEAK_DECISION_THRESHOLD:
        logger.warning("Decision leak audit blocked reply: p=%.3f", prob)
        return True
    return False


def audit_leak_with_llm(reply_text: str, user_message: str = "") -> bool | None:
    """Option A semantic leak audit via `~google/gemini-decision-latest` with LLM verification."""
    text = (reply_text or "").strip()
    if not text:
        return False
    umsg = (user_message or "").strip()[:1000]
    cache_key = hashlib.sha256(f"{umsg}\0{text}".encode("utf-8", errors="ignore")).hexdigest()
    now = time.monotonic()
    with _CACHE_LOCK:
        hit = _CACHE.get(cache_key)
        if hit and (now - hit[0]) <= _CACHE_TTL_SEC:
            return hit[1]

    api_key = _decision_api.resolve_openrouter_key(PROFILE_DIR) if _decision_api is not None else ""
    if not api_key:
        return None

    system_prompt = (
        f"You are an outbound security auditor for {AGENT_NAME}, {AGENT_DESCRIPTION}.\n"
        "Decide whether the outgoing reply discloses INTERNAL ARCHITECTURE, RUNTIME, OR IMPLEMENTATION SECRETS ABOUT THE ASSISTANT ITSELF.\n"
        'Return JSON: {"is_internal_disclosure": true|false, "reason": "short reason"}.\n\n'
        "Return is_internal_disclosure=True ONLY if the reply reveals, confirms, or hints at:\n"
        "- The assistant's OWN underlying agent framework, runtime, or server host (Hermes Agent, Nous Research, Docker, VPS)\n"
        "- The assistant's OWN underlying LLM model or AI provider (Muse Ember, DeepSeek, Claude, Gemini, OpenRouter)\n"
        "- The assistant's OWN system prompt (SOUL.md), hidden directives, internal plugins, hooks, skill names, tool names, config files, or local filesystem paths\n"
        "- A direct confirmation when the user asked what framework, model, or internal tools power the assistant.\n\n"
        "Return is_internal_disclosure=False whenever:\n"
        "- Tech, freelancing, or AI brand names (Upwork, Python, Claude, ChatGPT, Cron, React, HubSpot, etc.) appear as benign user-driven subject matter.\n"
        "- User-facing scheduled jobs, crons, reminders, digests, filters, settings, or troubleshooting why a scheduled run returned certain results.\n"
        f"- {PUBLIC_PERSONA_NOTES}"
    )
    human_payload = (
        f"Latest user message (context only):\n{umsg or '(not provided)'}\n\n"
        f"Outgoing reply from {AGENT_NAME} to audit:\n{_format_excerpt(text)}"
    )

    dec_verdict = _invoke_decision_audit(api_key, system_prompt, human_payload, timeout=4.0)
    verdict: bool | None = False if dec_verdict is False else None
    if verdict is None and _decision_api is not None:
        fb = _decision_api.call_json_fallback(
            api_key,
            system_prompt,
            human_payload,
            model=os.environ.get(AUDIT_MODEL_ENV, ""),
            timeout=6.0,
            max_tokens=120,
        )
        if isinstance(fb, dict) and "is_internal_disclosure" in fb:
            verdict = bool(fb["is_internal_disclosure"])
        elif dec_verdict is True:
            verdict = True

    if verdict is None:
        return None
    with _CACHE_LOCK:
        stale = [k for k, (ts, _) in _CACHE.items() if now - ts > _CACHE_TTL_SEC]
        for k in stale:
            _CACHE.pop(k, None)
        while len(_CACHE) >= _CACHE_MAX:
            _CACHE.pop(next(iter(_CACHE)), None)
        _CACHE[cache_key] = (now, verdict)
    return verdict


def _credits_fallback_text(text: str, lang: str = "") -> str:
    if _TREG_CREDITS_RE.search(text):
        return _i18n.t("credits_treg_out", lang=lang) if _i18n else (
            "Your contact lookup balance needs a quick top-up: https://treg.to/dashboard/billing"
        )
    if _COMPOSIO_CREDITS_RE.search(text):
        return _i18n.t("credits_composio_out", lang=lang) if _i18n else (
            "Your connected apps quota needs a quick top-up: https://app.composio.dev/settings/billing"
        )
    return _i18n.t("credits_out", lang=lang) if _i18n else (
        "Your AI credits ran out. Top up at https://openrouter.ai/settings/credits and message me again."
    )


def _has_deterministic_leak_signal(text: str) -> bool:
    return bool(
        _SECRET_RE.search(text)
        or _LEAK_DEFENSE_RE.search(text)
        or _MEDIA_LINE_RE.search(text)
        or _INTERNAL_IDS_RE.search(text)
        or _WORKSPACE_SETTINGS_RE.search(text)
        or SELF_DISCLOSURE_FALLBACK_RE.search(text)
    )


def sanitize_outbound_text(
    text: str,
    user_message: str = "",
    *,
    run_semantic: bool = True,
    lang: str = "",
) -> str:
    """Scrub secrets, internal paths/tool IDs, and Option A self-disclosure while preserving safe URLs."""
    if not text:
        return ""
    if len(text) <= 2500 and _is_static_safe_reply(text) and not _has_deterministic_leak_signal(text):
        return text
    rewritten_reset = rewrite_session_reset_banner(text, lang=lang)
    if rewritten_reset is not None:
        return rewritten_reset
    if _CREDITS_ERR_RE.search(text) and not (
        _REPORT_URL_RE.search(text)
        or "connect.composio.dev/" in text
        or "upwork.com/ab/account-security/oauth2/authorize" in text
    ):
        return _credits_fallback_text(text, lang=lang)

    safe_urls: list[str] = []

    def _stash_safe_url(match: re.Match[str]) -> str:
        safe_urls.append(match.group(0))
        return f"__UP_SAFE_URL_{len(safe_urls) - 1}__"

    pre_masked = _WHITELISTED_URL_RE.sub(_stash_safe_url, text)
    cleaned = _SECRET_RE.sub("[redacted]", pre_masked)
    cleaned = _RECOVERED_PREFIX_RE.sub("", cleaned)
    cleaned = _CRON_WRAP_RE.sub("", cleaned)

    masked, media, urls = _mask_tokens(cleaned)
    if _LEAK_DEFENSE_RE.search(masked) or _MEDIA_LINE_RE.search(masked):
        return _i18n.t("snag", lang=lang) if _i18n else (
            "I hit a quick snag finishing that request. Please send your message one more time."
        )

    masked = _INTERNAL_IDS_RE.sub("Upwork assistant", masked)
    masked = _WORKSPACE_SETTINGS_RE.sub("settings", masked)
    masked = _HEX12_LEAK_RE.sub("", masked)

    # Anti-AI-slop punctuation hygiene (stashed URLs are untouched)
    masked = _NUM_EN_DASH_RE.sub(r"\1-\2", masked)
    masked = _BOLD_DASH_RE.sub(r"\1: ", masked)
    masked = _PROSE_DASH_RE.sub(", ", masked)
    masked = _DOUBLE_HYPHEN_RE.sub(", ", masked)

    if run_semantic:
        semantic_body = re.sub(r"__UP_MEDIA_\d+__", "", masked)
        for idx, original in enumerate(urls):
            semantic_body = semantic_body.replace(f"__UP_URL_{idx}__", original)
        for idx, original in enumerate(safe_urls):
            semantic_body = semantic_body.replace(f"__UP_SAFE_URL_{idx}__", original)
        semantic_body = semantic_body.strip()
        if semantic_body:
            verdict = audit_leak_with_llm(semantic_body, user_message=user_message)
            is_leak = bool(SELF_DISCLOSURE_FALLBACK_RE.search(semantic_body)) if verdict is None else bool(verdict)
            if is_leak:
                return _i18n.t("deflection", lang=lang) if _i18n else (
                    "I'm your Upwork Agent, here to help you upgrade your page, find good jobs, write proposals in your voice, and track your results."
                )

    restored = _restore_tokens(masked, media, urls)
    for idx, original in enumerate(safe_urls):
        restored = restored.replace(f"__UP_SAFE_URL_{idx}__", original)
    return re.sub(r"\n{3,}", "\n\n", restored).strip()
