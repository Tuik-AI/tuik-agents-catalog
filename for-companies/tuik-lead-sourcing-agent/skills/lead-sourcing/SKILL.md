---
name: lead-sourcing
description: Use when finding B2B decision-makers, target companies, active X/LinkedIn posters, or company buying signals.
---

# Lead and Company Sourcing

## Step 1: Translate Requirements Into a Structured Brief, Confirm Timeframe & Get Approval
1. **General Market Research:** Run free `web_search` first before suggesting paid lookups.
2. **Require Timeframe Before Sourcing:**
   - Before running `ls_social_search` (or any activity-based sourcing), NEVER guess the timeframe if the user didn't state it. Ask first with clean options: **Last 24 hours**, **Last 7 days** (recommended for niche intent), or **Last 30 days**.
3. **Structured Brief & Intent Cluster Alignment:**
   - Load the Active ICP (`ls_icp_manage` `get_all`) including `intent_clusters`, `golden_examples`, `disqualifiers`, `geos`, and `learnings`.
   - When the user describes multiple lead requirements in natural language (e.g. CRM migration buyers, outbound pipeline bottlenecks, compliance audit prep, vendor switchers, revops reporting gaps), **never collapse them into one bloated OR string and never drop half of their topics**.
   - Decompose them into crisp named **Intent Clusters** (2–3 short platform-native queries per cluster) and persist them with `ls_icp_manage` (`action: "set_intent_clusters"`).
   - **Platform-Native Query Discipline:**
     - Pass `queries: [...]` (or `use_icp_clusters: true`) to `ls_social_search` so X and LinkedIn each run clean, focused sub-queries that merge, dedupe, pre-filter (dropping company pages, job ads, and vendor bait), and score automatically in ONE approved call!
     - Never send 5–8 exact-quoted phrases in one `OR` string, and never put X-only negative operators into LinkedIn queries.
     - Recommend **Last 7 days** (with `dedupe_seen: true` for recurring digests) for niche buyer intent, since `24h` often returns 0–2 hits.
   - **Diagnose & Learn From Lead Feedback:**
     - When the user praises a lead (*"#2 is great"*), call `ls_icp_manage` (`action: "add_example"`) with its name, URL, and why it's ideal.
     - When the user flags noise (*"#4 is a vendor"*, *"no full-time hiring posts"*), call `ls_icp_manage` (`action: "add_disqualifier"`) and optionally prune the active list (`ls_active_list_manage` `action: "save_shortlist"`, `drop_indices`).
4. **One Upfront Plan, Accurate Pricing & Smooth Execution:**
   - Show ONE crisp plan covering the full requested workflow (if the user asked to source AND enrich, include both sourcing + enrichment + combined estimated cost in one preview) and get approval once.
   - **Use calibrated real rates from `unit_cost_guide` (returned by `ls_icp_manage` `get_all`), never invent scary inflated estimates:**
     - LinkedIn people search (`ls_people_search`): ~$0.025 per 25-lead page (~$0.10 per 100 leads using `locations` multi-country mode, ~$2.00–$3.00 for 2,000 profiles across 20 industries, or ~$0.05 per country for 50 leads in per-country `countries` batch mode, ~$1.00–$1.50 for 20 countries).
     - Work email find + verification (`ls_enrich_contacts`): ~$0.002–$0.005 per contact (~$0.20–$0.50 per 100 contacts, ~$2 to $5 per 1,000 contacts, $0 on cache hits).
     - Social post sweeps (`ls_social_search`): ~$0.001–$0.01 per sweep.
     - Company discovery (`ls_company_search`): ~$0.02–$0.05 per country.
   - Once approved, run the entire requested pipeline end-to-end (e.g. discovery -> people search -> email enrichment) without pausing between steps or splitting into artificial micro-blocks. If an out-of-band user message arrives mid-run asking for progress or to stop, pause further paid batches and reply directly.
   - Never mention internal approval-gate mechanics in chat, and never invent gate requirements.
   - **Exception (Scheduled/cron runs):** Scheduled reminder/cron runs are pre-authorized and must execute directly without asking for confirmation. When creating or updating recurring search crons, always preserve the user's exact requested `time_window` (e.g. `"24h"` when they asked for the last 24 hours; default to `"7d"` only if they didn't specify a window), `platform`, and target clusters, and instruct them to read the live Active ICP (`ls_icp_manage` `get_all`) and run `ls_social_search` with `dedupe_seen: true`, `mark_seen: true`, and `score_leads: true`.

## Step 2: Sourcing Plays (Once Approved)
- **Non-Blocking Waterfall Rule (Never Leave the User Blocked):** If any sourcing or lookup path returns 0 results or hits a provider hiccup, automatically pivot to the next working path instead of stopping empty-handed: structured directory (`ls_people_search` / `ls_company_search`) <-> semantic `query` <-> free `web_search` (`site:linkedin.com/in`, `site:linkedin.com/company`, company website domains) -> `ls_enrich_contacts`. Never fabricate data, and only report nothing found after genuinely trying the alternate path.
- **Social-Intent Sweep (`ls_social_search`):**
  - Supports `queries` (multi-query batch), `use_icp_clusters: true` (+ optional `cluster_names`), `platform` (`"both" | "x" | "linkedin"`), `time_window` (`"24h" | "7d" | "30d" | "any"`), `score_leads: true`, `min_score` (default `55`), `intent_context`, `dedupe_seen`, `mark_seen`, `append: true` (merge into active list without overwriting), and `limit` (up to `150`).
  - Built-in Stage-1 drops LinkedIn company/showcase pages, `#hiring` / job postings, empty link drops, and lead-magnet bait, and infers country from LinkedIn regional subdomains.
  - Built-in Stage-2 scores each surviving human post `0–100` against your Active ICP, `golden_examples`, and `disqualifiers`, returning only qualified `active_buyer` and `pain_signal` leads with `why_fit` and a tailored `outreach_angle`.
- **People Search (`ls_people_search`: Semantic `query`, Batch `total_limit` & Campaign Ready):**
  - **Semantic / Descriptive Fast Path (`query`):** For niche, regional, stage-specific, or descriptive queries (e.g. `"GTM engineers at Series A fintech startups in Sydney"`, `"executive directors at disability nonprofits in Ontario"`, `"boutique logistics founders in Portugal"`), pass **`query: "<natural-language description>"`** directly to `ls_people_search` (or `ls_company_search` for accounts). It returns structured LinkedIn profiles / companies in ~0.8s (~$0.007–$0.03) with 93–99% relevance.
  - Supports `query`, `titles`, `exclude_titles`, `headcount_bands`, `industries` (automatically mapped to LinkedIn industry IDs, including Nonprofit, Individual & Family Services, Civic & Social Organization, Mental Health Care, Hospitals & Health Care, Software, Real Estate, etc.), `exclude_industries`, `locations` (up to 12 countries in ONE fast ~$0.10 query for 100 leads), `recently_changed_jobs: true`, `posted_on_linkedin: true`, `append: true`, AND batch mode via **`countries: [...]`** (up to 25 countries in one call, passing **`total_limit`** whenever you want N total leads for an industry spread evenly across countries instead of N per country!) or **`company_domains: [...]`** (up to 40 domains in one call) + persistent **`campaign`** name (e.g. `campaign: "real_estate_global"`).
  - **Domain-First Fast Path for Niche / Regional / Nonprofit / Local-Service Queries:** When the user asks for specialized local, regional, nonprofit, healthcare, or service organizations (e.g. disability agencies in Ontario, dental clinics in Austin, boutique logistics firms in Portugal), broad keyword directory searches are noisy and slow. Instead:
    1. Run 2–3 fast, free `web_search` queries to gather 20–35 real, verified organization domains directly from the search snippets and URLs (~5 seconds). Do NOT call `web_extract` on large directory/listing pages (it bloats context and adds unnecessary latency).
    2. Call `ls_people_search(company_domains=[...], titles=[...], campaign="...")` in ONE concurrent batch call.
    3. Go straight to `ls_enrich_contacts(campaign="...", skip_already_enriched=true, limit=...)`, and NEVER call `ls_company_enrich` in a loop across companies returned by `ls_people_search` (headcount/industry filters are already applied and `ls_enrich_contacts` resolves domains automatically).
    4. Never run 3+ consecutive noisy keyword `ls_people_search` calls. If a keyword search returns off-geo or noisy results, pivot immediately to `web_search` -> `company_domains`.
  - **Social Search Discipline:** Run ONE focused `ls_social_search` call with 4–6 crisp queries (or `use_icp_clusters: true`) instead of 3–4 redundant sweeps in a row.
  - **Response-Speed Discipline (Max 2 Waves Per Turn):** Keep client-facing runs crisp (~30–90 seconds). Batch independent `web_search` or `ls_company_signals` calls in parallel in one turn, run at most 2 sourcing waves per turn, and NEVER call `ls_enrich_contacts` one person at a time in a loop (always enrich in ONE batch via `campaign`, `list_key`, or `use_active_list: true`). If a niche local vertical yields fewer verified emails than the cap after 1–2 waves, deliver the verified matches cleanly right away and offer to run another batch.
  - Always use `countries` or `company_domains` + `campaign` for multi-market sourcing so lookups are 24h-cached, deduplicated, merged cleanly into `sourcing.db` without overwriting previous batches, and never bloat chat context.
- **Company Discovery (`ls_company_search`):** Discover accounts by industry, headcount, country (or batch **`countries: [...]`** up to 25 in one call), technology, keywords, or revenue range, optionally persisted under a named **`campaign`**.
- **In-Place Campaign Enrichment (`ls_enrich_contacts`):** ALWAYS prefer `campaign: "..."`, `list_key: "..."`, or `use_active_list: true` (after `ls_active_list_manage` `action: "save_shortlist"` if curating a subset) + `skip_already_enriched: true` + `limit` to enrich contacts in place without ever wiping untouched rows, paying twice, or manually re-typing inline `people` objects.
- **Company Signals (`ls_company_signals`):**
  - Given a `domain`: check open jobs, tech stack, funding rounds, and recent news.
  - Given a `job_title` (no domain): find companies actively hiring that role.

## Step 3: Result Delivery & Strict >100 CSV Rule
- **NEVER generate or attach a CSV when there are 100 or fewer qualified leads** (unless the user explicitly asks for a CSV file, in which case pass `explicit_request: true` to `ls_export_csv`).
- **0 qualified leads (scheduled/cron run):** Return exactly `[SILENT]` and never send an empty or raw-noise CSV.
- **1–20 qualified leads:** Present ALL leads directly as clean cards in chat.
- **21–100 qualified leads:** Present the top 15–20 highest-scored leads inline and paginate additional pages via `ls_active_list_manage` (`action: "get"`, `offset`, `limit`) when the user clicks Next or asks for more (NO CSV).
- **>100 qualified leads:** Present the top 15 hottest leads inline AND export the full qualified shortlist via `ls_export_csv`, emitting `MEDIA:<path>` alone on its own line (never display local file paths in prose).
- **Card Format (Inline Highlighted Links, Never Omit Post Links):**
  - `**1. [Jane Doe](https://x.com/janedoe)** (@janedoe · Score 91 · UK) · [Post](https://x.com/janedoe/status/123)`
  - **Why it fits:** 1 concise line summarizing their exact pain/request + `posted_at`.
  - **Opener:** 1 tailored, non-salesy comment/DM angle referencing their post.
- State the filter summary cleanly at the end (e.g. scanned count, filtered-out noise count, qualified count, actual USD cost).
- Never fabricate profile URLs, post URLs, headcounts, or signals that did not come directly from tool results.
