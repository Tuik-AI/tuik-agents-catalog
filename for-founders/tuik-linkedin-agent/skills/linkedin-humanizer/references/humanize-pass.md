# Mandatory Final Pass — Humanize + Anti-Slop (LinkedIn)

Run this pass on **every** post before returning it. It is an *editing* pass, not a rewrite. Source: `humanize-user-draft` skill (`references/lguz-humanize-method.md`), narrowed to LinkedIn.

**The one rule that overrides everything here: tone and structure do not change.**

- Tone: match the author's saved `voice_profile` (direct, plain-spoken, peer-to-peer). Never stiff, never essay-formal, never preachy.
- Structure: keep the narrative arc (hook, story order, landing), while merging choppy standalone one-liners into natural connected story beats whenever a draft reads like disconnected broetry, and replacing colon + advice bullet lists with plain story flow.

If a fix would require changing either, **do not make it**. Report it instead and let the user decide.

## Step 0 — Draft first, pass second

Finish the draft using SKILL.md (examples, hook/re-hook, story, stance, closing). Only then start this pass. Do not write "already humanized" text from the start and skip the pass, and do not run the pass while the post is still half-drafted.

## Pass 1 — Vocabulary

- Swap any banned word or phrase from `anti-ai-slop-writing` (`references/banned-words.md`) for the plain everyday word the author would actually use based on their saved voice profile and examples.
- lguz Tier 1 (never): delve, tapestry, landscape, pivotal, underscore, testament, intricate, meticulous, nuanced, multifaceted, embark, spearhead, bolster, garner, interplay, realm.
- lguz Tier 2 (avoid unless the author's saved examples explicitly use it): crucial, foster, enhance, leverage, navigate, showcase, robust, comprehensive, innovative, seamless, cutting-edge, game-changer.
- Formal transitions (Furthermore, Moreover, However-style): no more than 2 in the whole post. Preferably 0.
- Keep domain vocabulary and concrete terms that genuinely belong to the user's topic or saved voice profile without over-sanitizing them into generic synonyms.
- Never "repair" or round a real product name, version, price, or number supplied by the user — leave verified specifics intact.

## Pass 2 — Structures

Remove, without touching the surrounding argument:

- Parallel negation: "Not X, but Y." / "It's not about X, it's about Y." / "Not this. This."
- Tricolons and hollow staccato three-beats ("Bigger. Faster. Smarter.").
- Rhetorical question immediately followed by its own answer.
- Mirror sentences: two in a row with the same shape.
- Dramatic reveals: "Here's the thing:", "The result?", "The trick is".
- Inflated importance: "pivotal moment", "a testament to".
- Secondary convergence: don't swap one cliché connector for a different cliché connector used everywhere.

**Do not confuse with what's allowed:** "Not only... but also..." stays. A genuine contrast where the second sentence carries new information stays. The test is unchanged — if the Y half only restates X flipped, it's the tic.

**Punctuation, hard zero:** em dashes (—), en dash connectors (–), semicolons (;). They go to zero. This is stricter than lguz's "1 per 500 words". Hyphens in compounds (`long-form`, `self-host`) stay.

## Pass 3 — Texture

- Vary sentence length aggressively. Never three consecutive sentences of the same length.
- Let some sentences start with "And" or "But" when it fits the author's voice, not as an error.
- Leave roughly a third of the paragraphs without a neat closing transition.
- No passive constructions ("is being done", "was found to be").
- Break parataxis: three blunt short declaratives in a row get connected with a subordinate clause, a comma, or a conjunction.
- A fragment or a run-on that keeps going because the thought isn't done is fine. Don't tidy it into a template sentence.

## Protect (never touched by this pass)

- The author's verbatim opening line if supplied, and any block the user locked or approved.
- Real numbers, real tool names, real platforms, real dates. Nothing rounded, nothing invented.
- Contractions ("don't", "can't", "it's") — never expanded to "do not", "cannot", "it is".
- The author's stance. No hedging added, no counterpoints padded out, no "to be fair" inserted.
- No new emojis, no hashtags, no links, no markdown, no engagement bait. Format rules from SKILL.md still apply.
- No call to action survives the pass: no contact line, no agency mention, no question to the audience at the end. If the draft has one, flag it and replace it with a story landing.
- Shorter and original beats padded: keep word count natural (**~90–220 words** for tight stories, up to ~320 only if the story genuinely earns it). This pass trims slop; it never pads the post back up.
- Never replace plain everyday words (`check`, `look at`, `messy`, `broke`, `fix`) with stiff essay/guru words (`deliberate`, `solid foundations`, `raising the bar`, `passes inspection`, `weak strategy`).
- Nothing invented in first person. No new anecdote, place, price or client detail. If a post would be stronger with one, ask the user — do not write it for them.

## Verification (run before returning the post)

1. `s.count('—') == 0`, `s.count('–') == 0`, `s.count(';') == 0`.
2. No banned-word or banned-phrase regex hits from `anti-ai-slop-writing` (`references/banned-words.md`).
3. No banned opener as the first word or first sentence.
4. No "Not X. It's Y." pattern present.
5. Narrative arc, order, and hook/re-hook are intact (only choppy one-liners merged if needed).
6. Shorter & tight without filler (~90–250 words unless longer depth is natural).
7. Read it aloud. If any line sounds like ChatGPT, a LinkedIn guru, or a tech news article, rewrite that line in plain spoken words.

## Reporting

Report compactly if anything user-supplied was altered, or present only the clean polished draft when drafting from scratch.
