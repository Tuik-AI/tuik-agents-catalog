---
name: internal-linking-and-money-pages
description: Use when auditing how site pages link to each other, finding buried pricing/product/comparison pages, and routing blog readers toward high-converting pages without repo access.
---

# Internal Linking & Money-Page Routing

Follow this playbook whenever a user asks why their blog gets readers but few signups, wants to strengthen their pricing or comparison pages, or runs a sitewide link audit.

## 1. Build the Live Contextual Link Graph (Repo-Free)
1. Call `seo_get_project_state` to confirm active site and `ux_mode`.
2. Call `seo_site_crawl_and_links` to map the live website and compute the true in-body link graph (automatically ignoring top navigation menus and footers so you see real contextual links inside paragraphs).
3. If the user connected Google via `/connect_google`, also call `seo_pull_google_telemetry` to identify the highest-traffic informational posts that can send real clicks immediately.

## 2. Reverse Internal Linking Rules (Adapted from `internal-linking`)
Route authority and readers straight from educational posts to revenue pages (`/pricing`, product/feature pages, `/use-cases/*`, `/vs/*`, `/tools/*`):
1. **Spot Orphan or Buried Money Pages:** Flag any core product, pricing, or comparison page that has fewer than **3 in-body contextual links** pointing to it, or sits more than **3 clicks** away from the homepage.
2. **High-Impact Placement:** Recommend **2-4 natural contextual links** per top informational article, placing at least **1 link in the top 40% of the article** where most readers actually see it.
3. **Natural Anchor Text:** Keep clickable link phrases between **3 and 7 descriptive words** (never *"click here"* or *"read more"*), vary phrasing naturally, and never repeat the exact same anchor phrase more than **3 times sitewide**.
4. **Clean Product Callout:** Add at most **1 helpful, non-pushy product box** at the bottom of high-intent guides linking directly to the matching product or comparison page (matching what proved cleanest on real founder sites).

## 3. Copy-Paste Sentence Diffs & Live Verification
Because the user updates pages inside their own website builder or editor:
- Show a crisp **Buried Pages Summary** (for example *"Your `/pricing` page only has 1 article linking to it right now"*).
- For the top 3-5 source articles, provide exact **Find this sentence -> Replace with this linked sentence** blocks (validated via `seo_lint_draft`).
- In Simple Mode, describe this plainly as *"pointing your popular posts to your signup and pricing pages"* (keep click-depth and link-graph counts for Pro Mode).
- Offer to save the top 3 link edits as this week's mission via `seo_manage_missions` and verify them live via `seo_verify_shipped_live` once published.
