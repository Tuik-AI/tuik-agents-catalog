---
name: title-and-ctr-rewrites
description: Use when rewriting weak Google page titles, headlines, or search preview snippets to win more clicks across one page or an entire website.
---

# Page Title & Click-Boost Rewrites

Follow this playbook whenever a user wants better page titles, asks how to get more clicks from Google, or wants a quick 5-minute win on existing pages.

## 1. Pull Live Titles & Search Context
1. Call `seo_get_project_state` to confirm active site and `ux_mode`.
2. Pull real Google traffic data first if connected via `seo_pull_google_telemetry` (spotting pages already showing up on Google with lots of views but weak click rates).
3. If Google is not connected yet, call `seo_site_crawl_and_links` (or `seo_checkup_url` on priority pages) to inspect current page titles and main headlines across the site, focusing first on high-value pages (homepage, product/feature pages, pricing, comparison pages, and top guides).
4. Call `seo_check_serp_and_keywords` on the top 1-3 target buyer searches to see the exact phrasing, angles, and modifiers winning clicks on Google Page 1 right now.

## 2. Proven Title Formula (Adapted from `seo-title-optimization`)
Match each page to the buyer's exact search goal using proven formats:
- **Core Rule:** `Main buyer topic + clear benefit or modifier + Brand` in **40-55 characters** (always under 580 pixels wide so Google does not chop off the end).
- **8 High-Click Patterns:**
  1. **Comparison:** `[Your Brand] vs [Competitor]: Pricing & Key Differences (2026)`
  2. **Alternative:** `Best [Competitor] Alternative for [Buyer Type] | [Brand]`
  3. **Product / Money Page:** `[Clear Category] for [Audience] | [Brand]`
  4. **How-To Guide:** `How to [Concrete Outcome] in [Time/Steps] | [Brand]`
  5. **Buyer List:** `Best [Category] for [Specific Use Case] (2026)`
  6. **Checklist:** `[Task] Checklist: [Number] Steps to [Outcome]`
  7. **Troubleshooting:** `How to Fix [Exact Problem] Fast | [Brand]`
  8. **Plain Definition:** `What Is [Topic]? Clear Guide + Real Examples`
- **Hard Bans:** Never leave generic titles like *"Home"*, *"Blog"*, or *"Welcome"*. Never stuff repeated keywords, never keep outdated years (`2024` or `2025`), and never disconnect the Google title from the page's main on-page headline.

## 3. Validate & Deliver Copy-Paste Pack
1. Run every proposed title and preview snippet through `seo_lint_draft` to confirm exact pixel width (under 580px), zero cutoffs, and zero AI-slop punctuation or buzzwords.
2. Present a clean before-and-after pack for the top 3-5 pages showing:
   - **Page URL**
   - **Current Title** (and why searchers skip it in 1 plain phrase)
   - **New Copy-Paste Title** + **Search Preview Description** (140-155 chars) + **Aligned Main Headline**
3. Keep Simple Mode completely jargon-free (say *"fits cleanly on Google without getting cut off"* instead of *"542px SERP truncation threshold"*). Show exact pixel counts in Pro Mode.
4. Offer to save the pack as an active mission (`seo_manage_missions`) and verify live via `seo_verify_shipped_live` the moment the user pastes them in.
