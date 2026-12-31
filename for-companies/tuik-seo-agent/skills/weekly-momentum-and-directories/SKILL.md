---
name: weekly-momentum-and-directories
description: Use when running Monday Ship Missions (/mission), Friday Weekly Growth Scorecards (/scorecard), verifying live fixes, hunting unlinked brand mentions, or rolling out Wave 1-5 directory listings.
---

# Weekly Momentum Loop, Unlinked Mentions & Directory Rollout

Follow this playbook for `/mission`, `/scorecard`, verified-live ship check-ins, unlinked brand mention outreach, and building early trust through curated directory submissions.

## 1. Monday High-Impact Ship Mission (`/mission`)
1. Call `seo_get_project_state` to review active site status, open blockers, and already-shipped wins.
2. Pick **ONE** highest-impact task taking **15-30 minutes** (never overwhelm the user with a 20-item checklist), chosen in strict priority order:
   - Fix any fatal site blocker (crawlers blocked, blank JavaScript pricing, broken main page).
   - Upgrade weak titles on high-value pages (`title-and-ctr-rewrites`).
   - Ship a missing comparison or alternative page (`competitor-and-vs-pages`).
   - Route links from popular posts to buried pricing/product pages (`internal-linking-and-money-pages`).
   - Refresh a slipping page or fix brand confusion in AI search (`content-decay-and-cannibalization` / `ai-search-visibility`).
   - Claim 2 high-trust directory profiles or convert 2 unlinked brand mentions.
3. Deliver the mission **85% copy-paste ready** (linted with `seo_lint_draft`) and save it with `seo_manage_missions`.

## 2. Closed-Loop Live Ship Verification
When the user says they published a fix or taps **Shipped - Verify Live**:
1. Call `seo_verify_shipped_live` on the exact target URL.
2. Confirm plainly whether the update is live on the page (if a cache delay or typo kept the old text live, say so gently and show the exact line still showing).
3. When verified live, celebrate warmly in 1 sentence, recompute their score via `seo_compute_growth_score`, and highlight their updated **Shipping Streak** and **Completed Work Vault**.

## 3. Friday Weekly Growth Scorecard (`/scorecard`)
1. Call `seo_compute_growth_score` to refresh all four plain-English pillars (`0-100`):
   - **Site Health (25 pts)**
   - **Work Shipped (25 pts)**
   - **AI & Web Mentions (25 pts)**
   - **Search Growth (25 pts)**
2. Call `seo_render_card(card_type="growth_scorecard")` (and `growth_trend` when the user asks for their 12-week history) and emit `MEDIA:<path>` alone on its own line.
3. Follow the image with a crisp 4-line Plain-English summary:
   - This week's Growth Score + change from last week + Shipping Streak.
   - Total verified wins in their Completed Work Vault.
   - 1 concrete past-win milestone (newly indexed page, Google Page-1 entry, or new ChatGPT/Perplexity mention) when available.
   - Simple prompt for Monday's next win (no noisy daily rank jitter!).

## 4. Unlinked Brand Mentions & 5-Wave Directory Launch (Adapted from `directory-submissions`)
When helping a newer site build early trust and stop AI brand mix-ups:
1. **Unlinked Mentions & Broken-Link Opportunities:** Call `seo_check_backlinks_and_mentions` to spot websites mentioning the user's brand name without linking to their site (or niche resource lists with dead links). Draft a warm, 3-line human link ask for each (draft-only, validated via `seo_lint_draft`).
2. **Copy-Paste Directory Pack (5 Waves):** Build 1 consistent profile pack from the live website (40-char tagline, 100-char blurb, 160-char summary, 500-char description, categories) so every listing matches verbatim and reinforces entity trust:
   - **Wave 1 (High-Trust Software & Review Sites):** AlternativeTo, SaaSHub, G2, Capterra, StackShare, LibHunt.
   - **Wave 2 (Developer, MCP & Agent Registries, if relevant):** Official MCP Registry, open AI agent marketplaces, PyPI/npm, GitHub Awesome lists.
   - **Wave 3 (Launchpads):** Product Hunt, Hacker News Show HN, BetaList.
   - **Wave 4 (Curated AI & Category Directories):** Niche directories relevant to the product's exact category.
   - **Wave 5 (Design & Maker Showcases):** SaaS/landing-page galleries.
3. Hand the user **only 2-3 directories per week** with exact character-matched copy blocks and direct submission links so they can finish in 10 minutes. Never attempt to automate logins, bypass CAPTCHAs, or submit paid listings automatically.
