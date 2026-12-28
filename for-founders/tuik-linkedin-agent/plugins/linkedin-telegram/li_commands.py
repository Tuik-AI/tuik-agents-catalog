"""Slash commands: /style, /drafts, /connect, /ideas, /reminders."""

from __future__ import annotations

import asyncio
from typing import Any

from li_crons import format_reminders_message, list_user_reminders, mutate_user_reminder
import li_i18n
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
            lines.append(f"• **Voice:** {profile['author_name']} ({profile.get('brand_or_personal', 'personal')})")
        if profile.get("tone_summary"):
            lines.append(f"• **Tone:** {profile['tone_summary']}")
        if profile.get("target_audience"):
            lines.append(f"• **Audience:** {profile['target_audience']}")
        if profile.get("content_pillars"):
            lines.append(f"• **Pillars:** {', '.join(profile['content_pillars'][:5])}")
        lines.append("")
    lines.extend(_style_example_lines(state, examples))
    if negative_examples:
        lines.append("\n**Anti-examples (NEVER sound like this):**")
        for negative in negative_examples:
            why = f": {negative['reason']}" if negative.get("reason") else ""
            lines.append(f"{negative['slot']}. **{negative['title']}**{why}")
    else:
        lines.append(
            "\n🚫 **Optional sharpness boost:** Save up to **2 posts you hate or find cringe** "
            "(tap **Add Anti-Example** below) so I never drift toward styles you dislike."
        )
    return "\n".join(lines)


def _style_example_lines(state: dict[str, Any], examples: list[dict[str, Any]]) -> list[str]:
    if not examples:
        return [li_i18n.t("style_empty")]
    lines = ["**Saved examples (sound like this):**"]
    for example in examples:
        lines.append(f"{example['slot']}. **{example['title']}** ({example['kind']}, {example['word_count']} words)")
    if len(examples) < state["max_examples"]:
        remaining = state["max_examples"] - len(examples)
        lines.append(f"\nYou can add **{remaining} more** example(s) anytime: paste a post or send your LinkedIn profile URL.")
    else:
        lines.append("\nAll 4 positive voice slots are filled! Tell me anytime if you want to replace slot 1–4.")
    return lines


def _draft_status_badge(draft: dict[str, Any]) -> str:
    status = str(draft.get("status") or "draft").lower()
    if status == "published" or draft.get("published"):
        return " · ✅ published"
    if status == "scheduled":
        return " · 🗓 scheduled"
    return " · 📝 draft"


async def cmd_drafts(_raw_args: str) -> str:
    local = await asyncio.to_thread(store.list_drafts, 8)
    queued = await asyncio.to_thread(zernio_client.list_posts, status="scheduled", limit=5)
    lines = [li_i18n.t("drafts_header")]
    if queued.get("ok") and queued.get("posts"):
        lines.append("**Scheduled on LinkedIn:**")
        for post in queued["posts"]:
            lines.append(f"• 🗓 {post.get('scheduled_for') or 'scheduled'}: {post['preview']}")
        lines.append("")
    local_drafts = local.get("drafts") or []
    if local_drafts:
        lines.append("**Recent posts & drafts:**")
        for draft in local_drafts[:6]:
            status = str(draft.get("status") or "draft").lower()
            score = ""
            if status == "draft" and draft.get("audit_score") is not None:
                score = " · ready" if int(draft["audit_score"]) >= 80 else " · needs polish"
            image = " · image attached" if draft.get("image_path") else ""
            lines.append(
                f"• **{draft['title']}** ({draft['word_count']} words)"
                f"{_draft_status_badge(draft)}{score}{image}"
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
        lines = [f"🔗 **LinkedIn Publishing Status: Connected ({len(accounts)} account{'s' if len(accounts) != 1 else ''})**\n"]
        for account in accounts:
            badge = "🟢 Active" if account.get("is_active") else "🟠 Needs reconnect"
            lines.append(f"• **{account['name']}** ({account['account_type']}): {badge}")
        connect = await asyncio.to_thread(zernio_client.get_connect_url)
        if connect.get("ok") and connect.get("auth_url"):
            lines.append(f"\nNeed to add another profile or company page? → [Tap here to connect LinkedIn]({connect['auth_url']})")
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
                operation = "remove" if verb in {"remove", "delete"} else verb
                ok, note = mutate_user_reminder(operation, str(reminders[idx].get("id") or ""))
                body, _ = format_reminders_message()
                return f"{'✅' if ok else '⚠️'} {note}\n\n{body}"
            return f"Couldn't find reminder #{parts[1]}. Send `/reminders` to see your numbered list."
    text, _ = format_reminders_message()
    return text
