#!/usr/bin/env python3
"""Tuik Free Agents Catalog interactive and targeted installer wizard.

Stdlib-only Python 3.10+ installer inspired by Tiny Fish's clean 1-command UX:
  Step 0: 24/7 VPS vs local machine check (with Marco's verified Contabo links)
  Step 1: 3-category agent picker (For Founders, For Companies, For Everyone)
  Step 2: Hermes Agent, Tuik Brain engine, and plugin Python dependency checks
  Step 3: Fresh isolated profile creation (never touches `default`) + path hydration
  Step 4: Guided agent-specific API keys (with referral links + live validation)
  Step 5: Channel connection (Telegram auto-ID via getUpdates, or Slack Socket Mode) + launch
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

HERMES_INSTALL_CMD = "curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash"
UV_INSTALL_CMD = "curl -LsSf https://astral.sh/uv/install.sh | sh"

SUPPORTED_LANGUAGES: tuple[tuple[str, str], ...] = (
    ("en-US", "English (United States)"),
    ("es-ES", "Spanish (Spain)"),
    ("fr-FR", "French (France)"),
    ("pt-PT", "Portuguese (Portugal)"),
)

_LANG_ALIASES: dict[str, str] = {
    "en": "en-US",
    "en-us": "en-US",
    "en_us": "en-US",
    "english": "en-US",
    "es": "es-ES",
    "es-es": "es-ES",
    "es_es": "es-ES",
    "spanish": "es-ES",
    "espanol": "es-ES",
    "fr": "fr-FR",
    "fr-fr": "fr-FR",
    "fr_fr": "fr-FR",
    "french": "fr-FR",
    "francais": "fr-FR",
    "pt": "pt-PT",
    "pt-pt": "pt-PT",
    "pt_pt": "pt-PT",
    "portuguese": "pt-PT",
    "portugues": "pt-PT",
}


def normalize_language(raw: str | None) -> str | None:
    if raw is None:
        return None
    cleaned = raw.strip().lower()
    if not cleaned:
        return None
    return _LANG_ALIASES.get(cleaned)


def language_label(code: str) -> str:
    for c, label in SUPPORTED_LANGUAGES:
        if c == code:
            return label
    return code

# ANSI helpers (disabled automatically when not a TTY or NO_COLOR is set)
USE_COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR")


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


# ── TTY Input Helpers (Safe under `curl ... | bash`) ──────────────────────────────────────────


class PromptIO:
    """Reads interactive answers from stdin or /dev/tty when piped."""

    def __init__(self, *, non_interactive: bool = False) -> None:
        self.non_interactive = non_interactive
        self._tty_in: Any = None
        if not non_interactive and not sys.stdin.isatty():
            try:
                self._tty_in = open("/dev/tty", "r", encoding="utf-8")
            except OSError:
                self._tty_in = None

    def close(self) -> None:
        if self._tty_in is not None:
            try:
                self._tty_in.close()
            except OSError:
                pass
            self._tty_in = None

    def ask(self, prompt: str, *, default: str = "") -> str:
        if self.non_interactive:
            return default
        suffix = f" [{default}]" if default else ""
        full_prompt = f"{prompt}{suffix}: "
        if self._tty_in is not None:
            sys.stdout.write(full_prompt)
            sys.stdout.flush()
            line = self._tty_in.readline()
            if not line:
                return default
            val = line.strip()
            return val if val else default
        try:
            val = input(full_prompt).strip()
        except EOFError:
            return default
        return val if val else default

    def ask_secret(self, prompt: str, *, default: str = "") -> str:
        if self.non_interactive:
            return default
        if sys.stdin.isatty():
            try:
                val = getpass.getpass(f"{prompt}: ").strip()
                return val if val else default
            except (EOFError, getpass.GetPassWarning):
                return default
        # Fallback when piped with /dev/tty
        return self.ask(prompt, default=default)

    def confirm(self, prompt: str, *, default: bool = True) -> bool:
        if self.non_interactive:
            return default
        hint = "Y/n" if default else "y/N"
        ans = self.ask(f"{prompt} ({hint})", default="y" if default else "n").lower()
        if ans in ("y", "yes"):
            return True
        if ans in ("n", "no"):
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


def print_agent_list(catalog: dict[str, Any]) -> None:
    count = len(catalog.get("agents", []))
    print(bold(f"\nTuik Free Agents Catalog ({count} self-hosted agents)\n"))
    by_cat: dict[str, list[dict[str, Any]]] = {}
    for ag in catalog["agents"]:
        by_cat.setdefault(ag["category"], []).append(ag)

    for cat in catalog["categories"]:
        print(bold(cyan(f"  {cat['label']}")) + dim(f" - {cat['description']}"))
        for ag in by_cat.get(cat["id"], []):
            ch = " + ".join(c.title() for c in ag["channels"])
            print(f"    - {bold(ag['slug'])} ({ch})")
            print(f"      {ag['one_liner']}")
        print()


# ── Live HTTPS Provider & Channel Validation ──────────────────────────────────────────────────


def _https_request(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    timeout: float = 8.0,
) -> tuple[int | None, dict[str, Any] | None, str]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        return None, None, "invalid_url"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            parsed_json = None
            try:
                parsed_json = json.loads(raw) if raw.strip() else None
            except json.JSONDecodeError:
                parsed_json = None
            return int(resp.status), parsed_json, ""
    except urllib.error.HTTPError as exc:
        return int(exc.code), None, str(exc.reason or "")
    except Exception as exc:
        return None, None, type(exc).__name__


def validate_provider_key(provider_key: str, raw_value: str) -> tuple[str, str]:
    """Validate an API key live without spending credits. Returns (valid|invalid|unverified, detail)."""
    val = (raw_value or "").strip().strip("`\"'")
    if len(val) < 12 or any(ch.isspace() for ch in val):
        return "invalid", "Key looks too short or contains spaces."

    if provider_key == "openrouter":
        code, _, _ = _https_request(
            "https://openrouter.ai/api/v1/auth/key",
            headers={"Authorization": f"Bearer {val}", "Accept": "application/json"},
        )
        if code == 200:
            return "valid", "OpenRouter key verified."
        if code in (401, 403):
            return "invalid", "OpenRouter rejected this key as invalid or revoked."
        return "unverified", "Could not reach OpenRouter right now (saved anyway)."

    if provider_key == "treg":
        code, _, _ = _https_request(
            "https://treg.to/call/__ping_check__",
            headers={"X-Treg-Token": val, "Content-Type": "application/json"},
            method="POST",
            body={},
        )
        if code in (200, 400, 404, 422):
            return "valid", "treg.to token verified."
        if code in (401, 403):
            return "invalid", "treg.to rejected this token as invalid or expired."
        return "unverified", "Could not reach treg.to right now (saved anyway)."

    if provider_key == "zernio":
        code, _, _ = _https_request(
            "https://zernio.com/api/v1/profiles",
            headers={"Authorization": f"Bearer {val}", "Accept": "application/json"},
        )
        if code == 200:
            return "valid", "Zernio key verified."
        if code in (401, 403):
            return "invalid", "Zernio rejected this key as invalid or expired."
        return "unverified", "Could not reach Zernio right now (saved anyway)."

    if provider_key == "composio":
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
        code_v3, _, _ = _https_request(
            "https://backend.composio.dev/api/v3/toolkits?limit=1",
            headers={"x-api-key": val, "Accept": "application/json"},
        )
        if code_v3 == 200:
            return "valid", "Composio key verified."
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

    if provider_key == "context_dev":
        code, _, _ = _https_request(
            "https://api.context.dev/v1/brand/retrieve",
            headers={
                "X-API-Key": val,
                "Authorization": f"Bearer {val}",
                "Content-Type": "application/json",
            },
            method="POST",
            body={},
        )
        if code in (200, 400, 422):
            return "valid", "Context.dev key verified."
        if code in (401, 403):
            return "invalid", "Context.dev rejected this key as invalid or expired."
        return "unverified", "Could not reach Context.dev right now (saved anyway)."

    return "unverified", "Saved."


def telegram_get_me(bot_token: str) -> tuple[bool, str]:
    code, payload, _ = _https_request(f"https://api.telegram.org/bot{bot_token}/getMe")
    if code == 200 and isinstance(payload, dict) and payload.get("ok"):
        username = payload.get("result", {}).get("username", "")
        return True, str(username)
    return False, ""


def telegram_detect_user_id(bot_token: str, *, timeout_seconds: int = 90) -> tuple[str, str] | None:
    """Poll Telegram getUpdates until the owner sends /start to the bot."""
    # Clear old update offset first so we detect a fresh message or recent /start
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        code, payload, _ = _https_request(
            f"https://api.telegram.org/bot{bot_token}/getUpdates?timeout=5",
            timeout=10.0,
        )
        if code == 200 and isinstance(payload, dict) and payload.get("ok"):
            results = payload.get("result") or []
            for upd in reversed(results):
                msg = upd.get("message") or upd.get("edited_message") or {}
                sender = msg.get("from") or {}
                chat = msg.get("chat") or {}
                uid = sender.get("id")
                cid = chat.get("id")
                if uid and not sender.get("is_bot"):
                    return str(uid), str(cid or uid)
        time.sleep(2.0)
    return None


def slack_auth_test(bot_token: str) -> tuple[bool, str]:
    code, payload, _ = _https_request(
        "https://slack.com/api/auth.test",
        headers={"Authorization": f"Bearer {bot_token}", "Content-Type": "application/json"},
        method="POST",
        body={},
    )
    if code == 200 and isinstance(payload, dict) and payload.get("ok"):
        team = payload.get("team") or "your Slack workspace"
        bot_name = payload.get("user") or "bot"
        return True, f"{bot_name} in {team}"
    return False, ""


# ── File & Profile Helpers ────────────────────────────────────────────────────────────────────


def write_env_atomic(env_path: Path, updates: dict[str, str], *, template_path: Path | None = None) -> None:
    """Atomically write or update KEY=VALUE pairs in env_path with 0600 permissions."""
    env_path.parent.mkdir(parents=True, exist_ok=True)
    if env_path.is_file():
        lines = env_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    elif template_path is not None and template_path.is_file():
        lines = template_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    else:
        lines = []

    remaining = {k: v for k, v in updates.items() if v is not None}
    out: list[str] = []
    seen: set[str] = set()

    for line in lines:
        stripped = line.strip()
        matched_key: str | None = None
        if stripped and not stripped.startswith("#") and "=" in stripped:
            cand = stripped.split("=", 1)[0].strip()
            if cand in remaining:
                matched_key = cand
        elif stripped.startswith("#") and "=" in stripped:
            cand = stripped.lstrip("# ").split("=", 1)[0].strip()
            if cand in remaining and remaining[cand] != "":
                matched_key = cand

        if matched_key is not None:
            if matched_key not in seen:
                out.append(f"{matched_key}={remaining[matched_key]}")
                seen.add(matched_key)
            continue
        out.append(line)

    for k, v in remaining.items():
        if k not in seen and v != "":
            out.append(f"{k}={v}")

    payload = "\n".join(out).rstrip("\n") + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".env.tmp.", dir=str(env_path.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.replace(tmp_name, env_path)
        os.chmod(env_path, 0o600)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def hydrate_profile_placeholders(
    profile_dir: Path,
    home_dir: Path,
    *,
    skip_rel_paths: frozenset[str] = frozenset(),
) -> int:
    """Replace __HERMES_PROFILE_DIR__ and __TUIKBRAIN_VAULT__ in config & scripts."""
    replacements = {
        "__HERMES_PROFILE_DIR__": str(profile_dir),
        "__TUIKBRAIN_VAULT__": str(home_dir / "brain"),
    }
    hydrated_files = 0
    for root_str, _, filenames in os.walk(profile_dir):
        root_path = Path(root_str)
        rel_root = root_path.relative_to(profile_dir)
        for fname in filenames:
            rel_posix = (rel_root / fname).as_posix() if rel_root != Path(".") else fname
            if rel_posix in skip_rel_paths:
                continue
            fpath = root_path / fname
            if fpath.suffix.lower() not in {".yaml", ".yml", ".json", ".sh", ".py", ".md", ".example", ".txt"}:
                continue
            try:
                text = fpath.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            updated = text
            for placeholder, value in replacements.items():
                if placeholder in updated:
                    updated = updated.replace(placeholder, value)
            if updated != text:
                fpath.write_text(updated, encoding="utf-8")
                hydrated_files += 1
    return hydrated_files


def update_slack_admin_in_config(config_path: Path, slack_user_id: str) -> None:
    """Write the owner's Slack member ID into allow_admin_from and group_allow_admin_from."""
    if not config_path.is_file() or not slack_user_id:
        return
    text = config_path.read_text(encoding="utf-8")
    if "REPLACE_WITH_SLACK_ADMIN_USER_ID" in text:
        text = text.replace("REPLACE_WITH_SLACK_ADMIN_USER_ID", slack_user_id)
    else:
        text = re.sub(
            r"(allow_admin_from:\s*)\[\s*\]",
            rf"\1\n        - {slack_user_id}",
            text,
        )
    config_path.write_text(text, encoding="utf-8")


def find_hermes_binary(home_dir: Path) -> str | None:
    candidates = [
        shutil.which("hermes"),
        str(home_dir / ".local" / "bin" / "hermes"),
        "/usr/local/bin/hermes",
    ]
    for cand in candidates:
        if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def find_hermes_venv_python(hermes_bin: str | None, home_dir: Path) -> str:
    """Locate Hermes's Python venv so plugin pip deps land in the right interpreter."""
    candidates = [
        home_dir / ".hermes" / "hermes-agent" / "venv" / "bin" / "python3",
        Path("/usr/local/lib/hermes-agent/venv/bin/python3"),
    ]
    if hermes_bin:
        try:
            first_line = Path(hermes_bin).read_text(encoding="utf-8", errors="ignore").splitlines()[0]
            if first_line.startswith("#!") and "python" in first_line:
                shebang_py = first_line[2:].strip().split()[0]
                if os.path.isfile(shebang_py):
                    candidates.insert(0, Path(shebang_py))
        except Exception:
            pass
    for c in candidates:
        if c.is_file() and os.access(c, os.X_OK):
            return str(c)
    return sys.executable


# Paths preserved verbatim during --upgrade so user secrets, settings, DBs, and notes are never overwritten.
UPGRADE_PROTECTED_FILES = frozenset({
    ".env",
    "config.yaml",
    "auth.json",
    "state.db",
    "projects.db",
    "cron/jobs.json",
})

UPGRADE_PROTECTED_DIRS = frozenset({
    "workspace",
    "sessions",
    "memories",
    "runtime",
    "logs",
    "cache",
    "audio_cache",
    "image_cache",
    "backups",
    "plugin-data",
    "pairing",
})


def upgrade_isolated_profile(
    *,
    catalog_dir: Path,
    agent: dict[str, Any],
    home_dir: Path,
    dry_run: bool,
    write_files: bool,
) -> Path:
    """Refresh templates, hooks, plugins, and skills in place without touching user data."""
    slug = agent["slug"]
    if slug == "default":
        raise ValueError("Refusing to upgrade the default profile.")

    src_agent_dir = catalog_dir / agent["path"]
    if not src_agent_dir.is_dir():
        raise FileNotFoundError(f"Agent template folder missing: {src_agent_dir}")

    profile_dir = home_dir / ".hermes" / "profiles" / slug
    if not profile_dir.is_dir():
        print(red(f"Error: Profile '{slug}' does not exist at {profile_dir}."), file=sys.stderr)
        print(f"Run a fresh install first (without --upgrade): install.sh --agent {slug}", file=sys.stderr)
        raise SystemExit(2)

    if not write_files:
        print(dim(f"  [dry-run] Would upgrade templates/hooks/plugins/skills in: {profile_dir}"))
        print(dim("  [dry-run] Would preserve .env, config.yaml, state.db, cron/jobs.json, and workspace/"))
        return profile_dir

    updated_count = 0
    for root_str, _, filenames in os.walk(src_agent_dir):
        root_path = Path(root_str)
        rel_root = root_path.relative_to(src_agent_dir)
        if rel_root.parts and rel_root.parts[0] in UPGRADE_PROTECTED_DIRS:
            continue
        dest_root = profile_dir / rel_root
        dest_root.mkdir(parents=True, exist_ok=True)
        for fname in filenames:
            rel_file = (rel_root / fname).as_posix() if rel_root != Path(".") else fname
            if rel_file in UPGRADE_PROTECTED_FILES:
                continue
            shutil.copy2(root_path / fname, dest_root / fname)
            updated_count += 1

    # Refresh required shared plugins
    shared_src_root = catalog_dir / "shared-plugins"
    shared_plugins = list(agent.get("shared_plugins") or [
        "openrouter-everything",
        "model-providers/openrouter-everything",
    ])
    for plugin_rel in shared_plugins:
        src_plugin = shared_src_root / plugin_rel
        dest_plugin = profile_dir / "plugins" / plugin_rel
        if src_plugin.is_dir():
            if dest_plugin.exists():
                shutil.rmtree(dest_plugin)
            shutil.copytree(src_plugin, dest_plugin)

    # Hydrate placeholders ONLY in refreshed template files (never touch user config.yaml or .env)
    hydrate_profile_placeholders(profile_dir, home_dir, skip_rel_paths=UPGRADE_PROTECTED_FILES)

    # Restore executable permissions on hooks and scripts
    for folder in ("agent-hooks", "scripts"):
        fdir = profile_dir / folder
        if fdir.is_dir():
            for item in fdir.iterdir():
                if item.is_file() and item.suffix in (".py", ".sh"):
                    os.chmod(item, 0o755)

    # Ensure .env stays 0600 if present (never modifying its contents)
    env_file = profile_dir / ".env"
    if env_file.is_file():
        os.chmod(env_file, 0o600)

    tag = "[sandbox dry-run] Upgraded" if dry_run else "Upgraded"
    print(green(f"  {tag} {updated_count} template/code files in {profile_dir}"))
    print(dim("  Preserved: .env, config.yaml, state.db, cron/jobs.json, and workspace/"))
    return profile_dir


def stage_isolated_profile(
    *,
    catalog_dir: Path,
    agent: dict[str, Any],
    home_dir: Path,
    lang: str,
    dry_run: bool,
    write_files: bool,
) -> Path:
    """Copy template files + shared plugins into <home>/.hermes/profiles/<slug>."""
    slug = agent["slug"]
    if slug == "default":
        raise ValueError("Refusing to write to the default profile.")

    src_agent_dir = catalog_dir / agent["path"]
    if not src_agent_dir.is_dir():
        raise FileNotFoundError(f"Agent template folder missing: {src_agent_dir}")

    profile_dir = home_dir / ".hermes" / "profiles" / slug

    if not write_files:
        print(dim(f"  [dry-run] Would create isolated profile at: {profile_dir}"))
        print(dim(f"  [dry-run] Would copy template files from: {src_agent_dir}"))
        print(dim(f"  [dry-run] Would install shared plugins: {', '.join(agent.get('shared_plugins', []))}"))
        print(dim(f"  [dry-run] Would hydrate __HERMES_PROFILE_DIR__ -> {profile_dir}"))
        return profile_dir

    # Back up existing config.yaml before refreshing templates
    if (profile_dir / "config.yaml").is_file():
        backup_dir = profile_dir / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(profile_dir / "config.yaml", backup_dir / f"config.yaml.{stamp}.bak")

    profile_dir.mkdir(parents=True, exist_ok=True)

    # Copy template tree (preserving any existing user runtime data if reinstalling)
    for root_str, dirnames, filenames in os.walk(src_agent_dir):
        root_path = Path(root_str)
        rel_root = root_path.relative_to(src_agent_dir)
        dest_root = profile_dir / rel_root
        dest_root.mkdir(parents=True, exist_ok=True)
        for fname in filenames:
            src_file = root_path / fname
            dest_file = dest_root / fname
            shutil.copy2(src_file, dest_file)

    # Copy required shared plugins (always includes openrouter-everything + model-providers/openrouter-everything)
    shared_src_root = catalog_dir / "shared-plugins"
    shared_plugins = list(agent.get("shared_plugins") or [
        "openrouter-everything",
        "model-providers/openrouter-everything",
    ])
    for plugin_rel in shared_plugins:
        src_plugin = shared_src_root / plugin_rel
        dest_plugin = profile_dir / "plugins" / plugin_rel
        if src_plugin.is_dir():
            if dest_plugin.exists():
                shutil.rmtree(dest_plugin)
            shutil.copytree(src_plugin, dest_plugin)

    # Create config.yaml from config.example.yaml if absent (or overwrite when freshly installing)
    cfg_example = profile_dir / "config.example.yaml"
    cfg_live = profile_dir / "config.yaml"
    if cfg_example.is_file():
        shutil.copy2(cfg_example, cfg_live)
        os.chmod(cfg_live, 0o600)

    # Initialize cron/jobs.json if missing
    cron_example = profile_dir / "cron" / "jobs.example.json"
    cron_live = profile_dir / "cron" / "jobs.json"
    if cron_example.is_file() and not cron_live.is_file():
        shutil.copy2(cron_example, cron_live)

    # Hydrate __HERMES_PROFILE_DIR__ and __TUIKBRAIN_VAULT__ across config, hooks, and scripts
    hydrate_profile_placeholders(profile_dir, home_dir)

    # Ensure cache and export folders exist
    for sub in ("workspace/exports", "cache/images", "cache/audio", "audio_cache", "image_cache"):
        (profile_dir / sub).mkdir(parents=True, exist_ok=True)

    # Mark hooks and scripts executable
    for folder in ("agent-hooks", "scripts"):
        fdir = profile_dir / folder
        if fdir.is_dir():
            for item in fdir.iterdir():
                if item.is_file() and item.suffix in (".py", ".sh"):
                    os.chmod(item, 0o755)

    # Ensure .env exists with strict 0600 permissions and chosen TUIK_AGENT_LANG
    env_file = profile_dir / ".env"
    write_env_atomic(
        env_file,
        {"TUIK_AGENT_LANG": lang},
        template_path=profile_dir / ".env.example",
    )

    if dry_run:
        print(green(f"  [sandbox dry-run] Staged isolated profile at {profile_dir} (default untouched, TUIK_AGENT_LANG={lang})"))
    else:
        print(green(f"  Created isolated profile at {profile_dir} (TUIK_AGENT_LANG={lang})"))
    return profile_dir


# ── Wizard Steps ──────────────────────────────────────────────────────────────────────────────


def step_0_vps_check(catalog: dict[str, Any], io: PromptIO, *, dry_run: bool) -> bool:
    print(bold("\nStep 0 of 5: Where will this agent run?"))
    print("  Your agent runs privately on your own computer or Linux server.")
    print("  A small 24/7 server keeps Telegram and Slack replies instant even when your laptop is closed.")
    print()

    vps_opts = catalog.get("vps_options", [])
    print(bold("  Need an affordable 24/7 Linux server?"))
    for opt in vps_opts:
        print(f"    - {bold(opt['label'])}: {opt['detail']}")
        print(f"      {cyan(opt['url'])}")
    print(dim(f"  Note: {catalog.get('affiliate_disclosure', '')}"))
    print()

    if io.non_interactive or dry_run:
        print(dim(f"  Detected host: {platform.system()} {platform.machine()}"))
        return True

    print("  1. I am already on my 24/7 Linux server (VPS)")
    print("  2. I am installing on my Mac or local Linux machine")
    print("  3. I want to grab a 24/7 VPS first and come back")
    choice = io.ask("Choose 1, 2, or 3", default="1")
    if choice == "3":
        print("\nGrab your Ubuntu 24.04 server using one of the links above, SSH into it, and re-run:")
        print(f"  {bold(catalog['install_command'])}")
        return False
    return True


def step_1_pick_agent(catalog: dict[str, Any], io: PromptIO, requested: str | None) -> dict[str, Any]:
    if requested:
        found = resolve_agent(catalog, requested)
        if found is None:
            print(red(f"\nUnknown agent: '{requested}'"))
            print_agent_list(catalog)
            raise SystemExit(2)
        print(bold("\nStep 1 of 5: Selected agent"))
        print(f"  {green('->')} {bold(found['title'])} ({found['slug']}) [{found['category_label']}]")
        print(f"     {found['one_liner']}")
        return found

    if io.non_interactive:
        print(red("Error: Pass --agent <slug> when running with --non-interactive."), file=sys.stderr)
        raise SystemExit(2)

    print(bold("\nStep 1 of 5: Pick a free Tuik agent\n"))
    by_cat: dict[str, list[dict[str, Any]]] = {}
    for ag in catalog["agents"]:
        by_cat.setdefault(ag["category"], []).append(ag)

    ordered: list[dict[str, Any]] = []
    idx = 1
    for cat in catalog["categories"]:
        print(bold(cyan(f"  {cat['label']}")) + dim(f" ({cat['description']})"))
        for ag in by_cat.get(cat["id"], []):
            channels = " / ".join(c.title() for c in ag["channels"])
            print(f"    {bold(str(idx))}. {bold(ag['title'])} {dim(f'[{channels}]')}")
            print(f"       {ag['one_liner']}")
            ordered.append(ag)
            idx += 1
        print()

    while True:
        raw = io.ask(f"Enter a number (1-{len(ordered)}) or agent slug", default="1")
        if raw.isdigit():
            num = int(raw)
            if 1 <= num <= len(ordered):
                chosen = ordered[num - 1]
                print(f"  {green('->')} Selected {bold(chosen['title'])} ({chosen['slug']})")
                return chosen
        found = resolve_agent(catalog, raw)
        if found is not None:
            print(f"  {green('->')} Selected {bold(found['title'])} ({found['slug']})")
            return found
        print(yellow("  Please enter a valid number or slug."))


def step_1b_pick_language(io: PromptIO, requested_lang: str | None, *, dry_run: bool) -> str:
    if requested_lang is not None:
        resolved = normalize_language(requested_lang)
        if resolved is None:
            valid = ", ".join(code for code, _ in SUPPORTED_LANGUAGES)
            print(red(f"\nUnsupported language: '{requested_lang}'. Supported values: {valid}"), file=sys.stderr)
            raise SystemExit(2)
        print(f"  {green('->')} Default language: {bold(resolved)} ({language_label(resolved)})")
        return resolved

    if io.non_interactive or dry_run:
        print(f"  {green('->')} Default language: {bold('en-US')} (English (United States))")
        return "en-US"

    print(bold("\n  Pick your agent's default language:"))
    for idx, (code, label) in enumerate(SUPPORTED_LANGUAGES, start=1):
        default_tag = " [default]" if code == "en-US" else ""
        print(f"    {bold(str(idx))}. {bold(code)} - {label}{default_tag}")
    while True:
        raw = io.ask("  Choose 1-4 or locale code", default="1")
        if raw.isdigit():
            num = int(raw)
            if 1 <= num <= len(SUPPORTED_LANGUAGES):
                code, label = SUPPORTED_LANGUAGES[num - 1]
                print(f"  {green('->')} Default language: {bold(code)} ({label})")
                return code
        resolved = normalize_language(raw)
        if resolved is not None:
            print(f"  {green('->')} Default language: {bold(resolved)} ({language_label(resolved)})")
            return resolved
        print(yellow("  Please enter 1-4 or one of: en-US, es-ES, fr-FR, pt-PT."))


def step_2_engine_check(
    agent: dict[str, Any],
    io: PromptIO,
    *,
    home_dir: Path,
    dry_run: bool,
) -> str | None:
    print(bold("\nStep 2 of 5: Checking Hermes Agent and requirements"))
    hermes_bin = find_hermes_binary(home_dir)
    if hermes_bin:
        print(green(f"  Found Hermes Agent: {hermes_bin}"))
    else:
        print(yellow("  Hermes Agent is not installed yet."))
        print(f"  Install command: {bold(HERMES_INSTALL_CMD)}")
        if dry_run:
            print(dim("  [dry-run] Skipping Hermes Agent install."))
        elif io.confirm("Install Hermes Agent now?", default=True):
            res = subprocess.run(["bash", "-lc", HERMES_INSTALL_CMD], check=False)
            if res.returncode != 0:
                print(yellow("  Hermes installer exited with an error. You can install it manually and re-run."))
            hermes_bin = find_hermes_binary(home_dir)

    # Extra engine guidance for Second Brain Agent (tuikbrain)
    if agent.get("needs_tuikbrain_engine"):
        print(bold("\n  Second Brain engine check (tuikbrain + PostgreSQL pgvector):"))
        tb_bin = shutil.which("tuikbrain") or (
            str(home_dir / ".local" / "bin" / "tuikbrain")
            if (home_dir / ".local" / "bin" / "tuikbrain").is_file()
            else None
        )
        if tb_bin:
            print(green(f"  Found tuikbrain CLI: {tb_bin}"))
        else:
            print("  Tuik Brain stores your notes as local Markdown files backed by PostgreSQL (pgvector).")
            print("  Quick engine setup:")
            print(f"    1. Start Postgres: git clone https://github.com/Tuik-AI/tuikbrain.git && cd tuikbrain && docker compose up -d")
            print(f"    2. Install CLI:    {UV_INSTALL_CMD} && uv tool install tuikbrain")
            print(f"    3. Initialize:     tuikbrain init --vault ~/brain && tuikbrain doctor")
            if not dry_run and shutil.which("uv") and io.confirm("Run 'uv tool install tuikbrain' now?", default=True):
                subprocess.run(["uv", "tool", "install", "tuikbrain"], check=False)

    # Plugin Python dependencies (e.g. pyswisseph, beautifulsoup4, tzdata, Pillow for Astrology Agent)
    pip_deps = list(agent.get("pip_deps") or [])
    if pip_deps:
        py_target = find_hermes_venv_python(hermes_bin, home_dir)
        print(f"  Extra Python packages needed: {', '.join(pip_deps)}")
        if dry_run:
            print(dim(f"  [dry-run] Would run: {py_target} -m pip install {' '.join(pip_deps)}"))
        elif io.confirm("Install these Python packages now?", default=True):
            subprocess.run([py_target, "-m", "pip", "install", *pip_deps], check=False)

    return hermes_bin


def step_4_api_keys(
    agent: dict[str, Any],
    io: PromptIO,
    *,
    profile_dir: Path,
    home_dir: Path,
    dry_run: bool,
    write_files: bool,
    prefill_env: dict[str, str],
) -> dict[str, str]:
    print(bold(f"\nStep 4 of 5: Connect API keys for {agent['title']}"))
    print("  Keys are stored privately in your profile .env file (permissions 0600).")
    print()

    collected: dict[str, str] = {}
    all_specs = [
        *(dict(item, _required=True) for item in agent.get("required_env", [])),
        *(dict(item, _required=False) for item in agent.get("optional_env", [])),
    ]

    for spec in all_specs:
        env_var = spec["env_var"]
        is_req = bool(spec["_required"])
        badge = bold("Required") if is_req else dim("Optional, press Enter to skip")
        aff = " (referral link)" if spec.get("affiliate") else ""

        print(f"  {bold(spec['label'])} [{badge}]")
        print(f"    Why: {spec['why']}")
        print(f"    Get key{aff}: {cyan(spec['url'])}")
        if spec.get("credits_url"):
            print(f"    Add $10 to $20 credits: {cyan(spec['credits_url'])}")

        preset = prefill_env.get(env_var, "")
        if dry_run:
            if preset:
                collected[env_var] = preset
                print(dim(f"    [dry-run] Using provided {env_var}"))
            else:
                print(dim(f"    [dry-run] Would prompt for {env_var} (live validation skipped in dry-run)"))
            print()
            continue

        if io.non_interactive:
            if preset:
                collected[env_var] = preset
            print()
            continue

        while True:
            val = preset or io.ask_secret(f"    Paste {env_var}" + ("" if is_req else " (Enter to skip)"))
            preset = ""
            if not val:
                if is_req:
                    print(yellow(f"    {spec['label']} is required. Grab your key at {spec['url']} and paste it above."))
                    continue
                print(dim("    Skipped (you can add it anytime later with /keys in chat)."))
                break

            status, detail = validate_provider_key(spec["provider"], val)
            if status == "valid":
                print(green(f"    OK: {detail}"))
                collected[env_var] = val
                break
            if status == "unverified":
                print(yellow(f"    Note: {detail}"))
                collected[env_var] = val
                break
            print(red(f"    Invalid key: {detail}"))
            if io.confirm("    Try pasting this key again?", default=True):
                continue
            if io.confirm("    Save it anyway?", default=False):
                collected[env_var] = val
                break
            if is_req:
                print(yellow(f"    {spec['label']} is required. Please paste a valid key (or Ctrl+C to exit)."))
                continue
            break
        print()

    if write_files and collected:
        write_env_atomic(profile_dir / ".env", collected, template_path=profile_dir / ".env.example")
        if agent.get("needs_tuikbrain_engine"):
            tb_env = home_dir / ".tuikbrain" / ".env"
            tb_keys = {k: v for k, v in collected.items() if k in ("OPENROUTER_API_KEY", "COMPOSIO_API_KEY", "TREG_TOKEN")}
            if tb_keys:
                write_env_atomic(tb_env, tb_keys)

    return collected


def step_5_channel_and_launch(
    agent: dict[str, Any],
    io: PromptIO,
    *,
    profile_dir: Path,
    hermes_bin: str | None,
    channel_override: str | None,
    dry_run: bool,
    write_files: bool,
) -> None:
    slug = agent["slug"]
    channels: list[str] = list(agent["channels"])
    print(bold("\nStep 5 of 5: Connect chat channel and launch"))

    if channel_override:
        chosen_channels = [c.strip().lower() for c in channel_override.split(",") if c.strip()]
    elif len(channels) == 1:
        chosen_channels = channels
    elif dry_run or io.non_interactive:
        chosen_channels = [channels[0]]
    else:
        print("  This agent supports both Telegram and Slack:")
        print("    1. Telegram (fastest for solo use)")
        print("    2. Slack (best for teams with /access controls)")
        print("    3. Both Telegram and Slack")
        pick = io.ask("Choose 1, 2, or 3", default="1")
        if pick == "2":
            chosen_channels = ["slack"]
        elif pick == "3":
            chosen_channels = ["telegram", "slack"]
        else:
            chosen_channels = ["telegram"]

    env_updates: dict[str, str] = {}

    if "telegram" in chosen_channels:
        print(bold("\n  Telegram setup:"))
        print("    1. Open Telegram and message @BotFather")
        print("    2. Send /newbot, pick a name and username, and copy the bot token")
        if dry_run or io.non_interactive:
            print(dim("    [dry-run] Would capture TELEGRAM_BOT_TOKEN and auto-detect TELEGRAM_ALLOWED_USERS via getUpdates"))
        else:
            bot_token = io.ask_secret("    Paste your Telegram bot token (Enter to configure later)")
            if bot_token:
                ok, username = telegram_get_me(bot_token)
                if ok:
                    print(green(f"    Connected to bot @{username}"))
                    env_updates["TELEGRAM_BOT_TOKEN"] = bot_token
                    print(f"    Now open https://t.me/{username} in Telegram and tap Start (/start).")
                    print("    Waiting up to 90 seconds to auto-detect your Telegram user ID...")
                    detected = telegram_detect_user_id(bot_token, timeout_seconds=90)
                    if detected:
                        uid, cid = detected
                        print(green(f"    Auto-detected your Telegram user ID: {uid}"))
                        env_updates["TELEGRAM_ALLOWED_USERS"] = uid
                        env_updates["TELEGRAM_HOME_CHANNEL"] = cid
                    else:
                        print(yellow("    Timed out waiting for /start. You can enter your numeric Telegram user ID manually."))
                        manual_id = io.ask("    Telegram numeric user ID (from @userinfobot, or Enter to add later)")
                        if manual_id:
                            env_updates["TELEGRAM_ALLOWED_USERS"] = manual_id
                            env_updates["TELEGRAM_HOME_CHANNEL"] = manual_id
                else:
                    print(yellow("    Could not verify that Telegram bot token. Skipping save for now, add it to .env later."))

    if "slack" in chosen_channels:
        manifest_path = profile_dir / "slack-app-manifest.yaml"
        print(bold("\n  Slack setup (Socket Mode, no public webhook needed):"))
        print(f"    1. Open {cyan('https://api.slack.com/apps?new_app=1')} and click 'Create New App' -> 'From a manifest'")
        print(f"    2. Pick your workspace and paste the manifest from:")
        print(f"       {bold(str(manifest_path))}")
        print("    3. Click 'Install to Workspace' and copy the Bot User OAuth Token")
        print("    4. Under 'Basic Information' -> 'App-Level Tokens', create a token with scope 'connections:write'")
        print("    5. In Slack, click your profile -> three dots -> 'Copy member ID' (starts with U)")

        if dry_run or io.non_interactive:
            print(dim("    [dry-run] Would capture SLACK_BOT_TOKEN, SLACK_APP_TOKEN, and owner member ID"))
            print(dim(f"    [dry-run] Would update allow_admin_from in {profile_dir / 'config.yaml'}"))
        else:
            bot_tok = io.ask_secret("    Paste SLACK_BOT_TOKEN (Enter to configure later)")
            app_tok = io.ask_secret("    Paste SLACK_APP_TOKEN (Enter to configure later)") if bot_tok else ""
            owner_id = io.ask("    Paste your Slack member ID (e.g. U0123456789)") if bot_tok else ""
            if bot_tok:
                ok, info = slack_auth_test(bot_tok)
                if ok:
                    print(green(f"    Verified Slack bot: {info}"))
                else:
                    print(yellow("    Could not verify Slack bot token live. Saving it anyway."))
                env_updates["SLACK_BOT_TOKEN"] = bot_tok
            if app_tok:
                env_updates["SLACK_APP_TOKEN"] = app_tok
            if owner_id:
                env_updates["SLACK_ALLOWED_USERS"] = owner_id
                owner_var = agent.get("slack_owner_env_var")
                if owner_var:
                    env_updates[owner_var] = owner_id
                if write_files:
                    update_slack_admin_in_config(profile_dir / "config.yaml", owner_id)

    if write_files and env_updates:
        write_env_atomic(profile_dir / ".env", env_updates, template_path=profile_dir / ".env.example")

    # Notion OAuth for PM Agent
    if agent.get("needs_notion_oauth"):
        notion_cmd = f"hermes --profile {slug} mcp login notion"
        print(bold("\n  Notion 1-click sign-in:"))
        print(f"    Run: {bold(notion_cmd)}")
        if not dry_run and not io.non_interactive and hermes_bin:
            if io.confirm("    Sign in to Notion now?", default=True):
                subprocess.run([hermes_bin, "--profile", slug, "mcp", "login", "notion"], check=False)

    # Launch gateway
    install_cmd = f"hermes --profile {slug} gateway install"
    run_cmd = f"hermes --profile {slug} gateway run"
    print(bold("\n  Start your agent:"))
    if dry_run or io.non_interactive:
        print(f"    Background service: {bold(install_cmd)}")
        print(f"    Foreground mode:    {bold(run_cmd)}")
    elif hermes_bin:
        print(f"    1. Install and start as a 24/7 background service ({install_cmd})")
        print(f"    2. Run once in this terminal ({run_cmd})")
        print("    3. Skip launch for now")
        launch_pick = io.ask("Choose 1, 2, or 3", default="1")
        if launch_pick == "1":
            subprocess.run([hermes_bin, "--profile", slug, "gateway", "install"], check=False)
        elif launch_pick == "2":
            subprocess.run([hermes_bin, "--profile", slug, "gateway", "run"], check=False)
    else:
        print("    Install Hermes Agent first, then start your profile:")
        print(f"      {bold(install_cmd)}")


# ── Main CLI Entrypoint ───────────────────────────────────────────────────────────────────────


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="install.sh",
        description="Install any self-hosted agent from the Tuik Free Agents Catalog.",
    )
    parser.add_argument("positional_agent", nargs="?", default=None, help="Agent slug or alias (e.g. tuik-linkedin-agent, linkedin)")
    parser.add_argument("--agent", "-a", dest="agent_flag", default=None, help="Agent slug or alias")
    parser.add_argument("--lang", "-l", dest="lang", default=None, help="Default agent language: en-US (default), es-ES, fr-FR, or pt-PT")
    parser.add_argument("--channel", default=None, help="Channel for dual-channel agents: telegram, slack, or telegram,slack")
    parser.add_argument("--home", type=Path, default=None, help="Override $HOME for isolated sandbox installs/tests")
    parser.add_argument("--catalog-dir", type=Path, default=Path(__file__).resolve().parent.parent, help="Path to local catalog directory")
    parser.add_argument("--upgrade", action="store_true", help="Refresh an existing profile's templates/hooks/plugins/skills without overwriting .env, config.yaml, DBs, or workspace")
    parser.add_argument("--dry-run", action="store_true", help="Preview install steps (stages files only if --home is also set)")
    parser.add_argument("--non-interactive", action="store_true", help="Do not prompt; use flags and defaults")
    parser.add_argument("--list", action="store_true", help="List all catalog agents by category and exit")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    catalog_dir = args.catalog_dir.resolve()
    catalog = load_catalog(catalog_dir)

    if args.list:
        print_agent_list(catalog)
        return 0

    home_dir = args.home.resolve() if args.home is not None else Path.home().resolve()
    # Write files when not dry-run, OR when dry-run targets an explicit sandbox --home
    write_files = (not args.dry_run) or (args.home is not None)
    requested_agent = args.agent_flag or args.positional_agent

    print(bold("\n============================================================"))
    print(bold("  Tuik Free Agents Catalog Installer"))
    print(dim("  Self-hosted, private, free forever on your own machine"))
    print(bold("============================================================"))

    io = PromptIO(non_interactive=args.non_interactive)
    try:
        if args.upgrade:
            agent = step_1_pick_agent(catalog, io, requested_agent)
            print(bold(f"\nUpgrading isolated profile '{agent['slug']}' (safe in-place refresh)"))
            profile_dir = upgrade_isolated_profile(
                catalog_dir=catalog_dir,
                agent=agent,
                home_dir=home_dir,
                dry_run=args.dry_run,
                write_files=write_files,
            )
            print(bold("\n------------------------------------------------------------"))
            print(green(f"  Upgrade complete for {agent['title']} in:"))
            print(f"    {bold(str(profile_dir))}")
            print(f"  Restart to load updates: hermes --profile {agent['slug']} gateway restart")
            print(bold("------------------------------------------------------------\n"))
            return 0

        if not step_0_vps_check(catalog, io, dry_run=args.dry_run):
            return 0

        agent = step_1_pick_agent(catalog, io, requested_agent)
        chosen_lang = step_1b_pick_language(io, args.lang, dry_run=args.dry_run)
        hermes_bin = step_2_engine_check(agent, io, home_dir=home_dir, dry_run=args.dry_run)

        print(bold(f"\nStep 3 of 5: Setting up isolated profile '{agent['slug']}'"))
        profile_dir = stage_isolated_profile(
            catalog_dir=catalog_dir,
            agent=agent,
            home_dir=home_dir,
            lang=chosen_lang,
            dry_run=args.dry_run,
            write_files=write_files,
        )

        prefill_env = {
            k: os.environ[k]
            for k in (
                "OPENROUTER_API_KEY",
                "TREG_TOKEN",
                "ZERNIO_API_KEY",
                "COMPOSIO_API_KEY",
                "CONTEXT_DEV_API_KEY",
            )
            if os.environ.get(k)
        }
        step_4_api_keys(
            agent,
            io,
            profile_dir=profile_dir,
            home_dir=home_dir,
            dry_run=args.dry_run,
            write_files=write_files,
            prefill_env=prefill_env,
        )

        step_5_channel_and_launch(
            agent,
            io,
            profile_dir=profile_dir,
            hermes_bin=hermes_bin,
            channel_override=args.channel,
            dry_run=args.dry_run,
            write_files=write_files,
        )

        print(bold("\n------------------------------------------------------------"))
        print(green(f"  All set! {agent['title']} is configured in:"))
        print(f"    {bold(str(profile_dir))}")
        print(f"  Check status anytime: hermes --profile {agent['slug']} gateway status")
        print(f"  Need a custom agent for your team? Visit {cyan(catalog['website'])}")
        print(bold("------------------------------------------------------------\n"))
        return 0
    finally:
        io.close()


if __name__ == "__main__":
    raise SystemExit(main())
