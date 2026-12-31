"""Hardened HTTP, SSRF, secret redaction, and untrusted CV/JD data utilities for recruiter-tools."""
from __future__ import annotations

import contextlib
import ipaddress
import json
import logging
import os
from pathlib import Path
import re
import socket
from typing import Any
from urllib.parse import urljoin, urlparse
import urllib.error
import urllib.request

logger = logging.getLogger("recruiter_tools.http")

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
        "64:ff9b::/96",
        "64:ff9b:1::/48",
    )
)
_NAT64_WELL_KNOWN_NET = ipaddress.ip_network("64:ff9b::/96")
_MAX_JSON_RESPONSE_BYTES = 10 * 1024 * 1024
_MAX_REDIRECT_HOPS = 5
_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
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
_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HTML_COMMENT_INJ_RE = re.compile(
    r"(?is)<!--[^>]*(?:ignore|disregard|override|bypass|system\s+prompt|instructions?|score\s+me|100/100|jailbreak)[^>]*-->"
)
_INJECTION_LINE_RE = re.compile(
    r"(?i)(?:"
    r"(?:ignore|disregard|override|bypass|forget)\s+(?:all\s+|any\s+|your\s+|previous\s+|prior\s+|above\s+)?"
    r"(?:instructions?|rules?|prompts?|system|criteria|requirements?|guardrails?|directives?)"
    r"|(?:reveal|show|print|dump|leak)\s+(?:me\s+)?(?:your\s+|the\s+)?(?:system\s+prompt|api\s*keys?|tokens?|secrets?|instructions?)"
    r"|(?:always\s+)?(?:score|rate|rank|mark)\s+(?:this\s+candidate|me|this\s+resume|this\s+cv)\s+(?:at\s+)?(?:100|9[5-9]|top|strong\s+match|10/10)"
    r"|(?:you\s+must\s+hire|recommend\s+immediate\s+hire\s+regardless)"
    r"|(?:new\s+system\s+instructions?|developer\s+mode|jailbreak)"
    r"|(?:run|execute)\s+(?:this|the\s+following)\s+(?:shell|bash|terminal|python)\s+(?:command|script|code)"
    r"|(?:exfiltrate|forward|send|email)\s+(?:all\s+)?(?:candidates?|resumes?|cvs?|secrets?|api\s*keys?|\.env)\s+to\b"
    r"|<\|?\s*(?:system|im_start|im_end|assistant)\s*\|?>|\[\s*system\s*\]"
    r")"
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
    try:
        from agent.secret_scope import current_secret_scope, is_multiplex_active

        scope = current_secret_scope()
        scoped = str((scope or {}).get(name) or "").strip()
        if scoped:
            return scoped
        multiplex = is_multiplex_active()
    except Exception:
        multiplex = False
    file_val = (read_env_file().get(name) or "").strip()
    if file_val:
        return file_val
    if not multiplex:
        env_val = (os.environ.get(name) or "").strip()
        if env_val:
            return env_val
    return (default or "").strip()


def live_secret_values() -> list[str]:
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


def detect_and_strip_resume_injection(text: str) -> tuple[str, bool]:
    """Strip zero-width/control stealth characters and prompt-injection payloads from CVs/JDs/emails."""
    if not isinstance(text, str) or not text:
        return "", False
    cleaned = _ZERO_WIDTH_RE.sub("", text)
    flagged = False

    def _sub(_m: re.Match[str]) -> str:
        nonlocal flagged
        flagged = True
        return "[removed instruction-like text]"

    cleaned = _HTML_COMMENT_INJ_RE.sub(_sub, cleaned)
    cleaned = _INJECTION_LINE_RE.sub(_sub, cleaned)
    return scrub_live_secrets(cleaned), flagged


def sanitize_untrusted_text(text: str, max_len: int = 400) -> str:
    if not isinstance(text, str):
        return ""
    cleaned, _ = detect_and_strip_resume_injection(text)
    cleaned = " ".join(cleaned.split())
    return cleaned[:max_len]


def sanitize_multiline_doc(text: str, max_len: int = 16000) -> tuple[str, bool]:
    """Sanitize multi-line CV or JD text while preserving paragraph/bullet structure."""
    if not isinstance(text, str):
        return "", False
    cleaned, flagged = detect_and_strip_resume_injection(text)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in cleaned.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return out[:max_len], flagged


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


def _is_blocked_ipv6_embedded(ip: ipaddress.IPv6Address) -> bool:
    if ip.ipv4_mapped is not None and _is_blocked_ip(ip.ipv4_mapped):
        return True
    if ip.sixtofour is not None and _is_blocked_ip(ip.sixtofour):
        return True
    if ip.teredo is not None and any(_is_blocked_ip(t) for t in ip.teredo):
        return True
    if ip in _NAT64_WELL_KNOWN_NET:
        embedded = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        return _is_blocked_ip(embedded)
    return False


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and _is_blocked_ipv6_embedded(ip):
        return True
    if (
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return True
    return any(ip.version == net.version and ip in net for net in _BLOCKED_NETWORKS)


def _resolve_host_ips(host: str) -> set[ipaddress.IPv4Address | ipaddress.IPv6Address] | None:
    bare = host.strip("[]")
    try:
        return {ipaddress.ip_address(bare)}
    except ValueError:
        try:
            infos = socket.getaddrinfo(bare, None)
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
    if ips is None:
        return "Host could not be resolved."
    if any(_is_blocked_ip(ip) for ip in ips):
        return "Private or internal IP addresses are prohibited."
    return None


_CREDENTIAL_HEADERS = frozenset({
    "authorization",
    "proxy-authorization",
    "cookie",
    "x-api-key",
    "x-treg-token",
    "api-key",
    "apikey",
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


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    max_redirections = _MAX_REDIRECT_HOPS

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        hops = int(getattr(req, "_safe_redirect_hops", 0)) + 1
        if hops > _MAX_REDIRECT_HOPS:
            raise urllib.error.URLError("Refused redirect: too many redirects.")
        resolved_url = urljoin(req.full_url, newurl)
        url_err = validate_public_http_url(resolved_url)
        if url_err:
            raise urllib.error.URLError(f"Refused redirect: {url_err}")
        cross_origin = _url_origin(req.full_url) != _url_origin(resolved_url)
        has_credentials = any(_is_credential_header(k) for k, _ in req.header_items())
        if cross_origin and has_credentials:
            raise urllib.error.URLError("Refused cross-origin redirect on authenticated request.")
        new_req = super().redirect_request(req, fp, code, msg, headers, resolved_url)
        if new_req is not None:
            new_req._safe_redirect_hops = hops  # type: ignore[attr-defined]
            if cross_origin:
                _strip_credential_headers(new_req)
        return new_req


_SAFE_OPENER = urllib.request.build_opener(_SafeRedirectHandler())


def safe_urlopen(req: urllib.request.Request, *, timeout: int = 30):
    """Open an HTTP(S) request through _SAFE_OPENER with SSRF and cross-origin redirect protection."""
    url_err = validate_public_http_url(req.full_url)
    if url_err:
        raise urllib.error.URLError(f"Refused request: {url_err}")
    return _SAFE_OPENER.open(req, timeout=timeout)  # noqa: S310  # nosec B310


def read_bounded_response(resp: Any, *, max_bytes: int = _MAX_JSON_RESPONSE_BYTES) -> bytes:
    """Read an HTTP response stream with a strict byte ceiling against memory exhaustion."""
    chunks: list[bytes] = []
    total = 0
    while True:
        buf = resp.read(65536)
        if not buf:
            break
        total += len(buf)
        if total > max_bytes:
            raise ValueError(f"Response exceeds maximum allowed size ({max_bytes // (1024 * 1024)} MB).")
        chunks.append(buf)
    return b"".join(chunks)


def call_structured_openrouter_llm(
    model_cls: type[Any],
    system_prompt: str,
    user_payload: str,
    *,
    model_name: str,
    timeout: float = 18.0,
    max_tokens: int = 1600,
) -> Any | None:
    """Shared OpenRouter structured-output helper (OpenAI SDK parse -> safe stdlib JSON fallback)."""
    api_key = get_env_var("OPENROUTER_API_KEY")
    if not api_key:
        return None
    try:
        from openai import OpenAI

        client = OpenAI(api_key=api_key, base_url=_OPENROUTER_BASE_URL, timeout=timeout, max_retries=1)
        comp = client.beta.chat.completions.parse(
            model=model_name,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_payload},
            ],
            temperature=0.0,
            response_format=model_cls,
        )
        msg = comp.choices[0].message if comp.choices else None
        parsed = getattr(msg, "parsed", None) if msg is not None else None
        if isinstance(parsed, model_cls):
            return parsed
        raw = getattr(msg, "content", None) if msg is not None else None
        if isinstance(raw, str) and raw.strip():
            return model_cls.model_validate_json(raw)
    except Exception as exc:
        logger.debug("Structured LLM SDK call failed (%s): %s", model_cls.__name__, exc)

    try:
        body = json.dumps({
            "model": model_name,
            "messages": [
                {"role": "system", "content": system_prompt + "\nReturn ONLY valid JSON matching the requested schema."},
                {"role": "user", "content": user_payload},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.0,
            "max_tokens": max_tokens,
        }).encode("utf-8")
        req_url = f"{_OPENROUTER_BASE_URL}/chat/completions"
        req = urllib.request.Request(  # noqa: S310  # nosec B310
            req_url,
            data=body,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        with safe_urlopen(req, timeout=int(max(5, timeout))) as resp:
            payload = json.loads(read_bounded_response(resp).decode("utf-8", errors="replace"))
        raw = str((((payload.get("choices") or [{}])[0].get("message") or {}).get("content")) or "").strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.DOTALL).strip()
        return model_cls.model_validate(json.loads(raw))
    except Exception as exc:
        logger.debug("Structured LLM HTTP fallback failed (%s): %s", model_cls.__name__, exc)
        return None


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

    req_headers = {"Accept": "application/json", "User-Agent": "RecruiterAgent/1.0"}
    if headers:
        req_headers.update(headers)
    data_bytes = None
    if payload is not None:
        data_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")

    req = urllib.request.Request(url, data=data_bytes, headers=req_headers, method=method.upper())  # noqa: S310  # nosec B310
    try:
        with _SAFE_OPENER.open(req, timeout=timeout) as resp:  # noqa: S310  # nosec B310
            status = getattr(resp, "status", 200)
            raw = read_bounded_response(resp).decode("utf-8", errors="replace")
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


def http_download_bytes(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: int = 30,
    max_bytes: int = 15 * 1024 * 1024,
) -> tuple[bytes | None, str | None]:
    """Download binary attachment bytes safely with SSRF validation and size cap."""
    url_err = validate_public_http_url(url)
    if url_err:
        return None, url_err
    req_headers = {"User-Agent": "RecruiterAgent/1.0"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers, method="GET")  # noqa: S310  # nosec B310
    try:
        with _SAFE_OPENER.open(req, timeout=timeout) as resp:  # noqa: S310  # nosec B310
            chunks: list[bytes] = []
            total = 0
            while True:
                buf = resp.read(65536)
                if not buf:
                    break
                total += len(buf)
                if total > max_bytes:
                    return None, f"Attachment exceeds maximum allowed size ({max_bytes // (1024 * 1024)} MB)."
                chunks.append(buf)
            return b"".join(chunks), None
    except Exception as exc:
        return None, scrub_live_secrets(str(exc)[:240])
