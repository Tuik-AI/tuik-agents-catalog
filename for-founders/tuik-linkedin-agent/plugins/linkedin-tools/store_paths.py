"""Workspace paths and JSON persistence primitives for the LinkedIn agent store."""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import re
import threading
from typing import Any

from li_rules import strip_quote_block

MAX_STYLE_EXAMPLES = 4
MAX_NEGATIVE_EXAMPLES = 2
MAX_DRAFTS = 40
MAX_STORY_ENTRIES = 60


def profile_root() -> Path:
    override = os.environ.get("LINKEDIN_AGENT_PROFILE_DIR", "").strip()
    if override:
        return Path(override).resolve()
    return Path(__file__).resolve().parents[2]


def workspace_dir() -> Path:
    d = profile_root() / "workspace"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, indent=2, ensure_ascii=False))
            fh.flush()
            os.fsync(fh.fileno())
        tmp.replace(path)
    except OSError:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        raise


def _now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _norm_draft_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip()).lower()


def _voice_path() -> Path:
    return workspace_dir() / "voice-profile.json"


def _story_path() -> Path:
    return workspace_dir() / "story-bank.json"


def _drafts_path() -> Path:
    return workspace_dir() / "drafts.json"


def _approval_gate_path() -> Path:
    return workspace_dir() / "approval_gate.json"


__all__ = [
    "MAX_DRAFTS",
    "MAX_NEGATIVE_EXAMPLES",
    "MAX_STORY_ENTRIES",
    "MAX_STYLE_EXAMPLES",
    "_approval_gate_path",
    "_drafts_path",
    "_norm_draft_text",
    "_now_iso",
    "_read_json",
    "_story_path",
    "_strip_telegram_quote_block",
    "_voice_path",
    "_write_json",
    "profile_root",
    "workspace_dir",
]

_strip_telegram_quote_block = strip_quote_block
