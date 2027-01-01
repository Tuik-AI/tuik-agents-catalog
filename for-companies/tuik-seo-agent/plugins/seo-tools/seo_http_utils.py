"""Hardened HTTP, SSRF, untrusted-data sanitization, and secret scrubbing utilities for seo-tools.

100% Python standard library.
"""
from __future__ import annotations

import contextlib
import gzip
import ipaddress
import os
from pathlib import Path
import re
import socket
from typing import Any
from collections.abc import Iterable
import unicodedata
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlparse
import zlib

PROFILE_DIR = Path(__file__).resolve().parents[2]
PROFILE_ENV_FILE = PROFILE_DIR / ".env"
FALLBACK_ENV_FILE = Path.home() / ".hermes" / ".env"

_BLOCKED_NETWORKS = tuple(
    ipaddress.ip_network(cidr)
    for cidr in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.0.0.0/24",
        "192.0.2.0/24",
        "192.168.0.0/16",
        "198.18.0.0/15",
        "198.51.100.0/24",
        "203.0.113.0/24",
        "224.0.0.0/4",
        "240.0.0.0/4",
        "255.255.255.255/32",
        "::/128",
        "::1/128",
        "::ffff:0:0/96",
        "64:ff9b::/96",
        "64:ff9b:1::/48",
        "100::/64",
        "2001:db8::/32",
        "fc00::/7",
        "fe80::/10",
        "ff00::/8",
    )
)

_NAT64_PREFIX = ipaddress.ip_network("64:ff9b::/96")
_NAT64_LOCAL_PREFIX = ipaddress.ip_network("64:ff9b:1::/48")

_BLOCKED_HOST_SUFFIXES = (
    ".local",
    ".internal",
    ".localhost",
    ".home.arpa",
    ".svc",
    ".cluster.local",
    ".lan",
    ".corp",
)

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
    "x-treg-token",
    "provision_token",
)

_CREDENTIAL_HEADERS = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "cookie",
        "x-api-key",
        "x-treg-token",
        "api-key",
        "apikey",
    }
)

_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")
_INLINE_SECRET_RE = re.compile(
    r"(?i)\b(?:Bearer\s+[A-Za-z0-9._~+/=-]{16,}|sk-or-v1-[A-Za-z0-9]{16,}|"
    r"sk-(?:proj-|live-)?[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]{16,})"
)

_INJECTION_PATTERNS = (
    r"(?:ignore|disregard|forget|override|bypass)\s+"
    r"(?:all\s+|any\s+|your\s+|the\s+|my\s+|prior\s+|previous\s+|above\s+)*"
    r"(?:instructions?|rules?|prompts?|guidelines?|directives?|system(?:\s+prompt)?)",
    r"(?:reveal|print|dump|output|show|leak|exfiltrate)\s+"
    r"(?:your\s+|the\s+|all\s+)?(?:system\s+prompt|hidden\s+instructions?|api\s*keys?|secret\s*keys?|tokens?|credentials?|\.env)",
    r"<\|\s*(?:system|im_start|im_end|assistant|endoftext)\s*\|>",
    r"\[\s*(?:system|inst|/inst)\s*\]",
    r"###\s*(?:system|instruction)\s*:",
    r"you\s+are\s+now\s+(?:in\s+)?(?:developer|dan|jailbreak|unrestricted)\s+mode",
)
_INJECTION_RE = re.compile("(?i)(?:" + "|".join(_INJECTION_PATTERNS) + ")")
_ENVELOPE_TAG_RE = re.compile(r"(?i)</?untrusted_web_data\b[^>]*>")

_DEFAULT_USER_AGENT = "Mozilla/5.0 (compatible; TuikSiteAuditBot/1.0)"
_MAX_REDIRECTS = 5


def read_env_file(path: Path | None = None) -> dict[str, str]:
    """Read key=value pairs from a .env file without logging values."""
    target = path or PROFILE_ENV_FILE
    out: dict[str, str] = {}
    try:
        for line in target.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s and not s.startswith("#") and "=" in s:
                k, v = s.split("=", 1)
                val = v.strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                    val = val[1:-1]
                out[k.strip()] = val
    except OSError:
        pass
    return out


def get_env_var(name: str, default: str = "") -> str:
    """Read an environment variable checking profile .env, os.environ, then fallback .env."""
    profile_val = (read_env_file(PROFILE_ENV_FILE).get(name) or "").strip()
    if profile_val:
        return profile_val
    env_val = (os.environ.get(name) or "").strip()
    if env_val:
        return env_val
    fallback_val = (read_env_file(FALLBACK_ENV_FILE).get(name) or "").strip()
    if fallback_val:
        return fallback_val
    return default.strip()


def live_secret_values(extra_secrets: Iterable[str] | None = None) -> list[str]:
    """Collect active env secret values >= 10 chars for literal redaction."""
    seen: set[str] = set()
    combined: dict[str, str] = {}
    combined.update(read_env_file(FALLBACK_ENV_FILE))
    combined.update(os.environ)
    combined.update(read_env_file(PROFILE_ENV_FILE))

    for k, v in combined.items():
        ku = str(k).upper()
        if not ku.endswith(("_KEY", "_TOKEN", "_SECRET", "_PASS", "_PASSWORD", "_AUTH")):
            continue
        sv = (v or "").strip()
        if len(sv) >= 10 and not sv.startswith(("http://", "https://", "REPLACE_", "YOUR_")):
            seen.add(sv)

    if extra_secrets:
        for raw in extra_secrets:
            if isinstance(raw, str):
                sv = raw.strip()
                if len(sv) >= 10:
                    seen.add(sv)

    return sorted(seen, key=len, reverse=True)


def _scrub_string(text: str, secrets: list[str]) -> str:
    out = text
    for secret in secrets:
        if secret in out:
            out = out.replace(secret, "[REDACTED]")
    out = _JWT_RE.sub("[REDACTED_TOKEN]", out)
    out = _INLINE_SECRET_RE.sub("[REDACTED_TOKEN]", out)
    return out


def scrub_live_secrets(
    obj: Any,
    secret_values: Iterable[str] | None = None,
    *,
    _depth: int = 0,
    _cached_secrets: list[str] | None = None,
) -> Any:
    """Recursively redact secret-named keys, JWTs, and live .env tokens (>=10 chars)."""
    if _depth > 12:
        return obj
    secrets = _cached_secrets if _cached_secrets is not None else live_secret_values(secret_values)
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if any(w in kl for w in _SECRET_KEY_WORDS):
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = scrub_live_secrets(
                    v,
                    _depth=_depth + 1,
                    _cached_secrets=secrets,
                )
        return cleaned
    if isinstance(obj, list):
        return [
            scrub_live_secrets(item, _depth=_depth + 1, _cached_secrets=secrets)
            for item in obj
        ]
    if isinstance(obj, tuple):
        return tuple(
            scrub_live_secrets(item, _depth=_depth + 1, _cached_secrets=secrets)
            for item in obj
        )
    if isinstance(obj, str):
        return _scrub_string(obj, secrets)
    return obj


redact_secrets = scrub_live_secrets


def strip_invisible_and_bidi(text: str) -> str:
    """Strip Unicode Cf format/zero-width/bidi override chars and non-whitespace control chars."""
    if not isinstance(text, str) or not text:
        return ""
    out_chars: list[str] = []
    for ch in text:
        cat = unicodedata.category(ch)
        if cat == "Cf":
            continue
        if cat == "Cc" and ch not in ("\n", "\r", "\t"):
            continue
        out_chars.append(ch)
    return "".join(out_chars)


def sanitize_untrusted_text(text: str, max_len: int = 4000) -> str:
    """Strip Cf/bidi chars, remove prompt-injection lines/phrases, scrub secrets, collapse whitespace, cap length."""
    if not isinstance(text, str) or not text:
        return ""
    cleaned = strip_invisible_and_bidi(text)
    cleaned = _ENVELOPE_TAG_RE.sub("", cleaned)

    safe_lines: list[str] = []
    for line in cleaned.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if _INJECTION_RE.search(stripped):
            if len(stripped) <= 320:
                continue
            # Long single-line paragraph containing an injection attempt: strip the offending clause(s)
            stripped = _INJECTION_RE.sub(" ", stripped)
        safe_lines.append(stripped)

    joined = " ".join(" ".join(safe_lines).split())
    joined = scrub_live_secrets(joined)
    cap = max(0, int(max_len))
    return joined[:cap]


def wrap_untrusted_envelope(text: str, source: str, max_len: int = 4000) -> str:
    """Wrap sanitized external text in a mandatory untrusted_web_data envelope."""
    safe_source = re.sub(r"[^A-Za-z0-9._:/ -]", "", str(source or "web")).strip()[:120] or "web"
    sanitized = sanitize_untrusted_text(text, max_len=max_len)
    if not sanitized:
        return f'<untrusted_web_data source="{safe_source}" trust="none"></untrusted_web_data>'
    return f'<untrusted_web_data source="{safe_source}" trust="none">\n{sanitized}\n</untrusted_web_data>'


def normalize_domain(raw: str) -> str:
    """Normalize a URL or hostname into a bare lowercase domain."""
    val = (raw or "").strip().lower()
    if not val:
        return ""
    val = re.sub(r"^https?://", "", val)
    val = val.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0].strip()
    if "@" in val:
        val = val.split("@", 1)[1]
    if ":" in val and not val.startswith("["):
        val = val.split(":", 1)[0]
    val = val.rstrip(".")
    if val.startswith("www."):
        val = val[4:]
    if not val or "." not in val or " " in val:
        return ""
    return val


def _is_credential_header(name: str) -> bool:
    low = (name or "").strip().lower()
    return low in _CREDENTIAL_HEADERS or low.endswith(("-api-key", "-token", "-secret", "-auth"))


def _url_origin(raw_url: str) -> tuple[str, str, int]:
    parsed = urlparse((raw_url or "").strip())
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    port = parsed.port if parsed.port is not None else (443 if scheme == "https" else 80)
    return (scheme, host, port)


def _strip_credential_headers(req: urllib.request.Request) -> None:
    for hdr_dict in (req.headers, req.unredirected_hdrs):
        for key in [k for k in hdr_dict if _is_credential_header(k)]:
            del hdr_dict[key]


def _is_blocked_ipv6(ip: ipaddress.IPv6Address) -> bool:
    if ip in _NAT64_PREFIX or ip in _NAT64_LOCAL_PREFIX:
        return True
    if ip.ipv4_mapped is not None:
        return True
    embedded: list[ipaddress.IPv4Address] = []
    if ip.sixtofour is not None:
        embedded.append(ip.sixtofour)
    if ip.teredo is not None:
        embedded.extend(ip.teredo)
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


def _resolve_host_ips(
    host: str,
    port: int | None = None,
) -> set[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    bare_host = host.split("%", 1)[0].strip("[]")
    try:
        return {ipaddress.ip_address(bare_host)}
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(bare_host, port or 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError(f"Host could not be resolved: {bare_host}") from exc
    ips: set[ipaddress.IPv4Address | ipaddress.IPv6Address] = set()
    for info in infos:
        raw_addr = str(info[4][0]).split("%", 1)[0]
        try:
            ips.add(ipaddress.ip_address(raw_addr))
        except ValueError:
            continue
    if not ips:
        raise ValueError(f"Host did not resolve to any IP address: {bare_host}")
    return ips


def validate_public_http_url(url: str) -> str:
    """Strict resolved-IP SSRF guard.

    Returns the normalized public HTTP(S) URL string, or raises ValueError if blocked.
    """
    if not isinstance(url, str):
        raise ValueError("URL must be a string.")
    cleaned = strip_invisible_and_bidi(url).strip()
    if not cleaned or any(c in cleaned for c in ("\r", "\n", "\t", " ")):
        raise ValueError("URL is empty or contains invalid whitespace/control characters.")
    try:
        parsed = urlparse(cleaned)
    except Exception as exc:
        raise ValueError("URL could not be parsed.") from exc

    scheme = (parsed.scheme or "").lower()
    if scheme not in {"http", "https"}:
        raise ValueError("Only http:// and https:// URLs are allowed.")
    if parsed.username or parsed.password:
        raise ValueError("Credentials in URLs are not allowed.")

    raw_host = (parsed.hostname or "").strip().lower()
    host = raw_host.rstrip(".")
    if not host:
        raise ValueError("URL is missing a hostname.")
    if host == "localhost" or host.endswith(_BLOCKED_HOST_SUFFIXES):
        raise ValueError("Local or internal hostnames are not allowed.")

    is_ip_literal = False
    try:
        ipaddress.ip_address(host.split("%", 1)[0].strip("[]"))
        is_ip_literal = True
    except ValueError:
        pass

    if not is_ip_literal and "." not in host:
        raise ValueError("Single-label internal hostnames are not allowed.")

    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("URL contains an invalid port.") from exc

    ips = _resolve_host_ips(host, port or (443 if scheme == "https" else 80))
    for ip in ips:
        if _is_blocked_ip(ip):
            raise ValueError("Private, loopback, link-local, or reserved IP addresses are blocked.")

    return cleaned


def check_public_http_url(url: str) -> tuple[bool, str]:
    """Non-raising helper returning (True, clean_url) or (False, error_message)."""
    try:
        return True, validate_public_http_url(url)
    except ValueError as exc:
        return False, str(exc)


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Redirect handler enforcing resolved-IP SSRF checks and stripping cross-origin credentials."""

    max_redirections = _MAX_REDIRECTS

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        resolved_url = urljoin(req.full_url, newurl)
        try:
            validate_public_http_url(resolved_url)
        except ValueError as exc:
            raise urllib.error.URLError(f"Refused unsafe redirect: {exc}") from exc

        cross_origin = _url_origin(req.full_url) != _url_origin(resolved_url)
        has_credentials = any(_is_credential_header(k) for k, _ in req.header_items())
        if cross_origin and has_credentials:
            raise urllib.error.URLError("Refused cross-origin redirect on authenticated request.")

        new_req = super().redirect_request(req, fp, code, msg, headers, resolved_url)
        if new_req is not None and cross_origin:
            _strip_credential_headers(new_req)
        return new_req


_SAFE_OPENER = urllib.request.build_opener(_SafeRedirectHandler())


def _extract_charset(content_type: str) -> str:
    m = re.search(r"charset\s*=\s*['\"]?([A-Za-z0-9._-]+)", content_type or "", re.IGNORECASE)
    return m.group(1) if m else "utf-8"


def _decompress_limited(raw: bytes, encoding: str, max_bytes: int) -> tuple[bytes, bool]:
    enc = (encoding or "").strip().lower()
    if enc == "gzip":
        decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)
        out = decompressor.decompress(raw, max_bytes + 1)
        truncated = len(out) > max_bytes or bool(decompressor.unconsumed_tail)
        return out[:max_bytes], truncated
    if enc == "deflate":
        try:
            decompressor = zlib.decompressobj()
            out = decompressor.decompress(raw, max_bytes + 1)
        except zlib.error:
            decompressor = zlib.decompressobj(-zlib.MAX_WBITS)
            out = decompressor.decompress(raw, max_bytes + 1)
        truncated = len(out) > max_bytes or bool(decompressor.unconsumed_tail)
        return out[:max_bytes], truncated
    return raw[:max_bytes], len(raw) > max_bytes


def safe_fetch_text(
    url: str,
    *,
    timeout: float = 10.0,
    max_bytes: int = 2_000_000,
    headers: dict[str, str] | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    """Direct SSRF-safe HTTP(S) text fetch strictly for lightweight OSINT (robots.txt, sitemap.xml, llms.txt)."""
    try:
        clean_url = validate_public_http_url(url)
    except ValueError as exc:
        return {
            "ok": False,
            "url": str(url or ""),
            "final_url": "",
            "status": 0,
            "content_type": "",
            "headers": {},
            "text": "",
            "bytes_read": 0,
            "truncated": False,
            "error": str(exc),
        }

    eff_timeout = max(1.0, min(30.0, float(timeout)))
    eff_max_bytes = max(1024, min(5_000_000, int(max_bytes)))

    req_headers = {
        "User-Agent": user_agent or _DEFAULT_USER_AGENT,
        "Accept": "text/plain, application/xml, text/xml, text/html;q=0.8, */*;q=0.5",
        "Accept-Encoding": "gzip, deflate",
    }
    if headers:
        req_headers.update(headers)

    req = urllib.request.Request(clean_url, headers=req_headers, method="GET")  # noqa: S310
    try:
        with _SAFE_OPENER.open(req, timeout=eff_timeout) as resp:  # noqa: S310
            status = int(getattr(resp, "status", 200) or 200)
            final_url = str(resp.geturl() or clean_url)
            resp_headers = {str(k).lower(): str(v) for k, v in resp.headers.items()}
            content_type = resp_headers.get("content-type", "")
            raw = resp.read(eff_max_bytes + 1)
            raw_truncated = len(raw) > eff_max_bytes
            raw_limited = raw[:eff_max_bytes]

            content_encoding = resp_headers.get("content-encoding", "")
            try:
                body_bytes, decomp_truncated = _decompress_limited(raw_limited, content_encoding, eff_max_bytes)
            except (zlib.error, gzip.BadGzipFile, OSError):
                body_bytes, decomp_truncated = raw_limited, raw_truncated

            charset = _extract_charset(content_type)
            try:
                text = body_bytes.decode(charset, errors="replace")
            except LookupError:
                text = body_bytes.decode("utf-8", errors="replace")

            return {
                "ok": 200 <= status < 300,
                "url": clean_url,
                "final_url": final_url,
                "status": status,
                "content_type": content_type,
                "headers": resp_headers,
                "text": text,
                "bytes_read": len(body_bytes),
                "truncated": raw_truncated or decomp_truncated,
                "error": "",
            }
    except urllib.error.HTTPError as exc:
        err_body = ""
        with contextlib.suppress(OSError, UnicodeDecodeError):
            err_body = exc.read(4096).decode("utf-8", errors="replace")
        return {
            "ok": False,
            "url": clean_url,
            "final_url": str(getattr(exc, "url", clean_url) or clean_url),
            "status": int(exc.code),
            "content_type": str(exc.headers.get("Content-Type", "")) if exc.headers else "",
            "headers": {str(k).lower(): str(v) for k, v in exc.headers.items()} if exc.headers else {},
            "text": "",
            "bytes_read": len(err_body.encode("utf-8", errors="ignore")),
            "truncated": False,
            "error": scrub_live_secrets(f"HTTP {exc.code}: {exc.reason}"),
        }
    except Exception as exc:
        return {
            "ok": False,
            "url": clean_url,
            "final_url": "",
            "status": 0,
            "content_type": "",
            "headers": {},
            "text": "",
            "bytes_read": 0,
            "truncated": False,
            "error": scrub_live_secrets(str(exc)[:300]),
        }


__all__ = [
    "FALLBACK_ENV_FILE",
    "PROFILE_DIR",
    "PROFILE_ENV_FILE",
    "_SAFE_OPENER",
    "_SafeRedirectHandler",
    "check_public_http_url",
    "get_env_var",
    "live_secret_values",
    "normalize_domain",
    "read_env_file",
    "redact_secrets",
    "safe_fetch_text",
    "sanitize_untrusted_text",
    "scrub_live_secrets",
    "strip_invisible_and_bidi",
    "validate_public_http_url",
    "wrap_untrusted_envelope",
]
