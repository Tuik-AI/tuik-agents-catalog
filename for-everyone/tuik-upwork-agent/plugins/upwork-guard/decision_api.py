"""Zero-dependency OpenRouter Decisions API client (`~google/gemini-decision-latest`).

Evaluates bounded System-1 questions (`noul`, `choice`, `score`, `predicate`) in a single
~130 ms prefill pass with zero output tokens (`POST https://openrouter.ai/api/v1/decisions`).
Provides fast helpers for button selection, mid-run busy message classification, HITL approval
verification, and Option A semantic leak audit, with graceful fallback to DeepSeek V4.1 Flash (1214).
"""

from __future__ import annotations

import ipaddress
import json
import logging
import os
from pathlib import Path
import re
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

logger = logging.getLogger("upwork_guard.decision_api")

PROFILE_HOME = Path(__file__).resolve().parents[2]
OPENROUTER_API_BASE = "https://openrouter.ai/api/v1"
DEFAULT_DECISION_API_MODEL = "~google/gemini-decision-latest"
DEFAULT_FALLBACK_MODEL = "deepseek/deepseek-v4.1-flash-1214"
DEFAULT_DECISION_TIMEOUT_S = 4.0

_APPROVE_WORDS = frozenset({
    "yes", "yep", "yeah", "yup", "ok", "okay", "sure", "confirm", "confirmed",
    "approve", "approved", "go ahead", "do it", "send it", "submit", "submit it",
    "run", "run it", "proceed", "continue", "apply", "apply it", "save it", "book it",
    "si", "sí", "vale", "claro", "adelante", "confirmar", "enviar", "aprobar",
    "sim", "confirmo", "avança", "avançar", "pode enviar", "pode ser", "tudo certo",
    "oui", "d'accord", "confirmer", "envoyer", "vas-y", "allez-y",
    "ja", "bestätigen", "senden", "mach es",
    "sì", "conferma", "invia", "procedi",
})
_REJECT_WORDS = frozenset({
    "no", "nope", "nah", "cancel", "cancel it", "stop", "skip", "abort", "never mind",
    "nevermind", "don't", "dont", "hold off", "wait",
    "cancelar", "parar", "no enviar", "detener",
    "não", "nao", "cancela",
    "non", "annuler", "arrêter", "ne pas envoyer",
    "nein", "abbrechen", "stopp",
    "annulla",
})
_STOP_WORDS = frozenset({
    "stop", "cancel", "abort", "halt", "stop it", "stop now", "cancel that", "pause",
    "parar", "cancelar", "detener", "para", "annuler", "arrêter", "arrête", "stopp", "abbrechen",
})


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


def resolve_openrouter_key(profile_dir: Path | None = None) -> str:
    """Resolve OPENROUTER_API_KEY from secret scope, profile .env, or process env."""
    try:
        from agent.secret_scope import current_secret_scope, is_multiplex_active

        scope = current_secret_scope()
        scoped = str((scope or {}).get("OPENROUTER_API_KEY") or "").strip()
        if scoped:
            return scoped
        multiplex = bool(is_multiplex_active())
    except Exception:
        multiplex = False

    env_file = (profile_dir or PROFILE_HOME) / ".env"
    try:
        if env_file.is_file():
            for raw in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() == "OPENROUTER_API_KEY":
                    found = v.strip().strip("'\"")
                    if found:
                        return found
    except OSError:
        pass

    if not multiplex:
        env_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
        if env_key:
            return env_key
    return ""


_MAX_DECISION_RESPONSE_BYTES = 65_536


def _ensure_https_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError(f"Unsupported non-HTTPS Decisions URL: {url!r}")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or host in {"localhost", "metadata.google.internal"} or host.endswith((".local", ".internal", ".localhost")):
        raise ValueError(f"Refusing private/local Decisions host: {host!r}")
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        addr = None
    if addr is not None and (addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved or addr.is_multicast):
        raise ValueError(f"Refusing non-public Decisions IP: {host!r}")
    return url


def call_decision_api(
    api_key: str,
    state: str | dict[str, Any],
    questions: dict[str, dict[str, Any]],
    *,
    model: str = "",
    timeout: float = DEFAULT_DECISION_TIMEOUT_S,
    title: str = "Upwork Agent Decision Router",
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
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310  # nosec B310
            payload = json.loads(resp.read(_MAX_DECISION_RESPONSE_BYTES).decode("utf-8", errors="replace"))
        answers = payload.get("answers") if isinstance(payload, dict) else None
        return answers if isinstance(answers, dict) else None
    except urllib.error.HTTPError as exc:
        logger.debug("Decisions API HTTP %s (%s)", exc.code, target_model)
        return None
    except Exception as exc:
        logger.debug("Decisions API call failed (%s): %s", target_model, type(exc).__name__)
        return None


def call_json_fallback(
    api_key: str,
    system_prompt: str,
    human_payload: str,
    *,
    model: str = "",
    timeout: float = 6.0,
    max_tokens: int = 160,
    base_url: str = OPENROUTER_API_BASE,
) -> dict[str, Any] | None:
    """Stdlib HTTPS JSON fallback to DeepSeek V4.1 Flash (1214) when Decisions API is unavailable."""
    if not api_key:
        return None
    target_model = (model or os.environ.get("UPWORK_DECISION_FALLBACK_MODEL") or DEFAULT_FALLBACK_MODEL).strip()
    url = _ensure_https_url(f"{base_url.rstrip('/')}/chat/completions")
    body = json.dumps(
        {
            "model": target_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": human_payload},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.0,
            "max_tokens": max_tokens,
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
            "X-OpenRouter-Title": "Upwork Agent Decision Fallback",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310  # nosec B310
            payload = json.loads(resp.read(_MAX_DECISION_RESPONSE_BYTES).decode("utf-8", errors="replace"))
        raw = str((((payload.get("choices") or [{}])[0].get("message") or {}).get("content")) or "").strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.DOTALL).strip()
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except Exception as exc:
        logger.debug("JSON fallback failed (%s): %s", target_model, type(exc).__name__)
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


def classify_user_approval(
    user_text: str,
    preview_summary: str = "",
    *,
    api_key: str = "",
) -> str:
    """Classify a user's reply to a pending HITL preview as 'approve', 'reject', or 'other'."""
    text = (user_text or "").strip()
    if not text:
        return "other"
    low = text.lower().strip(" .!?¡¿")
    if low in _APPROVE_WORDS:
        return "approve"
    if low in _REJECT_WORDS:
        return "reject"

    key = api_key or resolve_openrouter_key()
    if key:
        answers = call_decision_api(
            key,
            {
                "pending_preview": (preview_summary or "(none)")[:1200],
                "user_reply": text[:600],
            },
            {
                "decision": {
                    "type": "choice",
                    "instructions": (
                        "Classify the user's reply to the pending_preview shown by their Upwork assistant. "
                        "Choose 'approve' ONLY if the user clearly agrees to proceed, send, save, apply, "
                        "sync, book, or run the exact action shown. Choose 'reject' if cancelling or declining. "
                        "Choose 'other' if asking to edit wording, change options, or asking a question."
                    ),
                    "criteria": {
                        "approve": "User confirms, agrees, approves, or tells the assistant to go ahead and run/send/save/apply/book it (any language).",
                        "reject": "User cancels, declines, says no, stops, skips, or aborts.",
                        "other": "User wants changes/edits first, asks a question, or changes topic.",
                    },
                }
            },
            timeout=3.5,
            title="Upwork Agent Approval Verification",
        )
        picked = choice_value(answers, "decision", min_confidence=0.60, default="")
        if picked in {"approve", "reject", "other"}:
            return picked

        fb = call_json_fallback(
            key,
            (
                "Classify the user's reply to a pending action preview.\n"
                'Return JSON: {"decision": "approve" | "reject" | "other"}.\n'
                "Return approve only if the user clearly confirms proceeding with the shown preview."
            ),
            f"Pending preview:\n{(preview_summary or '(none)')[:1000]}\n\nUser reply:\n{text[:500]}",
            timeout=5.0,
            max_tokens=60,
        )
        if isinstance(fb, dict):
            val = str(fb.get("decision") or "").strip().lower()
            if val in {"approve", "reject", "other"}:
                return val

    return "other"


def classify_busy_message(
    raw_msg: str,
    busy_phase: str = "",
    *,
    api_key: str = "",
) -> str:
    """Classify a mid-run message as 'status_checkin', 'stop_request', or 'steer_instruction'."""
    txt = (raw_msg or "").strip()
    low = txt.lower().rstrip("!.? ")
    if not low:
        return "steer_instruction"
    if low in _STOP_WORDS:
        return "stop_request"

    key = api_key or resolve_openrouter_key()
    if key and decisions_enabled():
        phase_hint = busy_phase or "Working on your Upwork request"
        state = (
            f"An Upwork assistant task is currently running ({phase_hint}).\n"
            f"The user just sent this message while the task is still running:\n{txt[:400]}"
        )
        questions = {
            "busy_intent": {
                "type": "choice",
                "instructions": (
                    "Classify what the user wants from their message sent while an Upwork task is running."
                ),
                "criteria": {
                    "status_checkin": (
                        "Asking for progress, status, how long it will take, or whether it is still working."
                    ),
                    "stop_request": (
                        "Asking to stop, cancel, pause, halt, or abort the currently running task."
                    ),
                    "steer_instruction": (
                        "Giving new instructions, answering a question, changing scope, or requesting new work."
                    ),
                },
            }
        }
        answers = call_decision_api(
            key,
            state,
            questions,
            title="Upwork Agent Busy Intent",
            timeout=3.0,
        )
        picked = choice_value(answers, "busy_intent", min_confidence=0.55, default="")
        if picked in {"status_checkin", "stop_request", "steer_instruction"}:
            return picked

    if len(low) <= 120 and any(
        tok in low
        for tok in ("status", "progress", "how long", "still working", "still running", "update", "done yet")
    ):
        return "status_checkin"
    return "steer_instruction"
