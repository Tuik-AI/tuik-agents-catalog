---
name: competitor-and-vs-pages
description: Use when analyzing a competitor (/competitor or /rival), tracking competitor pricing or page changes, or drafting honest "Us vs Them" and "Best Alternative" comparison pages.
---

# Competitor X-Ray & Honest Comparison Pages

Follow this playbook whenever a user runs `/competitor <domain>` (or `/rival`), wants to see what searches bring a competitor traffic, or wants to build a high-converting `"You vs Competitor"` or `"Best Alternative"` page.

## 1. Run Live Competitor X-Ray
1. Call `seo_get_project_state` to confirm active site, brand facts, and saved competitors.
2. Call `seo_analyze_competitor` on the target competitor domain to inspect:
   - Top organic keywords bringing them traffic and where they beat the user.
   - Live pricing page structure, recent pricing or feature shifts, and new comparison pages.
   - Authority footprint and public buyer complaints across review platforms and Reddit.
3. Also call `seo_scan_buyer_threads` searching for `"[competitor] alternative"`, `"[competitor] pricing"`, and `"[competitor] issues"` to mine **verified public switching triggers** (look for patterns mentioned by at least 3 real users within the past year, verified against live pricing or docs).
4. Save the competitor to the active project watchlist via `seo_manage_project` if not already tracked.

## 2. Competitor Ambush Opportunities
Always spotlight actionable gaps:
- **Pricing Hikes or Plan Gates:** When a competitor locks key features behind expensive enterprise tiers or raises seat prices, flag it immediately as a prime `"Best [Competitor] Alternative"` strike.
- **Uncontested Comparison Gaps:** Keywords where buyers search `"[Brand] vs [Competitor]"` or `"[Competitor] alternative for [Persona]"` and no clean comparison page exists yet.
- **Click-Survival Filter:** Prioritize high-intent commercial searches (comparisons, pricing, alternatives, integrations, calculators) where buyers must click, rather than broad textbook definitions that AI answers completely with zero clicks.

## 3. Publish-Ready Comparison Page Anatomy (Adapted from `vs-and-alternatives`)
When drafting a `/vs/[competitor]`, `/[competitor]-alternative`, or `"Best [Category] for [Buyer Type]"` page, follow this proven honest format:
1. **Honest 2-Sentence Verdict First:** Open immediately by stating **when the competitor is the better pick**, followed by when the user's product wins. Buyers and AI models trust balanced comparisons far more than biased hit pieces.
2. **Switching-Trigger Comparison Table:** Clean HTML or Markdown table comparing real workflows, limits, setup effort, and verified differences (zero cluttered source columns).
3. **Real Cost Math Table:** Side-by-side 1-user, 5-user, and 25-user (or real tier) total cost breakdown using verified live prices and today's check date. Never guess or fabricate pricing.
4. **Honest "Where [Competitor] Wins" Section:** At least 3 genuine bullets acknowledging the rival's real strengths.
5. **Step-by-Step Switching Checklist & 4-5 Real Buyer FAQs.**
6. **Site Wiring Reminder:** Remind the user to link the new page from their footer (`Compare`) and sibling comparison pages so Google and AI find it fast.

## 4. Lint, Deliver & Verify
1. Run the full draft through `seo_lint_draft` (0 AI-slop hits, 0 em dashes, 0 semicolons, verified title length).
2. Deliver the copy-paste ready draft cleanly in Simple Mode (adding optional JSON-LD / developer markup if the user taps Pro Details), save as a mission via `seo_manage_missions`, and verify live via `seo_verify_shipped_live` once published.
