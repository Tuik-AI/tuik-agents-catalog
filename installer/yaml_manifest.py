"""Pure-stdlib block YAML parser for Slack 1-click app manifest URLs."""

from __future__ import annotations

import json
import re
import urllib.parse
from pathlib import Path
from typing import Any

_YAML_LITERALS: dict[str, Any] = {"true": True, "false": False, "null": None, "~": None}


def _parse_yaml_scalar(raw: str) -> Any:
    s = raw.strip()
    if not s:
        return ""
    if s.startswith('"') and s.endswith('"'):
        try:
            return json.loads(s)
        except json.JSONDecodeError:
            return s[1:-1]
    if s.startswith("'") and s.endswith("'"):
        return s[1:-1].replace("''", "'")
    low = s.lower()
    if low in _YAML_LITERALS:
        return _YAML_LITERALS[low]
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if re.fullmatch(r"-?\d+\.\d+", s):
        return float(s)
    return s


def _is_colon_separator(text: str, idx: int) -> bool:
    return idx + 1 == len(text) or text[idx + 1] in (" ", "\t")


def _split_yaml_key_val(text: str) -> tuple[str, str] | None:
    quote_char = ""
    escaped = False
    for idx, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and quote_char == '"':
            escaped = True
            continue
        if ch in ("'", '"') and (not quote_char or quote_char == ch):
            quote_char = "" if quote_char else ch
        elif ch == ":" and not quote_char and _is_colon_separator(text, idx):
            return text[:idx].strip(), text[idx + 1 :].strip()
    return None


def _parse_list_item(tokens: list[tuple[int, str]], index: int, ind: int, rest: str) -> tuple[Any, int]:
    if not rest:
        return _parse_block(tokens, index, ind + 1)
    kv = _split_yaml_key_val(rest)
    if kv is None:
        return _parse_yaml_scalar(rest), index

    item_dict: dict[str, Any] = {}
    key, val = kv
    if val:
        item_dict[key] = _parse_yaml_scalar(val)
    else:
        item_dict[key], index = _parse_block(tokens, index, ind + 2)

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
            item_dict[sk], index = _parse_block(tokens, index, sub_ind + 1)
    return item_dict, index


def _parse_list_block(tokens: list[tuple[int, str]], index: int, min_indent: int, first_indent: int) -> tuple[list[Any], int]:
    items: list[Any] = []
    while index < len(tokens):
        ind, content = tokens[index]
        if ind < min_indent or ind != first_indent or not (content.startswith("- ") or content == "-"):
            break
        rest = content[2:].strip() if content.startswith("- ") else ""
        item, index = _parse_list_item(tokens, index + 1, ind, rest)
        items.append(item)
    return items, index


def _parse_mapping_block(tokens: list[tuple[int, str]], index: int, min_indent: int, first_indent: int) -> tuple[dict[str, Any], int]:
    mapping: dict[str, Any] = {}
    while index < len(tokens):
        ind, content = tokens[index]
        if ind < min_indent or ind != first_indent:
            break
        kv = _split_yaml_key_val(content)
        if kv is None:
            break
        key, val = kv
        index += 1
        if val:
            mapping[key] = _parse_yaml_scalar(val)
        elif index < len(tokens) and tokens[index][0] > ind:
            mapping[key], index = _parse_block(tokens, index, ind + 1)
        else:
            mapping[key] = None
    return mapping, index


def _parse_block(tokens: list[tuple[int, str]], index: int, min_indent: int) -> tuple[Any, int]:
    if index >= len(tokens):
        return {}, index
    first_indent, first_content = tokens[index]
    if first_content.startswith("- ") or first_content == "-":
        return _parse_list_block(tokens, index, min_indent, first_indent)
    return _parse_mapping_block(tokens, index, min_indent, first_indent)


def parse_simple_yaml(text: str) -> Any:
    """Parse block-style YAML manifests (mappings + lists) using stdlib only."""
    tokens = [
        (len(raw_line) - len(raw_line.lstrip(" ")), raw_line.strip())
        for raw_line in text.splitlines()
        if raw_line.strip() and not raw_line.lstrip().startswith("#")
    ]
    parsed, _ = _parse_block(tokens, 0, 0)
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
    except (OSError, ValueError, TypeError):
        return None
