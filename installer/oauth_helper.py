#!/usr/bin/env python3
"""Universal, plain-English sign-in helper for Tuik MCP OAuth servers.

Pure stdlib Python 3.10+ implementation of OAuth 2.1 + PKCE (S256) with
RFC 9728 / RFC 8414 discovery, RFC 7591 dynamic client registration,
RFC 8707 resource indicators, and 100% HermesTokenStorage compatibility.

Smart 3-tier sign-in experience:
  Tier 0: Reuse an existing valid sign-in already on this machine (with prompt).
  Tier 1: Local desktop browser sign-in with an ephemeral local callback server.
  Tier 2: Remote server / headless SSH sign-in:
          2a. Temporary self-hosted HTTPS callback via cloudflared (1-click, zero copy-paste).
          2b. Ultra-simple loopback URL paste fallback when a server requires loopback callbacks.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import http.server
import json
import os
import re
import secrets
import shutil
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

_TRYCLOUDFLARE_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")
_SKIP_WORDS = frozenset({"skip", "s", "cancel", "quit", "q", "later"})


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


def _bold(text: str) -> str:
    return _c("1", text)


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
    if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        return False
    return True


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


# ── HTTP helpers ─────────────────────────────────────────────────────────────────────────────


def _validate_endpoint_url(url: str, *, allow_insecure_local: bool = False) -> bool:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme == "https" and bool(parsed.netloc):
        return True
    if (
        allow_insecure_local
        and parsed.scheme == "http"
        and parsed.hostname in ("127.0.0.1", "localhost")
    ):
        return True
    return False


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
    """Perform a stdlib HTTP/HTTPS request and return (status, json_payload, headers, raw_text)."""
    if not _validate_endpoint_url(url, allow_insecure_local=allow_insecure_local):
        return None, None, {}, "invalid_url"

    req_headers: dict[str, str] = {
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }
    if headers:
        req_headers.update(headers)

    data: bytes | None = None
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    elif form_body is not None:
        data = urllib.parse.urlencode(form_body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")

    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            payload = None
            if raw.strip():
                try:
                    decoded = json.loads(raw)
                    if isinstance(decoded, dict):
                        payload = decoded
                except json.JSONDecodeError:
                    payload = None
            return int(resp.status), payload, resp_headers, raw
    except urllib.error.HTTPError as exc:
        raw_err = ""
        payload_err = None
        try:
            raw_err = exc.read().decode("utf-8", errors="replace")
            if raw_err.strip():
                decoded = json.loads(raw_err)
                if isinstance(decoded, dict):
                    payload_err = decoded
        except Exception:
            pass
        resp_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        return int(exc.code), payload_err, resp_headers, raw_err
    except Exception as exc:
        return None, None, {}, type(exc).__name__


# ── OAuth 2.1 Discovery, PKCE, DCR & Token Exchange ──────────────────────────────────────────


def _extract_prm_url_from_www_auth(header_val: str) -> str | None:
    if not header_val:
        return None
    match = re.search(r'resource_metadata="([^"]+)"', header_val)
    if match:
        return match.group(1).strip()
    return None


def discover_oauth_metadata(
    server_url: str,
    *,
    timeout: float = 12.0,
    allow_insecure_local: bool = False,
) -> dict[str, Any]:
    """Discover OAuth Protected Resource + Authorization Server metadata for an MCP server.

    Checks in order:
      1. /.well-known/oauth-protected-resource<path>
      2. /.well-known/oauth-protected-resource
      3. WWW-Authenticate resource_metadata challenge from server_url (fallback)
      4. /.well-known/oauth-authorization-server (and OIDC fallback) on each advertised AS

    Returns a dict with:
      - metadata: raw AS metadata dict
      - authorization_endpoint: str
      - token_endpoint: str
      - registration_endpoint: str | None
      - issuer: str
      - as_base_url: str (PRM-advertised authorization server base URL for hermes_server)
      - resource: str (RFC 8707 resource URL)
    """
    parsed = urllib.parse.urlparse(server_url)
    if not _validate_endpoint_url(server_url, allow_insecure_local=allow_insecure_local):
        raise ValueError(f"Unsupported server URL: {server_url}")

    origin = f"{parsed.scheme}://{parsed.netloc}"
    path = parsed.path.rstrip("/")

    prm_candidates: list[str] = []
    if path:
        prm_candidates.append(f"{origin}/.well-known/oauth-protected-resource{path}")
    prm_candidates.append(f"{origin}/.well-known/oauth-protected-resource")

    prm: dict[str, Any] | None = None
    for prm_url in prm_candidates:
        status, payload, _, _ = _http_request(
            prm_url,
            timeout=timeout,
            allow_insecure_local=allow_insecure_local,
        )
        if status == 200 and isinstance(payload, dict) and payload.get("authorization_servers"):
            prm = payload
            break

    # Fallback: probe server_url once for WWW-Authenticate resource_metadata
    if prm is None:
        _, _, probe_headers, _ = _http_request(
            server_url,
            timeout=timeout,
            allow_insecure_local=allow_insecure_local,
        )
        hinted_url = _extract_prm_url_from_www_auth(probe_headers.get("www-authenticate", ""))
        if hinted_url and hinted_url not in prm_candidates:
            status, payload, _, _ = _http_request(
                hinted_url,
                timeout=timeout,
                allow_insecure_local=allow_insecure_local,
            )
            if status == 200 and isinstance(payload, dict) and payload.get("authorization_servers"):
                prm = payload

    auth_servers: list[str] = []
    if prm and isinstance(prm.get("authorization_servers"), list):
        for raw_as in prm["authorization_servers"]:
            if isinstance(raw_as, str) and _validate_endpoint_url(
                raw_as, allow_insecure_local=allow_insecure_local
            ):
                auth_servers.append(raw_as.rstrip("/"))
    if not auth_servers:
        auth_servers = [origin]

    resource_url = str((prm or {}).get("resource") or server_url)

    for as_base in auth_servers:
        as_parsed = urllib.parse.urlparse(as_base)
        as_origin = f"{as_parsed.scheme}://{as_parsed.netloc}"
        as_path = as_parsed.path.rstrip("/")

        if as_path:
            as_urls = [
                f"{as_origin}/.well-known/oauth-authorization-server{as_path}",
                f"{as_origin}/.well-known/openid-configuration{as_path}",
                f"{as_origin}{as_path}/.well-known/openid-configuration",
            ]
        else:
            as_urls = [
                f"{as_origin}/.well-known/oauth-authorization-server",
                f"{as_origin}/.well-known/openid-configuration",
            ]

        for meta_url in as_urls:
            status, payload, _, _ = _http_request(
                meta_url,
                timeout=timeout,
                allow_insecure_local=allow_insecure_local,
            )
            if status != 200 or not isinstance(payload, dict):
                continue
            auth_ep = str(payload.get("authorization_endpoint") or "").strip()
            token_ep = str(payload.get("token_endpoint") or "").strip()
            if not auth_ep or not token_ep:
                continue
            if not (
                _validate_endpoint_url(auth_ep, allow_insecure_local=allow_insecure_local)
                and _validate_endpoint_url(token_ep, allow_insecure_local=allow_insecure_local)
            ):
                continue
            reg_ep_raw = payload.get("registration_endpoint")
            reg_ep = str(reg_ep_raw).strip() if isinstance(reg_ep_raw, str) and reg_ep_raw.strip() else None
            if reg_ep and not _validate_endpoint_url(reg_ep, allow_insecure_local=allow_insecure_local):
                reg_ep = None
            issuer = str(payload.get("issuer") or as_base).strip()
            return {
                "metadata": payload,
                "authorization_endpoint": auth_ep,
                "token_endpoint": token_ep,
                "registration_endpoint": reg_ep,
                "issuer": issuer,
                "as_base_url": as_base,
                "resource": resource_url,
            }

    raise RuntimeError(f"Could not discover authorization server metadata for {server_url}")


def generate_pkce_pair() -> tuple[str, str]:
    """Generate RFC 7636 PKCE (code_verifier, S256 code_challenge)."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def register_oauth_client(
    registration_endpoint: str,
    redirect_uri: str,
    *,
    issuer: str,
    client_name: str = DEFAULT_CLIENT_NAME,
    timeout: float = 12.0,
    allow_insecure_local: bool = False,
) -> tuple[bool, dict[str, Any], int | None, str]:
    """Register a public PKCE client via RFC 7591 Dynamic Client Registration.

    Returns (ok, client_info_dict, http_status, error_code).
    """
    payload = {
        "client_name": client_name,
        "redirect_uris": [redirect_uri],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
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
        auth_method = client_info.get("token_endpoint_auth_method")
        if client_info.get("client_secret") and auth_method in (None, "", "none"):
            client_info["token_endpoint_auth_method"] = "client_secret_post"
        elif not auth_method:
            client_info["token_endpoint_auth_method"] = "none"
        client_info["issuer"] = issuer
        return True, client_info, status, ""

    err_code = ""
    if isinstance(resp, dict):
        err_code = str(resp.get("error") or resp.get("error_description") or "")
    elif raw:
        err_code = raw[:120]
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
    """Build an OAuth 2.1 + PKCE S256 + RFC 8707 authorization URL safely."""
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
    """Exchange an authorization code + PKCE verifier for access/refresh tokens."""
    client_id = str(client_info.get("client_id") or "")
    client_secret = str(client_info.get("client_secret") or "")
    auth_method = str(client_info.get("token_endpoint_auth_method") or "none")

    form: dict[str, str] = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
        "code_verifier": code_verifier,
        "resource": resource,
    }
    headers: dict[str, str] = {}

    if client_secret:
        if auth_method == "client_secret_basic":
            encoded_id = urllib.parse.quote(client_id, safe="")
            encoded_secret = urllib.parse.quote(client_secret, safe="")
            basic = base64.b64encode(f"{encoded_id}:{encoded_secret}".encode("utf-8")).decode("ascii")
            headers["Authorization"] = f"Basic {basic}"
        else:
            form["client_secret"] = client_secret

    status, resp, _, raw = _http_request(
        token_endpoint,
        method="POST",
        headers=headers,
        form_body=form,
        timeout=timeout,
        allow_insecure_local=allow_insecure_local,
    )
    if status == 200 and isinstance(resp, dict) and isinstance(resp.get("access_token"), str) and resp["access_token"]:
        token_doc = dict(resp)
        raw_type = token_doc.get("token_type")
        if not isinstance(raw_type, str) or not raw_type.strip() or raw_type.strip().lower() == "bearer":
            token_doc["token_type"] = "Bearer"
        expires_in = token_doc.get("expires_in")
        if expires_in is not None and not isinstance(expires_in, bool):
            try:
                exp_int = int(expires_in)
                token_doc["expires_in"] = exp_int
            except (TypeError, ValueError):
                token_doc.pop("expires_in", None)
        return True, token_doc, ""

    detail = ""
    if isinstance(resp, dict):
        detail = str(resp.get("error_description") or resp.get("error") or "")
    elif raw:
        detail = raw[:160]
    return False, {}, detail or f"status_{status}"


# ── HermesTokenStorage-compatible atomic persistence & Tier 0 reuse ──────────────────────────


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    """Atomically write JSON with 0600 permissions inside a 0700 parent directory."""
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
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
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
    if client_doc.get("client_secret") and client_doc.get("token_endpoint_auth_method") in (None, "", "none"):
        client_doc["token_endpoint_auth_method"] = "client_secret_post"
    else:
        client_doc.setdefault("token_endpoint_auth_method", "none")
    client_doc.setdefault("issuer", issuer)

    meta_doc = dict(oauth_metadata)
    meta_doc["hermes_server"] = str(as_base_url)

    tok_doc = dict(token_data)
    raw_type = tok_doc.get("token_type")
    if not isinstance(raw_type, str) or not raw_type.strip() or raw_type.strip().lower() == "bearer":
        tok_doc["token_type"] = "Bearer"
    expires_in = tok_doc.get("expires_in")
    if expires_in is not None and not isinstance(expires_in, bool):
        try:
            exp_int = int(expires_in)
            tok_doc["expires_in"] = exp_int
            tok_doc["expires_at"] = time.time() + exp_int
        except (TypeError, ValueError):
            pass
    tok_doc["hermes_issuer"] = str(issuer)

    client_path = token_dir / f"{safe_name}.client.json"
    meta_path = token_dir / f"{safe_name}.meta.json"
    token_path = token_dir / f"{safe_name}.json"

    _write_json_atomic(client_path, client_doc)
    _write_json_atomic(meta_path, meta_doc)
    _write_json_atomic(token_path, tok_doc)
    return client_path, meta_path, token_path


def _is_usable_token_bundle(token_dir: Path, safe_name: str) -> bool:
    """Return True if <token_dir>/<safe_name>.json holds a valid or refreshable sign-in."""
    token_path = token_dir / f"{safe_name}.json"
    tok = _read_json_dict(token_path)
    if not tok:
        return False
    access = tok.get("access_token")
    if not isinstance(access, str) or not access.strip():
        return False

    now = time.time()
    is_fresh = False
    expires_at = tok.get("expires_at")
    expires_in = tok.get("expires_in")
    if isinstance(expires_at, (int, float)) and not isinstance(expires_at, bool):
        is_fresh = float(expires_at) > now + 60.0
    elif isinstance(expires_in, (int, float)) and not isinstance(expires_in, bool):
        try:
            is_fresh = (token_path.stat().st_mtime + float(expires_in)) > now + 60.0
        except OSError:
            is_fresh = False
    else:
        is_fresh = True

    if is_fresh:
        return True

    refresh = tok.get("refresh_token")
    if isinstance(refresh, str) and refresh.strip():
        client = _read_json_dict(token_dir / f"{safe_name}.client.json")
        if client and isinstance(client.get("client_id"), str) and client["client_id"].strip():
            return True
    return False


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

    profiles_root = Path(home_dir) / ".hermes" / "profiles"
    if profiles_root.is_dir():
        sibling_dirs: list[tuple[float, Path]] = []
        for entry in profiles_root.iterdir():
            tok_dir = entry / "mcp-tokens"
            tok_file = tok_dir / f"{safe_name}.json"
            if tok_file.is_file():
                try:
                    mtime = tok_file.stat().st_mtime
                except OSError:
                    mtime = 0.0
                sibling_dirs.append((mtime, tok_dir))
        sibling_dirs.sort(key=lambda item: item[0], reverse=True)
        candidates.extend(d for _, d in sibling_dirs)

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
    """Atomically copy <server>.client.json, .meta.json, and .json with 0600 perms."""
    safe_name = safe_server_filename(server_name)
    dest_dir = Path(dest_profile_dir) / "mcp-tokens"
    dest_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(dest_dir, 0o700)

    src_token = Path(src_token_dir) / f"{safe_name}.json"
    token_doc = _read_json_dict(src_token)
    if not token_doc:
        return False

    for suffix in (".client.json", ".meta.json", ".json"):
        src_path = Path(src_token_dir) / f"{safe_name}{suffix}"
        doc = _read_json_dict(src_path)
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
    if success:
        title = f"{safe_provider} connected"
        heading = f"✓ {safe_provider} connected!"
        body = html.escape(
            message or "You can close this tab and return to your terminal."
        )
        accent = "#22c55e"
        badge_bg = "rgba(34, 197, 94, 0.14)"
        badge_border = "rgba(34, 197, 94, 0.35)"
        icon = "✓"
    else:
        title = f"{safe_provider} sign-in"
        heading = f"{safe_provider} sign-in was not completed"
        body = html.escape(
            message or "You can close this tab and return to your terminal."
        )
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
    """Ephemeral 127.0.0.1 HTTP server capturing a single /callback authorization response."""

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

    def start(self) -> int:
        parent = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_GET(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlsplit(self.path)
                if parsed.path.rstrip("/") != "/callback":
                    self.send_response(204)
                    self.end_headers()
                    return

                qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=False)
                err = (qs.get("error") or [""])[0].strip()
                code = (qs.get("code") or [""])[0].strip()
                state = (qs.get("state") or [""])[0].strip()
                iss = (qs.get("iss") or [""])[0].strip()

                if err:
                    with parent._lock:
                        if not parent._done.is_set():
                            parent.error = err
                            parent._done.set()
                    page = render_callback_html(
                        parent.provider_label,
                        success=False,
                        message="Sign-in was cancelled. You can close this tab and return to your terminal.",
                    )
                    self._send_html(200, page)
                    return

                state_ok = bool(
                    code
                    and state
                    and parent.expected_state
                    and hmac.compare_digest(state, parent.expected_state)
                )
                iss_ok = True
                if iss and parent.expected_issuer:
                    iss_ok = iss.rstrip("/") == parent.expected_issuer.rstrip("/")

                if state_ok and iss_ok:
                    with parent._lock:
                        if not parent._done.is_set():
                            parent.code = code
                            parent._done.set()
                    page = render_callback_html(parent.provider_label, success=True)
                    self._send_html(200, page)
                else:
                    page = render_callback_html(
                        parent.provider_label,
                        success=False,
                        message="This sign-in link is no longer valid. You can close this tab and return to your terminal.",
                    )
                    self._send_html(400, page)

            def _send_html(self, status_code: int, body: str) -> None:
                encoded = body.encode("utf-8")
                self.send_response(status_code)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(encoded)))
                self.send_header("Cache-Control", "no-store")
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
            try:
                srv.shutdown()
            except Exception:
                pass
            try:
                srv.server_close()
            except Exception:
                pass
        if self._thread is not None:
            try:
                self._thread.join(timeout=2.0)
            except Exception:
                pass
            self._thread = None


# ── Temporary cloudflared tunnel helper (Tier 2a) ────────────────────────────────────────────


class _TempCloudflaredTunnel:
    """Short-lived cloudflared quick tunnel with guaranteed clean shutdown and zero zombies."""

    def __init__(self, cloudflared_bin: str, local_port: int) -> None:
        self.cloudflared_bin = cloudflared_bin
        self.local_port = local_port
        self._proc: subprocess.Popen[str] | None = None
        self._reader_thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._exited = threading.Event()
        self._lock = threading.Lock()
        self.public_url: str | None = None
        self._registered: bool = False

    def start(self, *, timeout_seconds: float = TUNNEL_READY_TIMEOUT_SECONDS) -> str | None:
        try:
            self._proc = subprocess.Popen(
                [
                    self.cloudflared_bin,
                    "tunnel",
                    "--url",
                    f"http://127.0.0.1:{self.local_port}",
                    "--no-autoupdate",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                bufsize=1,
            )
        except OSError:
            self._proc = None
            return None

        self._reader_thread = threading.Thread(target=self._drain_output, daemon=True)
        self._reader_thread.start()

        deadline = time.monotonic() + max(1.0, float(timeout_seconds))
        while time.monotonic() < deadline:
            if self._ready.wait(timeout=min(0.25, max(0.05, deadline - time.monotonic()))):
                with self._lock:
                    return self.public_url
            if self._exited.is_set():
                break

        self.close()
        return None

    def _drain_output(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            self._exited.set()
            return
        try:
            for line in proc.stdout:
                with self._lock:
                    if not self.public_url:
                        match = _TRYCLOUDFLARE_RE.search(line)
                        if match:
                            self.public_url = match.group(0)
                    if "Registered tunnel connection" in line:
                        self._registered = True
                    if self.public_url and self._registered:
                        self._ready.set()
        except Exception:
            pass
        finally:
            self._exited.set()

    def close(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5.0)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=3.0)
                else:
                    proc.wait(timeout=1.0)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=2.0)
                except Exception:
                    pass
            finally:
                if proc.stdout is not None:
                    try:
                        proc.stdout.close()
                    except OSError:
                        pass
        if self._reader_thread is not None:
            try:
                self._reader_thread.join(timeout=1.5)
            except Exception:
                pass
            self._reader_thread = None


# ── Callback URL paste parser (Tier 2b) ──────────────────────────────────────────────────────


def parse_callback_input(raw_text: str) -> dict[str, str]:
    """Parse a pasted full callback URL or bare query string into code/state/error/iss."""
    cleaned = (raw_text or "").strip().strip("`\"'<>")
    cleaned = re.sub(r"[\r\n]+", "", cleaned).strip()
    if not cleaned:
        return {}

    query = ""
    if "://" in cleaned:
        parsed = urllib.parse.urlsplit(cleaned)
        query = parsed.query
        if not query and parsed.fragment and ("code=" in parsed.fragment or "error=" in parsed.fragment):
            query = parsed.fragment
    elif cleaned.startswith("?"):
        query = cleaned[1:]
    elif "?" in cleaned:
        query = cleaned.split("?", 1)[1]
    elif "code=" in cleaned or "error=" in cleaned:
        query = cleaned
    else:
        return {}

    if "#" in query:
        query = query.split("#", 1)[0]

    params = urllib.parse.parse_qs(query, keep_blank_values=False)
    out: dict[str, str] = {}
    for key in ("code", "state", "error", "error_description", "iss"):
        vals = params.get(key)
        if vals and vals[0].strip():
            out[key] = vals[0].strip()
    return out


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


def _run_local_desktop_flow(
    *,
    provider_label: str,
    server_name: str,
    profile_dir: Path,
    discovery: dict[str, Any],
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
            client_name=DEFAULT_CLIENT_NAME,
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
        print(_dim("    If your browser did not open, copy this link:"))
        print(f"      {_cyan(auth_url)}")
        try:
            webbrowser.open(auth_url)
        except Exception:
            pass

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
    finally:
        server.close()


def _try_remote_tunnel_flow(
    *,
    provider_label: str,
    server_name: str,
    profile_dir: Path,
    home_dir: Path,
    discovery: dict[str, Any],
    timeout_seconds: int = DEFAULT_CALLBACK_TIMEOUT_SECONDS,
    allow_insecure_local: bool = False,
) -> tuple[bool, bool]:
    """Attempt Tier 2a zero-copy-paste HTTPS callback via cloudflared.

    Returns (handled, connected):
      - (False, False): cloudflared unavailable or server rejected HTTPS callback; fall back to Tier 2b.
      - (True, True): connected cleanly via 1-click browser approve.
      - (True, False): user cancelled/timed out or exchange failed after link was displayed.
    """
    reg_ep = discovery.get("registration_endpoint")
    cf_bin = find_cloudflared_binary(home_dir)
    if not reg_ep or not cf_bin:
        return False, False

    server = _CallbackServer(provider_label)
    tunnel: _TempCloudflaredTunnel | None = None
    try:
        port = server.start()
        tunnel = _TempCloudflaredTunnel(cf_bin, port)
        public_base = tunnel.start(timeout_seconds=TUNNEL_READY_TIMEOUT_SECONDS)
        if not public_base:
            return False, False

        redirect_uri = f"{public_base}/callback"
        ok_reg, client_info, _, _ = register_oauth_client(
            reg_ep,
            redirect_uri,
            issuer=discovery["issuer"],
            client_name=DEFAULT_CLIENT_NAME,
            allow_insecure_local=allow_insecure_local,
        )
        if not ok_reg:
            # Provider requires loopback callbacks (e.g. Upwork) -> close tunnel and drop seamlessly to Tier 2b.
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

        try:
            code, err = server.wait(timeout_seconds=timeout_seconds)
        except KeyboardInterrupt:
            print(_yellow(f"\n    Cancelled {provider_label} sign-in for now. You can connect anytime later."))
            return True, False

        if err == "timeout":
            print(_yellow(f"    Timed out waiting for approval. You can try connecting {provider_label} again anytime."))
            return True, False
        if err or not code:
            print(_yellow(f"    {provider_label} sign-in was cancelled. You can connect anytime later."))
            return True, False

        connected = _finish_code_exchange_and_save(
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
        return True, connected
    finally:
        if tunnel is not None:
            tunnel.close()
        server.close()


def _run_remote_paste_flow(
    *,
    provider_label: str,
    server_name: str,
    profile_dir: Path,
    discovery: dict[str, Any],
    io: Any,
    skip_hint: str = "do this later inside Telegram",
    allow_insecure_local: bool = False,
) -> bool:
    """Tier 2b clean plain-English loopback paste fallback for remote servers."""
    reg_ep = discovery.get("registration_endpoint")
    if not reg_ep:
        print(_yellow(f"    Could not start {provider_label} sign-in right now. You can try again later."))
        return False

    port = pick_free_loopback_port()
    redirect_uri = f"http://127.0.0.1:{port}/callback"
    ok_reg, client_info, _, _ = register_oauth_client(
        reg_ep,
        redirect_uri,
        issuer=discovery["issuer"],
        client_name=DEFAULT_CLIENT_NAME,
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
    print("  1. Open this link on your laptop or phone and click Approve:")
    print(f"     {_cyan(auth_url)}")
    print()
    print('  2. After you click Approve, your browser will show a "cannot connect" page. That is completely normal on a remote server.')
    print()
    print(f"  3. Copy the full web address from your browser's address bar and paste it below (or type 'skip' to {skip_hint}):")
    print()

    expected_issuer = str(discovery.get("issuer") or "").rstrip("/")

    for attempt in range(MAX_PASTE_ATTEMPTS):
        try:
            raw = io.ask("  Paste the link here")
        except KeyboardInterrupt:
            print(_yellow(f"\n    Cancelled {provider_label} sign-in for now. You can connect anytime later."))
            return False
        except EOFError:
            print(_yellow(f"    Skipped {provider_label} sign-in for now. You can connect anytime later."))
            return False

        stripped = (raw or "").strip()
        if stripped.lower() in _SKIP_WORDS:
            print(_dim(f"    Skipped for now. You can connect {provider_label} anytime later."))
            return False

        parsed = parse_callback_input(stripped)
        if parsed.get("error"):
            print(_yellow(f"    It looks like sign-in was cancelled on {provider_label}. You can try again anytime."))
            return False

        code = parsed.get("code", "")
        returned_state = parsed.get("state", "")
        returned_iss = parsed.get("iss", "").rstrip("/")

        if not code:
            if attempt + 1 < MAX_PASTE_ATTEMPTS:
                print(_yellow("    That does not look like the address from after you clicked Approve. Copy the full address from your browser and try again (or type 'skip')."))
            continue

        if not returned_state or not hmac.compare_digest(returned_state, state):
            if attempt + 1 < MAX_PASTE_ATTEMPTS:
                print(_yellow("    That link did not match this sign-in session. Copy the fresh address from your browser and try again (or type 'skip')."))
            continue

        if returned_iss and expected_issuer and returned_iss != expected_issuer:
            if attempt + 1 < MAX_PASTE_ATTEMPTS:
                print(_yellow("    That link did not match this sign-in session. Copy the fresh address from your browser and try again (or type 'skip')."))
            continue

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

    print(_yellow(f"    No problem. You can finish connecting {provider_label} later."))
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
    skip_hint: str = "do this later inside Telegram",
    timeout_seconds: int = DEFAULT_CALLBACK_TIMEOUT_SECONDS,
) -> bool:
    """Run the universal 3-tier plain-English sign-in flow and save Hermes-compatible tokens."""
    if dry_run or getattr(io, "non_interactive", False):
        print(_dim(f"    [preview] Will guide you through connecting {provider_label}."))
        return False

    profile_path = Path(profile_dir)
    home_path = Path(home_dir)
    safe_name = safe_server_filename(server_name)

    # Check if this profile already has a valid sign-in
    own_token_dir = profile_path / "mcp-tokens"
    if _is_usable_token_bundle(own_token_dir, safe_name):
        print(_green(f"    {_ok_sym()} {provider_label} is already connected for this agent."))
        if io.confirm(f"    Keep your existing {provider_label} sign-in?", default=True):
            return True
    else:
        # Tier 0: Reuse an existing valid local sign-in from ~/.hermes or sibling profiles
        reusable_dir = find_reusable_signin(server_name, profile_dir=profile_path, home_dir=home_path)
        if reusable_dir is not None:
            if io.confirm(
                f"    We found an existing {provider_label} sign-in on this machine. Use it for this agent?",
                default=True,
            ):
                if copy_hermes_oauth_state(reusable_dir, profile_path, server_name):
                    print(_green(f"    {_ok_sym()} {provider_label} connected!"))
                    return True

    print(f"    Preparing your {provider_label} sign-in link...")
    try:
        discovery = discover_oauth_metadata(server_url)
    except Exception:
        print(_yellow(f"    Could not reach {provider_label} right now. You can try again later."))
        return False

    # Tier 1: Local Desktop
    if not is_remote_or_headless():
        return _run_local_desktop_flow(
            provider_label=provider_label,
            server_name=server_name,
            profile_dir=profile_path,
            discovery=discovery,
            timeout_seconds=timeout_seconds,
        )

    # Tier 2a: Remote Server / Headless SSH via temporary self-hosted HTTPS callback (zero copy-paste)
    handled, connected = _try_remote_tunnel_flow(
        provider_label=provider_label,
        server_name=server_name,
        profile_dir=profile_path,
        home_dir=home_path,
        discovery=discovery,
        timeout_seconds=timeout_seconds,
    )
    if handled:
        return connected

    # Tier 2b: Clean loopback paste fallback
    return _run_remote_paste_flow(
        provider_label=provider_label,
        server_name=server_name,
        profile_dir=profile_path,
        discovery=discovery,
        io=io,
        skip_hint=skip_hint,
    )
