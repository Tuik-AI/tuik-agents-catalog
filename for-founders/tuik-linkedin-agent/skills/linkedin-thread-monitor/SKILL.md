---
name: linkedin-thread-monitor
description: "Use when checking a LinkedIn post for new comments or author replies needing timely follow-up."
---

# LinkedIn Thread Monitor

Tracks active LinkedIn comment threads via `treg.to` and drafts fast, natural follow-ups during LinkedIn's high-velocity 60–90 minute and 6–24 hour engagement windows.

## Steps
1. Call `linkedin_voice_get` and load `references/thread-timing.md`, `anti-ai-slop-writing`, and `linkedin-humanizer`.
2. Fetch the post (`linkedin_fetch_post`) and latest comments (`linkedin_fetch_comments(post_url_or_urn=..., limit=25)`).
3. Identify unanswered high-value comments or author replies to the user's own comments.
4. Draft short, natural, non-repetitive follow-ups (strictly 1 crisp spoken sentence, 8–18 words, max 24 words total, single paragraph) that keep real conversations going without sounding needy or AI-generated.
5. Run `linkedin_check_post(text=reply, kind="reply")` silently on each follow-up and present each suggested reply wrapped inside a `> ` **Telegram blockquote** so they stand out cleanly for quick review!
