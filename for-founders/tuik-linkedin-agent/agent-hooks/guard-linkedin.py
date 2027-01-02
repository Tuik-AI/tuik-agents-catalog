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
    is_system_cron,
    normalize_mode,
    queue_pending_confirmation,
    read_approval_gate,
)

PROFILE_DIR = Path(os.environ.get("LINKEDIN_AGENT_PROFILE_DIR") or Path(__file__).resolve().parents[1]).resolve()
ALLOWED_TOOLS = {
    "tuik_export_file",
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
    profile_dir = _active_profile_dir()
    chat_id = extract_chat_id(payload)
    gate = read_approval_gate(profile_dir, chat_id=chat_id)
    approved, reason = evaluate_live_approval(gate, str(args.get("content") or ""))
    if not approved:
        block(_GATE_REASONS.get(reason, "BLOCKED: Live publishing is not approved for this exact draft."))
    # One tap authorizes exactly one live publish/schedule call.
    consume_live_approval(profile_dir, chat_id=chat_id)


def _active_profile_dir() -> Path:
    override = os.environ.get("LINKEDIN_AGENT_PROFILE_DIR", "").strip()
    if override:
        return Path(override).resolve()
    return PROFILE_DIR


def _load_local_drafts(profile_dir: Path) -> list[dict[str, Any]]:
    drafts_file = profile_dir / "workspace" / "drafts.json"
    if not drafts_file.is_file():
        return []
    try:
        raw = json.loads(drafts_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    drafts = raw.get("drafts") if isinstance(raw, dict) else []
    return [d for d in (drafts or []) if isinstance(d, dict)]


def _match_draft_by_id(drafts: list[dict[str, Any]], draft_id: str) -> tuple[str, str] | None:
    if not draft_id:
        return None
    for draft in drafts:
        if str(draft.get("id") or "") == draft_id:
            return draft_id, str(draft.get("title") or draft_id)
    return None


def _match_draft_by_query(drafts: list[dict[str, Any]], draft_id: str, query: str) -> tuple[str, str]:
    q_low = query.lower()
    exact = [d for d in drafts if str(d.get("title") or "").strip().lower() == q_low]
    matches = exact or [
        d
        for d in drafts
        if q_low in str(d.get("title") or "").lower() or q_low in str(d.get("content") or "").lower()
    ]
    if len(matches) == 1:
        return str(matches[0].get("id") or draft_id), str(matches[0].get("title") or query)
    if len(matches) > 1:
        titles = ", ".join(str(m.get("title") or "Untitled") for m in matches[:5])
        block(f"Multiple saved drafts match '{query}' ({titles}). Ask the user which exact draft to delete.")
    block(f"No saved draft matched '{query}'.")


def _resolve_draft_delete_target(profile_dir: Path, draft_id: str, query: str) -> tuple[str, str]:
    drafts = _load_local_drafts(profile_dir)
    if not drafts:
        return draft_id, query or draft_id
    by_id = _match_draft_by_id(drafts, draft_id)
    if by_id is not None:
        return by_id
    if query:
        return _match_draft_by_query(drafts, draft_id, query)
    return draft_id, query or draft_id


def _load_cron_jobs(profile_dir: Path) -> list[dict[str, Any]]:
    cron_file = profile_dir / "cron" / "jobs.json"
    if not cron_file.is_file():
        return []
    try:
        raw = json.loads(cron_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    jobs = raw.get("jobs") if isinstance(raw, dict) else []
    return [j for j in (jobs or []) if isinstance(j, dict)]


def _queue_and_block(
    *,
    profile_dir: Path,
    kind: str,
    summary: str,
    args: dict[str, Any],
    chat_id: str,
    block_message: str,
) -> None:
    queue_pending_confirmation(
        profile_dir,
        kind=kind,
        summary=summary,
        args=args,
        chat_id=chat_id,
    )
    block(block_message)


def _confirm_cancel_post(profile_dir: Path, args: dict[str, Any], payload: dict[str, Any], chat_id: str) -> None:
    if is_cron_execution(payload):
        block("BLOCKED: Reminders cannot cancel scheduled LinkedIn posts.")
    post_id = str(args.get("post_id") or "").strip()
    if not post_id:
        block("Provide the scheduled post ID to cancel.")
    _queue_and_block(
        profile_dir=profile_dir,
        kind="cancel_post",
        summary=f"Cancel scheduled LinkedIn post ({post_id})",
        args={"post_id": post_id},
        chat_id=chat_id,
        block_message=(
            "APPROVAL_BUTTON_REQUIRED: A Cancel/Approve confirmation button has been queued to cancel "
            "this scheduled LinkedIn post. Stop calling destructive tools now, do NOT ask for typed confirmation, "
            "and briefly ask the user to tap Cancel or Approve below."
        ),
    )


def _confirm_voice_reset(profile_dir: Path, args: dict[str, Any], payload: dict[str, Any], chat_id: str) -> None:
    if is_cron_execution(payload):
        block("BLOCKED: Reminders cannot reset saved writing style.")
    clear_examples = bool(args.get("clear_examples", True))
    clear_profile = bool(args.get("clear_profile", False))
    clear_negative = bool(args.get("clear_negative_examples", False))
    if not (clear_examples or clear_profile or clear_negative):
        clear_examples = True
    parts = [
        label
        for enabled, label in (
            (clear_examples, "saved example posts"),
            (clear_negative, "anti-examples"),
            (clear_profile, "voice profile"),
        )
        if enabled
    ]
    scope_desc = ", ".join(parts)
    _queue_and_block(
        profile_dir=profile_dir,
        kind="voice_reset",
        summary=f"Reset writing style ({scope_desc})",
        args={
            "clear_examples": clear_examples,
            "clear_profile": clear_profile,
            "clear_negative_examples": clear_negative,
        },
        chat_id=chat_id,
        block_message=(
            f"APPROVAL_BUTTON_REQUIRED: A Cancel/Approve confirmation button has been queued to clear {scope_desc}. "
            "Stop calling destructive tools now, do NOT ask for typed confirmation, "
            "briefly list what will be cleared, and ask the user to tap Cancel or Approve below."
        ),
    )


def _confirm_draft_delete(profile_dir: Path, args: dict[str, Any], payload: dict[str, Any], chat_id: str) -> None:
    if is_cron_execution(payload):
        block("BLOCKED: Reminders cannot delete saved drafts.")
    draft_id = str(args.get("draft_id") or "").strip()
    query = str(args.get("title_or_query") or args.get("title") or "").strip()
    if not draft_id and query.lower() in {"", "all", "*", "everything", "all drafts"}:
        block("Specify a single draft title or ID to delete; bulk draft wipes are not permitted.")
    resolved_id, resolved_title = _resolve_draft_delete_target(profile_dir, draft_id, query)
    _queue_and_block(
        profile_dir=profile_dir,
        kind="draft_delete",
        summary=f"Delete saved draft '{resolved_title}'",
        args={"draft_id": resolved_id, "title_or_query": query, "title": resolved_title},
        chat_id=chat_id,
        block_message=(
            f"APPROVAL_BUTTON_REQUIRED: A Cancel/Approve confirmation button has been queued to delete "
            f"the draft '{resolved_title}'. Stop calling destructive tools now, do NOT ask for typed confirmation, "
            "and ask the user to tap Cancel or Approve below."
        ),
    )


def _confirm_reminder_delete(
    profile_dir: Path,
    tool_name: str,
    args: dict[str, Any],
    payload: dict[str, Any],
    chat_id: str,
) -> None:
    action = str(args.get("action") or "").strip().lower()
    if tool_name != "remove_cronjob" and action not in {"remove", "delete"}:
        return
    if is_cron_execution(payload):
        block("BLOCKED: Reminders cannot remove reminders.")
    job_id = str(args.get("job_id") or args.get("id") or "").strip()
    if not job_id:
        block("Specify which reminder to remove, or direct the user to /reminders.")
    jobs = _load_cron_jobs(profile_dir)
    target = next((j for j in jobs if str(j.get("id") or "") == job_id), None)
    if target is not None and is_system_cron(target):
        block("Built-in system schedules cannot be modified.")
    name = str((target or {}).get("name") or "Posting reminder").strip()
    _queue_and_block(
        profile_dir=profile_dir,
        kind="reminder_delete",
        summary=f"Remove reminder '{name}'",
        args={"job_id": job_id, "name": name, "from_reminders_ui": False},
        chat_id=chat_id,
        block_message=(
            f"APPROVAL_BUTTON_REQUIRED: A Cancel/Approve confirmation button has been queued to remove "
            f"the reminder '{name}'. Stop calling reminder removal tools now, do NOT ask for typed confirmation, "
            "and ask the user to tap Cancel or Approve below."
        ),
    )


_CONFIRM_HANDLERS = {
    "linkedin_zernio_cancel_post": _confirm_cancel_post,
    "linkedin_voice_reset": _confirm_voice_reset,
    "linkedin_draft_delete": _confirm_draft_delete,
}


def _check_confirmed_actions(tool_name: str, args: dict[str, Any], payload: dict[str, Any]) -> None:
    profile_dir = _active_profile_dir()
    chat_id = extract_chat_id(payload)
    handler = _CONFIRM_HANDLERS.get(tool_name)
    if handler is not None:
        handler(profile_dir, args, payload, chat_id)
        return
    if tool_name == "clarify":
        raw_qs = args.get("questions")
        qs: list[Any] = raw_qs if isinstance(raw_qs, list) else []
        q_text = " ".join(str(q.get("question") or "") for q in qs if isinstance(q, dict)).lower()
        has_empty_choices = any(isinstance(q, dict) and not (q.get("choices") or []) for q in qs)
        if has_empty_choices or any(k in q_text for k in ("reminder", "schedule", "cron", "remove", "delete")):
            block(
                "BLOCKED: Do not use buttonless clarify() for reminder removals or confirmations. "
                "Call cronjob_manage(action='remove', job_id=...) directly so Cancel/Approve buttons appear."
            )
    if tool_name in {"remove_cronjob", "cronjob_manage", "cronjob"}:
        _confirm_reminder_delete(profile_dir, tool_name, args, payload, chat_id)


def _parse_args(payload: dict[str, Any]) -> dict[str, Any]:
    raw: Any = None
    for key in ("tool_input", "arguments", "tool_args", "input"):
        candidate = payload.get(key)
        if candidate not in (None, "", {}):
            raw = candidate
            break
    if raw is None:
        return {}
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            block("Malformed tool invocation arguments.")
    if not isinstance(raw, dict):
        block("Malformed tool invocation arguments.")
    return raw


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
    _check_confirmed_actions(tool_name, args, payload)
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
