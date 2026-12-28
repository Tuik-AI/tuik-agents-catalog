---
name: linkedin-content-planner
description: "Use when building a 7-day LinkedIn content plan with topics, hooks, formats, posting times, and comment targets."
---

# LinkedIn 7-Day Content Planner (2026 Calibrated)

Builds a realistic, non-overwhelming weekly LinkedIn plan aligned with the user's pillars, follower tier, and 2026 feed topic-coherence rules.

## Steps
1. Call `linkedin_voice_get` + `linkedin_story_bank_get`. Optionally call `linkedin_zernio_analytics` (if connected) to see what topics/formats earned the highest saves, comments, and impressions recently, and `linkedin_search_posts` to spot timely niche debates.
2. Load `references/pillars-framework.md` and `linkedin-post-writer` (`references/algorithm-2026.md`).
3. **2026 Cadence & Text-First Variety:**
   - Recommend a sustainable **3–5 text posts/week** (never 2 posts on the same day — LinkedIn cannibalizes overlapping reach).
   - Anchor every post to the user's **2–4 content pillars** (builds semantic authority in LinkedIn's Generative Recommender).
   - Vary post *archetypes* across the week (lived story / drama, concrete numbers / teardown, contrarian stance, lesson from a mistake, observation from a real conversation). Do not schedule bare link reshares — keep most posts text-first and optionally pair 1–2 posts a week with a tailored founder/company photo or clean infographic.
   - Best windows: Tue / Wed / Thu 7:30–9:30 AM audience local time.
4. For each planned post include (in clear, non-technical English):
   - Day & suggested time
   - Topic & angle (e.g., *Founder Story*, *Hard-Won Lesson*, *Before vs. After*)
   - Draft **Hook + Re-hook** (~8 words max each, disruptive & curiosity-earning, zero AI slop)
   - One-line core takeaway grounded in their real experience
   - Optional 2 comment topics for the first hour after posting
5. Offer right away to draft Day 1's full post OR set a weekly Telegram reminder via `/reminders`!
