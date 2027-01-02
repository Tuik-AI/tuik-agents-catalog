#!/usr/bin/env python3
"""Fail-closed pre_tool_call security guard for tuik-english-coach-agent.

Runs as a standalone subprocess: reads one JSON payload on stdin and prints a
``{"decision": "allow"|"block"}`` line. Standard library only, so the guard still works
when the agent's venv is broken.

The coach never needs the web, files, a shell, code, scheduling or any media generation,
so the allowlist is deliberately tiny. Image, video and music generation are NOT on it.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys
from typing import Any

PROFILE_DIR = Path(__file__).resolve().parents[1]
MAX_TOOL_CALL_DEPTH = 3

ALLOWED_TOOLS = {
    "tuik_export_file",
    "coach_profile",
    "lingua_add",
    "lingua_due",
    "lingua_grade",
    "lingua_list",
    "lingua_remove",
    "lingua_stats",
    "text_to_speech",
    "skill_view",
    "web_search",
    "web_extract",
    "session_search",
    "tool_search",
    "tool_describe",
    "tool_call",
}

# Named so the refusal is explicit and testable; anything not allowed is blocked anyway.
NEVER_GENERATE = {"image_generate", "video_generate", "image_edit", "generate_image", "generate_video"}

ALLOWED_SKILLS = {
    "learner-setup",
    "cefr-levels",
    "british-and-american",
    "corrections-and-feedback",
    "practice-sessions",
}

SENSITIVE_PATH_RE = re.compile(
    r"(?:/etc/passwd|/etc/shadow|(?:^|[\s\"'=:,;({\[])/etc/|"
    r"(?:~|/(?:root|home/[^/\s\"']+))/\.(?:hermes|ssh|aws|gnupg)|/proc/self|\.env\b|config\.yaml\b|SOUL\.md\b|"
    r"auth\.json\b|state\.db\b|lingua\.db\b|guard-english-coach\.py\b|learner_profile\.json\b|\.\./|\.\.\\)",
    re.IGNORECASE,
)

_SAFE_AUDIO_ROOTS = tuple(
    (PROFILE_DIR / sub).resolve() for sub in ("audio_cache", "cache/audio", "cache/tts", "workspace/audio")
)
_SAFE_AUDIO_EXTS = frozenset({".mp3", ".ogg", ".opus", ".wav", ".m4a", ".flac"})
_TTS_ALLOWED_KEYS = {"text", "output_path", "speed", "instructions"}
_TTS_MAX_CHARS = 3000


def _deny(reason: str) -> None:
    print(json.dumps({"decision": "block", "reason": reason}))
    raise SystemExit(2)


def _allow() -> None:
    print(json.dumps({"decision": "allow"}))
    raise SystemExit(0)


def _check_skill_view(args: dict[str, Any]) -> str | None:
    name = str(args.get("name") or args.get("skill") or "").strip()
    if not name or "/" in name or "\\" in name or ".." in name or name not in ALLOWED_SKILLS:
        return f"Skill '{name}' is not available. Allowed skills: {', '.join(sorted(ALLOWED_SKILLS))}."
    raw_fp = str(args.get("file_path") or args.get("file") or "").strip()
    if raw_fp and (raw_fp.startswith("/") or "\\" in raw_fp or "\x00" in raw_fp or ".." in Path(raw_fp).parts):
        return "Invalid skill file_path."
    return None


def _check_text_to_speech(args: dict[str, Any]) -> str | None:
    extra = set(args) - _TTS_ALLOWED_KEYS
    if extra:
        return f"Parameter(s) not permitted on text_to_speech: {', '.join(sorted(extra))}."
    text = args.get("text")
    if not isinstance(text, str) or not text.strip():
        return "text_to_speech needs non-empty text."
    if len(text) > _TTS_MAX_CHARS:
        return "text_to_speech text is too long."
    out = str(args.get("output_path") or "").strip()
    if out:
        if "\x00" in out or ".." in out.replace("\\", "/").split("/"):
            return "Invalid audio output path."
        path = Path(out)
        if not path.is_absolute() or path.suffix.lower() not in _SAFE_AUDIO_EXTS:
            return "Audio must be saved as an audio file inside the coach audio cache."
        try:
            resolved = path.resolve()
        except OSError:
            return "Audio output path could not be resolved."
        if not any(resolved.is_relative_to(root) for root in _SAFE_AUDIO_ROOTS):
            return "Audio must be saved inside the coach audio cache."
    return None


_ALLOWED_LINGUA_LANGS = frozenset({
    "english", "british", "american", "british-english", "american-english", "en", "en-gb", "en-us",
})


def _check_tool_policy(tool_name: str, args: dict[str, Any]) -> str | None:
    if tool_name == "skill_view":
        return _check_skill_view(args)
    if tool_name == "text_to_speech":
        return _check_text_to_speech(args)
    if tool_name == "coach_profile" and str(args.get("action") or "").strip().lower() == "clear_mistakes" and args.get("confirmed") is not True:
        return "Clearing saved mistakes requires confirmed=true after explicit learner confirmation."
    if tool_name == "lingua_remove" and args.get("confirmed") is not True:
        return "Removing a saved vocabulary card requires confirmed=true after explicit learner confirmation."
    if tool_name == "lingua_add":
        lang = str(args.get("language") or "").strip().lower().replace("_", "-")
        if lang and lang not in _ALLOWED_LINGUA_LANGS:
            return "Only English vocabulary decks are allowed in the English Coach."
    return None


def _validate_single_call(tool_name: str, args: dict[str, Any]) -> str | None:
    if tool_name in NEVER_GENERATE or tool_name.startswith(("image_", "video_")):
        return "This coach never creates images or video."
    if tool_name not in ALLOWED_TOOLS:
        return f"Tool '{tool_name}' is not permitted in the English Coach."
    # Spoken text is ordinary English; output_path is strictly confined by _check_text_to_speech.
    scan = {k: v for k, v in args.items() if not (tool_name == "text_to_speech" and k in {"text", "output_path"})}
    if SENSITIVE_PATH_RE.search(json.dumps(scan, ensure_ascii=False)):
        return "Access to internal configuration or system files is not permitted."
    return _check_tool_policy(tool_name, args)


def _parse_sub_args(item: dict[str, Any]) -> dict[str, Any] | None:
    sub_args = item.get("arguments") or item.get("tool_input") or item.get("args") or {}
    if isinstance(sub_args, str):
        try:
            sub_args = json.loads(sub_args)
        except Exception:
            return None
    return sub_args if isinstance(sub_args, dict) else None


def _validate_call(tool_name: str, args: dict[str, Any], depth: int = 0) -> str | None:
    """Validate one call, recursing into ``tool_call`` batches so nesting cannot bypass checks."""
    if tool_name != "tool_call":
        return _validate_single_call(tool_name, args)
    if depth >= MAX_TOOL_CALL_DEPTH:
        return "Nested tool_call batches are too deep."
    calls = args.get("calls")
    if not isinstance(calls, list) or not calls:
        return "tool_call requires a non-empty calls list."
    for item in calls:
        if not isinstance(item, dict):
            return "Invalid entry in tool_call.calls."
        sub_name = str(item.get("name") or "").strip()
        if not sub_name:
            return "Every tool_call entry must name a tool."
        sub_args = _parse_sub_args(item)
        if sub_args is None:
            return f"Malformed arguments for tool_call entry '{sub_name}'."
        error = _validate_call(sub_name, sub_args, depth + 1)
        if error:
            return error
    return None


def _parse_payload(raw: str) -> tuple[str, dict[str, Any]]:
    payload = json.loads(raw) if raw.strip() else {}
    if not isinstance(payload, dict):
        raise ValueError("payload must be an object")
    tool_name = str(payload.get("tool_name") or payload.get("name") or "").strip()
    args = (
        payload.get("tool_input")
        or payload.get("arguments")
        or payload.get("tool_args")
        or payload.get("input")
        or payload.get("args")
        or {}
    )
    if isinstance(args, str):
        args = json.loads(args) if args.strip() else {}
    if not isinstance(args, dict):
        raise ValueError("tool arguments must be an object")
    return tool_name, args


def main() -> None:
    try:
        tool_name, args = _parse_payload(sys.stdin.read())
    except Exception:
        _deny("Malformed hook input.")
        return
    error = _validate_call(tool_name, args)
    if error:
        _deny(error)
        return
    _allow()


if __name__ == "__main__":
    main()
