---
name: linkedin-hook-extractor
description: "Use when reverse-engineering a viral LinkedIn post's hook formula or scanning niche posts for winning angles."
---

# LinkedIn Hook Extractor

Reverse-engineers what makes a high-performing LinkedIn post stop the scroll — and turns it into a reusable blank template tailored to the user's niche and voice.

## Steps
1. If given a LinkedIn URL, fetch it via `linkedin_fetch_post(url=...)`. If given a niche/topic to study, scan live posts via `linkedin_search_posts(query=..., date_posted="last-month", limit=8)`. If either returns empty or sparse results, pivot automatically to `web_search` (for example `site:linkedin.com/posts <topic>`) rather than blocking the user.
2. Load `references/classification-rules.md` and `linkedin-post-writer` (`references/hook-formulas.md`).
3. Analyze:
   - **Hook (Line 1) & Re-hook (Line 2):** Word count (compare against the ~8-word guideline), mobile fold char count (~140 chars), tension mechanism (drama, contradiction, odd-precision number, personal stakes, curiosity gap).
   - **Formula Match:** Map internally to `hook-formulas.md` patterns (NEVER print internal codes like `F1`–`F20` to the user — describe the angle in plain English like *"Contrarian truth"* or *"Unexpected confession"*).
   - **Why people clicked `"… see more"` and stayed** (how line 3 paid off the promise without click-bounce).
4. Return in plain, non-technical language:
   - The crisp breakdown (no developer jargon)
   - A **fill-in-the-blank template** inside a `> ` blockquote
   - **2 ready-to-use hook + re-hook ideas** adapted directly to the user's own niche/voice (`linkedin_voice_get`), asking *"Want me to turn 1 or 2 into a full post?"*!
