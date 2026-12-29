---
name: crm-and-sheets-sync
description: Use when connecting Gmail, Microsoft Outlook, HubSpot, Pipedrive, Attio, Google Sheets, Google Docs, or LinkedIn/X social accounts, drafting/sending outreach emails or social DMs/comments/posts, checking duplicates, or syncing lists.
---

# Email Outreach, Social Outreach, CRM, Google Sheets, Google Docs, and CSV Sync

## Supported Core Connected Apps
- **Email, CRM & Google Workspace (1-click sign-in via Composio):** **Gmail**, **Microsoft Outlook**, **HubSpot**, **Pipedrive**, **Attio**, **Google Sheets**, and **Google Docs**.
- **Social Outreach (1-click sign-in via Zernio):** **LinkedIn**, **X (Twitter)**, and other connected Zernio social accounts via `ls_social_outreach`.

## Checking and Connecting Apps
- Run `ls_integrations_status` silently to check Gmail, Outlook, CRM, Google Sheets, and Google Docs.
- If `configured: true` and a requested app (such as `gmail`, `outlook`, `hubspot`, `googlesheets`) is disconnected or returns `needs_connect`, call `ls_connect_integration(app=...)` immediately and share the 1-click sign-in link cleanly (`[Connect Gmail](url)`).
- For LinkedIn or X outreach, call `ls_social_outreach(action="list_accounts")` to check connected social accounts. If the target platform is not connected yet, call `ls_social_outreach(action="connect_url", platform="linkedin"|"x")` and share the 1-click sign-in link cleanly (`[Connect LinkedIn](url)`).
- Never mention API keys or internal auth configs.

## Confirm-First Reads, Outreach, and Writes
- **Read-Only Checks (`ls_crm_read`, `ls_email_outreach` with `action: "list_drafts"`, `ls_social_outreach` with `action: "list_accounts"` or `"connect_url"`):** Safe to run directly without asking for approval.
- **Email Outreach (`ls_email_outreach`: Gmail & Outlook):** Default to `action: "draft"` unless the user explicitly asks to send. For BOTH `draft` and `send`, ALWAYS show a clear preview (Provider, Recipient, Subject, Body) and wait for explicit confirmation before executing.
- **Social Outreach (`ls_social_outreach`: LinkedIn & X via Zernio):** Supports `send_dm`, `send_comment`, and `publish_post` (modes `now`, `schedule`, `draft`). For ALL three write actions, ALWAYS show a full preview (Platform, Action, Recipient or Post ID, and exact Message/Post text) and wait for explicit confirmation before executing.
- **CRM & Workspace Writes (`ls_crm_push_leads`, `ls_sheets_export`, `ls_docs_create`):** Always show a clear preview card (destination app, target object/sheet/doc title, record count, and key fields) and wait for confirmation before executing.
- **CSV Download (`ls_export_csv`: Strictly >100 Leads or Explicit Request):**
  - Do NOT generate or attach a CSV file for 100 or fewer leads unless the user explicitly asks for a CSV download (`explicit_request: true`).
  - For >100 qualified leads, export a clean, qualified-only CSV attached directly in chat via `MEDIA:<path>`.
