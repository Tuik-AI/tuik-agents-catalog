"""Zero-copy-paste 1-click Notion MCP OAuth 2.1 + PKCE sign-in and proactive token refresh.

Pure Python standard library (>= 3.10). Runs inside PM Agent's Slack plugin so
workspace owners can connect or reconnect Notion in 1 click without ever
copy-pasting a callback URL:
  - Starts an ephemeral local callback server on 127.0.0.1:<port>.
  - Publishes an automatic self-hosted HTTPS callback via a live-verified 3-tier
    tunnel cascade (serveo -> localhost.run -> cloudflared) so 1-click sign-in
    works from any device (laptop, phone, or remote VPS).
  - Falls back to automatic local loopback (http://127.0.0.1:<port>/callback) on
    local desktop installs if tunnels are unavailable (still 1-click, zero paste).
  - Writes 100% HermesTokenStorage-compatible 0600 files under
    <profile_dir>/mcp-tokens/ and refreshes expiring tokens proactively.
"""
from __future__ import annotations

from collections.abc import Callable
import atexit
import base64
import contextlib
import hashlib
import hmac
import html
import http.server
import ipaddress
import json
import logging
import os
from pathlib import Path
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
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

logger = logging.getLogger("pm_agent_guard.notion_oauth")

NOTION_MCP_SERVER_URL = "https://mcp.notion.com/mcp"
NOTION_PRM_URL = "https://mcp.notion.com/.well-known/oauth-protected-resource"
NOTION_AS_META_URL = "https://mcp.notion.com/.well-known/oauth-authorization-server"
NOTION_DEFAULT_ISSUER = "https://mcp.notion.com"
NOTION_SERVER_NAME = "notion"
DEFAULT_CLIENT_NAME = "PM Agent"
USER_AGENT = "Tuik-PM-Agent/1.0"

PENDING_TTL_SECONDS = 15 * 60
EXPIRY_GRACE_SECONDS = 30
PROACTIVE_REFRESH_WINDOW_SECONDS = 3 * 3600
PROACTIVE_REFRESH_INTERVAL_SECONDS = 30 * 60
TUNNEL_WAIT_SECONDS = 12.0
_REFRESH_FAIL_COOLDOWN_SEC = 60.0
_MAX_REDIRECT_HOPS = 4
_MAX_RESPONSE_BYTES = 512 * 1024

_SERVEO_URL_RE = re.compile(r"https://[a-zA-Z0-9.-]+\.(?:serveousercontent\.com|serveo\.net)")
_LHR_URL_RE = re.compile(r"https://[a-zA-Z0-9.-]+\.lhr\.life")
_TRYCLOUDFLARE_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")
_TUNNEL_PID_TOKENS: tuple[str, ...] = ("cloudflared", "ssh", "serveo", "localhost.run")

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
        "fc00::/7",
        "fe80::/10",
        "ff00::/8",
    )
)

_STATE_LOCK = threading.Lock()
_ACTIVE_SESSIONS: dict[str, dict[str, Any]] = {}
_REFRESH_LOCK = threading.Lock()
_LAST_REFRESH_FAIL: dict[str, tuple[float, str]] = {}
_PROACTIVE_REFRESH_STARTED: set[str] = set()
_SPAWNED_PROCS: dict[int, subprocess.Popen[Any]] = {}


def _resolve_profile_dir(profile_dir: str | Path | None = None) -> Path:
    if profile_dir is not None and str(profile_dir).strip():
        return Path(profile_dir).expanduser().resolve()
    return Path(__file__).resolve().parents[2]


def _token_dir(profile_dir: str | Path | None = None) -> Path:
    return _resolve_profile_dir(profile_dir) / "mcp-tokens"


def _is_remote_or_headless() -> bool:
    if any(os.environ.get(var) for var in ("SSH_CLIENT", "SSH_TTY", "SSH_CONNECTION")):
        return True
    if sys.platform in ("darwin", "win32"):
        return False
    return not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _pick_free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None and _is_blocked_ip(ip.ipv4_mapped):
            return True
        if ip.sixtofour is not None and _is_blocked_ip(ip.sixtofour):
            return True
        if ip.teredo is not None and any(_is_blocked_ip(p) for p in ip.teredo):
            return True
    if ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
        return True
    return any(ip.version == net.version and ip in net for net in _BLOCKED_NETWORKS)


def _validate_public_https_url(url: str) -> bool:
    parsed = urllib.parse.urlparse((url or "").strip())
    host = (parsed.hostname or "").strip().lower()
    if parsed.scheme != "https" or not host:
        return False
    if host == "localhost" or host.endswith(_BLOCKED_HOST_SUFFIXES):
        return False
    try:
        bare = host.strip("[]")
        try:
            addrs: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = [ipaddress.ip_address(bare)]
        except ValueError:
            infos = socket.getaddrinfo(bare, None)
            addrs = [ipaddress.ip_address(str(i[4][0]).split("%", 1)[0]) for i in infos]
    except OSError:
        return False
    return bool(addrs) and not any(_is_blocked_ip(addr) for addr in addrs)


class _SafePublicRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, *, max_hops: int = _MAX_REDIRECT_HOPS) -> None:
        self._hops = 0
        self._max_hops = max_hops

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        self._hops += 1
        if self._hops > self._max_hops or not _validate_public_https_url(newurl):
            raise urllib.error.URLError("Blocked unsafe or excessive redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _https_json_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    json_body: dict[str, Any] | None = None,
    form_body: dict[str, str] | None = None,
    timeout: float = 12.0,
) -> tuple[int | None, dict[str, Any] | None, str]:
    if not _validate_public_https_url(url):
        return None, None, "invalid_url"
    req_headers: dict[str, str] = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    data: bytes | None = None
    if json_body is not None:
        data = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    elif form_body is not None:
        data = urllib.parse.urlencode(form_body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")

    opener = urllib.request.build_opener(_SafePublicRedirectHandler())
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)  # noqa: S310  # nosec B310
    try:
        with opener.open(req, timeout=timeout) as resp:  # noqa: S310  # nosec B310
            raw = resp.read(_MAX_RESPONSE_BYTES).decode("utf-8", errors="replace")
            decoded = _decode_json_dict(raw)
            return int(resp.status), decoded, raw
    except urllib.error.HTTPError as exc:
        raw_err = ""
        with contextlib.suppress(Exception):
            raw_err = exc.read(_MAX_RESPONSE_BYTES).decode("utf-8", errors="replace")
        return int(exc.code), _decode_json_dict(raw_err), raw_err
    except Exception as exc:
        return None, None, type(exc).__name__


def _decode_json_dict(raw: str) -> dict[str, Any] | None:
    if not (raw or "").strip():
        return None
    try:
        val = json.loads(raw)
        return val if isinstance(val, dict) else None
    except ValueError:
        return None


def _read_json_file(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        return _decode_json_dict(path.read_text(encoding="utf-8"))
    except OSError:
        return None


def _atomic_write_json_0600(path: Path, data: dict[str, Any], *, dir_mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if dir_mode is not None:
        with contextlib.suppress(OSError):
            os.chmod(path.parent, dir_mode)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
            fh.flush()
            with contextlib.suppress(OSError):
                os.fsync(fh.fileno())
        os.replace(tmp_path, path)
        with contextlib.suppress(OSError):
            os.chmod(path, 0o600)
    except Exception:
        with contextlib.suppress(OSError):
            tmp_path.unlink(missing_ok=True)
        raise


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


def _generate_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


# ── Tunnel process management (3-tier cascade: serveo -> localhost.run -> cloudflared) ───────


def _find_binary(name: str, extra_paths: tuple[Path, ...]) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    for path in extra_paths:
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None


def _reap_child(pid: int) -> None:
    proc = _SPAWNED_PROCS.get(pid)
    if proc is not None:
        with contextlib.suppress(Exception):
            if proc.poll() is not None:
                _SPAWNED_PROCS.pop(pid, None)
                return
    with contextlib.suppress(ChildProcessError, OSError):
        waited, _ = os.waitpid(pid, os.WNOHANG)
        if waited == pid:
            _SPAWNED_PROCS.pop(pid, None)


def _pid_alive(pid: int | None) -> bool:
    if not isinstance(pid, int) or pid <= 1:
        return False
    _reap_child(pid)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        _SPAWNED_PROCS.pop(pid, None)
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _terminate_pid(pid: int | None) -> None:
    if not isinstance(pid, int) or pid <= 1:
        return
    if not _pid_alive(pid):
        return
    with contextlib.suppress(OSError):
        os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        if not _pid_alive(pid):
            return
        time.sleep(0.05)
    with contextlib.suppress(OSError):
        os.kill(pid, signal.SIGKILL)
    with contextlib.suppress(OSError):
        _reap_child(pid)


def _probe_tunnel_health(host: str, probe_nonce: str, proc: subprocess.Popen[Any], probe_sec: float) -> bool:
    health_url = f"{host.rstrip('/')}/_health?probe={urllib.parse.quote(probe_nonce, safe='')}"
    if not _validate_public_https_url(health_url):
        return False
    deadline = time.monotonic() + max(1.0, probe_sec)
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return False
        status, data, _ = _https_json_request(health_url, timeout=min(2.0, max(0.6, deadline - time.monotonic())))
        if status == 200 and isinstance(data, dict) and data.get("ok") is True:
            return True
        time.sleep(0.25)
    return False


def _launch_tunnel_tier(
    *,
    cmd: list[str],
    url_re: re.Pattern[str],
    probe_nonce: str,
    log_path: Path,
    mint_sec: float,
    probe_sec: float,
    ready_marker: str = "",
) -> tuple[int | None, str]:
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("wb") as log_fh:
            proc = subprocess.Popen(  # noqa: S603
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=log_fh,
                stderr=log_fh,
                start_new_session=True,
                close_fds=True,
            )
    except OSError:
        return None, ""

    pid = int(proc.pid)
    _SPAWNED_PROCS[pid] = proc
    found_host = ""
    deadline = time.monotonic() + max(2.0, mint_sec)
    reg_deadline = 0.0
    while time.monotonic() < deadline:
        text = ""
        with contextlib.suppress(OSError):
            text = log_path.read_text(encoding="utf-8", errors="ignore")
        if not found_host:
            match = url_re.search(text)
            if match:
                found_host = match.group(0).rstrip("/")
                if not ready_marker:
                    break
                reg_deadline = min(deadline, time.monotonic() + 2.5)
        if found_host and (ready_marker in text or time.monotonic() >= reg_deadline):
            break
        if proc.poll() is not None:
            break
        time.sleep(0.15)

    if found_host and _pid_alive(pid) and _probe_tunnel_health(found_host, probe_nonce, proc, probe_sec):
        return pid, found_host
    _terminate_pid(pid)
    return None, ""


def _build_tunnel_tiers(port: int, wait_seconds: float) -> list[tuple[str, list[str], re.Pattern[str], float, float, str]]:
    tiers: list[tuple[str, list[str], re.Pattern[str], float, float, str]] = []
    ssh_bin = _find_binary("ssh", (Path("/usr/bin/ssh"), Path("/bin/ssh"), Path("/usr/local/bin/ssh")))
    if ssh_bin:
        common_ssh = [
            ssh_bin,
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=3",
            "-o", "ExitOnForwardFailure=yes",
        ]
        tiers.append((
            "serveo",
            [*common_ssh, "-o", "BatchMode=no", "-R", f"80:127.0.0.1:{port}", "serveo.net"],
            _SERVEO_URL_RE,
            min(6.0, max(2.5, wait_seconds)),
            3.5,
            "",
        ))
        tiers.append((
            "localhost.run",
            [*common_ssh, "-o", "IdentitiesOnly=yes", "-R", f"80:127.0.0.1:{port}", "nokey@localhost.run", "--", "--output", "json"],
            _LHR_URL_RE,
            min(7.0, max(3.0, wait_seconds)),
            3.5,
            "",
        ))
    cf_bin = _find_binary(
        "cloudflared",
        (Path.home() / ".local" / "bin" / "cloudflared", Path("/usr/local/bin/cloudflared"), Path("/opt/homebrew/bin/cloudflared")),
    )
    if cf_bin:
        tiers.append((
            "cloudflared",
            [cf_bin, "tunnel", "--url", f"http://127.0.0.1:{port}", "--no-autoupdate"],
            _TRYCLOUDFLARE_RE,
            min(10.0, max(3.5, wait_seconds)),
            5.0,
            "Registered tunnel connection",
        ))
    return tiers


def _start_tunnel_cascade(pdir: Path, port: int, probe_nonce: str, wait_seconds: float = TUNNEL_WAIT_SECONDS) -> tuple[int | None, str, str]:
    log_path = pdir / "workspace" / ".notion_oauth_tunnel.log"
    for provider, cmd, url_re, mint_sec, probe_sec, marker in _build_tunnel_tiers(port, wait_seconds):
        pid, host = _launch_tunnel_tier(
            cmd=cmd,
            url_re=url_re,
            probe_nonce=probe_nonce,
            log_path=log_path,
            mint_sec=mint_sec,
            probe_sec=probe_sec,
            ready_marker=marker,
        )
        if pid is not None and host:
            return pid, host, provider
    return None, "", ""


# ── Notion OAuth Discovery, DCR, Token Exchange & Refresh ────────────────────────────────────


def _discover_notion_oauth() -> dict[str, Any] | None:
    resource_url = NOTION_MCP_SERVER_URL
    as_base = NOTION_DEFAULT_ISSUER
    prm_status, prm, _ = _https_json_request(NOTION_PRM_URL, timeout=12.0)
    if prm_status == 200 and isinstance(prm, dict):
        if isinstance(prm.get("resource"), str) and prm["resource"].strip():
            resource_url = prm["resource"].strip()
        servers = prm.get("authorization_servers")
        if isinstance(servers, list) and servers and isinstance(servers[0], str) and _validate_public_https_url(servers[0]):
            as_base = servers[0].rstrip("/")

    meta_url = f"{as_base}/.well-known/oauth-authorization-server"
    status, meta, _ = _https_json_request(meta_url, timeout=12.0)
    if status != 200 or not isinstance(meta, dict):
        status, meta, _ = _https_json_request(NOTION_AS_META_URL, timeout=12.0)
    if status != 200 or not isinstance(meta, dict):
        return None
    auth_ep = str(meta.get("authorization_endpoint") or "").strip()
    token_ep = str(meta.get("token_endpoint") or "").strip()
    reg_ep = str(meta.get("registration_endpoint") or "").strip()
    if not (_validate_public_https_url(auth_ep) and _validate_public_https_url(token_ep) and _validate_public_https_url(reg_ep)):
        return None
    return {
        "metadata": meta,
        "authorization_endpoint": auth_ep,
        "token_endpoint": token_ep,
        "registration_endpoint": reg_ep,
        "issuer": str(meta.get("issuer") or as_base).strip().rstrip("/"),
        "as_base_url": as_base,
        "resource": resource_url,
    }


def _register_notion_client(reg_endpoint: str, redirect_uri: str, issuer: str) -> dict[str, Any] | None:
    payload = {
        "client_name": DEFAULT_CLIENT_NAME,
        "redirect_uris": [redirect_uri],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }
    status, resp, _ = _https_json_request(reg_endpoint, method="POST", json_body=payload, timeout=12.0)
    if status not in (200, 201) or not isinstance(resp, dict) or not str(resp.get("client_id") or "").strip():
        return None
    info = dict(resp)
    info.setdefault("client_name", DEFAULT_CLIENT_NAME)
    info.setdefault("redirect_uris", [redirect_uri])
    info.setdefault("grant_types", ["authorization_code", "refresh_token"])
    info.setdefault("response_types", ["code"])
    auth_method = str(info.get("token_endpoint_auth_method") or "").strip()
    if info.get("client_secret") and auth_method in ("", "none"):
        info["token_endpoint_auth_method"] = "client_secret_post"  # noqa: S105
    elif not auth_method:
        info["token_endpoint_auth_method"] = "none"  # noqa: S105
    info["issuer"] = issuer
    return info


def _build_authorization_url(
    auth_endpoint: str,
    *,
    client_id: str,
    redirect_uri: str,
    code_challenge: str,
    state: str,
    resource: str,
) -> str:
    parts = urllib.parse.urlsplit(auth_endpoint)
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "state": state,
        "resource": resource,
    }
    existing = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if k not in params]
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(existing + list(params.items())), parts.fragment))


def _token_auth_headers_and_form(client_info: dict[str, Any], base_form: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    form = dict(base_form)
    headers: dict[str, str] = {}
    client_id = str(client_info.get("client_id") or "")
    client_secret = str(client_info.get("client_secret") or "")
    auth_method = str(client_info.get("token_endpoint_auth_method") or "none")
    if client_secret:
        if auth_method == "client_secret_basic":
            creds = f"{urllib.parse.quote(client_id, safe='')}:{urllib.parse.quote(client_secret, safe='')}"
            headers["Authorization"] = f"Basic {base64.b64encode(creds.encode('utf-8')).decode('ascii')}"
        else:
            form["client_secret"] = client_secret
    return headers, form


def _save_hermes_notion_tokens(
    pdir: Path,
    *,
    client_info: dict[str, Any],
    oauth_metadata: dict[str, Any],
    as_base_url: str,
    issuer: str,
    token_data: dict[str, Any],
) -> None:
    tok_dir = _token_dir(pdir)
    meta_doc = {**oauth_metadata, "hermes_server": as_base_url}
    tok_doc = dict(token_data)
    raw_tt = str(tok_doc.get("token_type") or "Bearer").strip()
    tok_doc["token_type"] = "Bearer" if not raw_tt or raw_tt.lower() == "bearer" else raw_tt
    exp_in = _coerce_positive_int(tok_doc.get("expires_in"))
    if exp_in is not None:
        tok_doc["expires_in"] = exp_in
        tok_doc["expires_at"] = time.time() + exp_in
    tok_doc["hermes_issuer"] = issuer
    _atomic_write_json_0600(tok_dir / f"{NOTION_SERVER_NAME}.client.json", client_info, dir_mode=0o700)
    _atomic_write_json_0600(tok_dir / f"{NOTION_SERVER_NAME}.meta.json", meta_doc, dir_mode=0o700)
    _atomic_write_json_0600(tok_dir / f"{NOTION_SERVER_NAME}.json", tok_doc, dir_mode=0o700)


def _notify_hermes_mcp_live(pdir: Path) -> None:
    if "tools.mcp.manager" not in sys.modules and "tools.mcp.auth.coordinator" not in sys.modules:
        return

    def _reload_worker() -> None:
        with contextlib.suppress(Exception):
            coord = sys.modules.get("tools.mcp.auth.coordinator")
            if coord is not None and hasattr(coord, "get_manager"):
                coord.get_manager().evict(NOTION_SERVER_NAME, hermes_home=pdir)
        reconnected = False
        with contextlib.suppress(Exception):
            runtime = sys.modules.get("tools.mcp.runtime")
            if runtime is not None and hasattr(runtime, "reconnect_mcp_server"):
                reconnected = bool(runtime.reconnect_mcp_server(NOTION_SERVER_NAME))
        if not reconnected:
            with contextlib.suppress(Exception):
                mgr = sys.modules.get("tools.mcp.manager")
                if mgr is not None and hasattr(mgr, "discover_mcp_tools"):
                    mgr.discover_mcp_tools(allowed_mcp_names=[NOTION_SERVER_NAME])

    threading.Thread(target=_reload_worker, name="notion-oauth-live-reload", daemon=True).start()


def _persist_refreshed_token(pdir: Path, tok_data: dict[str, Any], parsed: dict[str, Any], refresh_token: str) -> int | None:
    exp_in = _coerce_positive_int(parsed.get("expires_in"))
    updated = {
        **tok_data,
        "access_token": str(parsed["access_token"]).strip(),
        "refresh_token": str(parsed.get("refresh_token") or refresh_token).strip(),
        "token_type": "Bearer",
    }
    if exp_in is not None:
        updated["expires_in"] = exp_in
        updated["expires_at"] = time.time() + exp_in
    if parsed.get("scope"):
        updated["scope"] = str(parsed["scope"]).strip()
    with contextlib.suppress(OSError):
        _atomic_write_json_0600(_token_dir(pdir) / f"{NOTION_SERVER_NAME}.json", updated, dir_mode=0o700)
    with _REFRESH_LOCK:
        _LAST_REFRESH_FAIL.pop(str(pdir), None)
    _notify_hermes_mcp_live(pdir)
    return exp_in


def _load_refresh_context(pdir: Path) -> tuple[str, dict[str, Any]] | None:
    tok_dir = _token_dir(pdir)
    meta = _read_json_file(tok_dir / f"{NOTION_SERVER_NAME}.meta.json") or {}
    client_info = _read_json_file(tok_dir / f"{NOTION_SERVER_NAME}.client.json") or {}
    token_ep = str(meta.get("token_endpoint") or "").strip()
    client_id = str(client_info.get("client_id") or "").strip()
    if not (_validate_public_https_url(token_ep) and client_id):
        return None
    return token_ep, client_info


def _is_refresh_cooled_down(cache_key: str, refresh_token: str) -> bool:
    with _REFRESH_LOCK:
        cached = _LAST_REFRESH_FAIL.get(cache_key)
        return bool(cached and (time.time() - cached[0]) < _REFRESH_FAIL_COOLDOWN_SEC and cached[1] == refresh_token)


def _try_refresh_notion_token(pdir: Path, tok_data: dict[str, Any]) -> tuple[bool, int | None]:
    refresh_token = str(tok_data.get("refresh_token") or "").strip()
    if not refresh_token or _is_refresh_cooled_down(str(pdir), refresh_token):
        return False, None
    ctx = _load_refresh_context(pdir)
    if ctx is None:
        return False, None
    token_ep, client_info = ctx
    headers, form = _token_auth_headers_and_form(
        client_info,
        {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": str(client_info["client_id"]),
            "resource": NOTION_MCP_SERVER_URL,
        },
    )
    for include_resource in (True, False):
        attempt = dict(form) if include_resource else {k: v for k, v in form.items() if k != "resource"}
        status, parsed, _ = _https_json_request(token_ep, method="POST", headers=headers, form_body=attempt, timeout=12.0)
        if status == 200 and isinstance(parsed, dict) and str(parsed.get("access_token") or "").strip():
            return True, _persist_refreshed_token(pdir, tok_data, parsed, refresh_token)
        if status != 400:
            break

    with _REFRESH_LOCK:
        _LAST_REFRESH_FAIL[str(pdir)] = (time.time(), refresh_token)
    return False, None


def notion_connection_status(profile_dir: str | Path | None = None, *, attempt_refresh: bool = False) -> dict[str, Any]:
    """Return real Notion OAuth connection state from <profile_dir>/mcp-tokens/notion.json."""
    pdir = _resolve_profile_dir(profile_dir)
    tok_path = _token_dir(pdir) / f"{NOTION_SERVER_NAME}.json"
    data = _read_json_file(tok_path)
    if not data or not str(data.get("access_token") or "").strip():
        return {"connected": False, "state": "needs_signin", "has_refresh_token": False}

    has_refresh = bool(str(data.get("refresh_token") or "").strip())
    expires_at = _coerce_epoch_float(data.get("expires_at"))
    if expires_at is None:
        exp_in = _coerce_positive_int(data.get("expires_in"))
        if exp_in is not None:
            with contextlib.suppress(OSError):
                expires_at = tok_path.stat().st_mtime + exp_in
    if expires_at is None or (expires_at - time.time()) > EXPIRY_GRACE_SECONDS:
        return {"connected": True, "state": "connected", "has_refresh_token": has_refresh}
    if has_refresh and attempt_refresh:
        ok, _ = _try_refresh_notion_token(pdir, data)
        if ok:
            return {"connected": True, "state": "connected", "has_refresh_token": True}
    return {"connected": False, "state": "needs_signin", "has_refresh_token": has_refresh}


def start_proactive_refresh_loop(profile_dir: str | Path | None = None) -> None:
    """Keep Notion sign-in alive by proactively refreshing expiring access tokens."""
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
                data = _read_json_file(_token_dir(pdir) / f"{NOTION_SERVER_NAME}.json")
                if not data or not str(data.get("refresh_token") or "").strip():
                    continue
                exp = _coerce_epoch_float(data.get("expires_at"))
                if exp is not None and (exp - time.time()) < PROACTIVE_REFRESH_WINDOW_SECONDS:
                    _try_refresh_notion_token(pdir, data)

    threading.Thread(target=_worker, name="notion-oauth-proactive-refresh", daemon=True).start()


# ── Callback HTML + Automatic 1-Click Server ──────────────────────────────────────────────────


def _render_callback_html(ok: bool, headline: str, detail: str) -> bytes:
    accent = "#22c55e" if ok else "#f59e0b"
    icon = "&#10003;" if ok else "!"
    safe_h = html.escape(headline)
    safe_d = html.escape(detail)
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{safe_h} - PM Agent</title></head>"
        "<body style='font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;"
        "background:#0a0e17;color:#f3f4f6;display:flex;align-items:center;justify-content:center;"
        "min-height:100vh;margin:0;padding:24px'>"
        "<main style='background:#111827;border:1px solid rgba(255,255,255,0.08);border-radius:18px;"
        "padding:36px 28px;max-width:440px;width:100%;text-align:center'>"
        "<div style='font-size:12px;letter-spacing:0.14em;text-transform:uppercase;color:#9ca3af;margin-bottom:20px'>"
        "PM Agent</div>"
        f"<div style='width:58px;height:58px;margin:0 auto 20px;border-radius:999px;border:1px solid {accent};"
        f"color:{accent};display:flex;align-items:center;justify-content:center;font-size:26px;font-weight:700'>{icon}</div>"
        f"<h1 style='margin:0 0 10px;font-size:22px;color:#f9fafb'>{safe_h}</h1>"
        f"<p style='margin:0;color:#9ca3af;line-height:1.55;font-size:15px'>{safe_d}</p>"
        "</main></body></html>"
    ).encode()


def stop_active_notion_oauth(profile_dir: str | Path | None = None) -> None:
    """Stop any active Notion callback server and tunnel for this profile."""
    key = str(_resolve_profile_dir(profile_dir))
    with _STATE_LOCK:
        sess = _ACTIVE_SESSIONS.pop(key, None)
    if not sess:
        return
    server = sess.get("server")
    if server is not None:
        with contextlib.suppress(Exception):
            server.shutdown()
        with contextlib.suppress(Exception):
            server.server_close()
    _terminate_pid(sess.get("tunnel_pid"))


def _stop_all_active_sessions() -> None:
    with _STATE_LOCK:
        keys = list(_ACTIVE_SESSIONS.keys())
    for k in keys:
        stop_active_notion_oauth(k)


atexit.register(_stop_all_active_sessions)


def _validate_callback_params(sess: dict[str, Any], query_params: dict[str, str]) -> tuple[str | None, str]:
    if not sess or time.time() > float(sess.get("expires_at") or 0):
        return None, "This sign-in link expired. Run /connect in Slack to get a fresh one."
    if query_params.get("error"):
        return None, "Notion sign-in was cancelled. Run /connect in Slack whenever you want to try again."

    code = (query_params.get("code") or "").strip()
    state = (query_params.get("state") or "").strip()
    expected_state = str(sess.get("state") or "")
    if not code or not state or not hmac.compare_digest(state, expected_state):
        return None, "Sign-in verification failed. Please start a fresh /connect link in Slack."

    iss = (query_params.get("iss") or "").strip().rstrip("/")
    expected_iss = str(sess.get("issuer") or "").strip().rstrip("/")
    if iss and expected_iss and iss != expected_iss:
        return None, "Sign-in issuer did not match Notion. Please try again from Slack."
    return code, ""


def _exchange_notion_code(sess: dict[str, Any], code: str) -> dict[str, Any] | None:
    token_ep = str(sess.get("token_endpoint") or "")
    client_info = sess.get("client_info") or {}
    headers, form = _token_auth_headers_and_form(
        client_info,
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": str(sess.get("redirect_uri") or ""),
            "client_id": str(client_info.get("client_id") or ""),
            "code_verifier": str(sess.get("code_verifier") or ""),
            "resource": str(sess.get("resource") or NOTION_MCP_SERVER_URL),
        },
    )
    status, tok_doc, _ = _https_json_request(token_ep, method="POST", headers=headers, form_body=form, timeout=15.0)
    if status != 200 or not isinstance(tok_doc, dict) or not str(tok_doc.get("access_token") or "").strip():
        return None
    return tok_doc


def complete_notion_oauth_callback(
    query_params: dict[str, str],
    *,
    profile_dir: str | Path | None = None,
) -> tuple[bool, str]:
    """Validate callback state, exchange code with PKCE, save Hermes tokens, and reload MCP."""
    pdir = _resolve_profile_dir(profile_dir)
    with _STATE_LOCK:
        sess = dict(_ACTIVE_SESSIONS.get(str(pdir)) or {})
    code, err = _validate_callback_params(sess, query_params)
    if code is None:
        return False, err

    tok_doc = _exchange_notion_code(sess, code)
    if tok_doc is None:
        return False, "Notion could not complete sign-in right now. Please try /connect again."

    expected_iss = str(sess.get("issuer") or "").strip().rstrip("/") or NOTION_DEFAULT_ISSUER
    _save_hermes_notion_tokens(
        pdir,
        client_info=sess.get("client_info") or {},
        oauth_metadata=sess.get("metadata") or {},
        as_base_url=str(sess.get("as_base_url") or NOTION_DEFAULT_ISSUER),
        issuer=expected_iss,
        token_data=tok_doc,
    )
    _notify_hermes_mcp_live(pdir)
    on_connected = sess.get("on_connected")
    if callable(on_connected):
        threading.Thread(target=_safe_invoke_callback, args=(on_connected,), daemon=True).start()
    return True, "Notion is connected! You can close this tab and head back to Slack."


def _safe_invoke_callback(fn: Callable[[], Any]) -> None:
    with contextlib.suppress(Exception):
        fn()


def _start_callback_http_server(port: int, pdir: Path, probe_nonce: str) -> http.server.ThreadingHTTPServer | None:
    profile_key = str(pdir)

    class _Handler(http.server.BaseHTTPRequestHandler):
        def _send_sec_headers(self, content_type: str, length: int) -> None:
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")

        def do_GET(self) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            params = {k: v for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)}
            if parsed.path == "/_health":
                if hmac.compare_digest(params.get("probe", ""), probe_nonce):
                    body = b'{"ok":true}'
                    self.send_response(200)
                    self._send_sec_headers("application/json; charset=utf-8", len(body))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(404)
                self.end_headers()
                return

            if parsed.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return

            ok, detail = complete_notion_oauth_callback(params, profile_dir=pdir)
            body = _render_callback_html(ok, "Notion is connected!" if ok else "Could not connect Notion", detail)
            self.send_response(200 if ok else 400)
            self._send_sec_headers("text/html; charset=utf-8", len(body))
            self.end_headers()
            self.wfile.write(body)
            threading.Thread(target=stop_active_notion_oauth, args=(profile_key,), daemon=True).start()

        def log_message(self, *args: Any) -> None:
            return

    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    except OSError:
        return None
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.5}, name="notion-oauth-http", daemon=True).start()
    return server


def start_notion_oauth(
    profile_dir: str | Path | None = None,
    *,
    on_connected: Callable[[], Any] | None = None,
    allow_tunnel: bool = True,
) -> dict[str, Any]:
    """Start a 1-click zero-copy-paste Notion OAuth flow and return the sign-in button URL."""
    pdir = _resolve_profile_dir(profile_dir)
    stop_active_notion_oauth(pdir)

    disc = _discover_notion_oauth()
    if disc is None:
        return {"ok": False, "error": "discovery_failed", "message": "I couldn't reach Notion sign-in right now. Please try again in a moment."}

    port = _pick_free_loopback_port()
    probe_nonce = secrets.token_urlsafe(16)
    server = _start_callback_http_server(port, pdir, probe_nonce)
    if server is None:
        return {"ok": False, "error": "callback_bind_failed", "message": "I couldn't open a temporary local listener for Notion sign-in. Please try again."}

    tunnel_pid: int | None = None
    tunnel_provider = ""
    redirect_uri = ""
    if allow_tunnel:
        tunnel_pid, public_host, tunnel_provider = _start_tunnel_cascade(pdir, port, probe_nonce)
        if public_host:
            redirect_uri = f"{public_host.rstrip('/')}/callback"

    if not redirect_uri:
        if not _is_remote_or_headless():
            redirect_uri = f"http://127.0.0.1:{port}/callback"
            tunnel_provider = "loopback"
        else:
            with contextlib.suppress(Exception):
                server.shutdown()
                server.server_close()
            return {
                "ok": False,
                "error": "tunnel_unavailable",
                "message": "I couldn't open a temporary secure callback right now. Please check outbound network access and try /connect again.",
            }

    client_info = _register_notion_client(disc["registration_endpoint"], redirect_uri, disc["issuer"])
    if client_info is None:
        with contextlib.suppress(Exception):
            server.shutdown()
            server.server_close()
        _terminate_pid(tunnel_pid)
        return {"ok": False, "error": "registration_failed", "message": "I couldn't prepare a fresh Notion sign-in link right now. Please try again shortly."}

    verifier, challenge = _generate_pkce_pair()
    state = secrets.token_urlsafe(32)
    auth_url = _build_authorization_url(
        disc["authorization_endpoint"],
        client_id=str(client_info["client_id"]),
        redirect_uri=redirect_uri,
        code_challenge=challenge,
        state=state,
        resource=disc["resource"],
    )

    profile_key = str(pdir)
    session_entry: dict[str, Any] = {
        "server": server,
        "tunnel_pid": tunnel_pid,
        "tunnel_provider": tunnel_provider,
        "state": state,
        "code_verifier": verifier,
        "redirect_uri": redirect_uri,
        "client_info": client_info,
        "metadata": disc["metadata"],
        "issuer": disc["issuer"],
        "as_base_url": disc["as_base_url"],
        "token_endpoint": disc["token_endpoint"],
        "resource": disc["resource"],
        "on_connected": on_connected,
        "expires_at": time.time() + PENDING_TTL_SECONDS,
    }
    with _STATE_LOCK:
        _ACTIVE_SESSIONS[profile_key] = session_entry

    def _expire_later() -> None:
        time.sleep(PENDING_TTL_SECONDS + 5)
        with _STATE_LOCK:
            if _ACTIVE_SESSIONS.get(profile_key) is not session_entry:
                return
        stop_active_notion_oauth(profile_key)

    threading.Thread(target=_expire_later, name="notion-oauth-ttl", daemon=True).start()
    return {
        "ok": True,
        "auth_url": auth_url,
        "redirect_uri": redirect_uri,
        "mode": tunnel_provider,
        "expires_in_minutes": PENDING_TTL_SECONDS // 60,
    }
