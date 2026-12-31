#!/usr/bin/env python3
"""Universal, plain-English sign-in helper for Tuik MCP OAuth servers.

Pure stdlib Python 3.10+ implementation of OAuth 2.1 + PKCE (S256) with
RFC 9728 / RFC 8414 discovery, RFC 7591 dynamic client registration,
RFC 8707 resource indicators, and 100% HermesTokenStorage compatibility.

Smart 3-tier sign-in experience:
  Tier 0: Reuse an existing valid sign-in already on this machine (with prompt).
  Tier 1: Local desktop browser sign-in with an automatic local callback server
          (zero copy-paste for both Notion and Upwork on desktop installs).
  Tier 2: Remote server / headless SSH sign-in:
          2a. Temporary self-hosted HTTPS callback via a verified 3-tier tunnel
              cascade (serveo -> localhost.run -> cloudflared) with live HTTP 200
              reachability verification (1-click, zero copy-paste).
          2b. Clean plain-English fallback only when a provider's registration
              policy rejects public HTTPS callbacks (e.g. Upwork on a remote VPS)
              or all tunnel tiers are unreachable.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import html
import http.server
import ipaddress
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

USER_AGENT = "Tuik-Agent/1.0"
DEFAULT_CLIENT_NAME = "Tuik Agent"
DEFAULT_CALLBACK_TIMEOUT_SECONDS = 300
TUNNEL_READY_TIMEOUT_SECONDS = 10.0
MAX_PASTE_ATTEMPTS = 3
_MAX_HTTP_RESPONSE_BYTES = 2 * 1024 * 1024
_MAX_HTTP_REDIRECTS = 5

_SERVEO_URL_RE = re.compile(r"https://[a-zA-Z0-9.-]+\.(?:serveousercontent\.com|serveo\.net)")
_LHR_URL_RE = re.compile(r"https://[a-zA-Z0-9.-]+\.lhr\.life")
_TRYCLOUDFLARE_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")
_SKIP_WORDS = frozenset({"skip", "s", "cancel", "quit", "q", "later"})

_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")
_AUTH_METHOD_NONE = "none"  # noqa: S105
_AUTH_METHOD_POST = "client_secret_post"  # noqa: S105
_TOKEN_TYPE_BEARER = "Bearer"  # noqa: S105


# ── Terminal formatting (matches wizard.py) ──────────────────────────────────────────────────


def _use_color() -> bool:
    return bool(sys.stdout.isatty() and not os.environ.get("NO_COLOR"))


def _use_unicode() -> bool:
    enc = (getattr(sys.stdout, "encoding", None) or "").lower()
    if "utf" in enc:
        return True
    locale_hint = f"{os.environ.get('LC_ALL', '')} {os.environ.get('LANG', '')}".lower()
    return "utf" in locale_hint


def _c(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _use_color() else text


def _dim(text: str) -> str:
    return _c("2", text)


def _green(text: str) -> str:
    return _c("32", text)


def _yellow(text: str) -> str:
    return _c("33", text)


def _cyan(text: str) -> str:
    return _c("36", text)


def _ok_sym() -> str:
    return "✓" if _use_unicode() else "[ok]"


# ── Environment & binary helpers ─────────────────────────────────────────────────────────────


def safe_server_filename(name: str) -> str:
    """Sanitize a server name identically to HermesTokenStorage._safe_filename."""
    return re.sub(r"[^\w\-]", "_", str(name or "")).strip("_")[:128] or "default"


def is_remote_or_headless() -> bool:
    """Return True on SSH sessions or environments without a local graphical display."""
    if any(os.environ.get(var) for var in ("SSH_CLIENT", "SSH_TTY", "SSH_CONNECTION")):
        return True
    if sys.platform in ("darwin", "win32"):
        return False
    return not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def find_ssh_binary() -> str | None:
    """Locate the OpenSSH client binary across PATH and standard system locations."""
    candidates: list[str | None] = [
        shutil.which("ssh"),
        "/usr/bin/ssh",
        "/bin/ssh",
        "/usr/local/bin/ssh",
    ]
    seen: set[str] = set()
    for cand in candidates:
        if not cand or cand in seen:
            continue
        seen.add(cand)
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def find_cloudflared_binary(home_dir: Path | None = None) -> str | None:
    """Locate cloudflared across PATH and standard local/system install locations."""
    candidates: list[str | None] = [shutil.which("cloudflared")]
    if home_dir is not None:
        candidates.append(str(Path(home_dir) / ".local" / "bin" / "cloudflared"))
    candidates.extend([
        str(Path.home() / ".local" / "bin" / "cloudflared"),
        "/usr/local/bin/cloudflared",
        "/opt/homebrew/bin/cloudflared",
    ])
    seen: set[str] = set()
    for cand in candidates:
        if not cand or cand in seen:
            continue
        seen.add(cand)
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def pick_free_loopback_port() -> int:
    """Pick an available ephemeral TCP port on 127.0.0.1."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


# ── HTTP & SSRF-safe request helpers ─────────────────────────────────────────────────────────


def _is_blocked_ip(raw_ip: str) -> bool:
    try:
        ip = ipaddress.ip_address(raw_ip.strip("[]").split("%", 1)[0])
    except ValueError:
        return True
    if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
        return True
    return isinstance(ip, ipaddress.IPv4Address) and ip in _CGNAT_NET


def _is_public_hostname(hostname: str) -> bool:
    host = (hostname or "").strip().strip("[]").lower()
    if not host or host == "localhost" or host.endswith(".localhost"):
        return False
    try:
        ipaddress.ip_address(host.split("%", 1)[0])
        return not _is_blocked_ip(host)
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        return True  # Let actual request fail cleanly if DNS is temporarily unavailable
    return bool(infos) and not any(_is_blocked_ip(str(info[4][0])) for info in infos)


def _validate_endpoint_url(url: str, *, allow_insecure_local: bool = False) -> bool:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").strip()
    if not host or parsed.username is not None or parsed.password is not None:
        return False
    if parsed.scheme == "https" and bool(parsed.netloc):
        return True if allow_insecure_local else _is_public_hostname(host)
    return bool(
        allow_insecure_local
        and parsed.scheme == "http"
        and host in ("127.0.0.1", "localhost")
    )


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Re-validate every redirect hop against the endpoint URL policy."""

    def __init__(self, *, allow_insecure_local: bool = False) -> None:
        self._allow_insecure_local = allow_insecure_local
        self._hops = 0

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        self._hops += 1
        if self._hops > _MAX_HTTP_REDIRECTS:
            raise urllib.error.HTTPError(newurl, code, "Too many redirects", headers, fp)
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        if not _validate_endpoint_url(resolved, allow_insecure_local=self._allow_insecure_local):
            raise urllib.error.HTTPError(resolved, 403, "Blocked redirect target", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, resolved)


def _decode_json_dict(raw_text: str) -> dict[str, Any] | None:
    if not raw_text.strip():
        return None
    try:
        decoded = json.loads(raw_text)
        return decoded if isinstance(decoded, dict) else None
    except ValueError:
        return None


def _encode_request_body(
    req_headers: dict[str, str],
    json_body: dict[str, Any] | None,
    form_body: dict[str, str] | None,
) -> bytes | None:
    if json_body is not None:
        req_headers.setdefault("Content-Type", "application/json")
        return json.dumps(json_body).encode()
    if form_body is not None:
        req_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
        return urllib.parse.urlencode(form_body).encode()
    return None


def _http_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    json_body: dict[str, Any] | None = None,
    form_body: dict[str, str] | None = None,
    timeout: float = 12.0,
    allow_insecure_local: bool = False,
) -> tuple[int | None, dict[str, Any] | None, dict[str, str], str]:
    """Perform a validated stdlib HTTP/HTTPS request and return (status, json_payload, headers, raw_text)."""
    if not _validate_endpoint_url(url, allow_insecure_local=allow_insecure_local):
        return None, None, {}, "invalid_url"

    req_headers: dict[str, str] = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    data = _encode_request_body(req_headers, json_body, form_body)

    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)  # noqa: S310  # nosec B310
    opener = urllib.request.build_opener(_SafeRedirectHandler(allow_insecure_local=allow_insecure_local))
    try:
        with opener.open(req, timeout=timeout) as resp:  # noqa: S310  # nosec B310
            raw = resp.read(_MAX_HTTP_RESPONSE_BYTES).decode("utf-8", errors="replace")
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return int(resp.status), _decode_json_dict(raw), resp_headers, raw
    except urllib.error.HTTPError as exc:
        raw_err = ""
        with contextlib.suppress(OSError, ValueError):
            raw_err = exc.read(_MAX_HTTP_RESPONSE_BYTES).decode("utf-8", errors="replace")
        resp_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        return int(exc.code), _decode_json_dict(raw_err), resp_headers, raw_err
    except Exception as exc:
        return None, None, {}, type(exc).__name__


# ── OAuth 2.1 Discovery, PKCE, DCR & Token Exchange ──────────────────────────────────────────


def _extract_prm_url_from_www_auth(header_val: str) -> str | None:
    if not header_val:
        return None
    match = re.search(r'resource_metadata="([^"]+)"', header_val)
    return match.group(1).strip() if match else None


def _fetch_prm_url(prm_url: str, *, timeout: float, allow_insecure_local: bool) -> dict[str, Any] | None:
    status, payload, _, _ = _http_request(prm_url, timeout=timeout, allow_insecure_local=allow_insecure_local)
    if status == 200 and isinstance(payload, dict) and payload.get("authorization_servers"):
        return payload
    return None


def _discover_prm(
    server_url: str,
    origin: str,
    path: str,
    *,
    timeout: float,
    allow_insecure_local: bool,
) -> dict[str, Any] | None:
    candidates = ([f"{origin}/.well-known/oauth-protected-resource{path}"] if path else []) + [
        f"{origin}/.well-known/oauth-protected-resource"
    ]
    for prm_url in candidates:
        prm = _fetch_prm_url(prm_url, timeout=timeout, allow_insecure_local=allow_insecure_local)
        if prm is not None:
            return prm

    _, _, probe_headers, _ = _http_request(server_url, timeout=timeout, allow_insecure_local=allow_insecure_local)
    hinted_url = _extract_prm_url_from_www_auth(probe_headers.get("www-authenticate", ""))
    if hinted_url and hinted_url not in candidates:
        return _fetch_prm_url(hinted_url, timeout=timeout, allow_insecure_local=allow_insecure_local)
    return None


def _extract_auth_servers(
    prm: dict[str, Any] | None,
    origin: str,
    *,
    allow_insecure_local: bool,
) -> list[str]:
    servers: list[str] = []
    raw_list = prm.get("authorization_servers") if isinstance(prm, dict) else None
    if isinstance(raw_list, list):
        for raw_as in raw_list:
            if isinstance(raw_as, str) and _validate_endpoint_url(raw_as, allow_insecure_local=allow_insecure_local):
                servers.append(raw_as.rstrip("/"))
    return servers or [origin]


def _as_metadata_urls(as_base: str) -> list[str]:
    as_parsed = urllib.parse.urlparse(as_base)
    as_origin = f"{as_parsed.scheme}://{as_parsed.netloc}"
    as_path = as_parsed.path.rstrip("/")
    if as_path:
        return [
            f"{as_origin}/.well-known/oauth-authorization-server{as_path}",
            f"{as_origin}/.well-known/openid-configuration{as_path}",
            f"{as_origin}{as_path}/.well-known/openid-configuration",
        ]
    return [
        f"{as_origin}/.well-known/oauth-authorization-server",
        f"{as_origin}/.well-known/openid-configuration",
    ]


def _valid_optional_endpoint(raw: Any, *, allow_insecure_local: bool) -> str | None:
    cleaned = str(raw).strip() if isinstance(raw, str) else ""
    if cleaned and _validate_endpoint_url(cleaned, allow_insecure_local=allow_insecure_local):
        return cleaned
    return None


def _parse_as_metadata_payload(
    payload: dict[str, Any],
    *,
    as_base: str,
    resource_url: str,
    allow_insecure_local: bool,
) -> dict[str, Any] | None:
    auth_ep = _valid_optional_endpoint(payload.get("authorization_endpoint"), allow_insecure_local=allow_insecure_local)
    token_ep = _valid_optional_endpoint(payload.get("token_endpoint"), allow_insecure_local=allow_insecure_local)
    if not (auth_ep and token_ep):
        return None
    return {
        "metadata": payload,
        "authorization_endpoint": auth_ep,
        "token_endpoint": token_ep,
        "registration_endpoint": _valid_optional_endpoint(
            payload.get("registration_endpoint"), allow_insecure_local=allow_insecure_local
        ),
        "issuer": str(payload.get("issuer") or as_base).strip(),
        "as_base_url": as_base,
        "resource": resource_url,
    }


def discover_oauth_metadata(
    server_url: str,
    *,
    timeout: float = 12.0,
    allow_insecure_local: bool = False,
) -> dict[str, Any]:
    """Discover OAuth Protected Resource + Authorization Server metadata for an MCP server."""
    parsed = urllib.parse.urlparse(server_url)
    if not _validate_endpoint_url(server_url, allow_insecure_local=allow_insecure_local):
        raise ValueError(f"Unsupported server URL: {server_url}")

    origin = f"{parsed.scheme}://{parsed.netloc}"
    path = parsed.path.rstrip("/")
    prm = _discover_prm(server_url, origin, path, timeout=timeout, allow_insecure_local=allow_insecure_local)
    auth_servers = _extract_auth_servers(prm, origin, allow_insecure_local=allow_insecure_local)
    resource_url = str((prm or {}).get("resource") or server_url)

    for as_base in auth_servers:
        for meta_url in _as_metadata_urls(as_base):
            status, payload, _, _ = _http_request(meta_url, timeout=timeout, allow_insecure_local=allow_insecure_local)
            if status != 200 or not isinstance(payload, dict):
                continue
            parsed_meta = _parse_as_metadata_payload(
                payload,
                as_base=as_base,
                resource_url=resource_url,
                allow_insecure_local=allow_insecure_local,
            )
            if parsed_meta is not None:
                return parsed_meta

    raise RuntimeError(f"Could not discover authorization server metadata for {server_url}")


def generate_pkce_pair() -> tuple[str, str]:
    """Generate RFC 7636 PKCE (code_verifier, S256 code_challenge)."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _normalize_client_auth_method(client_doc: dict[str, Any]) -> None:
    auth_method = client_doc.get("token_endpoint_auth_method")
    if client_doc.get("client_secret") and auth_method in (None, "", _AUTH_METHOD_NONE):
        client_doc["token_endpoint_auth_method"] = _AUTH_METHOD_POST
    elif not auth_method:
        client_doc["token_endpoint_auth_method"] = _AUTH_METHOD_NONE


def register_oauth_client(
    registration_endpoint: str,
    redirect_uri: str,
    *,
    issuer: str,
    client_name: str = DEFAULT_CLIENT_NAME,
    timeout: float = 12.0,
    allow_insecure_local: bool = False,
) -> tuple[bool, dict[str, Any], int | None, str]:
    """Register a public client via RFC 7591 Dynamic Client Registration."""
    payload = {
        "client_name": client_name,
        "redirect_uris": [redirect_uri],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": _AUTH_METHOD_NONE,
    }
    status, resp, _, raw = _http_request(
        registration_endpoint,
        method="POST",
        json_body=payload,
        timeout=timeout,
        allow_insecure_local=allow_insecure_local,
    )
    if status in (200, 201) and isinstance(resp, dict) and resp.get("client_id"):
        client_info = dict(resp)
        client_info.setdefault("client_name", client_name)
        client_info.setdefault("redirect_uris", [redirect_uri])
        client_info.setdefault("grant_types", ["authorization_code", "refresh_token"])
        client_info.setdefault("response_types", ["code"])
        _normalize_client_auth_method(client_info)
        client_info["issuer"] = issuer
        return True, client_info, status, ""

    err_code = str(resp.get("error") or resp.get("error_description") or "") if isinstance(resp, dict) else raw[:120]
    return False, {}, status, err_code


def build_authorization_url(
    authorization_endpoint: str,
    *,
    client_id: str,
    redirect_uri: str,
    code_challenge: str,
    state: str,
    resource: str,
    scope: str | None = None,
) -> str:
    """Build an OAuth 2.1 + S256 + RFC 8707 authorization URL safely."""
    parts = urllib.parse.urlsplit(authorization_endpoint)
    existing = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
    params: list[tuple[str, str]] = [
        ("response_type", "code"),
        ("client_id", client_id),
        ("redirect_uri", redirect_uri),
        ("state", state),
        ("code_challenge", code_challenge),
        ("code_challenge_method", "S256"),
        ("resource", resource),
    ]
    if scope:
        params.append(("scope", scope))
    replaced = {k for k, _ in params}
    merged = [(k, v) for k, v in existing if k not in replaced] + params
    return urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(merged), parts.fragment)
    )


def _apply_client_auth(client_info: dict[str, Any], form: dict[str, str], headers: dict[str, str]) -> None:
    client_id = str(client_info.get("client_id") or "")
    client_secret = str(client_info.get("client_secret") or "")
    if not client_secret:
        return
    auth_method = str(client_info.get("token_endpoint_auth_method") or _AUTH_METHOD_NONE)
    if auth_method == "client_secret_basic":
        encoded_id = urllib.parse.quote(client_id, safe="")
        encoded_secret = urllib.parse.quote(client_secret, safe="")
        basic = base64.b64encode(f"{encoded_id}:{encoded_secret}".encode()).decode("ascii")
        headers["Authorization"] = f"Basic {basic}"
    else:
        form["client_secret"] = client_secret


def _normalize_token_doc(resp: dict[str, Any], *, stamp_expires_at: bool = False) -> dict[str, Any]:
    token_doc = dict(resp)
    raw_type = token_doc.get("token_type")
    if not isinstance(raw_type, str) or not raw_type.strip() or raw_type.strip().lower() == "bearer":
        token_doc["token_type"] = _TOKEN_TYPE_BEARER
    expires_in = token_doc.get("expires_in")
    if expires_in is not None and not isinstance(expires_in, bool):
        try:
            exp_int = int(expires_in)
            token_doc["expires_in"] = exp_int
            if stamp_expires_at:
                token_doc["expires_at"] = time.time() + exp_int
        except (TypeError, ValueError):
            if not stamp_expires_at:
                token_doc.pop("expires_in", None)
    return token_doc


def exchange_authorization_code(
    token_endpoint: str,
    *,
    code: str,
    redirect_uri: str,
    client_info: dict[str, Any],
    code_verifier: str,
    resource: str,
    timeout: float = 15.0,
    allow_insecure_local: bool = False,
) -> tuple[bool, dict[str, Any], str]:
    """Exchange an authorization code + verifier for access/refresh tokens."""
    form: dict[str, str] = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": str(client_info.get("client_id") or ""),
        "code_verifier": code_verifier,
        "resource": resource,
    }
    headers: dict[str, str] = {}
    _apply_client_auth(client_info, form, headers)

    status, resp, _, raw = _http_request(
        token_endpoint,
        method="POST",
        headers=headers,
        form_body=form,
        timeout=timeout,
        allow_insecure_local=allow_insecure_local,
    )
    if status == 200 and isinstance(resp, dict) and isinstance(resp.get("access_token"), str) and resp["access_token"]:
        return True, _normalize_token_doc(resp, stamp_expires_at=False), ""

    detail = (
        str(resp.get("error_description") or resp.get("error") or "")
        if isinstance(resp, dict)
        else raw[:160]
    )
    return False, {}, detail or f"status_{status}"


# ── HermesTokenStorage-compatible atomic persistence & Tier 0 reuse ──────────────────────────


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    """Atomically write JSON with owner-only permissions inside a private parent directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.tmp.", dir=str(path.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, default=str)
            fh.write("\n")
        os.replace(tmp_name, path)
        os.chmod(path, 0o600)
    except Exception:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def _read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        decoded = json.loads(path.read_text(encoding="utf-8"))
        return decoded if isinstance(decoded, dict) else None
    except (OSError, ValueError):
        return None


def save_hermes_oauth_state(
    profile_dir: Path,
    server_name: str,
    *,
    client_info: dict[str, Any],
    oauth_metadata: dict[str, Any],
    as_base_url: str,
    issuer: str,
    token_data: dict[str, Any],
) -> tuple[Path, Path, Path]:
    """Write 100% HermesTokenStorage-compatible files into <profile_dir>/mcp-tokens/."""
    safe_name = safe_server_filename(server_name)
    token_dir = Path(profile_dir) / "mcp-tokens"
    token_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(token_dir, 0o700)

    client_doc = dict(client_info)
    client_doc.setdefault("grant_types", ["authorization_code", "refresh_token"])
    client_doc.setdefault("response_types", ["code"])
    _normalize_client_auth_method(client_doc)
    client_doc.setdefault("issuer", issuer)

    meta_doc = dict(oauth_metadata)
    meta_doc["hermes_server"] = str(as_base_url)

    tok_doc = _normalize_token_doc(token_data, stamp_expires_at=True)
    tok_doc["hermes_issuer"] = str(issuer)

    client_path = token_dir / f"{safe_name}.client.json"
    meta_path = token_dir / f"{safe_name}.meta.json"
    token_path = token_dir / f"{safe_name}.json"

    _write_json_atomic(client_path, client_doc)
    _write_json_atomic(meta_path, meta_doc)
    _write_json_atomic(token_path, tok_doc)
    return client_path, meta_path, token_path


def _token_is_fresh(token_path: Path, tok: dict[str, Any]) -> bool:
    now = time.time()
    expires_at = tok.get("expires_at")
    if isinstance(expires_at, (int, float)) and not isinstance(expires_at, bool):
        return float(expires_at) > now + 60.0
    expires_in = tok.get("expires_in")
    if isinstance(expires_in, (int, float)) and not isinstance(expires_in, bool):
        try:
            return (token_path.stat().st_mtime + float(expires_in)) > now + 60.0
        except OSError:
            return False
    return True


def _is_usable_token_bundle(token_dir: Path, safe_name: str) -> bool:
    """Return True if <token_dir>/<safe_name>.json holds a valid or refreshable sign-in."""
    token_path = token_dir / f"{safe_name}.json"
    tok = _read_json_dict(token_path)
    if not tok or not isinstance(tok.get("access_token"), str) or not tok["access_token"].strip():
        return False
    if _token_is_fresh(token_path, tok):
        return True
    refresh = tok.get("refresh_token")
    if not (isinstance(refresh, str) and refresh.strip()):
        return False
    client = _read_json_dict(token_dir / f"{safe_name}.client.json")
    return bool(client and isinstance(client.get("client_id"), str) and client["client_id"].strip())


def has_valid_signin(profile_dir: Path, server_name: str) -> bool:
    """Return True when profile_dir already contains a valid or refreshable sign-in for server_name."""
    return _is_usable_token_bundle(Path(profile_dir) / "mcp-tokens", safe_server_filename(server_name))


def _sibling_token_dirs(home_dir: Path, safe_name: str) -> list[Path]:
    profiles_root = Path(home_dir) / ".hermes" / "profiles"
    if not profiles_root.is_dir():
        return []
    found: list[tuple[float, Path]] = []
    for entry in profiles_root.iterdir():
        tok_dir = entry / "mcp-tokens"
        tok_file = tok_dir / f"{safe_name}.json"
        if not tok_file.is_file():
            continue
        try:
            mtime = tok_file.stat().st_mtime
        except OSError:
            mtime = 0.0
        found.append((mtime, tok_dir))
    found.sort(key=lambda item: item[0], reverse=True)
    return [d for _, d in found]


def find_reusable_signin(
    server_name: str,
    *,
    profile_dir: Path,
    home_dir: Path,
) -> Path | None:
    """Find an existing valid sign-in directory under home_dir (excluding profile_dir)."""
    safe_name = safe_server_filename(server_name)
    target_dir = (Path(profile_dir) / "mcp-tokens").resolve()
    candidates: list[Path] = []
    root_tokens = Path(home_dir) / ".hermes" / "mcp-tokens"
    if root_tokens.is_dir():
        candidates.append(root_tokens)
    candidates.extend(_sibling_token_dirs(home_dir, safe_name))

    seen: set[Path] = {target_dir}
    for cand in candidates:
        try:
            resolved = cand.resolve()
        except OSError:
            continue
        if resolved in seen:
            continue
        seen.add(resolved)
        if _is_usable_token_bundle(cand, safe_name):
            return cand
    return None


def copy_hermes_oauth_state(
    src_token_dir: Path,
    dest_profile_dir: Path,
    server_name: str,
) -> bool:
    """Atomically copy <server>.client.json, .meta.json, and .json privately."""
    safe_name = safe_server_filename(server_name)
    dest_dir = Path(dest_profile_dir) / "mcp-tokens"
    dest_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(dest_dir, 0o700)

    if not _read_json_dict(Path(src_token_dir) / f"{safe_name}.json"):
        return False

    for suffix in (".client.json", ".meta.json", ".json"):
        doc = _read_json_dict(Path(src_token_dir) / f"{safe_name}{suffix}")
        if doc is not None:
            _write_json_atomic(dest_dir / f"{safe_name}{suffix}", doc)
    return True


# ── Callback HTML page & local HTTP listener ─────────────────────────────────────────────────


def render_callback_html(
    provider_label: str,
    *,
    success: bool = True,
    message: str | None = None,
) -> str:
    """Render a sleek dark Tuik confirmation page for browser sign-in callbacks."""
    safe_provider = html.escape(provider_label)
    body = html.escape(message or "You can close this tab and return to your terminal.")
    if success:
        title = f"{safe_provider} connected"
        heading = f"✓ {safe_provider} connected!"
        accent = "#22c55e"
        badge_bg = "rgba(34, 197, 94, 0.14)"
        badge_border = "rgba(34, 197, 94, 0.35)"
        icon = "✓"
    else:
        title = f"{safe_provider} sign-in"
        heading = f"{safe_provider} sign-in was not completed"
        accent = "#f59e0b"
        badge_bg = "rgba(245, 158, 11, 0.14)"
        badge_border = "rgba(245, 158, 11, 0.35)"
        icon = "!"

    return (
        "<!doctype html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"  <title>{title} - Tuik</title>\n"
        "  <style>\n"
        "    * { box-sizing: border-box; margin: 0; padding: 0; }\n"
        "    body {\n"
        "      min-height: 100vh;\n"
        "      display: flex;\n"
        "      align-items: center;\n"
        "      justify-content: center;\n"
        "      padding: 24px;\n"
        "      background: radial-gradient(circle at top, #151e30 0%, #0a0e17 65%);\n"
        "      color: #f3f4f6;\n"
        "      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;\n"
        "    }\n"
        "    .card {\n"
        "      width: 100%;\n"
        "      max-width: 440px;\n"
        "      background: #111827;\n"
        "      border: 1px solid rgba(255, 255, 255, 0.08);\n"
        "      border-radius: 18px;\n"
        "      padding: 36px 28px;\n"
        "      text-align: center;\n"
        "      box-shadow: 0 24px 60px rgba(0, 0, 0, 0.45);\n"
        "    }\n"
        "    .brand {\n"
        "      font-size: 12px;\n"
        "      letter-spacing: 0.14em;\n"
        "      text-transform: uppercase;\n"
        "      color: #9ca3af;\n"
        "      margin-bottom: 20px;\n"
        "    }\n"
        "    .badge {\n"
        "      width: 60px;\n"
        "      height: 60px;\n"
        "      margin: 0 auto 20px;\n"
        "      border-radius: 999px;\n"
        f"      background: {badge_bg};\n"
        f"      border: 1px solid {badge_border};\n"
        f"      color: {accent};\n"
        "      display: flex;\n"
        "      align-items: center;\n"
        "      justify-content: center;\n"
        "      font-size: 28px;\n"
        "      font-weight: 700;\n"
        "    }\n"
        "    h1 {\n"
        "      font-size: 22px;\n"
        "      font-weight: 600;\n"
        "      line-height: 1.3;\n"
        "      margin-bottom: 10px;\n"
        "      color: #f9fafb;\n"
        "    }\n"
        "    p {\n"
        "      font-size: 15px;\n"
        "      line-height: 1.55;\n"
        "      color: #9ca3af;\n"
        "    }\n"
        "  </style>\n"
        "</head>\n"
        "<body>\n"
        '  <main class="card">\n'
        '    <div class="brand">Tuik Agent</div>\n'
        f'    <div class="badge">{icon}</div>\n'
        f"    <h1>{heading}</h1>\n"
        f"    <p>{body}</p>\n"
        "  </main>\n"
        "</body>\n"
        "</html>\n"
    )


class _CallbackServer:
    """Ephemeral 127.0.0.1 HTTP server serving /_health and capturing a single /callback response."""

    def __init__(self, provider_label: str) -> None:
        self.provider_label = provider_label
        self.expected_state: str = ""
        self.expected_issuer: str = ""
        self.code: str | None = None
        self.error: str | None = None
        self._done = threading.Event()
        self._lock = threading.Lock()
        self._server: http.server.ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.port: int = 0

    def _record_result(self, *, code: str | None = None, error: str | None = None) -> None:
        with self._lock:
            if not self._done.is_set():
                if code is not None:
                    self.code = code
                if error is not None:
                    self.error = error
                self._done.set()

    def _matches_expected(self, code: str, state: str, iss: str) -> bool:
        if not (code and state and self.expected_state):
            return False
        if not hmac.compare_digest(state, self.expected_state):
            return False
        return not (iss and self.expected_issuer) or iss.rstrip("/") == self.expected_issuer.rstrip("/")

    def _evaluate_callback(self, query: str) -> tuple[int, str]:
        qs = urllib.parse.parse_qs(query, keep_blank_values=False)
        err = (qs.get("error") or [""])[0].strip()
        if err:
            self._record_result(error=err)
            return 200, render_callback_html(
                self.provider_label,
                success=False,
                message="Sign-in was cancelled. You can close this tab and return to your terminal.",
            )

        code = (qs.get("code") or [""])[0].strip()
        state = (qs.get("state") or [""])[0].strip()
        iss = (qs.get("iss") or [""])[0].strip()
        if self._matches_expected(code, state, iss):
            self._record_result(code=code)
            return 200, render_callback_html(self.provider_label, success=True)

        return 400, render_callback_html(
            self.provider_label,
            success=False,
            message="This sign-in link is no longer valid. You can close this tab and return to your terminal.",
        )

    def start(self) -> int:
        parent = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                del format, args
                return

            def do_GET(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlsplit(self.path)
                clean_path = parsed.path.rstrip("/")
                if clean_path == "/_health":
                    body = b'{"ok":true}'
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(body)
                    return

                if clean_path != "/callback":
                    self.send_response(204)
                    self.end_headers()
                    return

                status_code, page = parent._evaluate_callback(parsed.query)
                self._send_html(status_code, page)

            def _send_html(self, status_code: int, body: str) -> None:
                encoded = body.encode()
                self.send_response(status_code)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(encoded)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Frame-Options", "DENY")
                self.end_headers()
                self.wfile.write(encoded)

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.port = int(self._server.server_address[1])
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            kwargs={"poll_interval": 0.2},
            daemon=True,
        )
        self._thread.start()
        return self.port

    def arm(self, *, expected_state: str, expected_issuer: str = "") -> None:
        with self._lock:
            self.expected_state = expected_state
            self.expected_issuer = expected_issuer
            self.code = None
            self.error = None
            self._done.clear()

    def wait(self, timeout_seconds: float = DEFAULT_CALLBACK_TIMEOUT_SECONDS) -> tuple[str | None, str | None]:
        deadline = time.monotonic() + max(1.0, float(timeout_seconds))
        while time.monotonic() < deadline:
            remaining = min(0.5, max(0.05, deadline - time.monotonic()))
            if self._done.wait(timeout=remaining):
                with self._lock:
                    return self.code, self.error
        return None, "timeout"

    def close(self) -> None:
        srv = self._server
        self._server = None
        if srv is not None:
            with contextlib.suppress(OSError, RuntimeError):
                srv.shutdown()
            with contextlib.suppress(OSError, RuntimeError):
                srv.server_close()
        if self._thread is not None:
            with contextlib.suppress(RuntimeError):
                self._thread.join(timeout=2.0)
            self._thread = None


# ── Verified 3-tier self-hosted HTTPS tunnel cascade (Tier 2a) ───────────────────────────────


def _verify_tunnel_health(public_base: str, proc: subprocess.Popen[str], probe_seconds: float) -> bool:
    """Confirm the minted public HTTPS tunnel responds 200 {"ok": true} on /_health."""
    health_url = f"{public_base.rstrip('/')}/_health"
    deadline = time.monotonic() + max(1.5, float(probe_seconds))
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return False
        remaining = max(0.5, deadline - time.monotonic())
        status, payload, _, _ = _http_request(health_url, timeout=min(2.5, remaining))
        if status == 200 and isinstance(payload, dict) and payload.get("ok") is True:
            return True
        if proc.poll() is not None:
            return False
        time.sleep(min(0.25, max(0.0, deadline - time.monotonic())))
    return False


class _TempHttpsTunnel:
    """Short-lived self-hosted HTTPS tunnel with live HTTP 200 verification and clean shutdown."""

    def __init__(
        self,
        provider: str,
        cmd: list[str],
        url_re: re.Pattern[str],
        *,
        ready_marker: str = "",
    ) -> None:
        self.provider = provider
        self.cmd = cmd
        self.url_re = url_re
        self.ready_marker = ready_marker
        self._proc: subprocess.Popen[str] | None = None
        self._reader_thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._exited = threading.Event()
        self._lock = threading.Lock()
        self.public_url: str | None = None
        self._marker_seen: bool = False

    def start(self, *, mint_seconds: float = 7.0, probe_seconds: float = 4.0) -> str | None:
        try:
            self._proc = subprocess.Popen(  # noqa: S603
                self.cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                bufsize=1,
                start_new_session=True,
                close_fds=True,
            )
        except OSError:
            self._proc = None
            return None

        self._reader_thread = threading.Thread(target=self._drain_output, daemon=True)
        self._reader_thread.start()

        public_url = self._wait_for_url(mint_seconds)
        if public_url and self._proc is not None and _verify_tunnel_health(public_url, self._proc, probe_seconds):
            return public_url

        self.close()
        return None

    def _wait_for_url(self, mint_seconds: float) -> str | None:
        deadline = time.monotonic() + max(2.0, float(mint_seconds))
        marker_deadline = 0.0
        while time.monotonic() < deadline:
            if self._ready.wait(timeout=min(0.2, max(0.05, deadline - time.monotonic()))):
                with self._lock:
                    return self.public_url
            with self._lock:
                url = self.public_url
            if url and self.ready_marker:
                if not marker_deadline:
                    marker_deadline = min(deadline, time.monotonic() + 2.5)
                if time.monotonic() >= marker_deadline:
                    return url
            if self._exited.is_set():
                break
        with self._lock:
            return self.public_url if self._proc is not None and self._proc.poll() is None else None

    def _process_output_line(self, line: str) -> None:
        with self._lock:
            if not self.public_url:
                match = self.url_re.search(line)
                if match:
                    self.public_url = match.group(0).rstrip("/")
            if self.ready_marker and self.ready_marker in line:
                self._marker_seen = True
            if self.public_url and (not self.ready_marker or self._marker_seen):
                self._ready.set()

    def _drain_output(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            self._exited.set()
            return
        try:
            for line in proc.stdout:
                self._process_output_line(line)
        except (OSError, ValueError):
            pass
        finally:
            self._exited.set()

    def close(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is not None:
            self._terminate_process(proc)
        if self._reader_thread is not None:
            with contextlib.suppress(RuntimeError):
                self._reader_thread.join(timeout=1.5)
            self._reader_thread = None

    @staticmethod
    def _terminate_process(proc: subprocess.Popen[str]) -> None:
        try:
            if proc.poll() is None:
                with contextlib.suppress(OSError, ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGTERM)
                with contextlib.suppress(OSError):
                    proc.terminate()
                try:
                    proc.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    with contextlib.suppress(OSError, ProcessLookupError):
                        os.killpg(proc.pid, signal.SIGKILL)
                    with contextlib.suppress(OSError):
                        proc.kill()
                    with contextlib.suppress(subprocess.SubprocessError, OSError):
                        proc.wait(timeout=2.0)
            else:
                with contextlib.suppress(subprocess.SubprocessError, OSError):
                    proc.wait(timeout=1.0)
        finally:
            if proc.stdout is not None:
                with contextlib.suppress(OSError):
                    proc.stdout.close()


def _build_tunnel_tiers(local_port: int, home_dir: Path) -> list[tuple[str, list[str], re.Pattern[str], float, float, str]]:
    """Return ordered self-hosted HTTPS tunnel tiers: serveo -> localhost.run -> cloudflared."""
    tiers: list[tuple[str, list[str], re.Pattern[str], float, float, str]] = []
    ssh_bin = find_ssh_binary()
    if ssh_bin:
        common_ssh = [
            ssh_bin,
            "-T",
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=3",
            "-o", "ExitOnForwardFailure=yes",
            "-o", "ConnectTimeout=8",
        ]
        tiers.append((
            "serveo",
            [*common_ssh, "-o", "BatchMode=no", "-R", f"80:127.0.0.1:{local_port}", "serveo.net"],
            _SERVEO_URL_RE,
            6.0,
            4.0,
            "",
        ))
        tiers.append((
            "localhost.run",
            [*common_ssh, "-o", "IdentitiesOnly=yes", "-R", f"80:127.0.0.1:{local_port}", "nokey@localhost.run", "--", "--output", "json"],
            _LHR_URL_RE,
            7.0,
            4.0,
            "",
        ))

    cf_bin = find_cloudflared_binary(home_dir)
    if cf_bin:
        tiers.append((
            "cloudflared",
            [cf_bin, "tunnel", "--url", f"http://127.0.0.1:{local_port}", "--no-autoupdate"],
            _TRYCLOUDFLARE_RE,
            TUNNEL_READY_TIMEOUT_SECONDS,
            6.0,
            "Registered tunnel connection",
        ))
    return tiers


def _acquire_verified_tunnel(local_port: int, home_dir: Path) -> tuple[_TempHttpsTunnel | None, str | None]:
    """Start the first live-verified HTTPS tunnel across serveo -> localhost.run -> cloudflared."""
    for provider, cmd, url_re, mint_sec, probe_sec, marker in _build_tunnel_tiers(local_port, home_dir):
        tunnel = _TempHttpsTunnel(provider, cmd, url_re, ready_marker=marker)
        public_base = tunnel.start(mint_seconds=mint_sec, probe_seconds=probe_sec)
        if public_base:
            return tunnel, public_base
    return None, None


# ── Callback URL paste parser (Tier 2b) ──────────────────────────────────────────────────────


def _extract_callback_query(cleaned: str) -> str:
    if "://" in cleaned:
        parsed = urllib.parse.urlsplit(cleaned)
        if parsed.query:
            return parsed.query
        if parsed.fragment and ("code=" in parsed.fragment or "error=" in parsed.fragment):
            return parsed.fragment
        return ""
    if cleaned.startswith("?"):
        return cleaned[1:]
    if "?" in cleaned:
        return cleaned.split("?", 1)[1]
    if "code=" in cleaned or "error=" in cleaned:
        return cleaned
    return ""


def parse_callback_input(raw_text: str) -> dict[str, str]:
    """Parse a pasted full callback URL or bare query string into code/state/error/iss."""
    cleaned = re.sub(r"[\r\n]+", "", (raw_text or "").strip().strip("`\"'<>")).strip()
    if not cleaned:
        return {}
    query = _extract_callback_query(cleaned)
    if not query:
        return {}
    query = query.split("#", 1)[0]
    params = urllib.parse.parse_qs(query, keep_blank_values=False)
    return {
        key: vals[0].strip()
        for key in ("code", "state", "error", "error_description", "iss")
        if (vals := params.get(key)) and vals[0].strip()
    }


# ── Main 3-tier orchestrator ─────────────────────────────────────────────────────────────────


def _finish_code_exchange_and_save(
    *,
    provider_label: str,
    server_name: str,
    profile_dir: Path,
    discovery: dict[str, Any],
    client_info: dict[str, Any],
    code: str,
    redirect_uri: str,
    code_verifier: str,
    allow_insecure_local: bool = False,
) -> bool:
    ok_tok, token_doc, _ = exchange_authorization_code(
        discovery["token_endpoint"],
        code=code,
        redirect_uri=redirect_uri,
        client_info=client_info,
        code_verifier=code_verifier,
        resource=discovery["resource"],
        allow_insecure_local=allow_insecure_local,
    )
    if not ok_tok:
        print(_yellow(f"    Could not finish connecting {provider_label}. Please try again in a moment."))
        return False

    save_hermes_oauth_state(
        profile_dir=Path(profile_dir),
        server_name=server_name,
        client_info=client_info,
        oauth_metadata=discovery["metadata"],
        as_base_url=discovery["as_base_url"],
        issuer=discovery["issuer"],
        token_data=token_doc,
    )
    print(_green(f"    {_ok_sym()} {provider_label} connected!"))
    return True


def _await_callback_and_finish(
    *,
    server: _CallbackServer,
    provider_label: str,
    server_name: str,
    profile_dir: Path,
    discovery: dict[str, Any],
    client_info: dict[str, Any],
    redirect_uri: str,
    code_verifier: str,
    timeout_seconds: int,
    allow_insecure_local: bool,
) -> bool:
    try:
        code, err = server.wait(timeout_seconds=timeout_seconds)
    except KeyboardInterrupt:
        print(_yellow(f"\n    Cancelled {provider_label} sign-in for now. You can connect anytime later."))
        return False

    if err == "timeout":
        print(_yellow(f"    Timed out waiting for approval. You can try connecting {provider_label} again anytime."))
        return False
    if err or not code:
        print(_yellow(f"    {provider_label} sign-in was cancelled. You can connect anytime later."))
        return False

    return _finish_code_exchange_and_save(
        provider_label=provider_label,
        server_name=server_name,
        profile_dir=profile_dir,
        discovery=discovery,
        client_info=client_info,
        code=code,
        redirect_uri=redirect_uri,
        code_verifier=code_verifier,
        allow_insecure_local=allow_insecure_local,
    )


def _run_local_desktop_flow(
    *,
    provider_label: str,
    server_name: str,
    profile_dir: Path,
    discovery: dict[str, Any],
    client_name: str = DEFAULT_CLIENT_NAME,
    timeout_seconds: int = DEFAULT_CALLBACK_TIMEOUT_SECONDS,
    allow_insecure_local: bool = False,
) -> bool:
    reg_ep = discovery.get("registration_endpoint")
    if not reg_ep:
        print(_yellow(f"    Could not start {provider_label} sign-in right now. You can try again later."))
        return False

    server = _CallbackServer(provider_label)
    try:
        port = server.start()
        redirect_uri = f"http://127.0.0.1:{port}/callback"
        ok_reg, client_info, _, _ = register_oauth_client(
            reg_ep,
            redirect_uri,
            issuer=discovery["issuer"],
            client_name=client_name,
            allow_insecure_local=allow_insecure_local,
        )
        if not ok_reg:
            print(_yellow(f"    Could not start {provider_label} sign-in right now. You can try again later."))
            return False

        code_verifier, code_challenge = generate_pkce_pair()
        state = secrets.token_urlsafe(32)
        server.arm(expected_state=state, expected_issuer=discovery["issuer"])
        auth_url = build_authorization_url(
            discovery["authorization_endpoint"],
            client_id=str(client_info["client_id"]),
            redirect_uri=redirect_uri,
            code_challenge=code_challenge,
            state=state,
            resource=discovery["resource"],
        )

        print(f"    Opening {provider_label} in your browser... Click Approve to finish.")
        print(_dim("    If your browser did not open automatically, open this link:"))
        print(f"      {_cyan(auth_url)}")
        with contextlib.suppress(OSError, webbrowser.Error):
            webbrowser.open(auth_url)

        return _await_callback_and_finish(
            server=server,
            provider_label=provider_label,
            server_name=server_name,
            profile_dir=profile_dir,
            discovery=discovery,
            client_info=client_info,
            redirect_uri=redirect_uri,
            code_verifier=code_verifier,
            timeout_seconds=timeout_seconds,
            allow_insecure_local=allow_insecure_local,
        )
    finally:
        server.close()


def _try_remote_tunnel_flow(
    *,
    provider_label: str,
    server_name: str,
    profile_dir: Path,
    home_dir: Path,
    discovery: dict[str, Any],
    client_name: str = DEFAULT_CLIENT_NAME,
    timeout_seconds: int = DEFAULT_CALLBACK_TIMEOUT_SECONDS,
    allow_insecure_local: bool = False,
) -> tuple[bool, bool]:
    """Attempt Tier 2a zero-copy-paste HTTPS callback via serveo -> localhost.run -> cloudflared.

    Returns (handled, connected):
      - (False, False): tunnel unavailable or provider rejected public HTTPS callbacks; fall back to Tier 2b.
      - (True, True): connected cleanly via 1-click browser approve.
      - (True, False): user cancelled/timed out or exchange failed after link was displayed.
    """
    reg_ep = discovery.get("registration_endpoint")
    if not reg_ep:
        return False, False

    server = _CallbackServer(provider_label)
    tunnel: _TempHttpsTunnel | None = None
    try:
        port = server.start()
        tunnel, public_base = _acquire_verified_tunnel(port, home_dir)
        if not public_base:
            return False, False

        redirect_uri = f"{public_base}/callback"
        ok_reg, client_info, _, _ = register_oauth_client(
            reg_ep,
            redirect_uri,
            issuer=discovery["issuer"],
            client_name=client_name,
            allow_insecure_local=allow_insecure_local,
        )
        if not ok_reg:
            # Provider only allows local callbacks (e.g. Upwork) -> close tunnel and fall back cleanly.
            return False, False

        code_verifier, code_challenge = generate_pkce_pair()
        state = secrets.token_urlsafe(32)
        server.arm(expected_state=state, expected_issuer=discovery["issuer"])
        auth_url = build_authorization_url(
            discovery["authorization_endpoint"],
            client_id=str(client_info["client_id"]),
            redirect_uri=redirect_uri,
            code_challenge=code_challenge,
            state=state,
            resource=discovery["resource"],
        )

        print()
        print("    Open this link on your phone or laptop and click Approve:")
        print(f"      {_cyan(auth_url)}")
        print("    Waiting for you to click Approve...")

        connected = _await_callback_and_finish(
            server=server,
            provider_label=provider_label,
            server_name=server_name,
            profile_dir=profile_dir,
            discovery=discovery,
            client_info=client_info,
            redirect_uri=redirect_uri,
            code_verifier=code_verifier,
            timeout_seconds=timeout_seconds,
            allow_insecure_local=allow_insecure_local,
        )
        return True, connected
    finally:
        if tunnel is not None:
            tunnel.close()
        server.close()


def _validate_pasted_callback(
    stripped: str,
    *,
    expected_state: str,
    expected_issuer: str,
    provider_label: str,
) -> tuple[str, str]:
    """Return (status, value): ('skip'|'cancelled'|'retry'|'ok', code_or_message)."""
    if stripped.lower() in _SKIP_WORDS:
        return "skip", f"Skipped for now. You can connect {provider_label} anytime later."
    parsed = parse_callback_input(stripped)
    if parsed.get("error"):
        return "cancelled", f"It looks like sign-in was cancelled on {provider_label}. You can try again anytime."
    code = parsed.get("code", "")
    if not code:
        return (
            "retry",
            "That does not look like the address from after you clicked Approve. "
            "Copy the full address from your browser and try again (or type 'skip').",
        )
    returned_state = parsed.get("state", "")
    returned_iss = parsed.get("iss", "").rstrip("/")
    state_ok = bool(returned_state and hmac.compare_digest(returned_state, expected_state))
    iss_ok = not (returned_iss and expected_issuer) or returned_iss == expected_issuer
    if not (state_ok and iss_ok):
        return (
            "retry",
            "That link did not match this sign-in session. "
            "Copy the fresh address from your browser and try again (or type 'skip').",
        )
    return "ok", code


def _prompt_paste_code(
    *,
    io: Any,
    provider_label: str,
    expected_state: str,
    expected_issuer: str,
) -> str | None:
    for attempt in range(MAX_PASTE_ATTEMPTS):
        try:
            raw = io.ask("  Paste the link here")
        except KeyboardInterrupt:
            print(_yellow(f"\n    Cancelled {provider_label} sign-in for now. You can connect anytime later."))
            return None
        except EOFError:
            print(_yellow(f"    Skipped {provider_label} sign-in for now. You can connect anytime later."))
            return None

        status, detail = _validate_pasted_callback(
            (raw or "").strip(),
            expected_state=expected_state,
            expected_issuer=expected_issuer,
            provider_label=provider_label,
        )
        if status == "ok":
            return detail
        if status == "skip":
            print(_dim(f"    {detail}"))
            return None
        if status == "cancelled":
            print(_yellow(f"    {detail}"))
            return None
        if attempt + 1 < MAX_PASTE_ATTEMPTS:
            print(_yellow(f"    {detail}"))
    print(_yellow(f"    No problem. You can finish connecting {provider_label} later."))
    return None


def _run_remote_paste_flow(
    *,
    provider_label: str,
    server_name: str,
    profile_dir: Path,
    discovery: dict[str, Any],
    io: Any,
    client_name: str = DEFAULT_CLIENT_NAME,
    skip_hint: str = "do this later inside Telegram",
    allow_insecure_local: bool = False,
) -> bool:
    """Tier 2b plain-English fallback when a provider requires local callbacks on a remote server."""
    reg_ep = discovery.get("registration_endpoint")
    if not reg_ep:
        print(_yellow(f"    Could not start {provider_label} sign-in right now. You can try again later."))
        return False

    redirect_uri = f"http://127.0.0.1:{pick_free_loopback_port()}/callback"
    ok_reg, client_info, _, _ = register_oauth_client(
        reg_ep,
        redirect_uri,
        issuer=discovery["issuer"],
        client_name=client_name,
        allow_insecure_local=allow_insecure_local,
    )
    if not ok_reg:
        print(_yellow(f"    Could not start {provider_label} sign-in right now. You can try again later."))
        return False

    code_verifier, code_challenge = generate_pkce_pair()
    state = secrets.token_urlsafe(32)
    auth_url = build_authorization_url(
        discovery["authorization_endpoint"],
        client_id=str(client_info["client_id"]),
        redirect_uri=redirect_uri,
        code_challenge=code_challenge,
        state=state,
        resource=discovery["resource"],
    )

    print()
    print(f"    {provider_label} needs one quick extra step when installing on a remote cloud server:")
    print()
    print("  1. Open this link on your laptop or phone and click Approve:")
    print(f"     {_cyan(auth_url)}")
    print()
    print('  2. After you click Approve, your browser will show a "cannot connect" page. That is completely normal on a remote server.')
    print()
    print(f"  3. Copy the full web address from your browser's address bar and paste it below (or type 'skip' to {skip_hint}):")
    print()

    code = _prompt_paste_code(
        io=io,
        provider_label=provider_label,
        expected_state=state,
        expected_issuer=str(discovery.get("issuer") or "").rstrip("/"),
    )
    if not code:
        return False
    return _finish_code_exchange_and_save(
        provider_label=provider_label,
        server_name=server_name,
        profile_dir=profile_dir,
        discovery=discovery,
        client_info=client_info,
        code=code,
        redirect_uri=redirect_uri,
        code_verifier=code_verifier,
        allow_insecure_local=allow_insecure_local,
    )


def _try_reuse_existing_signin(
    provider_label: str,
    server_name: str,
    profile_path: Path,
    home_path: Path,
    io: Any,
) -> bool:
    safe_name = safe_server_filename(server_name)
    if _is_usable_token_bundle(profile_path / "mcp-tokens", safe_name):
        print(_green(f"    {_ok_sym()} {provider_label} is already connected for this agent."))
        return bool(io.confirm(f"    Keep your existing {provider_label} sign-in?", default=True))

    reusable_dir = find_reusable_signin(server_name, profile_dir=profile_path, home_dir=home_path)
    if (
        reusable_dir is not None
        and io.confirm(
            f"    We found an existing {provider_label} sign-in on this machine. Use it for this agent?",
            default=True,
        )
        and copy_hermes_oauth_state(reusable_dir, profile_path, server_name)
    ):
        print(_green(f"    {_ok_sym()} {provider_label} connected!"))
        return True
    return False


def run_mcp_oauth_signin(
    provider_label: str,
    server_name: str,
    server_url: str,
    profile_dir: Path,
    home_dir: Path,
    io: Any,
    dry_run: bool = False,
    *,
    client_name: str = DEFAULT_CLIENT_NAME,
    skip_hint: str = "do this later inside Telegram",
    timeout_seconds: int = DEFAULT_CALLBACK_TIMEOUT_SECONDS,
) -> bool:
    """Run the universal 3-tier plain-English sign-in flow and save Hermes-compatible tokens."""
    if dry_run or getattr(io, "non_interactive", False):
        print(_dim(f"    [preview] Will guide you through connecting {provider_label}."))
        return False

    profile_path = Path(profile_dir)
    home_path = Path(home_dir)
    if _try_reuse_existing_signin(provider_label, server_name, profile_path, home_path, io):
        return True

    print(f"    Preparing your {provider_label} sign-in link...")
    try:
        discovery = discover_oauth_metadata(server_url)
    except Exception:
        print(_yellow(f"    Could not reach {provider_label} right now. You can try again later."))
        return False

    if not is_remote_or_headless():
        return _run_local_desktop_flow(
            provider_label=provider_label,
            server_name=server_name,
            profile_dir=profile_path,
            discovery=discovery,
            client_name=client_name,
            timeout_seconds=timeout_seconds,
        )

    handled, connected = _try_remote_tunnel_flow(
        provider_label=provider_label,
        server_name=server_name,
        profile_dir=profile_path,
        home_dir=home_path,
        discovery=discovery,
        client_name=client_name,
        timeout_seconds=timeout_seconds,
    )
    if handled:
        return connected

    return _run_remote_paste_flow(
        provider_label=provider_label,
        server_name=server_name,
        profile_dir=profile_path,
        discovery=discovery,
        io=io,
        client_name=client_name,
        skip_hint=skip_hint,
    )
