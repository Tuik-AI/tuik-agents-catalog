#!/usr/bin/env python3
"""Tuik Agents Catalog interactive and targeted self-hosted installer.

Stdlib-only Python 3.10+ wizard:
  Step 0: 24/7 server vs local computer check
  Step 1: 3-category agent picker (For Founders, For Companies, For Everyone) + language
  Step 2: Agent engine, Second Brain storage (if needed), and extra component checks
  Step 3: Isolated agent profile setup + path hydration
  Step 4: Guided provider accounts (prefills saved keys + live validation)
  Step 5: 1-tap Telegram bot setup or 1-click Slack app setup + verified launch
"""

from __future__ import annotations

import argparse
import contextlib
import getpass
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

try:
    from . import oauth_helper
    from . import profile_ops as _profile_ops
    from . import tuikbrain_setup as _tb_setup
    from .languages import (
        _PICKER_SHORT_LABELS,
        SUPPORTED_LANGUAGES,
        language_label,
        normalize_language,
        resolve_language_choice,
    )
    from .profile_ops import (
        LEGACY_RUNTIME_MARKERS,
        SETUP_STATE_FILENAME,
        SETUP_STEP_MILESTONES,
        UPGRADE_PROTECTED_DIRS,
        UPGRADE_PROTECTED_FILES,
        _agent_oauth_specs,
        _find_incomplete_agents,
        _is_specific_channel_configured,
        _mark_setup_steps,
        _remove_setup_state,
        _summarize_setup_progress,
        collect_saved_provider_keys,
        get_agent_install_status,
        hydrate_profile_placeholders,
        is_agent_incomplete,
        is_agent_installed,
        load_setup_state,
        mark_setup_step,
        read_env_file,
        save_setup_state,
        update_slack_admin_in_config,
        write_env_atomic,
    )
    from .runtime_env import (
        UV_INSTALL_CMD,
        _ensure_git_installed,
        _install_report_tunnel,
        _run_bash_command,
        _verify_gateway_running,
        find_hermes_binary,
        find_hermes_venv_python,
        find_report_tunnel_binary,
        find_uv_binary,
        install_python_packages,
    )
    from .tuikbrain_setup import find_tuikbrain_binary
    from .yaml_manifest import build_slack_one_click_url, parse_simple_yaml
except ImportError:  # pragma: no cover - direct script execution
    import oauth_helper  # type: ignore[no-redef]
    import profile_ops as _profile_ops  # type: ignore[no-redef]
    import tuikbrain_setup as _tb_setup  # type: ignore[no-redef]
    from languages import (  # type: ignore[no-redef]
        _PICKER_SHORT_LABELS,
        SUPPORTED_LANGUAGES,
        language_label,
        normalize_language,
        resolve_language_choice,
    )
    from profile_ops import (  # type: ignore[no-redef]
        LEGACY_RUNTIME_MARKERS,
        SETUP_STATE_FILENAME,
        SETUP_STEP_MILESTONES,
        UPGRADE_PROTECTED_DIRS,
        UPGRADE_PROTECTED_FILES,
        _agent_oauth_specs,
        _find_incomplete_agents,
        _is_specific_channel_configured,
        _mark_setup_steps,
        _remove_setup_state,
        _summarize_setup_progress,
        collect_saved_provider_keys,
        get_agent_install_status,
        hydrate_profile_placeholders,
        is_agent_incomplete,
        is_agent_installed,
        load_setup_state,
        mark_setup_step,
        read_env_file,
        save_setup_state,
        update_slack_admin_in_config,
        write_env_atomic,
    )
    from runtime_env import (  # type: ignore[no-redef]
        UV_INSTALL_CMD,
        _ensure_git_installed,
        _install_report_tunnel,
        _run_bash_command,
        _verify_gateway_running,
        find_hermes_binary,
        find_hermes_venv_python,
        find_report_tunnel_binary,
        find_uv_binary,
        install_python_packages,
    )
    from tuikbrain_setup import find_tuikbrain_binary  # type: ignore[no-redef]
    from yaml_manifest import build_slack_one_click_url, parse_simple_yaml  # type: ignore[no-redef]

try:
    import termios
except ImportError:  # pragma: no cover - Windows fallback
    termios = None  # type: ignore[assignment]

__all__ = [
    "HERMES_INSTALL_CMD",
    "LEGACY_RUNTIME_MARKERS",
    "SETUP_STATE_FILENAME",
    "SETUP_STEP_MILESTONES",
    "SUPPORTED_LANGUAGES",
    "TUIK_RELAY_BASE_URL",
    "UPGRADE_PROTECTED_DIRS",
    "UPGRADE_PROTECTED_FILES",
    "USE_COLOR",
    "USE_UNICODE",
    "UV_INSTALL_CMD",
    "PromptIO",
    "bold",
    "build_slack_one_click_url",
    "cyan",
    "dim",
    "find_hermes_binary",
    "find_hermes_venv_python",
    "find_report_tunnel_binary",
    "find_tuikbrain_binary",
    "find_uv_binary",
    "get_agent_install_status",
    "green",
    "hydrate_profile_placeholders",
    "install_python_packages",
    "is_agent_incomplete",
    "is_agent_installed",
    "language_label",
    "load_catalog",
    "load_setup_state",
    "main",
    "mark_setup_step",
    "mask_secret_hint",
    "normalize_language",
    "parse_args",
    "parse_simple_yaml",
    "print_agent_list",
    "print_box",
    "print_step",
    "read_env_file",
    "red",
    "relay_ack_claim",
    "relay_create_public_slot",
    "relay_poll_claim",
    "resolve_agent",
    "resolve_category",
    "resolve_language_choice",
    "save_setup_state",
    "slack_auth_test",
    "stage_isolated_profile",
    "step_0_vps_check",
    "step_1_pick_agent",
    "step_1b_pick_language",
    "step_2_engine_check",
    "step_4_api_keys",
    "step_5_channel_and_launch",
    "telegram_detect_user_id",
    "telegram_get_me",
    "update_slack_admin_in_config",
    "upgrade_isolated_profile",
    "validate_provider_key",
    "write_env_atomic",
    "yellow",
]

HERMES_INSTALL_CMD = (
    "curl -fsSL https://hermes-agent.nousresearch.com/install.sh "
    "| bash -s -- --skip-setup --no-gateway-service"
)
TUIK_RELAY_BASE_URL = os.environ.get("TUIK_RELAY_BASE_URL", "https://tuik.ai/brain-relay").rstrip("/")
_MAX_HTTP_BYTES = 1024 * 1024

_DEFAULT_BOT_PRESETS: dict[str, str] = {
    "tuikbrain-agent": "tuikbrain",
    "tuik-linkedin-agent": "linkedin_agent",
    "tuik-competitor-analysis-agent": "competitor_agent",
    "tuik-lead-sourcing-agent": "lead_sourcing_agent",
    "tuik-recruiter-agent": "recruiter_agent",
    "tuik-seo-agent": "seo_agent",
    "tuik-parenting-agent": "parenting_agent",
    "tuik-astrology-agent": "astrology_agent",
    "tuik-english-coach-agent": "english_coach",
    "tuik-upwork-agent": "upwork_agent",
}

_TUIKBRAIN_SYNC_KEYS = frozenset({"OPENROUTER_API_KEY", "COMPOSIO_API_KEY", "TREG_TOKEN"})


# ── Terminal Formatting (ANSI + UTF-8 with clean ASCII fallback) ──────────────────────────────

USE_COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def _supports_utf8() -> bool:
    enc = (getattr(sys.stdout, "encoding", None) or "").lower()
    if "utf" in enc:
        return True
    locale_hint = f"{os.environ.get('LC_ALL', '')} {os.environ.get('LANG', '')}".lower()
    return "utf" in locale_hint


USE_UNICODE = _supports_utf8()


def _c(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if USE_COLOR else text


def bold(text: str) -> str:
    return _c("1", text)


def dim(text: str) -> str:
    return _c("2", text)


def red(text: str) -> str:
    return _c("31", text)


def green(text: str) -> str:
    return _c("32", text)


def yellow(text: str) -> str:
    return _c("33", text)


def cyan(text: str) -> str:
    return _c("36", text)


def _strip_ansi(text: str) -> str:
    return re.sub(r"\033\[[0-9;]*m", "", text)


def _sym(unicode_char: str, ascii_fallback: str) -> str:
    return unicode_char if USE_UNICODE else ascii_fallback


def _fmt() -> dict[str, Any]:
    return {
        "bold": bold,
        "dim": dim,
        "red": red,
        "green": green,
        "yellow": yellow,
        "cyan": cyan,
        "ok_sym": _sym("✓", "[ok]"),
    }


def print_box(lines: list[str], *, title: str = "", border_fn: Any = dim, width: int = 66) -> None:
    content_width = max(width - 4, *(len(_strip_ansi(ln)) for ln in lines), len(_strip_ansi(title)) + 2)
    tl, tr, bl, br, hz, vt = (
        ("╭", "╮", "╰", "╯", "─", "│") if USE_UNICODE else ("+", "+", "+", "+", "-", "|")
    )
    if title:
        clean_title = f" {title} "
        rem = max(0, content_width + 2 - len(_strip_ansi(clean_title)) - 1)
        top_line = f"{border_fn(tl + hz)}{bold(clean_title)}{border_fn(hz * rem + tr)}"
    else:
        top_line = border_fn(f"{tl}{hz * (content_width + 2)}{tr}")
    bot_line = border_fn(f"{bl}{hz * (content_width + 2)}{br}")

    print()
    print(top_line)
    for ln in lines:
        pad = max(0, content_width - len(_strip_ansi(ln)))
        print(f"{border_fn(vt)} {ln}{' ' * pad} {border_fn(vt)}")
    print(bot_line)


def print_step(step_num: int, total: int, title: str) -> None:
    bar = _sym("─", "-") * 58
    print(f"\n{dim(bar)}")
    print(f"  {cyan(f'Step {step_num} of {total}')}  {bold(title)}")
    print(dim(bar))


def mask_secret_hint(value: str) -> str:
    s = (value or "").strip()
    return "****" if len(s) <= 8 else f"{s[:4]}...{s[-4:]}"


# ── TTY Input Helpers (Safe under `curl ... | bash`, masked secrets, clean EOF) ──────────────


class PromptIO:
    """Reads interactive answers from stdin or /dev/tty when piped, with masked secrets."""

    def __init__(self, *, non_interactive: bool = False) -> None:
        self.non_interactive = non_interactive
        self._tty_in: Any = None
        if not non_interactive and not sys.stdin.isatty():
            with contextlib.suppress(OSError):
                self._tty_in = open("/dev/tty", encoding="utf-8")  # noqa: SIM115

    def close(self) -> None:
        if self._tty_in is not None:
            with contextlib.suppress(OSError):
                self._tty_in.close()
            self._tty_in = None

    def _active_stream(self) -> Any:
        return self._tty_in if self._tty_in is not None else sys.stdin

    def _readline_required(self, stream: Any) -> str:
        line = stream.readline()
        if line == "":
            raise EOFError("Input stream closed.")
        return line.strip()

    def ask(self, prompt: str, *, default: str = "") -> str:
        if self.non_interactive:
            return default
        suffix = f" [{default}]" if default else ""
        sys.stdout.write(f"{prompt}{suffix}: ")
        sys.stdout.flush()
        val = self._readline_required(self._active_stream())
        return val if val else default

    def _ask_secret_termios(self, stream: Any, full_prompt: str) -> str | None:
        if termios is None:
            return None
        try:
            fd = stream.fileno()
            if not os.isatty(fd):
                return None
            old_attrs = termios.tcgetattr(fd)
            new_attrs = list(old_attrs)
            new_attrs[3] = new_attrs[3] & ~termios.ECHO
            sys.stdout.write(full_prompt)
            sys.stdout.flush()
            try:
                termios.tcsetattr(fd, termios.TCSADRAIN, new_attrs)
                line = stream.readline()
            finally:
                termios.tcsetattr(fd, termios.TCSADRAIN, old_attrs)
                sys.stdout.write("\n")
                sys.stdout.flush()
            if line == "":
                raise EOFError("Input stream closed.")
            return line.strip()
        except EOFError:
            raise
        except (OSError, ValueError, AttributeError, termios.error):
            return None

    def ask_secret(self, prompt: str, *, default: str = "") -> str:
        if self.non_interactive:
            return default
        full_prompt = f"{prompt}: "
        stream = self._active_stream()
        masked = self._ask_secret_termios(stream, full_prompt)
        if masked is not None:
            return masked if masked else default
        if sys.stdin.isatty():
            val = getpass.getpass(full_prompt).strip()
            return val if val else default
        sys.stdout.write(full_prompt)
        sys.stdout.flush()
        val = self._readline_required(stream)
        return val if val else default

    def confirm(self, prompt: str, *, default: bool = True) -> bool:
        if self.non_interactive:
            return default
        hint = "Y/n" if default else "y/N"
        ans = self.ask(f"{prompt} ({hint})", default="y" if default else "n").lower()
        if ans in ("y", "yes"):
            return True
        if ans in ("n", "no", "skip"):
            return False
        return default


# ── Catalog Loading & Resolution ──────────────────────────────────────────────────────────────


def load_catalog(catalog_dir: Path) -> dict[str, Any]:
    path = catalog_dir / "catalog.json"
    if not path.is_file():
        raise FileNotFoundError(f"catalog.json not found in {catalog_dir}")
    return json.loads(path.read_text(encoding="utf-8"))


def resolve_agent(catalog: dict[str, Any], raw_query: str) -> dict[str, Any] | None:
    q = (raw_query or "").strip().lower()
    if not q:
        return None
    for agent in catalog["agents"]:
        candidates = {
            agent["slug"].lower(),
            agent["short_slug"].lower(),
            *(a.lower() for a in agent.get("aliases", [])),
        }
        if q in candidates:
            return agent
    return None


def _agent_status_badge(home_dir: Path, agent: dict[str, Any]) -> str:
    status = get_agent_install_status(home_dir, agent)
    if status == "installed":
        return green(" (Already installed)")
    if status == "incomplete":
        return yellow(" (Setup incomplete)")
    return ""


def print_agent_list(catalog: dict[str, Any], home_dir: Path | None = None) -> None:
    count = len(catalog.get("agents", []))
    effective_home = home_dir if home_dir is not None else Path.home()
    print(bold(f"\nTuik Agents Catalog ({count} free self-hosted agents)\n"))
    by_cat: dict[str, list[dict[str, Any]]] = {}
    for ag in catalog["agents"]:
        by_cat.setdefault(ag["category"], []).append(ag)

    bullet = _sym("•", "-")
    for cat in catalog["categories"]:
        print(bold(cyan(f"  {cat['label']}")) + dim(f" - {cat['description']}"))
        for ag in by_cat.get(cat["id"], []):
            ch = " + ".join(c.title() for c in ag["channels"])
            badge = _agent_status_badge(effective_home, ag)
            print(f"    {bullet} {bold(ag['title'])} ({ch})  {dim(ag['short_slug'])}{badge}")
            print(f"      {ag['one_liner']}")
        print()


# ── Profile Operation Wrappers (preserve public API signatures) ──────────────────────────────


def upgrade_isolated_profile(
    *,
    catalog_dir: Path,
    agent: dict[str, Any],
    home_dir: Path,
    dry_run: bool,
    write_files: bool,
) -> Path:
    return _profile_ops.upgrade_isolated_profile(
        catalog_dir=catalog_dir,
        agent=agent,
        home_dir=home_dir,
        dry_run=dry_run,
        write_files=write_files,
        fmt=_fmt(),
    )


def stage_isolated_profile(
    *,
    catalog_dir: Path,
    agent: dict[str, Any],
    home_dir: Path,
    lang: str,
    dry_run: bool,
    write_files: bool,
) -> Path:
    return _profile_ops.stage_isolated_profile(
        catalog_dir=catalog_dir,
        agent=agent,
        home_dir=home_dir,
        lang=lang,
        dry_run=dry_run,
        write_files=write_files,
        fmt=_fmt(),
    )


# ── Live HTTPS Provider, Relay & Channel Validation ──────────────────────────────────────────


def _parse_json_or_none(raw: str) -> dict[str, Any] | None:
    if not raw.strip():
        return None
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        return None


def _https_request(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    timeout: float = 10.0,
) -> tuple[int | None, dict[str, Any] | None, str]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        return None, None, "invalid_url"
    req_headers = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)  # noqa: S310  # nosec B310
    opener = urllib.request.build_opener(oauth_helper._SafeRedirectHandler(allow_insecure_local=False))
    try:
        with opener.open(req, timeout=timeout) as resp:  # noqa: S310  # nosec B310
            raw = resp.read(_MAX_HTTP_BYTES).decode("utf-8", errors="ignore")
            return int(resp.status), _parse_json_or_none(raw), ""
    except urllib.error.HTTPError as exc:
        raw_err = ""
        with contextlib.suppress(OSError, ValueError):
            raw_err = exc.read(_MAX_HTTP_BYTES).decode("utf-8", errors="ignore")
        return int(exc.code), _parse_json_or_none(raw_err), str(exc.reason or "")
    except Exception as exc:
        return None, None, type(exc).__name__


def _validate_simple_provider(
    url: str,
    *,
    headers: dict[str, str],
    valid_codes: tuple[int, ...],
    label: str,
    method: str = "GET",
    body: dict[str, Any] | None = None,
) -> tuple[str, str]:
    code, _, _ = _https_request(url, headers=headers, method=method, body=body)
    if code in valid_codes:
        return "valid", f"{label} key verified."
    if code in (401, 403):
        return "invalid", f"{label} rejected this key as invalid or expired."
    return "unverified", f"Could not reach {label} right now (saved anyway)."


def _validate_composio_key(val: str) -> tuple[str, str]:
    code_v3, _, _ = _https_request(
        "https://backend.composio.dev/api/v3/toolkits?limit=1",
        headers={"x-api-key": val, "Accept": "application/json"},
    )
    if code_v3 == 200:
        return "valid", "Composio key verified."
    mcp_body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "tuik-installer", "version": "1.0"},
        },
    }
    code_mcp, _, _ = _https_request(
        "https://connect.composio.dev/mcp",
        headers={
            "Authorization": f"Bearer {val}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
        method="POST",
        body=mcp_body,
    )
    if code_mcp == 200:
        return "valid", "Composio Connect key verified."
    if code_v3 in (401, 403) and code_mcp in (401, 403):
        return "invalid", "Composio rejected this key as invalid or expired."
    return "unverified", "Could not reach Composio right now (saved anyway)."


def validate_provider_key(provider_key: str, raw_value: str) -> tuple[str, str]:
    """Validate an API key live without spending credits. Returns (valid|invalid|unverified, detail)."""
    val = (raw_value or "").strip().strip("`\"'")
    if len(val) < 12 or any(ch.isspace() for ch in val):
        return "invalid", "That key looks too short or contains spaces."

    if provider_key == "composio":
        return _validate_composio_key(val)

    checks: dict[str, dict[str, Any]] = {
        "openrouter": {
            "url": "https://openrouter.ai/api/v1/auth/key",
            "headers": {"Authorization": f"Bearer {val}", "Accept": "application/json"},
            "valid_codes": (200,),
            "label": "OpenRouter",
        },
        "treg": {
            "url": "https://treg.to/call/__ping_check__",
            "headers": {"X-Treg-Token": val, "Content-Type": "application/json"},
            "valid_codes": (200, 400, 404, 422),
            "label": "treg.to",
            "method": "POST",
            "body": {},
        },
        "zernio": {
            "url": "https://zernio.com/api/v1/profiles",
            "headers": {"Authorization": f"Bearer {val}", "Accept": "application/json"},
            "valid_codes": (200,),
            "label": "Zernio",
        },
        "context_dev": {
            "url": "https://api.context.dev/v1/brand/retrieve",
            "headers": {"X-API-Key": val, "Authorization": f"Bearer {val}", "Content-Type": "application/json"},
            "valid_codes": (200, 400, 422),
            "label": "Context.dev",
            "method": "POST",
            "body": {},
        },
    }
    spec = checks.get(provider_key)
    return _validate_simple_provider(**spec) if spec is not None else ("unverified", "Saved.")


def relay_create_public_slot(agent_preset: str) -> tuple[bool, dict[str, Any], str]:
    """Request an ephemeral 10-minute 1-tap Telegram bot creation link from tuik.ai."""
    code, payload, reason = _https_request(
        f"{TUIK_RELAY_BASE_URL}/public/slot",
        headers={"Accept": "application/json", "Content-Type": "application/json"},
        method="POST",
        body={"agent_type": agent_preset},
        timeout=12.0,
    )
    if code == 200 and isinstance(payload, dict) and payload.get("ok") and payload.get("deep_link"):
        return True, payload, ""
    if code == 429:
        return False, {}, "Too many quick bot links created from this network right now. Try again in a minute or paste a Telegram bot key."
    detail = str(payload["error"]) if isinstance(payload, dict) and payload.get("error") else reason
    return False, {}, detail or "Could not reach the 1-tap Telegram bot creator right now."


def relay_ack_claim(provision_token: str) -> bool:
    """Confirm claim so the temporary child bot token is wiped immediately from tuik.ai."""
    for _ in range(3):
        code, payload, _ = _https_request(
            f"{TUIK_RELAY_BASE_URL}/claim/ack",
            headers={
                "Authorization": f"Bearer {provision_token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            method="POST",
            body={},
            timeout=10.0,
        )
        if code == 200 and isinstance(payload, dict) and payload.get("ok"):
            return True
        time.sleep(0.5)
    return False


def relay_poll_claim(
    provision_token: str,
    *,
    timeout_seconds: int = 600,
    poll_interval: float = 2.5,
) -> tuple[str, dict[str, Any]]:
    """Poll tuik.ai/brain-relay/claim until the user taps Create in Telegram."""
    deadline = time.monotonic() + max(15, int(timeout_seconds))
    last_dot = time.monotonic()
    while time.monotonic() < deadline:
        code, payload, _ = _https_request(
            f"{TUIK_RELAY_BASE_URL}/claim",
            headers={"Authorization": f"Bearer {provision_token}", "Accept": "application/json"},
            method="GET",
            timeout=10.0,
        )
        if code == 200 and isinstance(payload, dict) and payload.get("status") == "ready" and payload.get("bot_token"):
            return "ready", payload
        if code in (404, 410):
            return "expired", payload if isinstance(payload, dict) else {}
        now = time.monotonic()
        if now - last_dot >= 15.0:
            remaining_min = max(1, int((deadline - now + 59) // 60))
            print(dim(f"    Still waiting for you to tap Create in Telegram ({remaining_min} min left)..."))
            last_dot = now
        time.sleep(poll_interval)
    return "timeout", {}


def telegram_get_me(bot_token: str) -> tuple[bool, str]:
    code, payload, _ = _https_request(f"https://api.telegram.org/bot{bot_token}/getMe")
    if code == 200 and isinstance(payload, dict) and payload.get("ok"):
        return True, str(payload.get("result", {}).get("username", ""))
    return False, ""


def _drain_telegram_updates(bot_token: str) -> int:
    code0, payload0, _ = _https_request(
        f"https://api.telegram.org/bot{bot_token}/getUpdates?limit=100&timeout=0",
        timeout=8.0,
    )
    if code0 != 200 or not isinstance(payload0, dict) or not payload0.get("ok"):
        return 0
    old_results = payload0.get("result") or []
    ids = [int(u["update_id"]) for u in old_results if isinstance(u, dict) and isinstance(u.get("update_id"), int)]
    if not ids:
        return 0
    offset = max(ids) + 1
    _https_request(f"https://api.telegram.org/bot{bot_token}/getUpdates?offset={offset}&limit=1&timeout=0", timeout=6.0)
    return offset


def _extract_sender_from_updates(results: list[Any], offset: int) -> tuple[tuple[str, str] | None, int]:
    for upd in results:
        if not isinstance(upd, dict):
            continue
        upd_id = upd.get("update_id")
        if isinstance(upd_id, int):
            offset = max(offset, upd_id + 1)
        msg = upd.get("message") or upd.get("edited_message") or {}
        sender = msg.get("from") or {}
        chat = msg.get("chat") or {}
        uid = sender.get("id")
        if uid and not sender.get("is_bot"):
            return (str(uid), str(chat.get("id") or uid)), offset
    return None, offset


def telegram_detect_user_id(bot_token: str, *, timeout_seconds: int = 90) -> tuple[str, str] | None:
    """Clear old updates first, then poll getUpdates until the owner taps Start."""
    offset = _drain_telegram_updates(bot_token)
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        query = f"timeout=5&offset={offset}" if offset else "timeout=5"
        code, payload, _ = _https_request(f"https://api.telegram.org/bot{bot_token}/getUpdates?{query}", timeout=10.0)
        if code == 200 and isinstance(payload, dict) and payload.get("ok"):
            found, offset = _extract_sender_from_updates(payload.get("result") or [], offset)
            if found is not None:
                return found
        time.sleep(2.0)
    return None


def _slack_auth_probe(bot_token: str) -> tuple[str, str, str, str]:
    """Return (status='valid'|'invalid'|'unverified', summary, workspace_url, team_name)."""
    code, payload, _ = _https_request(
        "https://slack.com/api/auth.test",
        headers={"Authorization": f"Bearer {bot_token}", "Content-Type": "application/json"},
        method="POST",
        body={},
    )
    if code == 200 and isinstance(payload, dict):
        if payload.get("ok"):
            team = str(payload.get("team") or "your Slack workspace").strip()
            bot_name = str(payload.get("user") or "bot").strip()
            return "valid", f"{bot_name} in {team}", str(payload.get("url") or "").strip(), team
        if payload.get("error") in ("invalid_auth", "token_revoked", "not_authed", "account_inactive"):
            return "invalid", str(payload.get("error")), "", ""
    return "unverified", "", "", ""


def slack_auth_test(bot_token: str) -> tuple[bool, str, str, str]:
    """Validate Slack Bot Token and return (ok, summary, workspace_url, team_name)."""
    status, info, ws_url, team = _slack_auth_probe(bot_token)
    return (True, info, ws_url, team) if status == "valid" else (False, "", "", "")


# ── Resume Prompts ────────────────────────────────────────────────────────────────────────────


def _print_resume_box(
    home_dir: Path,
    agent: dict[str, Any],
    *,
    extra_incomplete: list[dict[str, Any]] | None = None,
) -> None:
    completed_text, next_up_text = _summarize_setup_progress(home_dir, agent)
    lines = [
        bold(f"Unfinished setup found for {agent['title']}."),
        "",
        f"Completed: {completed_text}",
        f"Next up: {next_up_text}",
    ]
    if extra_incomplete:
        lines.extend(["", dim(f"Also unfinished: {', '.join(ag['title'] for ag in extra_incomplete)}")])
    print_box(lines, title="Resume Setup", border_fn=yellow)


def _ask_menu_choice(io: PromptIO, valid: tuple[str, ...], *, default: str = "1") -> str:
    label = ", ".join(valid[:-1]) + f", or {valid[-1]}" if len(valid) > 2 else " or ".join(valid)
    while True:
        pick = io.ask(f"  Choose {label}", default=default).strip()
        if pick in valid:
            return pick
        print(yellow(f"  Please enter {label}."))


def _prompt_resume_action(
    home_dir: Path,
    agent: dict[str, Any],
    io: PromptIO,
    *,
    dry_run: bool,
    allow_pick_different: bool,
    extra_incomplete: list[dict[str, Any]] | None = None,
) -> str:
    """Show the Resume Setup box and return 'resume', 'fresh', 'different', or 'exit'."""
    _print_resume_box(home_dir, agent, extra_incomplete=extra_incomplete)
    if io.non_interactive or dry_run:
        msg = (
            f"  [preview] Would continue setting up {agent['title']} where you left off."
            if dry_run
            else f"  Continuing {agent['title']} setup where you left off."
        )
        print(dim(msg))
        return "resume"

    if allow_pick_different:
        print(f"  1. Continue setting up {agent['title']} where you left off (recommended)")
        print("  2. Pick a different agent")
        print(f"  3. Start {agent['title']} setup fresh")
        return {"1": "resume", "2": "different", "3": "fresh"}[_ask_menu_choice(io, ("1", "2", "3"))]

    print("  1. Continue where you left off (recommended)")
    print("  2. Start fresh")
    print("  3. Exit")
    return {"1": "resume", "2": "fresh", "3": "exit"}[_ask_menu_choice(io, ("1", "2", "3"))]


# ── Step 0 & Step 1: Server Check, Category & Agent Picker, Language ─────────────────────────


def step_0_vps_check(
    catalog: dict[str, Any],
    io: PromptIO,
    *,
    dry_run: bool,
    target_agent: dict[str, Any] | None = None,
) -> bool:
    print_step(0, 5, "Where will this agent run?")
    print("  Your agent runs privately on your own computer or a small 24/7 server.")
    print("  A 24/7 server keeps Telegram and Slack replies instant even when your laptop is closed.")
    print()

    bullet = _sym("•", "-")
    vps_opts = catalog.get("vps_options", [])
    if vps_opts:
        print(bold("  Need an affordable 24/7 server?"))
        for opt in vps_opts:
            print(f"    {bullet} {bold(opt['label'])}: {opt['detail']}")
            print(f"      {cyan(opt['url'])}")
        print()

    if io.non_interactive or dry_run:
        return True

    print("  1. I am already on my 24/7 server")
    print("  2. I am installing on my Mac or computer")
    print("  3. I want to grab a 24/7 server first and come back")
    choice = io.ask("  Choose 1, 2, or 3", default="1")
    if choice == "3":
        rerun_cmd = (
            f"{catalog['install_command']} -s -- {target_agent['slug']}"
            if target_agent is not None
            else catalog["install_command"]
        )
        print("\n  Grab a server from one of the links above, sign in to it, and run this command again:")
        print(f"    {bold(rerun_cmd)}\n")
        return False
    return True


def _build_category_groups(catalog: dict[str, Any]) -> list[tuple[dict[str, Any], list[dict[str, Any]]]]:
    by_cat: dict[str, list[dict[str, Any]]] = {}
    for ag in catalog.get("agents", []):
        by_cat.setdefault(str(ag.get("category") or "other"), []).append(ag)

    groups: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
    seen_ids: set[str] = set()
    for cat in catalog.get("categories", []):
        cat_id = str(cat.get("id") or "")
        cat_agents = by_cat.get(cat_id, [])
        if cat_agents:
            groups.append((cat, cat_agents))
            seen_ids.add(cat_id)

    for cat_id, cat_agents in by_cat.items():
        if cat_id not in seen_ids and cat_agents:
            fallback_cat = {
                "id": cat_id,
                "label": cat_agents[0].get("category_label") or cat_id.replace("-", " ").title(),
                "description": "",
            }
            groups.append((fallback_cat, cat_agents))
    return groups


def resolve_category(
    groups: list[tuple[dict[str, Any], list[dict[str, Any]]]],
    raw_query: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
    q = " ".join((raw_query or "").strip().lower().replace("_", "-").split())
    if not q:
        return None
    q_nodash = q.replace("-", " ")
    for cat, agents in groups:
        cat_id = str(cat.get("id") or "").strip().lower()
        cat_label = str(cat.get("label") or "").strip().lower()
        short_id = cat_id[4:] if cat_id.startswith("for-") else cat_id
        short_label = cat_label[4:] if cat_label.startswith("for ") else cat_label
        candidates = {cat_id, cat_id.replace("-", " "), cat_label, short_id, short_id.replace("-", " "), short_label}
        if q in candidates or q_nodash in candidates:
            return cat, agents
    return None


def _filter_category_agents(cat_agents: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    if not query:
        return cat_agents
    q_low = query.lower()
    return [
        ag
        for ag in cat_agents
        if q_low in ag["title"].lower() or q_low in ag["slug"].lower() or q_low in ag.get("one_liner", "").lower()
    ]


def _render_category_page(
    cat: dict[str, Any],
    page_agents: list[dict[str, Any]],
    *,
    effective_home: Path,
    start: int,
    end: int,
    total_visible: int,
    page: int,
    total_pages: int,
    use_paging: bool,
    query: str,
    allow_back: bool,
) -> None:
    header_meta = f"{total_visible} {'agent' if total_visible == 1 else 'agents'}"
    if use_paging and total_pages > 1:
        header_meta = f"showing {start + 1}-{end} of {total_visible}"
    if query:
        header_meta = f"filter '{query}': {header_meta}"

    print()
    print(bold(cyan(f"  {cat['label']}")) + dim(f" ({header_meta})"))
    if cat.get("description") and not query:
        print(dim(f"  {cat['description']}"))
    print()

    if not page_agents:
        print(yellow(f"  No agents matched '{query}' in {cat['label']}."))
    else:
        for offset, ag in enumerate(page_agents, start=start + 1):
            channels = " / ".join(c.title() for c in ag["channels"])
            badge = _agent_status_badge(effective_home, ag)
            print(f"    {bold(str(offset))}. {bold(ag['title'])} {dim(f'[{channels}]')}{badge}")
            print(f"       {ag['one_liner']}")

    print()
    if use_paging and total_pages > 1:
        nav = [
            *(["p = previous page"] if page > 0 else []),
            *(["n = next page"] if page + 1 < total_pages else []),
            "type a word to filter",
        ]
        print(dim("    " + " | ".join(nav)))
    if query:
        print(f"    {bold('0')}. Clear filter\n")
    elif allow_back:
        print(f"    {bold('0')}. Back to categories\n")


def _resolve_category_selection(
    catalog: dict[str, Any],
    visible: list[dict[str, Any]],
    raw: str,
    *,
    use_paging: bool,
) -> dict[str, Any] | None:
    if raw.isdigit():
        num = int(raw)
        return visible[num - 1] if 1 <= num <= len(visible) else None
    found = resolve_agent(catalog, raw)
    if found is not None:
        return found
    if use_paging:
        return None
    raw_low = raw.lower()
    sub = [ag for ag in visible if raw_low in ag["title"].lower() or raw_low in ag["slug"].lower()]
    return sub[0] if len(sub) == 1 else None


def _category_prompt_text(query: str, total_visible: int, allow_back: bool) -> str:
    if query:
        return f"  Pick a number (1-{total_visible}) or 0 to clear filter" if total_visible else "  Enter 0 to clear filter"
    if allow_back:
        return f"  Pick an agent (1-{total_visible}, or 0 for categories)"
    return f"  Pick an agent (1-{total_visible})"


def _pick_agent_from_category(
    catalog: dict[str, Any],
    cat: dict[str, Any],
    cat_agents: list[dict[str, Any]],
    io: PromptIO,
    effective_home: Path,
    *,
    allow_back: bool = True,
) -> dict[str, Any] | None:
    """Display agents for a single category (with automatic pagination/search for large lists)."""
    arrow = _sym("→", "->")
    page_size = 10
    use_paging = len(cat_agents) > 12
    page = 0
    query = ""

    while True:
        visible = _filter_category_agents(cat_agents, query)
        total_visible = len(visible)
        total_pages = max(1, (total_visible + page_size - 1) // page_size) if use_paging else 1
        page = max(0, min(page, total_pages - 1))
        start = page * page_size if use_paging else 0
        end = min(start + page_size, total_visible) if use_paging else total_visible
        page_agents = visible[start:end]

        _render_category_page(
            cat, page_agents, effective_home=effective_home, start=start, end=end,
            total_visible=total_visible, page=page, total_pages=total_pages,
            use_paging=use_paging, query=query, allow_back=allow_back,
        )
        default_choice = str(start + 1) if page_agents else "0"
        raw = io.ask(_category_prompt_text(query, total_visible, allow_back), default=default_choice).strip()
        raw_low = raw.lower()

        if raw_low in ("0", "b", "back", "categories"):
            if query:
                query, page = "", 0
                continue
            if allow_back:
                return None

        if use_paging and raw_low in ("n", "next", "p", "prev", "previous"):
            delta = 1 if raw_low in ("n", "next") else -1
            if 0 <= page + delta < total_pages:
                page += delta
            else:
                print(yellow("  Already on the last page." if delta > 0 else "  Already on the first page."))
            continue

        chosen = _resolve_category_selection(catalog, visible, raw, use_paging=use_paging)
        if chosen is not None:
            print(f"  {green(arrow)} Selected {bold(chosen['title'])}")
            return chosen
        if use_paging and not raw.isdigit():
            query, page = raw, 0
            continue
        suffix = ", or 0 to go back." if allow_back else "."
        print(yellow(f"  Please enter a number from 1 to {total_visible}{suffix}"))


def _prompt_category_selection(
    catalog: dict[str, Any],
    groups: list[tuple[dict[str, Any], list[dict[str, Any]]]],
    io: PromptIO,
    effective_home: Path,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], dict[str, Any] | None]:
    """Prompt for a category, returning (cat, agents, None) or (None, [], direct_agent)."""
    arrow = _sym("→", "->")
    print_step(1, 5, "Choose a category")
    print()
    for idx, (cat, cat_agents) in enumerate(groups, start=1):
        installed_in_cat = sum(1 for ag in cat_agents if get_agent_install_status(effective_home, ag) == "installed")
        count_text = f"{len(cat_agents)} {'agent' if len(cat_agents) == 1 else 'agents'}"
        if installed_in_cat > 0:
            count_text += f", {installed_in_cat} installed"
        print(f"    {bold(str(idx))}. {bold(cyan(cat['label']))} {dim(f'({count_text})')}")
        if cat.get("description"):
            print(f"       {cat['description']}")
    print()

    while True:
        raw_cat = io.ask(f"  Pick a category (1-{len(groups)})", default="1").strip()
        if raw_cat.isdigit() and 1 <= int(raw_cat) <= len(groups):
            cat, agents = groups[int(raw_cat) - 1]
            return cat, agents, None
        cat_match = resolve_category(groups, raw_cat)
        if cat_match is not None:
            return cat_match[0], cat_match[1], None
        direct_agent = resolve_agent(catalog, raw_cat)
        if direct_agent is not None:
            print(f"  {green(arrow)} Selected {bold(direct_agent['title'])}")
            return None, [], direct_agent
        print(yellow(f"  Please enter a number from 1 to {len(groups)}."))


def step_1_pick_agent(
    catalog: dict[str, Any],
    io: PromptIO,
    requested: str | None,
    home_dir: Path | None = None,
    requested_category: str | None = None,
) -> dict[str, Any]:
    arrow = _sym("→", "->")
    effective_home = home_dir if home_dir is not None else Path.home()
    if requested:
        found = resolve_agent(catalog, requested)
        if found is None:
            print(red(f"\n  Could not find an agent named '{requested}'."))
            print_agent_list(catalog, effective_home)
            raise SystemExit(2)
        print_step(1, 5, "Selected agent")
        print(f"  {green(arrow)} {bold(found['title'])} ({found['category_label']}){_agent_status_badge(effective_home, found)}")
        print(f"    {found['one_liner']}")
        return found

    if io.non_interactive:
        print(red("  Pass --agent <name> when running in automated mode."), file=sys.stderr)
        raise SystemExit(2)

    groups = _build_category_groups(catalog)
    if not groups:
        print(red("  No agents found in catalog."), file=sys.stderr)
        raise SystemExit(2)

    preselected = resolve_category(groups, requested_category) if requested_category else None
    if requested_category and preselected is None:
        valid = ", ".join(cat["id"] for cat, _ in groups)
        print(red(f"\n  Could not find category '{requested_category}'. Available categories: {valid}"))
        raise SystemExit(2)

    if len(groups) == 1:
        cat, cat_agents = groups[0]
        print_step(1, 5, "Pick a free Tuik agent")
        picked = _pick_agent_from_category(catalog, cat, cat_agents, io, effective_home, allow_back=False)
        if picked is None:
            raise SystemExit(2)
        return picked

    while True:
        if preselected is not None:
            selected_cat, selected_agents = preselected
            preselected = None
            print_step(1, 5, "Pick a free Tuik agent")
        else:
            selected_cat, selected_agents, direct_agent = _prompt_category_selection(catalog, groups, io, effective_home)
            if direct_agent is not None:
                return direct_agent
            if selected_cat is None:
                continue

        picked = _pick_agent_from_category(catalog, selected_cat, selected_agents, io, effective_home, allow_back=True)
        if picked is not None:
            return picked


def _render_language_grid() -> None:
    items = [(idx, _PICKER_SHORT_LABELS.get(code, label)) for idx, (code, label) in enumerate(SUPPORTED_LANGUAGES, start=1)]
    items.append((len(SUPPORTED_LANGUAGES) + 1, "Other (any language)"))

    rows = 10
    col_widths = (25, 23, 24)
    for row in range(rows):
        cells: list[str] = []
        for col in range(3):
            pos = col * rows + row
            if pos >= len(items):
                continue
            num, label = items[pos]
            pad = max(2, col_widths[col] - len(f"{num:>2}. {label}")) if col < 2 else 0
            cells.append(f"{bold(f'{num:>2}.')} {label}" + (" " * pad))
        print("  " + "".join(cells))


def _announce_language(value: str, *, is_tier1: bool) -> str:
    arrow = _sym("→", "->")
    if is_tier1:
        print(f"  {green(arrow)} Language: {bold(language_label(value))}")
    else:
        print(f"  {green(arrow)} Language: {bold(value)}")
        print(f"  Your agent will chat in {value} (menu buttons stay in English).")
    return value


def _prompt_custom_language(io: PromptIO) -> str | None:
    custom_raw = io.ask("  Type any language name (e.g. Greek, Finnish, Catalan)")
    choice = resolve_language_choice(custom_raw)
    if choice is None:
        print(yellow("  Please enter a valid language name."))
        return None
    return _announce_language(choice[0], is_tier1=choice[1])


def step_1b_pick_language(
    io: PromptIO,
    requested_lang: str | None,
    *,
    dry_run: bool,
    agent: dict[str, Any] | None = None,
    resuming: bool = False,
    saved_lang: str | None = None,
) -> str:
    if resuming and requested_lang is None and saved_lang:
        print(f"  {green(_sym('✓', '[ok]'))} Language: {bold(language_label(saved_lang))} {dim('(saved)')}")
        return saved_lang

    if requested_lang is not None:
        choice = resolve_language_choice(requested_lang)
        if choice is None:
            print(red(f"\n  Could not recognize language '{requested_lang}'. Try a language name like German, Japanese, or Greek."), file=sys.stderr)
            raise SystemExit(2)
        return _announce_language(choice[0], is_tier1=choice[1])

    if (agent is not None and agent.get("slug") == "tuik-english-coach-agent") or io.non_interactive or dry_run:
        return _announce_language("en-US", is_tier1=True)

    other_num = len(SUPPORTED_LANGUAGES) + 1
    print(bold("\n  Pick your agent's default language:"))
    _render_language_grid()
    print(dim("  Enter a number (1-30), or type any language name directly (default: 1)."))

    while True:
        raw = io.ask(f"  Choose a language (1-{other_num} or name)", default="1")
        if raw.isdigit():
            num = int(raw)
            if 1 <= num <= len(SUPPORTED_LANGUAGES):
                return _announce_language(SUPPORTED_LANGUAGES[num - 1][0], is_tier1=True)
            if num == other_num:
                custom = _prompt_custom_language(io)
                if custom is not None:
                    return custom
                continue
        elif raw.strip().lower() in {"other", "custom"}:
            custom = _prompt_custom_language(io)
            if custom is not None:
                return custom
            continue
        else:
            choice = resolve_language_choice(raw)
            if choice is not None:
                return _announce_language(choice[0], is_tier1=choice[1])
        print(yellow(f"  Please enter a number from 1 to {other_num}, or type a language name."))


# ── Step 2: Engine & Extra Component Checks ──────────────────────────────────────────────────


def _ensure_hermes_engine(home_dir: Path, io: PromptIO, *, dry_run: bool) -> str | None:
    ok_sym = _sym("✓", "[ok]")
    hermes_bin = find_hermes_binary(home_dir)
    if hermes_bin:
        print(green(f"  {ok_sym} The agent engine is already installed."))
        return hermes_bin
    print("  Installing the free engine that runs your agent (takes about 1 minute)...")
    if dry_run or io.non_interactive:
        print(dim("  [preview] Would install the agent engine."))
        return None
    _ensure_git_installed()
    res = _run_bash_command(HERMES_INSTALL_CMD, capture=False)
    if res is None or res.returncode != 0:
        print(yellow("  Engine setup did not finish cleanly. You can re-run setup anytime to retry."))
    hermes_bin = find_hermes_binary(home_dir)
    if hermes_bin:
        print(green(f"  {ok_sym} The agent engine is installed."))
    return hermes_bin


def _ensure_agent_pip_deps(agent: dict[str, Any], hermes_bin: str | None, home_dir: Path, io: PromptIO, *, dry_run: bool) -> None:
    pip_deps = list(agent.get("pip_deps") or [])
    if not pip_deps:
        return
    if dry_run or io.non_interactive:
        print(dim(f"  [preview] Would install extra components needed for {agent['title']}."))
        return
    py_target = find_hermes_venv_python(hermes_bin, home_dir)
    print(f"  Installing extra components needed for {agent['title']}...")
    if install_python_packages(py_target, pip_deps, home_dir):
        print(green(f"  {_sym('✓', '[ok]')} Extra components for {agent['title']} are ready."))
    else:
        print(yellow(f"  Could not finish installing extra components for {agent['title']}. You can re-run setup to retry."))


def _ensure_agent_tunnel_fallback(agent: dict[str, Any], home_dir: Path, io: PromptIO, *, dry_run: bool) -> None:
    ok_sym = _sym("✓", "[ok]")
    if agent.get("needs_report_tunnel"):
        if find_report_tunnel_binary(home_dir):
            print(green(f"  {ok_sym} Live report links are ready."))
        elif dry_run or io.non_interactive:
            print(dim(f"  [preview] Would set up live report links for {agent['title']}."))
        else:
            print("  Setting up live report links...")
            if _install_report_tunnel(home_dir):
                print(green(f"  {ok_sym} Live report links are ready."))
            else:
                print(yellow("  Could not finish setting up live report links right now. Your reports will still work as saved files, and you can re-run setup anytime to retry."))
    elif (
        agent.get("needs_notion_oauth")
        and not dry_run
        and not io.non_interactive
        and oauth_helper.is_remote_or_headless()
        and not find_report_tunnel_binary(home_dir)
    ):
        _install_report_tunnel(home_dir)


def step_2_engine_check(
    agent: dict[str, Any],
    io: PromptIO,
    *,
    home_dir: Path,
    dry_run: bool,
    resuming: bool = False,
    resume_state: dict[str, Any] | None = None,
) -> str | None:
    completed_steps = set((resume_state or {}).get("completed_steps") or [])
    if resuming and "engine" in completed_steps:
        existing_hermes = find_hermes_binary(home_dir)
        if existing_hermes:
            print(green(f"  {_sym('✓', '[ok]')} Agent engine and components already ready"))
            return existing_hermes

    print_step(2, 5, "Getting everything ready")
    hermes_bin = _ensure_hermes_engine(home_dir, io, dry_run=dry_run)
    if agent.get("needs_tuikbrain_engine"):
        _tb_setup._setup_tuikbrain_engine(io, home_dir=home_dir, dry_run=dry_run, fmt=_fmt())
    _ensure_agent_pip_deps(agent, hermes_bin, home_dir, io, dry_run=dry_run)
    _ensure_agent_tunnel_fallback(agent, home_dir, io, dry_run=dry_run)
    return hermes_bin


# ── Step 4: Provider Account Keys ────────────────────────────────────────────────────────────


def _sync_tuikbrain_keys(agent: dict[str, Any], home_dir: Path, keys: dict[str, str]) -> None:
    if not agent.get("needs_tuikbrain_engine"):
        return
    tb_keys = {k: v for k, v in keys.items() if k in _TUIKBRAIN_SYNC_KEYS}
    if tb_keys:
        write_env_atomic(home_dir / ".tuikbrain" / ".env", tb_keys)


def _prompt_single_provider_key(spec: dict[str, Any], io: PromptIO, saved_val: str) -> str:
    ok_sym = _sym("✓", "[ok]")
    if saved_val:
        print(green(f"    Saved key found ({mask_secret_hint(saved_val)})"))

    while True:
        prompt_text = (
            f"    Press Enter to keep saved {spec['label']}, or paste a new one"
            if saved_val
            else f"    Paste your {spec['label']}"
        )
        val = io.ask_secret(prompt_text) or saved_val
        if not val:
            print(yellow(f"    Please paste your {spec['label']} to continue. Get one here: {spec['url']}"))
            continue

        status, detail = validate_provider_key(spec["provider"], val)
        if status == "valid":
            print(green(f"    {ok_sym} Connected: {detail}"))
            return val
        if status == "unverified":
            print(yellow(f"    Note: {detail}"))
            return val
        print(red(f"    That key did not work: {detail}"))
        saved_val = ""
        if io.confirm("    Try pasting it again?", default=True):
            continue
        if io.confirm("    Save it anyway?", default=False):
            return val
        print(yellow(f"    We need your {spec['label']} to continue. Get one here: {spec['url']}"))


def _print_provider_spec_header(spec: dict[str, Any]) -> None:
    print(f"  {bold(spec['label'])}")
    if spec.get("why"):
        print(f"    Why: {spec['why']}")
    if spec.get("url"):
        print(f"    Get key: {cyan(spec['url'])}")
    if spec.get("credits_url"):
        print(f"    Add $10 to $20 credits: {cyan(spec['credits_url'])}")


def step_4_api_keys(
    agent: dict[str, Any],
    io: PromptIO,
    *,
    profile_dir: Path,
    home_dir: Path,
    dry_run: bool,
    write_files: bool,
    prefill_env: dict[str, str],
    resuming: bool = False,
) -> dict[str, str]:
    ok_sym = _sym("✓", "[ok]")
    collected: dict[str, str] = {}
    all_specs = list(agent.get("required_env", []))
    profile_env = read_env_file(profile_dir / ".env")

    if resuming and all(profile_env.get(spec["env_var"], "").strip() for spec in all_specs):
        for spec in all_specs:
            collected[spec["env_var"]] = profile_env[spec["env_var"]].strip()
            print(green(f"  {ok_sym} {spec['label']} already saved"))
        if write_files and not dry_run:
            _sync_tuikbrain_keys(agent, home_dir, collected)
            mark_setup_step(profile_dir, "keys", slug=agent["slug"])
        return collected

    print_step(4, 5, f"Connect your accounts for {agent['title']}")
    print("  Your keys stay strictly on your own machine and are never shared with Tuik.")
    print("  Input is hidden as you type or paste.\n")

    for spec in all_specs:
        env_var = spec["env_var"]
        existing_val = profile_env.get(env_var, "").strip()
        if resuming and existing_val:
            collected[env_var] = existing_val
            print(green(f"  {ok_sym} {spec['label']} already saved\n"))
            continue

        _print_provider_spec_header(spec)
        saved_val = prefill_env.get(env_var, "")
        if dry_run:
            hint = f"Using your saved {spec['label']} ({mask_secret_hint(saved_val)})" if saved_val else f"Will ask you to paste your {spec['label']}"
            print(dim(f"    [preview] {hint}\n"))
            if saved_val:
                collected[env_var] = saved_val
            continue

        val = saved_val if io.non_interactive else _prompt_single_provider_key(spec, io, saved_val)
        if val:
            collected[env_var] = val
            if write_files:
                write_env_atomic(profile_dir / ".env", {env_var: val}, template_path=profile_dir / ".env.example")
                _sync_tuikbrain_keys(agent, home_dir, {env_var: val})
        print()

    if write_files and not dry_run:
        latest_env = read_env_file(profile_dir / ".env")
        if all(latest_env.get(spec["env_var"], "").strip() for spec in all_specs):
            mark_setup_step(profile_dir, "keys", slug=agent["slug"])

    return collected


# ── Step 5: Telegram, Slack, 1-Click MCP OAuth & Verified Launch ─────────────────────────────


def _connect_telegram_manual(io: PromptIO, env_updates: dict[str, str]) -> tuple[str, str]:
    """Manual fallback when user already has a Telegram bot key or is offline."""
    ok_sym = _sym("✓", "[ok]")
    print("\n    1. Open Telegram and create or open your bot")
    print("    2. Copy your Telegram bot key and paste it below (input is hidden)")
    bot_token = io.ask_secret("    Paste your Telegram bot key (or press Enter to finish later)").strip().strip("`\"'")
    if not bot_token:
        return "", ""
    ok, username = telegram_get_me(bot_token)
    if not ok:
        print(yellow("    Could not connect with that Telegram key yet. Re-run setup anytime to retry."))
        return "", ""
    print(green(f"    {ok_sym} Connected to @{username}!"))
    env_updates["TELEGRAM_BOT_TOKEN"] = bot_token
    bot_url = f"https://t.me/{username}" if username else ""
    print(f"    Now open {cyan(bot_url)} in Telegram and tap Start once to link your private account.")
    print(dim("    (Your agent will go live right after this link step finishes.)"))
    print("    Waiting for your tap (up to 90 seconds)...")
    detected = telegram_detect_user_id(bot_token, timeout_seconds=90)
    if detected:
        uid, cid = detected
        print(green(f"    {ok_sym} Linked to your private Telegram account!"))
        env_updates["TELEGRAM_ALLOWED_USERS"] = uid
        env_updates["TELEGRAM_HOME_CHANNEL"] = cid
    else:
        print(yellow("    We did not see your tap yet."))
        manual_id = io.ask("    Paste your numeric Telegram account ID (or press Enter to finish later)")
        if manual_id:
            env_updates["TELEGRAM_ALLOWED_USERS"] = manual_id
            env_updates["TELEGRAM_HOME_CHANNEL"] = manual_id
    return username, bot_url


def _finalize_relay_telegram_claim(
    provision_token: str,
    claimed: dict[str, Any],
    env_updates: dict[str, str],
) -> tuple[str, str]:
    child_token = str(claimed.get("bot_token") or "").strip()
    owner_uid = str(claimed.get("owner_user_id") or "").strip()
    bot_username = str(claimed.get("bot_username") or "").strip().lstrip("@")

    # Immediately wipe child_bot_token from tuik.ai before doing anything else
    relay_ack_claim(provision_token)

    verified, live_username = telegram_get_me(child_token)
    if verified and live_username:
        bot_username = live_username

    env_updates["TELEGRAM_BOT_TOKEN"] = child_token
    if owner_uid:
        env_updates["TELEGRAM_ALLOWED_USERS"] = owner_uid
        env_updates["TELEGRAM_HOME_CHANNEL"] = owner_uid

    bot_url = f"https://t.me/{bot_username}" if bot_username else ""
    bot_label = f"@{bot_username}" if bot_username else "your Telegram bot"
    print(green(f"  {_sym('✓', '[ok]')} Created and linked {bot_label} privately on this machine!"))
    return bot_username, bot_url


def _connect_telegram(
    agent: dict[str, Any],
    io: PromptIO,
    *,
    existing_env: dict[str, str],
    env_updates: dict[str, str],
    dry_run: bool,
) -> tuple[str, str]:
    """Connect Telegram via 1-tap @tuikmanagerbot handoff with manual fallback."""
    ok_sym = _sym("✓", "[ok]")
    print(bold("\n  Telegram setup (takes 30 seconds):"))

    if dry_run or io.non_interactive:
        print(dim("    [preview] Will generate a 1-tap Telegram bot link and connect your account privately."))
        return "", ""

    saved_tok = existing_env.get("TELEGRAM_BOT_TOKEN", "")
    saved_uid = existing_env.get("TELEGRAM_ALLOWED_USERS", "")
    if saved_tok and saved_uid:
        ok, existing_user = telegram_get_me(saved_tok)
        if ok and existing_user:
            print(green(f"    {ok_sym} Existing Telegram bot found: @{existing_user}"))
            if io.confirm(f"    Keep using @{existing_user}?", default=True):
                return existing_user, f"https://t.me/{existing_user}"

    print("    1. Create a new private Telegram bot in 1 tap (recommended)")
    print("    2. Already have a Telegram bot key? Paste it instead")
    if io.ask("    Choose 1 or 2", default="1") == "2":
        return _connect_telegram_manual(io, env_updates)

    preset = str(agent.get("bot_preset") or _DEFAULT_BOT_PRESETS.get(agent["slug"], "tuikbrain"))
    ok, slot, err = relay_create_public_slot(preset)
    if not ok:
        print(yellow(f"    {err}"))
        return _connect_telegram_manual(io, env_updates) if io.confirm("    Paste an existing Telegram bot key instead?", default=True) else ("", "")

    box_lines = [
        "1. Open this link in Telegram:",
        f"   {cyan(str(slot['deep_link']))}",
        "",
        "2. Tap Create in Telegram (keep the suggested name for instant setup).",
    ]
    if slot.get("fallback_code"):
        box_lines.extend(["", dim(f"If you customize the bot name, reply {slot['fallback_code']} to @tuikmanagerbot.")])
    print_box(box_lines, title="1-Tap Telegram Bot Setup", border_fn=cyan)
    print(dim("  Your bot key is handed off once and immediately wiped from tuik.ai."))
    print("  Waiting for you to tap Create in Telegram...")

    provision_token = str(slot["provision_token"])
    status, claimed = relay_poll_claim(provision_token, timeout_seconds=min(int(slot.get("expires_in") or 600), 600))
    if status == "ready":
        return _finalize_relay_telegram_claim(provision_token, claimed, env_updates)

    print(yellow("  That 1-tap link expired before finishing." if status == "expired" else "  Timed out waiting for Telegram."))
    return _connect_telegram_manual(io, env_updates) if io.confirm("  Already have a Telegram bot key to paste instead?", default=False) else ("", "")


def _prompt_verified_slack_bot_token(io: PromptIO) -> tuple[str, str, str]:
    """Ask for Slack Bot key (xoxb-...), catch swapped keys or invalid auth, return (bot_tok, ws_url, team)."""
    ok_sym = _sym("✓", "[ok]")
    while True:
        bot_tok = io.ask_secret("    Paste your Slack Bot key (xoxb-..., or press Enter to finish later)").strip().strip("`\"'")
        if not bot_tok:
            return "", "", ""
        if bot_tok.startswith("xapp-"):
            print(yellow("    That looks like your Slack App key (xapp-...). Paste the Bot key (starts with xoxb-) here first."))
            continue
        status, info, ws_url, team = _slack_auth_probe(bot_tok)
        if status == "valid":
            print(green(f"    {ok_sym} Connected to Slack: {info}"))
            return bot_tok, ws_url, team
        if status == "unverified":
            print(yellow("    Could not verify that Slack key right now (saved anyway)."))
            return bot_tok, "", ""
        print(red("    Slack rejected that Bot key as invalid or revoked."))
        if not io.confirm("    Try pasting your Slack Bot key again?", default=True):
            return (bot_tok, "", "") if io.confirm("    Save it anyway?", default=False) else ("", "", "")


def _print_slack_setup_guide(one_click_url: str | None) -> None:
    if one_click_url:
        print_box(
            [
                "1. Open this 1-click link to create your Slack app (pre-filled):",
                f"   {cyan(one_click_url)}",
                "",
                "2. Pick your Slack workspace, click Next, then click Create.",
                "3. Click 'Install to Workspace' and copy your Bot key (starts with xoxb-).",
                "4. Open Basic Information -> App-Level Tokens -> create an app token",
                "   with socket access and copy your App key (starts with xapp-).",
                "5. In Slack, click your profile -> three dots -> 'Copy member ID'.",
            ],
            title="1-Click Slack App Setup",
            border_fn=cyan,
        )
    else:
        print(f"    1. Open {cyan('https://api.slack.com/apps?new_app=1')} and create a new Slack app")
        print("    2. Install it to your workspace and copy your Bot key (xoxb-...) and App key (xapp-...)")
        print("    3. In Slack, click your profile -> three dots -> 'Copy member ID'")


def _connect_slack(
    agent: dict[str, Any],
    io: PromptIO,
    *,
    catalog_dir: Path,
    profile_dir: Path,
    existing_env: dict[str, str],
    env_updates: dict[str, str],
    dry_run: bool,
    write_files: bool,
) -> tuple[str, str]:
    """Connect Slack via 1-click prefilled Slack app URL and verify workspace."""
    ok_sym = _sym("✓", "[ok]")
    print(bold("\n  Slack setup (takes 2 minutes):"))

    manifest_path = profile_dir / "slack-app-manifest.yaml"
    if not manifest_path.is_file() and agent.get("slack_manifest"):
        manifest_path = catalog_dir / str(agent["slack_manifest"])
    one_click_url = build_slack_one_click_url(manifest_path)

    if dry_run or io.non_interactive:
        if one_click_url:
            print(dim("    [preview] Will show your 1-click Slack app setup link (pre-filled with all commands and shortcuts)."))
        print(dim("    [preview] Will ask for your Slack keys and your Slack Member ID so only approved teammates can use the bot."))
        return "", ""

    saved_bot = existing_env.get("SLACK_BOT_TOKEN", "")
    saved_app = existing_env.get("SLACK_APP_TOKEN", "")
    if saved_bot and saved_app:
        ok, info, ws_url, team = slack_auth_test(saved_bot)
        if ok:
            print(green(f"    {ok_sym} Existing Slack connection found: {info}"))
            if io.confirm(f"    Keep using {team}?", default=True):
                return ws_url, team

    _print_slack_setup_guide(one_click_url)
    bot_tok, workspace_url, team_name = _prompt_verified_slack_bot_token(io)
    if not bot_tok:
        return "", ""

    app_tok = io.ask_secret("    Paste your Slack App key (xapp-...)").strip().strip("`\"'")
    if app_tok.startswith("xoxb-"):
        print(yellow("    That looks like a Bot key (xoxb-...). You need the App-Level Token (starts with xapp-)."))
        app_tok = io.ask_secret("    Paste your Slack App key (xapp-...)").strip().strip("`\"'")
    owner_id = io.ask("    Paste your Slack Member ID (e.g. U0123ABC)").strip()

    env_updates["SLACK_BOT_TOKEN"] = bot_tok
    if app_tok:
        env_updates["SLACK_APP_TOKEN"] = app_tok
    if owner_id:
        env_updates["SLACK_ALLOWED_USERS"] = owner_id
        if agent.get("slack_owner_env_var"):
            env_updates[agent["slack_owner_env_var"]] = owner_id
        if write_files:
            update_slack_admin_in_config(profile_dir / "config.yaml", owner_id)
    return workspace_url, team_name


def _prompt_dual_channel_choice(io: PromptIO) -> list[str]:
    print("  Where do you want to chat with your agent?")
    print("    1. Telegram (fastest for solo use)")
    print("    2. Slack (best for teams)")
    print("    3. Both Telegram and Slack")
    pick = io.ask("  Choose 1, 2, or 3", default="1")
    return {"2": ["slack"], "3": ["telegram", "slack"]}.get(pick, ["telegram"])


def _resolve_chosen_channels(
    channels: list[str],
    *,
    channel_override: str | None,
    resuming: bool,
    merged_env: dict[str, str],
    state_channels: list[str],
    dry_run: bool,
    io: PromptIO,
) -> list[str]:
    if channel_override:
        return [c.strip().lower() for c in channel_override.split(",") if c.strip()]
    if len(channels) == 1:
        return channels
    if resuming:
        detected = [ch for ch in channels if _is_specific_channel_configured(merged_env, ch)]
        saved = [c for c in state_channels if c in channels]
        if saved and set(detected).issubset(set(saved)):
            return saved
        if detected:
            return detected
        if saved:
            return saved
    return [channels[0]] if (dry_run or io.non_interactive) else _prompt_dual_channel_choice(io)


def _resume_existing_telegram(
    saved_tok: str,
    state: dict[str, Any],
    *,
    dry_run: bool,
    io: PromptIO,
) -> tuple[str, str]:
    tg_username = str(state.get("telegram_username") or "").strip().lstrip("@")
    tg_url = str(state.get("telegram_url") or "").strip()
    if not tg_username and not dry_run and not io.non_interactive:
        ok_me, live_user = telegram_get_me(saved_tok)
        if ok_me and live_user:
            tg_username = live_user
    if tg_username and not tg_url:
        tg_url = f"https://t.me/{tg_username}"
    detail = f" (@{tg_username}, {tg_url})" if (tg_username and tg_url) else (f" (@{tg_username})" if tg_username else "")
    print(green(f"  {_sym('✓', '[ok]')} Telegram already connected{detail}"))
    return tg_username, tg_url


def _setup_telegram_step(
    agent: dict[str, Any],
    io: PromptIO,
    *,
    profile_dir: Path,
    merged_env: dict[str, str],
    state: dict[str, Any],
    chosen_channels: list[str],
    resuming: bool,
    dry_run: bool,
    write_files: bool,
) -> tuple[str, str, dict[str, Any]]:
    saved_tok = merged_env.get("TELEGRAM_BOT_TOKEN", "").strip()
    if resuming and saved_tok:
        tg_username, tg_url = _resume_existing_telegram(saved_tok, state, dry_run=dry_run, io=io)
        return tg_username, tg_url, state

    env_updates: dict[str, str] = {}
    tg_username, tg_url = _connect_telegram(agent, io, existing_env=merged_env, env_updates=env_updates, dry_run=dry_run)
    if write_files and env_updates:
        write_env_atomic(profile_dir / ".env", env_updates, template_path=profile_dir / ".env.example")
        merged_env.update(env_updates)
    if write_files and not dry_run and merged_env.get("TELEGRAM_BOT_TOKEN", "").strip():
        extra = {k: v for k, v in (("telegram_username", tg_username), ("telegram_url", tg_url)) if v}
        steps = ("channel",) if len(chosen_channels) == 1 else ()
        state = _mark_setup_steps(profile_dir, steps, slug=agent["slug"], channels=chosen_channels, extra=extra)
    return tg_username, tg_url, state


def _setup_slack_step(
    agent: dict[str, Any],
    io: PromptIO,
    *,
    catalog_dir: Path,
    profile_dir: Path,
    merged_env: dict[str, str],
    state: dict[str, Any],
    resuming: bool,
    dry_run: bool,
    write_files: bool,
) -> tuple[str, str]:
    ok_sym = _sym("✓", "[ok]")
    saved_bot = merged_env.get("SLACK_BOT_TOKEN", "").strip()
    saved_app = merged_env.get("SLACK_APP_TOKEN", "").strip()
    if resuming and saved_bot and saved_app:
        slack_url = str(state.get("slack_url") or "").strip()
        slack_team = str(state.get("slack_team") or "").strip()
        if (not slack_url or not slack_team) and not dry_run and not io.non_interactive:
            ok_sl, _, ws_url, team = slack_auth_test(saved_bot)
            if ok_sl:
                slack_url = slack_url or ws_url
                slack_team = slack_team or team
        detail = f" ({slack_team}, {slack_url})" if (slack_team and slack_url) else (f" ({slack_team})" if slack_team else "")
        print(green(f"  {ok_sym} Slack already connected{detail}"))
        return slack_url, slack_team

    env_updates: dict[str, str] = {}
    slack_url, slack_team = _connect_slack(
        agent, io, catalog_dir=catalog_dir, profile_dir=profile_dir,
        existing_env=merged_env, env_updates=env_updates, dry_run=dry_run, write_files=write_files,
    )
    if write_files and env_updates:
        write_env_atomic(profile_dir / ".env", env_updates, template_path=profile_dir / ".env.example")
        merged_env.update(env_updates)
    return slack_url, slack_team


def _run_single_oauth_step(
    agent: dict[str, Any],
    spec: dict[str, str],
    io: PromptIO,
    *,
    profile_dir: Path,
    effective_home: Path,
    state: dict[str, Any],
    resuming: bool,
    dry_run: bool,
    write_files: bool,
) -> tuple[bool, dict[str, Any]]:
    slug = agent["slug"]
    provider_label = spec["provider_label"]
    server_name = spec["server_name"]
    completed_steps = set(state.get("completed_steps") or [])

    if resuming and (oauth_helper.has_valid_signin(profile_dir, server_name) or "oauth" in completed_steps):
        print(green(f"  {_sym('✓', '[ok]')} {provider_label} already connected"))
        if write_files and not dry_run and "oauth" not in completed_steps:
            state = mark_setup_step(profile_dir, "oauth", slug=slug)
        return False, state

    print(bold(f"\n  {provider_label} 1-click sign-in:"))
    if dry_run or io.non_interactive:
        print(dim(f"    [preview] {spec['preview']}"))
        return False, state

    if spec["intro"]:
        print(f"    {spec['intro']}")
    if not io.confirm(f"    {spec['confirm']}", default=True):
        if write_files and not dry_run:
            state = mark_setup_step(profile_dir, "oauth_skipped", slug=slug)
        return False, state

    connected = oauth_helper.run_mcp_oauth_signin(
        provider_label=provider_label,
        server_name=server_name,
        server_url=spec["server_url"],
        profile_dir=profile_dir,
        home_dir=effective_home,
        io=io,
        dry_run=dry_run,
        client_name=str(agent.get("title") or oauth_helper.DEFAULT_CLIENT_NAME),
        skip_hint=spec["skip_hint"],
    )
    now_connected = connected or oauth_helper.has_valid_signin(profile_dir, server_name)
    if write_files and not dry_run:
        state = mark_setup_step(profile_dir, "oauth" if now_connected else "oauth_skipped", slug=slug)
    return now_connected, state


def _run_oauth_steps(
    agent: dict[str, Any],
    io: PromptIO,
    *,
    profile_dir: Path,
    effective_home: Path,
    state: dict[str, Any],
    resuming: bool,
    dry_run: bool,
    write_files: bool,
) -> tuple[bool, dict[str, Any]]:
    oauth_just_connected = False
    for spec in _agent_oauth_specs(agent):
        connected, state = _run_single_oauth_step(
            agent, spec, io, profile_dir=profile_dir, effective_home=effective_home,
            state=state, resuming=resuming, dry_run=dry_run, write_files=write_files,
        )
        oauth_just_connected = oauth_just_connected or connected
    return oauth_just_connected, state


def _launch_background_gateway(
    agent: dict[str, Any],
    hermes_bin: str,
    *,
    oauth_just_connected: bool,
) -> tuple[bool, str]:
    slug = agent["slug"]
    res = subprocess.run(  # noqa: S603
        [hermes_bin, "--profile", slug, "gateway", "install", "--start-now", "--start-on-login"],
        check=False,
    )
    restart_ok = False
    if oauth_just_connected and (res.returncode == 0 or _verify_gateway_running(hermes_bin, slug)):
        print(dim(f"  Refreshing {agent['title']} so your new connection is live right away..."))
        r_restart = subprocess.run([hermes_bin, "--profile", slug, "gateway", "restart"], check=False)  # noqa: S603
        restart_ok = r_restart.returncode == 0
    if (res.returncode == 0 or restart_ok) and _verify_gateway_running(hermes_bin, slug):
        print(green(f"  {_sym('✓', '[ok]')} Your {agent['title']} is running in the background!"))
        return True, "background"
    print(yellow(f"  Your {agent['title']} did not confirm as running yet."))
    return False, "failed"


def _launch_agent_gateway(
    agent: dict[str, Any],
    io: PromptIO,
    *,
    hermes_bin: str | None,
    oauth_just_connected: bool,
    dry_run: bool,
    launch_info: dict[str, Any],
) -> None:
    print(bold("\n  Start your agent:"))
    if dry_run or io.non_interactive:
        print(dim("    [preview] Will offer to start your agent right away and keep it running 24/7."))
        launch_info["mode"] = "preview"
        return
    if not hermes_bin:
        print(yellow("    The agent engine is not installed yet, so your agent could not be started automatically."))
        print("    Re-run setup once the engine is installed to start it.")
        launch_info["mode"] = "failed"
        return

    print("    1. Start now and keep running 24/7 in the background (recommended)")
    print("    2. Start once right here in this window")
    print("    3. Don't start yet")
    pick = io.ask("  Choose 1, 2, or 3", default="1")
    if pick == "1":
        launch_info["started"], launch_info["mode"] = _launch_background_gateway(
            agent, hermes_bin, oauth_just_connected=oauth_just_connected
        )
    elif pick == "2":
        print(dim("  Starting your agent in this window (press Ctrl+C when you want to stop it)..."))
        res = subprocess.run([hermes_bin, "--profile", agent["slug"], "gateway", "run"], check=False)  # noqa: S603
        launch_info["started"] = res.returncode == 0
        launch_info["mode"] = "foreground"
    else:
        launch_info["started"] = False
        launch_info["mode"] = "skipped"


def _record_step5_channel_state(
    profile_dir: Path,
    slug: str,
    chosen_channels: list[str],
    post_env: dict[str, str],
    channel_extra: dict[str, Any],
    state: dict[str, Any],
) -> dict[str, Any]:
    configured = [ch for ch in chosen_channels if _is_specific_channel_configured(post_env, ch)]
    if not configured:
        return state
    steps = ("channel",) if len(configured) == len(chosen_channels) else ()
    return _mark_setup_steps(profile_dir, steps, slug=slug, channels=chosen_channels, extra=channel_extra)


def _record_step5_completion(
    profile_dir: Path,
    agent: dict[str, Any],
    chosen_channels: list[str],
    state: dict[str, Any],
    channel_extra: dict[str, Any],
    launch_mode: str,
) -> None:
    if launch_mode not in ("background", "foreground", "skipped"):
        return
    final_env = read_env_file(profile_dir / ".env")
    has_all_keys = all(final_env.get(spec["env_var"], "").strip() for spec in agent.get("required_env", []))
    configured_final = [ch for ch in chosen_channels if _is_specific_channel_configured(final_env, ch)]
    if not (has_all_keys and configured_final):
        return
    completed_steps = set(state.get("completed_steps") or [])
    final_steps = ("channel", "launch") if "channel" not in completed_steps else ("launch",)
    _mark_setup_steps(profile_dir, final_steps, slug=agent["slug"], channels=configured_final, status="complete", extra=channel_extra)


def step_5_channel_and_launch(
    agent: dict[str, Any],
    io: PromptIO,
    *,
    catalog_dir: Path,
    profile_dir: Path,
    home_dir: Path | None = None,
    hermes_bin: str | None,
    channel_override: str | None,
    existing_env: dict[str, str],
    dry_run: bool,
    write_files: bool,
    resuming: bool = False,
    resume_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    slug = agent["slug"]
    effective_home = home_dir if home_dir is not None else profile_dir.parent.parent.parent
    channels = list(agent["channels"])
    print_step(5, 5, f"Connect {' or '.join(c.title() for c in channels)} and start your agent")

    merged_env = {**existing_env, **read_env_file(profile_dir / ".env")}
    state = load_setup_state(profile_dir) or dict(resume_state or {})
    state_channels = [str(c).strip().lower() for c in (state.get("channels") or []) if str(c).strip()]

    chosen_channels = _resolve_chosen_channels(
        channels, channel_override=channel_override, resuming=resuming,
        merged_env=merged_env, state_channels=state_channels, dry_run=dry_run, io=io,
    )

    tg_username, tg_url = "", ""
    if "telegram" in chosen_channels:
        tg_username, tg_url, state = _setup_telegram_step(
            agent, io, profile_dir=profile_dir, merged_env=merged_env, state=state,
            chosen_channels=chosen_channels, resuming=resuming, dry_run=dry_run, write_files=write_files,
        )

    slack_url, slack_team = "", ""
    if "slack" in chosen_channels:
        slack_url, slack_team = _setup_slack_step(
            agent, io, catalog_dir=catalog_dir, profile_dir=profile_dir,
            merged_env=merged_env, state=state, resuming=resuming, dry_run=dry_run, write_files=write_files,
        )

    channel_extra = {
        k: v
        for k, v in (
            ("telegram_username", tg_username),
            ("telegram_url", tg_url),
            ("slack_url", slack_url),
            ("slack_team", slack_team),
        )
        if v
    }
    if write_files and not dry_run:
        state = _record_step5_channel_state(profile_dir, slug, chosen_channels, read_env_file(profile_dir / ".env"), channel_extra, state)

    oauth_just_connected, state = _run_oauth_steps(
        agent, io, profile_dir=profile_dir, effective_home=effective_home,
        state=state, resuming=resuming, dry_run=dry_run, write_files=write_files,
    )

    launch_info: dict[str, Any] = {
        "started": False,
        "mode": "skipped",
        "channels": chosen_channels,
        "telegram_username": tg_username,
        "telegram_url": tg_url,
        "slack_url": slack_url,
        "slack_team": slack_team,
    }
    _launch_agent_gateway(
        agent, io, hermes_bin=hermes_bin,
        oauth_just_connected=oauth_just_connected, dry_run=dry_run, launch_info=launch_info,
    )
    if write_files and not dry_run:
        _record_step5_completion(profile_dir, agent, chosen_channels, state, channel_extra, str(launch_info["mode"]))

    return launch_info


def _final_banner_body(agent: dict[str, Any], launch_info: dict[str, Any]) -> tuple[list[str], str, Any]:
    ok_sym = _sym("✓", "[ok]")
    arrow = _sym("→", "->")
    mode = launch_info.get("mode", "skipped")
    tg_url = str(launch_info.get("telegram_url") or "")
    slack_url = str(launch_info.get("slack_url") or "")
    slack_team = str(launch_info.get("slack_team") or "Slack")

    if mode == "preview":
        return (
            [bold(f"Preview complete for {agent['title']}."), "Run setup without --dry-run whenever you are ready to go live."],
            "Setup Preview",
            cyan,
        )
    if launch_info.get("started"):
        lines = [green(f"{ok_sym} All set! Your {agent['title']} is live.")]
        if tg_url:
            lines.extend(["", bold(f"{arrow} Open Telegram and say hi: {cyan(tg_url)}")])
        if slack_url:
            lines.extend(["", bold(f"{arrow} Open {slack_team} and message {agent['title']}: {cyan(slack_url)}")])
        if not tg_url and not slack_url:
            ch_label = " or ".join(c.title() for c in launch_info.get("channels") or agent["channels"])
            lines.append(f"Open {ch_label} and say hi to get started.")
        return lines, "Ready to Chat", green

    if mode == "skipped":
        lines = [bold(f"Setup saved for {agent['title']} (not started yet)."), "Re-run setup anytime when you are ready to turn it on."]
        if tg_url:
            lines.append(f"Your bot link once started: {cyan(tg_url)}")
        if slack_url:
            lines.append(f"Your Slack workspace once started: {cyan(slack_url)}")
        return lines, "Setup Saved", yellow

    lines = [
        yellow(f"Setup files for {agent['title']} are saved, but the agent is not running yet."),
        "Re-run setup to retry starting it in the background.",
    ]
    if tg_url:
        lines.append(f"Once running, chat here: {cyan(tg_url)}")
    if slack_url:
        lines.append(f"Once running, open Slack here: {cyan(slack_url)}")
    return lines, "Almost Ready", yellow


def _print_final_banner(catalog: dict[str, Any], agent: dict[str, Any], launch_info: dict[str, Any]) -> None:
    lines, title, border = _final_banner_body(agent, launch_info)
    lines.extend(["", dim(f"Need a custom agent for your team? Visit {catalog['website']}")])
    print_box(lines, title=title, border_fn=border)
    print()


# ── Safe In-Place Upgrades ────────────────────────────────────────────────────────────────────


def _print_already_installed_notice(agent: dict[str, Any], *, updating_in_place: bool = False) -> None:
    ok_sym = _sym("✓", "[ok]")
    detail = (
        "Updating it in place with the latest improvements (your keys, settings, and history stay safe)."
        if updating_in_place
        else "Your existing keys, settings, and history are protected from being overwritten."
    )
    print_box(
        [green(f"{ok_sym} {agent['title']} is already installed on this machine."), detail],
        title="Already Installed",
        border_fn=green,
    )


def _upgrade_agent_pip_deps(
    agent: dict[str, Any],
    hermes_bin: str | None,
    home_dir: Path,
    io: PromptIO,
    *,
    dry_run: bool,
    installed_deps_seen: set[str] | None = None,
) -> None:
    pip_deps = [d for d in (agent.get("pip_deps") or []) if installed_deps_seen is None or d not in installed_deps_seen]
    if not pip_deps:
        return
    if dry_run:
        print(dim(f"  [preview] Would ensure extra components for {agent['title']} are installed."))
        return
    if io.non_interactive:
        return
    py_target = find_hermes_venv_python(hermes_bin, home_dir)
    print(f"  Checking extra components for {agent['title']}...")
    if install_python_packages(py_target, pip_deps, home_dir):
        print(green(f"  {_sym('✓', '[ok]')} Extra components for {agent['title']} are ready."))
        if installed_deps_seen is not None:
            installed_deps_seen.update(pip_deps)
    else:
        print(yellow(f"  Could not finish installing extra components for {agent['title']}. You can re-run setup to retry."))


def _prompt_optional_upgrade_key(spec: dict[str, Any], io: PromptIO) -> str | None:
    ok_sym = _sym("✓", "[ok]")
    label = spec["label"]
    print()
    _print_provider_spec_header(spec)
    if not io.confirm(f"    Add your {label} now? (Or skip and add it later with /keys)", default=True):
        print(dim(f"    Skipped for now. You can add {label} anytime in chat with /keys."))
        return None

    while True:
        val = io.ask_secret(f"    Paste your {label} (or press Enter to skip and add via /keys later)")
        if not val:
            print(dim(f"    Skipped for now. You can add {label} anytime in chat with /keys."))
            return None
        status, detail = validate_provider_key(spec["provider"], val)
        if status == "valid":
            print(green(f"    {ok_sym} Connected: {detail}"))
            return val
        if status == "unverified":
            print(yellow(f"    Note: {detail}"))
            return val
        print(red(f"    That key did not work: {detail}"))
        if io.confirm("    Try pasting it again?", default=True):
            continue
        if io.confirm("    Save it anyway?", default=False):
            return val
        print(dim(f"    Skipped for now. You can add {label} anytime in chat with /keys."))
        return None


def _prompt_missing_upgrade_keys(
    agent: dict[str, Any],
    *,
    profile_dir: Path,
    home_dir: Path,
    io: PromptIO,
    dry_run: bool,
    write_files: bool,
) -> dict[str, str]:
    """Gently offer to add any new provider keys missing from profile_dir/.env."""
    profile_env = read_env_file(profile_dir / ".env")
    missing_specs = [
        spec
        for spec in agent.get("required_env", [])
        if spec.get("env_var") and not profile_env.get(spec["env_var"], "").strip()
    ]
    if not missing_specs:
        return {}
    if dry_run:
        print(dim(f"  [preview] This update uses new account key(s): {', '.join(s['label'] for s in missing_specs)}"))
        return {}
    if io.non_interactive:
        return {}

    header = (
        f"\n  This update uses one new account key: {missing_specs[0]['label']}"
        if len(missing_specs) == 1
        else f"\n  This update uses {len(missing_specs)} new account keys: {', '.join(s['label'] for s in missing_specs)}"
    )
    print(bold(header))
    print("  Your existing keys were kept untouched.")

    added: dict[str, str] = {}
    for spec in missing_specs:
        val = _prompt_optional_upgrade_key(spec, io)
        if val:
            env_var = spec["env_var"]
            added[env_var] = val
            if write_files:
                write_env_atomic(profile_dir / ".env", {env_var: val}, template_path=profile_dir / ".env.example")
                _sync_tuikbrain_keys(agent, home_dir, {env_var: val})
    return added


def _upgrade_single_agent_steps(
    *,
    catalog_dir: Path,
    agent: dict[str, Any],
    home_dir: Path,
    io: PromptIO,
    dry_run: bool,
    write_files: bool,
    hermes_bin: str | None,
    installed_deps_seen: set[str] | None = None,
) -> Path:
    profile_dir = upgrade_isolated_profile(
        catalog_dir=catalog_dir, agent=agent, home_dir=home_dir, dry_run=dry_run, write_files=write_files
    )
    _upgrade_agent_pip_deps(
        agent, hermes_bin, home_dir, io, dry_run=dry_run, installed_deps_seen=installed_deps_seen
    )
    if (
        not dry_run
        and not io.non_interactive
        and (agent.get("needs_report_tunnel") or (agent.get("needs_notion_oauth") and oauth_helper.is_remote_or_headless()))
        and not find_report_tunnel_binary(home_dir)
    ):
        _install_report_tunnel(home_dir)
    _prompt_missing_upgrade_keys(
        agent, profile_dir=profile_dir, home_dir=home_dir, io=io, dry_run=dry_run, write_files=write_files
    )
    return profile_dir


def _run_safe_upgrade(
    catalog_dir: Path,
    agent: dict[str, Any],
    home_dir: Path,
    io: PromptIO,
    dry_run: bool,
    write_files: bool,
) -> int:
    print(bold(f"\n  Updating your {agent['title']} (your keys, settings, and history stay safe)"))
    hermes_bin = find_hermes_binary(home_dir)
    _upgrade_single_agent_steps(
        catalog_dir=catalog_dir, agent=agent, home_dir=home_dir, io=io,
        dry_run=dry_run, write_files=write_files, hermes_bin=hermes_bin,
    )
    restarted = False
    if (
        not dry_run
        and not io.non_interactive
        and hermes_bin
        and io.confirm(f"  Restart your {agent['title']} now so updates take effect?", default=True)
    ):
        r = subprocess.run([hermes_bin, "--profile", agent["slug"], "gateway", "restart"], check=False)  # noqa: S603
        restarted = r.returncode == 0
    msg = (
        f"{_sym('✓', '[ok]')} Your {agent['title']} is updated and running!"
        if restarted
        else f"{_sym('✓', '[ok]')} Your {agent['title']} is up to date!"
    )
    print_box([green(msg)], title="Update Complete", border_fn=green)
    print()
    return 0


def _run_safe_upgrade_all(
    catalog_dir: Path,
    agents: list[dict[str, Any]],
    home_dir: Path,
    io: PromptIO,
    dry_run: bool,
    write_files: bool,
) -> int:
    installed_agents = [ag for ag in agents if get_agent_install_status(home_dir, ag) == "installed"]
    if not installed_agents:
        print(dim("\n  No installed agents found to update.\n"))
        return 0

    count = len(installed_agents)
    print(bold(f"\n  Updating all {count} installed Tuik agents (your keys, settings, and history stay safe)"))
    hermes_bin = find_hermes_binary(home_dir)
    installed_deps_seen: set[str] = set()
    for ag in installed_agents:
        _upgrade_single_agent_steps(
            catalog_dir=catalog_dir, agent=ag, home_dir=home_dir, io=io,
            dry_run=dry_run, write_files=write_files, hermes_bin=hermes_bin,
            installed_deps_seen=installed_deps_seen,
        )

    restarted = False
    if (
        not dry_run
        and not io.non_interactive
        and hermes_bin
        and io.confirm("  Restart your agents now so updates take effect?", default=True)
    ):
        r = subprocess.run([hermes_bin, "gateway", "restart"], check=False)  # noqa: S603
        restarted = r.returncode == 0

    ok_sym = _sym("✓", "[ok]")
    msg = (
        f"{ok_sym} All {count} installed Tuik agents are updated and running!"
        if restarted
        else f"{ok_sym} All {count} installed Tuik agents are up to date!"
    )
    print_box([green(msg)], title="Update Complete", border_fn=green)
    print()
    return 0


# ── Main CLI Entrypoint & Flow Helpers ────────────────────────────────────────────────────────


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="install.sh",
        description="Install any free self-hosted agent from the Tuik Agents Catalog.",
    )
    parser.add_argument("positional_agent", nargs="?", default=None, help="Agent name (e.g. linkedin, recruiter, parenting)")
    parser.add_argument("--agent", "-a", dest="agent_flag", default=None, help="Agent name to install")
    parser.add_argument("--category", "-c", dest="category", default=None, help="Pre-select an agent category (e.g. for-founders, for-companies, for-everyone)")
    parser.add_argument("--lang", "-l", dest="lang", default=None, help="Default language (any of 29 built-in languages like de-DE, pt-BR, es-MX, ja-JP, ko-KR, or any other language name)")
    parser.add_argument("--channel", default=None, help="Chat app for dual-channel agents: telegram, slack, or telegram,slack")
    parser.add_argument("--home", type=Path, default=None, help="Custom home directory for testing")
    parser.add_argument("--catalog-dir", type=Path, default=Path(__file__).resolve().parent.parent, help="Local catalog folder")
    parser.add_argument("--upgrade", action="store_true", help="Update an existing agent while keeping your keys, settings, and history safe")
    parser.add_argument("--dry-run", action="store_true", help="Preview setup steps without making live changes")
    parser.add_argument("--non-interactive", action="store_true", help="Run without interactive prompts using defaults")
    parser.add_argument("--list", action="store_true", help="Show all available agents by category and exit")
    return parser.parse_args(argv)


def _handle_incomplete_selection(
    agent: dict[str, Any],
    home_dir: Path,
    io: PromptIO,
    *,
    dry_run: bool,
    write_files: bool,
    allow_pick_different: bool,
    extra_incomplete: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any] | None, bool, int | None]:
    """Handle resume/fresh/different/exit prompt. Returns (agent_or_none, resuming, exit_code_or_none)."""
    action = _prompt_resume_action(
        home_dir, agent, io, dry_run=dry_run,
        allow_pick_different=allow_pick_different, extra_incomplete=extra_incomplete,
    )
    if action == "exit":
        print(dim(f"\n  No changes made. Run the setup command again anytime to finish setting up {agent['title']}.\n"))
        return None, False, 0
    if action == "different":
        return None, False, None
    if action == "resume":
        return agent, True, None
    if write_files and not dry_run:
        _remove_setup_state(home_dir / ".hermes" / "profiles" / agent["slug"])
    return agent, False, None


def _resolve_targeted_agent_flow(
    catalog: dict[str, Any],
    catalog_dir: Path,
    home_dir: Path,
    io: PromptIO,
    requested_agent: str,
    *,
    dry_run: bool,
    write_files: bool,
) -> tuple[dict[str, Any] | None, bool, int | None]:
    target = resolve_agent(catalog, requested_agent)
    if target is None:
        print(red(f"\n  Could not find an agent named '{requested_agent}'."))
        print_agent_list(catalog, home_dir)
        raise SystemExit(2)

    status = get_agent_install_status(home_dir, target)
    if status == "installed":
        _print_already_installed_notice(target, updating_in_place=True)
        return None, False, _run_safe_upgrade(catalog_dir, target, home_dir, io, dry_run, write_files)
    if status == "incomplete":
        return _handle_incomplete_selection(
            target, home_dir, io, dry_run=dry_run, write_files=write_files, allow_pick_different=False
        )

    cat_label = target["category_label"]
    print(f"\n  {green(_sym('→', '->'))} Selected agent: {bold(target['title'])} {dim(f'({cat_label})')}")
    print(f"    {target['one_liner']}")
    if not step_0_vps_check(catalog, io, dry_run=dry_run, target_agent=target):
        return None, False, 0
    print_step(1, 5, f"Configure {target['title']}")
    return target, False, None


def _handle_all_installed_flow(
    catalog: dict[str, Any],
    catalog_dir: Path,
    home_dir: Path,
    io: PromptIO,
    args: argparse.Namespace,
    *,
    write_files: bool,
) -> int:
    print_box(
        [
            green(f"{_sym('✓', '[ok]')} All Tuik agents are already installed on this machine."),
            "Your existing keys, settings, and history stay safe when you update.",
        ],
        title="All Agents Installed",
        border_fn=green,
    )
    if args.dry_run:
        return 0
    print("  1. Update all installed agents safely (recommended)")
    print("  2. Pick one agent to update")
    print("  3. Exit")
    choice = _ask_menu_choice(io, ("1", "2", "3"))
    if choice == "1":
        return _run_safe_upgrade_all(catalog_dir, list(catalog["agents"]), home_dir, io, args.dry_run, write_files)
    if choice == "2":
        picked = step_1_pick_agent(catalog, io, None, home_dir=home_dir, requested_category=args.category)
        return _run_safe_upgrade(catalog_dir, picked, home_dir, io, args.dry_run, write_files)
    print(dim("\n  No changes made. Your existing agents were kept as is.\n"))
    return 0


def _pick_agent_interactive_loop(
    catalog: dict[str, Any],
    catalog_dir: Path,
    home_dir: Path,
    io: PromptIO,
    args: argparse.Namespace,
    *,
    write_files: bool,
) -> tuple[dict[str, Any] | None, bool, int | None]:
    if not step_0_vps_check(catalog, io, dry_run=args.dry_run):
        return None, False, 0

    while True:
        picked = step_1_pick_agent(catalog, io, None, home_dir=home_dir, requested_category=args.category)
        status = get_agent_install_status(home_dir, picked)
        if status == "not_installed":
            return picked, False, None
        if status == "incomplete":
            return _handle_incomplete_selection(
                picked, home_dir, io, dry_run=args.dry_run, write_files=write_files, allow_pick_different=False
            )
        _print_already_installed_notice(picked)
        print(f"  1. Update {picked['title']} safely (recommended, keeps your keys, settings, and history)")
        print("  2. Pick a different agent")
        print("  3. Exit")
        choice = _ask_menu_choice(io, ("1", "2", "3"))
        if choice == "1":
            return None, False, _run_safe_upgrade(catalog_dir, picked, home_dir, io, args.dry_run, write_files)
        if choice == "2":
            continue
        print(dim(f"\n  Kept your current {picked['title']} setup as is.\n"))
        return None, False, 0


def _select_agent_for_setup(
    catalog: dict[str, Any],
    catalog_dir: Path,
    home_dir: Path,
    io: PromptIO,
    args: argparse.Namespace,
    *,
    write_files: bool,
) -> tuple[dict[str, Any] | None, bool, int | None]:
    requested_agent = args.agent_flag or args.positional_agent
    if requested_agent:
        return _resolve_targeted_agent_flow(
            catalog, catalog_dir, home_dir, io, requested_agent, dry_run=args.dry_run, write_files=write_files
        )
    if io.non_interactive:
        print(red("  Pass --agent <name> when running in automated mode."), file=sys.stderr)
        raise SystemExit(2)

    all_installed = bool(catalog.get("agents")) and all(
        is_agent_installed(home_dir, ag["slug"], ag) for ag in catalog["agents"]
    )
    if all_installed:
        return None, False, _handle_all_installed_flow(catalog, catalog_dir, home_dir, io, args, write_files=write_files)

    incomplete_agents = _find_incomplete_agents(catalog, home_dir)
    if incomplete_agents:
        agent, resuming, exit_code = _handle_incomplete_selection(
            incomplete_agents[0], home_dir, io,
            dry_run=args.dry_run, write_files=write_files,
            allow_pick_different=True, extra_incomplete=incomplete_agents[1:],
        )
        if agent is not None or exit_code is not None:
            return agent, resuming, exit_code

    return _pick_agent_interactive_loop(catalog, catalog_dir, home_dir, io, args, write_files=write_files)


def _stage_or_reuse_profile(
    *,
    catalog_dir: Path,
    agent: dict[str, Any],
    home_dir: Path,
    chosen_lang: str,
    requested_lang: str | None,
    hermes_bin: str | None,
    resuming: bool,
    completed_steps: set[str],
    dry_run: bool,
    write_files: bool,
) -> Path:
    existing_dir = home_dir / ".hermes" / "profiles" / agent["slug"]
    if resuming and "files" in completed_steps and (existing_dir / "config.yaml").is_file():
        print(green(f"  {_sym('✓', '[ok]')} Agent files already set up"))
        if write_files and not dry_run:
            if hermes_bin and "engine" not in completed_steps:
                mark_setup_step(existing_dir, "engine", slug=agent["slug"])
            if requested_lang is not None:
                write_env_atomic(existing_dir / ".env", {"TUIK_AGENT_LANG": chosen_lang}, template_path=existing_dir / ".env.example")
                mark_setup_step(existing_dir, "language", slug=agent["slug"], lang=chosen_lang)
        return existing_dir

    print_step(3, 5, f"Setting up your {agent['title']}")
    return stage_isolated_profile(
        catalog_dir=catalog_dir, agent=agent, home_dir=home_dir,
        lang=chosen_lang, dry_run=dry_run, write_files=write_files,
    )


def _run_install_pipeline(
    catalog: dict[str, Any],
    catalog_dir: Path,
    agent: dict[str, Any],
    home_dir: Path,
    io: PromptIO,
    args: argparse.Namespace,
    *,
    resuming: bool,
    write_files: bool,
) -> int:
    existing_dir = home_dir / ".hermes" / "profiles" / agent["slug"]
    existing_env = read_env_file(existing_dir / ".env")
    resume_state = load_setup_state(existing_dir) if resuming else None
    completed_steps = set((resume_state or {}).get("completed_steps") or [])

    saved_lang = (
        (str(resume_state.get("lang") or "").strip() if resume_state else "")
        or existing_env.get("TUIK_AGENT_LANG", "").strip()
        or None
    )
    chosen_lang = step_1b_pick_language(
        io, args.lang, dry_run=args.dry_run, agent=agent, resuming=resuming, saved_lang=saved_lang
    )
    hermes_bin = step_2_engine_check(
        agent, io, home_dir=home_dir, dry_run=args.dry_run, resuming=resuming, resume_state=resume_state
    )

    prefill_env = collect_saved_provider_keys(
        home_dir, existing_dir, include_tuikbrain=bool(agent.get("needs_tuikbrain_engine"))
    )
    profile_dir = _stage_or_reuse_profile(
        catalog_dir=catalog_dir, agent=agent, home_dir=home_dir,
        chosen_lang=chosen_lang, requested_lang=args.lang, hermes_bin=hermes_bin,
        resuming=resuming, completed_steps=completed_steps, dry_run=args.dry_run, write_files=write_files,
    )

    step_4_api_keys(
        agent, io, profile_dir=profile_dir, home_dir=home_dir,
        dry_run=args.dry_run, write_files=write_files, prefill_env=prefill_env, resuming=resuming,
    )

    if agent.get("needs_tuikbrain_engine") and not (resuming and "keys" in completed_steps and (home_dir / "brain").is_dir()):
        _tb_setup._finalize_tuikbrain_vault(io, home_dir=home_dir, dry_run=args.dry_run, fmt=_fmt())

    launch_info = step_5_channel_and_launch(
        agent, io, catalog_dir=catalog_dir, profile_dir=profile_dir, home_dir=home_dir,
        hermes_bin=hermes_bin, channel_override=args.channel, existing_env=read_env_file(profile_dir / ".env"),
        dry_run=args.dry_run, write_files=write_files, resuming=resuming,
        resume_state=load_setup_state(profile_dir) if resuming else None,
    )
    _print_final_banner(catalog, agent, launch_info)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    catalog_dir = args.catalog_dir.resolve()
    catalog = load_catalog(catalog_dir)
    home_dir = args.home.resolve() if args.home is not None else Path.home().resolve()

    if args.list:
        print_agent_list(catalog, home_dir)
        return 0

    write_files = (not args.dry_run) or (args.home is not None)
    requested_agent = args.agent_flag or args.positional_agent

    print_box(
        [bold("Tuik Agents Setup"), dim("Private AI agents on your own computer or server, free forever")],
        border_fn=cyan,
    )

    io = PromptIO(non_interactive=args.non_interactive)
    try:
        if args.upgrade:
            agent = step_1_pick_agent(catalog, io, requested_agent, home_dir=home_dir, requested_category=args.category)
            return _run_safe_upgrade(catalog_dir, agent, home_dir, io, args.dry_run, write_files)

        agent, resuming, exit_code = _select_agent_for_setup(
            catalog, catalog_dir, home_dir, io, args, write_files=write_files
        )
        if exit_code is not None or agent is None:
            return exit_code or 0

        return _run_install_pipeline(
            catalog, catalog_dir, agent, home_dir, io, args, resuming=resuming, write_files=write_files
        )
    except KeyboardInterrupt:
        print(yellow("\n\n  Setup cancelled. Run the setup command again anytime to pick up where you left off.\n"))
        return 130
    except EOFError:
        print(yellow("\n\n  Setup paused because input ended. Run setup in an interactive terminal to finish.\n"))
        return 1
    finally:
        io.close()


if __name__ == "__main__":
    raise SystemExit(main())
