"""Shared environment loading and URL-validated HTTP helpers for linkedin-tools."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse
import urllib.request

from li_rules import (
    LOCAL_HOSTS as _LOCAL_HOSTS,
    is_blocked_host as _host_is_blocked,
    is_blocked_ip_address as _is_blocked_ip_address,  # noqa: F401
)

OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
_PROFILE_ENV = Path(__file__).resolve().parents[2] / ".env"
MAX_REDIRECTS = 5
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
_SENSITIVE_REDIRECT_HEADERS = frozenset({"authorization", "x-treg-token", "x-api-key"})


def load_env_var(name: str) -> str:
    """Read a variable from active secret scope, then profile .env, then non-multiplexed env."""
    scoped = _scoped_secret(name)
    if scoped:
        return scoped
    from_file = _profile_env_value(name)
    if from_file:
        return from_file
    if not _multiplex_active():
        return os.environ.get(name, "").strip()
    return ""


def _scoped_secret(name: str) -> str:
    try:
        from agent.secret_scope import current_secret_scope
    except Exception:
        return ""
    try:
        scope = current_secret_scope()
        return str(scope.get(name) or "").strip() if scope else ""
    except Exception:
        return ""


def _multiplex_active() -> bool:
    try:
        from agent.secret_scope import is_multiplex_active

        return is_multiplex_active()
    except Exception:
        return False


def _profile_env_value(name: str) -> str:
    if not _PROFILE_ENV.exists():
        return ""
    try:
        lines = _PROFILE_ENV.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return ""
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        if key.strip() == name:
            parsed = value.strip().strip('"').strip("'")
            if parsed:
                return parsed
    return ""


def resolve_openrouter_key(explicit_key: str | None = None) -> str:
    """Resolve an OpenRouter API key from explicit arg, env, or profile .env."""
    if explicit_key and explicit_key.strip():
        return explicit_key.strip()
    return load_env_var("OPENROUTER_API_KEY")


def extract_json_object(raw: str) -> dict[str, Any]:
    """Parse a JSON object from an LLM response, tolerating code fences or prose."""
    text = (raw or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:].strip()
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else {}
    except ValueError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            return {}
        try:
            parsed = json.loads(text[start : end + 1])
            return parsed if isinstance(parsed, dict) else {}
        except ValueError:
            return {}


def build_openrouter_chat_request(
    *,
    api_key: str,
    model: str,
    sys_prompt: str,
    user_msg: str,
    title: str,
    max_tokens: int,
    temperature: float,
) -> urllib.request.Request:
    """Build a URL-validated OpenRouter JSON chat completion request."""
    ok, err = validate_http_url(OPENROUTER_CHAT_URL)
    if not ok:
        raise ValueError(err)
    body = json.dumps(
        {
            "model": model,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "reasoning": {"effort": "none"},
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_msg},
            ],
        },
        ensure_ascii=False,
    ).encode("utf-8")
    return urllib.request.Request(  # noqa: S310
        OPENROUTER_CHAT_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://tuik.ai",
            "X-Title": title,
        },
        method="POST",
    )


def validate_http_url(
    url: str,
    *,
    allow_local_http: bool = False,
    block_private_ips: bool = True,
) -> tuple[bool, str]:
    """Validate that a URL uses HTTPS (or localhost HTTP if explicitly allowed)."""
    raw = (url or "").strip()
    parsed = urlparse(raw)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if not host:
        return False, "Invalid URL (missing host)."
    if scheme == "https":
        if block_private_ips and _host_is_blocked(host):
            return False, "Blocked URL pointing to a private or local network address."
        return True, ""
    if allow_local_http and scheme == "http" and host in _LOCAL_HOSTS:
        return True, ""
    return False, f"Unsupported URL scheme '{scheme or 'none'}': HTTPS is required."


def read_bounded(resp: Any, *, max_bytes: int = MAX_RESPONSE_BYTES) -> bytes:
    """Read up to max_bytes from an HTTP response, raising ValueError if exceeded."""
    data = resp.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"HTTP response exceeded maximum allowed size ({max_bytes} bytes).")
    return data


def urlopen_checked(
    req: urllib.request.Request,
    *,
    timeout: float = 25,
    allow_local_http: bool = False,
    block_private_ips: bool = True,
    max_redirects: int = MAX_REDIRECTS,
) -> Any:
    """Validate request URL scheme/host and every redirect hop before invoking urlopen."""
    ok, err = validate_http_url(
        req.full_url,
        allow_local_http=allow_local_http,
        block_private_ips=block_private_ips,
    )
    if not ok:
        raise ValueError(err)

    hop_count = 0

    class _CheckedRedirectHandler(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, r, fp, code, msg, headers, newurl):
            nonlocal hop_count
            hop_count += 1
            if hop_count > max_redirects:
                raise ValueError("Refused redirect: too many redirect hops.")
            resolved_next = urljoin(r.full_url, newurl)
            ok_redir, err_redir = validate_http_url(
                resolved_next,
                allow_local_http=allow_local_http,
                block_private_ips=block_private_ips,
            )
            if not ok_redir:
                raise ValueError(f"Refused redirect: {err_redir}")
            next_req = super().redirect_request(r, fp, code, msg, headers, resolved_next)
            if next_req is not None:
                orig_host = (urlparse(r.full_url).hostname or "").lower()
                next_host = (urlparse(resolved_next).hostname or "").lower()
                if orig_host != next_host:
                    for hname in list(next_req.headers):
                        if hname.lower() in _SENSITIVE_REDIRECT_HEADERS:
                            next_req.remove_header(hname)
                    for hname in list(next_req.unredirected_hdrs):
                        if hname.lower() in _SENSITIVE_REDIRECT_HEADERS:
                            next_req.unredirected_hdrs.pop(hname, None)
            return next_req

    return urllib.request.build_opener(_CheckedRedirectHandler()).open(req, timeout=timeout)  # noqa: S310  # nosec B310
