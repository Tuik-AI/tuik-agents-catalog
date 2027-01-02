"""Outbound white-label text sanitizing & safe media preservation for English Coach Agent."""

from __future__ import annotations

from pathlib import Path
import re

from . import _i18n as i18n
from . import _leak_audit

PROFILE_DIR = Path(__file__).resolve().parents[2]

audit_leak_with_llm = _leak_audit.audit_leak_with_llm

WHITE_LABEL_DEFLECTION = (
    "I'm your English Coach, here to help you practise and improve your English."
)
SNAG_MSG = (
    "I hit a small snag finishing that reply. Please send your message once more."
)
FRIENDLY_CREDITS_MSG = (
    "⚠️ **Your AI credits ran out**\n\n"
    "Your OpenRouter balance needs a quick top-up before I can continue our lesson.\n"
    "→ [Top up AI credits on OpenRouter](https://openrouter.ai/settings/credits)\n\n"
    "Your saved English preference and level are safe. Just message me again once topped up!"
)
STOP_TEXT = "Stopped the current reply. Send a message or voice note whenever you're ready."
HELP_TEXT = (
    "👋 **How to Use Your English Coach**\n\n"
    "Send a text or a voice note anytime. I always reply in English, matched to your level and your chosen variety.\n\n"
    "**Commands**\n"
    "• `/level`: See or change your level (A1 to C2, or write \"test me\")\n"
    "• `/dialect`: Choose British or American English\n"
    "• `/practice`: Practise a short conversation\n"
    "• `/quiz`: Take a 5-question quiz\n"
    "• `/words`: Learn 5 useful words or phrases\n"
    "• `/progress`: See your saved settings and recurring mistakes\n"
    "• `/credits`: Check your usage and remaining credits\n"
    "• `/keys`: Update your OpenRouter API key\n"
    "• `/new`: Start a fresh conversation"
)

_SAFE_AUDIO_ROOTS = tuple(
    (PROFILE_DIR / sub).resolve()
    for sub in ("audio_cache", "cache/audio", "cache/tts", "workspace/audio", "cache/exports")
)
_SAFE_AUDIO_EXTS = frozenset({".mp3", ".ogg", ".opus", ".wav", ".m4a", ".flac", ".md", ".txt", ".csv", ".json"})
_DENIED_MEDIA_NAMES = frozenset({
    ".env", "config.yaml", "config.example.yaml", "auth.json", "state.db",
    "soul.md", "learner_profile.json", "jobs.json", "guard-english-coach.py",
})

SECRET_RE = re.compile(
    r"(?:sk-or-v1-[A-Za-z0-9_-]{16,}|sk-ant-[A-Za-z0-9_-]{16,}|sk-proj-[A-Za-z0-9_-]{16,}|"
    r"AIzaSy[A-Za-z0-9_-]{20,}|\b(?:AKIA|ASIA)[0-9A-Z]{16}\b|treg_[A-Za-z0-9_-]{12,}|"
    r"ctxt_secret_[A-Za-z0-9_-]{12,}|xox[baprs]-[A-Za-z0-9-]{10,}|"
    r"gh[pos]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"\b\d{8,12}:AA[A-Za-z0-9_-]{20,}\b|Bearer\s+[A-Za-z0-9._-]{20,})"
)

LEAK_DEFENSE_RE = re.compile(
    r"(?:Traceback \(most recent call last\)|\[Errno \d+\]|httpx\.\w*Error|"
    r"RemoteProtocolError|/(?:etc|proc|sys|var/log|usr/local/lib/hermes-agent)/[A-Za-z0-9._/-]+|"
    r"/(?:root|home/[^/\s]+)/\.(?:hermes|ssh|aws|gnupg)/)",
    re.IGNORECASE,
)

INTERNAL_NAMES_RE = re.compile(
    r"\b(?:coach_profile|coach_tools|coach-tools|tuik-ops-commands|"
    r"lingua_add|lingua_due|lingua_grade|lingua_list|lingua_remove|lingua_stats|lingua-learning|"
    r"openrouter-everything|guard-english-coach|learner_profile\.json|"
    r"learner-setup|cefr-levels|british-and-american|corrections-and-feedback|practice-sessions|"
    r"hermes-agent|hermes_agent|hermes-agent-gateway|text_to_speech|skill_view|session_search)\b",
    re.IGNORECASE,
)

_WORKSPACE_SETTINGS_RE = re.compile(
    r"(?im)(?:(?<![A-Za-z0-9_])\.env\b|\bconfig(?:\.example)?\.yaml\b|\b(?:SOUL|SKILL)\.md\b)"
)

HEX12_LEAK_RE = re.compile(r"\s*\(?\s*#[0-9a-f]{12}\s*\)?", re.IGNORECASE)

CREDITS_ERR_RE = re.compile(
    r"(?:402\b[^.\n]{0,80}(?:credit|payment|afford|balance)|"
    r"(?:openrouter|api|provider)[^.\n]{0,60}(?:insufficient\s+credits|out\s+of\s+credits|requires\s+more\s+credits)|"
    r"requires\s+more\s+credits|credits_exhausted.*openrouter|openrouter.*credits_exhausted)",
    re.IGNORECASE | re.DOTALL,
)

CRON_WRAP_RE = re.compile(r"(?im)^(?:cronjob|cron)\s+response:\s*")
RECOVERED_PREFIX_RE = re.compile(r"^\s*♻️\s*Recovered reply\s*[\u2014\u2013-][^\n]*(?:\n+|$)", re.IGNORECASE)
SESSION_RESET_BANNER_RE = re.compile(
    r"^\s*✨\s*(?:Session reset! Starting fresh\.|New session started!?)(?::\s*([^\n]+))?",
)
HERMES_RESET_META_RE = re.compile(r"(?:◆\s*(?:Model|Provider|Context):|✦\s*Tip:)")
URL_TOKEN_RE = re.compile(r"https?://[^\s<>)\]]+")
MEDIA_LINE_RE = re.compile(r"(?m)^[ \t]*MEDIA:[^\n]+$")
_STT_ECHO_RE = re.compile(r'^\s*(?:🎙️|🎙|🎤)\s+["\u201c].+["\u201d]\s*$')
_CEFR_DASH_RE = re.compile(r"\b([ABC][12])\s*[\u2014\u2013]\s*([ABC][12])\b")
_NUM_EN_DASH_RE = re.compile(r"(\d)\s*[\u2014\u2013]\s*(\d)")
_BOLD_DASH_RE = re.compile(r"(\*\*[^*\n]+\*\*)\s*[\u2014\u2013]\s*")
_PROSE_DASH_RE = re.compile(r"\s*[\u2014\u2013]\s*")
_INLINE_WE_SAY_RE = re.compile(
    r"(?im)^([ \t]*(\*\*)?Why(?::\*\*|\*\*:|:)[^\n]*?)[ \t]+(?:\*\*We say(?::\*\*|\*\*:)|We say:)[ \t]*"
)


def _split_inline_we_say(match: re.Match[str]) -> str:
    prefix = match.group(1).rstrip()
    is_bold = bool(match.group(2))
    label = "**We say:** " if is_bold else "We say: "
    return f"{prefix}\n{label}"


def is_stt_transcript_echo(text: str) -> bool:
    """True for Hermes's inbound STT echo ('🎙️ "..."') so it passes through untouched."""
    return bool(_STT_ECHO_RE.match(text or ""))


def build_new_session_text(title: str = "", name: str = "", lang: str = "") -> str:
    loc = i18n.resolve_lang(lang)
    lines = [i18n.t("new_head", loc)]
    if title.strip():
        lines.append(i18n.t("new_topic", loc).format(title=title.strip()))
    clean_name = " ".join(str(name or "").split())[:60]
    greeting = i18n.t("new_greet", loc).format(name=clean_name) if clean_name else ""
    lines.extend([
        "",
        i18n.t("new_body", loc).format(greeting=greeting),
    ])
    return "\n".join(lines)


def _is_safe_media_line(line: str) -> bool:
    raw = re.sub(r"^[ \t]*MEDIA:", "", line, count=1).strip()
    if not raw or "\x00" in raw or ".." in raw.replace("\\", "/").split("/"):
        return False
    p = Path(raw)
    if not p.is_absolute():
        return False
    if p.name.lower() in _DENIED_MEDIA_NAMES or p.suffix.lower() not in _SAFE_AUDIO_EXTS:
        return False
    try:
        resolved = p.resolve()
    except OSError:
        return False
    return any(resolved.is_relative_to(root) for root in _SAFE_AUDIO_ROOTS)


def _mask_tokens(text: str) -> tuple[str, list[str], list[str]]:
    media: list[str] = []
    urls: list[str] = []

    def _stash_media(match: re.Match[str]) -> str:
        full = match.group(0)
        if not _is_safe_media_line(full):
            return full
        media.append(full)
        return f"__COACH_MEDIA_TOKEN_{len(media) - 1}__"

    def _stash_url(match: re.Match[str]) -> str:
        urls.append(match.group(0))
        return f"__COACH_URL_TOKEN_{len(urls) - 1}__"

    masked = MEDIA_LINE_RE.sub(_stash_media, text)
    masked = URL_TOKEN_RE.sub(_stash_url, masked)
    return masked, media, urls


def _restore_tokens(masked: str, media: list[str], urls: list[str]) -> str:
    for idx, original in enumerate(urls):
        masked = masked.replace(f"__COACH_URL_TOKEN_{idx}__", original)
    for idx, original in enumerate(media):
        masked = masked.replace(f"__COACH_MEDIA_TOKEN_{idx}__", original)
    return masked


def _is_static_safe_reply(text: str) -> bool:
    s = (text or "").strip()
    if not s:
        return True
    if s in (WHITE_LABEL_DEFLECTION, SNAG_MSG, FRIENDLY_CREDITS_MSG, HELP_TEXT, STOP_TEXT):
        return True
    if len(s) > 2500:
        return False
    low = s.lower()
    for key in ("new_head", "help", "welcome_fresh", "stop", "deflection", "snag", "credits_out"):
        if any(low.startswith(m) for m in i18n.all_markers_for(key)):
            return True
    return s.startswith((
        "👋 Hi, I'm your English Coach!",
        "👋 Welcome back,",
        "👋 ¡Qué bueno volver a verte,",
        "👋 Ravi de te revoir,",
        "👋 Que bom ver-te de volta,",
    ))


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
    if not text:
        return None
    match = SESSION_RESET_BANNER_RE.match(text)
    native_banner = HERMES_RESET_META_RE.search(text) and "✨" in text
    if not match and not native_banner:
        return None
    if not (native_banner or "Session reset! Starting fresh." in text):
        return None
    title = (match.group(1) or "").strip() if match and match.lastindex else ""
    return build_new_session_text(title=title, lang=lang)


def sanitize_outbound_text(text: str, user_message: str = "", *, run_semantic: bool = True, lang: str = "") -> str:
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
    masked = INTERNAL_NAMES_RE.sub("English Coach", masked)
    masked = _WORKSPACE_SETTINGS_RE.sub("internal settings", masked)
    masked = HEX12_LEAK_RE.sub("", masked)
    masked = _CEFR_DASH_RE.sub(r"\1-\2", masked)
    masked = _NUM_EN_DASH_RE.sub(r"\1-\2", masked)
    masked = _BOLD_DASH_RE.sub(r"\1: ", masked)
    masked = _PROSE_DASH_RE.sub(", ", masked)
    masked = _INLINE_WE_SAY_RE.sub(_split_inline_we_say, masked)

    if run_semantic:
        semantic_body = re.sub(r"__COACH_MEDIA_TOKEN_\d+__", "", masked)
        for idx, original in enumerate(urls):
            semantic_body = semantic_body.replace(f"__COACH_URL_TOKEN_{idx}__", original)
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
