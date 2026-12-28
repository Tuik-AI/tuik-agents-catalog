---
name: contact-enrichment
description: Enrich candidate LinkedIn profiles and find/verify work emails and optional phone numbers (cache-first, confirm-first, honest verification reporting).
---

# Candidate Contact Enrichment & Verification

## When to Use
- The recruiter asks to find emails, verify emails, enrich LinkedIn profiles, or find phone numbers for their active candidate shortlist or specific named candidates (`/enrich`).

## Procedure
1. **Check the Active Shortlist & Preview Cost First:**
   - Call `rc_shortlist_manage(action="get", limit=25)` to see how many candidates need enrichment (note any who already have emails from their CVs, those won't waste credits!).
   - Present a crisp confirm-first preview:
     - **Candidates:** Count (e.g. Top 10 shortlisted candidates missing email)
     - **Lookup Scope:** Verified work email (plus optional personal email fallback or phone only if requested)
     - **Estimated Cost:** ~$0.002–$0.005 per contact for verified work email (+ ~$0.05–$0.07 if personal email fallback is enabled on misses, + ~$0.06 per verified phone if enabled). Cached contacts cost $0
   - Ask: **"Ready to enrich these contacts?"** and wait for explicit approval.

2. **Run Enrichment & Report Verification Honestly:**
   - Once approved, call `rc_enrich_candidates(use_active_list=true, find_email=true, include_personal_email=..., find_phone=..., verify_email=true, limit=...)`. Pass `include_personal_email: true` only when the recruiter wants personal-email fallback for passive/stealth candidates whose work email wasn't found.
   - Always separate counts clearly:
     - **Verified Deliverable** (safe to email)
     - **Risky / Catch-All** (domain accepts all mail, send cautiously)
     - **Not Found / Needs LinkedIn** (never invent an email address!)
     - **Cache Hits** ($0 repeat lookups)
   - Display updated candidate cards cleanly and offer to draft personalized outreach or export the enriched shortlist.
