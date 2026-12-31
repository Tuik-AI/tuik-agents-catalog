---
name: linkedin-post-writer
description: "Use when writing a LinkedIn post from scratch. Applies 2026 algorithm rules, user's style, hook/re-hook craft, and anti-slop."
---

# LinkedIn Post Writer (2026 Optimized)

Draft scroll-stopping, zero-AI-slop LinkedIn posts in the user's exact voice, built for LinkedIn's 2026 LLM Retrieval + Generative Recommender feed.

## Fast Prerequisites (1 Parallel Turn, Zero Extra File Chains)
1. **Grab User Voice, Examples & Anti-Examples (`linkedin_voice_get`):** Call `linkedin_voice_get` (and `linkedin_story_bank_get` only when personal backstory fits) **in parallel** at the start of the turn. Study the user's saved `voice_profile` (`tone_summary`, `sentence_rhythm`, `signature_moves`, `never_say`) and 1–4 example posts **strictly for tone, pacing, and language**. **NEVER reuse stories, anecdotes, bugs, tools/models, metaphors, or closing lines from their previous posts** unless the user explicitly asks to revisit an old post. Strictly avoid any saved `negative_examples`. You do **NOT** need extra `skill_view` calls for `humanize-pass.md` or `banned-words.md` here, since every mandatory anti-slop rule is already built into the checklist below.
2. **Never use literal `[bracketed placeholders]` inside a post draft:** Brackets like `[what actually happened Monday]` fail `linkedin_check_post` and prevent saving. Always write the post cleanly from the facts given. If you want to invite an optional detail, ask in 1 short sentence outside the blockquote. Also call `linkedin_draft_save` immediately once `linkedin_check_post` has zero `fails`.

## Two Writing Modes
### Mode A: 3-Hook A/B Preview (Default First Step, FAST 1-Pass Mode)
Unless the user explicitly asks for the full post immediately or already selected a hook, pitch **3 distinct Story Opening pairs** in **one fast pass**:
- **Hook 1:** Lived scene / human stakes
- **Hook 2:** Specific moment or unexpected detail
- **Hook 3:** Honest doubt, mistake, or contrarian view
- Line 2 must naturally continue Line 1 as the next beat of the story (not a disconnected bumper sticker), keeping both crisp (~8 words max each, ~140 chars combined) with zero AI slop.
- **NEVER call `linkedin_check_post` on 3 hook options!** `linkedin_check_post` is strictly for full posts (Mode B). Return the 3 hooks immediately in a single pass.
- End with: *"Which hook should I turn into the full post? Tap a hook below (or ask for 3 fresh hooks)."*

### Mode B: Full Story Post Draft (From Chosen Hook or Voice Note)
- **Voice notes:** Preserve the speaker's natural spoken phrasing, real-life tension, and raw details, shaping the arc without turning spoken truth into stiff LinkedIn copy.
- **Visuals anytime:** Craft a real, human story first, then ask if they'd like to pair it with an image (`linkedin-image-creator`), an infographic (`linkedin-infographic`), tweak anything, or keep it text-only (do NOT push straight to publishing, and NEVER refuse an image request by saying posts are text-only).

## Core Story & Post Rules (Must-Follow)
1. **Match the User's Real Cadence & Tell a Connected Story (Voice First):**
   - Study the user's saved `sentence_rhythm` and real example posts first. If the user writes short, airy, one-thought-per-line LinkedIn posts (or occasional clean `↳` / `>` lists), **keep that exact visual rhythm**, and do NOT force their voice into dense 2–3 sentence essay blocks!
   - Build a clear narrative or opinion arc: **The hook / claim** -> **The concrete experience, tension, or surprise** -> **What actually happened or why** -> **A sharp, grounded landing** that sounds unmistakably like the user.
   - **Continuation rule:** Whether lines are 1 sentence or 2 sentences, **each line must naturally flow from and build on the line before it** (cause -> effect -> thought -> next beat). Avoid disconnected slogan-stacking or preachy bumper-sticker aphorisms (*"Relying on X is not a strategy"*, *"Speed without direction is..."*).
2. **Real Personality & Plain Vocabulary (Never Bland/Cautious):**
   - Preserve the user's real edge, opinion, and dry humor, without sanding down a sharp take into a safe, generic summary just to look "clean".
   - Write like you talk to a sharp peer: plain, everyday words (`check`, `look at`, `messy`, `broke`, `fix`), NEVER stiff essay/LinkedIn-guru words (*"deliberate"*, *"solid foundations"*, *"raising the bar"*, *"passes inspection"*, *"shortcuts waiting to break"*, *"mistake X for Y"*, *"weak strategy"*).
   - Never force gimmicky transition crutches like *"Let me guess:"* into a post unless it naturally fits a conversational riff.
3. **100% Originality (Never Copy Previous Posts):**
   - Never borrow anecdotes, examples, product/model mentions, metaphors, or closing lines from saved voice examples or past drafts unless explicitly asked.
   - **Shorter and original beats longer and padded:** If the real story lands cleanly in ~95–170 words (600–1,000 chars), stop there! Never pad to chase a word target. (Upper range up to ~250 words / 1,400 chars only when the story genuinely needs it, hard limit 3,000 chars.)
4. **Hook & Re-hook ~8 words max each (guideline, not rigid):**
   - Line 1 + blank line + Line 2 pull the reader straight into the story (~140 chars combined on mobile) and earn the `"… see more"` click, never a generic question hook, `"In today's..."`, `"As a [role]..."`, or ALL CAPS.
5. **Honesty & Grounded Details:**
   - Use real numbers and specific moments when given in the prompt or relevant Story Bank entry.
   - **Never fabricate first-person events or numbers.** If no personal incident is available for a brand-new topic, tell it from verified external reading, frame honestly as observation (*"I keep seeing..."*) or hypothetical (*"Suppose..."* / *"Imagine..."*), or ask the user for one real moment, never recycle an old post's story.
6. **Layout & 2026 Algorithm Craft:**
   - Plain text ONLY (zero markdown `**bold**`, `# headers`, or code blocks inside the post body).
   - Vary sentence length naturally and avoid robotic uniformity.
   - **Zero external links in the post body**: move any link into a separate `First comment:` block.
   - **0–2 hashtags max** (or 0 if the user's style uses none). Name the topic naturally in plain words.
   - **Zero engagement bait** (*"Comment YES"*, *"Like if you agree"*, *"Thoughts?"*).

## Built-In Anti-Slop & Verification Checklist (Pass on Attempt #1)
1. Draft a 100% original story in the user's voice using the selected opening.
2. Verify all 5 humanize constraints silently BEFORE calling `linkedin_check_post` so Draft #1 passes immediately:
   - **Zero banned AI words/openers/phrases:** No `delve`, `tapestry`, `leverage`, `pivotal`, `crucial`, `seamless`, `game-changer`, `landscape`, `testament`, `vibrant`, `foster`, `underscore`, `utilize`, `transformative`, `robust`, `deliberate`, `retaining`, `solid foundations`, `raising the bar`, `passes inspection`, `weak strategy`, `"In today's..."`, `"It's worth noting"`, `"Here's the thing"`, `"Let me guess:"`, `"At its core"`, `"The result?"`, `"Moreover,"`, `"Furthermore,"`, `"Additionally,"`, `"Certainly,"`.
   - **Zero AI structures:** No `"Not X, it's Y"` / `"X, not Y"` antithesis, no choppy 1-liner broetry, no Rule-of-Three padding, no uniform sentence lengths, no passive voice, and **NO moralizing summary slogan on the last line**.
   - **Strict punctuation:** Hard zero em dashes, hard zero en dashes as connectors, hard zero semicolons, hard zero `[bracketed placeholders]`, hard zero markdown (`**bold**`, `# headers`, backticks), and keep contractions natural (`don't`, `can't`, `it's`).
   - **Zero overlap with saved past posts:** Never copy anecdotes, tool stacks, metaphors, or closing lines from saved voice examples.
3. Call `linkedin_check_post(text=draft, kind="post")` **at most TWICE** (aim for 1 check + immediate `linkedin_draft_save`).
4. **As soon as `fails` is empty (`[]`), STOP checking, call `linkedin_draft_save`, and return the draft immediately**, since minor `warns` are optional and must NEVER trigger another check loop! If check #1 has `fails`, apply the fixes cleanly and run check #2 once. After check #2, save and return cleanly without a 3rd check.
5. Return cleanly in plain, human-readable English (never show raw internal audit scores, `OK`/`FAIL`, or formula codes like `F1`–`F20`):
   - Wrap the finished plain-text LinkedIn post inside a **Telegram blockquote** (`> ` at the start of every line, and `>  ` on blank lines between paragraphs) so it pops out in a shaded card away from your intro and buttons
   - Optional `First comment:` below the blockquote (if there's a link)
   - Ask about visuals first, and do NOT directly ask to publish: *"Would you like to add an image or infographic to go with this post, tweak anything in the story, or keep it text-only?"*
