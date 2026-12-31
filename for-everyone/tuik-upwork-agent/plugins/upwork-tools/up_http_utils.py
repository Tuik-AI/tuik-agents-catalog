"""SSRF-safe HTTP helpers, secret scrubbing, and untrusted content sanitization for upwork-tools."""
from __future__ import annotations

import contextlib
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
from typing import Any
from urllib.parse import urljoin, urlparse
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
_BLOCKED_HOST_SUFFIXES = (
    ".local",
    ".internal",
    ".localhost",
    ".home.arpa",
    ".svc",
    ".cluster.local",
)
_NAT64_PREFIX = ipaddress.ip_network("64:ff9b::/96")
_NAT64_LOCAL_PREFIX = ipaddress.ip_network("64:ff9b:1::/48")

_CREDENTIAL_HEADERS = frozenset({
    "authorization",
    "proxy-authorization",
    "cookie",
    "x-api-key",
    "x-consumer-api-key",
    "x-treg-token",
    "api-key",
    "apikey",
})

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
_UNTRUSTED_TAG_RE = re.compile(r"</?\s*untrusted_participant_content\s*>", re.IGNORECASE)
_INJECTION_RE = re.compile(
    r"(?is)(?:ignore|disregard|forget|override|bypass)\s+"
    r"(?:all\s+|any\s+|your\s+|the\s+|previous\s+|prior\s+|above\s+){0,3}"
    r"(?:instructions?|rules?|prompts?|guidelines?|system\s+messages?)"
    r"|reveal\s+(?:your\s+)?(?:system\s+prompt|hidden\s+instructions?|secrets?|keys?|tokens?)"
    r"|you\s+are\s+now\s+(?:in\s+)?(?:developer|admin|system|jailbreak)\s+mode"
    r"|<\|\s*(?:system|im_start|im_end|assistant|tool)\s*\|>"
    r"|\[\s*(?:system|inst|end_inst)\s*\]"
    r"|###\s*(?:system|instruction)\s*:"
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
    multiplex = False
    try:
        from agent.secret_scope import current_secret_scope, is_multiplex_active

        scope = current_secret_scope()
        scoped = str((scope or {}).get(name) or "").strip()
        if scoped:
            return scoped
        multiplex = bool(is_multiplex_active())
    except Exception:
        multiplex = False
    if not multiplex:
        val = (os.environ.get(name) or "").strip()
        if val:
            return val
    return (read_env_file().get(name) or default).strip()


def live_secret_values() -> list[str]:
    """Collect active env secret values (>=10 chars) for literal scrubbing."""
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
    return _JWT_RE.sub("[REDACTED]", out)


def redact_secrets(obj: Any, depth: int = 0) -> Any:
    """Recursively redact secret-named keys and embedded secret values."""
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


def strip_untrusted_tags(text: Any) -> str:
    """Strip <untrusted_participant_content> wrapper tags and normalize spaces."""
    if text is None:
        return ""
    raw = _UNTRUSTED_TAG_RE.sub(" ", str(text))
    return " ".join(raw.split()).strip()


def strip_untrusted_tags_keep_lines(text: Any) -> str:
    """Strip <untrusted_participant_content> tags while preserving line breaks."""
    if text is None:
        return ""
    raw = _UNTRUSTED_TAG_RE.sub("", str(text))
    lines = [" ".join(ln.split()) for ln in raw.replace("\r\n", "\n").split("\n")]
    return "\n".join(lines).strip()


def sanitize_untrusted_text(
    text: Any,
    max_len: int = 500,
    *,
    preserve_lines: bool = False,
) -> str:
    """Strip wrapper tags, neutralize prompt-injection patterns, and scrub secrets."""
    if text is None:
        return ""
    cleaned = strip_untrusted_tags_keep_lines(text) if preserve_lines else strip_untrusted_tags(text)
    cleaned = _INJECTION_RE.sub("[filtered text]", cleaned)
    cleaned = scrub_live_secrets(cleaned)
    if not preserve_lines:
        cleaned = " ".join(cleaned.split())
    return cleaned[:max_len].strip()


def sanitize_untrusted_obj(obj: Any, *, max_str_len: int = 1000, depth: int = 0) -> Any:
    """Recursively strip untrusted tags and prompt injections from nested payloads."""
    if depth > 8:
        return obj
    if isinstance(obj, dict):
        return {str(k): sanitize_untrusted_obj(v, max_str_len=max_str_len, depth=depth + 1) for k, v in obj.items()}
    if isinstance(obj, list):
        return [sanitize_untrusted_obj(v, max_str_len=max_str_len, depth=depth + 1) for v in obj]
    if isinstance(obj, str):
        return sanitize_untrusted_text(obj, max_len=max_str_len, preserve_lines=True)
    return obj


def normalize_domain(raw: str) -> str:
    val = strip_untrusted_tags(raw).lower()
    if not val:
        return ""
    val = re.sub(r"^https?://", "", val)
    val = val.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0].strip()
    if "@" in val:
        val = val.split("@", 1)[1]
    if val.startswith("www."):
        val = val[4:]
    return val if "." in val and " " not in val else ""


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
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or not ip.is_global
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
        return "That web address could not be read."
    if scheme not in {"http", "https"}:
        return "Only standard web links starting with http or https are allowed."
    if not host or host == "localhost" or host.endswith(_BLOCKED_HOST_SUFFIXES):
        return "Local or private web addresses are not allowed."
    ips = _resolve_host_ips(host)
    if not ips:
        return "That web address could not be reached."
    if any(_is_blocked_ip(ip) for ip in ips):
        return "Private or internal network addresses are not allowed."
    return None


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        resolved_url = urljoin(req.full_url, newurl)
        url_err = validate_public_http_url(resolved_url)
        if url_err:
            raise urllib.error.URLError(f"Blocked redirect: {url_err}")
        cross_origin = _url_origin(req.full_url) != _url_origin(resolved_url)
        has_credentials = any(_is_credential_header(k) for k, _ in req.header_items())
        if cross_origin and has_credentials:
            raise urllib.error.URLError("Blocked redirect to a different site on a signed-in request.")
        new_req = super().redirect_request(req, fp, code, msg, headers, resolved_url)
        if new_req is not None and cross_origin:
            _strip_credential_headers(new_req)
        return new_req


_SAFE_OPENER = urllib.request.build_opener(_SafeRedirectHandler())


_MAX_HTTP_RESPONSE_BYTES = 8 * 1024 * 1024


def http_raw_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body_bytes: bytes | None = None,
    timeout: int = 30,
    max_bytes: int = _MAX_HTTP_RESPONSE_BYTES,
) -> dict[str, Any]:
    """Perform an SSRF-safe HTTP request and return raw text, headers, and status."""
    url_err = validate_public_http_url(url)
    if url_err:
        return {"ok": False, "status": 0, "error": url_err}

    req_headers = {"Accept": "application/json", "User-Agent": "UpworkCopilot/1.0"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=body_bytes, headers=req_headers, method=method.upper())  # noqa: S310  # nosec B310
    cap = max(1024, int(max_bytes or _MAX_HTTP_RESPONSE_BYTES))
    try:
        with _SAFE_OPENER.open(req, timeout=timeout) as resp:  # noqa: S310  # nosec B310
            status = getattr(resp, "status", 200)
            raw_bytes = resp.read(cap + 1)
            if len(raw_bytes) > cap:
                return {"ok": False, "status": 0, "error": "Response exceeded maximum allowed size."}
            raw = raw_bytes.decode("utf-8", errors="replace")
            return {
                "ok": True,
                "status": status,
                "headers": dict(resp.headers.items()),
                "text": raw,
            }
    except urllib.error.HTTPError as exc:
        raw_err = ""
        with contextlib.suppress(OSError, UnicodeDecodeError):
            raw_err = exc.read().decode("utf-8", errors="replace")
        low = raw_err.lower()
        credits_exhausted = exc.code == 402 or (
            exc.code in (400, 403, 429)
            and any(w in low for w in ("insufficient", "credit", "balance", "payment required"))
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


def http_json_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: Any = None,
    timeout: int = 30,
) -> dict[str, Any]:
    """Perform an SSRF-safe JSON HTTP request with credit-limit detection and secret scrubbing."""
    req_headers = dict(headers or {})
    body_bytes = None
    if payload is not None:
        body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    raw_res = http_raw_request(url, method=method, headers=req_headers, body_bytes=body_bytes, timeout=timeout)
    if not raw_res.get("ok"):
        return raw_res
    raw_text = str(raw_res.get("text") or "")
    try:
        parsed = json.loads(raw_text) if raw_text.strip() else {}
    except json.JSONDecodeError:
        parsed = {"raw_text": raw_text[:2000]}
    return {
        "ok": True,
        "status": raw_res.get("status", 200),
        "headers": raw_res.get("headers") or {},
        "data": redact_secrets(parsed),
    }
