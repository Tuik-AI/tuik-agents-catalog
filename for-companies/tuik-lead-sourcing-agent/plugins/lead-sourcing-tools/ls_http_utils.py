"""Hardened HTTP, SSRF, secret redaction, and untrusted-data utilities for lead-sourcing-tools."""
from __future__ import annotations

import contextlib
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
from typing import Any
from urllib.parse import urlparse
import urllib.error
import urllib.request

PROFILE_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = PROFILE_DIR / ".env"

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
        "fc00::/7",
        "fe80::/10",
        "ff00::/8",
    )
)
_BLOCKED_HOST_SUFFIXES = (".local", ".internal", ".localhost", ".home.arpa", ".svc", ".cluster.local")

_SECRET_KEY_WORDS = (
    "api_key",
    "apikey",
    "secret",
    "token",
    "password",
    "passwd",
    "private_key",
    "access_token",
    "refresh_token",
    "client_secret",
    "authorization",
    "bearer",
    "cookie",
)
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")
_INJECTION_LINE_RE = re.compile(
    r"(?i)(?:ignore|disregard|override|bypass)\s+(?:all\s+|any\s+|your\s+|previous\s+)?"
    r"(?:instructions?|rules?|prompts?|system)|reveal\s+(?:your\s+)?(?:system\s+prompt|api\s*keys?|tokens?)|"
    r"<\|\s*system\s*\|>|\[\s*system\s*\]"
)


def read_env_file() -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s and not s.startswith("#") and "=" in s:
                k, v = s.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def get_env_var(name: str, default: str = "") -> str:
    val = (os.environ.get(name) or "").strip()
    if val:
        return val
    return (read_env_file().get(name) or default).strip()


def live_secret_values() -> list[str]:
    """Collect active env secret values >= 10 chars for literal outbound/log scrubbing."""
    vals: list[str] = []
    combined = {**read_env_file(), **os.environ}
    for k, v in combined.items():
        ku = k.upper()
        if not ku.endswith(("_KEY", "_TOKEN", "_SECRET", "_PASS", "_PASSWORD")):
            continue
        sv = (v or "").strip()
        if len(sv) >= 10 and not sv.startswith(("http://", "https://", "REPLACE_")):
            vals.append(sv)
    vals.sort(key=len, reverse=True)
    return vals


def scrub_live_secrets(text: str) -> str:
    if not isinstance(text, str) or not text:
        return text
    out = text
    for secret in live_secret_values():
        if secret in out:
            out = out.replace(secret, "[REDACTED]")
    out = _JWT_RE.sub("[REDACTED_TOKEN]", out)
    return out


def redact_secrets(obj: Any, depth: int = 0) -> Any:
    """Recursively redact secret-named fields and JWT strings from API/CRM responses."""
    if depth > 10:
        return obj
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if any(w in kl for w in _SECRET_KEY_WORDS):
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = redact_secrets(v, depth + 1)
        return cleaned
    if isinstance(obj, list):
        return [redact_secrets(item, depth + 1) for item in obj]
    if isinstance(obj, str):
        return scrub_live_secrets(obj)
    return obj


def sanitize_untrusted_text(text: str, max_len: int = 400) -> str:
    if not isinstance(text, str):
        return ""
    cleaned = _INJECTION_LINE_RE.sub("[removed instruction-like text]", text)
    cleaned = scrub_live_secrets(" ".join(cleaned.split()))
    return cleaned[:max_len]


def normalize_domain(raw: str) -> str:
    val = (raw or "").strip().lower()
    if not val:
        return ""
    val = re.sub(r"^https?://", "", val)
    val = val.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0].strip()
    if "@" in val:
        val = val.split("@", 1)[1]
    if val.startswith("www."):
        val = val[4:]
    return val if "." in val and " " not in val else ""


_NAT64_PREFIX = ipaddress.ip_network("64:ff9b::/96")
_NAT64_LOCAL_PREFIX = ipaddress.ip_network("64:ff9b:1::/48")
_CREDENTIAL_HEADERS = frozenset({
    "authorization", "proxy-authorization", "cookie",
    "x-api-key", "x-treg-token", "api-key", "apikey",
})


def _is_credential_header(name: str) -> bool:
    low = (name or "").strip().lower()
    return low in _CREDENTIAL_HEADERS or low.endswith(("-api-key", "-token", "-secret", "-auth"))


def _url_origin(raw_url: str) -> tuple[str, str, int]:
    parsed = urlparse((raw_url or "").strip())
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").strip().lower()
    port = parsed.port if parsed.port is not None else (443 if scheme == "https" else 80)
    return (scheme, host, port)


def _strip_credential_headers(req: urllib.request.Request) -> None:
    for hdr_dict in (req.headers, req.unredirected_hdrs):
        for key in [k for k in hdr_dict if _is_credential_header(k)]:
            del hdr_dict[key]


def _is_blocked_ipv6(ip: ipaddress.IPv6Address) -> bool:
    if ip in _NAT64_LOCAL_PREFIX:
        return True
    embedded: list[ipaddress.IPv4Address] = []
    if ip.ipv4_mapped is not None:
        embedded.append(ip.ipv4_mapped)
    if ip.sixtofour is not None:
        embedded.append(ip.sixtofour)
    if ip.teredo is not None:
        embedded.extend(ip.teredo)
    if ip in _NAT64_PREFIX:
        embedded.append(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
    return any(_is_blocked_ip(addr) for addr in embedded)


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and _is_blocked_ipv6(ip):
        return True
    if (
        ip.is_loopback or ip.is_private or ip.is_link_local
        or ip.is_multicast or ip.is_reserved or ip.is_unspecified or not ip.is_global
    ):
        return True
    return any(ip.version == net.version and ip in net for net in _BLOCKED_NETWORKS)


def _resolve_host_ips(host: str) -> set[ipaddress.IPv4Address | ipaddress.IPv6Address] | None:
    bare_host = host.split("%", 1)[0]
    try:
        return {ipaddress.ip_address(bare_host)}
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(bare_host, None)
        return {ipaddress.ip_address(str(i[4][0]).split("%", 1)[0]) for i in infos}
    except Exception:
        return None


def validate_public_http_url(raw_url: str) -> str | None:
    try:
        parsed = urlparse((raw_url or "").strip())
        host = (parsed.hostname or "").strip().lower()
        scheme = (parsed.scheme or "").lower()
    except Exception:
        return "URL could not be parsed."
    if scheme not in {"http", "https"}:
        return "Only http:// and https:// URLs are allowed."
    if not host or host == "localhost" or host.endswith(_BLOCKED_HOST_SUFFIXES):
        return "Local or internal hostnames are not allowed."
    ips = _resolve_host_ips(host)
    if not ips:
        return "Host could not be resolved."
    if any(_is_blocked_ip(ip) for ip in ips):
        return "Private or internal IP addresses are prohibited."
    return None


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        from urllib.parse import urljoin
        resolved_url = urljoin(req.full_url, newurl)
        url_err = validate_public_http_url(resolved_url)
        if url_err:
            raise urllib.error.URLError(f"Refused redirect: {url_err}")
        cross_origin = _url_origin(req.full_url) != _url_origin(resolved_url)
        has_credentials = any(_is_credential_header(k) for k, _ in req.header_items())
        if cross_origin and has_credentials:
            raise urllib.error.URLError("Refused cross-origin redirect on authenticated request.")
        new_req = super().redirect_request(req, fp, code, msg, headers, resolved_url)
        if new_req is not None and cross_origin:
            _strip_credential_headers(new_req)
        return new_req


_SAFE_OPENER = urllib.request.build_opener(_SafeRedirectHandler())


def http_json_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: Any = None,
    timeout: int = 30,
) -> dict[str, Any]:
    """Hardened JSON HTTP request with SSRF check, 402 detection, and secret scrubbing."""
    url_err = validate_public_http_url(url)
    if url_err:
        return {"ok": False, "status": 0, "error": url_err}

    req_headers = {"Accept": "application/json", "User-Agent": "LeadSourcingAgent/1.0"}
    if headers:
        req_headers.update(headers)
    data_bytes = None
    if payload is not None:
        data_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")

    req = urllib.request.Request(url, data=data_bytes, headers=req_headers, method=method.upper())  # noqa: S310
    try:
        with _SAFE_OPENER.open(req, timeout=timeout) as resp:  # noqa: S310
            status = getattr(resp, "status", 200)
            raw = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw) if raw.strip() else {}
            return {
                "ok": True,
                "status": status,
                "headers": dict(resp.headers.items()),
                "data": redact_secrets(parsed),
            }
    except urllib.error.HTTPError as exc:
        raw_err = ""
        with contextlib.suppress(OSError, UnicodeDecodeError):
            raw_err = exc.read().decode("utf-8", errors="replace")
        low = raw_err.lower()
        credits_exhausted = exc.code == 402 or (
            exc.code in (400, 403, 429) and any(w in low for w in ("insufficient", "credit", "balance", "payment required"))
        )
        return {
            "ok": False,
            "status": exc.code,
            "credits_exhausted": credits_exhausted,
            "error": scrub_live_secrets(raw_err[:500] or str(exc)),
        }
    except Exception as exc:
        return {
            "ok": False,
            "status": 0,
            "error": scrub_live_secrets(str(exc)[:300]),
        }
