# Comment Voice & Angles Reference

How to write LinkedIn comments that sound like a real founder/builder reacting in the feed — short, plain, concrete, and aligned with the user's saved `voice-profile.json` and past posts.

---

## Length & Rhythm Targets

- **Strict rule (enforced by `linkedin_check_post`):** **Strictly 1 crisp spoken sentence (8–18 words sweet spot, hard ceiling 24 words total, single paragraph).**
- **Never write 2+ sentences or 2 paragraphs.** If a comment needs two sentences to explain itself, cut the setup and keep only the sharpest single sentence.
- **Vary the shape across a batch:** Mix blunt observations, practical reality checks, and short specific questions while keeping every comment strictly 1 sentence (`<= 24` words). Never repeat the same structure or opener twice in a row.

---

## Natural Comment Angles (Pick What Fits the Post)

Use these as mental moves, **never** as fill-in-the-blank templates:

### 1. The Practical Reality Check (1 sentence, 8–18 words)
Name the actual thing that breaks or gets messy in practice.
- *Good:* `Slapping a chat box on a 5-step approval chain never speeds anything up until you cut the steps.`
- *Good:* `Deterministic rules belong in plain scripts instead of an LLM that might guess differently on Tuesday.`

### 2. The Direct Peer Take (1 sentence, 8–18 words)
One sharp, understated line with zero lecture.
- *Good:* `Half those old internal docs contradict each other anyway, so the agent just repeats the wrong rule.`
- *Good:* `Writing the steps down is where everyone gets stuck because two people rarely do the job the same way.`

### 3. The Specific Question (1 sentence, 8–18 words)
Ask one short, real question about how they actually handled a constraint (only when genuine; don't tack a forced question onto every comment).
- *Good:* `Which operational bottleneck did your team crack first without the setup costing more than the fix?`

### 4. The Honest Counter-Angle (1 sentence, 8–18 words)
Disagree or narrow the claim without sounding smug or formulaic.
- *Good:* `Small teams actually feel that saved time while big companies usually turn it into another weekly meeting.`

---

## Anti-Patterns to Reject Immediately

If a draft looks like any of these, scrap it and rewrite in plain speech:

1. **Over-explained mini-essays (2+ sentences or >24 words):**
   - *Bad:* `Agents get all the attention right now, but most teams I've seen still get stuck on messy data before an agent can even do useful work. Cleaning up where your data lives and how it's structured is going to matter just as much.`
   - *Why it fails:* Exceeds 1 sentence and 24 words, reads like a polite corporate summary, and invents `"most teams I've seen"`.
   - *Fix:* `Messy data stays the real blocker whenever a team's files live across five disconnected tools.`

2. **Fake `".."` double-dot / lowercase guru styling:**
   - *Bad:* `the harder version of this question is.. curious if you've seen...`
   - *Bad:* `agree on X. the part I'd push on is Y.`
   - *Why it fails:* Textbook LinkedIn reply-guy template.

3. **Invented first-person receipts:**
   - *Bad:* `I've noticed...`, `I've seen...`, `We tried this last month and...` (when not in user prompt or Story Bank).
   - *Fix:* Either cut the `"I've seen"` filler and state the observation directly, or only cite real experience the user gave you.

4. **Punctuation & formatting tells:**
   - Zero em dashes (`—`), zero en dashes (`–`), zero `--`, zero semicolons (`;`), zero markdown, zero hashtags, zero `🚀`/`🔥` emoji clutter.

5. **Hollow praise & engagement-bot openers:**
   - Never start with `Great post!`, `Love this!`, `Spot on!`, `So true!`, `Thanks for sharing!`, `Couldn't agree more!`, or `100%!`.
