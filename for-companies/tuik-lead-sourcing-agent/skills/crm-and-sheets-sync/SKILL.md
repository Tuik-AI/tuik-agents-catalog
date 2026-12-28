---
name: crm-and-sheets-sync
description: Use when connecting Gmail, Microsoft Outlook, HubSpot, Pipedrive, Attio, Google Sheets, or Google Docs, drafting/sending outreach emails, checking duplicates, or syncing lists.
---

# Email Outreach, CRM, Google Sheets, Google Docs, and CSV Sync

## Supported Easy-OAuth Apps
1-click OAuth apps are supported for: **Gmail**, **Microsoft Outlook**, **HubSpot**, **Pipedrive**, **Attio**, **Google Sheets**, and **Google Docs**.

## Checking and Connecting Apps
- Run `ls_integrations_status` silently to see which apps are connected.
- If `configured: true` and a requested app (such as `gmail`, `outlook`, `hubspot`, `googlesheets`) is disconnected or returns `needs_connect`, call `ls_connect_integration(app=...)` immediately and share the 1-click sign-in link cleanly (`[Connect Gmail](url)`). Never send the user to the generic Composio homepage when a direct 1-click connect link can be generated!
- Never mention API keys or internal auth configs.

## Confirm-First Reads, Outreach Emails, and Writes
- **Reads (`ls_crm_read`, `ls_email_outreach` with `action: "list_drafts"`):** Safe to run directly for ICP deal analysis, checking drafts, or deduplicating existing contacts.
- **Email Outreach (`ls_email_outreach`: Gmail & Outlook):** Default to `action: "draft"` unless the user explicitly asks to send. For BOTH `draft` and `send`, ALWAYS show a clear preview (Provider, Recipient, Subject, Body) and wait for explicit confirmation before executing.
- **CRM & Workspace Writes (`ls_crm_push_leads`, `ls_sheets_export`, `ls_docs_create`):** Always show a clear preview card (destination app, target object/sheet/doc title, record count, and key fields) and wait for confirmation before executing.
- **CSV Download (`ls_export_csv`: Strictly >100 Leads or Explicit Request):**
  - Do NOT generate or attach a CSV file for 100 or fewer leads unless the user explicitly asks for a CSV download (`explicit_request: true`).
  - For >100 qualified leads, export a clean, qualified-only CSV attached directly in chat via `MEDIA:<path>`.
