---
name: contact-enrichment
description: Use when finding or verifying work emails, phone numbers, or missing profile details for leads.
---

# Contact Enrichment and Verification

## Two-Stage Qualify-Then-Enrich Flow (Fast & Cost-Efficient)
- NEVER enrich raw unfiltered social dumps containing recruiters, vendors, or LinkedIn company pages. Always qualify/shortlist first so you enrich only the top 5–20 real human buyers.
- `ls_enrich_contacts` automatically skips LinkedIn `/company/` and `/showcase/` pages, enforces a strict wall-clock deadline so runs never hang, checks the local identity cache first (`$0` on cache hits), and tags each enriched profile with `geo_fit` against the Active ICP's target countries (`in_target_geos` / `outside_target_geos` / `unknown`).
- When the user only wants to verify LinkedIn title, company, and country against their target geos before paying for work email lookup, run `ls_enrich_contacts` with `find_email: false` (~$0.002/profile).

## Pre-Run Rules
- ALWAYS show the contact count, fields requested (profile qualification, work email, phone, or both), and realistic estimated USD cost based on measured fast-cascade rates (~$0.002/profile, ~$0.002–$0.005/email with verification, ~$0.03/phone, $0 on cache hits, ~100 emails ≈ $0.20–$0.50, ~1,000 emails ≈ $2–$5) and wait for explicit approval before calling `ls_enrich_contacts` (unless enrichment was already approved in the combined sourcing+enrichment plan).
- **No Silent Multi-Pass Runaway Loops:** On large lists (>500 contacts), if a pass hits its time budget (`skipped_timeout > 0`), report the exact progress counts to the user (and honor any mid-run user check-in or stop request) instead of silently launching 3+ consecutive 5-minute passes without updating them.

## Verification Honesty and Anti-Fabrication
- Always report verification counts separately and honestly:
  - **Verified Deliverable:** confirmed deliverable
  - **Risky / Catch-All:** domain accepts all addresses, caution advised
  - **Invalid / Not Found / Skipped:** no valid email returned (separate missing identifiers and skipped company pages)
- Never treat catch-all or unverified addresses as verified, and NEVER guess email patterns (e.g. `first.last@domain.com`).
- When enriched, the active list updates automatically so the next step can display cards inline (≤100 leads), push to HubSpot/Pipedrive/Attio, or sync to Google Sheets.
