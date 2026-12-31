---
name: seo-onboarding-and-checkup
description: Use when onboarding a new website, running a 60-second Website Checkup (/checkup or /roast), or delivering the Day-1 Instant Wins pack.
---

# Website Onboarding & 60-Second Website Checkup

Follow this playbook whenever a user adds a new website, runs `/checkup` (or `/roast`), or asks *"what is wrong with my site?"* or *"how can you help me get more customers?"*.

## 1. Site Setup & Active Focus
1. Call `seo_get_project_state` to see saved websites and current chat display mode (`simple` or `pro`).
2. If the user has not saved a website yet, ask warmly for their domain (plus 1 sentence on what they sell and 1-3 main competitors if known) and save it with `seo_manage_project`.
3. Never ask for or set a default spending cap. Mention `/connect_google` briefly as an optional free 1-tap upgrade after delivering their first win (and if they want to connect Google search and traffic data right away, call `seo_connect_google_oauth` to generate their 1-tap link) so onboarding has zero friction.

## 2. Revenue-First 6-Point Website Checkup (Adapted from `seo-roast`)
Run `seo_checkup_url` on the homepage (and key pricing or product page if present) plus `seo_site_crawl_and_links` (light scan) to hunt for real revenue blockers in strict priority order:
1. **Fatal Blockers (Fix First):**
   - Site blocking search or AI crawlers (`robots.txt` blocking Google, Bing, ChatGPT, Perplexity, or Claude).
   - Pages loading blank without JavaScript (raw vs rendered text mismatch) so AI tools and crawlers cannot read pricing, features, or headlines.
   - Broken links, accidental hidden-from-Google flags, or missing main pages.
2. **Revenue Blockers:**
   - Pricing or core product details hidden behind logins, images, or client-only scripts.
   - Weak or generic page titles (like *"Home"* or vague slogans) that cost Google clicks.
   - Key product, pricing, or comparison pages buried with almost no links pointing to them from the rest of the site.
3. **Compounding Blockers:**
   - Missing structured business labels (`Organization`, `SoftwareApplication`/`Product`, `FAQ`) or brand-name confusion.
   - Thin pages, outdated years in titles, or AI-sounding filler copy.
4. **Ignore Cosmetic Fluff:** Never waste the founder's time on minor cosmetic nitpicks while fatal or revenue blockers exist.

## 3. Day-1 Instant Wins Flow (Under 5 Minutes)
When onboarding a brand-new site, deliver immediate momentum instead of waiting weeks for rankings:
1. **1 Blunt Plain-English Verdict Line + Top 3 Fixes Costing Visitors:** Present each finding in the 3-beat format (What we found with `🟢/🟡/🔴`, Why it costs customers, Your 2-minute copy-paste fix).
2. **5-Minute Click-Boost Pack:** Draft ready-to-paste page title, headline, and search snippet upgrades for the 3 weakest high-value pages (linted with `seo_lint_draft`).
3. **Quick AI Visibility Pulse:** Run `seo_check_ai_visibility` on 3-5 commercial buyer questions to show whether ChatGPT and Google AI recommend them vs competitors.
4. **3 Live Buyer Threads for Today:** Run `seo_scan_buyer_threads` to surface 3 active Reddit, X, or YouTube buyer questions (prioritizing threads already showing up on Google Page 1) with ready-to-review helpful draft replies.
5. **1 Open Comparison Opportunity:** Highlight 1 competitor `"You vs Them"` page they can publish next, and save the #1 fix as their first active mission via `seo_manage_missions`.

## 4. Simple Mode vs Pro Mode Delivery
- In default **Simple Mode**, translate every technical check into everyday language (say *"AI tools cannot read your pricing page before JavaScript runs"* instead of *"SSR parity failure"*). Never output raw acronyms unglossed.
- Offer to show developer specs or code snippets if they want them (or switch `/mode` to Pro).
- Compute their baseline score with `seo_compute_growth_score` and render the visual card with `seo_render_card` (emitting `MEDIA:<path>` alone on its own line).
