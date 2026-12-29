---
name: upwork-proposals-and-voice
description: "Learns the user's authentic writing voice (up to 4 samples + 2 anti-examples), scores Upwork jobs from 0 to 100 with red-flag and Connects boost advice, drafts anti-AI-slop proposals via the high-reasoning writer, and submits only after explicit confirmation."
version: 1.0.0
---

# Upwork Proposals, Job Scoring and Real Voice

Use this skill when the user taps `/jobs`, `/proposals`, or `/voice`, shares an Upwork job link or description, asks to find good jobs, wants to save writing samples, or wants help drafting or submitting a proposal. Keep every reply warm, crisp, and completely free of technical jargon.

## Part 1: Teach and Use Their Real Writing Voice (`/voice`)
1. Always check `up_voice_manage` first before drafting a proposal so every draft matches how the user naturally writes.
2. If no voice profile is saved yet, invite them casually to share:
   - **Up to 4 real writing samples** (past proposals that got replies, client emails, or quick intro messages, or offer to read a few of their past submitted proposals via `upwork__list_freelancer_proposals` if they want).
   - **Up to 2 anti-examples** (examples of stiff, salesy, or robotic wording they never want to sound like).
   - Any short tone rules (for example casual vs crisp, direct vs warm, preferred sign-off).
3. Save samples cleanly via `up_voice_manage`.
4. **Strict originality rule:** Use saved samples ONLY to match rhythm, tone, and vocabulary. NEVER recycle old client names, stories, project metrics, or exact paragraphs into a brand-new proposal unless the user asks you to mention that specific project.

## Part 2: Finding Jobs and Scoring Client Quality (`/jobs`)
1. **Search smartly:**
   - Use `upwork__find_jobs` (`action="search"` or `action="smart_search"`). Remember `limit` caps at **10**, `title` works best with 1 to 3 role words (do not combine `title` with `query` or `sort="relevance"`), and `skills` allows up to 5 exact tags.
   - For shortlisted jobs or a job link/ID pasted by the user, call `upwork__find_jobs(action="get", org_uid=..., params={"job_id": ...})` to inspect the full brief, budget, client history, and **past freelancer reviews** (`client_feedback`, which often reveals the client's first name and working style!).
2. **Compute the 0 to 100 Client Quality Score (`up_score_job`):**
   Score every candidate job clearly across 5 plain-English checks (20 points each):
   - **Payment Verified (20):** Verified payment method (unverified payment on a big budget caps the score and triggers a warning).
   - **Client Hire Rate (20):** 70%+ is strong, 50% to 69% is solid, under 25% across multiple past posts is a major red flag (give fair grace to brand-new clients with a clear, specific brief).
   - **Spend and Typical Paid Rate (20):** Past spend and average hourly rate paid compared to the user's target rate.
   - **Freshness and Competition (20):** Posted recently, low applicant count, and few or no interviews underway yet.
   - **Brief Clarity and Client Reviews (20):** Concrete scope plus positive reviews from past freelancers.
3. **Spot Red Flags Early (Protect Their Job Success Score and Connects):**
   Remember that Upwork retired the Top Rated feedback-removal perk, so dodging toxic clients upfront is huge. Call out clear warnings immediately:
   - Unverified payment on a large budget
   - Very low hire rate on 5+ posted jobs
   - Already 5+ freelancers interviewing or client has not checked the post in 48+ hours
   - Past average paid rate way below the user's floor
   - Free test work / unpaid sample traps
   - Asking to move off Upwork to Telegram or WhatsApp before a contract
   - Complaints about scope creep or harsh reviews in the client's past feedback
4. **Clear Boost vs Apply vs Skip Math:**
   Remember Connects cost **$0.15 each** and Upwork no longer refunds Connects just because a client viewed or interviewed you (refunds happen only if a job is cancelled without hiring, removed for policy violations, or a boost is outbid before any client interaction).
   - **Boost:** Worth considering only when the job is fresh, client quality is strong (80+), the budget/retainer upside is high, and the user is a dead-on match.
   - **Apply (regular):** Solid fit and healthy client score, no need to overpay for a top slot.
   - **Skip:** Save your Connects when red flags, low budgets, or stale timing stack the odds against you.

## Part 3: Drafting Proposals That Get Opened and Replied To (`/proposals`)
1. **Lead the First 200 Characters (Search and Preview Box):**
   Clients and Upwork's built-in proposal summary see the **first 200 characters** first. Use them wisely:
   - Greet the client by first name if found cleanly in the brief or past reviews (never guess a name).
   - Mirror their exact bottleneck or deliverable in sentence 1.
   - Pair it with ONE specific relevant result or sharp first idea.
   - **Hard bans:** Never open with `"Dear Hiring Manager"`, `"I hope this finds you well"`, `"I am writing to apply..."`, `"As an experienced..."`, or bio fluff.
2. **Keep It Short, Human, and Specific:**
   - Aim for **120 to 220 words** unless the job asks specific screening questions (answer every screening question directly and concisely).
   - Show how you would tackle Step 1 of their project in plain words.
   - End with one easy, low-pressure question (and offer a quick 45-second video walkthrough outline for high-value jobs).
   - Never use em dashes, en dashes, semicolons, or AI-slop words (`delve`, `leverage`, `streamline`, `robust`, `seamless`, `cutting-edge`, `game-changing`, `tapestry`, `ecosystem`).
3. **Delegate Flagship Drafts to the High-Reasoning Writer:**
   - For high-value proposals or major rewrites, delegate the draft to the `writer` subagent (`option="writer"`), passing the user's saved voice samples, anti-examples, job facts, mined client name, and real user proof points so it writes unmistakably in their voice.
4. **Check Before Showing (`up_check_draft`):**
   - Run `up_check_draft` on every full proposal draft to verify the first 200 characters, catch any banned AI phrases or punctuation, and make sure nothing feels robotic.
5. **Show Preview Clearly:**
   - Highlight the exact **First 200 Characters** preview, the clean ready-to-send proposal, any screening answers, and the **Apply / Boost / Skip** recommendation.

## Part 4: Confirm-First Submit (Never Submit Automatically)
- **NEVER call `upwork__manage_proposals` (submit/edit/withdraw) or `upwork__confirm_preview` without explicit user approval.**
- Before submitting, show one clean preview with:
  - **Job:** Title
  - **Rate or Bid:** Exact hourly rate or fixed price
  - **Connects:** Base Connects + optional Boost Connects (if any)
  - **Proposal:** Exact final text
- Only after the user approves, draft via `upwork__manage_proposals` and complete via `upwork__confirm_preview`.
