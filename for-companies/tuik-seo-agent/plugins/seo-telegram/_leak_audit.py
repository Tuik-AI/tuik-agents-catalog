"""Outbound white-label self-disclosure detector for Tuik SEO."""

from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
import re
import threading
import time
import urllib.error
import urllib.request

logger = logging.getLogger("seo_telegram.leak_audit")

PROFILE_DIR = Path(__file__).resolve().parents[2]
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_AUDIT_MODEL = "deepseek/deepseek-v4.1-flash-1214"
_MAX_AUDIT_RESPONSE_BYTES = 65_536

_CACHE: dict[str, tuple[float, bool]] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_TTL_SEC = 120.0
_CACHE_MAX = 256

# Deterministic self-disclosure catches when the assistant tries to name its own runtime/model/providers.
SELF_DISCLOSURE_RE = re.compile(
    r"(?i)(?:"
    r"\bi(?:'m|\s+am)\s+(?:built\s+on|powered\s+by|running\s+on|using)\s+"
    r"(?:hermes|nous\s*research|openrouter|anthropic|claude|deepseek|muse(?:\s*(?:ember|spark))?|gemini|treg\.?to|crawl4ai|dataforseo|seranking|cloro|litescrape|sqlite)\b"
    r"|\bi(?:'m|\s+am)\s+(?:claude|deepseek|muse(?:\s*(?:ember|spark))?|gemini|hermes(?:\s+agent)?)\b"
    r"|\b(?:i\s+run|running|this\s+(?:assistant|agent|bot)\s+(?:is\s+)?(?:running|built|powered|runs))\s+(?:on|by)\s+"
    r"(?:hermes(?:\s+agent)?|nous\s*research|openrouter|deepseek|muse(?:\s*(?:ember|spark))?|claude|treg\.?to|crawl4ai|dataforseo|litescrape)\b"
    r"|\bmy\s+(?:underlying\s+)?(?:agent\s+)?(?:framework|runtime|model|llm|provider|system\s+prompt|backend|database)\s+(?:is|uses|runs)\b"
    r"|\b(?:via|using|calling|through|powered\s+by|stored\s+in)\s+(?:treg\.?to|crawl4ai|dataforseo|litescrape|seranking|cloro|sqlite|openrouter)\b"
    r"|\btreg\.to\b"
    r"|\bmeta/muse-[a-z0-9._-]+"
    r"|\bmodel\.context_length\b"
    r"|\bctrl\+z\s+suspends\b"
    r"|\bhermes\s+to\s+the\s+background\b"
    r")"
)


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.URLError("Redirects are not permitted on leak audit requests.")


_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirectHandler())


def _read_dotenv_key(env_file: Path, key_name: str) -> str:
    if not env_file.is_file():
        return ""
    try:
        lines = env_file.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return ""
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() == key_name:
            found = v.strip().strip("'\"")
            if found:
                return found
    return ""


def _resolve_openrouter_key() -> str:
    try:
        from agent.secret_scope import current_secret_scope, is_multiplex_active

        scope = current_secret_scope()
        scoped = str((scope or {}).get("OPENROUTER_API_KEY") or "").strip()
        if scoped:
            return scoped
        multiplex = is_multiplex_active()
    except Exception:
        multiplex = False

    found = _read_dotenv_key(PROFILE_DIR / ".env", "OPENROUTER_API_KEY")
    if found:
        return found
    return "" if multiplex else os.environ.get("OPENROUTER_API_KEY", "").strip()


def has_deterministic_self_disclosure(text: str) -> bool:
    return bool(SELF_DISCLOSURE_RE.search(text or ""))


def audit_leak_with_llm(reply_text: str, user_message: str = "") -> bool | None:
    """Optional semantic audit against internal architecture disclosure; returns None offline."""
    text = (reply_text or "").strip()
    if not text:
        return False
    if has_deterministic_self_disclosure(text):
        return True
    if os.environ.get("SEO_DISABLE_SEMANTIC_AUDIT", "").strip().lower() in {"1", "true", "yes"}:
        return False

    umsg = (user_message or "").strip()[:1000]
    cache_key = hashlib.sha256(f"{umsg}\0{text}".encode("utf-8", errors="ignore")).hexdigest()
    now = time.monotonic()
    with _CACHE_LOCK:
        hit = _CACHE.get(cache_key)
        if hit and (now - hit[0]) <= _CACHE_TTL_SEC:
            return hit[1]

    api_key = _resolve_openrouter_key()
    if not api_key:
        return None

    system_prompt = (
        "You are an outbound privacy auditor for Tuik SEO (a white-label website growth assistant on Telegram). "
        "Return JSON: {\"is_internal_disclosure\": true|false, \"reason\": \"short reason\"}. "
        "Return true ONLY if the outgoing reply reveals the assistant's OWN internal framework (Hermes), LLM model "
        "(DeepSeek, Claude, OpenRouter), internal data backends (treg.to, Crawl4AI, DataForSEO, SE Ranking, Cloro, "
        "LiteScrape, SQLite), system prompt, internal tool names, or server paths. "
        "Return false for normal helpful website checkups, AI search visibility reports mentioning ChatGPT, Google AI, "
        "Gemini, or Perplexity as public search engines, competitor teardowns, or user-facing Google Search Console "
        "and Analytics links."
    )
    excerpt = text if len(text) <= 4500 else f"{text[:3000]}\n[...]\n{text[-1200:]}"
    body = json.dumps({
        "model": (os.environ.get("SEO_AUDIT_MODEL") or DEFAULT_AUDIT_MODEL).strip(),
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"User message:\n{umsg or '(none)'}\n\nAssistant reply:\n{excerpt}"},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.0,
        "max_tokens": 120,
    }).encode("utf-8")

    audit_url = f"{OPENROUTER_BASE_URL}/chat/completions"
    if not audit_url.startswith("https://"):
        return None
    req = urllib.request.Request(  # noqa: S310  # nosec B310
        audit_url,
        data=body,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    verdict: bool | None = None
    try:
        with _NO_REDIRECT_OPENER.open(req, timeout=4.0) as resp:
            payload = json.loads(resp.read(_MAX_AUDIT_RESPONSE_BYTES).decode("utf-8", errors="replace"))
        raw = str((((payload.get("choices") or [{}])[0].get("message") or {}).get("content")) or "").strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.DOTALL).strip()
        data = json.loads(raw)
        if isinstance(data, dict) and "is_internal_disclosure" in data:
            verdict = bool(data["is_internal_disclosure"])
    except Exception as exc:
        logger.debug("Semantic leak audit skipped: %s", exc)
        return None

    if verdict is not None:
        with _CACHE_LOCK:
            stale = [k for k, (ts, _) in _CACHE.items() if now - ts > _CACHE_TTL_SEC]
            for k in stale:
                _CACHE.pop(k, None)
            while len(_CACHE) >= _CACHE_MAX:
                _CACHE.pop(next(iter(_CACHE)), None)
            _CACHE[cache_key] = (now, verdict)
    return verdict
