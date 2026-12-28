---
name: icp-discovery
description: Use when defining, inspecting, switching, or refining Ideal Customer Profiles (up to 3 slots).
---

# ICP Discovery and Management

## Slots and Active Focus
- Store up to 3 ICP slots using `ls_icp_manage` (`action: "get_all"` / `"upsert"` / `"switch"` / `"delete"`).
- Always show which ICP slot is currently active when confirming targeting or starting a search.
- Each ICP slot holds structured targeting (`target_titles`, `adjacent_titles`, `industries`, `headcount_bands`, `geos`, `exclusions`, `pain_points`, `languages`), an optional verbatim **`brief`** field (up to 64 KB via `upsert`, retrieved via `get_brief`, so long briefs/URLs survive context compaction), PLUS:
  - **`intent_clusters`:** Named social-search playbooks (`{name, description, x_queries, linkedin_queries, platforms}`) updated via `action: "set_intent_clusters"` so both interactive runs and daily schedules always stay aligned with the user's latest intent.
  - **`golden_examples`:** Model buyer posts/leads (`{name, url, why_great}`) saved via `action: "add_example"`.
  - **`disqualifiers`:** Explicit bad-fit patterns (`vendors`, `agencies self-promoting`, `#hiring`, `VA promos`) saved via `action: "add_disqualifier"`.

## Three Onboarding Paths
Offer whichever fits what the user has right now:
1. **CRM Won-Deals Path:** If HubSpot, Pipedrive, or Attio is connected (`ls_integrations_status`), read won deals and companies via `ls_crm_read`, extract common industries, employee sizes, geographies, and buyer titles, and draft the ICP for approval. If not connected, generate a 1-click sign-in link via `ls_connect_integration`.
2. **Website Domain Path:** Start with free `web_extract` (and `web_search` if needed) on the user's company domain to extract their product value proposition, likely buyer personas, and target segment, then present the draft for user confirmation. If you want to enrich firmographics or buying signals with paid `ls_company_enrich` or `ls_company_signals`, show a brief target and estimated cost preview and get explicit user confirmation BEFORE calling either tool.
3. **Quick Q and A Path:** Ask concise, airy questions (one sentence per line, blank line between) covering what they sell, target company size/industry/geo, primary buyer titles, and buying-intent signals.

## Adjacent Role Discovery
Before saving a new ICP, suggest 2-4 neighboring buying-committee titles the user may also want included (for example, adding Revenue Operations or Head of Growth alongside VP Sales) so they can include or skip them easily.

## Evolving ICP Learnings & Example-Driven Feedback
- Whenever the user gives durable feedback during chat (e.g. "all industries allowed", "don't exclude companies under 10 people", "focus on these 13 countries"), update the structured ICP fields (`upsert`) AND save concise learnings (`add_learning`, up to 600 chars each, max 12).
- When the user says a specific lead was ideal (*"#2 is great"*), call `add_example` so the buyer-intent scorer prioritizes similar leads.
- When the user rejects a vendor/recruiter pattern, call `add_disqualifier` so future runs filter it out automatically.
- If they ask to drop an old rule, call `ls_icp_manage` with `action: "forget_learning"` (`pattern: "..."`).
- Never delete an ICP slot without asking for confirmation first.
