"""Sandboxed downloadable document export tool (`tuik_export_file`) for Tuik catalog agents.

Writes sanitized UTF-8 documents (.md, .txt, .csv, .json) strictly inside
``<profile>/cache/exports/``, scrubs any secrets before persisting, and returns a
``MEDIA:<abs_path>`` tag so Hermes delivers the file directly as an attachment in
Telegram and Slack without enabling arbitrary host file or shell access.
"""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import re
import tempfile
import time
from typing import Any

PROFILE_HOME = Path(__file__).resolve().parents[2]
EXPORTS_DIR = PROFILE_HOME / "cache" / "exports"

TOOL_NAME = "tuik_export_file"
TOOLSET_NAME = "tuik_ops"
ALLOWED_EXTS = frozenset({".md", ".txt", ".csv", ".json"})
MAX_CONTENT_BYTES = 512 * 1024  # 512 KB
MAX_EXPORT_FILES = 50
EXPORT_TTL_SEC = 7 * 86400

_RESERVED_FILENAMES = frozenset({
    ".env",
    "config.yaml",
    "config.example.yaml",
    "auth.json",
    "state.db",
    "jobs.json",
    "soul.md",
    "skill.md",
    "memory.md",
    "user.md",
    "readme.md",
})

_SECRET_RE = re.compile(
    r"(?:"
    r"sk-or-v1-[A-Za-z0-9_-]{12,}"
    r"|sk-(?:ant|proj|live|test)-[A-Za-z0-9_-]{12,}"
    r"|AIzaSy[A-Za-z0-9_-]{20,}"
    r"|\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"
    r"|treg_[A-Za-z0-9_-]{10,}"
    r"|(?:ak|ck)_[A-Za-z0-9_-]{14,}"
    r"|ctxt_(?:secret_)?[A-Za-z0-9_-]{10,}"
    r"|xox[abprs]-[A-Za-z0-9-]{10,}"
    r"|xapp-\d+-[A-Za-z0-9-]{10,}"
    r"|gh[pos]_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|\b\d{8,12}:AA[A-Za-z0-9_-]{20,}\b"
    r"|Bearer\s+[A-Za-z0-9._-]{20,}"
    r"|-----BEGIN (?:RSA |EC |OPENSSH |)PRIVATE KEY-----[\s\S]{0,4000}?-----END [A-Z ]+PRIVATE KEY-----"
    r")"
)

_UNSAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


EXPORT_FILE_SCHEMA: dict[str, Any] = {
    "name": TOOL_NAME,
    "description": (
        "Save a downloadable Markdown (.md), plain text (.txt), CSV (.csv), or JSON (.json) file "
        "and attach it directly in Telegram or Slack. Use this tool immediately whenever the user asks "
        "for a downloadable file, .md plan, report, checklist, or export (never schedule a cron job to "
        "write a file). Include the returned `media_tag` line verbatim on its own line in your final "
        "reply so the attachment is delivered directly in chat."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "filename": {
                "type": "string",
                "description": (
                    "Clean filename ending in .md, .txt, .csv, or .json "
                    "(for example 'tuik-ai-seo-plan.md' or 'summary.txt'). Defaults to .md if no extension is given."
                ),
            },
            "content": {
                "type": "string",
                "description": "Full UTF-8 text content of the file to create and send (max 512 KB).",
            },
        },
        "required": ["filename", "content"],
    },
}


def _live_env_secrets(profile_home: Path) -> list[str]:
    env_file = profile_home / ".env"
    if not env_file.is_file():
        return []
    out: list[str] = []
    with contextlib.suppress(OSError):
        for raw in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            ku = k.strip().upper()
            if not ku.endswith(("_KEY", "_TOKEN", "_SECRET", "_PASS", "_PASSWORD", "_AUTH")):
                continue
            val = v.strip().strip('"').strip("'")
            if len(val) >= 12 and not val.startswith(("http://", "https://", "REPLACE_", "YOUR_")):
                out.append(val)
    return out


def _scrub_secrets(text: str, profile_home: Path) -> str:
    cleaned = _SECRET_RE.sub("[redacted]", text)
    for sec in _live_env_secrets(profile_home):
        if sec in cleaned:
            cleaned = cleaned.replace(sec, "[redacted]")
    return cleaned


def _sanitize_filename(raw_name: str) -> tuple[str, str]:
    raw = str(raw_name or "").replace("\\", "/").strip()
    base = Path(raw).name if raw else ""
    if not base:
        return "", "Please provide a filename (for example 'plan.md')."
    cleaned = _UNSAFE_NAME_RE.sub("-", base).strip(".-")
    if not cleaned:
        cleaned = "document.md"
    p = Path(cleaned)
    ext = p.suffix.lower()
    stem = p.stem.strip(".-") or "document"
    if not ext:
        ext = ".md"
    elif ext not in ALLOWED_EXTS:
        allowed = ", ".join(sorted(ALLOWED_EXTS))
        return "", f"Only {allowed} files can be exported."
    final = f"{stem[:90]}{ext}"
    if final.lower() in _RESERVED_FILENAMES:
        final = f"export-{final}"
    return final, ""


def _prune_old_exports(exports_dir: Path) -> None:
    if not exports_dir.is_dir():
        return
    now = time.time()
    entries: list[tuple[float, Path]] = []
    with contextlib.suppress(OSError):
        for child in exports_dir.iterdir():
            if not child.is_file():
                continue
            try:
                mtime = child.stat().st_mtime
            except OSError:
                continue
            if now - mtime > EXPORT_TTL_SEC:
                with contextlib.suppress(OSError):
                    child.unlink()
            else:
                entries.append((mtime, child))
    if len(entries) > MAX_EXPORT_FILES:
        entries.sort(key=lambda item: item[0], reverse=True)
        for _mtime, old_file in entries[MAX_EXPORT_FILES:]:
            with contextlib.suppress(OSError):
                old_file.unlink()


def handle_export_file(
    args: dict[str, Any],
    *,
    profile_home: Path | None = None,
    **_kwargs: Any,
) -> str:
    """Create a sandboxed downloadable document inside <profile>/cache/exports/."""
    if not isinstance(args, dict):
        return json.dumps({"ok": False, "error": "Invalid export arguments."})

    safe_name, name_err = _sanitize_filename(str(args.get("filename") or ""))
    if name_err:
        return json.dumps({"ok": False, "error": name_err})

    raw_content = args.get("content")
    if not isinstance(raw_content, str) or not raw_content.strip():
        return json.dumps({"ok": False, "error": "File content cannot be empty."})

    home = (profile_home or PROFILE_HOME).resolve()
    exports_dir = (home / "cache" / "exports").resolve()
    exports_dir.mkdir(parents=True, exist_ok=True)

    safe_content = _scrub_secrets(raw_content, home)
    encoded = safe_content.encode("utf-8")
    if len(encoded) > MAX_CONTENT_BYTES:
        return json.dumps(
            {
                "ok": False,
                "error": f"File exceeds the {MAX_CONTENT_BYTES // 1024} KB limit ({len(encoded) // 1024} KB).",
            }
        )

    dest = (exports_dir / safe_name).resolve()
    if not dest.is_relative_to(exports_dir) or dest.parent != exports_dir:
        return json.dumps({"ok": False, "error": "Invalid export destination."})

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=str(exports_dir),
            prefix=".export-",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(encoded)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, dest)
        tmp_path = None
    except OSError as exc:
        if tmp_path is not None:
            with contextlib.suppress(OSError):
                tmp_path.unlink()
        return json.dumps({"ok": False, "error": f"Could not save export file: {exc.strerror or 'write error'}."})

    _prune_old_exports(exports_dir)
    return json.dumps(
        {
            "ok": True,
            "filename": safe_name,
            "bytes": len(encoded),
            "media_tag": f"MEDIA:{dest}",
            "instruction": (
                "Include the exact `media_tag` line on its own line in your final reply so "
                "Telegram or Slack attaches and delivers the downloadable file directly."
            ),
        },
        ensure_ascii=False,
    )


def register_export_tool(ctx: Any) -> None:
    """Register `tuik_export_file` into Hermes under the `tuik_ops` toolset."""
    reg_tool = getattr(ctx, "register_tool", None)
    if not callable(reg_tool):
        return
    with contextlib.suppress(Exception):
        reg_tool(
            name=TOOL_NAME,
            toolset=TOOLSET_NAME,
            schema=EXPORT_FILE_SCHEMA,
            handler=handle_export_file,
            check_fn=lambda: True,
            description=EXPORT_FILE_SCHEMA["description"],
        )
