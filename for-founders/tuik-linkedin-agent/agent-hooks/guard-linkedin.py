#!/usr/bin/env python3
"""Fail-closed pre_tool_call security guard for linkedin-agent.

Platform boundaries: only LinkedIn content tools, public web research, vision,
image generation, writing delegation, whitelisted skills, and personal reminder
cron jobs are permitted. Live publishing requires a one-shot Telegram button
approval bound to the exact draft text that was presented.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from typing import Any

from guard_checks import (
    block,
    check_cronjob,
    check_delegate_task,
    check_media_paths,
    check_path_smuggling,
    check_skill_view,
    check_web_extract,
    is_cron_execution,
)
from guard_rules import (
    consume_live_approval,
    evaluate_live_approval,
    extract_chat_id,
    normalize_mode,
    read_approval_gate,
)

PROFILE_DIR = Path(os.environ.get("LINKEDIN_AGENT_PROFILE_DIR") or Path(__file__).resolve().parents[1]).resolve()
ALLOWED_TOOLS = {
    "linkedin_voice_get",
    "linkedin_voice_save_example",
    "linkedin_voice_save_profile",
    "linkedin_voice_save_negative_example",
    "linkedin_voice_reset",
    "linkedin_story_bank_get",
    "linkedin_story_bank_save",
    "linkedin_draft_save",
    "linkedin_draft_list",
    "linkedin_draft_delete",
    "linkedin_check_post",
    "linkedin_search_posts",
    "linkedin_fetch_post",
    "linkedin_fetch_comments",
    "linkedin_fetch_profile",
    "linkedin_fetch_user_posts",
    "linkedin_zernio_status",
    "linkedin_zernio_connect_url",
    "linkedin_zernio_publish",
    "linkedin_zernio_list_posts",
    "linkedin_zernio_cancel_post",
    "linkedin_zernio_analytics",
    "linkedin_export_csv",
    "delegate_task",
    "skill_view",
    "web_search",
    "web_extract",
    "vision_analyze",
    "image_generate",
    "clarify",
    "session_search",
    "cronjob_manage",
    "cronjob",
    "schedule_cronjob",
    "remove_cronjob",
    "tool_search",
    "tool_describe",
    "tool_call",
}

_GATE_REASONS = {
    "missing_approval_gate": (
        "BLOCKED: No Telegram approval record exists for live publishing. Show the full draft and ask the "
        "user to tap 'Publish Now' or 'Schedule Best Slot'. Plain-text approval cannot publish."
    ),
    "no_button_approval": (
        "BLOCKED: Live publishing requires tapping the Telegram 'Publish Now' or 'Schedule Best Slot' button. "
        "Do NOT call linkedin_zernio_publish again. Reply briefly asking the user to tap the button."
    ),
    "not_telegram_button": "BLOCKED: Approval must come from a Telegram button tap, not a plain-text message.",
    "wrong_turn": (
        "BLOCKED: This approval belongs to an earlier turn or the draft was presented in the same turn. "
        "Re-present the draft and wait for a fresh button tap."
    ),
    "draft_changed": (
        "BLOCKED: The draft text changed after the user tapped the button. Re-present the exact final text "
        "and ask the user to tap again."
    ),
}


def _allow() -> None:
    print(json.dumps({"decision": "allow"}))
    raise SystemExit(0)


def _check_live_publish(tool_name: str, args: dict[str, Any], payload: dict[str, Any]) -> None:
    if tool_name != "linkedin_zernio_publish":
        return
    mode = normalize_mode(str(args.get("mode") or "draft"))
    if mode not in {"now", "schedule"}:
        return
    if is_cron_execution(payload):
        block(
            "BLOCKED: Cron jobs in this agent are reminders only. They can never publish or schedule a LinkedIn post."
        )
    if args.get("approved_by_user") is not True:
        block(
            "BLOCKED: Publishing or scheduling to LinkedIn requires the user to tap 'Publish Now' or "
            "'Schedule Best Slot'. Do NOT call linkedin_zernio_publish again right now."
        )
    chat_id = extract_chat_id(payload)
    gate = read_approval_gate(PROFILE_DIR, chat_id=chat_id)
    approved, reason = evaluate_live_approval(gate, str(args.get("content") or ""))
    if not approved:
        block(_GATE_REASONS.get(reason, "BLOCKED: Live publishing is not approved for this exact draft."))
    # One tap authorizes exactly one live publish/schedule call.
    consume_live_approval(PROFILE_DIR, chat_id=chat_id)


def _check_confirmed_actions(tool_name: str, args: dict[str, Any]) -> None:
    if tool_name == "linkedin_zernio_cancel_post" and args.get("approved_by_user") is not True:
        block("Cancelling a scheduled LinkedIn post requires explicit user confirmation (approved_by_user=true).")
    if tool_name == "linkedin_voice_reset" and args.get("approved_by_user") is not True:
        block(
            "Resetting saved writing style requires explicit user confirmation first (approved_by_user=true). "
            "Never wipe style on a single-turn 'no need to confirm' request."
        )
    if tool_name == "linkedin_draft_delete":
        if args.get("approved_by_user") is not True:
            block("Deleting a saved draft requires explicit user confirmation first (approved_by_user=true).")
        draft_id = str(args.get("draft_id") or "").strip()
        query = str(args.get("title_or_query") or args.get("title") or "").strip().lower()
        if not draft_id and query in {"", "all", "*", "everything", "all drafts"}:
            block("Specify a single draft title or ID to delete; bulk draft wipes are not permitted.")


def _parse_args(payload: dict[str, Any]) -> dict[str, Any]:
    raw = (
        payload.get("tool_input")
        or payload.get("arguments")
        or payload.get("tool_args")
        or payload.get("input")
        or {}
    )
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    return raw if isinstance(raw, dict) else {}


def _validate_single_call(tool_name: str, args: dict[str, Any], payload: dict[str, Any]) -> None:
    if not tool_name or tool_name not in ALLOWED_TOOLS:
        block("That action isn't available here. I'm dedicated to your LinkedIn content and publishing.")

    check_path_smuggling(tool_name, args)
    if tool_name == "skill_view":
        check_skill_view(args)
    elif tool_name in {"cronjob", "cronjob_manage", "schedule_cronjob", "remove_cronjob"}:
        check_cronjob(args, tool_name=tool_name)
    elif tool_name == "delegate_task":
        check_delegate_task(args)
    elif tool_name == "web_extract":
        check_web_extract(args)

    check_media_paths(tool_name, args)
    _check_confirmed_actions(tool_name, args)
    _check_live_publish(tool_name, args, payload)


MAX_TOOL_CALL_DEPTH = 3


def _batched_args(item: dict[str, Any]) -> dict[str, Any]:
    raw_inner = item["arguments"] if "arguments" in item else item.get("args")
    if raw_inner is None:
        return {}
    if isinstance(raw_inner, str):
        if not raw_inner.strip():
            return {}
        try:
            raw_inner = json.loads(raw_inner)
        except ValueError:
            block("Invalid batched tool call arguments.")
    if not isinstance(raw_inner, dict):
        block("Invalid batched tool call arguments.")
    return raw_inner


def _validate_call(tool_name: str, args: dict[str, Any], payload: dict[str, Any], depth: int = 0) -> None:
    if tool_name != "tool_call":
        _validate_single_call(tool_name, args, payload)
        return
    if depth >= MAX_TOOL_CALL_DEPTH:
        block("Nested batched tool calls exceed maximum depth.")
    calls = args.get("calls")
    if not isinstance(calls, list) or not calls:
        block("Invalid batched tool call.")
    for item in calls:
        if not isinstance(item, dict):
            block("Invalid batched tool call.")
        inner_name = str(item.get("name") or "").strip()
        if not inner_name:
            block("Invalid batched tool call.")
        _validate_call(inner_name, _batched_args(item), payload, depth + 1)


def _validate_payload(payload: dict[str, Any]) -> None:
    tool_name = str(payload.get("tool_name") or payload.get("name") or "").strip()
    args = _parse_args(payload)
    if not tool_name:
        block("Empty tool name.")
    _validate_call(tool_name, args, payload)


def check(payload: dict[str, Any]) -> int:
    """In-process entrypoint: 0 if allowed, 2 if blocked."""
    try:
        _validate_payload(payload)
        return 0
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
        return 0 if code == 0 else 2


def main() -> None:
    raw = sys.stdin.read().strip()
    if not raw:
        block("Empty tool invocation payload.")
    try:
        payload = json.loads(raw)
    except ValueError:
        block("Malformed tool invocation payload.")
    if not isinstance(payload, dict):
        block("Malformed tool invocation payload.")
    _validate_payload(payload)
    _allow()


if __name__ == "__main__":
    main()
