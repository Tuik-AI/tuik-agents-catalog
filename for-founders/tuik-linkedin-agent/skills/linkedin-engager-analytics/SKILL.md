---
name: linkedin-engager-analytics
description: "Use when analyzing who engaged with a LinkedIn post or reviewing LinkedIn post performance analytics."
---

# LinkedIn Engager & Performance Analytics

Combines comment-thread ICP analysis (`treg.to`) with LinkedIn post analytics (`Zernio`) so the user knows who is paying attention and what content is actually working.

## Mode 1 — Who Engaged With a Post (ICP Grouping)
1. Call `linkedin_fetch_comments(post_url_or_urn=..., limit=30)` via `treg.to`.
2. Load `references/output-spec.md`.
3. Group commenters by headline & role fit against the user's `target_audience` (`linkedin_voice_get`):
   - **High-Fit Prospects / Buyers** (match target buyer persona)
   - **Peers & Operators** (great for ongoing comment loops)
   - **Aspirational / Amplifiers** (bigger voices in the niche)
4. Highlight the top 3–5 people worth replying to or following up with right now — and offer to draft tailored replies!

## Mode 2 — Own Account Performance Review
1. Call `linkedin_zernio_analytics(limit=20)` and `linkedin_zernio_list_posts(status="published", limit=20)`.
2. Identify what actually drove **comments, saves, sends, and impressions** (not vanity likes alone).
3. Translate findings into **3 clear, plain-English adjustments** for next week's hooks, formats, and pillars — then offer to draft a follow-up post on their #1 winning angle!
