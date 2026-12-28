---
name: linkedin-humanizer
description: "Use by default on every LinkedIn draft. Strips AI tells, enforces anti-slop rules, and runs linkedin_check_post."
---

# LinkedIn Humanizer & Anti-Slop Audit (Mandatory Default)

Every single piece of LinkedIn content — posts, comments, replies, repurposed threads, and profile rewrites — MUST pass through this humanizer before the user ever sees it.

## References (Optional Deep Check — Already Embedded in Task Skills)
- For standalone draft-audit/rewrite passes (`Audit Mode` below), load `references/humanize-pass.md` and `references/banned-words.md` (inside `anti-ai-slop-writing`) if you need the full extended word list.
- For routine new post/comment/reply drafting, all core rules are already in your task skill and below — do **NOT** waste extra turns chaining `humanize-pass.md` and `scrub-rules.md` before drafting.
- **If drafting a COMMENT or REPLY (`kind="comment"` / `"reply"`):** Comments and replies MUST be **strictly 1 short spoken sentence (8–18 words, max 24, single paragraph)** — NEVER 2+ sentence replies, `"Congrats on..."` openers, `"The thing that matters:"` framing, or quiz closers.

## The 6-Step Silent Humanize Pass
1. **Vocabulary Purge:** Remove EVERY banned AI word (`delve`, `tapestry`, `leverage`, `pivotal`, `crucial`, `seamless`, `game-changer`, `landscape`, `testament`, `vibrant`, `foster`, `underscore`, `utilize`, `transformative`, etc.), banned phrase (`"In today's..."`, `"It's worth noting"`, `"Here's the thing"`, `"At its core"`, `"The result?"`, `"Plot twist:"`), and banned opener (`"Moreover,"`, `"Furthermore,"`, `"Additionally,"`, `"Certainly,"`).
2. **Structure & Story Continuation Break:**
   - Destroy `"Not just X, it's Y"` / `"It's not X. It's Y."` antithesis tics.
   - Break default Rules of Three into 1, 2, or 4 items unless three are genuinely factual.
   - Fix **choppy broetry / parataxis** (standalone one-sentence lines stacked in a row) by joining consecutive lines with natural connective tissue (*and*, *but*, *so*, *because*, subordinate clauses) so **every line continues the story from the previous line**, even when sentences stay short.
   - Remove generic LinkedIn guru slogans (*"Relying on X is not a strategy"*, *"Start from solid foundations"*) and preachy colon + 3-bullet advice wrap-ups unless the user explicitly requested a checklist.
   - Fix **uniform sentence length** (no 3 consecutive sentences of the same word count — mix a 5-word line with a 24-word one).
   - Remove hedging seesaws and corporate pep-talk tone; commit to active voice and contractions (`don't`, `can't`, `it's`).
   - Leave ~1/3 of paragraphs without a tidy wrap-up transition.
3. **Punctuation & Format Hygiene:**
   - **Em/en dashes & semicolons:** Hard zero (`0`) em dashes (`—`), en dashes (`–`), `--`, and semicolons (`;`) across all posts, comments, and replies (enforced by `linkedin_check_post`). Replace with commas, periods, colons, or parentheses.
   - **Comments & replies:** Keep them short (**strictly 1 plain spoken sentence, 8–18 words, max 24, 1 paragraph**), zero fake `".."` double-dot pauses, zero hollow praise openers (`"Congrats on..."`, `"Thanks for putting..."`), zero `"The thing that matters:"` / `"Agree on X. The part I'd push on is Y"` templates, and zero invented `"I've seen..."` / `"I'd rather..."` claims.
   - **Zero markdown** (`**bold**`, `# headers`, backticks) in LinkedIn posts, comments, or replies.
   - **Zero emoji-bullet lists** (no lines starting with ✅, 🚀, 🔥).
4. **Voice Match & Originality Check:** Compare side-by-side against the user's saved 1–4 example posts (`linkedin_voice_get`) ONLY for rhythm and tone. Confirm **ZERO reused anecdotes, tool stacks, metaphors, or closing lines** from past posts unless explicitly requested. Would this specific person actually tell this story out loud?
5. **Specificity & Honesty Check:** Confirm every number, name, and anecdote is real (from user prompt, relevant Story Bank, or verified source) or explicitly marked hypothetical (`"Suppose..."` / `"Imagine..."`).
6. **Bounded Verification (Max 2 Calls):** Call `linkedin_check_post(text=..., kind=...)`. As soon as `fails` is empty (`[]`), STOP immediately and return the draft (never loop to chase `warns`). If check #1 has `fails`, fix them cleanly and re-check at most once (max 2 calls total).

## Audit Mode (When User Pastes Their Own Draft)
When a user asks to audit/polish their own draft:
- Run `linkedin_check_post(text=user_draft)` first.
- Keep their real meaning and best lines verbatim — only do surgical fixes for AI tells, hook sharpness, mobile fold (~140 chars), and 2026 algorithm traps.
- Present the clean upgraded version + 2–3 brief bullet notes on what improved (plain English, zero jargon).
