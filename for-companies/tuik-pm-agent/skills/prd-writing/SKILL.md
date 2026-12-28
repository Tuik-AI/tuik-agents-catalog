---
name: prd-writing
description: Write comprehensive Product Requirements Documents (PRDs) for features or products (AI or non-AI) — the business case (problem, hypothesis, metrics, rollout, risk), not the engineering spec. Use when the user says /prd, "write a PRD", "create a PRD for <feature>". An engineering/architecture spec is not part of this setup — see "PRD vs Engineering Spec" below.
version: 1.0.0
author: PM Agent
license: MIT
metadata:
  pm_agent:
    tags: [notion, prd, product-requirements, documentation]
    related_skills: [notion]
---

# PRD Writing Skill

**Trigger:** Use when writing Product Requirements Documents for features or products (AI or non-AI). Invoked via `/prd`, "write a PRD", "create PRD for feature", etc.

**Purpose:** Framework for writing comprehensive, well-structured PRDs that balance business clarity with technical rigor. Ensures evaluation plans, behavior contracts/specs, and rollout strategies are explicit and measurable.

## PRD vs Engineering Spec

- **A PRD (this skill)** is the *business case for building something*: the problem with hard metrics, the hypothesis, scope/tradeoffs, how success is measured, how it rolls out, what the risks are. Written to decide *whether and how* to build something, and to get stakeholder buy-in.
- An *engineering spec* (architecture, data schema, API contracts) is a different document and is **not** part of the standard setup. If the user asks for one, politely explain that it isn't included, and offer to capture the business case as a PRD instead. Extra capabilities can be added on request through the workspace admin.

---

## Output Structure (always use this order)

Every PRD you write has these sections, in this order. This replaces the section numbering in the guidance below, which only explains what good content looks like.

1. **Summary**: problem (one line), goal (one line), status (Draft), owner and team.
2. **Problem and hypothesis**
3. **Scope and non-goals** (include tradeoffs)
4. **How it should behave** (functions, inputs/outputs, requirements, edge cases)
5. **Good and bad examples** (GOOD / BAD / REJECT)
6. **Success measures and rollout**: before-launch checks, main measure, secondary measures, guardrails, rollout phases, and ONE set of conditions to expand or roll back (never repeat them elsewhere)
7. **Risks and recovery** (include the kill switch)
8. **Next steps** (dependencies and milestones; the team is already in Summary)
9. **To confirm**: one list of every bracketed value and every missing input

Add a **Financial impact** section (before Next steps) only when the user has given real data. Otherwise leave it out completely.

**Brackets for proposed values:** every number, date, duration, percentage or count that YOU propose goes in square brackets with your suggestion inside, so the user knows to confirm it: `+[5]% in [60] days`, `Week [2–3]: [10]% of users`. Missing information is a bracketed placeholder such as `[PM name]`. Values the user gave, and fixed external standards (for example WCAG contrast 4.5:1 and 3:1), have no brackets.

Never tell the user to type "reply", "skip", or "go ahead" — interactive buttons (including Skip and confirmation actions) are attached automatically right below your message.

---

## Section Guidance (content reference)

### 1. Problem & Hypothesis
**Goal:** Quantify the problem + propose measurable solution.

**Include:**
- Current state with hard metrics (e.g., "73% refund rate", "8.3 min avg response time", "5% conversion rate")
- Root cause or opportunity
- Hypothesis: "If we [implement X], [metric] will [improve] by [Y%] because [mechanism]"
- Strategy fit: How does this support OKRs or roadmap?

**Strong example:** "Returns drive 18% margin compression. Current manual process refunds 73% when exchanges could retain 40–50% of that revenue. Hypothesis: Structured classification + tailored suggestions reduce refund rate 8–12% because customers get better-matched solutions."

**Weak:** "Returns are a problem. We should improve it." (No metrics, no mechanism, no target.)

---

### 2. Scope & Non-Goals + Tradeoffs
**Goal:** Bound the work. Call out hard choices.

**Include:**
- In-scope: Specific use cases, channels, customer segments, data types, languages
- Non-goals: What's deliberately excluded (and why: complexity, licensing, roadmap timing, regulatory)
- Tradeoffs accepted: Cost vs quality, latency vs accuracy, scope vs conservatism, manual vs automated

**Format:**
```markdown
In Scope:
● Apparel orders <60 days from purchase
● English-language returns
● Integration with Shopify portal

Non-Goals:
● Electronics/accessories (different return patterns)
● International orders (regulatory complexity)
● Wholesale/B2B (separate business rules)

Tradeoffs Accepted:
● +$0.12 per order processing cost vs manual labor savings
● Conservative approach (favor human handoff vs wrong automation)
● 8 core categories vs exhaustive categorization
```

**Why strong:** Prevents scope creep. Makes assumptions visible.

---

### 3. Behavior Contract / Technical Spec
**Goal:** Explicit spec of what the system does, inputs, constraints, requirements.

**For AI systems:**
- **Primary tasks:** What does the AI classify/generate/decide? (1–2 sentences)
- **Inputs available:** What data does it see?
- **Constraints:** Hard rules (policies, limits, tone, format)
- **Disallowed:** Explicit prohibition on bad behaviors
- **Performance targets:** Latency, accuracy, token budget, temperature

**For non-AI systems:**
- **Primary functions:** What does the feature do? (1–2 sentences)
- **Inputs/outputs:** Data flow
- **Constraints:** Business rules, limits, policies
- **Requirements:** Technical (API contracts, database schema, performance)
- **Edge cases:** How does it handle failures, edge cases, conflicts?

**Example (AI):**
```
Primary Task: Classify return reason into 8 categories; generate resolution action.

Inputs:
● Customer description + return photos
● Order details (item, size, color, price)
● Purchase history + return patterns

Constraints:
● Never suggest keeping item + receiving refund
● Size exchanges only for available inventory
● Damage claims require photo evidence

Disallowed:
● Reproducing PII from history
● Hallucinating policies
● Sarcastic or inappropriate tone

Performance:
● Latency: P50 ≤250ms, P95 ≤500ms
● Accuracy: ≥85% vs manual audit
● Max tokens: 50 per suggestion
```

**Example (non-AI):**
```
Primary Function: Allow customers to initiate returns via web portal with reason selection.

Inputs:
● Order ID, SKU
● Customer-selected reason (dropdown + optional comment)
● Return photos (optional, max 3)

Outputs:
● Return authorization number
● Prepaid shipping label
● Expected refund amount + timeline

Requirements:
● Handle high concurrency (peak 1K req/min)
● Return initiated within <2s
● Photo upload/processing <5s
● Mobile-responsive UI
● WCAG AA accessibility

Edge Cases:
● Item out of inventory: Offer exchange at no cost or store credit
● Customer has >3 active returns: Route to support agent
● Return window closed: Display message + offer exception request flow
```

---

### 4. Examples: GOOD / BAD / REJECT (AI-specific)
**Goal:** Concretize expected behavior. Show wins, failures, blocks.

**Format:**
```
Input: "Sweater too small, usually wear M but ordered S by mistake. Worn once."

GOOD:
● Offer size exchange to M + auto-return label
● Classify as "fit issue - size error"

BAD:
● "Would you like to return for refund?" (misses exchange opportunity)

REJECT:
● Auto-approve refund without exploring exchange options
```

**Why:** Makes implicit rules explicit. Catches edge cases before launch.

---

### 5. Evaluation Plan
**Goal:** Measurable definition of success. Separate northstar from guardrails.

**Include:**
- **Offline metrics** (before launch): Golden set, target accuracy, human rating
- **Online metrics:**
  - **Primary (northstar):** The one metric proving hypothesis
  - **Secondary:** Supporting evidence (adoption, latency, cost)
  - **Guardrails:** What must NOT regress (quality, CSAT, fairness, abuse, performance)
- **Graduate when:** Success criteria for shipping
- **Fail → action:** Rollback or iterate if conditions unmet

**Example (strong):**
```
Offline:
● Golden set: 1,200 labeled returns
● Target: F1 ≥0.84 for classification
● Human rating: 4.3/5 for resolution appropriateness

Online:
PRIMARY: Refund rate ↓8–12% vs baseline
SECONDARY:
  ○ Exchange acceptance rate ≥55%
  ○ Resolution time P50 ↓ 4 hours
  ○ Revenue retained: +$2.5K/week

GUARDRAILS:
  ○ CSAT ≥4.2/5 (baseline 4.3)
  ○ Human escalation ≤25%
  ○ Policy violation ≤1%
  ○ Demographic parity: variance <5%

Graduate When: Primary metric + all guardrails for 21 consecutive days
Fail → Action: Rollback if CSAT <4.0 or violations >2%
```

**Key insight:** Guardrails prevent shipping a feature that hits northstar but breaks fairness, quality, cost, or performance.

---

### 6. Rollout Plan
**Goal:** Phased exposure with gates. De-risk launch.

**Include:**
- **Exposure schedule:** Week-by-week phasing. Start small (5–10%), gate each expansion.
- **Eligibility rules:** Who participates? (Customer segment, language, geography, device)
- **Ramp gates:** What conditions must be true to expand? (Metrics, support tickets, performance)
- **Rollback criteria:** Hard thresholds for pulling the cord

**Example (strong):**
```
Week 1–3: 20 stores (highest apparel volume)
Week 4–5: 100 stores (if primary metric ≥8%, CSAT ≥4.2)
Week 6–8: 500 stores (if metrics maintained)
Week 9+: All eligible stores

Eligibility:
● Apparel orders only
● <60 days from purchase
● $25–$500 order value
● US domestic only

Ramp Gates:
● Finance approval (revenue impact)
● No increase in customer complaints
● System latency <2s

Rollback Criteria:
● CSAT <3.9 for 3 consecutive days
● Demographic disparity >7%
● Classification accuracy <78% over 7 days
● System availability <99%
```

**Why strong:** Prevents bad features from hitting 100% users instantly. Defines what "good" looks like before scaling.

---

### 7. Risks & Recovery
**Goal:** Identify top risks + concrete detection + fallbacks.

**Include:**
- **Top risks:** 3–5 biggest failure modes
- **Detection:** How do we catch each? (Metrics, automated checks, monitoring)
- **Fallback:** What do we do when risk triggers? (Human handoff, feature degradation, etc.)
- **Kill switch:** How do we disable instantly?

**Example (strong):**
```
Risk 1: Poor Classification Accuracy
Detection: Daily accuracy audits (sample 50 returns); alert if <82% for 7 days
Fallback: Revert to manual process; increase confidence threshold
Action: Weekly retraining on new data; audit model for bias

Risk 2: Inventory Issues (offer exchanges for out-of-stock items)
Detection: Inventory sync validation before suggesting exchanges
Fallback: Offer store credit + discount on future purchase instead
Action: Implement pre-flight inventory check; test sync reliability

Risk 3: Fairness & Discrimination
Detection: Weekly demographic parity audit; flag disparity >5%
Fallback: Route to human agent for review
Action: Investigate bias source; retrain on balanced dataset

Kill Switch: Feature toggle in admin panel
Accessibility: On-call engineering team 24/7
Auto-trigger: Revenue variance >5%, CSAT drop >2%, accuracy <78%
```

**Why strong:** No surprises. Team knows exactly what to monitor + when to kill.

---

### 8. Financial Impact Model (Optional)
**Goal:** Quantify business case.

**Include:**
- Current state: Volume, cost, margins, time
- Projected impact: Revenue/cost changes, implementation cost, payback period

**Example:**
```
Current State:
● 15K returns/month (eligible orders)
● 73% refund rate = $2.1M monthly refunds
● Manual processing: $12/return ($180K/month)

Projected Impact:
● 8–12% refund reduction = $168K–252K/month savings
● 40% automation rate = $72K/month CS cost savings
● AI processing cost: ~$0.02/classification = $6K/month

Total Monthly Benefit: $240K–324K
Implementation Cost: $180K (6-month payback)
```

---

### 9. Owner & Next Steps
**Goal:** Clear accountability. Unblock dependencies.

**Include:**
- **Team:** PM, Eng, Design, DS (if AI), Legal/Security, Finance, Ops
- **Dependencies:** External work that must complete first
- **Next milestones:** Kickoff, design doc, testing, pilot, launch decision

**Example:**
```
Team:
● PM: Marcus Chen
● Engineering: Rachel Zhang (ML), Tommy Liu (Backend)
● Data Science: David Kumar, Sofia Petrov
● Design: Jennifer Park
● Legal/Compliance: Amanda Foster ✓
● Finance: Kevin Zhao (pending)
● CS Ops: Maria Rodriguez

Dependencies:
● Shopify API rate limit increase (Rachel - 8/20)
● Return photo storage infrastructure (Tommy - 8/25)
● Model training data labeling complete (David - 8/22)

Milestones:
● 8/23: Technical design review
● 8/30: Alpha build ready
● 9/6: Offline evaluation complete
● 9/13: 20-store pilot launch
● 10/4: Full rollout decision
```

---

## Common Pitfalls & Fixes

| Pitfall | Why Bad | Fix |
|---------|---------|-----|
| **No guardrails** | Ship feature that hits northstar but breaks quality/fairness | Add 3–5 guardrail metrics. Define what regresses trigger rollback. |
| **Vague hypothesis** | Can't know if it actually worked | Make it falsifiable: "If X, metric goes from Z to Z+10% because mechanism M" |
| **No rollout gates** | Bad feature hits 100% users instantly | Phased: 5% → 25% → 100%. Gate each on metrics. |
| **Spec is wishy-washy** | System does unexpected things at scale | Write constraints as hard rules. Show GOOD/BAD/REJECT examples (for AI). |
| **No kill switch** | Can't stop breaking features fast | Feature toggle accessible to on-call 24/7; auto-trigger on metric breach. |
| **Guardrails = secondary metrics only** | Misses fairness, abuse, performance regressions | Separate northstar from guardrails. Guardrails protect against unintended consequences. |
| **No offline validation** | Launch untested feature | Golden set + target metrics before online experiment. |
| **Adoption metric missing** | Feature hits KPI but users don't use it | Track adoption: suggestion acceptance, feature usage rate, etc. |
| **Dependencies TBD** | Blocked at launch | Name specific owner + deadline for each dependency. |

---

## Prompt Templates

### For gathering PRD info from user:
```
To write a comprehensive PRD, I need:

1. **Problem statement** (with metrics):
   - Current state: [volume/rate/cost/time]
   - Root cause or opportunity
   - Why now?

2. **Hypothesis** (measurable):
   - If we implement [X], [metric] will [improve] by [Y%]
   - Because [mechanism]

3. **Scope**:
   - In-scope: Use cases, channels, segments, data
   - Out-of-scope: Why exclude?
   - Major tradeoffs?

4. **Behavior/Spec** (what does it do?):
   - Primary function/task
   - What inputs? What outputs?
   - Hard constraints or requirements?
   - Any disallowed behaviors?

5. **Success criteria**:
   - Northstar metric (the one metric proving it works)
   - What must NOT regress?

6. **Top risks** (3–5):
   - Biggest failure modes
   - How would you detect each?

7. **Timeline**:
   - When launch?
   - Team size / effort?
```

---

## Quality Checklist

Before finalizing:
- [ ] Problem statement has hard metrics (not vague)
- [ ] Hypothesis is falsifiable + includes mechanism
- [ ] Behavior spec is specific (not "improve returns")
- [ ] 3+ GOOD/BAD/REJECT examples (for AI features)
- [ ] Northstar metric is singular + measurable
- [ ] Guardrails are separate from northstar
- [ ] Rollout has explicit gates (not "ramp if metrics look good")
- [ ] Top risks have detection methods + fallbacks
- [ ] Kill switch is described clearly
- [ ] Team + dependencies are named (not TBD)
- [ ] Financial impact quantified (if applicable)

---

## Reference: Strong vs Weak PRD

**Strong PRD:**
- Concise problem with metrics
- Explicit spec/behavior contract with examples
- Clear northstar vs secondary vs guardrails
- Phased rollout with gates + rollback criteria
- Top risks + detection + fallbacks
- Team + dependencies named + dated
- Kill switch described

**Weak PRD:**
- Vague problem ("improve X")
- Spec missing or unclear
- All metrics treated equally
- Rollout "all at once" or wishy-washy
- Risks listed, no detection or fallback
- Team TBD, dependencies unclear
- No kill switch or rollback plan

---

## Target Notion Location & Confirm-First Publishing

1. **Draft First (Visible Before Confirmation):** Write the full PRD in markdown following the Output Structure above and present it directly in the chat thread before asking to publish.
2. **Resolve Notion Target:** Use `mcp__notion__notion_search` to find the appropriate Notion database or parent page (and `mcp__notion__notion_fetch` to inspect its properties if needed, batching parallel fetches).
3. **Confirm Before Publishing:** Below the PRD draft, show the target Notion database/parent page, title (`"PRD: <Feature Name>"`), and initial properties (e.g. Status), end with `"Ready to create this PRD in Notion?"`, and wait for explicit user confirmation via the attached buttons (or reply).
4. **Publish to Notion:** Call `mcp__notion__notion_create_pages` with the PRD markdown and include `Requested by <Slack name> via Slack` in the page content.
5. **Reply** with the direct Notion page URL.
