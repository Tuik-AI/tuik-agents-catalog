"""In-Telegram Upwork OAuth 2.1 + PKCE sign-in and Hermes-compatible token storage.

Pure Python standard library (>= 3.10). Discovers Upwork's authorization server
metadata, performs RFC 7591 dynamic client registration with a loopback callback
URI, stores short-lived pending state atomically (0600), verifies the callback
state in constant time, exchanges the authorization code with PKCE + RFC 8707
resource binding, and writes 100% Hermes-compatible files under
``<profile_dir>/mcp-tokens/``.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import html as html_lib
import http.server
import json
import os
from pathlib import Path
import platform
import re
import secrets
import socket
import sys
import tempfile
import threading
import time
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from up_http_utils import get_env_var, http_raw_request, validate_public_http_url

UPWORK_WELL_KNOWN_URL = "https://mcp.upwork.com/.well-known/oauth-authorization-server"
UPWORK_MCP_RESOURCE = "https://mcp.upwork.com/mcp"
UPWORK_DEFAULT_ISSUER = "https://mcp.upwork.com"
UPWORK_SERVER_NAME = "upwork"
DEFAULT_CLIENT_NAME = "Upwork Copilot"

PENDING_FILENAME = ".upwork_oauth_pending.json"
PENDING_TTL_SECONDS = 15 * 60
EXPIRY_GRACE_SECONDS = 30
PROACTIVE_REFRESH_WINDOW_SECONDS = 3 * 3600
PROACTIVE_REFRESH_INTERVAL_SECONDS = 30 * 60
_REFRESH_FAIL_COOLDOWN_SEC = 60.0
_REFRESH_LOCK = threading.Lock()
_LAST_REFRESH_FAIL: dict[str, tuple[float, str]] = {}
_CALLBACK_SERVERS_LOCK = threading.Lock()
_ACTIVE_CALLBACK_SERVERS: dict[str, http.server.ThreadingHTTPServer] = {}
_PROACTIVE_REFRESH_STARTED: set[str] = set()

_CALLBACK_URL_RE = re.compile(r"https?://[^\s<>\"'`]+", re.IGNORECASE)
_BARE_QUERY_RE = re.compile(r"(?:^|[\s\"'<(])(\??(?:[A-Za-z0-9_.-]+=[^\s&<>\"')]+&?)+)")


def _resolve_profile_dir(profile_dir: str | Path | None = None) -> Path:
    if profile_dir is not None and str(profile_dir).strip():
        return Path(profile_dir).expanduser().resolve()
    env_dir = os.environ.get("UPWORK_AGENT_PROFILE_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return Path(__file__).resolve().parents[2]


def _pending_path(profile_dir: str | Path | None = None) -> Path:
    return _resolve_profile_dir(profile_dir) / "workspace" / PENDING_FILENAME


def _token_dir(profile_dir: str | Path | None = None) -> Path:
    return _resolve_profile_dir(profile_dir) / "mcp-tokens"


def _atomic_write_json_0600(
    path: Path,
    data: dict[str, Any],
    *,
    dir_mode: int | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if dir_mode is not None:
        with contextlib.suppress(OSError):
            os.chmod(path.parent, dir_mode)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with contextlib.suppress(OSError):
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.flush()
            with contextlib.suppress(OSError):
                os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        with contextlib.suppress(OSError):
            tmp_path.unlink(missing_ok=True)
        raise


def _read_json_file(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return raw if isinstance(raw, dict) else None


def _pick_free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _generate_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _join_query_params(base_url: str, params: dict[str, str]) -> str:
    parts = urlsplit(base_url)
    existing = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k not in params]
    merged = existing + list(params.items())
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(merged), parts.fragment))


def _coerce_positive_int(val: Any) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    try:
        parsed = int(float(val))
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if parsed >= 0 else None


def _coerce_epoch_float(val: Any) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    try:
        parsed = float(val)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if parsed > 0 else None


def _parse_json_response(raw_res: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    if not raw_res.get("ok"):
        status = int(raw_res.get("status") or 0)
        err = str(raw_res.get("error") or "").strip()
        if status:
            return None, f"HTTP {status}: {err}" if err else f"HTTP {status}"
        return None, err or "network_error"
    text = str(raw_res.get("text") or "").strip()
    if not text:
        return None, "empty_response"
    try:
        parsed = json.loads(text)
    except ValueError:
        return None, "invalid_json"
    if not isinstance(parsed, dict):
        return None, "unexpected_json_shape"
    return parsed, ""


def _validate_https_endpoint(url: str) -> bool:
    s = (url or "").strip()
    if not s.lower().startswith("https://"):
        return False
    return validate_public_http_url(s) is None


def _try_refresh_upwork_token(pdir: Path, tok_data: dict[str, Any]) -> tuple[bool, int | None]:
    """Attempt a real OAuth refresh when the Upwork access token has expired.

    Returns ``(True, remaining_seconds)`` if refreshed and persisted cleanly,
    or ``(False, None)`` if the refresh token was rejected or could not be refreshed.
    """
    refresh_token = str(tok_data.get("refresh_token") or "").strip()
    if not refresh_token:
        return False, None

    cache_key = str(pdir)
    now = time.time()
    with _REFRESH_LOCK:
        cached_fail = _LAST_REFRESH_FAIL.get(cache_key)
        if cached_fail and (now - cached_fail[0]) < _REFRESH_FAIL_COOLDOWN_SEC and cached_fail[1] == refresh_token:
            return False, None

    tok_dir = _token_dir(pdir)
    meta = _read_json_file(tok_dir / f"{UPWORK_SERVER_NAME}.meta.json") or {}
    client_info = _read_json_file(tok_dir / f"{UPWORK_SERVER_NAME}.client.json") or {}
    token_endpoint = str(meta.get("token_endpoint") or "").strip()
    client_id = str(client_info.get("client_id") or "").strip()
    client_secret = str(client_info.get("client_secret") or "").strip()
    auth_method = str(client_info.get("token_endpoint_auth_method") or "none").strip()

    if not (_validate_https_endpoint(token_endpoint) and client_id):
        return False, None

    form_data: dict[str, str] = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": client_id,
        "resource": UPWORK_MCP_RESOURCE,
    }
    headers: dict[str, str] = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
    }
    if client_secret:
        if auth_method == "client_secret_basic":
            creds = f"{quote(client_id, safe='')}:{quote(client_secret, safe='')}"
            headers["Authorization"] = f"Basic {base64.b64encode(creds.encode('ascii')).decode('ascii')}"
        else:
            form_data["client_secret"] = client_secret

    for include_resource in (True, False):
        attempt_data = dict(form_data)
        if not include_resource:
            attempt_data.pop("resource", None)
        raw = http_raw_request(
            token_endpoint,
            method="POST",
            headers=headers,
            body_bytes=urlencode(attempt_data).encode("utf-8"),
            timeout=12,
        )
        parsed, _ = _parse_json_response(raw)
        if parsed and str(parsed.get("access_token") or "").strip():
            new_access = str(parsed["access_token"]).strip()
            raw_tt = str(parsed.get("token_type") or tok_data.get("token_type") or "Bearer").strip()
            token_type = "Bearer" if raw_tt.lower() == "bearer" else raw_tt
            expires_in = _coerce_positive_int(parsed.get("expires_in"))
            new_refresh = str(parsed.get("refresh_token") or refresh_token).strip()
            updated = {
                **tok_data,
                "access_token": new_access,
                "token_type": token_type,
                "refresh_token": new_refresh,
            }
            if expires_in is not None:
                updated["expires_in"] = expires_in
                updated["expires_at"] = time.time() + expires_in
            if parsed.get("scope"):
                updated["scope"] = str(parsed["scope"]).strip()
            with contextlib.suppress(OSError):
                _atomic_write_json_0600(tok_dir / f"{UPWORK_SERVER_NAME}.json", updated, dir_mode=0o700)
            with _REFRESH_LOCK:
                _LAST_REFRESH_FAIL.pop(cache_key, None)
            _notify_hermes_mcp_live(pdir)
            return True, expires_in
        if int(raw.get("status") or 0) != 400:
            break

    with _REFRESH_LOCK:
        _LAST_REFRESH_FAIL[cache_key] = (time.time(), refresh_token)
    return False, None


def _notify_telegram_connected(pdir: Path, message: str) -> None:
    """Best-effort Telegram push confirmation when automatic loopback callback finishes."""
    bot_token = get_env_var("TELEGRAM_BOT_TOKEN")
    allowed_raw = get_env_var("TELEGRAM_ALLOWED_USERS")
    if not (bot_token and allowed_raw):
        env_file = pdir / ".env"
        if env_file.is_file():
            with contextlib.suppress(OSError):
                for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                    if "=" not in line or line.lstrip().startswith("#"):
                        continue
                    k, v = line.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip("\"'")
                    if k == "TELEGRAM_BOT_TOKEN" and not bot_token:
                        bot_token = v
                    elif k == "TELEGRAM_ALLOWED_USERS" and not allowed_raw:
                        allowed_raw = v
    if not (bot_token and allowed_raw):
        return
    chat_ids = [c.strip() for c in re.split(r"[\s,;]+", allowed_raw) if c.strip().lstrip("-").isdigit()]
    if not chat_ids:
        return
    payload = json.dumps({"chat_id": chat_ids[0], "text": message}).encode("utf-8")
    with contextlib.suppress(Exception):
        http_raw_request(
            f"https://api.telegram.org/bot{bot_token}/sendMessage",
            method="POST",
            headers={"Content-Type": "application/json"},
            body_bytes=payload,
            timeout=8,
        )


def _render_callback_html(ok: bool, headline: str, detail: str) -> bytes:
    accent = "#14A800" if ok else "#D97706"
    icon = "&#10003;" if ok else "&#9888;"
    safe_h = html_lib.escape(headline, quote=True)
    safe_d = html_lib.escape(detail, quote=True)
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{safe_h}</title></head>"
        "<body style='font-family:system-ui,-apple-system,sans-serif;background:#001E00;color:#fff;"
        "display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;padding:20px'>"
        f"<div style='background:#0d2b0d;border:1px solid {accent};border-radius:16px;"
        "padding:32px;max-width:440px;width:100%;text-align:center;box-shadow:0 12px 32px rgba(0,0,0,0.4)'>"
        f"<div style='font-size:40px;color:{accent};margin-bottom:12px'>{icon}</div>"
        f"<h1 style='margin:0 0 12px;font-size:22px;color:#fff'>{safe_h}</h1>"
        f"<p style='margin:0;color:#d6e5d6;line-height:1.5;font-size:15px'>{safe_d}</p>"
        "</div></body></html>"
    ).encode("utf-8")


def _is_local_desktop_env() -> bool:
    """Return True when running on a local desktop computer rather than a headless remote server."""
    if os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_CLIENT") or os.environ.get("SSH_TTY"):
        return False
    system = platform.system()
    if system in ("Darwin", "Windows"):
        return True
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _stop_callback_server(profile_key: str) -> None:
    with _CALLBACK_SERVERS_LOCK:
        old = _ACTIVE_CALLBACK_SERVERS.pop(profile_key, None)
    if old is not None:
        with contextlib.suppress(Exception):
            old.shutdown()
        with contextlib.suppress(Exception):
            old.server_close()


def _start_loopback_callback_server(port: int, pdir: Path) -> bool:
    """Bind a short-lived local callback server so same-machine installs connect in 1 click (zero copy-paste)."""
    profile_key = str(pdir)
    _stop_callback_server(profile_key)

    class _CallbackHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if not self.path.startswith("/callback"):
                self.send_response(404)
                self.end_headers()
                return
            full_url = f"http://127.0.0.1:{port}{self.path}"
            res = up_upwork_auth_complete(full_url, profile_dir=pdir)
            ok = bool(res.get("ok"))
            if ok:
                html = _render_callback_html(
                    True,
                    "Upwork is connected",
                    "You can close this tab and head back to Telegram.",
                )
                threading.Thread(
                    target=_notify_telegram_connected,
                    args=(pdir, "✓ Upwork is now connected! Ask me to check your Upwork page, earnings, or recent chats."),
                    daemon=True,
                ).start()
            else:
                html = _render_callback_html(
                    False,
                    "Could not finish sign-in",
                    str(res.get("message") or "Return to Telegram and ask for a fresh Upwork sign-in link."),
                )
            self.send_response(200 if ok else 400)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            threading.Thread(target=_stop_callback_server, args=(profile_key,), daemon=True).start()

        def log_message(self, *args: Any) -> None:
            return

    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", port), _CallbackHandler)
    except OSError:
        return False

    with _CALLBACK_SERVERS_LOCK:
        _ACTIVE_CALLBACK_SERVERS[profile_key] = server

    def _serve_and_expire() -> None:
        try:
            server.serve_forever(poll_interval=0.5)
        finally:
            with contextlib.suppress(Exception):
                server.server_close()

    def _auto_shutdown() -> None:
        time.sleep(PENDING_TTL_SECONDS + 5)
        with _CALLBACK_SERVERS_LOCK:
            if _ACTIVE_CALLBACK_SERVERS.get(profile_key) is server:
                _ACTIVE_CALLBACK_SERVERS.pop(profile_key, None)
            else:
                return
        with contextlib.suppress(Exception):
            server.shutdown()

    threading.Thread(target=_serve_and_expire, name="upwork-oauth-callback", daemon=True).start()
    threading.Thread(target=_auto_shutdown, name="upwork-oauth-callback-ttl", daemon=True).start()
    return True


def start_proactive_refresh_loop(profile_dir: str | Path | None = None) -> None:
    """Keep Upwork sign-in alive by refreshing expiring access tokens before the 24h cutoff."""
    pdir = _resolve_profile_dir(profile_dir)
    key = str(pdir)
    with _REFRESH_LOCK:
        if key in _PROACTIVE_REFRESH_STARTED:
            return
        _PROACTIVE_REFRESH_STARTED.add(key)

    def _worker() -> None:
        while True:
            time.sleep(PROACTIVE_REFRESH_INTERVAL_SECONDS)
            with contextlib.suppress(Exception):
                tok_path = _token_dir(pdir) / f"{UPWORK_SERVER_NAME}.json"
                data = _read_json_file(tok_path)
                if not data or not str(data.get("refresh_token") or "").strip():
                    continue
                exp = _coerce_epoch_float(data.get("expires_at"))
                if exp is None:
                    continue
                rem = exp - time.time()
                if rem < PROACTIVE_REFRESH_WINDOW_SECONDS:
                    _try_refresh_upwork_token(pdir, data)

    threading.Thread(target=_worker, name="upwork-oauth-proactive-refresh", daemon=True).start()


def upwork_connection_status(profile_dir: str | Path | None = None) -> dict[str, Any]:
    """Check ``<profile_dir>/mcp-tokens/upwork.json`` cleanly.

    Returns a dictionary whose ``state`` is one of:
    ``"connected"`` or ``"needs_signin"``. If the access token has expired and a
    refresh token exists, actively attempts a refresh so stale or revoked tokens
    are reported honestly as ``needs_signin`` rather than falsely connected.
    """
    pdir = _resolve_profile_dir(profile_dir)
    tok_path = _token_dir(pdir) / f"{UPWORK_SERVER_NAME}.json"
    data = _read_json_file(tok_path)
    if not data:
        return {
            "connected": False,
            "state": "needs_signin",
            "status": "Not connected",
            "has_refresh_token": False,
            "expires_at": None,
            "expires_in_seconds": 0,
            "message": "Upwork is not connected yet. Call up_upwork_auth_start to send a 1-tap Upwork sign-in button.",
        }

    access_token = str(data.get("access_token") or "").strip()
    if not access_token:
        return {
            "connected": False,
            "state": "needs_signin",
            "status": "Not connected",
            "has_refresh_token": False,
            "expires_at": None,
            "expires_in_seconds": 0,
            "message": "Upwork is not connected yet. Call up_upwork_auth_start to send a 1-tap Upwork sign-in button.",
        }

    has_refresh = bool(str(data.get("refresh_token") or "").strip())
    now = time.time()
    expires_at = _coerce_epoch_float(data.get("expires_at"))
    if expires_at is None:
        raw_exp_in = _coerce_positive_int(data.get("expires_in"))
        if raw_exp_in is not None:
            with contextlib.suppress(OSError):
                expires_at = tok_path.stat().st_mtime + raw_exp_in

    if expires_at is None:
        return {
            "connected": True,
            "state": "connected",
            "status": "Connected",
            "has_refresh_token": has_refresh,
            "expires_at": None,
            "expires_in_seconds": 0,
            "message": "Your Upwork account is connected and ready.",
        }

    remaining = int(expires_at - now)
    if remaining > EXPIRY_GRACE_SECONDS:
        return {
            "connected": True,
            "state": "connected",
            "status": "Connected",
            "has_refresh_token": has_refresh,
            "expires_at": expires_at,
            "expires_in_seconds": remaining,
            "message": "Your Upwork account is connected and ready.",
        }

    if has_refresh:
        refreshed, new_rem = _try_refresh_upwork_token(pdir, data)
        if refreshed:
            return {
                "connected": True,
                "state": "connected",
                "status": "Connected",
                "has_refresh_token": True,
                "expires_at": (time.time() + new_rem) if new_rem is not None else None,
                "expires_in_seconds": int(new_rem or 0),
                "message": "Your Upwork account is connected and ready.",
            }
        return {
            "connected": False,
            "state": "needs_signin",
            "status": "Sign-in expired (reconnect needed)",
            "has_refresh_token": True,
            "expires_at": expires_at,
            "expires_in_seconds": 0,
            "message": "Your Upwork sign-in expired and needs a quick reconnect. Call up_upwork_auth_start now to share a 1-tap Upwork sign-in link.",
        }

    return {
        "connected": False,
        "state": "needs_signin",
        "status": "Sign-in expired",
        "has_refresh_token": False,
        "expires_at": expires_at,
        "expires_in_seconds": 0,
        "message": "Your Upwork sign-in expired. Call up_upwork_auth_start now to share a 1-tap Upwork sign-in link.",
    }


def has_active_pending_oauth(profile_dir: str | Path | None = None) -> bool:
    """Return True if an unexpired in-Telegram Upwork sign-in attempt is waiting for its callback."""
    pfile = _pending_path(profile_dir)
    data = _read_json_file(pfile)
    if not data:
        return False
    expires_at = _coerce_epoch_float(data.get("expires_at"))
    if expires_at is None or time.time() > expires_at:
        with contextlib.suppress(OSError):
            pfile.unlink(missing_ok=True)
        return False
    return bool(
        str(data.get("state") or "").strip()
        and str(data.get("code_verifier") or "").strip()
        and str(data.get("redirect_uri") or "").strip()
        and isinstance(data.get("client_info"), dict)
        and isinstance(data.get("metadata"), dict)
    )


def extract_oauth_callback_params(raw_input: str) -> dict[str, str]:
    """Parse ``code``, ``state``, ``error``, ``error_description``, and ``iss`` from a pasted callback."""
    text = (raw_input or "").strip()
    if not text:
        return {"code": "", "state": "", "error": "", "error_description": "", "iss": ""}

    query_str = ""
    url_matches = _CALLBACK_URL_RE.findall(text)
    for cand in url_matches:
        cleaned = cand.rstrip(".,;:!?\"'>)]")
        parsed = urlsplit(cleaned)
        if parsed.query and ("code=" in parsed.query or "error=" in parsed.query or "state=" in parsed.query):
            query_str = parsed.query
            break

    if not query_str:
        stripped = text.strip("<>\"'` ")
        if "?" in stripped:
            query_str = stripped.split("?", 1)[1].split("#", 1)[0].split()[0]
        elif "code=" in stripped or "error=" in stripped:
            m = _BARE_QUERY_RE.search(stripped)
            if m:
                query_str = m.group(1).lstrip("?").split("#", 1)[0]
            else:
                query_str = stripped.lstrip("?").split("#", 1)[0].split()[0]

    params: dict[str, str] = {}
    if query_str:
        for k, v in parse_qsl(query_str, keep_blank_values=True):
            if k not in params:
                params[k] = v.strip()

    return {
        "code": params.get("code", ""),
        "state": params.get("state", ""),
        "error": params.get("error", ""),
        "error_description": params.get("error_description", ""),
        "iss": params.get("iss", ""),
    }


def _build_client_record(
    dcr_data: dict[str, Any],
    *,
    redirect_uri: str,
) -> dict[str, Any]:
    client_id = str(dcr_data.get("client_id") or "").strip()
    client_secret = str(dcr_data.get("client_secret") or "").strip()
    auth_method = str(dcr_data.get("token_endpoint_auth_method") or "").strip()
    if client_secret and auth_method in ("", "none"):
        auth_method = "client_secret_post"
    elif not auth_method:
        auth_method = "none"

    redirect_uris = dcr_data.get("redirect_uris")
    if not isinstance(redirect_uris, list) or not redirect_uris:
        redirect_uris = [redirect_uri]

    grant_types = dcr_data.get("grant_types")
    if not isinstance(grant_types, list) or not grant_types:
        grant_types = ["authorization_code", "refresh_token"]

    response_types = dcr_data.get("response_types")
    if not isinstance(response_types, list) or not response_types:
        response_types = ["code"]

    record: dict[str, Any] = {
        "client_id": client_id,
        "client_name": str(dcr_data.get("client_name") or DEFAULT_CLIENT_NAME),
        "redirect_uris": [str(u) for u in redirect_uris if str(u).strip()],
        "grant_types": [str(g) for g in grant_types if str(g).strip()],
        "response_types": [str(r) for r in response_types if str(r).strip()],
        "token_endpoint_auth_method": auth_method,
    }
    if client_secret:
        record["client_secret"] = client_secret
    if dcr_data.get("scope"):
        record["scope"] = str(dcr_data["scope"])
    if dcr_data.get("client_id_issued_at") is not None:
        issued_at = _coerce_positive_int(dcr_data.get("client_id_issued_at"))
        if issued_at is not None:
            record["client_id_issued_at"] = issued_at
    if dcr_data.get("client_secret_expires_at") is not None:
        secret_exp = _coerce_positive_int(dcr_data.get("client_secret_expires_at"))
        if secret_exp is not None:
            record["client_secret_expires_at"] = secret_exp
    return record


def _notify_hermes_mcp_live(profile_dir: Path) -> None:
    """Best-effort live reload when running inside an active Hermes gateway process."""
    if "tools.mcp.manager" not in sys.modules and "tools.mcp.auth.coordinator" not in sys.modules:
        return

    def _reload_worker() -> None:
        with contextlib.suppress(Exception):
            coord = sys.modules.get("tools.mcp.auth.coordinator")
            if coord is not None and hasattr(coord, "get_manager"):
                coord.get_manager().evict(UPWORK_SERVER_NAME, hermes_home=profile_dir)
        reconnected = False
        with contextlib.suppress(Exception):
            runtime = sys.modules.get("tools.mcp.runtime")
            if runtime is not None and hasattr(runtime, "reconnect_mcp_server"):
                reconnected = bool(runtime.reconnect_mcp_server(UPWORK_SERVER_NAME))
        if not reconnected:
            with contextlib.suppress(Exception):
                mgr = sys.modules.get("tools.mcp.manager")
                if mgr is not None and hasattr(mgr, "discover_mcp_tools"):
                    mgr.discover_mcp_tools(allowed_mcp_names=[UPWORK_SERVER_NAME])

    thread = threading.Thread(target=_reload_worker, name="upwork-oauth-live-reload", daemon=True)
    thread.start()


def up_upwork_auth_start(profile_dir: str | Path | None = None) -> dict[str, Any]:
    """Start in-Telegram Upwork sign-in via discovery, DCR, and PKCE."""
    pdir = _resolve_profile_dir(profile_dir)

    meta_raw = http_raw_request(
        UPWORK_WELL_KNOWN_URL,
        method="GET",
        headers={"Accept": "application/json"},
        timeout=20,
    )
    metadata, meta_err = _parse_json_response(meta_raw)
    if metadata is None:
        return {
            "ok": False,
            "error": "upwork_discovery_failed",
            "message": "I could not reach Upwork sign-in right now. Please try again in a moment.",
            "detail": meta_err[:160],
        }

    auth_endpoint = str(metadata.get("authorization_endpoint") or "").strip()
    token_endpoint = str(metadata.get("token_endpoint") or "").strip()
    reg_endpoint = str(metadata.get("registration_endpoint") or "").strip()
    issuer = str(metadata.get("issuer") or UPWORK_DEFAULT_ISSUER).strip().rstrip("/") or UPWORK_DEFAULT_ISSUER

    if not (_validate_https_endpoint(auth_endpoint) and _validate_https_endpoint(token_endpoint) and _validate_https_endpoint(reg_endpoint)):
        return {
            "ok": False,
            "error": "upwork_metadata_invalid",
            "message": "Upwork sign-in returned an unexpected setup response. Please try again shortly.",
        }

    try:
        port = _pick_free_loopback_port()
    except OSError:
        port = 41927
    redirect_uri = f"http://127.0.0.1:{port}/callback"

    dcr_body = json.dumps(
        {
            "client_name": DEFAULT_CLIENT_NAME,
            "redirect_uris": [redirect_uri],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        },
        ensure_ascii=False,
    ).encode("utf-8")

    dcr_raw = http_raw_request(
        reg_endpoint,
        method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        body_bytes=dcr_body,
        timeout=20,
    )
    dcr_data, dcr_err = _parse_json_response(dcr_raw)
    if dcr_data is None or not str(dcr_data.get("client_id") or "").strip():
        return {
            "ok": False,
            "error": "upwork_registration_failed",
            "message": "I could not prepare a fresh Upwork sign-in link right now. Please try again in a moment.",
            "detail": dcr_err[:160],
        }

    client_info = _build_client_record(dcr_data, redirect_uri=redirect_uri)
    code_verifier, code_challenge = _generate_pkce_pair()
    state = secrets.token_urlsafe(32)

    auth_params: dict[str, str] = {
        "response_type": "code",
        "client_id": client_info["client_id"],
        "redirect_uri": redirect_uri,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "state": state,
        "resource": UPWORK_MCP_RESOURCE,
    }
    if client_info.get("scope"):
        auth_params["scope"] = str(client_info["scope"])
    auth_url = _join_query_params(auth_endpoint, auth_params)

    now = time.time()
    pending = {
        "state": state,
        "code_verifier": code_verifier,
        "redirect_uri": redirect_uri,
        "client_info": client_info,
        "metadata": metadata,
        "issuer": issuer,
        "resource": UPWORK_MCP_RESOURCE,
        "created_at": now,
        "expires_at": now + PENDING_TTL_SECONDS,
    }
    try:
        _atomic_write_json_0600(_pending_path(pdir), pending)
    except OSError:
        return {
            "ok": False,
            "error": "pending_state_write_failed",
            "message": "I could not save your temporary sign-in session. Please try again.",
        }

    local_listener_ok = _start_loopback_callback_server(port, pdir)
    is_desktop = local_listener_ok and _is_local_desktop_env()

    if is_desktop:
        instructions = (
            "Tap the Sign in to Upwork button below and click Allow on Upwork. "
            "Your Upwork account will connect automatically in one click."
        )
        message = (
            f"Tap the button below to sign in to Upwork: [Sign in to Upwork]({auth_url})\n\n"
            "Click Allow on Upwork and your connection will finish automatically in one click."
        )
    else:
        instructions = (
            "1. Tap the Sign in to Upwork button below and click Allow on Upwork.\n"
            "2. If you are on the same computer where your agent runs, it finishes automatically in one click.\n"
            "3. If you are signing in from your phone or another device and your browser shows a page that cannot connect, "
            "copy the address from your browser bar and paste it right back here within 15 minutes."
        )
        message = (
            f"Tap the button below to sign in to Upwork: [Sign in to Upwork]({auth_url})\n\n"
            "Click Allow on Upwork. If you are on the same computer where your agent runs, it finishes automatically in one click. "
            "If you are on your phone or another device and your browser shows a page that cannot connect, "
            "just copy the address from your browser bar and paste it right back here within 15 minutes."
        )
    return {
        "ok": True,
        "app": "upwork",
        "label": "Upwork",
        "auth_url": auth_url,
        "connect_url": auth_url,
        "local_auto_callback": local_listener_ok,
        "desktop_one_click": is_desktop,
        "expires_in_minutes": PENDING_TTL_SECONDS // 60,
        "instructions": instructions,
        "message": message,
    }


def _validate_pending_callback(
    pfile: Path,
    redirect_url: str,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    pending = _read_json_file(pfile)
    if not pending:
        return None, {
            "ok": False,
            "error": "no_pending_signin",
            "message": "There is no active Upwork sign-in link right now. Ask me to connect Upwork for a fresh link.",
        }
    expires_at = _coerce_epoch_float(pending.get("expires_at"))
    if expires_at is None or time.time() > expires_at:
        with contextlib.suppress(OSError):
            pfile.unlink(missing_ok=True)
        return None, {
            "ok": False,
            "error": "signin_expired",
            "message": "That Upwork sign-in link expired after 15 minutes. Ask me to connect Upwork for a fresh link.",
        }
    params = extract_oauth_callback_params(redirect_url)
    if params["error"]:
        with contextlib.suppress(OSError):
            pfile.unlink(missing_ok=True)
        if params["error"].lower() == "access_denied":
            return None, {
                "ok": False,
                "error": "access_denied",
                "message": "Upwork sign-in was cancelled. Ask anytime whenever you want a fresh sign-in link.",
            }
        return None, {
            "ok": False,
            "error": "upwork_auth_error",
            "message": "Upwork could not finish signing you in. Please ask for a fresh sign-in link and try again.",
        }
    code = params["code"]
    received_state = params["state"]
    expected_state = str(pending.get("state") or "")
    if not code:
        return None, {
            "ok": False,
            "error": "missing_code",
            "message": "I could not find the sign-in confirmation in that message. Please copy and paste the full web address from your browser bar.",
        }
    if not expected_state or not received_state or not hmac.compare_digest(expected_state, received_state):
        return None, {
            "ok": False,
            "error": "state_mismatch",
            "message": "That link does not match your latest Upwork sign-in request. Please paste the newest browser address or ask for a fresh sign-in link.",
        }
    metadata = pending.get("metadata") if isinstance(pending.get("metadata"), dict) else {}
    client_info = pending.get("client_info") if isinstance(pending.get("client_info"), dict) else {}
    issuer = str(pending.get("issuer") or metadata.get("issuer") or UPWORK_DEFAULT_ISSUER).strip().rstrip("/") or UPWORK_DEFAULT_ISSUER
    if params["iss"] and params["iss"].rstrip("/") != issuer:
        return None, {
            "ok": False,
            "error": "issuer_mismatch",
            "message": "That sign-in link came from an unexpected address. Please ask for a fresh Upwork sign-in link.",
        }
    token_endpoint = str(metadata.get("token_endpoint") or "").strip()
    client_id = str(client_info.get("client_id") or "").strip()
    redirect_uri = str(pending.get("redirect_uri") or "").strip()
    code_verifier = str(pending.get("code_verifier") or "").strip()
    if not (_validate_https_endpoint(token_endpoint) and client_id and redirect_uri and code_verifier):
        with contextlib.suppress(OSError):
            pfile.unlink(missing_ok=True)
        return None, {
            "ok": False,
            "error": "invalid_pending_state",
            "message": "Your pending sign-in session was incomplete. Please ask for a fresh Upwork sign-in link.",
        }
    return {
        "code": code,
        "metadata": metadata,
        "client_info": client_info,
        "issuer": issuer,
        "token_endpoint": token_endpoint,
        "client_id": client_id,
        "client_secret": str(client_info.get("client_secret") or "").strip(),
        "auth_method": str(client_info.get("token_endpoint_auth_method") or "none").strip(),
        "redirect_uri": redirect_uri,
        "code_verifier": code_verifier,
        "resource": str(pending.get("resource") or UPWORK_MCP_RESOURCE).strip(),
    }, None


def _exchange_oauth_code(ctx: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    form_data: dict[str, str] = {
        "grant_type": "authorization_code",
        "code": ctx["code"],
        "redirect_uri": ctx["redirect_uri"],
        "client_id": ctx["client_id"],
        "code_verifier": ctx["code_verifier"],
        "resource": ctx["resource"],
    }
    headers: dict[str, str] = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
    }
    if ctx["client_secret"]:
        if ctx["auth_method"] == "client_secret_basic":
            creds = f"{quote(ctx['client_id'], safe='')}:{quote(ctx['client_secret'], safe='')}"
            b64 = base64.b64encode(creds.encode("ascii")).decode("ascii")
            headers["Authorization"] = f"Basic {b64}"
        else:
            form_data["client_secret"] = ctx["client_secret"]
    tok_raw = http_raw_request(
        ctx["token_endpoint"],
        method="POST",
        headers=headers,
        body_bytes=urlencode(form_data).encode("utf-8"),
        timeout=25,
    )
    tok_data, tok_err = _parse_json_response(tok_raw)
    if tok_data is None or not str(tok_data.get("access_token") or "").strip():
        return None, {
            "ok": False,
            "error": "token_exchange_failed",
            "message": "Upwork did not accept that sign-in link (it may have already been used or expired). Ask me for a fresh Upwork sign-in link.",
            "detail": tok_err[:160],
        }
    return tok_data, None


def _persist_upwork_tokens(
    pdir: Path,
    pfile: Path,
    ctx: dict[str, Any],
    tok_data: dict[str, Any],
) -> dict[str, Any]:
    access_token = str(tok_data["access_token"]).strip()
    raw_token_type = str(tok_data.get("token_type") or "Bearer").strip()
    token_type = "Bearer" if raw_token_type.lower() == "bearer" else raw_token_type
    expires_in = _coerce_positive_int(tok_data.get("expires_in"))
    refresh_token = str(tok_data.get("refresh_token") or "").strip()
    scope = str(tok_data.get("scope") or "").strip()

    token_payload: dict[str, Any] = {
        "access_token": access_token,
        "token_type": token_type,
        "hermes_issuer": ctx["issuer"],
    }
    if expires_in is not None:
        token_payload["expires_in"] = expires_in
        token_payload["expires_at"] = time.time() + expires_in
    if refresh_token:
        token_payload["refresh_token"] = refresh_token
    if scope:
        token_payload["scope"] = scope

    meta_payload = {**ctx["metadata"], "hermes_server": ctx["issuer"]}
    tok_dir = _token_dir(pdir)
    try:
        _atomic_write_json_0600(tok_dir / f"{UPWORK_SERVER_NAME}.client.json", ctx["client_info"], dir_mode=0o700)
        _atomic_write_json_0600(tok_dir / f"{UPWORK_SERVER_NAME}.meta.json", meta_payload, dir_mode=0o700)
        _atomic_write_json_0600(tok_dir / f"{UPWORK_SERVER_NAME}.json", token_payload, dir_mode=0o700)
    except OSError:
        return {
            "ok": False,
            "error": "token_save_failed",
            "message": "I signed in with Upwork, but could not save your connection locally. Please try again.",
        }
    with contextlib.suppress(OSError):
        pfile.unlink(missing_ok=True)
    _notify_hermes_mcp_live(pdir)
    return {
        "ok": True,
        "connected": True,
        "has_refresh_token": bool(refresh_token),
        "expires_in": expires_in,
        "message": "✓ Upwork is now connected! Send a message like 'Check my Upwork page' to get started.",
    }


def up_upwork_auth_complete(
    redirect_url: str,
    profile_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Verify state, exchange the authorization code with PKCE, and write Hermes-compatible token files."""
    pdir = _resolve_profile_dir(profile_dir)
    pfile = _pending_path(pdir)
    ctx, err = _validate_pending_callback(pfile, redirect_url)
    if err is not None or ctx is None:
        return err or {"ok": False, "error": "no_pending_signin", "message": "There is no active Upwork sign-in link right now."}
    tok_data, tok_err = _exchange_oauth_code(ctx)
    if tok_err is not None or tok_data is None:
        return tok_err or {"ok": False, "error": "token_exchange_failed", "message": "Could not finish Upwork sign-in."}
    return _persist_upwork_tokens(pdir, pfile, ctx, tok_data)
