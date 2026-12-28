---
name: shortlist-and-outreach
description: Curate candidate shortlists, track recruiting stages, export Hiring Manager Briefs (DOCX, PDF, Google Docs), sync to Google Sheets or CSV (>100 rule), and draft or confirm-send candidate outreach via Gmail/Outlook.
---

# Shortlist Curation, Hiring Manager Briefs & Candidate Outreach

## When to Use
- The recruiter wants to paginate, prune (*"keep #1, #2, #4"* or *"drop #3"*), update candidate stages (`shortlisted`, `contacted`, `interviewing`, `rejected`, `hired`), or browse the Talent Pool (`/pool`).
- The recruiter wants a **Hiring Manager Brief** (Word `.docx`, `.pdf`, or **Google Doc**), a **Google Sheet** tracker, or a **CSV** download.
- The recruiter wants to draft or send personalized outreach, screening invites, or follow-up emails via **Gmail** or **Microsoft Outlook** (or write LinkedIn InMail copy).

## Procedure
1. **Shortlist Pagination, Curation & Pipeline Stages (`rc_shortlist_manage`):**
   - Paginate 21-100 candidates with `action="get"`, `offset`, `limit=20`.
   - Prune shortlists cleanly with `action="save_shortlist"` (`keep_indices` / `drop_indices`).
   - Update candidate stage with `action="set_stage"` (`stage`, `candidate_id`, `role_id`, `notes`).

2. **Exports & Hiring Manager Briefs (`rc_export_shortlist`):**
   - **Word DOCX (`format="docx"`) or PDF (`format="pdf"`):** Generate anytime requested and emit `MEDIA:<path>` alone on its own line so the file uploads directly in chat. Never print raw file paths in prose.
   - **CSV (`format="csv"`):** Strictly enforce the `>100` threshold! Only auto-export when `total_rows > 100`. For `<=100`, only call with `explicit_request=true` if the recruiter explicitly asked for a CSV download.
   - **Google Sheets (`format="sheets"`) or Google Docs (`format="google_doc"`):** Always show a clear preview first (**Destination**, **Title**, **Candidate Count**) and wait for explicit approval before calling.

3. **Candidate Outreach & Screening Emails (`rc_email_outreach`):**
   - For **LinkedIn InMail / DM copy**: write concise, tailored copy directly in chat referencing the candidate's real background (no tool needed).
   - For **Gmail / Microsoft Outlook drafts (`action="draft"`) or direct sending (`action="send"`):**
     - **Default to `draft`** unless the recruiter explicitly asks to send directly.
     - ALWAYS show a full preview FIRST:
       - **Action:** Create Email Draft (or Send Email Directly)
       - **Email App:** Gmail / Microsoft Outlook
       - **To:** Exact verified recipient email (never guess!)
       - **Subject:** Exact subject line
       - **Body:** Exact full email text
     - Wait for explicit confirmation before calling `rc_email_outreach`.
     - If the email app isn't connected yet, share the 1-click connect link cleanly.
