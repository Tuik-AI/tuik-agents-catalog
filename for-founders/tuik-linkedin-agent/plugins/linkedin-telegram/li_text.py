"""Telegram-safe outbound text: secret scrubbing, blockquotes, and fresh-chat copy."""

from __future__ import annotations

import contextlib
import re
from typing import Any

from li_config import profile_dir  # noqa: F401
import li_i18n
import li_leak_audit as _leak_audit
import store

audit_leak_with_llm = _leak_audit.audit_leak_with_llm


_STT_TRANSCRIPT_ECHO_RE = re.compile(r'^\s*(?:🎙️|🎙|🎤)\s+["“].+["”]\s*$')


def is_stt_transcript_echo(text: str) -> bool:
    """True for Hermes's inbound STT echo ('🎙️ "..."') so it passes through untouched."""
    return bool(_STT_TRANSCRIPT_ECHO_RE.match(text or ""))

WHITE_LABEL_DEFLECTION = (
    "I'm your LinkedIn Agent, here to help you write, refine, and publish LinkedIn content in your voice. "
    "I can't share internal setup details, so let me know what post or idea you'd like to work on next."
)

_SAFE_HERMES_IMAGE_RE = (
    r"/(?:root|home/[A-Za-z0-9._-]+)/\.hermes/"
    r"(?:(?:profiles/[A-Za-z0-9_-]+/)?(?:cache/(?:generated/)?images|image_cache)/[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*\.(?:png|jpe?g|webp|gif)"
    r"|(?:profiles/(?:tuik-)?linkedin-agent/)?workspace/exports/[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*\.csv)(?=[\s\"'\)\]>,;`]|$)"
)
_LEAK_DEFENSE_RE = re.compile(
    rf"(?:Traceback \(most recent call last\)|\[Errno \d+\]|httpx\.\w*Error|"
    rf"RemoteProtocolError|sk-or-v1-[A-Za-z0-9_-]{{12,}}|sk-(?:ant|proj|live|test)-[A-Za-z0-9_-]{{12,}}|"
    rf"sk_[A-Za-z0-9_-]{{20,}}|ak_[A-Za-z0-9_-]{{16,}}|ck_[A-Za-z0-9_-]{{16,}}|"
    rf"ctxt_[A-Za-z0-9_-]{{12,}}|ntn_[A-Za-z0-9_-]{{16,}}|xox[baprs]-[A-Za-z0-9-]{{16,}}|"
    rf"treg_[A-Za-z0-9_-]{{12,}}|AIzaSy[A-Za-z0-9_-]{{20,}}|AKIA[0-9A-Z]{{16}}|gh[pos]_[A-Za-z0-9]{{20,}}|"
    rf"github_pat_[A-Za-z0-9_]{{20,}}|"
    rf"\b\d{{8,12}}:AA[A-Za-z0-9_-]{{20,}}\b|Bearer\s+[A-Za-z0-9._-]{{20,}}|"
    rf"/(?:etc|proc|sys|var/log)/[A-Za-z0-9._/-]+|/(?:root|home/[^/\s]+)/tuik/[A-Za-z0-9._/-]+|"
    rf"(?!{_SAFE_HERMES_IMAGE_RE})/(?:root|home/[^/\s]+)/\.hermes/)",
    re.IGNORECASE,
)
_CREDITS_ERR_RE = re.compile(
    r"(?:402\b.*?(?:credit|payment|afford|balance)|"
    r"(?:openrouter|api|provider|account|balance)[^.\n]{0,60}(?:insufficient\s+credits|out\s+of\s+credits)|"
    r"openrouter\.ai/settings/credits|requires\s+more\s+credits|credits_exhausted)",
    re.IGNORECASE | re.DOTALL,
)
_FRIENDLY_CREDITS_MSG = (
    "⚠️ **Your AI credits ran out**\n\n"
    "Your OpenRouter balance needs a quick top-up before I can keep writing.\n"
    "→ [Top up OpenRouter credits](https://openrouter.ai/settings/credits)\n\n"
    "Your saved writing style, examples, and drafts are all completely safe. Just message me again once topped up!"
)
# Deterministic Layer-1 internal code/module/tool artifacts ONLY — never public brand/product/model names.
_INTERNAL_TECH_RE = re.compile(
    r"\b(?:openrouter-everything|zernio_client|zernio_media\.py|treg_client|guard-linkedin\.py|"
    r"guard_checks\.py|guard_rules\.py|guard_net\.py|li_leak_audit\.py|button_selector\.py|voice_judge\.py|"
    r"linkedin-tools|linkedin-telegram|tuik-ops-commands|"
    r"approval_gate\.json|pending_confirmations\.json|voice-profile\.json|story-bank\.json|"
    r"delegate_task|cronjob_manage|skill_view|linkedin_[a-z]+_[a-z_]+)\b",
    re.IGNORECASE,
)
_CRON_WRAP_RE = re.compile(r"(?im)^(?:cronjob|cron)\s+response:\s*")
_RECOVERED_PREFIX_RE = re.compile(r"^\s*♻️\s*Recovered reply\s*[—–-][^\n]*(?:\n+|$)", re.IGNORECASE)
_RAW_DRAFT_ID_PAREN_RE = re.compile(r"\s*\(\s*(?:draft\s+)?id[:\s#]*dr_[a-z0-9_]+\s*\)", re.IGNORECASE)
_RAW_DRAFT_ID_INLINE_RE = re.compile(r"\bdr_\d{4,6}(?:_[a-f0-9]{4})?\b", re.IGNORECASE)
_SESSION_RESET_BANNER_RE = re.compile(
    r"^\s*✨\s*(?:Session reset! Starting fresh\.|New session started!?)(?::\s*([^\n]+))?",
)
_HERMES_RESET_META_RE = re.compile(r"(?:◆\s*(?:Model|Provider|Context):|✦\s*Tip:)")


def _stash_tokens(text: str, pattern: str, tokens: list[str], prefix: str) -> str:
    def _stash(match: re.Match[str]) -> str:
        tokens.append(match.group(0))
        return f"__HERMES_{prefix}_TOKEN_{len(tokens) - 1}__"

    return re.sub(pattern, _stash, text)


def _restore_tokens(text: str, tokens: list[str], prefix: str) -> str:
    for idx, original in enumerate(tokens):
        text = text.replace(f"__HERMES_{prefix}_TOKEN_{idx}__", original)
    return text


def _all_exact_static_replies() -> frozenset[str]:
    exact = {WHITE_LABEL_DEFLECTION, _FRIENDLY_CREDITS_MSG}
    for key in ("white_label_deflection", "welcome", "help", "credits_exhausted", "snag_temp"):
        for loc in li_i18n.SUPPORTED_LOCALES:
            val = li_i18n.t(key, lang=loc).strip()
            if val:
                exact.add(val)
    return frozenset(exact)


_EXACT_STATIC_REPLIES: frozenset[str] | None = None


def _is_exact_static_safe_reply(text: str) -> bool:
    global _EXACT_STATIC_REPLIES
    s = (text or "").strip()
    if not s:
        return True
    if _EXACT_STATIC_REPLIES is None:
        _EXACT_STATIC_REPLIES = _all_exact_static_replies()
    return s in _EXACT_STATIC_REPLIES


def _is_bounded_builtin_card(text: str) -> bool:
    """Allow skipping semantic LLM audit ONLY for short built-in session/style cards with zero leak signals."""
    s = (text or "").strip()
    if not s or len(s) > 1200:
        return False
    prefixes = (
        "✨ **Fresh chat started",
        "✨ Fresh chat started",
        "🎨 **Your Writing Style",
        *li_i18n.all_prefixes("new_session_prefix"),
        *li_i18n.all_prefixes("style_header_prefix"),
    )
    if not s.startswith(prefixes):
        return False
    return not (
        _INTERNAL_TECH_RE.search(s)
        or _leak_audit.SELF_DISCLOSURE_FALLBACK_RE.search(s)
    )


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
    # Always run deterministic secret/path checks FIRST — never allow any prefix to bypass leak defense.
    if _LEAK_DEFENSE_RE.search(text):
        return li_i18n.t("snag_temp")
    if _is_exact_static_safe_reply(text):
        return text
    if _CREDITS_ERR_RE.search(text):
        return li_i18n.t("credits_exhausted")
    cleaned = _RECOVERED_PREFIX_RE.sub("", text)
    cleaned = _CRON_WRAP_RE.sub("", cleaned)
    cleaned = _RAW_DRAFT_ID_PAREN_RE.sub("", cleaned)
    cleaned = _RAW_DRAFT_ID_INLINE_RE.sub("your draft", cleaned)

    media_tokens: list[str] = []
    url_tokens: list[str] = []
    masked = _stash_tokens(cleaned, r"(?m)^[ \t]*MEDIA:[^\n]+$", media_tokens, "MEDIA")
    masked = _stash_tokens(masked, r"https?://[^\s<>)\]]+", url_tokens, "URL")
    masked = _INTERNAL_TECH_RE.sub("the workspace service", masked)
    masked = re.sub(r"(?im)(?:(?<![A-Za-z0-9_])\.env\b|\bconfig\.yaml\b|\bSOUL\.md\b)", "workspace settings", masked)
    if run_semantic and not _is_bounded_builtin_card(cleaned):
        # Strip stashed MEDIA placeholders before semantic audit so pure MEDIA lines skip the LLM.
        semantic_body = re.sub(r"__HERMES_MEDIA_TOKEN_\d+__", "", masked)
        semantic_body = _restore_tokens(semantic_body, url_tokens, "URL").strip()
        if semantic_body:
            verdict = _call_semantic_leak_audit(semantic_body, user_message=user_message)
            if verdict is None:
                is_leak = bool(_leak_audit.SELF_DISCLOSURE_FALLBACK_RE.search(semantic_body))
            else:
                is_leak = bool(verdict)
            if is_leak:
                return li_i18n.t("white_label_deflection")
    masked = _restore_tokens(masked, url_tokens, "URL")
    return _restore_tokens(masked, media_tokens, "MEDIA")


def normalize_telegram_blockquotes(text: str) -> str:
    if not text:
        return text
    if ">" not in text:
        match = re.match(
            r"^(?P<pre>[^\n].*?\n)\s*\n*---\s*\n+(?P<body>[\s\S]{100,}?)\n+---\s*(?P<post>(?:\n[\s\S]*)?)$",
            text,
        )
        if match:
            body = match.group("body").strip("\n")
            if "\n\n" in body or len(body.splitlines()) >= 3:
                quoted_lines = [f"> {line}" if line.strip() else ">  " for line in body.splitlines()]
                parts = [match.group("pre").rstrip("\n"), "", "\n".join(quoted_lines)]
                post = match.group("post").lstrip("\n")
                if post:
                    parts.extend(["", post])
                return "\n".join(parts)
        return text
    lines = text.splitlines()
    out: list[str] = []
    for idx, line in enumerate(lines):
        if re.match(r"^\s*>\s*$", line):
            prev_q = idx > 0 and bool(re.match(r"^\s*(?:\*\*)?>{1,3}(?:\s|$)", lines[idx - 1]))
            next_q = idx + 1 < len(lines) and bool(re.match(r"^\s*(?:\*\*)?>{1,3}(?:\s|$)", lines[idx + 1]))
            if prev_q or next_q:
                out.append(">  ")
                continue
        out.append(line)
    return "\n".join(out)


_FIRST_COMMENT_LABEL_RE = re.compile(
    r"^\s*(?:[*_`•\-–—]+\s*)*(?:suggested\s+|optional\s+)?first\s+comment\b",
    re.IGNORECASE,
)


def _iter_quote_blocks(text: str) -> list[tuple[str, str]]:
    """Return [(preceding_non_empty_line, block_body), ...] for each contiguous `>` blockquote."""
    blocks: list[tuple[str, str]] = []
    current_lines: list[str] = []
    current_label = ""
    last_non_empty = ""

    def _flush() -> None:
        nonlocal current_lines, current_label
        if current_lines:
            body = "\n".join(current_lines).strip()
            if body:
                blocks.append((current_label, body))
            current_lines = []
            current_label = ""

    for raw_line in (text or "").splitlines():
        stripped = raw_line.strip()
        if stripped.startswith(">"):
            if not current_lines:
                current_label = last_non_empty
            current_lines.append(re.sub(r"^\s*>\s?", "", raw_line).rstrip())
        else:
            _flush()
            if stripped:
                last_non_empty = stripped
    _flush()
    return blocks


def extract_quote_blocks(text: str) -> list[str]:
    """Return each separate contiguous Telegram blockquote without concatenating them."""
    return [body for _, body in _iter_quote_blocks(text)]


def extract_quote_body(text: str) -> str:
    """Extract the primary post blockquote without concatenating separate blockquotes (e.g. first comment)."""
    labeled_blocks = _iter_quote_blocks(text)
    if not labeled_blocks:
        return ""
    if len(labeled_blocks) == 1:
        return labeled_blocks[0][1]
    non_comment = [body for label, body in labeled_blocks if not _FIRST_COMMENT_LABEL_RE.match(label or "")]
    candidates = non_comment or [body for _, body in labeled_blocks]
    if len(candidates) == 1:
        return candidates[0]
    return max(candidates, key=lambda b: len(b.split()))


def build_new_session_text(title: str = "", *, lang: str | None = None) -> str:
    clean_title = " ".join((title or "").split()).strip()
    header = (
        li_i18n.t("new_session_header_titled", lang=lang, title=clean_title)
        if clean_title
        else li_i18n.t("new_session_header", lang=lang)
    )
    examples: list[Any] = []
    drafts: list[Any] = []
    with contextlib.suppress(Exception):
        examples = store.get_voice_state().get("examples") or []
    with contextlib.suppress(Exception):
        drafts = store.list_drafts(limit=25).get("drafts") or []

    if examples:
        ex_word = li_i18n.t("ex_singular" if len(examples) == 1 else "ex_plural", lang=lang)
        if drafts:
            dr_word = li_i18n.t("dr_singular" if len(drafts) == 1 else "dr_plural", lang=lang)
            status_line = li_i18n.t("new_session_ready_both", lang=lang, examples=len(examples), ex_word=ex_word, drafts=len(drafts), dr_word=dr_word)
        else:
            status_line = li_i18n.t("new_session_ready_style", lang=lang, examples=len(examples), ex_word=ex_word)
    else:
        status_line = li_i18n.t("new_session_no_style", lang=lang)

    return f"{header}\n\n{status_line}\n\n{li_i18n.t('new_session_footer', lang=lang)}"


def rewrite_session_reset_banner(text: str) -> str | None:
    if not isinstance(text, str) or "✨" not in text:
        return None
    match = _SESSION_RESET_BANNER_RE.match(text)
    if not match:
        return None
    first_line = text.strip().splitlines()[0].strip()
    if not (
        _HERMES_RESET_META_RE.search(text)
        or first_line in {"✨ Session reset! Starting fresh.", "✨ New session started!"}
    ):
        return None
    return build_new_session_text(title=(match.group(1) or "").strip())


def is_new_session_text(text: str) -> bool:
    stripped = (text or "").lstrip()
    return stripped.startswith((
        "✨ **Fresh chat started",
        "✨ Fresh chat started",
        "✨ **Session reset",
        "✨ Session reset",
        "✨ **New session started",
        "✨ New session started",
        *li_i18n.all_prefixes("new_session_prefix"),
    ))
