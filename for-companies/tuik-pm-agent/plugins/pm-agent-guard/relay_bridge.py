"""Shared Tuik Slack Relay Socket Mode bridge (-relaybridge-).

Installs an idempotent single wrapper on `slack_sdk.web.async_base_client.AsyncBaseClient.api_call`
so multiple Slack-capable Tuik profiles in a multiplexed gateway never stack duplicate wrappers.
Validates profile paths against traversal and enforces HTTPS for non-loopback relay URLs.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
from pathlib import Path
import urllib.parse
import urllib.request
from typing import Any


def _safe_profile_env_path(slug: str, profiles_root: Path) -> Path | None:
    clean = (slug or "").strip()
    if not clean or "\x00" in clean or "/" in clean or "\\" in clean or ".." in clean or clean in {".", ".."}:
        return None
    root = profiles_root.resolve()
    for name in (clean, f"tuik-{clean}") if not clean.startswith("tuik-") else (clean,):
        dest = (root / name / ".env").resolve()
        if dest.is_relative_to(root) and dest.is_file():
            return dest
    return None


def _parse_relay_env_file(path: Path) -> tuple[str, str]:
    vals: dict[str, str] = {}
    with contextlib.suppress(OSError):
        for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = raw.strip()
            if s and not s.startswith("#") and "=" in s:
                k, v = s.split("=", 1)
                vals[k.strip()] = v.strip().strip('"').strip("'")
    return vals.get("SLACK_RELAY_URL", ""), vals.get("SLACK_RELAY_SECRET", "")


def _read_profile_relay_cfg(slug: str, profile_home: Path) -> tuple[str, str]:
    candidates: list[Path] = []
    if slug_env := _safe_profile_env_path(slug, profile_home.parent):
        candidates.append(slug_env)
    own_env = profile_home / ".env"
    if own_env.is_file() and own_env not in candidates:
        candidates.append(own_env)
    for p in candidates:
        relay_url, relay_secret = _parse_relay_env_file(p)
        if relay_url and relay_secret:
            return relay_url, relay_secret
    relay_url = os.environ.get("SLACK_RELAY_URL", "").strip()
    relay_secret = os.environ.get("SLACK_RELAY_SECRET", "").strip()
    return (relay_url, relay_secret) if (relay_url and relay_secret) else ("", "")


def _validate_relay_http_url(url: str) -> str:
    parsed = urllib.parse.urlparse((url or "").strip())
    if parsed.scheme == "https" and parsed.netloc:
        return url.strip()
    if parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"}:
        return url.strip()
    raise ValueError(f"Unsupported relay URL: {url!r}")


def _fetch_remote_ws_url(relay_url: str, relay_secret: str, slug: str) -> str:
    http_base = relay_url.rstrip("/").replace("wss://", "https://").replace("ws://", "http://")
    ticket_url = _validate_relay_http_url(f"{http_base}/vps/socket-mode-ticket/{urllib.parse.quote(slug, safe='')}")
    req = urllib.request.Request(  # noqa: S310  # nosec B310
        ticket_url,
        data=b"{}",
        headers={
            "Content-Type": "application/json",
            "X-VPS-Claim-Secret": relay_secret,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310  # nosec B310
        data = json.loads(resp.read().decode("utf-8"))
    if not data.get("ok") or not data.get("ws_url"):
        raise RuntimeError(f"Relay ticket error: {data}")
    return str(data["ws_url"])


def _extract_relay_auth(client: Any, kwargs: dict[str, Any]) -> str:
    hdrs = kwargs.get("headers") or {}
    params = kwargs.get("params") or {}
    return str(
        params.get("token")
        or params.get("app_token")
        or hdrs.get("Authorization")
        or getattr(client, "token", "")
        or ""
    )


def install_relay_socket_mode_bridge(profile_home: Path) -> None:
    """Patch slack_sdk once per process to route `-relaybridge-` app tokens to Tuik Slack Relay."""
    try:
        from slack_sdk.web.async_base_client import AsyncBaseClient
        from slack_sdk.web.async_slack_response import AsyncSlackResponse
    except Exception:
        return

    if getattr(AsyncBaseClient, "_tuik_relay_bridge_installed", False):
        return
    orig_api_call = getattr(AsyncBaseClient, "_tuik_orig_api_call", None) or AsyncBaseClient.api_call
    AsyncBaseClient._tuik_orig_api_call = orig_api_call  # type: ignore[attr-defined]

    async def _wrapped_api_call(self: Any, api_method: str, *args: Any, **kwargs: Any) -> Any:
        if api_method == "apps.connections.open":
            auth = _extract_relay_auth(self, kwargs)
            if "-relaybridge-" in auth:
                slug = auth.split("-relaybridge-", 1)[1].strip() or profile_home.name
                relay_url, relay_secret = _read_profile_relay_cfg(slug, profile_home)
                if relay_url and relay_secret:
                    ws_url = await asyncio.to_thread(_fetch_remote_ws_url, relay_url, relay_secret, slug)
                    api_url = f"{relay_url.rstrip('/')}/api/apps.connections.open"
                else:
                    ws_base = (os.environ.get("TUIK_SLACK_RELAY_WS_BASE") or "ws://127.0.0.1:8789").rstrip("/")
                    ws_url = f"{ws_base}/vps/socket-mode/{slug}"
                    api_url = "http://127.0.0.1:8789/api/apps.connections.open"
                return AsyncSlackResponse(
                    client=self,
                    http_verb="POST",
                    api_url=api_url,
                    req_args={},
                    data={"ok": True, "url": ws_url},
                    headers={},
                    status_code=200,
                )
        return await orig_api_call(self, api_method, *args, **kwargs)

    AsyncBaseClient.api_call = _wrapped_api_call
    AsyncBaseClient._tuik_relay_bridge_installed = True  # type: ignore[attr-defined]
