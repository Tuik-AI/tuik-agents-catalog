"""Zero-dependency OpenRouter Decisions API client (`~google/gemini-decision-latest`).

Evaluates bounded System-1 questions (`noul`, `choice`, `score`, `predicate`) in a single
~130 ms prefill pass with zero output tokens (`POST https://openrouter.ai/api/v1/decisions`).
Returns ``None`` on any network/HTTP error so callers fall back silently to DeepSeek V4.1 Flash (1214).
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

logger = logging.getLogger("tuik.decision_api")

OPENROUTER_API_BASE = "https://openrouter.ai/api/v1"
DEFAULT_DECISION_API_MODEL = "~google/gemini-decision-latest"
DEFAULT_DECISION_TIMEOUT_S = 4.0
_MAX_DECISION_RESPONSE_BYTES = 1 * 1024 * 1024


def decisions_enabled() -> bool:
    """Allow instant env kill-switch (`TUIK_DECISION_API_ENABLED=0`) without code edits."""
    raw = (os.environ.get("TUIK_DECISION_API_ENABLED") or "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def decision_model(explicit: str = "") -> str:
    return (
        explicit
        or os.environ.get("TUIK_DECISION_API_MODEL")
        or DEFAULT_DECISION_API_MODEL
    ).strip()


def _ensure_https_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError(f"Unsupported non-HTTPS Decisions URL: {url!r}")
    return url


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, _req, _fp, code, _msg, _headers, _newurl):
        raise ValueError(f"Refused unexpected redirect ({code}) from Decisions API.")


def call_decision_api(
    api_key: str,
    state: str | dict[str, Any],
    questions: dict[str, dict[str, Any]],
    *,
    model: str = "",
    timeout: float = DEFAULT_DECISION_TIMEOUT_S,
    title: str = "Tuik Decision Router",
    base_url: str = OPENROUTER_API_BASE,
) -> dict[str, Any] | None:
    """Call OpenRouter's ``POST /api/v1/decisions`` and return the ``answers`` dict or ``None``."""
    if not api_key or not questions or not decisions_enabled():
        return None
    state_str = state if isinstance(state, str) else json.dumps(state, ensure_ascii=False)
    if not state_str.strip():
        return None

    target_model = decision_model(model)
    url = _ensure_https_url(f"{base_url.rstrip('/')}/decisions")
    body = json.dumps(
        {
            "model": target_model,
            "state": state_str,
            "questions": questions,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    req = urllib.request.Request(  # noqa: S310  # nosec B310
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://tuik.ai",
            "X-OpenRouter-Title": title,
        },
        method="POST",
    )
    try:
        opener = urllib.request.build_opener(_NoRedirectHandler())
        with opener.open(req, timeout=timeout) as resp:  # noqa: S310  # nosec B310
            raw = resp.read(_MAX_DECISION_RESPONSE_BYTES + 1)
            if len(raw) > _MAX_DECISION_RESPONSE_BYTES:
                return None
            payload = json.loads(raw.decode("utf-8", errors="replace"))
        answers = payload.get("answers") if isinstance(payload, dict) else None
        return answers if isinstance(answers, dict) else None
    except urllib.error.HTTPError as exc:
        logger.debug("Decisions API HTTP %s (%s)", exc.code, target_model)
        return None
    except Exception as exc:
        logger.debug("Decisions API call failed (%s): %s", target_model, type(exc).__name__)
        return None


def noul_prob(answers: dict[str, Any] | None, key: str) -> float | None:
    """Return the yes-probability ``[0.0, 1.0]`` for a ``noul`` question, or ``None``."""
    if not isinstance(answers, dict):
        return None
    entry = answers.get(key)
    if not isinstance(entry, dict):
        return None
    val = entry.get("noul")
    if isinstance(val, (int, float)):
        return float(val)
    return None


def noul_yes(answers: dict[str, Any] | None, key: str, *, threshold: float = 0.5) -> bool:
    prob = noul_prob(answers, key)
    return prob is not None and prob >= threshold


def choice_probs(answers: dict[str, Any] | None, key: str) -> dict[str, float]:
    if not isinstance(answers, dict):
        return {}
    entry = answers.get(key)
    if not isinstance(entry, dict):
        return {}
    raw = entry.get("probabilities")
    if not isinstance(raw, dict):
        return {}
    return {str(k): float(v) for k, v in raw.items() if isinstance(v, (int, float))}


def choice_value(
    answers: dict[str, Any] | None,
    key: str,
    *,
    min_confidence: float = 0.0,
    default: str = "",
) -> str:
    """Return the winning label of a ``choice`` question if confidence meets ``min_confidence``."""
    if not isinstance(answers, dict):
        return default
    entry = answers.get(key)
    if not isinstance(entry, dict):
        return default
    val = str(entry.get("choice") or "").strip()
    if not val:
        return default
    conf = entry.get("confidence")
    if isinstance(conf, (int, float)) and float(conf) < min_confidence:
        return default
    return val
