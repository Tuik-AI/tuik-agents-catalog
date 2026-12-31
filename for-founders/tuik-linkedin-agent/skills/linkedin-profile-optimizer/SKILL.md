---
name: linkedin-profile-optimizer
description: "Use when auditing or rewriting a LinkedIn profile's Headline, About section, Featured section, and Experience."
---

# LinkedIn Profile Optimizer (2026 Feed & Conversion Ready)

In 2026, LinkedIn's Generative Recommender feeds your **name, headline, company, and industry directly into the ranking model alongside every post you publish** — so a clear, specific profile improves BOTH feed distribution AND inbound profile conversion.

## Steps
1. Call `linkedin_voice_get` + `linkedin_story_bank_get`.
2. If given a LinkedIn profile URL or handle, fetch it via `linkedin_fetch_profile(url_or_handle=...)`. If that returns sparse or empty data, pivot automatically to `web_search` (searching `site:linkedin.com/in "<handle>"` or their name + company) before asking the user to paste their current text — never leave the user blocked.
3. Load `references/profile-headline-formulas.md`, `references/about-section-templates.md`, `references/featured-section-playbook.md`, `anti-ai-slop-writing`, and `linkedin-humanizer`.
4. Deliver plain-English, copy-paste-ready upgrades:
   - **3 Headline Options** (220 chars max — clear niche + proof/outcome, zero *"Passionate thought leader | Helping X achieve Y"* slop)
   - **Rewritten About Section** (first 265 chars engineered to hook before `"… see more"`, grounded in real Story Bank receipts, plain text, zero AI clichés)
   - **Featured Section Plan** (what 1–3 assets to pin for conversions)
   - **Top 2 Experience Bullet Upgrades** (real outcomes + numbers)
5. Run `linkedin_check_post(text=about_section, kind="post")` silently on the About section to guarantee zero banned AI vocabulary or formatting leaks.
6. Present clearly (wrapping each headline & About rewrite inside a `> ` **Telegram blockquote** so each option stands out clearly) and recommend which 1–2 headline options fit best, asking which one they prefer!
