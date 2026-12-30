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
import getpass
import json
import os
import platform
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from . import oauth_helper
except ImportError:  # pragma: no cover - direct script execution
    import oauth_helper  # type: ignore[no-redef]

try:
    import termios
except ImportError:  # pragma: no cover - Windows fallback
    termios = None  # type: ignore[assignment]

HERMES_INSTALL_CMD = "curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash -s -- --skip-setup --no-gateway-service"
UV_INSTALL_CMD = "curl -LsSf https://astral.sh/uv/install.sh | sh"
TUIK_RELAY_BASE_URL = os.environ.get("TUIK_RELAY_BASE_URL", "https://tuik.ai/brain-relay").rstrip("/")

SUPPORTED_LANGUAGES: tuple[tuple[str, str], ...] = (
    ("en-US", "English (US)"),
    ("en-GB", "English (UK)"),
    ("es-ES", "Spanish (Spain)"),
    ("es-MX", "Spanish (Mexico / LATAM)"),
    ("pt-PT", "Portuguese (Portugal)"),
    ("pt-BR", "Portuguese (Brazil)"),
    ("fr-FR", "French"),
    ("de-DE", "German"),
    ("it-IT", "Italian"),
    ("nl-NL", "Dutch"),
    ("sv-SE", "Swedish"),
    ("nb-NO", "Norwegian"),
    ("da-DK", "Danish"),
    ("pl-PL", "Polish"),
    ("cs-CZ", "Czech"),
    ("ro-RO", "Romanian"),
    ("uk-UA", "Ukrainian"),
    ("ru-RU", "Russian"),
    ("tr-TR", "Turkish"),
    ("zh-CN", "Chinese (Simplified)"),
    ("zh-TW", "Chinese (Traditional)"),
    ("ja-JP", "Japanese"),
    ("ko-KR", "Korean"),
    ("hi-IN", "Hindi"),
    ("id-ID", "Indonesian"),
    ("vi-VN", "Vietnamese"),
    ("th-TH", "Thai"),
    ("ar-SA", "Arabic"),
    ("he-IL", "Hebrew"),
)

_PICKER_SHORT_LABELS: dict[str, str] = {
    "es-MX": "Spanish (Mexico)",
    "pt-PT": "Portuguese (PT)",
    "pt-BR": "Portuguese (BR)",
    "zh-CN": "Chinese (Simp.)",
    "zh-TW": "Chinese (Trad.)",
}

_LANG_ALIASES: dict[str, str] = {
    # English
    "en": "en-US",
    "en-us": "en-US",
    "us": "en-US",
    "english": "en-US",
    "american": "en-US",
    "american english": "en-US",
    "us english": "en-US",
    "english (us)": "en-US",
    "english (united states)": "en-US",
    "en-gb": "en-GB",
    "en-uk": "en-GB",
    "en-au": "en-GB",
    "en-nz": "en-GB",
    "en-ie": "en-GB",
    "en-za": "en-GB",
    "gb": "en-GB",
    "british": "en-GB",
    "british english": "en-GB",
    "uk english": "en-GB",
    "english (uk)": "en-GB",
    "english (united kingdom)": "en-GB",
    # Spanish
    "es": "es-ES",
    "es-es": "es-ES",
    "spanish": "es-ES",
    "espanol": "es-ES",
    "español": "es-ES",
    "castilian": "es-ES",
    "castellano": "es-ES",
    "spain spanish": "es-ES",
    "spanish (spain)": "es-ES",
    "es-mx": "es-MX",
    "es-419": "es-MX",
    "es-ar": "es-MX",
    "es-co": "es-MX",
    "es-cl": "es-MX",
    "es-pe": "es-MX",
    "es-ve": "es-MX",
    "es-ec": "es-MX",
    "es-uy": "es-MX",
    "es-py": "es-MX",
    "es-bo": "es-MX",
    "es-gt": "es-MX",
    "es-cr": "es-MX",
    "es-pa": "es-MX",
    "es-do": "es-MX",
    "es-sv": "es-MX",
    "es-hn": "es-MX",
    "es-ni": "es-MX",
    "es-cu": "es-MX",
    "es-pr": "es-MX",
    "es-us": "es-MX",
    "mx": "es-MX",
    "latam": "es-MX",
    "mexican spanish": "es-MX",
    "latin american spanish": "es-MX",
    "spanish (mexico)": "es-MX",
    "spanish (mexico / latam)": "es-MX",
    "spanish (latam)": "es-MX",
    "espanol (mexico)": "es-MX",
    "español (méxico)": "es-MX",
    # Portuguese
    "pt": "pt-PT",
    "pt-pt": "pt-PT",
    "portuguese": "pt-PT",
    "portugues": "pt-PT",
    "português": "pt-PT",
    "european portuguese": "pt-PT",
    "portugal portuguese": "pt-PT",
    "portuguese (portugal)": "pt-PT",
    "portuguese (pt)": "pt-PT",
    "portugues (portugal)": "pt-PT",
    "português (portugal)": "pt-PT",
    "pt-br": "pt-BR",
    "br": "pt-BR",
    "brazilian": "pt-BR",
    "brazilian portuguese": "pt-BR",
    "portuguese (brazil)": "pt-BR",
    "portuguese (br)": "pt-BR",
    "portugues (brasil)": "pt-BR",
    "português (brasil)": "pt-BR",
    "portugues do brasil": "pt-BR",
    "português do brasil": "pt-BR",
    # French
    "fr": "fr-FR",
    "fr-fr": "fr-FR",
    "fr-ca": "fr-FR",
    "fr-be": "fr-FR",
    "fr-ch": "fr-FR",
    "french": "fr-FR",
    "francais": "fr-FR",
    "français": "fr-FR",
    # German
    "de": "de-DE",
    "de-de": "de-DE",
    "de-at": "de-DE",
    "de-ch": "de-DE",
    "german": "de-DE",
    "deutsch": "de-DE",
    # Italian
    "it": "it-IT",
    "it-it": "it-IT",
    "it-ch": "it-IT",
    "italian": "it-IT",
    "italiano": "it-IT",
    # Dutch
    "nl": "nl-NL",
    "nl-nl": "nl-NL",
    "nl-be": "nl-NL",
    "dutch": "nl-NL",
    "nederlands": "nl-NL",
    "flemish": "nl-NL",
    # Nordic
    "sv": "sv-SE",
    "sv-se": "sv-SE",
    "swedish": "sv-SE",
    "svenska": "sv-SE",
    "nb": "nb-NO",
    "no": "nb-NO",
    "nn": "nb-NO",
    "nb-no": "nb-NO",
    "no-no": "nb-NO",
    "nn-no": "nb-NO",
    "norwegian": "nb-NO",
    "norsk": "nb-NO",
    "bokmal": "nb-NO",
    "bokmål": "nb-NO",
    "da": "da-DK",
    "da-dk": "da-DK",
    "danish": "da-DK",
    "dansk": "da-DK",
    # Central / Eastern Europe
    "pl": "pl-PL",
    "pl-pl": "pl-PL",
    "polish": "pl-PL",
    "polski": "pl-PL",
    "cs": "cs-CZ",
    "cz": "cs-CZ",
    "cs-cz": "cs-CZ",
    "czech": "cs-CZ",
    "cestina": "cs-CZ",
    "čeština": "cs-CZ",
    "ro": "ro-RO",
    "ro-ro": "ro-RO",
    "romanian": "ro-RO",
    "romana": "ro-RO",
    "română": "ro-RO",
    "uk": "uk-UA",
    "ua": "uk-UA",
    "uk-ua": "uk-UA",
    "ukrainian": "uk-UA",
    "українська": "uk-UA",
    "ru": "ru-RU",
    "ru-ru": "ru-RU",
    "russian": "ru-RU",
    "русский": "ru-RU",
    # Turkish
    "tr": "tr-TR",
    "tr-tr": "tr-TR",
    "turkish": "tr-TR",
    "turkce": "tr-TR",
    "türkçe": "tr-TR",
    # East / South / Southeast Asia
    "zh": "zh-CN",
    "zh-cn": "zh-CN",
    "zh-hans": "zh-CN",
    "zh-sg": "zh-CN",
    "cn": "zh-CN",
    "chinese": "zh-CN",
    "mandarin": "zh-CN",
    "simplified chinese": "zh-CN",
    "chinese (simplified)": "zh-CN",
    "chinese (simp.)": "zh-CN",
    "中文": "zh-CN",
    "简体中文": "zh-CN",
    "zh-tw": "zh-TW",
    "zh-hant": "zh-TW",
    "zh-hk": "zh-TW",
    "zh-mo": "zh-TW",
    "tw": "zh-TW",
    "traditional chinese": "zh-TW",
    "chinese (traditional)": "zh-TW",
    "chinese (trad.)": "zh-TW",
    "繁體中文": "zh-TW",
    "台灣中文": "zh-TW",
    "ja": "ja-JP",
    "jp": "ja-JP",
    "ja-jp": "ja-JP",
    "japanese": "ja-JP",
    "nihongo": "ja-JP",
    "日本語": "ja-JP",
    "ko": "ko-KR",
    "kr": "ko-KR",
    "ko-kr": "ko-KR",
    "korean": "ko-KR",
    "hangul": "ko-KR",
    "한국어": "ko-KR",
    "hi": "hi-IN",
    "hi-in": "hi-IN",
    "hindi": "hi-IN",
    "हिन्दी": "hi-IN",
    "हिंदी": "hi-IN",
    "id": "id-ID",
    "in": "id-ID",
    "id-id": "id-ID",
    "indonesian": "id-ID",
    "bahasa": "id-ID",
    "bahasa indonesia": "id-ID",
    "vi": "vi-VN",
    "vn": "vi-VN",
    "vi-vn": "vi-VN",
    "vietnamese": "vi-VN",
    "tieng viet": "vi-VN",
    "tiếng việt": "vi-VN",
    "th": "th-TH",
    "th-th": "th-TH",
    "thai": "th-TH",
    "ไทย": "th-TH",
    # Middle East (RTL)
    "ar": "ar-SA",
    "ar-sa": "ar-SA",
    "ar-ae": "ar-SA",
    "ar-eg": "ar-SA",
    "ar-ma": "ar-SA",
    "arabic": "ar-SA",
    "العربية": "ar-SA",
    "he": "he-IL",
    "iw": "he-IL",
    "he-il": "he-IL",
    "hebrew": "he-IL",
    "עברית": "he-IL",
}

_DEFAULT_BOT_PRESETS: dict[str, str] = {
    "tuikbrain-agent": "tuikbrain",
    "tuik-linkedin-agent": "linkedin_agent",
    "tuik-competitor-analysis-agent": "competitor_agent",
    "tuik-lead-sourcing-agent": "lead_sourcing_agent",
    "tuik-recruiter-agent": "recruiter_agent",
    "tuik-parenting-agent": "parenting_agent",
    "tuik-astrology-agent": "astrology_agent",
    "tuik-english-coach-agent": "english_coach",
    "tuik-upwork-agent": "upwork_agent",
}


def normalize_language(raw: str | None) -> str | None:
    if raw is None:
        return None
    cleaned = " ".join(str(raw).strip().split(".", 1)[0].split("@", 1)[0].replace("_", "-").lower().split())
    if not cleaned:
        return None
    if cleaned in _LANG_ALIASES:
        return _LANG_ALIASES[cleaned]
    parts = cleaned.split("-")
    if len(parts) >= 2:
        two = f"{parts[0]}-{parts[1]}"
        if two in _LANG_ALIASES:
            return _LANG_ALIASES[two]
    return _LANG_ALIASES.get(parts[0])


def _clean_custom_language(raw: str | None) -> str | None:
    """Validate and sanitize a Tier-2 custom language name (e.g. Greek, Finnish, Catalan)."""
    if raw is None:
        return None
    cleaned = " ".join(str(raw).strip().split())
    if not cleaned or len(cleaned) > 60:
        return None
    if cleaned.isdigit() or any(ch in cleaned for ch in ("\n", "\r", "=", '"', "'", "\x00")):
        return None
    if not any(ch.isalpha() for ch in cleaned):
        return None
    if cleaned.isascii() and cleaned.islower():
        return cleaned.title()
    return cleaned


def resolve_language_choice(raw: str | None) -> tuple[str, bool] | None:
    """Return (value, is_tier1) for any preset alias or valid Tier-2 custom language."""
    tier1 = normalize_language(raw)
    if tier1 is not None:
        return tier1, True
    custom = _clean_custom_language(raw)
    if custom is not None:
        return custom, False
    return None


def language_label(code: str) -> str:
    for c, label in SUPPORTED_LANGUAGES:
        if c == code:
            return label
    return code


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


def print_box(lines: list[str], *, title: str = "", border_fn: Any = dim, width: int = 66) -> None:
    content_width = max(width - 4, *(len(_strip_ansi(ln)) for ln in lines), len(_strip_ansi(title)) + 2)
    tl, tr, bl, br, hz, vt = (
        ("╭", "╮", "╰", "╯", "─", "│") if USE_UNICODE else ("+", "+", "+", "+", "-", "|")
    )
    if title:
        clean_title = f" {title} "
        rem = max(2, content_width + 2 - len(_strip_ansi(clean_title)))
        top = f"{tl}{hz}{bold(clean_title)}{hz * max(0, rem - 1)}{tr}"
    else:
        top = f"{tl}{hz * (content_width + 2)}{tr}"
    bot = f"{bl}{hz * (content_width + 2)}{br}"
    print()
    print(border_fn(top) if not title else f"{border_fn(tl + hz)}{bold(' ' + title + ' ')}{border_fn(hz * max(0, content_width + 2 - len(_strip_ansi(' ' + title + ' ')) - 1) + tr)}")
    for ln in lines:
        pad = max(0, content_width - len(_strip_ansi(ln)))
        print(f"{border_fn(vt)} {ln}{' ' * pad} {border_fn(vt)}")
    print(border_fn(bot))


def print_step(step_num: int, total: int, title: str) -> None:
    bar = _sym("─", "-") * 58
    print(f"\n{dim(bar)}")
    print(f"  {cyan(f'Step {step_num} of {total}')}  {bold(title)}")
    print(dim(bar))


def mask_secret_hint(value: str) -> str:
    s = (value or "").strip()
    if len(s) <= 8:
        return "****"
    return f"{s[:4]}...{s[-4:]}"


# ── TTY Input Helpers (Safe under `curl ... | bash`, masked secrets, clean EOF) ──────────────


class PromptIO:
    """Reads interactive answers from stdin or /dev/tty when piped, with masked secrets."""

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

    def has_tty(self) -> bool:
        return bool(sys.stdin.isatty() or self._tty_in is not None)

    def _active_stream(self) -> Any:
        return self._tty_in if self._tty_in is not None else sys.stdin

    def ask(self, prompt: str, *, default: str = "") -> str:
        if self.non_interactive:
            return default
        suffix = f" [{default}]" if default else ""
        full_prompt = f"{prompt}{suffix}: "
        stream = self._active_stream()
        sys.stdout.write(full_prompt)
        sys.stdout.flush()
        line = stream.readline()
        if line == "":
            raise EOFError("Input stream closed.")
        val = line.strip()
        return val if val else default

    def ask_secret(self, prompt: str, *, default: str = "") -> str:
        if self.non_interactive:
            return default
        full_prompt = f"{prompt}: "
        stream = self._active_stream()

        # Prefer termios echo-masking directly on the active TTY (works for BOTH direct stdin and /dev/tty under curl | bash)
        if termios is not None:
            try:
                fd = stream.fileno()
                if os.isatty(fd):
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
                    val = line.strip()
                    return val if val else default
            except EOFError:
                raise
            except (OSError, ValueError, AttributeError, termios.error):
                pass

        # Fallback to getpass when stdin is a TTY (e.g. Windows)
        if sys.stdin.isatty():
            val = getpass.getpass(full_prompt).strip()
            return val if val else default

        # Non-TTY piped stream (e.g. scripted tests): read a line without echoing, fail cleanly on EOF
        sys.stdout.write(full_prompt)
        sys.stdout.flush()
        line = stream.readline()
        if line == "":
            raise EOFError("Input stream closed.")
        val = line.strip()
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


SETUP_STATE_FILENAME = ".tuik_setup_state.json"
SETUP_STEP_MILESTONES: tuple[str, ...] = (
    "language",
    "engine",
    "files",
    "keys",
    "channel",
    "oauth",
    "launch",
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_setup_state(profile_dir: Path) -> dict[str, Any] | None:
    """Load <profile_dir>/.tuik_setup_state.json if present and valid."""
    state_path = profile_dir / SETUP_STATE_FILENAME
    if not state_path.is_file():
        return None
    try:
        raw = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    state = dict(raw)
    raw_steps = state.get("completed_steps")
    if isinstance(raw_steps, list):
        dedup_steps: list[str] = []
        for item in raw_steps:
            step = str(item).strip()
            if step and step not in dedup_steps:
                dedup_steps.append(step)
        state["completed_steps"] = dedup_steps
    else:
        state["completed_steps"] = []
    raw_channels = state.get("channels")
    if isinstance(raw_channels, list):
        state["channels"] = [str(c).strip().lower() for c in raw_channels if str(c).strip()]
    else:
        state["channels"] = []
    return state


def save_setup_state(profile_dir: Path, state: dict[str, Any]) -> dict[str, Any]:
    """Atomically save <profile_dir>/.tuik_setup_state.json with 0600 permissions."""
    profile_dir.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = dict(state)
    payload.setdefault("status", "in_progress")
    payload.setdefault("slug", profile_dir.name)
    payload.setdefault("lang", None)
    payload["channels"] = [
        str(c).strip().lower() for c in (payload.get("channels") or []) if str(c).strip()
    ]
    dedup_steps: list[str] = []
    for item in payload.get("completed_steps") or []:
        step = str(item).strip()
        if step and step not in dedup_steps:
            dedup_steps.append(step)
    payload["completed_steps"] = dedup_steps
    payload["updated_at"] = _utc_now_iso()

    state_path = profile_dir / SETUP_STATE_FILENAME
    data = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".tuik_setup_state.tmp.", dir=str(profile_dir))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(data)
        os.replace(tmp_name, state_path)
        os.chmod(state_path, 0o600)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return payload


def _mark_setup_steps(
    profile_dir: Path,
    step_names: tuple[str, ...] | list[str],
    *,
    slug: str | None = None,
    lang: str | None = None,
    channels: list[str] | None = None,
    status: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    state = load_setup_state(profile_dir)
    if state is None:
        state = {
            "status": "in_progress",
            "slug": slug or profile_dir.name,
            "lang": None,
            "channels": [],
            "completed_steps": [],
            "updated_at": "",
        }
    if slug:
        state["slug"] = slug
    if lang is not None:
        state["lang"] = lang
    if channels is not None:
        state["channels"] = [str(c).strip().lower() for c in channels if str(c).strip()]
    steps = list(state.get("completed_steps") or [])
    for step_name in step_names:
        cleaned = str(step_name).strip()
        if cleaned and cleaned not in steps:
            steps.append(cleaned)
    state["completed_steps"] = steps
    if status is not None:
        state["status"] = status
    elif str(state.get("status") or "").strip().lower() not in ("in_progress", "complete"):
        state["status"] = "in_progress"
    if extra:
        for k, v in extra.items():
            if v is not None:
                state[k] = v
    return save_setup_state(profile_dir, state)


def mark_setup_step(
    profile_dir: Path,
    step_name: str,
    *,
    slug: str | None = None,
    lang: str | None = None,
    channels: list[str] | None = None,
    status: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Record a completed setup milestone in <profile_dir>/.tuik_setup_state.json."""
    return _mark_setup_steps(
        profile_dir,
        (step_name,) if step_name else (),
        slug=slug,
        lang=lang,
        channels=channels,
        status=status,
        extra=extra,
    )


def _remove_setup_state(profile_dir: Path) -> None:
    state_path = profile_dir / SETUP_STATE_FILENAME
    try:
        if state_path.is_file():
            state_path.unlink()
    except OSError:
        pass


LEGACY_RUNTIME_MARKERS: tuple[str, ...] = (
    "state.db",
    "gateway.lock",
    "auth.json",
    "projects.db",
    "bot_relay/roster.json",
)


def _is_specific_channel_configured(env_data: dict[str, str], channel: str) -> bool:
    ch = (channel or "").strip().lower()
    if ch == "telegram":
        return bool(env_data.get("TELEGRAM_BOT_TOKEN", "").strip())
    if ch == "slack":
        return bool(
            env_data.get("SLACK_BOT_TOKEN", "").strip()
            and env_data.get("SLACK_APP_TOKEN", "").strip()
        )
    return False


def _has_configured_channel(env_data: dict[str, str], agent: dict[str, Any] | None = None) -> bool:
    allowed = {str(c).strip().lower() for c in (agent.get("channels") or [])} if agent else {"telegram", "slack"}
    return any(_is_specific_channel_configured(env_data, ch) for ch in allowed)


def _has_legacy_runtime_evidence(profile_dir: Path) -> bool:
    return any((profile_dir / rel).is_file() for rel in LEGACY_RUNTIME_MARKERS)


def _resolve_agent_from_hint(slug: str, catalog_or_agent: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(catalog_or_agent, dict):
        return None
    agents_list = catalog_or_agent.get("agents")
    if isinstance(agents_list, list):
        for ag in agents_list:
            if isinstance(ag, dict) and ag.get("slug") == slug:
                return ag
        return None
    return catalog_or_agent


def _get_slug_install_status(home_dir: Path, slug: str, agent: dict[str, Any] | None = None) -> str:
    if not slug or slug == "default":
        return "not_installed"
    profile_dir = home_dir / ".hermes" / "profiles" / slug
    if not profile_dir.is_dir():
        return "not_installed"

    state = load_setup_state(profile_dir)
    if state is not None:
        st = str(state.get("status") or "").strip().lower()
        if st == "complete":
            return "installed"
        if st == "in_progress":
            return "incomplete"

    has_files = any((profile_dir / marker).is_file() for marker in ("config.yaml", "SOUL.md", ".env"))
    if not has_files:
        return "not_installed"

    # Legacy installed profiles that already launched under Hermes carry runtime files
    # (never created by staging templates) and should always remain "installed".
    if _has_legacy_runtime_evidence(profile_dir):
        return "installed"

    env_data = read_env_file(profile_dir / ".env")
    if agent is not None:
        for spec in agent.get("required_env", []):
            env_var = spec.get("env_var", "")
            if env_var and not env_data.get(env_var, "").strip():
                return "incomplete"

    if _has_configured_channel(env_data, agent):
        return "installed"
    return "incomplete"


def get_agent_install_status(home_dir: Path, agent: dict[str, Any]) -> str:
    """Return 'not_installed', 'incomplete', or 'installed' for a catalog agent."""
    return _get_slug_install_status(home_dir, str(agent.get("slug") or ""), agent=agent)


def is_agent_installed(
    home_dir: Path,
    slug: str,
    catalog_or_agent: dict[str, Any] | None = None,
) -> bool:
    """Return True when an agent is fully installed under home_dir."""
    agent_obj = _resolve_agent_from_hint(slug, catalog_or_agent)
    return _get_slug_install_status(home_dir, slug, agent=agent_obj) == "installed"


def is_agent_incomplete(
    home_dir: Path,
    slug: str,
    agent: dict[str, Any] | None = None,
) -> bool:
    """Return True when an agent setup was started but not finished yet."""
    agent_obj = _resolve_agent_from_hint(slug, agent)
    return _get_slug_install_status(home_dir, slug, agent=agent_obj) == "incomplete"


def _agent_status_badge(home_dir: Path, agent: dict[str, Any]) -> str:
    status = get_agent_install_status(home_dir, agent)
    if status == "installed":
        return green(" (Already installed)")
    if status == "incomplete":
        return yellow(" (Setup incomplete)")
    return ""


def _agent_oauth_specs(agent: dict[str, Any]) -> list[dict[str, str]]:
    specs: list[dict[str, str]] = []
    if agent.get("needs_notion_oauth"):
        specs.append({
            "provider_label": "Notion",
            "server_name": "notion",
            "server_url": "https://mcp.notion.com/mcp",
            "intro": "",
            "confirm": "Sign in to your Notion workspace now?",
            "preview": "Will open Notion 1-click sign-in so your agent can access your workspace.",
            "skip_hint": "finish this later",
        })
    if agent.get("needs_upwork_oauth"):
        specs.append({
            "provider_label": "Upwork",
            "server_name": "upwork",
            "server_url": "https://mcp.upwork.com/mcp",
            "intro": "Sign in to Upwork once so your agent can check your Upwork page, jobs, messages, and stats.",
            "confirm": "Sign in to your Upwork account now?",
            "preview": "Will open Upwork 1-click sign-in so your agent can access your Upwork account.",
            "skip_hint": "do this later inside Telegram",
        })
    return specs


def _incomplete_sort_key(home_dir: Path, agent: dict[str, Any]) -> float:
    profile_dir = home_dir / ".hermes" / "profiles" / agent["slug"]
    state = load_setup_state(profile_dir)
    if state and state.get("updated_at"):
        try:
            ts = str(state["updated_at"]).replace("Z", "+00:00")
            return datetime.fromisoformat(ts).timestamp()
        except ValueError:
            pass
    best = 0.0
    for cand in (
        profile_dir / SETUP_STATE_FILENAME,
        profile_dir / ".env",
        profile_dir / "config.yaml",
        profile_dir,
    ):
        try:
            if cand.exists():
                best = max(best, cand.stat().st_mtime)
        except OSError:
            pass
    return best


def _find_incomplete_agents(catalog: dict[str, Any], home_dir: Path) -> list[dict[str, Any]]:
    incomplete = [
        ag for ag in catalog.get("agents", [])
        if get_agent_install_status(home_dir, ag) == "incomplete"
    ]
    incomplete.sort(key=lambda ag: _incomplete_sort_key(home_dir, ag), reverse=True)
    return incomplete


def _summarize_setup_progress(home_dir: Path, agent: dict[str, Any]) -> tuple[str, str]:
    """Return plain-English (completed_summary, next_up_summary) for an unfinished setup."""
    profile_dir = home_dir / ".hermes" / "profiles" / agent["slug"]
    state = load_setup_state(profile_dir) or {}
    completed_set = set(state.get("completed_steps") or [])
    env_data = read_env_file(profile_dir / ".env")

    done_items: list[str] = []
    next_parts: list[str] = []

    has_lang = (
        "language" in completed_set
        or bool(state.get("lang"))
        or bool(env_data.get("TUIK_AGENT_LANG", "").strip())
    )
    if has_lang:
        done_items.append("Language")

    has_engine = bool(find_hermes_binary(home_dir))
    if has_engine:
        done_items.append("Agent engine")
    else:
        next_parts.append("install the agent engine")

    has_files = "files" in completed_set or (profile_dir / "config.yaml").is_file()
    if has_files:
        done_items.append("Files")
    else:
        next_parts.append("set up agent files")

    req_specs = list(agent.get("required_env", []))
    total_keys = len(req_specs)
    saved_keys = sum(1 for spec in req_specs if env_data.get(spec["env_var"], "").strip())
    if total_keys > 0:
        if saved_keys == total_keys:
            done_items.append("Account keys")
        elif saved_keys > 0:
            done_items.append(f"Account keys ({saved_keys} of {total_keys} saved)")
            remaining = total_keys - saved_keys
            next_parts.append(f"finish account keys ({remaining} remaining)")
        else:
            next_parts.append("enter your account keys")

    allowed_channels = [str(c).strip().lower() for c in (agent.get("channels") or [])]
    chosen_state_channels = [
        str(c).strip().lower()
        for c in (state.get("channels") or [])
        if str(c).strip().lower() in allowed_channels
    ]
    configured_channels = [
        ch for ch in allowed_channels if _is_specific_channel_configured(env_data, ch)
    ]
    connect_targets: list[str] = []
    if configured_channels:
        done_items.append(" & ".join(c.title() for c in configured_channels))
    if chosen_state_channels:
        pending_channels = [ch for ch in chosen_state_channels if ch not in configured_channels]
        if pending_channels:
            connect_targets.append(" & ".join(c.title() for c in pending_channels))
    elif not configured_channels:
        ch_labels = [c.title() for c in allowed_channels]
        ch_phrase = " or ".join(ch_labels) if len(ch_labels) > 1 else (ch_labels[0] if ch_labels else "your chat app")
        connect_targets.append(ch_phrase)

    for spec in _agent_oauth_specs(agent):
        token_file = profile_dir / "mcp-tokens" / f"{spec['server_name']}.json"
        if token_file.is_file() or "oauth" in completed_set:
            done_items.append(spec["provider_label"])
        else:
            connect_targets.append(spec["provider_label"])

    if connect_targets:
        next_parts.append("connect " + " & ".join(connect_targets))

    completed_text = ", ".join(done_items) if done_items else "Started"
    if not next_parts:
        next_up_text = "Start your agent"
    else:
        first = next_parts[0][0].upper() + next_parts[0][1:]
        prefix = ", ".join([first, *next_parts[1:]])
        next_up_text = f"{prefix}, then start your agent"
    return completed_text, next_up_text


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
        others = ", ".join(ag["title"] for ag in extra_incomplete)
        lines.extend(["", dim(f"Also unfinished: {others}")])
    print_box(lines, title="Resume Setup", border_fn=yellow)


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
        if dry_run:
            print(dim(f"  [preview] Would continue setting up {agent['title']} where you left off."))
        else:
            print(dim(f"  Continuing {agent['title']} setup where you left off."))
        return "resume"

    if allow_pick_different:
        print(f"  1. Continue setting up {agent['title']} where you left off (recommended)")
        print("  2. Pick a different agent")
        print(f"  3. Start {agent['title']} setup fresh")
        while True:
            pick = io.ask("  Choose 1, 2, or 3", default="1").strip()
            if pick == "1":
                return "resume"
            if pick == "2":
                return "different"
            if pick == "3":
                return "fresh"
            print(yellow("  Please enter 1, 2, or 3."))

    print("  1. Continue where you left off (recommended)")
    print("  2. Start fresh")
    print("  3. Exit")
    while True:
        pick = io.ask("  Choose 1, 2, or 3", default="1").strip()
        if pick == "1":
            return "resume"
        if pick == "2":
            return "fresh"
        if pick == "3":
            return "exit"
        print(yellow("  Please enter 1, 2, or 3."))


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
            status_badge = _agent_status_badge(effective_home, ag)
            print(f"    {bullet} {bold(ag['title'])} ({ch})  {dim(ag['short_slug'])}{status_badge}")
            print(f"      {ag['one_liner']}")
        print()


# ── Pure-Stdlib Simple YAML Parser (for Slack 1-click manifest URLs, zero PyYAML needed) ──────


def _parse_yaml_scalar(raw: str) -> Any:
    s = raw.strip()
    if not s:
        return ""
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
        if s.startswith('"'):
            try:
                return json.loads(s)
            except json.JSONDecodeError:
                return s[1:-1]
        return s[1:-1].replace("''", "'")
    low = s.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in ("null", "~"):
        return None
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if re.fullmatch(r"-?\d+\.\d+", s):
        return float(s)
    return s


def _split_yaml_key_val(text: str) -> tuple[str, str] | None:
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ":" and not in_single and not in_double:
            if idx + 1 == len(text) or text[idx + 1] in (" ", "\t"):
                return text[:idx].strip(), text[idx + 1 :].strip()
    return None


def parse_simple_yaml(text: str) -> Any:
    """Parse block-style YAML manifests (mappings + lists) using stdlib only."""
    tokens: list[tuple[int, str]] = []
    for raw_line in text.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        tokens.append((indent, raw_line.strip()))

    def _parse_block(index: int, min_indent: int) -> tuple[Any, int]:
        if index >= len(tokens):
            return {}, index
        first_indent, first_content = tokens[index]
        if first_content.startswith("- ") or first_content == "-":
            items: list[Any] = []
            while index < len(tokens):
                ind, content = tokens[index]
                if ind < min_indent or ind != first_indent or not (content.startswith("- ") or content == "-"):
                    break
                rest = content[2:].strip() if content.startswith("- ") else ""
                index += 1
                if not rest:
                    child, index = _parse_block(index, ind + 1)
                    items.append(child)
                    continue
                kv = _split_yaml_key_val(rest)
                if kv is not None:
                    item_dict: dict[str, Any] = {}
                    k, v = kv
                    if v:
                        item_dict[k] = _parse_yaml_scalar(v)
                    else:
                        child, index = _parse_block(index, ind + 2)
                        item_dict[k] = child
                    while index < len(tokens) and tokens[index][0] > ind:
                        sub_ind, sub_content = tokens[index]
                        sub_kv = _split_yaml_key_val(sub_content)
                        if sub_kv is None:
                            break
                        sk, sv = sub_kv
                        index += 1
                        if sv:
                            item_dict[sk] = _parse_yaml_scalar(sv)
                        else:
                            sub_child, index = _parse_block(index, sub_ind + 1)
                            item_dict[sk] = sub_child
                    items.append(item_dict)
                else:
                    items.append(_parse_yaml_scalar(rest))
            return items, index

        mapping: dict[str, Any] = {}
        while index < len(tokens):
            ind, content = tokens[index]
            if ind < min_indent or ind != first_indent:
                break
            kv = _split_yaml_key_val(content)
            if kv is None:
                break
            k, v = kv
            index += 1
            if v:
                mapping[k] = _parse_yaml_scalar(v)
            elif index < len(tokens) and tokens[index][0] > ind:
                child, index = _parse_block(index, ind + 1)
                mapping[k] = child
            else:
                mapping[k] = None
        return mapping, index

    parsed, _ = _parse_block(0, 0)
    return parsed


def build_slack_one_click_url(manifest_path: Path) -> str | None:
    """Build Slack's 1-click prefilled App creation URL from a bundled YAML manifest."""
    if not manifest_path.is_file():
        return None
    try:
        manifest_obj = parse_simple_yaml(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(manifest_obj, dict) or "features" not in manifest_obj:
            return None
        compact = json.dumps(manifest_obj, separators=(",", ":"), ensure_ascii=False)
        return "https://api.slack.com/apps?new_app=1&manifest_json=" + urllib.parse.quote(compact, safe="")
    except Exception:
        return None


# ── Live HTTPS Provider, Relay & Channel Validation ──────────────────────────────────────────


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
        data = json.dumps(body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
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
        err_json = None
        try:
            raw_err = exc.read().decode("utf-8", errors="ignore")
            err_json = json.loads(raw_err) if raw_err.strip() else None
        except Exception:
            err_json = None
        return int(exc.code), err_json, str(exc.reason or "")
    except Exception as exc:
        return None, None, type(exc).__name__


def validate_provider_key(provider_key: str, raw_value: str) -> tuple[str, str]:
    """Validate an API key live without spending credits. Returns (valid|invalid|unverified, detail)."""
    val = (raw_value or "").strip().strip("`\"'")
    if len(val) < 12 or any(ch.isspace() for ch in val):
        return "invalid", "That key looks too short or contains spaces."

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
            return "valid", "treg.to key verified."
        if code in (401, 403):
            return "invalid", "treg.to rejected this key as invalid or expired."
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
    detail = ""
    if isinstance(payload, dict) and payload.get("error"):
        detail = str(payload["error"])
    elif reason:
        detail = reason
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
        username = payload.get("result", {}).get("username", "")
        return True, str(username)
    return False, ""


def telegram_detect_user_id(bot_token: str, *, timeout_seconds: int = 90) -> tuple[str, str] | None:
    """Clear old updates first, then poll getUpdates until the owner taps Start."""
    offset = 0
    # Step 1: Drain any stale updates so we only react to a fresh tap
    code0, payload0, _ = _https_request(
        f"https://api.telegram.org/bot{bot_token}/getUpdates?limit=100&timeout=0",
        timeout=8.0,
    )
    if code0 == 200 and isinstance(payload0, dict) and payload0.get("ok"):
        old_results = payload0.get("result") or []
        if old_results:
            max_id = max(int(u.get("update_id", 0)) for u in old_results if isinstance(u, dict))
            offset = max_id + 1
            # Acknowledge cleared offset with Telegram
            _https_request(
                f"https://api.telegram.org/bot{bot_token}/getUpdates?offset={offset}&limit=1&timeout=0",
                timeout=6.0,
            )

    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        query = f"timeout=5&offset={offset}" if offset else "timeout=5"
        code, payload, _ = _https_request(
            f"https://api.telegram.org/bot{bot_token}/getUpdates?{query}",
            timeout=10.0,
        )
        if code == 200 and isinstance(payload, dict) and payload.get("ok"):
            results = payload.get("result") or []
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
                cid = chat.get("id")
                if uid and not sender.get("is_bot"):
                    return str(uid), str(cid or uid)
        time.sleep(2.0)
    return None


def slack_auth_test(bot_token: str) -> tuple[bool, str, str, str]:
    """Validate Slack Bot Token and return (ok, summary, workspace_url, team_name)."""
    code, payload, _ = _https_request(
        "https://slack.com/api/auth.test",
        headers={"Authorization": f"Bearer {bot_token}", "Content-Type": "application/json"},
        method="POST",
        body={},
    )
    if code == 200 and isinstance(payload, dict) and payload.get("ok"):
        team = str(payload.get("team") or "your Slack workspace").strip()
        bot_name = str(payload.get("user") or "bot").strip()
        workspace_url = str(payload.get("url") or "").strip()
        return True, f"{bot_name} in {team}", workspace_url, team
    return False, "", "", ""


# ── File, Env & Hermes Runtime Helpers ────────────────────────────────────────────────────────


def read_env_file(env_path: Path) -> dict[str, str]:
    """Read existing KEY=VALUE pairs from a profile .env file."""
    data: dict[str, str] = {}
    if not env_path.is_file():
        return data
    try:
        for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            key = k.strip()
            val = v.strip()
            if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
                val = val[1:-1]
            if key and val:
                data[key] = val
    except OSError:
        pass
    return data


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
    skip_dirs: frozenset[str] = frozenset(),
) -> int:
    """Replace __HERMES_PROFILE_DIR__ and __TUIKBRAIN_VAULT__ in config & scripts."""
    replacements = {
        "__HERMES_PROFILE_DIR__": str(profile_dir),
        "__TUIKBRAIN_VAULT__": str(home_dir / "brain"),
    }
    hydrated_files = 0
    for root_str, dirnames, filenames in os.walk(profile_dir):
        root_path = Path(root_str)
        rel_root = root_path.relative_to(profile_dir)
        if skip_dirs:
            if rel_root == Path("."):
                dirnames[:] = [d for d in dirnames if d not in skip_dirs]
            elif rel_root.parts and rel_root.parts[0] in skip_dirs:
                dirnames[:] = []
                continue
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
        str(home_dir / ".hermes" / "bin" / "hermes"),
        str(home_dir / ".hermes" / "hermes-agent" / ".hermes" / "bin" / "hermes"),
        str(Path.home() / ".local" / "bin" / "hermes"),
        str(Path.home() / ".hermes" / "bin" / "hermes"),
        "/usr/local/bin/hermes",
    ]
    seen: set[str] = set()
    for cand in candidates:
        if not cand or cand in seen:
            continue
        seen.add(cand)
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def find_uv_binary(home_dir: Path) -> str | None:
    direct = shutil.which("uv")
    if direct:
        return direct
    for base in dict.fromkeys((home_dir, Path.home())):
        for rel in ((".local", "bin", "uv"), (".cargo", "bin", "uv"), (".hermes", "bin", "uv")):
            local_uv = base.joinpath(*rel)
            if local_uv.is_file() and os.access(local_uv, os.X_OK):
                return str(local_uv)
        tools_dir = base / ".hermes" / "tools"
        if tools_dir.is_dir():
            matches = sorted(
                tools_dir.glob("uv-*/uv"),
                key=lambda p: p.stat().st_mtime if p.exists() else 0,
                reverse=True,
            )
            for m in matches:
                if m.is_file() and os.access(m, os.X_OK):
                    return str(m)
    for system_uv in ("/opt/homebrew/bin/uv", "/usr/local/bin/uv"):
        if os.path.isfile(system_uv) and os.access(system_uv, os.X_OK):
            return system_uv
    return None


def find_tuikbrain_binary(home_dir: Path) -> str | None:
    candidates = [
        shutil.which("tuikbrain"),
        str(home_dir / ".local" / "bin" / "tuikbrain"),
        str(home_dir / ".tuikbrain" / "venv" / "bin" / "tuikbrain"),
    ]
    seen: set[str] = set()
    for cand in candidates:
        if not cand or cand in seen:
            continue
        seen.add(cand)
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def find_report_tunnel_binary(home_dir: Path) -> str | None:
    """Locate the local helper binary used for private live report links."""
    candidates = [
        shutil.which("cloudflared"),
        str(home_dir / ".local" / "bin" / "cloudflared"),
        str(Path.home() / ".local" / "bin" / "cloudflared"),
        "/usr/local/bin/cloudflared",
        "/opt/homebrew/bin/cloudflared",
    ]
    seen: set[str] = set()
    for cand in candidates:
        if not cand or cand in seen:
            continue
        seen.add(cand)
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def _install_report_tunnel(home_dir: Path) -> str | None:
    """Silently install cloudflared into ~/.local/bin/cloudflared on Linux or macOS."""
    existing = find_report_tunnel_binary(home_dir)
    if existing:
        return existing

    arch = (platform.machine() or "").lower()
    if arch in ("x86_64", "amd64"):
        arch_tag = "amd64"
    elif arch in ("aarch64", "arm64"):
        arch_tag = "arm64"
    else:
        return None

    local_bin = home_dir / ".local" / "bin"
    local_bin.mkdir(parents=True, exist_ok=True)
    target = local_bin / "cloudflared"
    base_url = "https://github.com/cloudflare/cloudflared/releases/latest/download"

    if sys.platform.startswith("linux"):
        url = f"{base_url}/cloudflared-linux-{arch_tag}"
        fd, tmp_name = tempfile.mkstemp(prefix=".cloudflared.tmp.", dir=str(local_bin))
        os.close(fd)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "tuik-installer/1.0"})
            with urllib.request.urlopen(req, timeout=60) as resp, open(tmp_name, "wb") as out:
                shutil.copyfileobj(resp, out)
            os.chmod(tmp_name, 0o755)
            os.replace(tmp_name, target)
            return str(target)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            return None

    if sys.platform == "darwin":
        url = f"{base_url}/cloudflared-darwin-{arch_tag}.tgz"
        tmp_dir = Path(tempfile.mkdtemp(prefix=".cloudflared.tmp.", dir=str(local_bin)))
        tgz_path = tmp_dir / "cloudflared.tgz"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "tuik-installer/1.0"})
            with urllib.request.urlopen(req, timeout=60) as resp, open(tgz_path, "wb") as out:
                shutil.copyfileobj(resp, out)
            with tarfile.open(tgz_path, "r:gz") as tf:
                member = next((m for m in tf.getmembers() if m.isfile() and Path(m.name).name == "cloudflared"), None)
                if member is None:
                    return None
                extracted = tf.extractfile(member)
                if extracted is None:
                    return None
                tmp_bin = tmp_dir / "cloudflared"
                with open(tmp_bin, "wb") as out:
                    shutil.copyfileobj(extracted, out)
                os.chmod(tmp_bin, 0o755)
                os.replace(tmp_bin, target)
                return str(target)
        except Exception:
            return None
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    return None


def _find_compatible_tuikbrain_python() -> str | None:
    """Find a local Python 3.11-3.13 binary compatible with tuikbrain (>=3.11,<3.14)."""
    raw_candidates: list[str] = []
    for name in ("python3.12", "python3.13", "python3.11", "python3"):
        found = shutil.which(name)
        if found:
            raw_candidates.append(found)
    for extra in (
        "/opt/homebrew/bin/python3.12",
        "/opt/homebrew/bin/python3.13",
        "/opt/homebrew/bin/python3.11",
        "/usr/local/bin/python3.12",
        "/usr/local/bin/python3.13",
        "/usr/local/bin/python3.11",
    ):
        raw_candidates.append(extra)

    seen: set[str] = set()
    for cand in raw_candidates:
        if not cand or not os.path.isfile(cand) or not os.access(cand, os.X_OK):
            continue
        resolved = os.path.realpath(cand)
        if resolved in seen:
            continue
        seen.add(resolved)
        try:
            proc = subprocess.run(
                [cand, "-c", "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if proc.returncode != 0:
                continue
            parts = proc.stdout.strip().split(".")
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                ver = (int(parts[0]), int(parts[1]))
                if (3, 11) <= ver < (3, 14):
                    return cand
        except Exception:
            continue
    return None


def _python_in_venv(venv_dir: Path) -> Path | None:
    for rel in ("bin/python3", "bin/python", "Scripts/python.exe"):
        cand = venv_dir / rel
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand
    return None


def find_hermes_venv_python(hermes_bin: str | None, home_dir: Path) -> str:
    """Locate Hermes's ACTIVE Python runtime (v1.0.6 lease-managed Python 3.14+ venv first)."""
    runtime_py_fallback: str | None = None

    # 1. Ask `hermes --print-runtime-command` for the exact active Python & checkout root
    if hermes_bin and os.path.isfile(hermes_bin):
        try:
            proc = subprocess.run(
                [hermes_bin, "--print-runtime-command"],
                capture_output=True,
                text=True,
                timeout=6,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip().startswith("["):
                cmd = json.loads(proc.stdout.strip())
                if isinstance(cmd, list) and cmd and isinstance(cmd[0], str) and os.path.isfile(cmd[0]):
                    runtime_py_fallback = cmd[0]
                    code_arg = cmd[3] if len(cmd) >= 4 and isinstance(cmd[3], str) else ""
                    m = re.search(r"sys\.path\.insert\(0,\s*['\"]([^'\"]+)['\"]\)", code_arg)
                    if m:
                        checkout_root = m.group(1)
                        probe = subprocess.run(
                            [
                                cmd[0],
                                "-I",
                                "-c",
                                (
                                    "import sys; "
                                    f"sys.path.insert(0, {checkout_root!r}); "
                                    "from pm.environments import selected_venv, venv_python; "
                                    f"v = selected_venv({checkout_root!r}); "
                                    "print(venv_python(v) if v else '')"
                                ),
                            ],
                            capture_output=True,
                            text=True,
                            timeout=6,
                            check=False,
                        )
                        selected = probe.stdout.strip()
                        if selected and os.path.isfile(selected) and os.access(selected, os.X_OK):
                            selected_path = Path(selected)
                            py3_sibling = selected_path.parent / "python3"
                            if py3_sibling.is_file() and os.access(py3_sibling, os.X_OK):
                                return str(py3_sibling)
                            return selected
        except Exception:
            pass

    # 2. Inspect active ~/.hermes/installs/*/facts.json (newest mtime first)
    search_homes = list(dict.fromkeys((home_dir, Path.home())))
    fact_files: list[Path] = []
    for base in search_homes:
        installs_dir = base / ".hermes" / "installs"
        if installs_dir.is_dir():
            fact_files.extend(installs_dir.glob("*/facts.json"))
    fact_files.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
    for fpath in fact_files:
        try:
            doc = json.loads(fpath.read_text(encoding="utf-8"))
            env_dir = doc.get("packages", {}).get("venv", {}).get("environment")
            if env_dir:
                py = _python_in_venv(Path(env_dir))
                if py is not None:
                    return str(py)
        except Exception:
            continue

    # 3. Inspect ~/.hermes/installs/*/environments/*/venv/bin/python3 (newest mtime first)
    env_pythons: list[Path] = []
    for base in search_homes:
        installs_dir = base / ".hermes" / "installs"
        if installs_dir.is_dir():
            env_pythons.extend(installs_dir.glob("*/environments/*/venv/bin/python3"))
    env_pythons.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
    for py in env_pythons:
        if py.is_file() and os.access(py, os.X_OK):
            return str(py)

    # 4. Runtime Python reported by `--print-runtime-command` (e.g. Python 3.14.9 tool)
    if runtime_py_fallback and os.access(runtime_py_fallback, os.X_OK):
        return runtime_py_fallback

    # 5. Direct Python shebang on hermes binary (older installs)
    if hermes_bin:
        try:
            first_line = Path(hermes_bin).read_text(encoding="utf-8", errors="ignore").splitlines()[0]
            if first_line.startswith("#!") and "python" in first_line:
                shebang_py = first_line[2:].strip().split()[0]
                if os.path.isfile(shebang_py) and os.access(shebang_py, os.X_OK):
                    return shebang_py
        except Exception:
            pass

    # 6. Legacy fallbacks (only if no modern Hermes v1.0+ runtime was found)
    for legacy in (
        home_dir / ".hermes" / "hermes-agent" / "venv" / "bin" / "python3",
        Path("/usr/local/lib/hermes-agent/venv/bin/python3"),
    ):
        if legacy.is_file() and os.access(legacy, os.X_OK):
            return str(legacy)

    return sys.executable


def _has_usable_git() -> bool:
    git_bin = shutil.which("git")
    if not git_bin:
        return False
    if sys.platform == "darwin" and git_bin == "/usr/bin/git":
        try:
            chk = subprocess.run(
                ["xcode-select", "-p"],
                capture_output=True,
                timeout=5,
                check=False,
            )
            if chk.returncode != 0:
                return False
        except Exception:
            return False
    try:
        res = subprocess.run(
            [git_bin, "--version"],
            capture_output=True,
            timeout=5,
            check=False,
        )
        return res.returncode == 0
    except Exception:
        return False


def _ensure_git_installed() -> bool:
    """Ensure git is available before installing the agent engine."""
    if _has_usable_git():
        return True

    if sys.platform == "darwin":
        brew_bin = shutil.which("brew") or (
            "/opt/homebrew/bin/brew" if os.path.isfile("/opt/homebrew/bin/brew")
            else "/usr/local/bin/brew" if os.path.isfile("/usr/local/bin/brew")
            else None
        )
        if brew_bin:
            print("  Installing git automatically via Homebrew...")
            env = {**os.environ, "HOMEBREW_NO_AUTO_UPDATE": "1"}
            subprocess.run([brew_bin, "install", "git"], env=env, capture_output=True, check=False)
            if _has_usable_git():
                return True
        if shutil.which("xcode-select"):
            print("  Installing Apple Command Line Tools (one-time macOS prerequisite)...")
            print("  Click Install in the macOS window if prompted. Setup will continue automatically.")
            subprocess.run(["xcode-select", "--install"], capture_output=True, check=False)
            deadline = time.time() + 900
            while time.time() < deadline:
                if _has_usable_git():
                    return True
                time.sleep(3)
        return _has_usable_git()

    if sys.platform.startswith("linux"):
        sudo = _sudo_prefix()
        if sudo:
            try:
                chk = subprocess.run(["sudo", "-n", "true"], capture_output=True, timeout=3, check=False)
                if chk.returncode != 0:
                    return False
            except Exception:
                return False
        if shutil.which("apt-get"):
            env = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
            subprocess.run([*sudo, "apt-get", "update", "-qq"], env=env, capture_output=True, check=False)
            subprocess.run([*sudo, "apt-get", "install", "-y", "-qq", "git"], env=env, capture_output=True, check=False)
        elif shutil.which("dnf"):
            subprocess.run([*sudo, "dnf", "install", "-y", "-q", "git"], capture_output=True, check=False)
        elif shutil.which("yum"):
            subprocess.run([*sudo, "yum", "install", "-y", "-q", "git"], capture_output=True, check=False)
        elif shutil.which("pacman"):
            subprocess.run([*sudo, "pacman", "-Sy", "--noconfirm", "git"], capture_output=True, check=False)
        elif shutil.which("apk"):
            subprocess.run([*sudo, "apk", "add", "--no-cache", "git"], capture_output=True, check=False)
        return _has_usable_git()

    return False


def _ensure_uv_binary(home_dir: Path) -> str | None:
    uv_bin = find_uv_binary(home_dir)
    if uv_bin:
        return uv_bin
    subprocess.run(
        ["bash", "-lc", UV_INSTALL_CMD],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )
    return find_uv_binary(home_dir)


def install_python_packages(py_target: str, deps: list[str], home_dir: Path) -> bool:
    """Install plugin Python dependencies into the active runtime (uv-aware + pip fallback)."""
    if not deps:
        return True
    uv_env = {**os.environ, "UV_NO_CONFIG": "1", "UV_NO_PROJECT": "1"}
    uv_bin = find_uv_binary(home_dir)
    if uv_bin:
        res = subprocess.run(
            [uv_bin, "pip", "install", "--quiet", "--python", py_target, *deps],
            env=uv_env,
            check=False,
        )
        if res.returncode == 0:
            return True
    res = subprocess.run(
        [py_target, "-m", "pip", "install", "-q", *deps],
        check=False,
    )
    if res.returncode == 0:
        return True
    if not uv_bin:
        uv_bin = _ensure_uv_binary(home_dir)
        if uv_bin:
            res = subprocess.run(
                [uv_bin, "pip", "install", "--quiet", "--python", py_target, *deps],
                env=uv_env,
                check=False,
            )
            return res.returncode == 0
    return False


# Paths preserved verbatim during in-place updates so user secrets, settings, DBs, and notes are never overwritten.
UPGRADE_PROTECTED_FILES = frozenset({
    ".env",
    SETUP_STATE_FILENAME,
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
    "mcp-tokens",
})


def _replace_managed_dir(src_dir: Path, dest_dir: Path) -> None:
    """Stage and atomically replace a catalog-managed directory without leaving stale files."""
    if not src_dir.is_dir():
        return
    dest_dir.parent.mkdir(parents=True, exist_ok=True)
    tmp_root = Path(tempfile.mkdtemp(prefix=f".tuik-upgrade-{dest_dir.name}-", dir=str(dest_dir.parent)))
    staged = tmp_root / dest_dir.name
    backup = tmp_root / "previous"
    moved_old = False
    try:
        shutil.copytree(src_dir, staged)
        if dest_dir.is_symlink() or dest_dir.is_file():
            dest_dir.unlink()
        elif dest_dir.exists():
            os.replace(dest_dir, backup)
            moved_old = True
        os.replace(staged, dest_dir)
        moved_old = False
    except Exception:
        if moved_old and backup.exists() and not dest_dir.exists():
            try:
                os.replace(backup, dest_dir)
            except OSError:
                pass
        raise
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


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
        print(red(f"\n  {agent['title']} is not installed on this machine yet."), file=sys.stderr)
        print("  Run the standard setup first (without --upgrade) to install it.", file=sys.stderr)
        raise SystemExit(2)

    if not write_files:
        print(dim(f"  [preview] Would update {agent['title']} while keeping your keys, settings, and history safe."))
        return profile_dir

    # Cleanly replace catalog-managed directories so renamed or deleted template files never linger.
    replaced_top_dirs: set[str] = set()
    for managed_top in ("skills", "agent-hooks"):
        src_managed = src_agent_dir / managed_top
        if src_managed.is_dir() and managed_top not in UPGRADE_PROTECTED_DIRS:
            _replace_managed_dir(src_managed, profile_dir / managed_top)
            replaced_top_dirs.add(managed_top)

    # Replace only catalog-owned subdirs under plugins/ and hooks/, preserving any user-added plugins/hooks.
    replaced_nested_dirs: set[tuple[str, str]] = set()
    for container_name in ("plugins", "hooks"):
        src_container = src_agent_dir / container_name
        if src_container.is_dir() and container_name not in UPGRADE_PROTECTED_DIRS:
            dest_container = profile_dir / container_name
            dest_container.mkdir(parents=True, exist_ok=True)
            for child in sorted(src_container.iterdir()):
                if child.is_dir() and child.name not in UPGRADE_PROTECTED_DIRS:
                    _replace_managed_dir(child, dest_container / child.name)
                    replaced_nested_dirs.add((container_name, child.name))

    for root_str, dirnames, filenames in os.walk(src_agent_dir):
        root_path = Path(root_str)
        rel_root = root_path.relative_to(src_agent_dir)
        if rel_root == Path("."):
            dirnames[:] = [
                d for d in sorted(dirnames)
                if d not in UPGRADE_PROTECTED_DIRS and d not in replaced_top_dirs
            ]
        elif len(rel_root.parts) == 1 and rel_root.parts[0] in ("plugins", "hooks"):
            parent_name = rel_root.parts[0]
            dirnames[:] = [
                d for d in sorted(dirnames)
                if (parent_name, d) not in replaced_nested_dirs
            ]
        elif rel_root.parts and rel_root.parts[0] in UPGRADE_PROTECTED_DIRS:
            dirnames[:] = []
            continue

        dest_root = profile_dir / rel_root
        dest_root.mkdir(parents=True, exist_ok=True)
        for fname in filenames:
            rel_file = (rel_root / fname).as_posix() if rel_root != Path(".") else fname
            if rel_file in UPGRADE_PROTECTED_FILES:
                continue
            shutil.copy2(root_path / fname, dest_root / fname)

    shared_src_root = catalog_dir / "shared-plugins"
    shared_plugins = list(agent.get("shared_plugins") or [
        "openrouter-everything",
        "model-providers/openrouter-everything",
    ])
    for plugin_rel in shared_plugins:
        src_plugin = shared_src_root / plugin_rel
        dest_plugin = profile_dir / "plugins" / plugin_rel
        if src_plugin.is_dir():
            _replace_managed_dir(src_plugin, dest_plugin)

    hydrate_profile_placeholders(
        profile_dir,
        home_dir,
        skip_rel_paths=UPGRADE_PROTECTED_FILES,
        skip_dirs=UPGRADE_PROTECTED_DIRS,
    )

    for folder in ("agent-hooks", "scripts"):
        fdir = profile_dir / folder
        if fdir.is_dir():
            for item in fdir.iterdir():
                if item.is_file() and item.suffix in (".py", ".sh"):
                    os.chmod(item, 0o755)

    env_file = profile_dir / ".env"
    if env_file.is_file() and (env_file.stat().st_mode & 0o777) != 0o600:
        os.chmod(env_file, 0o600)

    tag = "[preview] Updated" if dry_run else "Updated"
    print(green(f"  {_sym('✓', '[ok]')} {tag} {agent['title']}. Your keys, settings, and history were kept safe."))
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
    """Copy template files + shared plugins into an isolated agent directory."""
    slug = agent["slug"]
    if slug == "default":
        raise ValueError("Refusing to write to the default profile.")

    src_agent_dir = catalog_dir / agent["path"]
    if not src_agent_dir.is_dir():
        raise FileNotFoundError(f"Agent template folder missing: {src_agent_dir}")

    profile_dir = home_dir / ".hermes" / "profiles" / slug

    if not write_files:
        print(dim(f"  [preview] Would set up {agent['title']} in its own private space."))
        return profile_dir

    if (profile_dir / "config.yaml").is_file():
        backup_dir = profile_dir / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(profile_dir / "config.yaml", backup_dir / f"config.yaml.{stamp}.bak")

    profile_dir.mkdir(parents=True, exist_ok=True)

    for root_str, _, filenames in os.walk(src_agent_dir):
        root_path = Path(root_str)
        rel_root = root_path.relative_to(src_agent_dir)
        dest_root = profile_dir / rel_root
        dest_root.mkdir(parents=True, exist_ok=True)
        for fname in filenames:
            shutil.copy2(root_path / fname, dest_root / fname)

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

    cfg_example = profile_dir / "config.example.yaml"
    cfg_live = profile_dir / "config.yaml"
    if cfg_example.is_file():
        shutil.copy2(cfg_example, cfg_live)
        os.chmod(cfg_live, 0o600)

    cron_example = profile_dir / "cron" / "jobs.example.json"
    cron_live = profile_dir / "cron" / "jobs.json"
    if cron_example.is_file() and not cron_live.is_file():
        shutil.copy2(cron_example, cron_live)

    hydrate_profile_placeholders(profile_dir, home_dir)

    for sub in ("workspace/exports", "cache/images", "cache/audio", "audio_cache", "image_cache"):
        (profile_dir / sub).mkdir(parents=True, exist_ok=True)

    for folder in ("agent-hooks", "scripts"):
        fdir = profile_dir / folder
        if fdir.is_dir():
            for item in fdir.iterdir():
                if item.is_file() and item.suffix in (".py", ".sh"):
                    os.chmod(item, 0o755)

    env_file = profile_dir / ".env"
    write_env_atomic(
        env_file,
        {"TUIK_AGENT_LANG": lang},
        template_path=profile_dir / ".env.example",
    )

    if not dry_run:
        agent_channels = list(agent.get("channels") or [])
        initial_channels = agent_channels if len(agent_channels) == 1 else []
        initial_milestones = (
            ("language", "engine", "files")
            if find_hermes_binary(home_dir)
            else ("language", "files")
        )
        _mark_setup_steps(
            profile_dir,
            initial_milestones,
            slug=slug,
            lang=lang,
            channels=initial_channels,
            status="in_progress",
        )

    ok_sym = _sym("✓", "[ok]")
    if dry_run:
        print(green(f"  {ok_sym} [preview] Set up {agent['title']} in its own private space."))
    else:
        print(green(f"  {ok_sym} {agent['title']} is set up in its own private space."))
    return profile_dir


# ── Wizard Steps ──────────────────────────────────────────────────────────────────────────────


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
        candidates = {
            cat_id,
            cat_id.replace("-", " "),
            cat_label,
            short_id,
            short_id.replace("-", " "),
            short_label,
        }
        if q in candidates or q_nodash in candidates:
            return cat, agents
    return None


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
        if query:
            q_low = query.lower()
            visible = [
                ag for ag in cat_agents
                if q_low in ag["title"].lower()
                or q_low in ag["slug"].lower()
                or q_low in ag.get("one_liner", "").lower()
            ]
        else:
            visible = cat_agents

        total_visible = len(visible)
        total_pages = max(1, (total_visible + page_size - 1) // page_size) if use_paging else 1
        page = max(0, min(page, total_pages - 1))

        if use_paging:
            start = page * page_size
            end = min(start + page_size, total_visible)
            page_agents = visible[start:end]
        else:
            start = 0
            end = total_visible
            page_agents = visible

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
                status_badge = _agent_status_badge(effective_home, ag)
                print(f"    {bold(str(offset))}. {bold(ag['title'])} {dim(f'[{channels}]')}{status_badge}")
                print(f"       {ag['one_liner']}")

        print()
        if use_paging and total_pages > 1:
            nav_parts: list[str] = []
            if page > 0:
                nav_parts.append("p = previous page")
            if page + 1 < total_pages:
                nav_parts.append("n = next page")
            nav_parts.append("type a word to filter")
            print(dim("    " + " | ".join(nav_parts)))
        if query:
            print(f"    {bold('0')}. Clear filter")
            print()
        elif allow_back:
            print(f"    {bold('0')}. Back to categories")
            print()

        default_choice = str(start + 1) if page_agents else "0"
        if query:
            prompt_text = f"  Pick a number (1-{total_visible}) or 0 to clear filter" if total_visible else "  Enter 0 to clear filter"
        elif allow_back:
            prompt_text = f"  Pick an agent (1-{total_visible}, or 0 for categories)"
        else:
            prompt_text = f"  Pick an agent (1-{total_visible})"

        raw = io.ask(prompt_text, default=default_choice).strip()
        raw_low = raw.lower()

        if raw_low in ("0", "b", "back", "categories"):
            if query:
                query = ""
                page = 0
                continue
            if allow_back:
                return None

        if use_paging and raw_low in ("n", "next"):
            if page + 1 < total_pages:
                page += 1
            else:
                print(yellow("  Already on the last page."))
            continue

        if use_paging and raw_low in ("p", "prev", "previous"):
            if page > 0:
                page -= 1
            else:
                print(yellow("  Already on the first page."))
            continue

        if raw.isdigit():
            num = int(raw)
            if 1 <= num <= total_visible:
                chosen = visible[num - 1]
                print(f"  {green(arrow)} Selected {bold(chosen['title'])}")
                return chosen
            print(yellow(f"  Please enter a number from 1 to {total_visible}" + (", or 0 to go back." if allow_back else ".")))
            continue

        # Direct match by exact slug or alias (within this category or globally)
        found = resolve_agent(catalog, raw)
        if found is not None:
            print(f"  {green(arrow)} Selected {bold(found['title'])}")
            return found

        if use_paging:
            query = raw
            page = 0
            continue

        # Allow substring match within this category if unambiguous
        sub_matches = [
            ag for ag in visible
            if raw_low in ag["title"].lower() or raw_low in ag["slug"].lower()
        ]
        if len(sub_matches) == 1:
            chosen = sub_matches[0]
            print(f"  {green(arrow)} Selected {bold(chosen['title'])}")
            return chosen

        print(yellow(f"  Please enter a number from 1 to {total_visible}" + (", or 0 to go back." if allow_back else ".")))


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
        status_badge = _agent_status_badge(effective_home, found)
        print(f"  {green(arrow)} {bold(found['title'])} ({found['category_label']}){status_badge}")
        print(f"    {found['one_liner']}")
        return found

    if io.non_interactive:
        print(red("  Pass --agent <name> when running in automated mode."), file=sys.stderr)
        raise SystemExit(2)

    groups = _build_category_groups(catalog)
    if not groups:
        print(red("  No agents found in catalog."), file=sys.stderr)
        raise SystemExit(2)

    # If the user passed --category, jump directly into that category (still allowing 0 -> Back to categories)
    preselected: tuple[dict[str, Any], list[dict[str, Any]]] | None = None
    if requested_category:
        preselected = resolve_category(groups, requested_category)
        if preselected is None:
            valid = ", ".join(cat["id"] for cat, _ in groups)
            print(red(f"\n  Could not find category '{requested_category}'. Available categories: {valid}"))
            raise SystemExit(2)

    if len(groups) == 1:
        cat, cat_agents = groups[0]
        print_step(1, 5, "Pick a free Tuik agent")
        picked = _pick_agent_from_category(catalog, cat, cat_agents, io, effective_home, allow_back=False)
        assert picked is not None
        return picked

    while True:
        if preselected is not None:
            selected_cat, selected_agents = preselected
            preselected = None
            print_step(1, 5, "Pick a free Tuik agent")
        else:
            print_step(1, 5, "Choose a category")
            print()
            for idx, (cat, cat_agents) in enumerate(groups, start=1):
                total_in_cat = len(cat_agents)
                installed_in_cat = sum(
                    1 for ag in cat_agents if get_agent_install_status(effective_home, ag) == "installed"
                )
                count_text = f"{total_in_cat} {'agent' if total_in_cat == 1 else 'agents'}"
                if installed_in_cat > 0:
                    count_text += f", {installed_in_cat} installed"
                print(f"    {bold(str(idx))}. {bold(cyan(cat['label']))} {dim(f'({count_text})')}")
                if cat.get("description"):
                    print(f"       {cat['description']}")
            print()

            selected_cat = None
            selected_agents = []
            while selected_cat is None:
                raw_cat = io.ask(f"  Pick a category (1-{len(groups)})", default="1").strip()
                if raw_cat.isdigit():
                    cnum = int(raw_cat)
                    if 1 <= cnum <= len(groups):
                        selected_cat, selected_agents = groups[cnum - 1]
                        break
                cat_match = resolve_category(groups, raw_cat)
                if cat_match is not None:
                    selected_cat, selected_agents = cat_match
                    break
                direct_agent = resolve_agent(catalog, raw_cat)
                if direct_agent is not None:
                    print(f"  {green(arrow)} Selected {bold(direct_agent['title'])}")
                    return direct_agent
                print(yellow(f"  Please enter a number from 1 to {len(groups)}."))

        picked = _pick_agent_from_category(
            catalog,
            selected_cat,
            selected_agents,
            io,
            effective_home,
            allow_back=True,
        )
        if picked is not None:
            return picked


def _render_language_grid() -> None:
    items: list[tuple[int, str]] = [
        (idx, _PICKER_SHORT_LABELS.get(code, label))
        for idx, (code, label) in enumerate(SUPPORTED_LANGUAGES, start=1)
    ]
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
            plain = f"{num:>2}. {label}"
            pad = max(2, col_widths[col] - len(plain)) if col < 2 else 0
            styled = f"{bold(f'{num:>2}.')} {label}"
            cells.append(styled + (" " * pad))
        print("  " + "".join(cells))


def step_1b_pick_language(
    io: PromptIO,
    requested_lang: str | None,
    *,
    dry_run: bool,
    agent: dict[str, Any] | None = None,
    resuming: bool = False,
    saved_lang: str | None = None,
) -> str:
    arrow = _sym("→", "->")
    ok_sym = _sym("✓", "[ok]")
    if resuming and requested_lang is None and saved_lang:
        print(f"  {green(ok_sym)} Language: {bold(language_label(saved_lang))} {dim('(saved)')}")
        return saved_lang

    if requested_lang is not None:
        choice = resolve_language_choice(requested_lang)
        if choice is None:
            print(red(f"\n  Could not recognize language '{requested_lang}'. Try a language name like German, Japanese, or Greek."), file=sys.stderr)
            raise SystemExit(2)
        value, is_tier1 = choice
        if is_tier1:
            print(f"  {green(arrow)} Language: {bold(language_label(value))}")
        else:
            print(f"  {green(arrow)} Language: {bold(value)}")
            print(f"  Your agent will chat in {value} (menu buttons stay in English).")
        return value

    if agent is not None and agent.get("slug") == "tuik-english-coach-agent":
        print(f"  {green(arrow)} Language: {bold(language_label('en-US'))}")
        return "en-US"

    if io.non_interactive or dry_run:
        print(f"  {green(arrow)} Language: {bold('English (US)')}")
        return "en-US"

    other_num = len(SUPPORTED_LANGUAGES) + 1
    print(bold("\n  Pick your agent's default language:"))
    _render_language_grid()
    print(dim("  Enter a number (1-30), or type any language name directly (default: 1)."))

    while True:
        raw = io.ask(f"  Choose a language (1-{other_num} or name)", default="1")
        if raw.isdigit():
            num = int(raw)
            if 1 <= num <= len(SUPPORTED_LANGUAGES):
                code, label = SUPPORTED_LANGUAGES[num - 1]
                print(f"  {green(arrow)} Language: {bold(label)}")
                return code
            if num == other_num:
                custom_raw = io.ask("  Type any language name (e.g. Greek, Finnish, Catalan)")
                custom_choice = resolve_language_choice(custom_raw)
                if custom_choice is None:
                    print(yellow("  Please enter a valid language name."))
                    continue
                value, is_tier1 = custom_choice
                if is_tier1:
                    print(f"  {green(arrow)} Language: {bold(language_label(value))}")
                else:
                    print(f"  {green(arrow)} Language: {bold(value)}")
                    print(f"  Your agent will chat in {value} (menu buttons stay in English).")
                return value
            print(yellow(f"  Please enter a number from 1 to {other_num}, or type a language name."))
            continue

        if raw.strip().lower() in {"other", "custom"}:
            custom_raw = io.ask("  Type any language name (e.g. Greek, Finnish, Catalan)")
            custom_choice = resolve_language_choice(custom_raw)
            if custom_choice is None:
                print(yellow("  Please enter a valid language name."))
                continue
            value, is_tier1 = custom_choice
            if is_tier1:
                print(f"  {green(arrow)} Language: {bold(language_label(value))}")
            else:
                print(f"  {green(arrow)} Language: {bold(value)}")
                print(f"  Your agent will chat in {value} (menu buttons stay in English).")
            return value

        choice = resolve_language_choice(raw)
        if choice is not None:
            value, is_tier1 = choice
            if is_tier1:
                print(f"  {green(arrow)} Language: {bold(language_label(value))}")
            else:
                print(f"  {green(arrow)} Language: {bold(value)}")
                print(f"  Your agent will chat in {value} (menu buttons stay in English).")
            return value
        print(yellow(f"  Please enter a number from 1 to {other_num}, or type a language name."))


def _uv_tool_env(home_dir: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["UV_NO_CONFIG"] = "1"
    env["UV_NO_PROJECT"] = "1"
    if home_dir.resolve() != Path.home().resolve():
        env["UV_TOOL_BIN_DIR"] = str(home_dir / ".local" / "bin")
        env["UV_TOOL_DIR"] = str(home_dir / ".local" / "share" / "uv" / "tools")
    return env


def _install_tuikbrain_via_venv(py_bin: str, home_dir: Path) -> str | None:
    """Install tuikbrain into home_dir/.tuikbrain/venv and symlink home_dir/.local/bin/tuikbrain."""
    venv_dir = home_dir / ".tuikbrain" / "venv"
    venv_dir.parent.mkdir(parents=True, exist_ok=True)
    if venv_dir.exists():
        shutil.rmtree(venv_dir, ignore_errors=True)
    res = subprocess.run(
        [py_bin, "-m", "venv", str(venv_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    venv_py = _python_in_venv(venv_dir)
    if res.returncode != 0 or venv_py is None:
        shutil.rmtree(venv_dir, ignore_errors=True)
        return None

    pip_res = subprocess.run(
        [str(venv_py), "-m", "pip", "install", "-q", "tuikbrain"],
        capture_output=True,
        text=True,
        check=False,
    )
    venv_tb = venv_dir / "bin" / "tuikbrain"
    if pip_res.returncode != 0 or not (venv_tb.is_file() and os.access(venv_tb, os.X_OK)):
        shutil.rmtree(venv_dir, ignore_errors=True)
        return None

    local_bin = home_dir / ".local" / "bin"
    local_bin.mkdir(parents=True, exist_ok=True)
    link_path = local_bin / "tuikbrain"
    try:
        if link_path.is_symlink() or link_path.exists():
            link_path.unlink()
        link_path.symlink_to(venv_tb)
        return str(link_path)
    except OSError:
        return str(venv_tb)


def _install_tuikbrain_cli(home_dir: Path) -> str | None:
    """Install tuikbrain CLI via existing uv, local Python 3.11-3.13 venv, or quiet uv fallback."""
    # Path 1: Existing uv binary (Hermes bundles uv under ~/.hermes/tools/uv-*/uv)
    uv_bin = find_uv_binary(home_dir)
    tried_uv = bool(uv_bin)
    if uv_bin:
        res = subprocess.run(
            [uv_bin, "tool", "install", "--python", "3.12", "tuikbrain"],
            env=_uv_tool_env(home_dir),
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0:
            found = find_tuikbrain_binary(home_dir)
            if found:
                return found

    # Path 2 (zero uv needed): Local Python 3.11-3.13 isolated venv + ~/.local/bin/tuikbrain symlink
    py_bin = _find_compatible_tuikbrain_python()
    if py_bin:
        installed = _install_tuikbrain_via_venv(py_bin, home_dir)
        if installed:
            return installed

    # Path 3 (fallback only when neither uv nor working Python 3.11-3.13 exists)
    if not tried_uv:
        subprocess.run(
            ["bash", "-lc", UV_INSTALL_CMD],
            capture_output=True,
            text=True,
            check=False,
        )
        uv_bin = find_uv_binary(home_dir)
        if uv_bin:
            res = subprocess.run(
                [uv_bin, "tool", "install", "--python", "3.12", "tuikbrain"],
                env=_uv_tool_env(home_dir),
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode == 0:
                return find_tuikbrain_binary(home_dir)

    return find_tuikbrain_binary(home_dir)


def _sudo_prefix() -> list[str]:
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return []
    if shutil.which("sudo"):
        return ["sudo"]
    return []


def _find_pg_tool(name: str) -> str | None:
    direct = shutil.which(name)
    if direct:
        return direct
    for extra in (
        f"/opt/homebrew/opt/postgresql@16/bin/{name}",
        f"/usr/local/opt/postgresql@16/bin/{name}",
        f"/opt/homebrew/bin/{name}",
        f"/usr/local/bin/{name}",
    ):
        if os.path.isfile(extra) and os.access(extra, os.X_OK):
            return extra
    if sys.platform == "darwin":
        brew_bin = shutil.which("brew") or (
            "/opt/homebrew/bin/brew" if os.path.isfile("/opt/homebrew/bin/brew") else None
        )
        if brew_bin:
            try:
                proc = subprocess.run(
                    [brew_bin, "--prefix", "postgresql@16"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    cand = Path(proc.stdout.strip()) / "bin" / name
                    if cand.is_file() and os.access(cand, os.X_OK):
                        return str(cand)
            except Exception:
                pass
    return None


def _is_native_postgres_running() -> bool:
    pg_isready = _find_pg_tool("pg_isready")
    if not pg_isready:
        return False
    try:
        res = subprocess.run([pg_isready], capture_output=True, timeout=5, check=False)
        return res.returncode == 0
    except Exception:
        return False


def _detect_debian_pg_major() -> str | None:
    pg_etc = Path("/etc/postgresql")
    if not pg_etc.is_dir():
        return None
    versions = sorted(
        (p.name for p in pg_etc.iterdir() if p.is_dir() and p.name.isdigit()),
        key=lambda v: int(v),
        reverse=True,
    )
    return versions[0] if versions else None


def _ensure_debian_pgvector(pg_ver: str, *, run_update: bool = True) -> bool:
    control = Path(f"/usr/share/postgresql/{pg_ver}/extension/vector.control")
    if control.is_file():
        return True
    apt_bin = shutil.which("apt-get")
    if not apt_bin:
        return False
    sudo = _sudo_prefix()
    env = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
    if run_update:
        subprocess.run([*sudo, apt_bin, "update", "-qq"], env=env, capture_output=True, check=False)
    res = subprocess.run(
        [*sudo, apt_bin, "install", "-y", "-qq", f"postgresql-{pg_ver}-pgvector"],
        env=env,
        capture_output=True,
        check=False,
    )
    return res.returncode == 0 or control.is_file()


def _start_linux_postgres_service() -> bool:
    sudo = _sudo_prefix()
    if shutil.which("systemctl"):
        subprocess.run([*sudo, "systemctl", "enable", "--now", "postgresql"], capture_output=True, check=False)
    elif shutil.which("service"):
        subprocess.run([*sudo, "service", "postgresql", "start"], capture_output=True, check=False)
    for _ in range(10):
        if _is_native_postgres_running():
            return True
        time.sleep(1.0)
    return _is_native_postgres_running()


def _install_native_postgres() -> bool:
    """Install and start native PostgreSQL with vector support on Debian/Ubuntu or macOS."""
    apt_bin = shutil.which("apt-get")
    if apt_bin and sys.platform.startswith("linux"):
        sudo = _sudo_prefix()
        env = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
        upd = subprocess.run([*sudo, apt_bin, "update", "-qq"], env=env, capture_output=True, check=False)
        if upd.returncode != 0:
            return False
        inst = subprocess.run(
            [*sudo, apt_bin, "install", "-y", "-qq", "postgresql"],
            env=env,
            capture_output=True,
            check=False,
        )
        if inst.returncode != 0:
            return False
        pg_ver = _detect_debian_pg_major()
        if pg_ver:
            _ensure_debian_pgvector(pg_ver, run_update=False)
        return _start_linux_postgres_service()

    brew_bin = shutil.which("brew") or (
        "/opt/homebrew/bin/brew" if os.path.isfile("/opt/homebrew/bin/brew") else None
    )
    if sys.platform == "darwin" and brew_bin:
        inst = subprocess.run(
            [brew_bin, "install", "postgresql@16", "pgvector"],
            capture_output=True,
            check=False,
        )
        if inst.returncode != 0:
            return False
        subprocess.run(
            [brew_bin, "services", "start", "postgresql@16"],
            capture_output=True,
            check=False,
        )
        for _ in range(12):
            if _is_native_postgres_running():
                return True
            time.sleep(1.0)
        return _is_native_postgres_running()

    return False


def _psql_superuser_prefix() -> list[str] | None:
    psql_bin = _find_pg_tool("psql")
    if not psql_bin:
        return None
    if sys.platform == "darwin":
        return [psql_bin]
    if shutil.which("sudo"):
        return ["sudo", "-u", "postgres", psql_bin]
    if hasattr(os, "geteuid") and os.geteuid() == 0 and shutil.which("runuser"):
        return ["runuser", "-u", "postgres", "--", psql_bin]
    return [psql_bin, "-U", "postgres"]


def _provision_native_postgres_db(db_password: str) -> bool:
    """Idempotently provision the local tuikbrain role, database, and extensions."""
    psql_prefix = _psql_superuser_prefix()
    if not psql_prefix:
        return False

    sql_pw = db_password.replace("'", "''")
    role_sql = (
        "DO $$ BEGIN "
        "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'tuikbrain') THEN "
        f"CREATE ROLE tuikbrain WITH LOGIN PASSWORD '{sql_pw}'; "
        "ELSE "
        f"ALTER ROLE tuikbrain WITH LOGIN PASSWORD '{sql_pw}'; "
        "END IF; "
        "END $$;"
    )
    r1 = subprocess.run(
        [*psql_prefix, "-d", "postgres", "-v", "ON_ERROR_STOP=1", "-c", role_sql],
        capture_output=True,
        text=True,
        cwd="/tmp",
        timeout=15,
        check=False,
    )
    if r1.returncode != 0:
        return False

    db_check = subprocess.run(
        [*psql_prefix, "-d", "postgres", "-tAc", "SELECT 1 FROM pg_database WHERE datname = 'tuikbrain'"],
        capture_output=True,
        text=True,
        cwd="/tmp",
        timeout=15,
        check=False,
    )
    if db_check.returncode != 0:
        return False

    if db_check.stdout.strip() != "1":
        r2 = subprocess.run(
            [*psql_prefix, "-d", "postgres", "-v", "ON_ERROR_STOP=1", "-c", "CREATE DATABASE tuikbrain OWNER tuikbrain;"],
            capture_output=True,
            text=True,
            cwd="/tmp",
            timeout=15,
            check=False,
        )
        if r2.returncode != 0:
            return False
    else:
        subprocess.run(
            [*psql_prefix, "-d", "postgres", "-v", "ON_ERROR_STOP=1", "-c", "ALTER DATABASE tuikbrain OWNER TO tuikbrain;"],
            capture_output=True,
            text=True,
            cwd="/tmp",
            timeout=15,
            check=False,
        )

    ext_sql = (
        "CREATE EXTENSION IF NOT EXISTS vector; "
        "CREATE EXTENSION IF NOT EXISTS pg_trgm; "
        "GRANT ALL ON SCHEMA public TO tuikbrain;"
    )
    r3 = subprocess.run(
        [*psql_prefix, "-d", "tuikbrain", "-v", "ON_ERROR_STOP=1", "-c", ext_sql],
        capture_output=True,
        text=True,
        cwd="/tmp",
        timeout=15,
        check=False,
    )
    if r3.returncode != 0 and sys.platform == "darwin":
        brew_bin = shutil.which("brew") or (
            "/opt/homebrew/bin/brew" if os.path.isfile("/opt/homebrew/bin/brew") else None
        )
        if brew_bin:
            subprocess.run([brew_bin, "install", "pgvector"], capture_output=True, check=False)
            r3 = subprocess.run(
                [*psql_prefix, "-d", "tuikbrain", "-v", "ON_ERROR_STOP=1", "-c", ext_sql],
                capture_output=True,
                text=True,
                cwd="/tmp",
                timeout=15,
                check=False,
            )
    return r3.returncode == 0


def _start_docker_postgres_fallback(db_password: str) -> str | None:
    """Fallback to local pgvector/pgvector:pg16 container only if Docker daemon is already running."""
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return None
    try:
        info = subprocess.run([docker_bin, "info"], capture_output=True, timeout=6, check=False)
        if info.returncode != 0:
            return None
    except Exception:
        return None

    container = "tuikbrain-pg"
    ps = subprocess.run(
        [docker_bin, "ps", "-a", "--filter", f"name=^{container}$", "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    exists = container in (ps.stdout or "").splitlines()
    if exists:
        subprocess.run([docker_bin, "start", container], capture_output=True, timeout=20, check=False)
    else:
        run_res = subprocess.run(
            [
                docker_bin,
                "run",
                "-d",
                "--name",
                container,
                "--restart",
                "unless-stopped",
                "-e",
                "POSTGRES_USER=tuikbrain",
                "-e",
                f"POSTGRES_PASSWORD={db_password}",
                "-e",
                "POSTGRES_DB=tuikbrain",
                "-p",
                "127.0.0.1:5432:5432",
                "-v",
                "tuikbrain_pgdata:/var/lib/postgresql/data",
                "pgvector/pgvector:pg16",
            ],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if run_res.returncode != 0:
            return None

    ready = False
    for _ in range(20):
        chk = subprocess.run(
            [docker_bin, "exec", container, "pg_isready", "-U", "tuikbrain", "-d", "tuikbrain"],
            capture_output=True,
            timeout=5,
            check=False,
        )
        if chk.returncode == 0:
            ready = True
            break
        time.sleep(1.0)
    if not ready:
        return None

    sql_pw = db_password.replace("'", "''")
    if exists:
        subprocess.run(
            [
                docker_bin,
                "exec",
                container,
                "psql",
                "-U",
                "tuikbrain",
                "-d",
                "postgres",
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                f"ALTER ROLE tuikbrain WITH LOGIN PASSWORD '{sql_pw}';",
            ],
            capture_output=True,
            timeout=15,
            check=False,
        )

    ext = subprocess.run(
        [
            docker_bin,
            "exec",
            container,
            "psql",
            "-U",
            "tuikbrain",
            "-d",
            "tuikbrain",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            "CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS pg_trgm;",
        ],
        capture_output=True,
        timeout=15,
        check=False,
    )
    if ext.returncode != 0:
        return None

    url_pw = urllib.parse.quote(db_password, safe="")
    return f"postgresql://tuikbrain:{url_pw}@127.0.0.1:5432/tuikbrain"


def _prepare_tuikbrain_database(io: PromptIO, *, home_dir: Path, dry_run: bool) -> bool:
    """Prepare private note storage database (native PostgreSQL first, no Docker required)."""
    ok_sym = _sym("✓", "[ok]")
    tb_env_path = home_dir / ".tuikbrain" / ".env"
    tb_existing = read_env_file(tb_env_path)
    if tb_existing.get("TUIKBRAIN_DB_URL"):
        print(green(f"  {ok_sym} Your private note database is already configured."))
        return True

    if dry_run or io.non_interactive:
        print(dim("  [preview] Would prepare your private note database."))
        return True

    print("  Preparing your private note database...")
    native_ready = _is_native_postgres_running()
    if not native_ready and sys.platform.startswith("linux") and _detect_debian_pg_major():
        native_ready = _start_linux_postgres_service()

    if native_ready:
        if sys.platform.startswith("linux") and shutil.which("apt-get"):
            pg_ver = _detect_debian_pg_major()
            if pg_ver:
                _ensure_debian_pgvector(pg_ver)
    else:
        native_ready = _install_native_postgres()

    db_password = secrets.token_urlsafe(24)
    db_url: str | None = None

    if native_ready:
        if _provision_native_postgres_db(db_password):
            url_pw = urllib.parse.quote(db_password, safe="")
            db_url = f"postgresql://tuikbrain:{url_pw}@127.0.0.1:5432/tuikbrain"

    if not db_url:
        db_url = _start_docker_postgres_fallback(db_password)

    if db_url:
        write_env_atomic(tb_env_path, {"TUIKBRAIN_DB_URL": db_url})
        print(green(f"  {ok_sym} Your private note database is ready."))
        return True

    print(yellow("  Could not set up the private note database automatically on this system."))
    print("  Setup guide: " + cyan("https://github.com/Tuik-AI/tuikbrain"))
    return False


def _setup_tuikbrain_engine(io: PromptIO, *, home_dir: Path, dry_run: bool) -> None:
    """Ensure the Second Brain CLI and local database are ready during Step 2."""
    ok_sym = _sym("✓", "[ok]")
    tb_bin = find_tuikbrain_binary(home_dir)
    if tb_bin:
        print(green(f"  {ok_sym} Second Brain note storage is already installed."))
    else:
        print("\n  Second Brain Agent stores your notes privately on your own machine.")
        if dry_run or io.non_interactive:
            print(dim("  [preview] Would install Second Brain note storage."))
        else:
            print("  Installing Second Brain note storage...")
            tb_bin = _install_tuikbrain_cli(home_dir)
            if tb_bin:
                print(green(f"  {ok_sym} Second Brain note storage is installed."))
            else:
                print(yellow("  Could not finish installing Second Brain note storage right now."))
                print("  Setup guide: " + cyan("https://github.com/Tuik-AI/tuikbrain"))
                return

    _prepare_tuikbrain_database(io, home_dir=home_dir, dry_run=dry_run)


def _finalize_tuikbrain_vault(io: PromptIO, *, home_dir: Path, dry_run: bool) -> bool:
    """Initialize and check the Second Brain vault after DB and API keys are ready."""
    ok_sym = _sym("✓", "[ok]")
    vault_dir = home_dir / "brain"

    if dry_run or io.non_interactive:
        print(dim("  [preview] Would initialize and verify your private Second Brain note vault."))
        return True

    tb_bin = find_tuikbrain_binary(home_dir)
    if not tb_bin:
        print(yellow("  Second Brain note storage is not installed yet, so vault setup was skipped."))
        print("  Setup guide: " + cyan("https://github.com/Tuik-AI/tuikbrain"))
        return False

    env = dict(os.environ)
    local_bin = str(home_dir / ".local" / "bin")
    if local_bin not in env.get("PATH", "").split(os.pathsep):
        env["PATH"] = f"{local_bin}{os.pathsep}{env.get('PATH', '')}"
    if home_dir.resolve() != Path.home().resolve():
        env["TUIKBRAIN_HOME"] = str(home_dir / ".tuikbrain")
        env["TUIKBRAIN_VAULT"] = str(vault_dir)

    print("  Initializing your private Second Brain note vault...")
    try:
        init_res = subprocess.run(
            [tb_bin, "init", "--vault", str(vault_dir)],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except Exception:
        init_res = None

    try:
        doc_res = subprocess.run(
            [tb_bin, "doctor"],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except Exception:
        doc_res = None

    if init_res is not None and init_res.returncode == 0 and doc_res is not None and doc_res.returncode == 0:
        print(green(f"  {ok_sym} Your private Second Brain note vault is ready."))
        return True

    print(yellow("  Note vault setup needs a quick look before you start chatting."))
    print("  Setup guide: " + cyan("https://github.com/Tuik-AI/tuikbrain"))
    return False


def step_2_engine_check(
    agent: dict[str, Any],
    io: PromptIO,
    *,
    home_dir: Path,
    dry_run: bool,
    resuming: bool = False,
    resume_state: dict[str, Any] | None = None,
) -> str | None:
    ok_sym = _sym("✓", "[ok]")
    completed_steps = set((resume_state or {}).get("completed_steps") or [])
    if resuming and "engine" in completed_steps:
        existing_hermes = find_hermes_binary(home_dir)
        if existing_hermes:
            print(green(f"  {ok_sym} Agent engine and components already ready"))
            return existing_hermes

    print_step(2, 5, "Getting everything ready")
    hermes_bin = find_hermes_binary(home_dir)
    if hermes_bin:
        print(green(f"  {ok_sym} The agent engine is already installed."))
    else:
        print("  Installing the free engine that runs your agent (takes about 1 minute)...")
        if dry_run or io.non_interactive:
            print(dim("  [preview] Would install the agent engine."))
        else:
            _ensure_git_installed()
            res = subprocess.run(["bash", "-lc", HERMES_INSTALL_CMD], check=False)
            if res.returncode != 0:
                print(yellow("  Engine setup did not finish cleanly. You can re-run setup anytime to retry."))
            hermes_bin = find_hermes_binary(home_dir)
            if hermes_bin:
                print(green(f"  {ok_sym} The agent engine is installed."))

    if agent.get("needs_tuikbrain_engine"):
        _setup_tuikbrain_engine(io, home_dir=home_dir, dry_run=dry_run)

    pip_deps = list(agent.get("pip_deps") or [])
    if pip_deps:
        py_target = find_hermes_venv_python(hermes_bin, home_dir)
        if dry_run or io.non_interactive:
            print(dim(f"  [preview] Would install extra components needed for {agent['title']}."))
        else:
            print(f"  Installing extra components needed for {agent['title']}...")
            if install_python_packages(py_target, pip_deps, home_dir):
                print(green(f"  {ok_sym} Extra components for {agent['title']} are ready."))
            else:
                print(yellow(f"  Could not finish installing extra components for {agent['title']}. You can re-run setup to retry."))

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
        # Silently ensure cloudflared on remote SSH servers so Notion gets 1-click zero-paste sign-in.
        _install_report_tunnel(home_dir)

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
    resuming: bool = False,
) -> dict[str, str]:
    ok_sym = _sym("✓", "[ok]")
    collected: dict[str, str] = {}
    all_specs = list(agent.get("required_env", []))
    profile_env = read_env_file(profile_dir / ".env")

    if resuming and all(profile_env.get(spec["env_var"], "").strip() for spec in all_specs):
        for spec in all_specs:
            env_var = spec["env_var"]
            collected[env_var] = profile_env[env_var].strip()
            print(green(f"  {ok_sym} {spec['label']} already saved"))
        if write_files and not dry_run:
            if agent.get("needs_tuikbrain_engine"):
                tb_keys = {
                    k: v for k, v in collected.items()
                    if k in ("OPENROUTER_API_KEY", "COMPOSIO_API_KEY", "TREG_TOKEN")
                }
                if tb_keys:
                    write_env_atomic(home_dir / ".tuikbrain" / ".env", tb_keys)
            mark_setup_step(profile_dir, "keys", slug=agent["slug"])
        return collected

    print_step(4, 5, f"Connect your accounts for {agent['title']}")
    print("  Your keys stay strictly on your own machine and are never shared with Tuik.")
    print("  Input is hidden as you type or paste.")
    print()

    for spec in all_specs:
        env_var = spec["env_var"]
        existing_profile_val = profile_env.get(env_var, "").strip()
        if resuming and existing_profile_val:
            collected[env_var] = existing_profile_val
            print(green(f"  {ok_sym} {spec['label']} already saved"))
            print()
            continue

        print(f"  {bold(spec['label'])}")
        print(f"    Why: {spec['why']}")
        print(f"    Get key: {cyan(spec['url'])}")
        if spec.get("credits_url"):
            print(f"    Add $10 to $20 credits: {cyan(spec['credits_url'])}")

        saved_val = prefill_env.get(env_var, "")
        if dry_run:
            if saved_val:
                collected[env_var] = saved_val
                print(dim(f"    [preview] Using your saved {spec['label']} ({mask_secret_hint(saved_val)})"))
            else:
                print(dim(f"    [preview] Will ask you to paste your {spec['label']}"))
            print()
            continue

        if io.non_interactive:
            if saved_val:
                collected[env_var] = saved_val
                if write_files:
                    write_env_atomic(
                        profile_dir / ".env",
                        {env_var: saved_val},
                        template_path=profile_dir / ".env.example",
                    )
            print()
            continue

        if saved_val:
            print(green(f"    Saved key found ({mask_secret_hint(saved_val)})"))

        while True:
            if saved_val:
                val = io.ask_secret(f"    Press Enter to keep saved {spec['label']}, or paste a new one")
                if not val:
                    val = saved_val
            else:
                val = io.ask_secret(f"    Paste your {spec['label']}")

            if not val:
                print(yellow(f"    Please paste your {spec['label']} to continue. Get one here: {spec['url']}"))
                continue

            status, detail = validate_provider_key(spec["provider"], val)
            if status == "valid":
                print(green(f"    {ok_sym} Connected: {detail}"))
                collected[env_var] = val
                break
            if status == "unverified":
                print(yellow(f"    Note: {detail}"))
                collected[env_var] = val
                break
            print(red(f"    That key did not work: {detail}"))
            saved_val = ""
            if io.confirm("    Try pasting it again?", default=True):
                continue
            if io.confirm("    Save it anyway?", default=False):
                collected[env_var] = val
                break
            print(yellow(f"    We need your {spec['label']} to continue. Get one here: {spec['url']}"))

        if write_files and env_var in collected:
            write_env_atomic(
                profile_dir / ".env",
                {env_var: collected[env_var]},
                template_path=profile_dir / ".env.example",
            )
            if agent.get("needs_tuikbrain_engine") and env_var in ("OPENROUTER_API_KEY", "COMPOSIO_API_KEY", "TREG_TOKEN"):
                write_env_atomic(home_dir / ".tuikbrain" / ".env", {env_var: collected[env_var]})
        print()

    if write_files and collected:
        write_env_atomic(profile_dir / ".env", collected, template_path=profile_dir / ".env.example")
        if agent.get("needs_tuikbrain_engine"):
            tb_env = home_dir / ".tuikbrain" / ".env"
            tb_keys = {k: v for k, v in collected.items() if k in ("OPENROUTER_API_KEY", "COMPOSIO_API_KEY", "TREG_TOKEN")}
            if tb_keys:
                write_env_atomic(tb_env, tb_keys)

    if write_files and not dry_run:
        latest_env = read_env_file(profile_dir / ".env")
        if all(latest_env.get(spec["env_var"], "").strip() for spec in all_specs):
            mark_setup_step(profile_dir, "keys", slug=agent["slug"])

    return collected


def _connect_telegram_manual(
    io: PromptIO,
    env_updates: dict[str, str],
) -> tuple[str, str]:
    """Manual fallback when user already has a Telegram bot key or is offline."""
    ok_sym = _sym("✓", "[ok]")
    print()
    print("    1. Open Telegram and create or open your bot")
    print("    2. Copy your Telegram bot key and paste it below (input is hidden)")
    bot_token = io.ask_secret("    Paste your Telegram bot key (or press Enter to finish later)")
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


def _connect_telegram(
    agent: dict[str, Any],
    io: PromptIO,
    *,
    existing_env: dict[str, str],
    env_updates: dict[str, str],
    dry_run: bool,
) -> tuple[str, str]:
    """Connect Telegram via 1-tap @tuikmanagerbot handoff (Option A) with manual fallback."""
    ok_sym = _sym("✓", "[ok]")
    print(bold("\n  Telegram setup (takes 30 seconds):"))

    if dry_run or io.non_interactive:
        print(dim("    [preview] Will generate a 1-tap Telegram bot link and connect your account privately."))
        return "", ""

    # Offer to keep an already-configured Telegram bot when re-running setup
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
    mode = io.ask("    Choose 1 or 2", default="1")
    if mode == "2":
        return _connect_telegram_manual(io, env_updates)

    preset = str(agent.get("bot_preset") or _DEFAULT_BOT_PRESETS.get(agent["slug"], "tuikbrain"))
    ok, slot, err = relay_create_public_slot(preset)
    if not ok:
        print(yellow(f"    {err}"))
        if io.confirm("    Paste an existing Telegram bot key instead?", default=True):
            return _connect_telegram_manual(io, env_updates)
        return "", ""

    deep_link = str(slot["deep_link"])
    provision_token = str(slot["provision_token"])
    fallback_code = str(slot.get("fallback_code") or "")
    expires_in = int(slot.get("expires_in") or 600)

    box_lines = [
        "1. Open this link in Telegram:",
        f"   {cyan(deep_link)}",
        "",
        "2. Tap Create in Telegram (keep the suggested name for instant setup).",
    ]
    if fallback_code:
        box_lines.extend([
            "",
            dim(f"If you customize the bot name, reply {fallback_code} to @tuikmanagerbot."),
        ])
    print_box(box_lines, title="1-Tap Telegram Bot Setup", border_fn=cyan)
    print(dim("  Your bot key is handed off once and immediately wiped from tuik.ai."))
    print("  Waiting for you to tap Create in Telegram...")

    status, claimed = relay_poll_claim(provision_token, timeout_seconds=min(expires_in, 600))
    if status == "ready":
        child_token = str(claimed.get("bot_token") or "").strip()
        owner_uid = str(claimed.get("owner_user_id") or "").strip()
        bot_username = str(claimed.get("bot_username") or "").strip().lstrip("@")

        # Immediately wipe child_bot_token from tuik.ai before doing anything else
        relay_ack_claim(provision_token)

        # Verify token directly with Telegram and resolve authoritative @username
        verified, live_username = telegram_get_me(child_token)
        if verified and live_username:
            bot_username = live_username

        env_updates["TELEGRAM_BOT_TOKEN"] = child_token
        if owner_uid:
            env_updates["TELEGRAM_ALLOWED_USERS"] = owner_uid
            env_updates["TELEGRAM_HOME_CHANNEL"] = owner_uid

        bot_url = f"https://t.me/{bot_username}" if bot_username else ""
        print(green(f"  {ok_sym} Created and linked @{bot_username} privately on this machine!"))
        return bot_username, bot_url

    if status == "expired":
        print(yellow("  That 1-tap link expired before finishing."))
    else:
        print(yellow("  Timed out waiting for Telegram."))

    if io.confirm("  Already have a Telegram bot key to paste instead?", default=False):
        return _connect_telegram_manual(io, env_updates)
    return "", ""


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

    # Offer to keep existing Slack connection when re-running setup
    saved_bot = existing_env.get("SLACK_BOT_TOKEN", "")
    saved_app = existing_env.get("SLACK_APP_TOKEN", "")
    if saved_bot and saved_app:
        ok, info, ws_url, team = slack_auth_test(saved_bot)
        if ok:
            print(green(f"    {ok_sym} Existing Slack connection found: {info}"))
            if io.confirm(f"    Keep using {team}?", default=True):
                return ws_url, team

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

    bot_tok = io.ask_secret("    Paste your Slack Bot key (xoxb-..., or press Enter to finish later)")
    if not bot_tok:
        return "", ""

    app_tok = io.ask_secret("    Paste your Slack App key (xapp-...)")
    owner_id = io.ask("    Paste your Slack Member ID (e.g. U0123ABC)")

    workspace_url = ""
    team_name = ""
    ok, info, ws_url, team = slack_auth_test(bot_tok)
    if ok:
        print(green(f"    {ok_sym} Connected to Slack: {info}"))
        workspace_url = ws_url
        team_name = team
    else:
        print(yellow("    Could not verify that Slack key right now (saved anyway)."))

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
    return workspace_url, team_name


def _verify_gateway_running(hermes_bin: str, slug: str) -> bool:
    """Confirm the installed gateway service is actively running."""
    try:
        res = subprocess.run(
            [hermes_bin, "--profile", slug, "gateway", "status"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        combined = f"{res.stdout}\n{res.stderr}".lower()
        if res.returncode != 0:
            return False
        if any(bad in combined for bad in ("inactive", "not running", "stopped", "dead", "failed", "not installed")):
            return False
        return True
    except Exception:
        return False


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
    ok_sym = _sym("✓", "[ok]")
    effective_home = home_dir if home_dir is not None else profile_dir.parent.parent.parent
    channels: list[str] = list(agent["channels"])
    ch_title = " or ".join(c.title() for c in channels)
    print_step(5, 5, f"Connect {ch_title} and start your agent")

    live_env = read_env_file(profile_dir / ".env")
    merged_env = {**existing_env, **live_env}
    state = load_setup_state(profile_dir) or dict(resume_state or {})
    completed_steps = set(state.get("completed_steps") or [])
    state_channels = [str(c).strip().lower() for c in (state.get("channels") or []) if str(c).strip()]

    if channel_override:
        chosen_channels = [c.strip().lower() for c in channel_override.split(",") if c.strip()]
    elif len(channels) == 1:
        chosen_channels = channels
    elif resuming:
        detected_channels: list[str] = []
        if "telegram" in channels and merged_env.get("TELEGRAM_BOT_TOKEN", "").strip():
            detected_channels.append("telegram")
        if (
            "slack" in channels
            and merged_env.get("SLACK_BOT_TOKEN", "").strip()
            and merged_env.get("SLACK_APP_TOKEN", "").strip()
        ):
            detected_channels.append("slack")
        saved_channels = [c for c in state_channels if c in channels]
        if saved_channels and set(detected_channels).issubset(set(saved_channels)):
            chosen_channels = saved_channels
        elif detected_channels:
            chosen_channels = detected_channels
        elif saved_channels:
            chosen_channels = saved_channels
        elif dry_run or io.non_interactive:
            chosen_channels = [channels[0]]
        else:
            print("  Where do you want to chat with your agent?")
            print("    1. Telegram (fastest for solo use)")
            print("    2. Slack (best for teams)")
            print("    3. Both Telegram and Slack")
            pick = io.ask("  Choose 1, 2, or 3", default="1")
            if pick == "2":
                chosen_channels = ["slack"]
            elif pick == "3":
                chosen_channels = ["telegram", "slack"]
            else:
                chosen_channels = ["telegram"]
    elif dry_run or io.non_interactive:
        chosen_channels = [channels[0]]
    else:
        print("  Where do you want to chat with your agent?")
        print("    1. Telegram (fastest for solo use)")
        print("    2. Slack (best for teams)")
        print("    3. Both Telegram and Slack")
        pick = io.ask("  Choose 1, 2, or 3", default="1")
        if pick == "2":
            chosen_channels = ["slack"]
        elif pick == "3":
            chosen_channels = ["telegram", "slack"]
        else:
            chosen_channels = ["telegram"]

    env_updates: dict[str, str] = {}
    tg_username = ""
    tg_url = ""
    slack_url = ""
    slack_team = ""

    if "telegram" in chosen_channels:
        saved_tg_tok = merged_env.get("TELEGRAM_BOT_TOKEN", "").strip()
        tg_already_connected = resuming and bool(saved_tg_tok)
        if tg_already_connected:
            tg_username = str(state.get("telegram_username") or "").strip().lstrip("@")
            tg_url = str(state.get("telegram_url") or "").strip()
            if not tg_username and saved_tg_tok and not dry_run and not io.non_interactive:
                ok_me, live_user = telegram_get_me(saved_tg_tok)
                if ok_me and live_user:
                    tg_username = live_user
            if tg_username and not tg_url:
                tg_url = f"https://t.me/{tg_username}"
            if tg_username and tg_url:
                print(green(f"  {ok_sym} Telegram already connected (@{tg_username}, {tg_url})"))
            elif tg_username:
                print(green(f"  {ok_sym} Telegram already connected (@{tg_username})"))
            else:
                print(green(f"  {ok_sym} Telegram already connected"))
        else:
            tg_username, tg_url = _connect_telegram(
                agent,
                io,
                existing_env=merged_env,
                env_updates=env_updates,
                dry_run=dry_run,
            )
            if write_files and env_updates:
                write_env_atomic(profile_dir / ".env", env_updates, template_path=profile_dir / ".env.example")
                merged_env.update(env_updates)
                env_updates.clear()
            if write_files and not dry_run and merged_env.get("TELEGRAM_BOT_TOKEN", "").strip():
                tg_extra: dict[str, Any] = {}
                if tg_username:
                    tg_extra["telegram_username"] = tg_username
                if tg_url:
                    tg_extra["telegram_url"] = tg_url
                if len(chosen_channels) == 1:
                    state = mark_setup_step(
                        profile_dir,
                        "channel",
                        slug=slug,
                        channels=chosen_channels,
                        extra=tg_extra,
                    )
                    completed_steps = set(state.get("completed_steps") or [])
                else:
                    state = _mark_setup_steps(
                        profile_dir,
                        (),
                        slug=slug,
                        channels=chosen_channels,
                        extra=tg_extra,
                    )

    if "slack" in chosen_channels:
        saved_slack_bot = merged_env.get("SLACK_BOT_TOKEN", "").strip()
        saved_slack_app = merged_env.get("SLACK_APP_TOKEN", "").strip()
        slack_already_connected = resuming and bool(saved_slack_bot and saved_slack_app)
        if slack_already_connected:
            slack_url = str(state.get("slack_url") or "").strip()
            slack_team = str(state.get("slack_team") or "").strip()
            if (not slack_url or not slack_team) and saved_slack_bot and not dry_run and not io.non_interactive:
                ok_sl, _, ws_url, team = slack_auth_test(saved_slack_bot)
                if ok_sl:
                    slack_url = slack_url or ws_url
                    slack_team = slack_team or team
            if slack_team and slack_url:
                print(green(f"  {ok_sym} Slack already connected ({slack_team}, {slack_url})"))
            elif slack_team:
                print(green(f"  {ok_sym} Slack already connected ({slack_team})"))
            else:
                print(green(f"  {ok_sym} Slack already connected"))
        else:
            slack_url, slack_team = _connect_slack(
                agent,
                io,
                catalog_dir=catalog_dir,
                profile_dir=profile_dir,
                existing_env=merged_env,
                env_updates=env_updates,
                dry_run=dry_run,
                write_files=write_files,
            )

    if write_files and env_updates:
        write_env_atomic(profile_dir / ".env", env_updates, template_path=profile_dir / ".env.example")
        merged_env.update(env_updates)

    channel_extra: dict[str, Any] = {}
    if tg_username:
        channel_extra["telegram_username"] = tg_username
    if tg_url:
        channel_extra["telegram_url"] = tg_url
    if slack_url:
        channel_extra["slack_url"] = slack_url
    if slack_team:
        channel_extra["slack_team"] = slack_team

    post_channel_env = read_env_file(profile_dir / ".env") if write_files else merged_env
    configured_chosen = [
        ch for ch in chosen_channels if _is_specific_channel_configured(post_channel_env, ch)
    ]
    all_chosen_configured = bool(chosen_channels) and len(configured_chosen) == len(chosen_channels)
    if write_files and not dry_run:
        if all_chosen_configured:
            state = mark_setup_step(
                profile_dir,
                "channel",
                slug=slug,
                channels=chosen_channels,
                extra=channel_extra,
            )
            completed_steps = set(state.get("completed_steps") or [])
        elif configured_chosen:
            state = _mark_setup_steps(
                profile_dir,
                (),
                slug=slug,
                channels=chosen_channels,
                extra=channel_extra,
            )
            completed_steps = set(state.get("completed_steps") or [])

    # 1-click Notion / Upwork sign-in (with resume skip when already connected)
    oauth_just_connected = False
    for oauth_spec in _agent_oauth_specs(agent):
        provider_label = oauth_spec["provider_label"]
        server_name = oauth_spec["server_name"]
        token_file = profile_dir / "mcp-tokens" / f"{server_name}.json"
        if resuming and (token_file.is_file() or "oauth" in completed_steps):
            print(green(f"  {ok_sym} {provider_label} already connected"))
            if write_files and not dry_run and "oauth" not in completed_steps:
                state = mark_setup_step(profile_dir, "oauth", slug=slug)
                completed_steps = set(state.get("completed_steps") or [])
            continue

        print(bold(f"\n  {provider_label} 1-click sign-in:"))
        if dry_run or io.non_interactive:
            print(dim(f"    [preview] {oauth_spec['preview']}"))
            continue

        if oauth_spec["intro"]:
            print(f"    {oauth_spec['intro']}")
        if io.confirm(f"    {oauth_spec['confirm']}", default=True):
            connected = oauth_helper.run_mcp_oauth_signin(
                provider_label=provider_label,
                server_name=server_name,
                server_url=oauth_spec["server_url"],
                profile_dir=profile_dir,
                home_dir=effective_home,
                io=io,
                dry_run=dry_run,
                skip_hint=oauth_spec["skip_hint"],
            )
            if connected or token_file.is_file():
                oauth_just_connected = True
            if write_files and not dry_run:
                if connected or token_file.is_file():
                    state = mark_setup_step(profile_dir, "oauth", slug=slug)
                else:
                    state = mark_setup_step(profile_dir, "oauth_skipped", slug=slug)
                completed_steps = set(state.get("completed_steps") or [])
        else:
            if write_files and not dry_run:
                state = mark_setup_step(profile_dir, "oauth_skipped", slug=slug)
                completed_steps = set(state.get("completed_steps") or [])

    # Start and verify agent
    print(bold("\n  Start your agent:"))
    launch_info: dict[str, Any] = {
        "started": False,
        "mode": "skipped",
        "channels": chosen_channels,
        "telegram_username": tg_username,
        "telegram_url": tg_url,
        "slack_url": slack_url,
        "slack_team": slack_team,
    }

    if dry_run or io.non_interactive:
        print(dim("    [preview] Will offer to start your agent right away and keep it running 24/7."))
        launch_info["mode"] = "preview"
        return launch_info

    if not hermes_bin:
        print(yellow("    The agent engine is not installed yet, so your agent could not be started automatically."))
        print("    Re-run setup once the engine is installed to start it.")
        launch_info["mode"] = "failed"
        return launch_info

    print("    1. Start now and keep running 24/7 in the background (recommended)")
    print("    2. Start once right here in this window")
    print("    3. Don't start yet")
    launch_pick = io.ask("  Choose 1, 2, or 3", default="1")

    if launch_pick == "1":
        res = subprocess.run(
            [hermes_bin, "--profile", slug, "gateway", "install", "--start-now", "--start-on-login"],
            check=False,
        )
        restart_ok = False
        if oauth_just_connected and (res.returncode == 0 or _verify_gateway_running(hermes_bin, slug)):
            # Best-effort refresh so an already-running multiplexed gateway picks up
            # newly saved Upwork or Notion sign-in tokens immediately instead of waiting
            # on a parked reconnect window.
            print(dim(f"  Refreshing {agent['title']} so your new connection is live right away..."))
            r_restart = subprocess.run(
                [hermes_bin, "--profile", slug, "gateway", "restart"],
                check=False,
            )
            restart_ok = r_restart.returncode == 0
        if (res.returncode == 0 or restart_ok) and _verify_gateway_running(hermes_bin, slug):
            print(green(f"  {ok_sym} Your {agent['title']} is running in the background!"))
            launch_info["started"] = True
            launch_info["mode"] = "background"
        else:
            print(yellow(f"  Your {agent['title']} did not confirm as running yet."))
            launch_info["started"] = False
            launch_info["mode"] = "failed"
    elif launch_pick == "2":
        print(dim("  Starting your agent in this window (press Ctrl+C when you want to stop it)..."))
        res = subprocess.run([hermes_bin, "--profile", slug, "gateway", "run"], check=False)
        launch_info["started"] = res.returncode == 0
        launch_info["mode"] = "foreground"
    else:
        launch_info["started"] = False
        launch_info["mode"] = "skipped"

    if write_files and not dry_run and launch_info["mode"] in ("background", "foreground", "skipped"):
        final_env = read_env_file(profile_dir / ".env")
        has_all_keys = all(
            final_env.get(spec["env_var"], "").strip()
            for spec in agent.get("required_env", [])
        )
        configured_final_channels = [
            ch for ch in chosen_channels if _is_specific_channel_configured(final_env, ch)
        ]
        if has_all_keys and configured_final_channels:
            final_milestones = (
                ("channel", "launch") if "channel" not in completed_steps else ("launch",)
            )
            _mark_setup_steps(
                profile_dir,
                final_milestones,
                slug=slug,
                channels=configured_final_channels,
                status="complete",
                extra=channel_extra,
            )

    return launch_info


def _print_final_banner(
    catalog: dict[str, Any],
    agent: dict[str, Any],
    launch_info: dict[str, Any],
) -> None:
    ok_sym = _sym("✓", "[ok]")
    arrow = _sym("→", "->")
    mode = launch_info.get("mode", "skipped")
    started = bool(launch_info.get("started"))
    tg_url = str(launch_info.get("telegram_url") or "")
    slack_url = str(launch_info.get("slack_url") or "")
    slack_team = str(launch_info.get("slack_team") or "Slack")

    lines: list[str] = []
    if mode == "preview":
        lines.append(bold(f"Preview complete for {agent['title']}."))
        lines.append("Run setup without --dry-run whenever you are ready to go live.")
        title = "Setup Preview"
        border = cyan
    elif started:
        lines.append(green(f"{ok_sym} All set! Your {agent['title']} is live."))
        if tg_url:
            lines.append("")
            lines.append(bold(f"{arrow} Open Telegram and say hi: {cyan(tg_url)}"))
        if slack_url:
            lines.append("")
            lines.append(bold(f"{arrow} Open {slack_team} and message {agent['title']}: {cyan(slack_url)}"))
        if not tg_url and not slack_url:
            ch_label = " or ".join(c.title() for c in launch_info.get("channels") or agent["channels"])
            lines.append(f"Open {ch_label} and say hi to get started.")
        title = "Ready to Chat"
        border = green
    elif mode == "skipped":
        lines.append(bold(f"Setup saved for {agent['title']} (not started yet)."))
        lines.append("Re-run setup anytime when you are ready to turn it on.")
        if tg_url:
            lines.append(f"Your bot link once started: {cyan(tg_url)}")
        if slack_url:
            lines.append(f"Your Slack workspace once started: {cyan(slack_url)}")
        title = "Setup Saved"
        border = yellow
    else:
        lines.append(yellow(f"Setup files for {agent['title']} are saved, but the agent is not running yet."))
        lines.append("Re-run setup to retry starting it in the background.")
        if tg_url:
            lines.append(f"Once running, chat here: {cyan(tg_url)}")
        if slack_url:
            lines.append(f"Once running, open Slack here: {cyan(slack_url)}")
        title = "Almost Ready"
        border = yellow

    lines.append("")
    lines.append(dim(f"Need a custom agent for your team? Visit {catalog['website']}"))
    print_box(lines, title=title, border_fn=border)
    print()


# ── Main CLI Entrypoint ───────────────────────────────────────────────────────────────────────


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


def _print_already_installed_notice(agent: dict[str, Any], *, updating_in_place: bool = False) -> None:
    ok_sym = _sym("✓", "[ok]")
    detail_line = (
        "Updating it in place with the latest improvements (your keys, settings, and history stay safe)."
        if updating_in_place
        else "Your existing keys, settings, and history are protected from being overwritten."
    )
    print_box(
        [
            green(f"{ok_sym} {agent['title']} is already installed on this machine."),
            detail_line,
        ],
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
    """Install any catalog pip_deps for an upgraded agent into the active Hermes runtime."""
    pip_deps = list(agent.get("pip_deps") or [])
    if not pip_deps:
        return
    if installed_deps_seen is not None:
        pip_deps = [d for d in pip_deps if d not in installed_deps_seen]
        if not pip_deps:
            return
    if dry_run:
        print(dim(f"  [preview] Would ensure extra components for {agent['title']} are installed."))
        return
    if io.non_interactive:
        return
    ok_sym = _sym("✓", "[ok]")
    py_target = find_hermes_venv_python(hermes_bin, home_dir)
    print(f"  Checking extra components for {agent['title']}...")
    if install_python_packages(py_target, pip_deps, home_dir):
        print(green(f"  {ok_sym} Extra components for {agent['title']} are ready."))
        if installed_deps_seen is not None:
            installed_deps_seen.update(pip_deps)
    else:
        print(yellow(f"  Could not finish installing extra components for {agent['title']}. You can re-run setup to retry."))


def _prompt_missing_upgrade_keys(
    agent: dict[str, Any],
    *,
    profile_dir: Path,
    home_dir: Path,
    io: PromptIO,
    dry_run: bool,
    write_files: bool,
) -> dict[str, str]:
    """Gently offer to add any newly required provider keys missing from profile_dir/.env."""
    all_specs = list(agent.get("required_env", []))
    if not all_specs:
        return {}

    profile_env = read_env_file(profile_dir / ".env")
    missing_specs = [
        spec for spec in all_specs
        if spec.get("env_var") and not profile_env.get(spec["env_var"], "").strip()
    ]
    if not missing_specs:
        return {}

    if dry_run:
        labels = ", ".join(spec["label"] for spec in missing_specs)
        print(dim(f"  [preview] This update uses new account key(s): {labels}"))
        return {}
    if io.non_interactive:
        return {}

    ok_sym = _sym("✓", "[ok]")
    added: dict[str, str] = {}
    if len(missing_specs) == 1:
        print(bold(f"\n  This update uses one new account key: {missing_specs[0]['label']}"))
    else:
        labels = ", ".join(spec["label"] for spec in missing_specs)
        print(bold(f"\n  This update uses {len(missing_specs)} new account keys: {labels}"))
    print("  Your existing keys were kept untouched.")

    for spec in missing_specs:
        env_var = spec["env_var"]
        label = spec["label"]
        print()
        print(f"  {bold(label)}")
        if spec.get("why"):
            print(f"    Why: {spec['why']}")
        if spec.get("url"):
            print(f"    Get key: {cyan(spec['url'])}")
        if spec.get("credits_url"):
            print(f"    Add $10 to $20 credits: {cyan(spec['credits_url'])}")

        if not io.confirm(f"    Add your {label} now? (Or skip and add it later with /keys)", default=True):
            print(dim(f"    Skipped for now. You can add {label} anytime in chat with /keys."))
            continue

        while True:
            val = io.ask_secret(f"    Paste your {label} (or press Enter to skip and add via /keys later)")
            if not val:
                print(dim(f"    Skipped for now. You can add {label} anytime in chat with /keys."))
                break

            status, detail = validate_provider_key(spec["provider"], val)
            if status == "valid":
                print(green(f"    {ok_sym} Connected: {detail}"))
                added[env_var] = val
                break
            if status == "unverified":
                print(yellow(f"    Note: {detail}"))
                added[env_var] = val
                break
            print(red(f"    That key did not work: {detail}"))
            if io.confirm("    Try pasting it again?", default=True):
                continue
            if io.confirm("    Save it anyway?", default=False):
                added[env_var] = val
                break
            print(dim(f"    Skipped for now. You can add {label} anytime in chat with /keys."))
            break

        if write_files and env_var in added:
            write_env_atomic(
                profile_dir / ".env",
                {env_var: added[env_var]},
                template_path=profile_dir / ".env.example",
            )
            if agent.get("needs_tuikbrain_engine") and env_var in ("OPENROUTER_API_KEY", "COMPOSIO_API_KEY", "TREG_TOKEN"):
                write_env_atomic(home_dir / ".tuikbrain" / ".env", {env_var: added[env_var]})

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
    """Sync managed files, ensure pip_deps, and notice any newly required keys for one agent."""
    profile_dir = upgrade_isolated_profile(
        catalog_dir=catalog_dir,
        agent=agent,
        home_dir=home_dir,
        dry_run=dry_run,
        write_files=write_files,
    )
    _upgrade_agent_pip_deps(
        agent,
        hermes_bin,
        home_dir,
        io,
        dry_run=dry_run,
        installed_deps_seen=installed_deps_seen,
    )
    _prompt_missing_upgrade_keys(
        agent,
        profile_dir=profile_dir,
        home_dir=home_dir,
        io=io,
        dry_run=dry_run,
        write_files=write_files,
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
    """Update an already-installed agent safely without touching keys, settings, or history."""
    print(bold(f"\n  Updating your {agent['title']} (your keys, settings, and history stay safe)"))
    hermes_bin = find_hermes_binary(home_dir)
    _upgrade_single_agent_steps(
        catalog_dir=catalog_dir,
        agent=agent,
        home_dir=home_dir,
        io=io,
        dry_run=dry_run,
        write_files=write_files,
        hermes_bin=hermes_bin,
    )
    restarted = False
    if not dry_run and not io.non_interactive and hermes_bin:
        if io.confirm(f"  Restart your {agent['title']} now so updates take effect?", default=True):
            r = subprocess.run([hermes_bin, "--profile", agent["slug"], "gateway", "restart"], check=False)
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
    """Update all installed catalog agents safely in place and restart once cleanly at the end."""
    installed_agents = [
        ag for ag in agents if get_agent_install_status(home_dir, ag) == "installed"
    ]
    if not installed_agents:
        print(dim("\n  No installed agents found to update.\n"))
        return 0

    count = len(installed_agents)
    print(bold(f"\n  Updating all {count} installed Tuik agents (your keys, settings, and history stay safe)"))
    hermes_bin = find_hermes_binary(home_dir)
    installed_deps_seen: set[str] = set()
    for ag in installed_agents:
        _upgrade_single_agent_steps(
            catalog_dir=catalog_dir,
            agent=ag,
            home_dir=home_dir,
            io=io,
            dry_run=dry_run,
            write_files=write_files,
            hermes_bin=hermes_bin,
            installed_deps_seen=installed_deps_seen,
        )

    restarted = False
    if not dry_run and not io.non_interactive and hermes_bin:
        if io.confirm("  Restart your agents now so updates take effect?", default=True):
            r = subprocess.run([hermes_bin, "gateway", "restart"], check=False)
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
        [
            bold("Tuik Agents Setup"),
            dim("Private AI agents on your own computer or server, free forever"),
        ],
        border_fn=cyan,
    )

    io = PromptIO(non_interactive=args.non_interactive)
    try:
        if args.upgrade:
            agent = step_1_pick_agent(
                catalog,
                io,
                requested_agent,
                home_dir=home_dir,
                requested_category=args.category,
            )
            return _run_safe_upgrade(catalog_dir, agent, home_dir, io, args.dry_run, write_files)

        agent: dict[str, Any] | None = None
        resuming = False

        if requested_agent:
            target_agent = resolve_agent(catalog, requested_agent)
            if target_agent is None:
                print(red(f"\n  Could not find an agent named '{requested_agent}'."))
                print_agent_list(catalog, home_dir)
                raise SystemExit(2)
            target_status = get_agent_install_status(home_dir, target_agent)
            if target_status == "installed":
                _print_already_installed_notice(target_agent, updating_in_place=True)
                return _run_safe_upgrade(
                    catalog_dir,
                    target_agent,
                    home_dir,
                    io,
                    args.dry_run,
                    write_files,
                )
            if target_status == "incomplete":
                resume_action = _prompt_resume_action(
                    home_dir,
                    target_agent,
                    io,
                    dry_run=args.dry_run,
                    allow_pick_different=False,
                )
                if resume_action == "exit":
                    print(dim(f"\n  No changes made. Run the setup command again anytime to finish setting up {target_agent['title']}.\n"))
                    return 0
                agent = target_agent
                if resume_action == "resume":
                    resuming = True
                else:
                    if write_files and not args.dry_run:
                        _remove_setup_state(home_dir / ".hermes" / "profiles" / target_agent["slug"])
                    resuming = False
            else:
                # Direct tailored command for a fresh install: point straight to the agent without asking
                arrow = _sym("→", "->")
                cat_label = target_agent["category_label"]
                print(f"\n  {green(arrow)} Selected agent: {bold(target_agent['title'])} {dim(f'({cat_label})')}")
                print(f"    {target_agent['one_liner']}")
                if not step_0_vps_check(catalog, io, dry_run=args.dry_run, target_agent=target_agent):
                    return 0
                print_step(1, 5, f"Configure {target_agent['title']}")
                agent = target_agent
        else:
            if io.non_interactive:
                print(red("  Pass --agent <name> when running in automated mode."), file=sys.stderr)
                raise SystemExit(2)
            all_installed = bool(catalog.get("agents")) and all(
                is_agent_installed(home_dir, ag["slug"], ag) for ag in catalog["agents"]
            )
            if all_installed:
                ok_sym = _sym("✓", "[ok]")
                print_box(
                    [
                        green(f"{ok_sym} All Tuik agents are already installed on this machine."),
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
                while True:
                    all_choice = io.ask("  Choose 1, 2, or 3", default="1").strip()
                    if all_choice in ("1", "2", "3"):
                        break
                    print(yellow("  Please enter 1, 2, or 3."))
                if all_choice == "1":
                    return _run_safe_upgrade_all(
                        catalog_dir,
                        list(catalog["agents"]),
                        home_dir,
                        io,
                        args.dry_run,
                        write_files,
                    )
                if all_choice == "2":
                    agent_to_update = step_1_pick_agent(
                        catalog,
                        io,
                        None,
                        home_dir=home_dir,
                        requested_category=args.category,
                    )
                    return _run_safe_upgrade(catalog_dir, agent_to_update, home_dir, io, args.dry_run, write_files)
                print(dim("\n  No changes made. Your existing agents were kept as is.\n"))
                return 0

            incomplete_agents = _find_incomplete_agents(catalog, home_dir)
            if incomplete_agents:
                primary_incomplete = incomplete_agents[0]
                resume_action = _prompt_resume_action(
                    home_dir,
                    primary_incomplete,
                    io,
                    dry_run=args.dry_run,
                    allow_pick_different=True,
                    extra_incomplete=incomplete_agents[1:],
                )
                if resume_action == "resume":
                    agent = primary_incomplete
                    resuming = True
                elif resume_action == "fresh":
                    if write_files and not args.dry_run:
                        _remove_setup_state(home_dir / ".hermes" / "profiles" / primary_incomplete["slug"])
                    agent = primary_incomplete
                    resuming = False

        if agent is None:
            if not step_0_vps_check(catalog, io, dry_run=args.dry_run):
                return 0

            while True:
                picked = step_1_pick_agent(
                    catalog,
                    io,
                    None,
                    home_dir=home_dir,
                    requested_category=args.category,
                )
                picked_status = get_agent_install_status(home_dir, picked)
                if picked_status == "not_installed":
                    agent = picked
                    break
                if picked_status == "incomplete":
                    resume_action = _prompt_resume_action(
                        home_dir,
                        picked,
                        io,
                        dry_run=args.dry_run,
                        allow_pick_different=False,
                    )
                    if resume_action == "exit":
                        print(dim(f"\n  No changes made. Run the setup command again anytime to finish setting up {picked['title']}.\n"))
                        return 0
                    agent = picked
                    if resume_action == "resume":
                        resuming = True
                    else:
                        if write_files and not args.dry_run:
                            _remove_setup_state(home_dir / ".hermes" / "profiles" / picked["slug"])
                        resuming = False
                    break
                _print_already_installed_notice(picked)
                print(f"  1. Update {picked['title']} safely (recommended, keeps your keys, settings, and history)")
                print("  2. Pick a different agent")
                print("  3. Exit")
                while True:
                    dup_choice = io.ask("  Choose 1, 2, or 3", default="1").strip()
                    if dup_choice in ("1", "2", "3"):
                        break
                    print(yellow("  Please enter 1, 2, or 3."))
                if dup_choice == "1":
                    return _run_safe_upgrade(catalog_dir, picked, home_dir, io, args.dry_run, write_files)
                if dup_choice == "2":
                    continue
                print(dim(f"\n  Kept your current {picked['title']} setup as is.\n"))
                return 0

        existing_profile_dir = home_dir / ".hermes" / "profiles" / agent["slug"]
        existing_env = read_env_file(existing_profile_dir / ".env")
        resume_state = load_setup_state(existing_profile_dir) if resuming else None
        completed_steps = set((resume_state or {}).get("completed_steps") or [])

        saved_lang = (
            (str(resume_state.get("lang") or "").strip() if resume_state else "")
            or existing_env.get("TUIK_AGENT_LANG", "").strip()
            or None
        )
        chosen_lang = step_1b_pick_language(
            io,
            args.lang,
            dry_run=args.dry_run,
            agent=agent,
            resuming=resuming,
            saved_lang=saved_lang,
        )
        hermes_bin = step_2_engine_check(
            agent,
            io,
            home_dir=home_dir,
            dry_run=args.dry_run,
            resuming=resuming,
            resume_state=resume_state,
        )

        # Load any existing keys from previous setup BEFORE staging
        existing_env = read_env_file(existing_profile_dir / ".env")

        if resuming and "files" in completed_steps and (existing_profile_dir / "config.yaml").is_file():
            profile_dir = existing_profile_dir
            print(green(f"  {_sym('✓', '[ok]')} Agent files already set up"))
            if write_files and not args.dry_run:
                if hermes_bin and "engine" not in completed_steps:
                    mark_setup_step(profile_dir, "engine", slug=agent["slug"])
                if args.lang is not None:
                    write_env_atomic(
                        profile_dir / ".env",
                        {"TUIK_AGENT_LANG": chosen_lang},
                        template_path=profile_dir / ".env.example",
                    )
                    mark_setup_step(profile_dir, "language", slug=agent["slug"], lang=chosen_lang)
        else:
            print_step(3, 5, f"Setting up your {agent['title']}")
            profile_dir = stage_isolated_profile(
                catalog_dir=catalog_dir,
                agent=agent,
                home_dir=home_dir,
                lang=chosen_lang,
                dry_run=args.dry_run,
                write_files=write_files,
            )

        # Merge saved keys from existing profile .env (and ~/.tuikbrain/.env if relevant) with env vars
        tb_existing_env = read_env_file(home_dir / ".tuikbrain" / ".env") if agent.get("needs_tuikbrain_engine") else {}
        prefill_env: dict[str, str] = {}
        for k in (
            "OPENROUTER_API_KEY",
            "TREG_TOKEN",
            "ZERNIO_API_KEY",
            "COMPOSIO_API_KEY",
            "CONTEXT_DEV_API_KEY",
        ):
            if os.environ.get(k):
                prefill_env[k] = os.environ[k]
            elif existing_env.get(k):
                prefill_env[k] = existing_env[k]
            elif tb_existing_env.get(k):
                prefill_env[k] = tb_existing_env[k]

        step_4_api_keys(
            agent,
            io,
            profile_dir=profile_dir,
            home_dir=home_dir,
            dry_run=args.dry_run,
            write_files=write_files,
            prefill_env=prefill_env,
            resuming=resuming,
        )

        if agent.get("needs_tuikbrain_engine"):
            if not (resuming and "keys" in completed_steps and (home_dir / "brain").is_dir()):
                _finalize_tuikbrain_vault(io, home_dir=home_dir, dry_run=args.dry_run)

        launch_info = step_5_channel_and_launch(
            agent,
            io,
            catalog_dir=catalog_dir,
            profile_dir=profile_dir,
            home_dir=home_dir,
            hermes_bin=hermes_bin,
            channel_override=args.channel,
            existing_env=read_env_file(profile_dir / ".env"),
            dry_run=args.dry_run,
            write_files=write_files,
            resuming=resuming,
            resume_state=load_setup_state(profile_dir) if resuming else None,
        )

        _print_final_banner(catalog, agent, launch_info)
        return 0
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
