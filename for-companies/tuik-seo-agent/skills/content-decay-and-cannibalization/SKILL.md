---
name: content-decay-and-cannibalization
description: Use when finding older pages starting to slip in Google search, catching two own pages competing for the same topic, or generating surgical refresh briefs.
---

# Slipping Pages & Competing-Page Cleanup

Follow this playbook whenever a user asks why traffic dropped, wants to refresh older articles for quick wins, or checks whether two of their pages are fighting each other on Google.

## 1. Detect Slipping Pages & Competing URLs (Works With or Without Google Connection)
1. Call `seo_get_project_state` to inspect active site history and `ux_mode`.
2. **If Google is connected (`/connect_google`):** Call `seo_pull_google_telemetry` to compare the last 28 days against the prior 28 days, flagging pages with real click drops or searches sitting in positions 5-20 (close to Page 1).
3. **Always run live search & crawl checks:** Call `seo_check_serp_and_keywords` and `seo_site_crawl_and_links` to catch three high-ROI issues even without Google connected:
   - **Slipping Pages (Content Decay):** Tracked pages dropping from earlier snapshots (for example moving from #4 down to #11) or showing outdated years (`2024` or `2025`) in titles and copy.
   - **Competing Own Pages (Cannibalization):** Multiple pages from the user's own domain showing up for the exact same search (`own_urls_seen_json`), oscillating between snapshots, or sharing nearly identical page titles and main headlines.
   - **Silent Breakages (Drift):** Pages that recently lost their headline, gained an accidental hidden-from-Google flag, or dropped raw text readability.

## 2. Clear Decision Matrix (Refresh vs Merge vs Differentiate)
Never give vague advice like *"update your blog"*. Give one decisive verdict per flagged page:
- **Surgical Refresh (Keep & Upgrade):** Page still matches the buyer's search, yet looks dated or misses sections that current Page-1 winners cover. Give the exact new title, updated stats/year, 1-2 missing Q&A sections, and a fresh comparison table.
- **Merge & Redirect (Combine Two Overlapping Pages):** Two own pages target the exact same buyer intent and split clicks. Pick the stronger main URL, list the unique paragraphs to move into it, and instruct the user to redirect the weaker URL to the main one.
- **Differentiate (Split Distinct Angles):** Two pages overlap superficially, yet serve different buyers (for example a beginner overview vs a pricing comparison). Rewrite each title, headline, and opening answer so Google and AI clearly see which page fits which question.

## 3. Plain-English Output & Verification
- In default **Simple Mode**, never say *"cannibalization"* or *"content decay"* unglossed. Say **"Two of your pages are competing against each other"** and **"Older pages starting to slip in Google"**.
- Limit each check-in to the **top 3 highest-impact refreshes** with ready-to-paste copy validated by `seo_lint_draft`.
- Save the #1 refresh via `seo_manage_missions` and offer live verification via `seo_verify_shipped_live` once updated.
