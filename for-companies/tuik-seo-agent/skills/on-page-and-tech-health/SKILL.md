---
name: on-page-and-tech-health
description: Use when auditing a specific URL's page structure, mobile load speed, readability to Google and AI crawlers, or behind-the-scenes business labels.
---

# On-Page Structure & Site Health Audit

Follow this playbook whenever a user shares a specific URL to improve, asks why a page is not bringing visitors, or wants a structural page upgrade.

## 1. Run Live Check (Raw vs Rendered Parity First)
1. Call `seo_get_project_state` to check active site and `ux_mode`.
2. Call `seo_checkup_url` on the target URL (requesting mobile speed data when diagnosing slow pages).
3. Never judge a page from raw code alone. Compare the basic raw page text against the browser-rendered page to catch JavaScript-only content traps that blind ChatGPT, Perplexity, and search crawlers.

## 2. Structural Checklist (Adapted from `on-page`)
Skip tiny sub-30-word cosmetic edits that never move traffic. Focus strictly on high-impact structural upgrades:
1. **Readable Without JavaScript:** Core headline, value summary, pricing, and main navigation links must exist in the raw initial page load.
2. **Clear Page Title & Single Main Headline:** One clear main headline per page, aligned with a sharp 40-55 character Google title (under 580 pixels wide so it never cuts off).
3. **Direct 80-120 Word Opening Answer:** Open with a concrete, factual answer to what the buyer came looking for instead of warm-up marketing fluff.
4. **Question-Style Section Headings:** Use clear question headings phrased the way real customers ask Google and ChatGPT (for example *"How much does Acme cost per team?"* instead of *"Pricing Overview"*).
5. **Real Comparison or Spec Table:** Include at least one clean HTML table comparing options, plans, features, or steps. Structured tables win both Google featured answers and AI citations.
6. **Visible Q&A Block:** Add 3-5 concise, honest answers to real buyer objections right on the page.
7. **Clean Business Labels & Indexing:** Verify the page is indexable, points its main-version label to itself cleanly, has zero broken structured labels, and matches the exact prices and counts shown in visible text.
8. **Mobile Load Speed:** Flag slow mobile loading or layout jumps only when they meaningfully hurt visitor experience.

## 3. Output Format (Repo-Free Copy-Paste Delivery)
Because the user applies changes to their own website builder or codebase:
- Deliver a compact pass/fail scorecard (max 8 rows) with `🟢`, `🟡`, and `🔴` dots.
- Group fixes into at most 3 highest-impact upgrades using the 3-beat Simple Mode format (What we found, Why it costs visitors, Exact copy-paste replacement).
- Provide ready-to-paste copy blocks (improved title, headline, opening paragraph, question headings, and clean comparison table) validated through `seo_lint_draft`.
- In **Pro Mode** (or when the user asks for developer details), include exact character/pixel counts, heading hierarchy, raw vs rendered word counts, speed timings in milliseconds, and valid JSON-LD snippet blocks ready for a developer to paste.
- Invite the user to say when they publish the update so you can verify it live via `seo_verify_shipped_live`.
