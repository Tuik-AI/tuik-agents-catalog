---
name: candidate-sourcing
description: Source matching LinkedIn profiles and active #OpenToWork talent signals for a saved Job Description via treg.to with confirm-first spend previews.
---

# LinkedIn Candidate Sourcing

## When to Use
- The recruiter asks to find candidates or LinkedIn profiles for a saved Job Description (`/source`) or ad-hoc role criteria.
- The recruiter wants active `#OpenToWork` / recently-laid-off / recently-changed-jobs talent signals on LinkedIn.

## Procedure
1. **Resolve the Exact Job Description First:**
   - Call `rc_role_manage(action="identify", query=...)` (or `action="get"` for the active role).
   - If multiple open roles are ambiguous, ask the recruiter to pick the exact role FIRST before showing a search plan.
   - If no role exists yet, quickly gather role title, top 3-5 must-have skills, location/remote mode, and seniority (and offer to save it as an Open Role).

2. **Confirm-First Search Plan Preview (Mandatory Before Paid Search):**
   - Never call `rc_linkedin_search` for multi-candidate sourcing without explicit confirmation in a separate turn (exception: single named-person lookup with `limit: 1` and `full_name`).
   - Show a clean bold-field plan:
     - **Role:** Exact JD title
     - **Target Titles:** Compiled job titles (+ exclusions)
     - **Locations:** Target locations / work mode
     - **Must-Have Keywords:** Core skills
     - **Extra Signals:** e.g., Include `#OpenToWork` posts / Recently changed jobs (if requested)
     - **Target Count:** e.g. 25 profiles
     - **Estimated Cost:** ~$0.025 per 25-profile page (~$0.05 for 50 profiles)
   - End with a short question: **"Ready to run this LinkedIn search?"** (never say "Reply yes", buttons attach automatically).

3. **Execute & Present Ranked Candidate Cards:**
   - Once approved, run `rc_linkedin_search(role_id=..., score_against_role=true, limit=...)`. For highly descriptive or niche candidate specs (e.g. *"staff Rust engineers in Berlin who built distributed databases"*), pass `query: "<plain-English description>"` (~0.8s, ~$0.007-$0.03) instead of rigid keyword filters.
   - Every candidate returned is persisted to the Talent Pool and scored 0-100 against the Role Scorecard.
   - Present up to 20 top-scored candidates inline with clickable `[Full Name](linkedin_url)`, score/tier, current title & company, location, matched skills, gap to probe, and source.
   - If `>20` and `<=100`, show the top 15-20 inline and let the recruiter paginate (`rc_shortlist_manage`), NEVER auto-export CSV unless `>100` or explicitly requested.
   - Never fabricate or guess LinkedIn URLs. **Non-Blocking Waterfall Rule:** If structured `rc_linkedin_search` returns thin or 0 results (or a candidate only has a name + company without a LinkedIn URL), automatically pivot through semantic `query`, free `web_search` (`site:linkedin.com/in "<name>" "<company>"` or role/location queries), and `rc_enrich_candidates` rather than leaving the recruiter blocked. Report honestly if fewer matches exist after trying the alternate paths and offer concrete ways to widen the search.
   - **Enrichment & Speed Discipline:** When enriching candidate emails/phones, ALWAYS call `rc_enrich_candidates(use_active_list=true, limit=...)` in ONE batch call on the saved shortlist rather than copying inline `candidates` dicts or calling enrichment one person at a time. Keep sourcing to at most 2 waves per turn so client demos stay fast (~30-90s).
