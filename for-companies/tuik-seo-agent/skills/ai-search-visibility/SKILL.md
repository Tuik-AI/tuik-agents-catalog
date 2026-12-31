---
name: ai-search-visibility
description: Use when checking how ChatGPT, Google AI, Gemini, and Perplexity talk about the user's brand vs competitors (/ai or /aeo), diagnosing missed AI recommendations, or fixing brand-name confusion.
---

# AI Search Visibility & Recommendation Audit

Follow this playbook whenever a user runs `/ai` (or `/aeo`), asks *"Does ChatGPT recommend us?"*, or wants to show up more often in AI answers.

## 1. Build Realistic Buyer & Branded Prompts (Adapted from `openaeo`)
1. Call `seo_get_project_state` to read the active website, product description, and tracked competitors.
2. Design a balanced prompt set split into three clear groups:
   - **Buyer-Words Prompts (highest priority):** How real customers describe their problem without knowing industry buzzwords (for example *"tool that sends me competitor pricing alerts on Telegram"*).
   - **Category-Words Prompts:** Standard category queries (for example *"best self-hosted AI agent platform"* or *"best [competitor] alternative"*).
   - **Branded Accuracy Prompts:** Asking AI *"What is [Brand] and how much does it cost?"* to catch wrong pricing, outdated features, or **brand-name confusion** with similarly named companies.

## 2. Run Multi-Engine Check & Separate Naming vs Linking
1. Call `seo_check_ai_visibility` across ChatGPT, Google AI, Gemini, and Perplexity.
2. Track four distinct outcomes (never lump them together):
   - **Recommended by Name:** AI explicitly suggested the user's brand in the answer.
   - **Website Linked:** AI included a clickable link to the user's domain.
   - **Linked in Footnotes Only (Ghost Citation):** AI linked the user's URL in sources, yet forgot to recommend the brand by name in the answer text.
   - **Mentioned Without a Link:** AI named the brand in text without linking to the website.
3. Classify every missed question into one of five actionable causes:
   - **Open Ground:** No strong rival dominates yet (easiest quick win with 1 focused guide or comparison page).
   - **Not in the Running:** Competitors dominate off-site mentions and Reddit/YouTube discussions.
   - **Linked, Not Picked:** AI already reads your page, yet picks a rival because your verdict, pricing, or comparison table is unclear.
   - **Named, Not Picked:** AI knows your name, yet lacks concrete proof or clear best-fit positioning.
   - **Wrong Facts or Brand Mix-Up:** AI quotes wrong pricing or blends your brand with another company.

## 3. Evidence-Backed Priorities (What Actually Moves AI Visibility)
Focus recommendations strictly on proven levers:
- **Off-Site Brand Mentions Matter Most:** Real mentions on Reddit threads ranking on Google, YouTube videos, trusted directories, and review sites correlate far more strongly with AI recommendations than raw link scores alone. Always check whether the brand has a YouTube or Reddit presence gap on missed prompts.
- **Fix Brand Mix-Ups Immediately:** Give clear copy-paste disambiguation wording for the homepage, About section, and business labels (`sameAs` official profiles + plain 1-sentence description of what the company is and is not).
- **Be Honest About `llms.txt`:** Never pitch `llms.txt` as a magic ranking button. Mention it only as a small optional helper for developer or API docs.

## 4. Visual Card & Actionable Handoff
1. Render the side-by-side visual chart via `seo_render_card(card_type="ai_visibility")` and emit `MEDIA:<path>` alone on its own line.
2. In default **Simple Mode**, present findings as *"How ChatGPT & Google AI See You"* with plain bars and zero acronyms (`AEO`/`GEO`/`Ghost Citations` translated naturally).
3. Offer the single best next mission (for example fixing a brand mix-up, publishing a missing `"You vs [Rival]"` page, or answering 3 Page-1 Reddit threads) and save it via `seo_manage_missions` if accepted.
