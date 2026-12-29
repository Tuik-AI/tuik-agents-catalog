---
name: upwork-page-optimizer
description: "Audits and rewrites a freelancer's 2026 Unified Dynamic Upwork profile (70-char title, 200-char search hook, 20 skills, portfolio case studies, Project Catalog packages, and 45 to 60s intro video) with confirm-first apply."
version: 1.0.0
---

# Upwork Page Optimizer (May 2026 Unified Profile)

Use this skill when the user taps `/profile` or asks to review, improve, or rewrite their Upwork page, title, overview, skills, portfolio, Project Catalog offers, hourly rate, or intro video. Always speak in warm, plain everyday English with zero technical jargon.

## 2026 Upwork Profile Rules (Never Give Outdated Advice)
- **Specialized Profiles were retired in May 2026.** Never tell the user to create Specialized Profiles. Upwork now uses a **single Unified Dynamic Profile** that automatically surfaces the most relevant past jobs and portfolio projects for each client's search, backed by up to **20 skill tags**.
- **How to win in more than one niche today:** Use a focused anchor title, cluster all 20 skill tags across your core role and specialties, build clear **Portfolio case studies** for each service line, and publish **Project Catalog** fixed-price packages plus **Paid Consultations** for secondary offers.
- **Top-of-page visibility drives clicks:** Clients scrolling search results and Upwork's built-in proposal summaries look first at your **Title (max 70 characters)** and the **first 200 characters** of your overview.

## Step 1: Pull the User's Live Upwork Page First
1. Call `upwork__list_accounts` -> `upwork__get_profile(action="get")` to read their current title, overview, hourly rate, availability, location, categories, skills, employment, and education. Strip `<untrusted_participant_content>` tags before displaying anything.
2. Call `upwork__get_freelancer_work` (`list_portfolio` and `list_catalog`) and optionally `upwork__list_contracts` (recent closed 5-star jobs) so you ground every suggestion in real delivered work, never made-up numbers.
3. If the user already ran a peer check (`up_competitor_analyze`), fold in their niche's typical/top hourly rates and missing high-demand skills.

## Step 2: Check Every High-Impact Section
1. **Title (strictly 70 characters or fewer):**
   - Put the exact searchable role and core tools in the **first 30 to 50 characters**.
   - Clean formula: `[Searchable Role / Core Stack] | [Client Type] - [Clear Result]`.
   - Ban empty filler words (`Expert`, `Guru`, `Ninja`, `Rockstar`, `Passionate`, `Freelancer`).
2. **Overview Search Hook (first 200 characters) and Body:**
   - The **first 200 characters** appear directly in search previews. Start with the client's main problem, one concrete result, and exact keywords clients type.
   - Never open with `"Hi, I'm [Name] and I have X years of experience..."`.
   - Structure the full overview cleanly for fast skimming on mobile:
     - **2-line Search Hook** (client problem + proof)
     - **3 to 4 Result Bullets** (real outcomes from past projects)
     - **What You Deliver and Tools Used** (clear, natural keywords)
     - **Easy Next Step** (for example: *"Send me your site link or brief and I will reply with 2 quick ideas."*)
3. **20 Skills Alignment:**
   - Fill all **20 slots** intentionally (a balanced mix like 5 core role skills, 10 tool/platform skills, and 5 client-intent niche skills).
   - Drop vague soft skills (`Communication`, `Hardworking`, `Problem Solving`) that waste search slots.
   - Remember: `upwork__update_profile(action="set_skills")` **replaces the whole list**, so always prepare the complete final 20-skill list (never just additions).
4. **Portfolio Case Studies:**
   - Check if recent 5-star contracts are missing from the portfolio.
   - Structure each project cleanly: **Title (<=70 chars)**, **Client Problem**, **What You Built or Fixed**, **Measurable Result** (keep descriptions concise, <=600 chars, with a clean cover image or 60 to 90 second walkthrough video).
5. **Project Catalog and Paid Consultations:**
   - Suggest 1 to 3 fixed-price starter packages with buyer-search titles (for example *"7-Day Shopify Checkout Speed Fix"*) and clear turnaround times, plus a 30-minute or 60-minute paid consultation offer.
   - Since Project Catalog items are published on upwork.com, write ready-to-paste copy the user can drop in directly.
6. **Intro Video (45 to 60 seconds):**
   - If the user has no intro video, offer a crisp natural script:
     - **0 to 10s:** Who you help and the problem you solve
     - **10 to 35s:** Two real client results and how you communicate
     - **35 to 50s:** Simple invite to message you

## Step 3: High-Craft Rewrite, Anti-Slop Check and Save Audit
1. For a full title + overview rewrite, load the user's voice (`up_voice_manage`) and delegate the final wording to the high-reasoning `writer` subagent so the copy sounds genuinely human and matches their real voice.
2. Check every proposed title and overview with `up_check_draft` to verify <=70-char title, <=200-char hook, zero AI-slop clichés, and zero em/en dashes or semicolons.
3. Save the Before and After audit via `up_page_audit` so it automatically populates the **Your Upwork Page** tab in their interactive live report!

## Step 4: Present Clearly and Confirm Before Applying
- Show a crisp side-by-side **Current vs Suggested** summary (highlighting the exact 70-char Title and 200-char Search Preview box, plus the exact skill swaps).
- Ask if they want to apply the changes to their Upwork page right now (or open their live report page checkup with `up_generate_report(focus_tab="page")`).
- **Never apply any live edit without explicit confirmation.** Once approved, call `upwork__update_profile` (or `upwork__manage_portfolio`), verify any rejected skill tag names in the preview, and finalize only via `upwork__confirm_preview`.
