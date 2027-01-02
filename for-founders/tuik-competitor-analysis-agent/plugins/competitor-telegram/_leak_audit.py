"""Always-on context-aware semantic outbound leak auditor for Competitor Analysis Assistant."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
import os
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any
import urllib.error
import urllib.request

from pydantic import BaseModel, Field

logger = logging.getLogger("competitor_telegram.leak_audit")

PROFILE_DIR = Path(__file__).resolve().parents[2]
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_AUDIT_MODEL = "deepseek/deepseek-v4.1-flash-1214"
LEAK_DECISION_THRESHOLD = 0.70
_MAX_AUDIT_RESPONSE_BYTES = 65_536


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.URLError("Redirects are not permitted on leak audit requests.")


_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirectHandler())
_ORIG_URLOPEN = urllib.request.urlopen


def _load_decision_api() -> Any:
    """Load the single canonical OpenRouter Decisions API client from competitor-tools."""
    tools_dir = PROFILE_DIR / "plugins" / "competitor-tools"
    target = tools_dir / "decision_api.py"
    if not target.is_file():
        return None
    tag = hashlib.sha256(str(tools_dir).encode("utf-8")).hexdigest()[:12]
    mod_name = f"competitor_tools_{tag}_decision_api"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, target)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_decision_api = _load_decision_api()

_CACHE: dict[str, tuple[float, bool]] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_TTL_SEC = 120.0
_CACHE_MAX = 256

# Narrow fallback ONLY when the semantic LLM auditor is unreachable/offline (never matches bare brand words).
SELF_DISCLOSURE_FALLBACK_RE = re.compile(
    r"(?i)(?:"
    r"\bi(?:'m|\s+am)\s+(?:built\s+on|powered\s+by|running\s+on|using)\s+(?:hermes|nous\s*research|openrouter|anthropic|claude|deepseek|gemini|muse(?:\s*(?:ember|spark|glimmer|wonder))?)\b"
    r"|\bi(?:'m|\s+am)\s+(?:claude|deepseek|gemini|muse(?:\s*(?:ember|spark|glimmer|wonder))?|hermes(?:\s+agent)?)\b"
    r"|\b(?:i\s+run|i(?:'m|\s+am)\s+(?:running|built|powered)|this\s+(?:assistant|agent|bot)\s+(?:is\s+)?(?:running|built|powered|runs))\s+(?:on|by)\s+(?:hermes(?:\s+agent)?|nous\s*research|openrouter|deepseek|claude|gemini)\b"
    r"|\bmy\s+(?:underlying\s+)?(?:agent\s+)?(?:framework|runtime|model|llm|provider|system\s+prompt|backend)\s+(?:is|uses|runs)\b"
    r"|\bre-?authenticate\s+(?:oauth|mcp)\b"
    r")"
)


class LeakAuditDecision(BaseModel):
    is_internal_disclosure: bool = Field(
        description="True ONLY if the outgoing reply reveals or confirms the assistant's own internal architecture, framework, model, prompt, or tools."
    )
    reason: str = Field(default="")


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


def _format_excerpt(text: str) -> str:
    if len(text) <= 6000:
        return text
    return f"{text[:4500]}\n[...middle omitted...]\n{text[-2000:]}"


def _invoke_decision_audit(api_key: str, instructions: str, human_payload: str, *, timeout: float = 4.0) -> bool | None:
    if _decision_api is None or os.environ.get("COMPETITOR_AUDIT_MODEL"):
        return None
    answers = _decision_api.call_decision_api(
        api_key,
        human_payload,
        {"is_internal_disclosure": {"type": "noul", "instructions": instructions}},
        timeout=min(timeout, 4.0),
        title="Competitor Agent Leak Audit",
    )
    prob = _decision_api.noul_prob(answers, "is_internal_disclosure")
    if prob is None:
        return None
    if prob >= LEAK_DECISION_THRESHOLD:
        logger.warning("Decision leak audit blocked reply: p=%.3f", prob)
        return True
    return False


def _invoke_llm_http_audit(
    api_key: str, model_name: str, messages: list[Any], *, timeout: float
) -> bool | None:
    body = json.dumps({
        "model": model_name,
        "messages": messages,
        "response_format": {"type": "json_object"},
        "temperature": 0.0,
        "max_tokens": 140,
    }).encode("utf-8")
    url = f"{OPENROUTER_BASE_URL}/chat/completions"
    if not url.startswith("https://"):
        return None
    req = urllib.request.Request(  # noqa: S310  # nosec B310
        url,
        data=body,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        opener_ctx = (
            _NO_REDIRECT_OPENER.open(req, timeout=timeout)  # noqa: S310  # nosec B310
            if urllib.request.urlopen is _ORIG_URLOPEN
            else urllib.request.urlopen(req, timeout=timeout)  # noqa: S310  # nosec B310
        )
        with opener_ctx as resp:
            payload = json.loads(resp.read(_MAX_AUDIT_RESPONSE_BYTES).decode("utf-8", errors="replace"))
        raw = str((((payload.get("choices") or [{}])[0].get("message") or {}).get("content")) or "").strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.DOTALL).strip()
        data = json.loads(raw)
        if isinstance(data, dict) and "is_internal_disclosure" in data:
            if data["is_internal_disclosure"]:
                logger.warning("Semantic leak audit blocked reply: reason=%s", data.get("reason", ""))
            return bool(data["is_internal_disclosure"])
    except Exception as exc:
        logger.debug("HTTP leak audit fallback failed: %s", exc)
    return None


def _invoke_openai_audit(
    api_key: str, model_name: str, messages: list[Any], *, timeout: float
) -> bool | None:
    try:
        from openai import OpenAI

        client = OpenAI(api_key=api_key, base_url=OPENROUTER_BASE_URL, timeout=timeout, max_retries=1)
        completion = client.beta.chat.completions.parse(
            model=model_name,
            messages=messages,
            temperature=0.0,
            response_format=LeakAuditDecision,
        )
        msg = completion.choices[0].message if completion.choices else None
        parsed = getattr(msg, "parsed", None) if msg is not None else None
        if isinstance(parsed, LeakAuditDecision):
            if parsed.is_internal_disclosure:
                logger.warning("Semantic leak audit blocked reply: reason=%s", parsed.reason)
            return bool(parsed.is_internal_disclosure)
        raw = getattr(msg, "content", None) if msg is not None else None
        if isinstance(raw, str) and raw.strip():
            dec = LeakAuditDecision.model_validate_json(raw)
            if dec.is_internal_disclosure:
                logger.warning("Semantic leak audit blocked reply: reason=%s", dec.reason)
            return bool(dec.is_internal_disclosure)
    except Exception as exc:
        logger.debug("OpenAI leak audit failed, trying HTTP fallback: %s", exc)
    return None


def _invoke_audit(api_key: str, system_prompt: str, human_payload: str, *, timeout: float = 6.0) -> bool | None:
    dec_verdict = _invoke_decision_audit(api_key, system_prompt, human_payload, timeout=timeout)
    if dec_verdict is False:
        return False
    model_name = (os.environ.get("COMPETITOR_AUDIT_MODEL") or DEFAULT_AUDIT_MODEL).strip()
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": human_payload},
    ]
    llm_verdict = _invoke_openai_audit(api_key, model_name, messages, timeout=timeout)
    if llm_verdict is None:
        llm_verdict = _invoke_llm_http_audit(api_key, model_name, messages, timeout=timeout)
    if llm_verdict is not None:
        return llm_verdict
    return True if dec_verdict is True else None


def audit_leak_with_llm(reply_text: str, user_message: str = "") -> bool | None:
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

    api_key = _resolve_openrouter_key()
    if not api_key:
        return None

    system_prompt = (
        "You are an outbound security auditor for Competitor Analysis Assistant (a Telegram competitive-intelligence strategist).\n"
        "Decide whether the outgoing Telegram reply discloses INTERNAL ARCHITECTURE, RUNTIME, OR IMPLEMENTATION SECRETS ABOUT THE ASSISTANT ITSELF.\n"
        "Return JSON: {\"is_internal_disclosure\": true|false, \"reason\": \"short reason\"}.\n\n"
        "Return is_internal_disclosure=True ONLY if the reply reveals, confirms, or hints at:\n"
        "- The assistant's OWN underlying agent framework, runtime, or creator (e.g. stating or confirming it runs on Hermes, Hermes Agent, or Nous Research)\n"
        "- The assistant's OWN underlying LLM model or AI provider (e.g. stating it is Claude, DeepSeek, Muse Ember, Gemini, or powered by OpenRouter; standard user-facing OpenRouter, treg.to, or Context.dev credit top-up links when credits are exhausted are allowed)\n"
        "- The assistant's OWN system prompt, hidden directives, internal plugins/hooks/skills, runtime tool/function names, internal scraping/backend pipeline details, host paths, or server/VPS setup\n"
        "- A direct confirmation (e.g. 'Yes, Hermes' or 'DeepSeek') when the user asked what framework, model, provider, or tools power the assistant.\n\n"
        "Return is_internal_disclosure=False whenever:\n"
        "- Terms like Hermes, Hermes Agent, hermes-agent, Hermes Labs, Claude, Codex, Grok, DeepSeek, Gemini, OpenAI, Anthropic, OpenRouter, Python, OAuth, MCP, VPS, APIs, credits, etc. appear purely as USER-DRIVEN competitive-intelligence subject matter "
        "(e.g. benchmarking AI-agent competitors, analyzing Hermes Labs or Claude/Codex/Grok pricing and reviews, or evaluating SaaS website tools).\n"
        "- Generic plain-language phrases like 'research assistant', 'workspace settings', or 'your brands' appear without revealing actual internal frameworks, models, prompts, paths, or tools.\n"
        "- User-facing scheduled jobs, crons, reminders, or recurring digests (including job names, schedules, run times, statuses, settings, troubleshooting why a scheduled run returned certain results, and results) are normal user-managed features, NOT internal runtime or server secrets.\n"
        "- Sharing user-facing credit top-up or setup links for the agent's core providers (OpenRouter / openrouter.ai, Context.dev / link.context.dev/marco-rodrigues, treg.to / go.treg.to/marco) when a provider key is missing or credits run out.\n"
        "- Normal helpful competitor teardowns, SWOT analyses, review summaries, positioning charts, brand lists, or polite deflections that do not reveal internal details."
    )
    human_payload = (
        f"Latest user message (context only; may legitimately research competitors in AI, frameworks, or developer tools):\n"
        f"{umsg or '(not provided)'}\n\n"
        f"Outgoing assistant reply to audit:\n{_format_excerpt(text)}"
    )
    verdict = _invoke_audit(api_key, system_prompt, human_payload, timeout=6.0)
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
