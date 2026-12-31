"""Secure in-chat API key onboarding & rotation for Tuik agents (Telegram + Slack).

Supports adding and updating an agent's allowed provider keys (never removing,
never writing non-provider/system keys) BEFORE messages ever reach the LLM:
- Interactive `/keys` status card + Telegram inline buttons (max 4) / Slack Modal
- Direct one-line `/keys <provider> <api_key>`
- Natural paste in chat (unambiguous prefix or provider name + token)

Every key is scoped to the explicit per-agent provider allowlist, live-validated
over HTTPS before overwriting any existing key, written atomically with 0600
permissions to `<profile>/.env`, and cache-invalidated in Hermes's profile env
loader so the new key takes effect immediately with zero restart.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import html
import importlib
import importlib.util
import json
import logging
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_DEFAULT_PROFILE_HOME = Path(__file__).resolve().parents[2]


def _load_sibling_module(name: str, *, optional: bool = False) -> Any:
    sibling_path = Path(__file__).with_name(f"{name}.py")
    if optional and not sibling_path.is_file():
        return None
    if __package__:
        with contextlib.suppress(Exception):
            return importlib.import_module(f".{name}", package=__package__)
    tag = hashlib.sha256(str(Path(__file__).resolve().parent).encode("utf-8")).hexdigest()[:12]
    mod_name = f"tuik_ops_{tag}_{name}"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, sibling_path)
    if spec is None or spec.loader is None:
        if optional:
            return None
        raise RuntimeError(f"Could not load sibling module {name}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_i18n = _load_sibling_module("_i18n")
_profile_hooks = _load_sibling_module("_profile_hooks", optional=True)

PENDING_KEY_TTL_S = 300.0
MIN_KEY_LEN = 12
MAX_KEY_LEN = 400
MAX_CARD_BUTTONS = 4


@dataclass(frozen=True)
class KeyProviderSpec:
    key: str
    env_var: str
    label: str
    emoji: str
    url: str
    desc: str
    aliases: tuple[str, ...]


KEY_PROVIDERS: tuple[KeyProviderSpec, ...] = (
    KeyProviderSpec(
        key="openrouter",
        env_var="OPENROUTER_API_KEY",
        label="OpenRouter",
        emoji="🧠",
        url="https://openrouter.ai/settings/keys",
        desc="Chat, voice notes & web lookup",
        aliases=("openrouter", "open-router", "or"),
    ),
    KeyProviderSpec(
        key="composio",
        env_var="COMPOSIO_API_KEY",
        label="Composio",
        emoji="🔗",
        url="https://dashboard.composio.dev/settings/api-keys",
        desc="Gmail, Outlook, Calendar & workspace apps",
        aliases=("composio",),
    ),
    KeyProviderSpec(
        key="zernio",
        env_var="ZERNIO_API_KEY",
        label="Zernio",
        emoji="🚀",
        url="https://zernio.link/marco-rodrigues",
        desc="LinkedIn publishing & outreach",
        aliases=("zernio",),
    ),
    KeyProviderSpec(
        key="context_dev",
        env_var="CONTEXT_DEV_API_KEY",
        label="Context.dev",
        emoji="🔍",
        url="https://link.context.dev/marco-rodrigues",
        desc="G2, Google Maps & Reddit reviews",
        aliases=("context_dev", "context-dev", "context.dev", "contextdev", "context"),
    ),
    KeyProviderSpec(
        key="treg",
        env_var="TREG_TOKEN",
        label="treg.to",
        emoji="⚡",
        url="https://go.treg.to/marco",
        desc="LinkedIn, X & company lookup",
        aliases=("treg", "treg.to", "tregto"),
    ),
)

PROVIDER_BY_KEY: dict[str, KeyProviderSpec] = {p.key: p for p in KEY_PROVIDERS}
PROVIDER_BY_ALIAS: dict[str, KeyProviderSpec] = {
    alias: p for p in KEY_PROVIDERS for alias in (p.key, p.env_var.lower(), *p.aliases)
}

# Explicit per-agent provider allowlist (ordered for display; fail-closed to openrouter-only if unknown).
DEFAULT_PROVIDER_ALLOWLIST: tuple[str, ...] = ("openrouter",)
AGENT_PROVIDER_ALLOWLIST: dict[str, tuple[str, ...]] = {
    "tuikbrain-agent": ("openrouter", "composio", "treg"),
    "tuik-linkedin-agent": ("openrouter", "treg", "zernio"),
    "tuik-competitor-analysis-agent": ("openrouter", "treg", "context_dev"),
    "tuik-lead-sourcing-agent": ("openrouter", "treg", "composio", "zernio"),
    "tuik-recruiter-agent": ("openrouter", "treg", "composio"),
    "tuik-pm-agent": ("openrouter",),
    "tuik-parenting-agent": ("openrouter",),
    "tuik-astrology-agent": ("openrouter",),
    "tuik-english-coach-agent": ("openrouter",),
    "tuik-upwork-agent": ("openrouter", "treg", "composio"),
}

_AGENT_SLUG_ALIASES: dict[str, str] = {
    "tuikbrain-agent": "tuikbrain-agent",
    "tuikbrain": "tuikbrain-agent",
    "second-brain-agent": "tuikbrain-agent",
    "tuik-linkedin-agent": "tuik-linkedin-agent",
    "linkedin-agent": "tuik-linkedin-agent",
    "tuik-competitor-analysis-agent": "tuik-competitor-analysis-agent",
    "competitor-analysis-agent": "tuik-competitor-analysis-agent",
    "competitor-agent": "tuik-competitor-analysis-agent",
    "tuik-lead-sourcing-agent": "tuik-lead-sourcing-agent",
    "lead-sourcing-agent": "tuik-lead-sourcing-agent",
    "tuik-recruiter-agent": "tuik-recruiter-agent",
    "recruiter-agent": "tuik-recruiter-agent",
    "tuik-pm-agent": "tuik-pm-agent",
    "pm-agent": "tuik-pm-agent",
    "tuik-parenting-agent": "tuik-parenting-agent",
    "parenting-agent": "tuik-parenting-agent",
    "tuik-astrology-agent": "tuik-astrology-agent",
    "astrology-agent": "tuik-astrology-agent",
    "celeste": "tuik-astrology-agent",
    "tuik-english-coach-agent": "tuik-english-coach-agent",
    "english-coach-agent": "tuik-english-coach-agent",
    "tuik-upwork-agent": "tuik-upwork-agent",
    "upwork-agent": "tuik-upwork-agent",
    "upwork": "tuik-upwork-agent",
}

_GUARD_FILE_TO_SLUG: dict[str, str] = {
    "guard-tuikbrain.py": "tuikbrain-agent",
    "guard-linkedin.py": "tuik-linkedin-agent",
    "guard-competitor.py": "tuik-competitor-analysis-agent",
    "guard-sourcing.py": "tuik-lead-sourcing-agent",
    "guard-recruiter.py": "tuik-recruiter-agent",
    "guard-pm.py": "tuik-pm-agent",
    "guard-parenting.py": "tuik-parenting-agent",
    "guard-astrology.py": "tuik-astrology-agent",
    "guard-english-coach.py": "tuik-english-coach-agent",
    "guard-upwork.py": "tuik-upwork-agent",
}

_PLUGIN_DIR_TO_SLUG: dict[str, str] = {
    "tuikbrain-telegram": "tuikbrain-agent",
    "linkedin-telegram": "tuik-linkedin-agent",
    "competitor-telegram": "tuik-competitor-analysis-agent",
    "lead-sourcing-guard": "tuik-lead-sourcing-agent",
    "recruiter-guard": "tuik-recruiter-agent",
    "pm-agent-guard": "tuik-pm-agent",
    "parenting-telegram": "tuik-parenting-agent",
    "celeste-telegram": "tuik-astrology-agent",
    "coach-tools": "tuik-english-coach-agent",
    "upwork-guard": "tuik-upwork-agent",
    "upwork-tools": "tuik-upwork-agent",
}

REMOVE_REFUSAL_TEXT = (
    "You can add or update API keys here anytime, but removing keys isn't supported from chat. "
    "To switch accounts, just paste a new key to replace the current one."
)


def get_remove_refusal_text(*, lang: str | None = None, fallback_lang: str | None = None) -> str:
    return _i18n.t("keys_remove_refusal", lang=lang, fallback_lang=fallback_lang)


_REMOVE_WORD_RE = re.compile(
    r"(?i)\b(?:remove|delete|del|rm|clear|unset|erase|wipe|drop|revoke|"
    r"eliminar|borrar|quitar|supprimer|retirer|effacer|remover|apagar)\b"
)
_CANCEL_WORDS = frozenset({
    "cancel", "nevermind", "never mind", "stop", "skip", "abort", "exit",
    "cancelar", "annuler", "parar", "saltar", "ignorer", "salir", "sair",
})
_URL_RE = re.compile(r"https?://[^\s<>)\]]+", re.IGNORECASE)

# Unambiguous provider prefixes that safely identify a pasted key without a slash command.
_PREFIX_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("openrouter", re.compile(r"(?<![A-Za-z0-9_-])(sk-or-v1-[A-Za-z0-9_-]{20,})(?![A-Za-z0-9_-])")),
    ("treg", re.compile(r"(?<![A-Za-z0-9_-])(treg_[A-Za-z0-9_-]{12,})(?![A-Za-z0-9_-])")),
    ("context_dev", re.compile(r"(?<![A-Za-z0-9_-])(ctxt_(?:secret_)?[A-Za-z0-9_-]{12,})(?![A-Za-z0-9_-])")),
    ("composio", re.compile(r"(?<![A-Za-z0-9_-])((?:ak|ck)_[A-Za-z0-9_-]{16,})(?![A-Za-z0-9_-])")),
)

_PROVIDER_NAME_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("openrouter", re.compile(r"(?i)\bopen\s*router\b")),
    ("composio", re.compile(r"(?i)\bcomposio\b")),
    ("zernio", re.compile(r"(?i)\bzernio\b")),
    ("context_dev", re.compile(r"(?i)\bcontext(?:\.dev|dev|_dev|-dev)\b")),
    ("treg", re.compile(r"(?i)\btreg(?:\.to)?\b")),
)

_GENERIC_SECRET_RE = re.compile(
    r"(?<![A-Za-z0-9_./:-])([A-Za-z0-9][A-Za-z0-9_.-]{15,399})(?![A-Za-z0-9_.-])"
)

# Per-(platform, chat_id, user_id) pending key prompt state: (provider_key, expires_monotonic)
_PENDING_KEYS: dict[tuple[str, str, str], tuple[str, float]] = {}


# ── Per-Agent Slug Resolution & Fail-Closed Provider Allowlist ────────────────────────────────


def _normalize_slug_candidate(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9_-]", "", (raw or "").strip().lower())
    return _AGENT_SLUG_ALIASES.get(cleaned, "")


def _slug_from_yaml_metadata(profile_home: Path) -> str:
    """Inspect profile.yaml / config.yaml / config.example.yaml without requiring PyYAML."""
    for fname in ("profile.yaml", "config.yaml", "config.example.yaml"):
        fpath = profile_home / fname
        if not fpath.is_file():
            continue
        try:
            text = fpath.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for rx in (
            r"(?m)^\s*(?:tuik_agent_slug|agent_slug|slug)\s*:\s*['\"]?([A-Za-z0-9_-]+)['\"]?",
            r"(?m)^\s*-\s+['\"]?([A-Za-z0-9_-]+)['\"]?\s*$",
        ):
            for match in re.finditer(rx, text):
                resolved = _normalize_slug_candidate(match.group(1))
                if resolved:
                    return resolved
    return ""


def resolve_agent_slug(profile_home: Path | None) -> str:
    """Resolve canonical agent slug from folder name, metadata files, or guard/plugin signatures.

    Returns empty string when unknown so callers fail closed to openrouter-only.
    """
    if profile_home is None:
        return ""
    resolved = _normalize_slug_candidate(profile_home.name)
    if resolved:
        return resolved

    meta_slug = _slug_from_yaml_metadata(profile_home)
    if meta_slug:
        return meta_slug

    hooks_dir = profile_home / "agent-hooks"
    if hooks_dir.is_dir():
        for guard_name, slug in _GUARD_FILE_TO_SLUG.items():
            if (hooks_dir / guard_name).is_file():
                return slug

    plugins_dir = profile_home / "plugins"
    if plugins_dir.is_dir():
        for plugin_name, slug in _PLUGIN_DIR_TO_SLUG.items():
            if (plugins_dir / plugin_name).is_dir():
                return slug

    return ""


def allowed_provider_keys_for_profile(profile_home: Path | None) -> tuple[str, ...]:
    """Return the exact ordered allowlist of provider keys for `profile_home` (fail-closed)."""
    slug = resolve_agent_slug(profile_home)
    return AGENT_PROVIDER_ALLOWLIST.get(slug, DEFAULT_PROVIDER_ALLOWLIST)


def is_provider_allowed(
    profile_home: Path | None,
    provider_key: str,
    *,
    allowed_providers: Iterable[str] | None = None,
) -> bool:
    if provider_key not in PROVIDER_BY_KEY:
        return False
    allowed = (
        frozenset(allowed_providers)
        if allowed_providers is not None
        else frozenset(allowed_provider_keys_for_profile(profile_home))
    )
    return provider_key in allowed


def _resolve_allowed_set(
    profile_home: Path | None = None,
    allowed_providers: Iterable[str] | None = None,
) -> frozenset[str]:
    if allowed_providers is not None:
        return frozenset(k for k in allowed_providers if k in PROVIDER_BY_KEY)
    target_home = profile_home if profile_home is not None else _DEFAULT_PROFILE_HOME
    return frozenset(allowed_provider_keys_for_profile(target_home))


def visible_providers_for_profile(
    profile_home: Path,
    read_env_fn: Any = None,
) -> tuple[KeyProviderSpec, ...]:
    """Return ONLY the allowlisted providers for this agent profile (fail-closed)."""
    del read_env_fn
    keys = allowed_provider_keys_for_profile(profile_home)
    return tuple(PROVIDER_BY_KEY[k] for k in keys if k in PROVIDER_BY_KEY)


def resolve_provider(raw: str) -> KeyProviderSpec | None:
    cleaned = re.sub(r"[^a-z0-9._-]", "", (raw or "").strip().lower())
    return PROVIDER_BY_ALIAS.get(cleaned)


def mask_key(raw: str) -> str:
    val = (raw or "").strip()
    if len(val) < 6:
        return "••••"
    return f"••••{val[-4:]}"


def normalize_key_value(provider_key: str, raw_value: str) -> str:
    val = (raw_value or "").strip().strip("`\"'<>")
    val = val.rstrip(".,;!?")
    if provider_key == "zernio" and val.startswith("Sk_"):
        val = "sk_" + val[3:]
    return val


def is_valid_key_shape(raw_value: str) -> bool:
    if not raw_value or not (MIN_KEY_LEN <= len(raw_value) <= MAX_KEY_LEN):
        return False
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in raw_value):
        return False
    return not raw_value.lower().startswith(("http://", "https://"))


def _looks_like_secret_token(tok: str) -> bool:
    if not is_valid_key_shape(tok) or len(tok) < 16:
        return False
    if "/" in tok or "@" in tok:
        return False
    has_alpha = any(c.isalpha() for c in tok)
    has_digit_or_sep = any(c.isdigit() or c in "_-" for c in tok)
    return has_alpha and has_digit_or_sep


# ── Pending Key State ─────────────────────────────────────────────────────────────────────────


def _prune_pending() -> None:
    now = time.monotonic()
    stale = [k for k, (_p, exp) in _PENDING_KEYS.items() if now > exp]
    for k in stale:
        _PENDING_KEYS.pop(k, None)


def set_pending_key(platform: str, chat_id: str, user_id: str, provider_key: str) -> None:
    _prune_pending()
    _PENDING_KEYS[(platform, str(chat_id), str(user_id))] = (provider_key, time.monotonic() + PENDING_KEY_TTL_S)


def get_pending_key(platform: str, chat_id: str, user_id: str) -> str | None:
    _prune_pending()
    entry = _PENDING_KEYS.get((platform, str(chat_id), str(user_id)))
    if not entry:
        return None
    prov, exp = entry
    if time.monotonic() > exp:
        _PENDING_KEYS.pop((platform, str(chat_id), str(user_id)), None)
        return None
    return prov


def clear_pending_key(platform: str, chat_id: str, user_id: str) -> None:
    _PENDING_KEYS.pop((platform, str(chat_id), str(user_id)), None)


# ── Parsing Commands & Direct Pastes (Enforcing Per-Agent Allowlist Everywhere) ───────────────


def _match_any_prefix(text: str) -> tuple[str, str] | None:
    stripped = _URL_RE.sub(" ", text or "")
    for prov_key, rx in _PREFIX_RULES:
        m = rx.search(stripped)
        if m:
            return prov_key, m.group(1)
    return None


def detect_unambiguous_prefix(
    text: str,
    *,
    profile_home: Path | None = None,
    allowed_providers: Iterable[str] | None = None,
) -> tuple[str, str] | None:
    """Detect an unambiguous provider key prefix ONLY when that provider is allowed for this agent."""
    allowed = _resolve_allowed_set(profile_home, allowed_providers)
    matched = _match_any_prefix(text)
    if matched is None or matched[0] not in allowed:
        return None
    return matched


def parse_keys_command(
    raw_args: str,
    *,
    profile_home: Path | None = None,
    allowed_providers: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Parse `/keys ...` arguments into a structured intent dict scoped strictly to allowed providers."""
    args = (raw_args or "").strip()
    if not args:
        return {"action": "menu"}

    tokens = args.split()
    first_low = tokens[0].lower()

    # Strictly forbid removing / clearing keys
    if _REMOVE_WORD_RE.fullmatch(first_low) or (len(tokens) >= 2 and _REMOVE_WORD_RE.fullmatch(tokens[1].lower())):
        return {"action": "refuse_remove"}

    allowed = _resolve_allowed_set(profile_home, allowed_providers)

    # Allow `/keys <unambiguous_key>` without naming the provider (only if provider is allowed)
    if len(tokens) == 1:
        any_pref = _match_any_prefix(tokens[0])
        if any_pref is not None:
            prov_key, secret = any_pref
            if prov_key not in allowed:
                return {"action": "disallowed", "provider": prov_key, "raw": PROVIDER_BY_KEY[prov_key].label}
            return {"action": "save", "provider": prov_key, "value": secret}

    spec = resolve_provider(tokens[0])
    if spec is None and len(tokens) >= 2:
        # Try 2-word provider alias like "open router <key>"
        spec = resolve_provider(f"{tokens[0]}{tokens[1]}")
        if spec is not None:
            tokens = [spec.key, *tokens[2:]]
    if spec is None:
        return {"action": "unknown", "raw": tokens[0][:40]}

    if spec.key not in allowed:
        return {"action": "disallowed", "provider": spec.key, "raw": spec.label}

    if len(tokens) == 1:
        return {"action": "prompt", "provider": spec.key}

    raw_val = tokens[1]
    if raw_val.strip("\"'`") == "":
        return {"action": "refuse_remove"}
    return {"action": "save", "provider": spec.key, "value": raw_val}


def _single_secret_candidate(no_urls: str, prov_key: str) -> str | None:
    candidates = [
        tok
        for m in _GENERIC_SECRET_RE.finditer(no_urls)
        if _looks_like_secret_token(tok := normalize_key_value(prov_key, m.group(1)))
    ]
    if len(candidates) == 1:
        return candidates[0]
    if prov_key == "zernio":
        sk_cands = [c for c in candidates if c.startswith("sk_")]
        if len(sk_cands) == 1:
            return sk_cands[0]
    return None


def detect_direct_key_paste(
    text: str,
    *,
    profile_home: Path | None = None,
    allowed_providers: Iterable[str] | None = None,
) -> tuple[str, str] | None:
    """Detect an owner pasting an allowed provider API key directly in chat (no slash command needed)."""
    raw = (text or "").strip()
    if not raw or raw.startswith("/") or len(raw) > 500:
        return None
    allowed = _resolve_allowed_set(profile_home, allowed_providers)
    prefixed = detect_unambiguous_prefix(raw, allowed_providers=allowed)
    if prefixed is not None:
        return prefixed
    if _REMOVE_WORD_RE.search(raw):
        return None

    no_urls = _URL_RE.sub(" ", raw)
    matched_providers = [pk for pk, rx in _PROVIDER_NAME_PATTERNS if pk in allowed and rx.search(no_urls)]
    if len(matched_providers) != 1:
        return None
    prov_key = matched_providers[0]
    cand = _single_secret_candidate(no_urls, prov_key)
    return (prov_key, cand) if cand else None


def parse_pending_key_reply(
    text: str,
    pending_provider: str,
    *,
    profile_home: Path | None = None,
    allowed_providers: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Parse the user's next message while waiting for a specific allowed provider's key."""
    raw = (text or "").strip()
    if not raw:
        return {"action": "pass_through"}
    allowed = _resolve_allowed_set(profile_home, allowed_providers)
    if pending_provider not in allowed:
        return {"action": "pass_through"}

    low = raw.lower().strip(" .!?")
    if low in _CANCEL_WORDS:
        return {"action": "cancel"}
    if _REMOVE_WORD_RE.search(low) and not _GENERIC_SECRET_RE.search(_URL_RE.sub(" ", raw)):
        return {"action": "refuse_remove"}

    # If user pasted an unambiguous key, accept only if that provider is allowed on this agent
    any_pref = _match_any_prefix(raw)
    if any_pref is not None:
        if any_pref[0] not in allowed:
            return {"action": "disallowed", "provider": any_pref[0], "raw": PROVIDER_BY_KEY[any_pref[0]].label}
        return {"action": "save", "provider": any_pref[0], "value": any_pref[1]}

    # Single bare token pasted directly
    parts = raw.split()
    if len(parts) == 1:
        cand = normalize_key_value(pending_provider, parts[0])
        if is_valid_key_shape(cand):
            return {"action": "save", "provider": pending_provider, "value": cand}
        return {"action": "pass_through"}

    # Short sentence containing a pasted token (e.g. "here it is: sk_...")
    if len(raw) <= 500:
        no_urls = _URL_RE.sub(" ", raw)
        cands = [
            tok
            for m in _GENERIC_SECRET_RE.finditer(no_urls)
            if _looks_like_secret_token(tok := normalize_key_value(pending_provider, m.group(1)))
        ]
        if len(cands) == 1:
            return {"action": "save", "provider": pending_provider, "value": cands[0]}
    return {"action": "pass_through"}


# ── Live HTTPS Provider Validation (Zero Paid Spend) ──────────────────────────────────────────


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.URLError("Redirects are not permitted during API key verification.")


_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirectHandler())
_ORIG_URLOPEN = urllib.request.urlopen


def _https_probe(
    url: str,
    *,
    headers: dict[str, str],
    method: str = "GET",
    body: dict[str, Any] | None = None,
    timeout: float = 6.0,
) -> tuple[int | None, str]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        return None, "invalid_url"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)  # noqa: S310  # nosec B310
    try:
        opener_ctx = (
            _NO_REDIRECT_OPENER.open(req, timeout=timeout)  # noqa: S310  # nosec B310
            if urllib.request.urlopen is _ORIG_URLOPEN
            else urllib.request.urlopen(req, timeout=timeout)  # noqa: S310  # nosec B310
        )
        with opener_ctx as resp:
            return int(resp.status), ""
    except urllib.error.HTTPError as exc:
        return int(exc.code), str(exc.reason or "")
    except Exception as exc:
        return None, type(exc).__name__


def _interpret_probe(
    code: int | None,
    *,
    valid_codes: tuple[int, ...],
    rejected_key: str,
    lang: str | None,
    fallback_lang: str | None,
) -> tuple[str, str]:
    if code in valid_codes:
        return "valid", ""
    if code in (401, 403):
        return "invalid", _i18n.t(rejected_key, lang=lang, fallback_lang=fallback_lang)
    return "unverified", ""


def _validate_openrouter_key(val: str, lang: str | None, fallback_lang: str | None) -> tuple[str, str]:
    code, _ = _https_probe(
        "https://openrouter.ai/api/v1/auth/key",
        headers={"Authorization": f"Bearer {val}", "Accept": "application/json"},
    )
    return _interpret_probe(code, valid_codes=(200,), rejected_key="val_or_rejected", lang=lang, fallback_lang=fallback_lang)


def _validate_zernio_key(val: str, lang: str | None, fallback_lang: str | None) -> tuple[str, str]:
    code, _ = _https_probe(
        "https://zernio.com/api/v1/profiles",
        headers={"Authorization": f"Bearer {val}", "Accept": "application/json"},
    )
    return _interpret_probe(code, valid_codes=(200,), rejected_key="val_zernio_rejected", lang=lang, fallback_lang=fallback_lang)


def _probe_composio_mcp(val: str) -> int | None:
    mcp_body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "tuik-key-check", "version": "1.0"},
        },
    }
    code, _ = _https_probe(
        "https://connect.composio.dev/mcp",
        headers={
            "Authorization": f"Bearer {val}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
        method="POST",
        body=mcp_body,
    )
    return code


def _validate_composio_key(val: str, lang: str | None, fallback_lang: str | None) -> tuple[str, str]:
    if val.startswith("ck_"):
        return _interpret_probe(
            _probe_composio_mcp(val),
            valid_codes=(200,),
            rejected_key="val_composio_connect_rejected",
            lang=lang,
            fallback_lang=fallback_lang,
        )
    code_v3, _ = _https_probe(
        "https://backend.composio.dev/api/v3/toolkits?limit=1",
        headers={"x-api-key": val, "Accept": "application/json"},
    )
    if code_v3 == 200:
        return "valid", ""
    if code_v3 in (401, 403):
        return _interpret_probe(
            _probe_composio_mcp(val),
            valid_codes=(200,),
            rejected_key="val_composio_rejected",
            lang=lang,
            fallback_lang=fallback_lang,
        )
    return "unverified", ""


def _validate_treg_key(val: str, lang: str | None, fallback_lang: str | None) -> tuple[str, str]:
    code, _ = _https_probe(
        "https://treg.to/call/__ping_check__",
        headers={"X-Treg-Token": val, "Content-Type": "application/json"},
        method="POST",
        body={},
    )
    return _interpret_probe(
        code,
        valid_codes=(200, 400, 404, 422),
        rejected_key="val_treg_rejected",
        lang=lang,
        fallback_lang=fallback_lang,
    )


def _validate_context_dev_key(val: str, lang: str | None, fallback_lang: str | None) -> tuple[str, str]:
    code, _ = _https_probe(
        "https://api.context.dev/v1/brand/retrieve",
        headers={
            "X-API-Key": val,
            "Authorization": f"Bearer {val}",
            "Content-Type": "application/json",
        },
        method="POST",
        body={},
    )
    return _interpret_probe(
        code,
        valid_codes=(200, 400, 422),
        rejected_key="val_context_rejected",
        lang=lang,
        fallback_lang=fallback_lang,
    )


_PROVIDER_VALIDATORS = {
    "openrouter": _validate_openrouter_key,
    "zernio": _validate_zernio_key,
    "composio": _validate_composio_key,
    "treg": _validate_treg_key,
    "context_dev": _validate_context_dev_key,
}


def validate_provider_key(
    provider_key: str,
    raw_value: str,
    *,
    lang: str | None = None,
    fallback_lang: str | None = None,
) -> tuple[str, str]:
    """Validate a candidate key over HTTPS before saving.

    Returns ``(status, detail)`` where status is:
    - ``"valid"``: provider confirmed the key is active
    - ``"invalid"``: provider explicitly rejected the key (HTTP 401/403) or bad format
    - ``"unverified"``: provider had a transient timeout/5xx (safe to save with notice)
    """
    val = normalize_key_value(provider_key, raw_value)
    if not is_valid_key_shape(val):
        return "invalid", _i18n.t("val_bad_shape", lang=lang, fallback_lang=fallback_lang)
    validator = _PROVIDER_VALIDATORS.get(provider_key)
    if validator is None:
        return "invalid", _i18n.t("val_unsupported", lang=lang, fallback_lang=fallback_lang)
    return validator(val, lang, fallback_lang)


# ── Atomic .env Upsert (Add / Update ONLY: Never Removes) ─────────────────────────────────────


@contextlib.contextmanager
def _env_file_lock(env_path: Path):
    env_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = env_path.with_name(f".{env_path.name}.lock")
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _merge_env_lines(lines: list[str], env_var: str, value: str) -> tuple[list[str], bool]:
    existed = False
    replaced = False
    new_lines: list[str] = []
    new_entry = f"{env_var}={value}"
    for ln in lines:
        stripped = ln.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k, prev_v = stripped.split("=", 1)
            if k.strip() == env_var:
                if prev_v.strip().strip('"').strip("'"):
                    existed = True
                if not replaced:
                    new_lines.append(new_entry)
                    replaced = True
                continue
        new_lines.append(ln)
    if not replaced:
        new_lines.append(new_entry)
    return new_lines, existed


def _upsert_env_file(env_path: Path, env_var: str, value: str) -> bool:
    """Atomically add or update `env_var=value` in `env_path` (0o600). Returns True if key already existed."""
    if not value:
        raise ValueError("Refusing to write an empty key value.")
    with _env_file_lock(env_path):
        lines = env_path.read_text(encoding="utf-8", errors="ignore").splitlines() if env_path.exists() else []
        new_lines, existed = _merge_env_lines(lines, env_var, value)
        payload = "\n".join(new_lines).rstrip("\n") + "\n"
        fd, tmp_name = tempfile.mkstemp(prefix=".env.tmp.", dir=str(env_path.parent))
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
                fh.flush()
                with contextlib.suppress(OSError):
                    os.fsync(fh.fileno())
            os.replace(tmp_name, env_path)
        except Exception:
            with contextlib.suppress(OSError):
                os.unlink(tmp_name)
            raise

    with contextlib.suppress(Exception):
        from hermes_cli.profile_env import invalidate_env_file_cache

        invalidate_env_file_cache(env_path)
    return existed


def save_provider_key(profile_home: Path, provider_key: str, raw_value: str) -> dict[str, Any]:
    """Validate allowlist & shape, then atomically add/update provider key in `<profile>/.env`."""
    if not is_provider_allowed(profile_home, provider_key):
        raise ValueError(f"Provider '{provider_key}' is not enabled for this agent.")
    spec = PROVIDER_BY_KEY.get(provider_key)
    if spec is None:
        raise ValueError(f"Unknown provider: {provider_key}")
    clean_val = normalize_key_value(provider_key, raw_value)
    if not is_valid_key_shape(clean_val):
        raise ValueError("Invalid API key format.")

    primary_env = profile_home / ".env"
    existed = _upsert_env_file(primary_env, spec.env_var, clean_val)

    # Optional profile-specific secondary env sync (present only on agents that need it)
    extra_fn = getattr(_profile_hooks, "extra_env_paths", None) if _profile_hooks is not None else None
    if callable(extra_fn):
        for secondary_env in extra_fn(profile_home):
            if isinstance(secondary_env, Path) and secondary_env.is_file():
                sec_existed = _upsert_env_file(secondary_env, spec.env_var, clean_val)
                existed = existed or sec_existed

    # Update active secret scope in-memory when mutable so live turns see the new key immediately
    with contextlib.suppress(Exception):
        from agent.secret_scope import current_secret_scope, is_multiplex_active

        scope = current_secret_scope()
        if isinstance(scope, dict):
            scope[spec.env_var] = clean_val
        elif not is_multiplex_active():
            os.environ[spec.env_var] = clean_val

    return {
        "provider": spec.key,
        "label": spec.label,
        "env_var": spec.env_var,
        "action": "updated" if existed else "added",
        "masked": mask_key(clean_val),
    }


# ── UI Renderers (Telegram HTML + Slack Block Kit + Slack Modal, Max 4 Buttons) ───────────────


def _bold(s: str, fmt: str) -> str:
    if fmt == "telegram":
        return f"<b>{html.escape(s)}</b>"
    return f"*{s}*" if fmt == "slack" else f"**{s}**"


def _esc(s: str, fmt: str) -> str:
    return html.escape(s) if fmt == "telegram" else s


def render_keys_card(
    profile_home: Path,
    agent_name: str,
    read_env_fn: Any,
    *,
    fmt: str = "telegram",
    lang: str | None = None,
    fallback_lang: str | None = None,
) -> str:
    slug = resolve_agent_slug(profile_home)
    providers = visible_providers_for_profile(profile_home, read_env_fn)
    lines: list[str] = [
        _bold(_i18n.t("keys_card_title", lang=lang, fallback_lang=fallback_lang, agent=agent_name), fmt),
        "",
    ]
    for spec in providers:
        val = read_env_fn(spec.env_var)
        if val:
            status = _i18n.t(
                "keys_status_connected",
                lang=lang,
                fallback_lang=fallback_lang,
                masked=_esc(mask_key(val), fmt),
            )
        else:
            status = _i18n.t("keys_status_not_set", lang=lang, fallback_lang=fallback_lang)
        desc = _i18n.provider_description(slug, spec.key, lang=lang, fallback_lang=fallback_lang)
        lines.append(f"{spec.emoji} {_bold(spec.label, fmt)}: {status}")
        lines.append(f"   {_esc(desc, fmt)}")

    lines.extend([
        "",
        _esc(_i18n.t("keys_card_footer_1", lang=lang, fallback_lang=fallback_lang), fmt),
        _esc(_i18n.t("keys_card_footer_2", lang=lang, fallback_lang=fallback_lang), fmt),
    ])
    return "\n".join(lines)


def build_keys_telegram_markup(
    profile_home: Path,
    read_env_fn: Any,
    cb_prefix: str,
    *,
    lang: str | None = None,
    fallback_lang: str | None = None,
) -> Any:
    """Render Telegram /keys inline keyboard: strictly 1 button per allowed provider (max 4)."""
    try:
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    except Exception:
        return None
    providers = visible_providers_for_profile(profile_home, read_env_fn)[:MAX_CARD_BUTTONS]
    rows: list[list[Any]] = []
    for spec in providers:
        has_key = bool(read_env_fn(spec.env_var))
        verb = _i18n.t(
            "keys_verb_update" if has_key else "keys_verb_add",
            lang=lang,
            fallback_lang=fallback_lang,
        )
        rows.append([
            InlineKeyboardButton(
                f"{spec.emoji} {verb} {spec.label}",
                callback_data=f"{cb_prefix}key:prompt:{spec.key}",
            )
        ])
    return InlineKeyboardMarkup(rows) if rows else None


def build_keys_prompt_telegram_markup(
    provider_key: str,
    cb_prefix: str,
    *,
    lang: str | None = None,
    fallback_lang: str | None = None,
) -> Any:
    """Single-provider update/add screen: Get <Provider> Key + Cancel (max 2 buttons)."""
    try:
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    except Exception:
        return None
    spec = PROVIDER_BY_KEY[provider_key]
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                f"{spec.emoji} {_i18n.t('keys_btn_get_key', lang=lang, fallback_lang=fallback_lang, label=spec.label)}",
                url=spec.url,
            )
        ],
        [
            InlineKeyboardButton(
                _i18n.t("keys_btn_cancel", lang=lang, fallback_lang=fallback_lang),
                callback_data=f"{cb_prefix}key:cancel",
            )
        ],
    ])


def render_prompt_message(
    provider_key: str,
    *,
    has_existing: bool,
    fmt: str = "telegram",
    lang: str | None = None,
    fallback_lang: str | None = None,
) -> str:
    spec = PROVIDER_BY_KEY[provider_key]
    title_key = "keys_prompt_title_update" if has_existing else "keys_prompt_title_add"
    title = _i18n.t(title_key, lang=lang, fallback_lang=fallback_lang, label=spec.label)
    body_1 = _i18n.t(
        "keys_prompt_body_1",
        lang=lang,
        fallback_lang=fallback_lang,
        label_bold=_bold(spec.label, fmt),
    )
    body_2 = _esc(_i18n.t("keys_prompt_body_2", lang=lang, fallback_lang=fallback_lang), fmt)
    return f"{spec.emoji} {_bold(title, fmt)}\n\n{body_1}\n{body_2}"


def render_save_confirmation(
    saved: dict[str, Any],
    *,
    validation_status: str,
    deleted_user_msg: bool,
    fmt: str = "telegram",
    lang: str | None = None,
    fallback_lang: str | None = None,
) -> str:
    label = str(saved["label"])
    raw_action = str(saved["action"])
    action = _i18n.t(
        "keys_verb_updated" if raw_action == "updated" else "keys_verb_added",
        lang=lang,
        fallback_lang=fallback_lang,
    )
    masked = _esc(str(saved["masked"]), fmt)
    label_bold = _bold(label, fmt)
    if validation_status == "valid":
        head = _i18n.t(
            "keys_save_verified",
            lang=lang,
            fallback_lang=fallback_lang,
            label_bold=label_bold,
            action=action,
            masked=masked,
        )
        tail = _esc(_i18n.t("keys_save_active", lang=lang, fallback_lang=fallback_lang), fmt)
    else:
        head = _i18n.t(
            "keys_save_unverified",
            lang=lang,
            fallback_lang=fallback_lang,
            label_bold=label_bold,
            action=action,
            masked=masked,
        )
        tail = _esc(_i18n.t("keys_save_unreachable", lang=lang, fallback_lang=fallback_lang), fmt)
    lines = [head, tail]
    if not deleted_user_msg:
        lines.append(_esc(_i18n.t("keys_delete_tip", lang=lang, fallback_lang=fallback_lang), fmt))
    return "\n".join(lines)


def build_keys_slack_blocks(
    text: str,
    profile_home: Path,
    read_env_fn: Any,
    cb_prefix: str,
    *,
    lang: str | None = None,
    fallback_lang: str | None = None,
) -> list[dict[str, Any]]:
    """Render Slack /keys Block Kit card: strictly 1 button per allowed provider (max 4)."""
    providers = visible_providers_for_profile(profile_home, read_env_fn)[:MAX_CARD_BUTTONS]
    blocks: list[dict[str, Any]] = [
        {"type": "section", "text": {"type": "mrkdwn", "text": text[:2900]}},
    ]
    action_elems: list[dict[str, Any]] = []
    for spec in providers:
        has_key = bool(read_env_fn(spec.env_var))
        verb = _i18n.t(
            "keys_verb_update" if has_key else "keys_verb_add",
            lang=lang,
            fallback_lang=fallback_lang,
        )
        btn: dict[str, Any] = {
            "type": "button",
            "text": {"type": "plain_text", "text": f"{spec.emoji} {verb} {spec.label}"[:75], "emoji": True},
            "action_id": f"{cb_prefix}key:modal:{spec.key}",
            "value": spec.key,
        }
        if not has_key:
            btn["style"] = "primary"
        action_elems.append(btn)
    if action_elems:
        blocks.append({"type": "actions", "elements": action_elems[:MAX_CARD_BUTTONS]})
    return blocks


def build_slack_key_modal(
    provider_key: str,
    *,
    has_existing: bool,
    channel_id: str,
    thread_ts: str | None,
    cb_prefix: str,
    lang: str | None = None,
    fallback_lang: str | None = None,
) -> dict[str, Any]:
    spec = PROVIDER_BY_KEY[provider_key]
    title_key = "keys_modal_title_update" if has_existing else "keys_modal_title_add"
    meta = json.dumps({
        "provider": spec.key,
        "channel_id": channel_id,
        "thread_ts": thread_ts or "",
    })
    return {
        "type": "modal",
        "callback_id": f"{cb_prefix}key_modal",
        "private_metadata": meta[:2900],
        "title": {
            "type": "plain_text",
            "text": _i18n.t(title_key, lang=lang, fallback_lang=fallback_lang, label=spec.label)[:24],
        },
        "submit": {
            "type": "plain_text",
            "text": _i18n.t("keys_modal_submit", lang=lang, fallback_lang=fallback_lang)[:24],
        },
        "close": {
            "type": "plain_text",
            "text": _i18n.t("keys_modal_close", lang=lang, fallback_lang=fallback_lang)[:24],
        },
        "blocks": [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": _i18n.t(
                        "keys_modal_body",
                        lang=lang,
                        fallback_lang=fallback_lang,
                        label=spec.label,
                        url=spec.url,
                    ),
                },
            },
            {
                "type": "input",
                "block_id": "tuik_key_input_blk",
                "label": {
                    "type": "plain_text",
                    "text": _i18n.t("keys_modal_label", lang=lang, fallback_lang=fallback_lang, label=spec.label)[:48],
                },
                "element": {
                    "type": "plain_text_input",
                    "action_id": "api_key_value",
                    "placeholder": {
                        "type": "plain_text",
                        "text": _i18n.t("keys_modal_ph", lang=lang, fallback_lang=fallback_lang)[:100],
                    },
                },
            },
        ],
    }
