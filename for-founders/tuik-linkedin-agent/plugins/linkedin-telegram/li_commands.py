"""Slash commands: /style, /drafts, /connect, /ideas, /reminders."""

from __future__ import annotations

import asyncio
from typing import Any

from li_config import profile_dir
from li_crons import format_reminders_message, list_user_reminders, mutate_user_reminder
import li_i18n
from li_rules import queue_pending_confirmation
import li_state as rt
import store
import zernio_client


async def cmd_style(_raw_args: str) -> str:
    state = await asyncio.to_thread(store.get_voice_state)
    examples = state.get("examples") or []
    negative_examples = state.get("negative_examples") or []
    profile = state.get("profile") or {}
    lines = [
        li_i18n.t(
            "style_header",
            ex_count=len(examples),
            max_ex=state["max_examples"],
            neg_count=len(negative_examples),
            max_neg=state.get("max_negative_examples", 2),
        )
    ]
    if profile.get("filled"):
        if profile.get("author_name"):
            lines.append(
                li_i18n.t(
                    "style_voice_line",
                    author_name=profile["author_name"],
                    kind=profile.get("brand_or_personal", "personal"),
                )
            )
        if profile.get("tone_summary"):
            lines.append(li_i18n.t("style_tone_line", tone=profile["tone_summary"]))
        if profile.get("target_audience"):
            lines.append(li_i18n.t("style_audience_line", audience=profile["target_audience"]))
        if profile.get("content_pillars"):
            lines.append(li_i18n.t("style_pillars_line", pillars=", ".join(profile["content_pillars"][:5])))
        lines.append("")
    lines.extend(_style_example_lines(state, examples))
    if negative_examples:
        lines.append(li_i18n.t("style_anti_heading"))
        for negative in negative_examples:
            why = f": {negative['reason']}" if negative.get("reason") else ""
            lines.append(f"{negative['slot']}. **{negative['title']}**{why}")
    else:
        lines.append(li_i18n.t("style_anti_empty"))
    return "\n".join(lines)


def _style_example_lines(state: dict[str, Any], examples: list[dict[str, Any]]) -> list[str]:
    if not examples:
        return [li_i18n.t("style_empty")]
    lines = [li_i18n.t("style_examples_heading")]
    for example in examples:
        lines.append(
            li_i18n.t(
                "style_example_item",
                slot=example["slot"],
                title=example["title"],
                kind=example["kind"],
                words=example["word_count"],
            )
        )
    if len(examples) < state["max_examples"]:
        remaining = state["max_examples"] - len(examples)
        lines.append(li_i18n.t("style_examples_remaining", remaining=remaining))
    else:
        lines.append(li_i18n.t("style_examples_full"))
    return lines


def _draft_status_badge(draft: dict[str, Any]) -> str:
    status = str(draft.get("status") or "draft").lower()
    if status == "published" or draft.get("published"):
        return li_i18n.t("draft_badge_published")
    if status == "scheduled":
        return li_i18n.t("draft_badge_scheduled")
    return li_i18n.t("draft_badge_draft")


async def cmd_drafts(_raw_args: str) -> str:
    local = await asyncio.to_thread(store.list_drafts, 8)
    queued = await asyncio.to_thread(zernio_client.list_posts, status="scheduled", limit=5)
    lines = [li_i18n.t("drafts_header")]
    if queued.get("ok") and queued.get("posts"):
        lines.append(li_i18n.t("drafts_scheduled_heading"))
        sched_fallback = li_i18n.t("drafts_scheduled_fallback")
        for post in queued["posts"]:
            lines.append(f"• 🗓 {post.get('scheduled_for') or sched_fallback}: {post['preview']}")
        lines.append("")
    local_drafts = local.get("drafts") or []
    if local_drafts:
        lines.append(li_i18n.t("drafts_recent_heading"))
        for draft in local_drafts[:6]:
            status = str(draft.get("status") or "draft").lower()
            score = ""
            if status == "draft" and draft.get("audit_score") is not None:
                score = li_i18n.t("drafts_ready") if int(draft["audit_score"]) >= 80 else li_i18n.t("drafts_needs_polish")
            image = li_i18n.t("drafts_image_attached") if draft.get("image_path") else ""
            lines.append(
                li_i18n.t(
                    "drafts_item",
                    title=draft["title"],
                    words=draft["word_count"],
                    badge=_draft_status_badge(draft),
                    score=score,
                    image=image,
                )
            )
    if not local_drafts and not (queued.get("ok") and queued.get("posts")):
        lines.append(li_i18n.t("drafts_empty"))
    return "\n".join(lines)


async def cmd_connect(_raw_args: str) -> str:
    status = await asyncio.to_thread(zernio_client.get_linkedin_status)
    if not status.get("ok"):
        return f"⚠️ {status.get('error') or li_i18n.t('connect_unavailable')}"
    accounts = status.get("accounts") or []
    if accounts:
        acct_word = li_i18n.t("acct_singular" if len(accounts) == 1 else "acct_plural")
        lines = [li_i18n.t("connect_status_header", count=len(accounts), acct_word=acct_word)]
        active_lbl = li_i18n.t("connect_active")
        reconnect_lbl = li_i18n.t("connect_reconnect")
        for account in accounts:
            badge = active_lbl if account.get("is_active") else reconnect_lbl
            lines.append(f"• **{account['name']}** ({account['account_type']}): {badge}")
        connect = await asyncio.to_thread(zernio_client.get_connect_url)
        if connect.get("ok") and connect.get("auth_url"):
            lines.append(li_i18n.t("connect_add_more", auth_url=connect["auth_url"]))
        return "\n".join(lines)

    connect = await asyncio.to_thread(zernio_client.get_connect_url)
    if connect.get("ok") and connect.get("auth_url"):
        return li_i18n.t("connect_card_unlinked", auth_url=connect["auth_url"])
    return li_i18n.t("connect_failed")


async def cmd_ideas(raw_args: str) -> str:
    topic = (raw_args or "").strip()
    if topic:
        return li_i18n.t("ideas_prompt_topic", topic=topic)
    return li_i18n.t("ideas_prompt_empty")


async def cmd_reminders(raw_args: str) -> str:
    argument = (raw_args or "").strip()
    if argument:
        parts = argument.split()
        verb = parts[0].lower()
        if verb in {"pause", "resume", "remove", "delete"} and len(parts) >= 2 and parts[1].isdigit():
            idx = int(parts[1]) - 1
            reminders = list_user_reminders()
            if 0 <= idx < len(reminders):
                target = reminders[idx]
                job_id = str(target.get("id") or "").strip()
                name = str(target.get("name") or "Posting reminder").strip()
                if verb in {"remove", "delete"}:
                    queue_pending_confirmation(
                        profile_dir(),
                        kind="reminder_delete",
                        summary=f"Remove reminder '{name}'",
                        args={"job_id": job_id, "name": name, "from_reminders_ui": True, "page": 0},
                        chat_id=rt.LAST_CHAT_ID,
                        attached=False,
                    )
                    return li_i18n.t("confirm_reminder_delete", name=name)
                ok, note = mutate_user_reminder(verb, job_id)
                body, _ = format_reminders_message()
                return f"{'✅' if ok else '⚠️'} {note}\n\n{body}"
            return li_i18n.t("reminders_not_found", num=parts[1])
    text, _ = format_reminders_message()
    return text
