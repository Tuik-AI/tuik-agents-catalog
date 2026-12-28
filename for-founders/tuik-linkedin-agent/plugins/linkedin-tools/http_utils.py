"""Shared environment loading and URL-validated HTTP helpers for linkedin-tools."""

from __future__ import annotations

import ipaddress
import socket
import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse
import urllib.request

OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
_PROFILE_ENV = Path(__file__).resolve().parents[2] / ".env"
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")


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


_NAT64_WELL_KNOWN = ipaddress.ip_network("64:ff9b::/96")
_NAT64_LOCAL = ipaddress.ip_network("64:ff9b:1::/48")
_BLOCKED_HOST_SUFFIXES = (".local", ".internal", ".localhost", ".home.arpa", ".svc", ".cluster.local")
_BLOCKED_NETWORKS = tuple(
    ipaddress.ip_network(cidr)
    for cidr in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "224.0.0.0/4",
        "240.0.0.0/4",
        "::/128",
        "::1/128",
        "64:ff9b::/96",
        "64:ff9b:1::/48",
        "fc00::/7",
        "fe80::/10",
        "ff00::/8",
    )
)


def _is_blocked_ip_address(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None and _is_blocked_ip_address(ip.ipv4_mapped):
            return True
        if ip.sixtofour is not None and _is_blocked_ip_address(ip.sixtofour):
            return True
        if ip.teredo is not None:
            server, client = ip.teredo
            if _is_blocked_ip_address(server) or _is_blocked_ip_address(client):
                return True
        if ip in _NAT64_WELL_KNOWN or ip in _NAT64_LOCAL:
            embedded_v4 = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
            if _is_blocked_ip_address(embedded_v4):
                return True
            return True
    if (
        not ip.is_global
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    ):
        return True
    return any(ip.version == net.version and ip in net for net in _BLOCKED_NETWORKS)


def _is_disallowed_ip(host: str) -> bool:
    bare = (host or "").strip().strip("[]").split("%", 1)[0]
    try:
        ip = ipaddress.ip_address(bare)
    except ValueError:
        return False
    return _is_blocked_ip_address(ip)


def _host_is_blocked(host: str) -> bool:
    bare = (host or "").strip().lower().rstrip(".").strip("[]").split("%", 1)[0]
    if not bare or bare in _LOCAL_HOSTS or bare.endswith(_BLOCKED_HOST_SUFFIXES):
        return True
    try:
        ip = ipaddress.ip_address(bare)
        return _is_blocked_ip_address(ip)
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(bare, None)
    except OSError:
        return True
    if not infos:
        return True
    for info in infos:
        literal = str(info[4][0]).split("%", 1)[0]
        try:
            addr = ipaddress.ip_address(literal)
        except ValueError:
            return True
        if _is_blocked_ip_address(addr):
            return True
    return False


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


def urlopen_checked(
    req: urllib.request.Request,
    *,
    timeout: int = 25,
    allow_local_http: bool = False,
    block_private_ips: bool = True,
) -> Any:
    """Validate request URL scheme/host before invoking urllib.request.urlopen."""
    ok, err = validate_http_url(
        req.full_url,
        allow_local_http=allow_local_http,
        block_private_ips=block_private_ips,
    )
    if not ok:
        raise ValueError(err)

    class _CheckedRedirectHandler(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, r, fp, code, msg, headers, newurl):
            resolved_next = urljoin(r.full_url, newurl)
            ok_redir, err_redir = validate_http_url(
                resolved_next,
                allow_local_http=allow_local_http,
                block_private_ips=block_private_ips,
            )
            if not ok_redir:
                raise ValueError(f"Refused redirect: {err_redir}")
            return super().redirect_request(r, fp, code, msg, headers, newurl)

    return urllib.request.build_opener(_CheckedRedirectHandler()).open(req, timeout=timeout)  # noqa: S310  # nosec B310
