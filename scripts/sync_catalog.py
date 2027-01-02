#!/usr/bin/env python3
"""Idempotent sanitizer and sync script for Tuik Agents Catalog.

Syncs clean allowlisted template files from local Hermes profiles
($HOME/.hermes/profiles/<slug>) and shared plugins ($HOME/tuik/shared-plugins)
into this repository, strips all runtime state/secrets/internal ops files,
replaces machine-specific paths with portable placeholders
(__HERMES_PROFILE_DIR__, __TUIKBRAIN_VAULT__, $HOME), and fails fast if any
secret token, personal ID, forbidden runtime artifact, or hardcoded host root
path remains anywhere in the catalog.

Usage:
    python3 scripts/sync_catalog.py                     # sync all catalog agents + shared plugins
    python3 scripts/sync_catalog.py --only tuik-pm-agent
    python3 scripts/sync_catalog.py --allow-missing     # skip agents whose source profile does not exist yet
    python3 scripts/sync_catalog.py --audit-only        # run strict security & hygiene audit only
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import stat
import string
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
CATALOG_JSON = REPO_ROOT / "catalog.json"
DEFAULT_PROFILES_ROOT = Path(os.environ.get("HERMES_PROFILES_DIR", Path.home() / ".hermes" / "profiles"))
DEFAULT_SHARED_PLUGINS_ROOT = Path(os.environ.get("TUIK_SHARED_PLUGINS_DIR", Path.home() / "tuik" / "shared-plugins"))
SLACK_MANIFESTS_DIR = REPO_ROOT / "installer" / "slack_manifests"

CANONICAL_LOCALES: tuple[str, ...] = (
    "en-US",
    "en-GB",
    "es-ES",
    "es-MX",
    "pt-PT",
    "pt-BR",
    "fr-FR",
    "de-DE",
    "it-IT",
    "nl-NL",
    "sv-SE",
    "nb-NO",
    "da-DK",
    "pl-PL",
    "cs-CZ",
    "ro-RO",
    "uk-UA",
    "ru-RU",
    "tr-TR",
    "zh-CN",
    "zh-TW",
    "ja-JP",
    "ko-KR",
    "hi-IN",
    "id-ID",
    "vi-VN",
    "th-TH",
    "ar-SA",
    "he-IL",
)

# Strict top-level allowlist for files and folders copied from each profile.
ALLOWED_TOP_LEVEL_FILES = frozenset({
    ".env.example",
    ".gitignore",
    ".no-bundled-skills",
    "README.md",
    "SOUL.md",
    "config.example.yaml",
    "profile.yaml",
    "pm-agent-bug-routing.example.json",
})

ALLOWED_TOP_LEVEL_DIRS = frozenset({
    "agent-hooks",
    "assets",
    "cron",
    "hooks",
    "plugins",
    "scripts",
    "skills",
})

# Shared plugins synced once at repo root (never duplicated per agent).
SHARED_PLUGIN_DIRS = (
    "openrouter-everything",
    "model-providers/openrouter-everything",
    "advanced-delegation",
)

# Relative paths or filenames inside a profile that are NEVER exported.
EXCLUDED_DIR_NAMES = frozenset({
    ".git",
    "__pycache__",
    ".pytest_cache",
    "vendor",
    "tests",
    "test",
    "sessions",
    "memories",
    "logs",
    "cache",
    "audio_cache",
    "image_cache",
    "backups",
    "state-snapshots",
    "pending",
    "pending_messages",
    "plugin-data",
    "plugin-update-checks",
    "runtime",
    "workspace",
    "bot_relay",
    "bot-desktop",
    "platforms",
    "pairing",
    "pt-pt-guard",
    # Shared plugins are synced into repo-level shared-plugins/, not duplicated per agent.
    "openrouter-everything",
    "model-providers",
    "advanced-delegation",
    # Bundled Hermes plugins auto-dropped by the host daemon (disabled in all catalog agents).
    "google",
    "hermes-mobile-app-connector",
    "homeassistant",
    "qqbot",
    "weixin",
})

EXCLUDED_FILE_NAMES = frozenset({
    ".env",
    "config.yaml",
    "auth.json",
    "QA_PLAYBOOK.md",
    "slack-app-relay-manifest.yaml",
    "jobs.json",
    ".bundled_manifest",
    ".curator_state",
    ".install-metadata.json",
    ".usage.json",
    ".skills_prompt_snapshot.json",
    ".clean_shutdown",
    "log_hash_salt",
    "shell-hooks-allowlist.json",
    "models_dev_cache.json",
    "models_dev_cache.etag",
    "pytest.ini",
    "check_skill_boundary.py",
    "pm_agent_error_watchdog.py",
    "qa_cases.json",
    "qa_local.py",
    "qa_slack_driver.py",
    "relay_bridge.py",
    "tuikbrain-bootstrap.sh",
    "welcome_message.py",
})

EXCLUDED_FILE_SUFFIXES = frozenset({
    ".db",
    ".db-shm",
    ".db-wal",
    ".sqlite",
    ".sqlite3",
    ".pyc",
    ".pyo",
    ".so",
    ".dylib",
    ".dll",
    ".log",
    ".lock",
    ".pem",
    ".key",
})

EXCLUDED_FILE_PATTERNS = (
    re.compile(r"^qa_.*\.(?:py|json|sh)$"),
    re.compile(r".*-claim(?:-watcher)?\.py$"),
    re.compile(r".*-bootstrap\.sh$"),
    re.compile(r"^test_.*\.py$"),
    re.compile(r".*_test\.py$"),
)

TEXT_EXTENSIONS = frozenset({
    ".py",
    ".sh",
    ".yaml",
    ".yml",
    ".json",
    ".md",
    ".txt",
    ".example",
    ".toml",
    ".cfg",
    ".ini",
})

TEXT_FILENAMES = frozenset({
    ".env.example",
    ".gitignore",
    ".no-bundled-skills",
    "README.md",
    "SOUL.md",
    "LICENSE",
})

# Security & sanitization audit rules (fail-fast).
SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("OpenRouter API key", re.compile(r"(?<![A-Za-z0-9_-])sk-or-v1-[A-Za-z0-9_-]{12,}")),
    ("Anthropic API key", re.compile(r"(?<![A-Za-z0-9_-])sk-ant-[A-Za-z0-9_-]{12,}")),
    ("Slack bot token", re.compile(r"(?<![A-Za-z0-9_-])xoxb-[0-9]{8,}-[A-Za-z0-9_-]{12,}")),
    ("Slack app token", re.compile(r"(?<![A-Za-z0-9_-])xapp-[0-9]+-[A-Za-z0-9_-]{16,}")),
    ("treg.to token", re.compile(r"(?<![A-Za-z0-9_-])treg_(?=[A-Za-z0-9_-]*[0-9])[A-Za-z0-9_-]{16,}")),
    ("Composio Connect key", re.compile(r"(?<![A-Za-z0-9_-])ck_[A-Za-z0-9_-]{16,}")),
    ("Context.dev secret", re.compile(r"(?<![A-Za-z0-9_-])ctxt_secret_[A-Za-z0-9_-]{12,}")),
    ("Telegram bot token", re.compile(r"(?<![0-9A-Za-z_-])[0-9]{8,10}:[A-Za-z0-9_-]{30,}(?![A-Za-z0-9_-])")),
    ("Private key block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |)PRIVATE KEY-----")),
)

# SHA-256 digests of blocked personal IDs and private internal project identifiers
# (stored hashed so zero plaintext personal IDs or private names live in this repo).
BLOCKED_TOKEN_SHA256: dict[str, str] = {
    "f010b61e9c8f48cd5cfcfff72966344eeab89487ff399583056eb94d1665e2fe": "personal Telegram user ID",
    "ced7b29fb49bb20e06875009bad4f88d23df76cafc67799c880b54045149e413": "personal Telegram user ID",
    "ff6810b88e8c3f762da0fd1074c82e0fb2acfe7d0ccb749b15abaa312e40ed88": "personal Slack member ID",
    "cdb4e6ee3b130899b61d898a94463911ffa38fbcbd660a56825286624adc0020": "private project identifier",
    "dbb70e21584061e9b561cbc37494e15478550b8d0f53192e501b818f519e4511": "private internal identifier",
    "08b94d588b7f9a2db4200de962b607e0967e575b78ff22227e77ece0346e196e": "private internal identifier",
}

CANDIDATE_ID_RE = re.compile(r"\b(?:[0-9]{8,12}|U[A-Z0-9]{8,12}|[A-Za-z][A-Za-z0-9_-]{4,40})\b")
PRIVATE_SINGLE_REPO_CLONE_RE = re.compile(
    r"git\s+clone\s+https://github\.com/Tuik-AI/(?!tuik-agents-catalog(?:\.git)?(?:\s|$)|tuikbrain(?:\.git)?(?:\s|$))[A-Za-z0-9._-]+(?:\.git)?[^\n]*"
)
LEGACY_ONBOARD_HEADING_RE = re.compile(r"Option A:\s+Guided free setup on tuik\.ai", re.IGNORECASE)

# Check for forbidden literals without storing raw tokens anywhere in this file.
FORBIDDEN_ROOT_LITERAL = "/" + "root/"
FORBIDDEN_BRAIN_RELAY_LITERAL = "tuik.ai/" + "brain-relay"
FORBIDDEN_BRAIN_RELAY_LEGACY_PATHS = (
    FORBIDDEN_BRAIN_RELAY_LITERAL + "/oauth",
)
FORBIDDEN_SLACK_RELAY_VARS = (
    "SLACK_RELAY_" + "URL",
    "TUIK_SLACK_RELAY_" + "WS_BASE",
)
CLAIM_SCRIPT_REF_RE = re.compile(r"(?<![A-Za-z0-9_.-])([A-Za-z0-9_.-]+-claim\.py)\b")
PUBLIC_BOT_FACTORY_FILES = frozenset({"installer/wizard.py", "SECURITY.md"})
ALLOWED_PUBLIC_BOT_FACTORY_URL_RE = re.compile(
    r"(?:https?://)?tuik\.ai/" + r"brain-relay(?:/(?:public/slot|claim(?:/ack)?))?(?![A-Za-z0-9_/-])"
)


def load_catalog() -> dict[str, Any]:
    return json.loads(CATALOG_JSON.read_text(encoding="utf-8"))


def is_text_file(path: Path) -> bool:
    if path.name in TEXT_FILENAMES:
        return True
    return path.suffix.lower() in TEXT_EXTENSIONS


def should_exclude_file(rel_path: Path) -> bool:
    parts = rel_path.parts
    for part in parts[:-1]:
        if part in EXCLUDED_DIR_NAMES:
            return True
    name = rel_path.name
    if name in EXCLUDED_FILE_NAMES:
        return True
    if name.startswith(".env.") and name != ".env.example":
        return True
    if rel_path.suffix.lower() in EXCLUDED_FILE_SUFFIXES:
        return True
    for rx in EXCLUDED_FILE_PATTERNS:
        if rx.match(name):
            return True
    # Only allow cron/jobs.example.json inside cron/
    if parts[0] == "cron" and name != "jobs.example.json":
        return True
    return False


def get_allowed_skills(source_profile: Path) -> set[str] | None:
    """Read skills.allowed_skills from config.example.yaml if present."""
    cfg_path = source_profile / "config.example.yaml"
    if not cfg_path.is_file():
        return None
    text = cfg_path.read_text(encoding="utf-8", errors="ignore")
    # Minimal indented-list parser to avoid hard dependency on PyYAML
    lines = text.splitlines()
    in_skills = False
    in_allowed = False
    allowed_indent = -1
    skills: set[str] = set()
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent == 0:
            in_skills = stripped.startswith("skills:")
            in_allowed = False
            continue
        if in_skills and stripped.startswith("allowed_skills:"):
            in_allowed = True
            allowed_indent = indent
            continue
        if in_allowed:
            if indent <= allowed_indent and not stripped.startswith("-"):
                in_allowed = False
                continue
            if stripped.startswith("- "):
                val = stripped[2:].strip().strip('"').strip("'")
                if val:
                    skills.add(val)
    return skills or None


def _extract_yaml_top_level_block(text: str, section: str) -> list[str] | None:
    """Return child lines belonging to a top-level YAML mapping key, or None if absent."""
    lines = text.splitlines()
    header_re = re.compile(rf"^{re.escape(section)}:\s*(?:#.*)?$")
    start_idx: int | None = None
    for idx, line in enumerate(lines):
        if header_re.match(line):
            start_idx = idx
            break
    if start_idx is None:
        return None
    block: list[str] = []
    for line in lines[start_idx + 1 :]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            block.append(line)
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent == 0:
            break
        block.append(line)
    return block


def _enforce_config_guardrails(text: str) -> str:
    """Ensure every catalog agent config.example.yaml enforces allow_private_urls: false and gateway.strict: true."""
    lines = text.splitlines()

    # 1. Enforce security.allow_private_urls: false
    sec_start: int | None = None
    sec_end: int | None = None
    for idx, line in enumerate(lines):
        if re.match(r"^security:\s*(?:#.*)?$", line):
            sec_start = idx
            sec_end = len(lines)
            for j in range(idx + 1, len(lines)):
                s = lines[j].strip()
                if s and not s.startswith("#") and (len(lines[j]) - len(lines[j].lstrip(" "))) == 0:
                    sec_end = j
                    break
            break

    if sec_start is not None and sec_end is not None:
        found_allow = False
        for j in range(sec_start + 1, sec_end):
            m = re.match(r"^(\s+)allow_private_urls:\s*\S+(.*)$", lines[j])
            if m:
                lines[j] = f"{m.group(1)}allow_private_urls: false{m.group(2)}"
                found_allow = True
                break
        if not found_allow:
            lines.insert(sec_start + 1, "  allow_private_urls: false")
    else:
        if lines and lines[-1].strip():
            lines.append("")
        lines.extend([
            "security:",
            "  allow_private_urls: false",
            "  redact_secrets: true",
            "  allow_lazy_installs: false",
        ])

    # 2. Enforce gateway.strict: true (add gateway: section if absent)
    gw_start: int | None = None
    gw_end: int | None = None
    for idx, line in enumerate(lines):
        if re.match(r"^gateway:\s*(?:#.*)?$", line):
            gw_start = idx
            gw_end = len(lines)
            for j in range(idx + 1, len(lines)):
                s = lines[j].strip()
                if s and not s.startswith("#") and (len(lines[j]) - len(lines[j].lstrip(" "))) == 0:
                    gw_end = j
                    break
            break

    if gw_start is not None and gw_end is not None:
        found_strict = False
        for j in range(gw_start + 1, gw_end):
            m = re.match(r"^(\s+)strict:\s*\S+(.*)$", lines[j])
            if m:
                lines[j] = f"{m.group(1)}strict: true{m.group(2)}"
                found_strict = True
                break
        if not found_strict:
            lines.insert(gw_start + 1, "  strict: true")
    else:
        if lines and lines[-1].strip():
            lines.append("")
        lines.extend([
            "gateway:",
            "  strict: true",
        ])

    return "\n".join(lines).rstrip("\n") + "\n"


def _strip_blocked_regex_alts(segment: str) -> str:
    """Remove any '|token' regex branch whose normalized identifier matches BLOCKED_TOKEN_SHA256."""
    normalized = re.sub(r"\\s\*|[^a-z0-9]", "", segment.lower())
    if normalized and hashlib.sha256(normalized.encode("utf-8")).hexdigest() in BLOCKED_TOKEN_SHA256:
        return ""
    return segment


def sanitize_text_content(text: str, *, slug: str, rel_path: str) -> str:
    """Rewrite machine-specific paths and sanitize template content."""
    root_prefix = "/" + "root"

    # 1. Profile-specific hardcoded paths -> __HERMES_PROFILE_DIR__ (skip README.md so humans see ~/.hermes/profiles/<slug>)
    if rel_path != "README.md":
        text = text.replace(f"{root_prefix}/.hermes/profiles/{slug}", "__HERMES_PROFILE_DIR__")
        text = text.replace(f"~/.hermes/profiles/{slug}", "__HERMES_PROFILE_DIR__")
        # Also handle any legacy unprefixed profile slug in config.example.yaml
        short_legacy = slug.removeprefix("tuik-")
        if short_legacy != slug:
            text = text.replace(f"{root_prefix}/.hermes/profiles/{short_legacy}", "__HERMES_PROFILE_DIR__")
            text = text.replace(f"~/.hermes/profiles/{short_legacy}", "__HERMES_PROFILE_DIR__")

    # 2. TuikBrain vault & binary paths
    if rel_path == "config.example.yaml":
        text = text.replace(f"{root_prefix}/.local/bin/tuikbrain", "tuikbrain")
        text = text.replace(f"cwd: {root_prefix}/brain", "cwd: __TUIKBRAIN_VAULT__")
    elif rel_path.startswith("scripts/tuikbrain_") and rel_path.endswith(".sh"):
        text = text.replace(
            f'export PATH="{root_prefix}/.local/bin:/usr/local/bin:/usr/bin:/bin"',
            'export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"',
        )
        text = text.replace(
            f'TUIKBRAIN_BIN="${{TUIKBRAIN_BIN:-{root_prefix}/.local/bin/tuikbrain}}"',
            'TUIKBRAIN_BIN="${TUIKBRAIN_BIN:-$(command -v tuikbrain || echo "$HOME/.local/bin/tuikbrain")}"',
        )
        text = text.replace(
            f"exec {root_prefix}/.local/bin/tuikbrain",
            'exec "${TUIKBRAIN_BIN:-$(command -v tuikbrain || echo "$HOME/.local/bin/tuikbrain")}"',
        )
        text = text.replace(
            f"$({root_prefix}/.local/bin/tuikbrain",
            '$("${TUIKBRAIN_BIN:-$(command -v tuikbrain || echo "$HOME/.local/bin/tuikbrain")}"',
        )
    elif rel_path == "plugins/tuikbrain-telegram/commands.py":
        text = text.replace(
            f'"{root_prefix}/.local/bin/tuikbrain"',
            'str(Path.home() / ".local" / "bin" / "tuikbrain")',
        )
    elif rel_path == "plugins/tuikbrain-telegram/media_utils.py":
        text = text.replace(
            f'os.environ.get("TUIKBRAIN_VAULT", "{root_prefix}/brain")',
            'os.environ.get("TUIKBRAIN_VAULT", str(Path.home() / "brain"))',
        )
    elif rel_path == "agent-hooks/guard-tuikbrain.py":
        text = text.replace(
            f'Path(os.environ.get("TUIKBRAIN_VAULT", "{root_prefix}/brain"))',
            'Path(os.environ.get("TUIKBRAIN_VAULT", str(Path.home() / "brain")))',
        )
        text = text.replace(
            f'Path("{root_prefix}/.hermes/cache/images")',
            'Path.home() / ".hermes" / "cache" / "images"',
        )
        text = text.replace(
            f'Path("{root_prefix}/.hermes/cache/generated/images")',
            'Path.home() / ".hermes" / "cache" / "generated" / "images"',
        )
        text = text.replace(
            f'Path("{root_prefix}/.hermes/image_cache")',
            'Path.home() / ".hermes" / "image_cache"',
        )
        text = text.replace(
            f'Path("{root_prefix}/.hermes/cache/audio")',
            'Path.home() / ".hermes" / "cache" / "audio"',
        )
        text = text.replace(
            f'Path("{root_prefix}/.hermes/audio_cache")',
            'Path.home() / ".hermes" / "audio_cache"',
        )

    # 2b. Generic hardcoded root home .env fallback -> Path.home() / ".hermes" / ".env"
    if rel_path.endswith(".py"):
        text = text.replace(
            f'Path("{root_prefix}/.hermes/.env")',
            'Path.home() / ".hermes" / ".env"',
        )
        text = text.replace(
            f"Path('{root_prefix}/.hermes/.env')",
            'Path.home() / ".hermes" / ".env"',
        )

    # 3. Strip any private project directory paths from guard regexes / constants (generic, no hardcoded names)
    text = re.sub(rf"\|?{re.escape(root_prefix)}/projects/[^/|'\"\s]+/?", "", text)
    text = re.sub(r"\|(?:[A-Za-z0-9_\\s*]+)?", lambda m: _strip_blocked_regex_alts(m.group(0)), text) if rel_path.endswith("_constants.py") else text

    # 4. Rewrite denylist regex literals containing '/'+'root/' into equivalent
    #    regexes matching both root and /home/<user> without storing the raw literal.
    text = text.replace(
        f'File "{root_prefix}/[^\\"]+", line \\d+',
        r'File "/(?:root|home/[^"]+)/[^"]+", line \d+',
    )
    text = text.replace(
        f'File \\"{root_prefix}/[^\\"]+\\", line \\d+',
        r'File \"/(?:root|home/[^"]+)/[^"]+\", line \d+',
    )
    text = text.replace(
        f"{root_prefix}/\\.(?:hermes|tuikbrain)/",
        r"/(?:root|home/[^/\s]+)/\.(?:hermes|tuikbrain)/",
    )
    text = text.replace(
        f"{root_prefix}/\\.hermes/|/home/[^/\\s]+/\\.hermes/",
        r"/(?:root|home/[^/\s]+)/\.hermes/",
    )
    text = text.replace(
        f"{root_prefix}/\\.hermes|{root_prefix}/\\.ssh",
        r"/(?:root|home/[^/\s]+)/\.(?:hermes|ssh)",
    )
    text = text.replace(
        f"{root_prefix}/\\.hermes/",
        r"/(?:root|home/[^/\s]+)/\.hermes/",
    )
    text = text.replace(
        f"{root_prefix}/\\.hermes",
        r"/(?:root|home/[^/\s]+)/\.hermes",
    )
    text = text.replace(
        f"{root_prefix}/\\.ssh",
        r"/(?:root|home/[^/\s]+)/\.ssh",
    )
    text = text.replace(
        f"raw {root_prefix}/.hermes substring check",
        "raw profile-home substring check",
    )

    # 5. Clean up prose examples in SOUL.md and README.md mentioning raw server root path
    if rel_path == "SOUL.md":
        text = text.replace(f"`{root_prefix}/...`", "server home paths")
        text = text.replace(f"{root_prefix}/...", "server home paths")
    if rel_path == "README.md":
        text = text.replace(
            f" If your server user is not `root`, replace `{root_prefix}/.hermes/profiles/{slug}` in `config.yaml` with your own home path, then start the bot:",
            " Then start the bot:",
        )
        text = text.replace(f"{root_prefix}/.hermes/profiles/{slug}", f"~/.hermes/profiles/{slug}")
        text = text.replace(f"{root_prefix}/.hermes/", "~/.hermes/")
        # Normalize affiliate URLs & zero-semicolon HTML entities in exported READMEs
        text = text.replace("https://www.context.dev", "https://link.context.dev/marco-rodrigues")
        text = text.replace("https://zernio.com", "https://zernio.link/marco-rodrigues")
        text = text.replace("&amp;", "and")
        # Normalize banned dashes and known AI-slop phrasing in README prose
        text = text.replace("\u2014", ",")
        text = text.replace("\u2013", "-")
        text = text.replace("- Highlights what worked first", "- Points out what worked first")
        # Remove legacy Option A hosted onboarding section (replaced by 1-command self-hosted installer)
        text = re.sub(
            r"### Option A: Guided free setup on tuik\.ai \(easiest\)\n[^\n]+\n\n### Option B: Self-install with Hermes Agent\n",
            "### Manual clone option\n",
            text,
        )
        # Clean up manual cp/chmod setup block in tuik-astrology-agent README to point to install.sh
        if slug == "tuik-astrology-agent":
            text = re.sub(
                r"Make sure \[Hermes Agent\][^\n]+\n\n```bash\npip install -r[^\n]+[\s\S]*?```\n",
                (
                    "### Manual clone option\n\n"
                    "```bash\n"
                    "git clone https://github.com/Tuik-AI/tuik-agents-catalog.git\n"
                    "cd tuik-agents-catalog\n"
                    "bash install.sh --agent tuik-astrology-agent\n"
                    "```\n"
                ),
                text,
            )
        # Rewrite private single-agent git clone blocks to point to this catalog repo + install.sh
        text = re.sub(
            r"```bash\n(?:mkdir -p ~/\.hermes/profiles\n)?git clone https://github\.com/Tuik-AI/(?!tuik-agents-catalog(?:\.git)?(?:\s|$)|tuikbrain(?:\.git)?(?:\s|$))[^\n]+\n(?:(?:cd |cp |chmod |bash )[^\n]*\n)*```",
            (
                "```bash\n"
                "git clone https://github.com/Tuik-AI/tuik-agents-catalog.git\n"
                "cd tuik-agents-catalog\n"
                f"bash install.sh --agent {slug}\n"
                "```"
            ),
            text,
        )
        # Add 1-command catalog installer right under Quick Setup if not already present
        one_cmd = f"curl -fsSL https://tuik.ai/install.sh | bash -s -- {slug}"
        if one_cmd not in text and "## 🚀 Quick Setup" in text:
            inject = (
                "## 🚀 Quick Setup\n\n"
                "### One-command install (easiest)\n\n"
                "```bash\n"
                f"{one_cmd}\n"
                "```\n\n"
            )
            text = text.replace("## 🚀 Quick Setup\n\n", inject, 1)

    # 6. Sanitize .env.example: remove placeholder token prefixes, stale hosted-relay vars, and banned dashes
    if rel_path == ".env.example":
        cleaned_lines: list[str] = []
        for line in text.splitlines():
            line = line.replace("\u2014", "-").replace("\u2013", "-")
            line = line.replace(" (auto-populated if using Tuik QR Managed-Bot onboarding)", " (auto-populated during setup)")
            if any(
                marker in line
                for marker in (
                    "TUIK_RELAY_URL",
                    "TUIK_PROVISION_TOKEN",
                    "Central Managed-Bot",
                    FORBIDDEN_BRAIN_RELAY_LITERAL,
                )
            ):
                continue
            stripped = line.strip()
            # Blank out fake token values on active assignments
            if stripped and not stripped.startswith("#") and "=" in stripped:
                key, val = stripped.split("=", 1)
                if any(
                    val.strip().startswith(pref)
                    for pref in ("sk-or-v1-", "sk-ant-", "xoxb-", "xapp-", "treg_", "ck_", "ctxt_secret_")
                ):
                    line = f"{key.strip()}="
            elif stripped.startswith("#") and "=" in stripped:
                # Replace commented fake token hints cleanly
                line = re.sub(
                    r"(=\s*)(?:sk-or-v1-|sk-ant-|xoxb-|xapp-|treg_|ck_|ctxt_secret_|sk_|1234567890:)[^\s]*",
                    r"\1",
                    line,
                )
            cleaned_lines.append(line)
        text = "\n".join(cleaned_lines).rstrip("\n") + "\n"

    # 7. Ensure clean bot_name and mandatory security/gateway guardrails on ALL catalog agents
    if rel_path == "config.example.yaml":
        text = text.replace("Nina \u2014 Parenting Agent", "Parenting Agent")
        text = text.replace("Nina · Parenting Agent", "Parenting Agent")
        text = _enforce_config_guardrails(text)

    # 8. Quote plugin.yaml description values containing colons so strict YAML parsers succeed
    if rel_path.endswith("plugin.yaml"):
        fixed_yaml_lines: list[str] = []
        for line in text.splitlines():
            m = re.match(r"^(\s*description:\s+)([^\s\"'|>-].*:\s.*)$", line)
            if m:
                prefix, val = m.group(1), m.group(2).replace('"', '\\"')
                fixed_yaml_lines.append(f'{prefix}"{val}"')
            else:
                fixed_yaml_lines.append(line)
        text = "\n".join(fixed_yaml_lines) + "\n"

    # 9. Normalize generic shell bootstrap scripts in exported profiles
    if rel_path.startswith("scripts/") and rel_path.endswith(".sh"):
        text = text.replace(f"{root_prefix}/.local/bin", "$HOME/.local/bin")
        text = text.replace(f"{root_prefix}/.hermes", "$HOME/.hermes")
        text = text.replace(f"{root_prefix}/.tuikbrain", "$HOME/.tuikbrain")

    return text


def _ensure_gitignore_allows(dest_dir: Path, entries: list[str]) -> None:
    """Append allowlist exceptions to an exported agent's .gitignore if needed."""
    gi = dest_dir / ".gitignore"
    if not gi.is_file():
        return
    text = gi.read_text(encoding="utf-8")
    existing = set(line.strip() for line in text.splitlines())
    missing = [e for e in entries if e not in existing]
    if missing:
        gi.write_text(text.rstrip("\n") + "\n" + "\n".join(missing) + "\n", encoding="utf-8")


def post_process_agent_export(dest_dir: Path, agent: dict[str, Any]) -> None:
    """Apply catalog-level completeness guarantees after copying an agent."""
    slug = agent["slug"]

    # Ensure every Slack-capable agent bundles its clean Socket Mode manifest (and tracks it in git)
    slack_manifest_rel = agent.get("slack_manifest")
    if slack_manifest_rel:
        src_manifest = REPO_ROOT / slack_manifest_rel
        if src_manifest.is_file():
            shutil.copy2(src_manifest, dest_dir / "slack-app-manifest.yaml")
            _ensure_gitignore_allows(dest_dir, ["!slack-app-manifest.yaml"])

    # Ensure cron/jobs.example.json exists and is tracked in git
    cron_example = dest_dir / "cron" / "jobs.example.json"
    if not cron_example.exists():
        cron_example.parent.mkdir(parents=True, exist_ok=True)
        cron_example.write_text('{"jobs": []}\n', encoding="utf-8")
    _ensure_gitignore_allows(dest_dir, ["!cron/", "!cron/jobs.example.json"])
    if (dest_dir / "assets").is_dir():
        _ensure_gitignore_allows(dest_dir, ["!assets/", "!assets/**"])

    # Ensure tuik-lead-sourcing-agent .env.example lists Telegram + required Zernio key too
    if slug == "tuik-lead-sourcing-agent":
        env_ex = dest_dir / ".env.example"
        if env_ex.is_file():
            cur = env_ex.read_text(encoding="utf-8")
            additions: list[str] = []
            if "TELEGRAM_BOT_TOKEN" not in cur:
                additions.extend([
                    "",
                    "# Optional: Telegram delivery (use Telegram, Slack, or both)",
                    "TELEGRAM_BOT_TOKEN=",
                    "TELEGRAM_ALLOWED_USERS=",
                ])
            if "ZERNIO_API_KEY" not in cur:
                additions.extend([
                    "",
                    "# Zernio API key for approved LinkedIn outreach (https://zernio.link/marco-rodrigues)",
                    "ZERNIO_API_KEY=",
                ])
            if additions:
                env_ex.write_text(cur.rstrip("\n") + "\n" + "\n".join(additions) + "\n", encoding="utf-8")


def sync_agent(agent: dict[str, Any], profiles_root: Path) -> tuple[bool, int]:
    slug = agent["slug"]
    src_dir = profiles_root / slug
    dest_dir = REPO_ROOT / agent["path"]

    if not src_dir.is_dir():
        return False, 0

    allowed_skills = get_allowed_skills(src_dir)

    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    copied = 0
    for root_str, dirnames, filenames in os.walk(src_dir):
        root_path = Path(root_str)
        rel_root = root_path.relative_to(src_dir)

        # Prune top-level and excluded directories
        if rel_root == Path("."):
            dirnames[:] = [
                d for d in sorted(dirnames)
                if d in ALLOWED_TOP_LEVEL_DIRS and d not in EXCLUDED_DIR_NAMES
            ]
        else:
            # Inside skills/, prune to allowed_skills when defined
            if rel_root == Path("skills") and allowed_skills is not None:
                dirnames[:] = [
                    d for d in sorted(dirnames)
                    if d in allowed_skills and d not in EXCLUDED_DIR_NAMES
                ]
            else:
                dirnames[:] = [d for d in sorted(dirnames) if d not in EXCLUDED_DIR_NAMES]

        for filename in sorted(filenames):
            if rel_root == Path(".") and filename not in ALLOWED_TOP_LEVEL_FILES:
                continue
            rel_file = rel_root / filename if rel_root != Path(".") else Path(filename)
            if should_exclude_file(rel_file):
                continue

            src_file = root_path / filename
            if src_file.is_symlink():
                # Skip dangling or host-escaping symlinks
                continue
            dest_file = dest_dir / rel_file
            dest_file.parent.mkdir(parents=True, exist_ok=True)

            if is_text_file(src_file):
                raw = src_file.read_text(encoding="utf-8", errors="replace")
                sanitized = sanitize_text_content(
                    raw,
                    slug=slug,
                    rel_path=rel_file.as_posix(),
                )
                dest_file.write_text(sanitized, encoding="utf-8")
            else:
                shutil.copy2(src_file, dest_file)

            # Preserve executable bit on scripts and agent-hooks
            src_mode = src_file.stat().st_mode
            if src_mode & stat.S_IXUSR or rel_file.parts[0] in ("agent-hooks", "scripts"):
                if rel_file.suffix in (".py", ".sh"):
                    os.chmod(dest_file, 0o755)  # noqa: S103

            copied += 1

    post_process_agent_export(dest_dir, agent)
    return True, copied


def sync_shared_plugins(shared_root: Path) -> int:
    dest_root = REPO_ROOT / "shared-plugins"
    if not shared_root.is_dir():
        return 0
    if dest_root.exists():
        shutil.rmtree(dest_root)
    dest_root.mkdir(parents=True, exist_ok=True)

    copied = 0
    for rel_plugin in SHARED_PLUGIN_DIRS:
        src_dir = shared_root / rel_plugin
        if not src_dir.is_dir():
            continue
        dest_dir = dest_root / rel_plugin
        for root_str, dirnames, filenames in os.walk(src_dir):
            root_path = Path(root_str)
            rel_sub = root_path.relative_to(src_dir)
            dirnames[:] = [
                d for d in sorted(dirnames)
                if d not in {".git", "__pycache__", ".pytest_cache", "tests", "test"}
            ]
            for fname in sorted(filenames):
                if fname in {".gitignore", "pytest.ini"} or fname.endswith((".pyc", ".pyo", ".so")):
                    continue
                if fname.startswith("test_") or fname.endswith("_test.py"):
                    continue
                src_file = root_path / fname
                if src_file.is_symlink():
                    continue
                target = dest_dir / rel_sub / fname
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, target)
                copied += 1
    return copied


_ADAPTER_SEND_FORBIDDEN_KWARGS = frozenset({"reply_markup", "reply_keyboard", "parse_mode", "blocks"})
_EXTRA_REPLY_MARKUP_ASSIGN_RE = re.compile(
    r"""\b(?:extra|kwargs|send_kwargs)\[\s*["']reply_(?:markup|keyboard)["']\s*\]\s*="""
)


def _audit_plugin_adapter_send(rel_posix: str, content: str, errors: list[str]) -> None:
    """Block passing unsupported kwargs (like reply_markup) into Hermes adapter.send() wrappers."""
    if not (rel_posix.startswith("for-") and "/plugins/" in rel_posix and rel_posix.endswith(".py")):
        return
    if not any(tok in content for tok in ("adapter.send", "orig_send", "_patched_send", "_wrapped_send", "_guarded_send")):
        return
    try:
        tree = ast.parse(content)
    except SyntaxError as exc:
        errors.append(f"SYNTAX ERROR at {rel_posix}:{exc.lineno}: {exc.msg}")
        return
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn_name = ""
        if isinstance(node.func, ast.Name):
            fn_name = node.func.id
        elif isinstance(node.func, ast.Attribute) and node.func.attr == "send":
            fn_name = "adapter.send"
        if fn_name in {"orig", "orig_send", "original_send", "adapter.send"}:
            for kw in node.keywords:
                if kw.arg in _ADAPTER_SEND_FORBIDDEN_KWARGS:
                    errors.append(
                        f"UNSUPPORTED {fn_name}() kwarg '{kw.arg}' at {rel_posix}:{node.lineno} "
                        "(attach Telegram keyboards via bot.edit_message_reply_markup instead)"
                    )
    lines = content.splitlines()
    for lineno, line in enumerate(lines, start=1):
        if _EXTRA_REPLY_MARKUP_ASSIGN_RE.search(line):
            window = "\n".join(lines[max(0, lineno - 10) : min(len(lines), lineno + 10)])
            if "bot.send_message" not in window:
                errors.append(
                    f"UNSUPPORTED reply_markup/reply_keyboard dict injection into adapter.send kwargs "
                    f"at {rel_posix}:{lineno}"
                )


def audit_repository(catalog: dict[str, Any], *, require_all_agents: bool = True) -> list[str]:
    """Fail-fast security, secret, hardcoded-path, and completeness audit."""
    errors: list[str] = []

    if require_all_agents:
        for agent in catalog["agents"]:
            agent_dir = REPO_ROOT / agent["path"]
            if not agent_dir.is_dir():
                errors.append(f"MISSING agent directory: {agent['path']}")
                continue
            for required_file in ("SOUL.md", "config.example.yaml", ".env.example", "profile.yaml", "README.md"):
                if not (agent_dir / required_file).is_file():
                    errors.append(f"MISSING required file: {agent['path']}/{required_file}")
            # Verify guard hook exists
            guard_rel = agent.get("guard_hook")
            if guard_rel and not (agent_dir / guard_rel).is_file():
                # Fallback check for any agent-hooks/guard-*.py
                guards = list((agent_dir / "agent-hooks").glob("guard-*.py")) if (agent_dir / "agent-hooks").is_dir() else []
                if not guards:
                    errors.append(f"MISSING fail-closed guard hook in {agent['path']}/agent-hooks/")
            # Verify model stack and mandatory security/gateway guardrails in config.example.yaml
            cfg = agent_dir / "config.example.yaml"
            if cfg.is_file():
                cfg_text = cfg.read_text(encoding="utf-8", errors="ignore")
                if "deepseek/deepseek-v4.1-flash-1214" not in cfg_text:
                    errors.append(f"MODEL mismatch in {agent['path']}/config.example.yaml (missing deepseek/deepseek-v4.1-flash-1214)")
                if "anthropic/claude-haiku-5.5" not in cfg_text:
                    errors.append(f"FALLBACK mismatch in {agent['path']}/config.example.yaml (missing anthropic/claude-haiku-5.5)")

                sec_block = _extract_yaml_top_level_block(cfg_text, "security")
                has_allow_private_false = bool(
                    sec_block
                    and any(re.match(r"^\s+allow_private_urls:\s*false\s*(?:#.*)?$", ln, re.IGNORECASE) for ln in sec_block)
                )
                has_allow_private_true = bool(
                    sec_block
                    and any(re.match(r"^\s+allow_private_urls:\s*true\s*(?:#.*)?$", ln, re.IGNORECASE) for ln in sec_block)
                )
                if not has_allow_private_false or has_allow_private_true:
                    errors.append(f"MISSING security.allow_private_urls: false in {agent['path']}/config.example.yaml")

                gw_block = _extract_yaml_top_level_block(cfg_text, "gateway")
                has_gw_strict_false = bool(
                    gw_block
                    and any(re.match(r"^\s+strict:\s*false\s*(?:#.*)?$", ln, re.IGNORECASE) for ln in gw_block)
                )
                has_gw_strict_true = bool(
                    gw_block
                    and any(re.match(r"^\s+strict:\s*true\s*(?:#.*)?$", ln, re.IGNORECASE) for ln in gw_block)
                )
                if has_gw_strict_false:
                    errors.append(f"FORBIDDEN gateway.strict: false in {agent['path']}/config.example.yaml")
                elif not has_gw_strict_true:
                    errors.append(f"MISSING gateway.strict: true in {agent['path']}/config.example.yaml")

            # Verify scripts/*.sh do not reference missing stripped *-claim.py scripts
            scripts_dir = agent_dir / "scripts"
            if scripts_dir.is_dir():
                for sh_path in sorted(scripts_dir.glob("*.sh")):
                    sh_content = sh_path.read_text(encoding="utf-8", errors="ignore")
                    for lineno, line in enumerate(sh_content.splitlines(), start=1):
                        if line.lstrip().startswith("#"):
                            continue
                        for m in CLAIM_SCRIPT_REF_RE.finditer(line):
                            claim_script = m.group(1)
                            if not (scripts_dir / claim_script).is_file():
                                errors.append(
                                    f"MISSING referenced claim script '{claim_script}' at {agent['path']}/scripts/{sh_path.name}:{lineno}"
                                )

    # Scan every file in repo (excluding .git)
    for root_str, dirnames, filenames in os.walk(REPO_ROOT):
        root_path = Path(root_str)
        dirnames[:] = [d for d in sorted(dirnames) if d != ".git"]
        rel_root = root_path.relative_to(REPO_ROOT)

        for d in list(dirnames):
            if d in {"sessions", "memories", "logs", "audio_cache", "image_cache", "backups", "vendor"}:
                errors.append(f"FORBIDDEN directory present: {(rel_root / d).as_posix()}")

        for fname in sorted(filenames):
            fpath = root_path / fname
            rel_posix = (rel_root / fname).as_posix() if rel_root != Path(".") else fname

            # Forbidden file checks
            if fname in {".env", "auth.json", "config.yaml", "relay_bridge.py"}:
                errors.append(f"FORBIDDEN runtime file present: {rel_posix}")
                continue
            if fpath.suffix.lower() in {".db", ".sqlite", ".sqlite3", ".so", ".dylib", ".dll", ".pem", ".key"}:
                errors.append(f"FORBIDDEN binary/db/key file present: {rel_posix}")
                continue

            if not is_text_file(fpath):
                continue

            content = fpath.read_text(encoding="utf-8", errors="ignore")
            _audit_plugin_adapter_send(rel_posix, content, errors)
            for lineno, line in enumerate(content.splitlines(), start=1):
                if FORBIDDEN_ROOT_LITERAL in line:
                    errors.append(f"HARDCODED root path at {rel_posix}:{lineno}")
                for relay_var in FORBIDDEN_SLACK_RELAY_VARS:
                    if relay_var in line:
                        errors.append(f"FORBIDDEN Slack relay variable ({relay_var}) at {rel_posix}:{lineno}")
                if FORBIDDEN_BRAIN_RELAY_LITERAL in line:
                    if rel_posix in PUBLIC_BOT_FACTORY_FILES:
                        cleaned = ALLOWED_PUBLIC_BOT_FACTORY_URL_RE.sub("", line)
                        if FORBIDDEN_BRAIN_RELAY_LITERAL in cleaned or any(p in line for p in FORBIDDEN_BRAIN_RELAY_LEGACY_PATHS):
                            errors.append(f"FORBIDDEN hosted brain-relay reference at {rel_posix}:{lineno}")
                    else:
                        errors.append(f"FORBIDDEN hosted brain-relay reference at {rel_posix}:{lineno}")
                for label, rx in SECRET_PATTERNS:
                    if rx.search(line):
                        errors.append(f"SECRET ({label}) detected at {rel_posix}:{lineno}")
                for tok in CANDIDATE_ID_RE.findall(line):
                    digest = hashlib.sha256(tok.lower().encode("utf-8")).hexdigest()
                    if digest in BLOCKED_TOKEN_SHA256:
                        errors.append(f"BLOCKED {BLOCKED_TOKEN_SHA256[digest]} detected at {rel_posix}:{lineno}")
                if fname == "README.md" and PRIVATE_SINGLE_REPO_CLONE_RE.search(line):
                    errors.append(f"PRIVATE single-agent clone URL at {rel_posix}:{lineno}")
                if fname == "README.md" and LEGACY_ONBOARD_HEADING_RE.search(line):
                    errors.append(f"LEGACY guided-setup heading at {rel_posix}:{lineno}")

    return errors


def _extract_placeholders(text: str) -> tuple[set[str], str | None]:
    """Extract Python str.format() placeholder field names; returns (names, error_or_none)."""
    names: set[str] = set()
    try:
        for _, field_name, _, _ in string.Formatter().parse(text):
            if field_name is not None:
                names.add(field_name)
    except ValueError as exc:
        return set(), str(exc)
    return names, None


def _compare_i18n_node(
    base: Any,
    cand: Any,
    *,
    ctx: str,
    loc: str,
    errors: list[str],
    prose_stats: list[bool],
) -> None:
    if isinstance(base, str):
        if not isinstance(cand, str):
            errors.append(f"{ctx}: expected str, got {type(cand).__name__}")
            return
        if base.strip() and not cand.strip():
            errors.append(f"{ctx}: empty translated string")
            return
        base_ph, base_err = _extract_placeholders(base)
        cand_ph, cand_err = _extract_placeholders(cand)
        if cand_err:
            errors.append(f"{ctx}: invalid format string ({cand_err})")
        elif not base_err and base_ph != cand_ph:
            errors.append(f"{ctx}: placeholder mismatch expected={sorted(base_ph)} got={sorted(cand_ph)}")
        if "\u2014" not in base and "\u2014" in cand:
            errors.append(f"{ctx}: introduced em dash (U+2014)")
        if "\u2013" not in base and "\u2013" in cand:
            errors.append(f"{ctx}: introduced en dash (U+2013)")
        if not loc.startswith("en-") and len(base) >= 28:
            words = re.findall(r"[A-Za-z]{3,}", base)
            if len(words) >= 4 and "http://" not in base and "https://" not in base:
                prose_stats.append(cand.strip() == base.strip())
        return

    if isinstance(base, list):
        if not isinstance(cand, list):
            errors.append(f"{ctx}: expected list, got {type(cand).__name__}")
            return
        if len(cand) != len(base):
            errors.append(f"{ctx}: list length mismatch expected={len(base)} got={len(cand)}")
            return
        for idx, (b_item, c_item) in enumerate(zip(base, cand, strict=True)):
            _compare_i18n_node(b_item, c_item, ctx=f"{ctx}[{idx}]", loc=loc, errors=errors, prose_stats=prose_stats)
        return

    if isinstance(base, dict):
        if not isinstance(cand, dict):
            errors.append(f"{ctx}: expected dict, got {type(cand).__name__}")
            return
        missing = sorted(set(base) - set(cand))
        extra = sorted(set(cand) - set(base))
        if missing:
            errors.append(f"{ctx}: missing keys {missing[:10]}")
        if extra:
            errors.append(f"{ctx}: unexpected extra keys {extra[:10]}")
        for key in sorted(set(base) & set(cand)):
            _compare_i18n_node(base[key], cand[key], ctx=f"{ctx}.{key}", loc=loc, errors=errors, prose_stats=prose_stats)
        return


def audit_i18n(*, require_all_29: bool = True) -> list[str]:
    """Validate all plugin locales/*.json files for completeness, key parity, placeholders, and hygiene."""
    errors: list[str] = []
    locale_dirs = sorted(REPO_ROOT.glob("for-*/*/plugins/*/locales"))
    if not locale_dirs:
        errors.append("No plugin locales/ directories found under for-*/*/plugins/*/locales")
        return errors

    for ldir in locale_dirs:
        rel_dir = ldir.relative_to(REPO_ROOT).as_posix()
        base_path = ldir / "en-US.json"
        if not base_path.is_file():
            errors.append(f"{rel_dir}: missing base en-US.json")
            continue
        try:
            base_data = json.loads(base_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            errors.append(f"{rel_dir}/en-US.json: invalid JSON ({exc})")
            continue
        if not isinstance(base_data, dict):
            errors.append(f"{rel_dir}/en-US.json: root must be a JSON object")
            continue

        # Check stray non-canonical JSON files
        for p in sorted(ldir.glob("*.json")):
            if p.stem not in CANONICAL_LOCALES:
                errors.append(f"{rel_dir}/{p.name}: non-canonical locale filename")

        target_locales = CANONICAL_LOCALES if require_all_29 else tuple(
            loc for loc in CANONICAL_LOCALES if (ldir / f"{loc}.json").is_file()
        )
        for loc in target_locales:
            lpath = ldir / f"{loc}.json"
            if not lpath.is_file():
                errors.append(f"{rel_dir}: missing locale file {loc}.json")
                continue
            try:
                cand_data = json.loads(lpath.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                errors.append(f"{rel_dir}/{loc}.json: invalid UTF-8 JSON ({exc})")
                continue
            if not isinstance(cand_data, dict):
                errors.append(f"{rel_dir}/{loc}.json: root must be a JSON object")
                continue

            if loc == "en-US":
                continue

            ctx_root = f"{rel_dir}/{loc}.json"
            missing = sorted(set(base_data) - set(cand_data))
            extra = sorted(set(cand_data) - set(base_data))
            if missing:
                errors.append(f"{ctx_root}: missing top-level keys {missing[:10]}")
            if extra:
                errors.append(f"{ctx_root}: unexpected top-level keys {extra[:10]}")

            prose_stats: list[bool] = []
            for key in sorted(set(base_data) & set(cand_data)):
                if key == "reply_kb_map":
                    # Keys of reply_kb_map must match the localized button labels in reply_keyboard_rows.
                    kb_map = cand_data.get("reply_kb_map")
                    kb_rows = cand_data.get("reply_keyboard_rows")
                    if not isinstance(kb_map, dict):
                        errors.append(f"{ctx_root}.reply_kb_map: expected dict")
                        continue
                    expected_labels = (
                        {lbl for row in kb_rows for lbl in row if isinstance(lbl, str)}
                        if isinstance(kb_rows, list)
                        else set()
                    )
                    if expected_labels and set(kb_map.keys()) != expected_labels:
                        errors.append(
                            f"{ctx_root}.reply_kb_map: keys {sorted(kb_map.keys())} do not match reply_keyboard_rows {sorted(expected_labels)}"
                        )
                    for k_lbl, v_prompt in kb_map.items():
                        if not isinstance(v_prompt, str) or not v_prompt.strip():
                            errors.append(f"{ctx_root}.reply_kb_map[{k_lbl!r}]: empty prompt")
                    continue

                if key == "_sign_labels":
                    base_signs = base_data[key]
                    cand_signs = cand_data[key]
                    if not isinstance(cand_signs, list) or len(cand_signs) != len(base_signs):
                        errors.append(f"{ctx_root}._sign_labels: expected {len(base_signs)} sign tuples")
                        continue
                    for idx, (bs, cs) in enumerate(zip(base_signs, cand_signs, strict=True)):
                        if not isinstance(cs, list) or len(cs) != 3:
                            errors.append(f"{ctx_root}._sign_labels[{idx}]: expected [slug, emoji, label]")
                            continue
                        if cs[0] != bs[0] or cs[1] != bs[1]:
                            errors.append(f"{ctx_root}._sign_labels[{idx}]: slug/emoji altered expected={bs[:2]} got={cs[:2]}")
                        if not isinstance(cs[2], str) or not cs[2].strip():
                            errors.append(f"{ctx_root}._sign_labels[{idx}]: empty sign name")
                    continue

                _compare_i18n_node(
                    base_data[key],
                    cand_data[key],
                    ctx=f"{ctx_root}.{key}",
                    loc=loc,
                    errors=errors,
                    prose_stats=prose_stats,
                )

            if len(prose_stats) >= 10:
                unchanged = sum(1 for same in prose_stats if same)
                ratio = unchanged / len(prose_stats)
                if ratio > 0.30:
                    errors.append(
                        f"{ctx_root}: appears untranslated ({unchanged}/{len(prose_stats)} long prose strings identical to en-US)"
                    )

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Sanitize and sync Tuik Agents Catalog.")
    parser.add_argument("--profiles-root", type=Path, default=DEFAULT_PROFILES_ROOT, help="Source Hermes profiles directory")
    parser.add_argument("--shared-plugins-root", type=Path, default=DEFAULT_SHARED_PLUGINS_ROOT, help="Source shared-plugins directory")
    parser.add_argument("--only", action="append", default=[], help="Sync only specific agent slug(s)")
    parser.add_argument("--allow-missing", action="store_true", help="Skip agents whose source profile does not exist yet")
    parser.add_argument("--audit-only", action="store_true", help="Run security & completeness audit without syncing")
    parser.add_argument("--audit-i18n", action="store_true", help="Validate all 29 plugin locales/*.json files (key/placeholder/hygiene parity)")
    parser.add_argument("--audit-i18n-partial", action="store_true", help="Validate currently present plugin locales/*.json files without requiring all 29 yet")
    args = parser.parse_args()

    catalog = load_catalog()

    if args.audit_i18n or args.audit_i18n_partial:
        i18n_errors = audit_i18n(require_all_29=not args.audit_i18n_partial)
        if i18n_errors:
            print(f"\nI18N AUDIT FAILED ({len(i18n_errors)} issue(s)):", file=sys.stderr)
            for err in i18n_errors[:80]:
                print(f"  - {err}", file=sys.stderr)
            return 2
        mode = "all 29 locales" if not args.audit_i18n_partial else "present locales"
        print(f"\nI18N AUDIT PASSED ({mode}): 100% key parity, placeholder parity, and clean JSON.")
        if not args.audit_only:
            return 0

    if not args.audit_only:
        only_set = set(args.only)
        shared_count = sync_shared_plugins(args.shared_plugins_root)
        print(f"Synced shared-plugins: {shared_count} files")

        missing: list[str] = []
        for agent in catalog["agents"]:
            slug = agent["slug"]
            if only_set and slug not in only_set:
                continue
            ok, count = sync_agent(agent, args.profiles_root)
            if not ok:
                missing.append(slug)
                print(f"SKIP {slug}: source profile not found at {args.profiles_root / slug}")
            else:
                print(f"SYNC {agent['path']}: {count} clean files")

        if missing and not args.allow_missing:
            print(f"ERROR: Missing source profiles: {', '.join(missing)}", file=sys.stderr)
            return 1

    errors = audit_repository(catalog, require_all_agents=not args.allow_missing and not args.only)
    if errors:
        print(f"\nAUDIT FAILED ({len(errors)} issue(s)):", file=sys.stderr)
        for err in errors[:80]:
            print(f"  - {err}", file=sys.stderr)
        return 2

    print("\nAUDIT PASSED: 0 secrets, 0 personal IDs, 0 hardcoded root paths, 0 forbidden runtime files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
