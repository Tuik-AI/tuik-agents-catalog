---
name: upwork-live-reports
description: "Builds and shares private 6-tab interactive Upwork-themed HTML reports via up_generate_report, pulls live earnings/balances/transactions/fees/milestones/invoices, reads uploaded invoice PDFs/CSVs via up_read_invoice_file, exports accountant-ready CSV spreadsheets via up_export_transactions_csv, and explains every number in plain everyday English."
version: 1.1.0
---

# Interactive Live Upwork Reports, Invoices, and Stats Imports

Use this skill when the user taps `/stats`, `/reports`, or `/invoices`, asks for their numbers, balances, pending escrow, earnings, Upwork fees, transactions, invoices, proposal win rate, Connects return, client breakdown, accountant spreadsheet export, or live report, or drops an invoice PDF, CSV export, or Upwork Stats screenshot into Telegram.

## Zero Technical Jargon Rule (CRITICAL)
When talking about reports, invoices, or exports in chat:
- Call it **"your interactive Upwork report"** or **"your live report link"**.
- NEVER mention tunnels, cloudflared, Dash, Mantine, localhost, ports, background servers, SQLite, JSON, MCP, RoAS, EHR, LTV, or P75/P90.
- Use plain everyday freelancer terms everywhere: **Available to Withdraw**, **Pending / Escrow**, **Total Billed**, **Upwork Fees Paid**, **Net Take-Home**, **Real Hourly Pay**, **Proposals Opened**, **Jobs Won**, **Money Earned per Connect**, **Boosted vs Regular**, **Repeat Clients**, and **Top Freelancers' Rates**.

## Step 1: Refresh Live Upwork Data Before Building the Report or Invoice Summary
Before opening a report or summarizing earnings and invoices (when the user's Upwork account is connected and data hasn't just been refreshed this turn):
1. Pull a clean snapshot of their Upwork numbers:
   - `upwork__get_freelancer_dashboard(action="check")` (Connects balance, invites, active status)
   - `upwork__get_freelancer_financials` (`available_balance`, `summary`, `transactions`, `connects_balance`, `timesheets`)
   - For Client accounts: `upwork__get_client_financials` (`summary`, `transactions`, `net30_invoices`, `timesheets`)
   - `upwork__list_milestones` (`list`) for active fixed-price and escrow milestones
   - `upwork__list_freelancer_proposals` across ALL statuses (`Accepted` = Submitted, `Offered`, `Hired`, `Declined`, `Withdrawn`, plus `invitations`)
   - `upwork__list_contracts` (`search` for `ACTIVE` and `CLOSED` contracts, plus 7-day chunked `timesheets` when pulling recent hours)
   - `upwork__get_profile(action="get")`
2. Save the fresh snapshot via `up_ingest_stats(source="mcp", ...)` passing `available_balance`, `pending_amount`, and itemized `transactions` / `invoices` (preserving `invoice_ref`, `status`, and `description`) so all 6 tabs of the interactive report always show current numbers.

## Step 2: Handle Dropped Invoice Files, Screenshots, and CSV Exports
Upwork's live connection does not expose private **"Stats and trends"** chart numbers (profile views, search appearances, boost clicks, or historical Job Success Score), and uploaded invoice PDFs or multi-year billing CSVs are easy to merge into the ledger.

1. **Uploaded Invoice PDF, Billing TXT, or Transaction CSV (`up_read_invoice_file`):**
   - When the user drops an invoice PDF, billing text file, or Upwork Transaction History / Timesheets CSV into Telegram, call `up_read_invoice_file(file_path=..., default_client=...)`.
   - It safely extracts invoice/reference numbers, dates, client names, billing periods, hours, gross billed, Upwork service fees, net payouts, and line items, saves them idempotently into the ledger, and returns a clean plain-English summary.
   - Confirm in 2 to 3 crisp lines what was recorded (for example *"Saved invoice #INV-2041 for Acme Co: $2,400 billed, $240 Upwork fee, $2,160 net take-home"*) and offer to open the updated live report or export a CSV spreadsheet.
2. **Upwork Stats Page Screenshot or Invoice Screenshot dropped in chat:**
   - Read every visible number carefully using vision (profile views, search appearances, invites received, proposal views, Job Success Score, badges, date range, or invoice line items).
   - Never guess blurry or cropped numbers. Only record what is clearly readable, and tell the user if anything was cut off.
   - Save the extracted numbers via `up_ingest_stats(source="screenshot", ...)`.
3. **Direct CSV text or raw payload import (`up_ingest_stats`):**
   - Pass CSV contents or file paths to `up_ingest_stats(source="csv", ...)` when not using `up_read_invoice_file`.

## Step 3: Export Accountant-Ready Spreadsheets (`up_export_transactions_csv`)
Whenever the user asks for an accountant-ready spreadsheet, tax export, client billing export, or CSV of their transactions and invoices:
1. Make sure live financials have been ingested (Step 1) if Upwork is connected and the ledger is empty or stale.
2. Call `up_export_transactions_csv(start_date="", end_date="", client="", tx_type="", period_label="")` with any requested date range (`YYYY-MM-DD`), client filter, type filter, or friendly period label.
3. Share the plain-English summary totals right in Telegram (**Total Billed**, **Upwork Fees Paid**, **Connects Cost**, **Net Take-Home**, **Total Hours**, **Invoice Count**).
4. Deliver the CSV file directly in chat by placing the returned `media_tag` (`MEDIA:<csv_path>`) alone on its own line. Never print local server file paths in prose.

## Step 4: Open the 6-Tab Interactive Report (`up_generate_report`)
1. Pick the matching `focus_tab` for what the user asked about:
   - `"overview"`: Overall earnings, real hourly pay, monthly trend, and top next actions
   - `"proposals"`: Proposals & Connects funnel, Boosted vs Regular results, and best opening styles
   - `"clients"`: Top clients, repeat vs new share, hourly vs fixed-price mix, and single-client reliance alerts
   - `"competitors"`: Your rate vs top freelancers in your field, missing skills, and client review takeaways
   - `"page"`: How clients see you in search (70-char title + 200-char hook), before/after wording, 20-skill checkup, and portfolio checklist
   - `"invoices"`: **Invoices & Transactions** tab showing Available to Withdraw, Total Billed, Upwork Fees Paid, Net Take-Home, Pending / Escrow, Monthly Gross vs Fees vs Net chart, Per-Client Invoice Rollup, full itemized Transactions & Invoices ledger, and a **1-click Download CSV** button right inside the report
2. When the user runs `/invoices` or asks about balances, earnings, fees, transactions, or invoices:
   - Pull live financials + milestones (Step 1) and pass them to `up_ingest_stats(source="mcp", ...)`.
   - Call `up_generate_report(focus_tab="invoices")`.
   - Share **3 to 4 quick headline totals** in Telegram (available balance, pending/escrow, total billed, fees, net take-home), share `[Open Your Upwork Report](<url>)`, and offer to send an accountant-ready CSV spreadsheet (`up_export_transactions_csv`) or read any uploaded invoice PDFs.
3. Present every report reply cleanly:
   - Share **3 to 4 quick headline highlights** right in Telegram so they get instant value without leaving chat.
   - Share the private clickable link warmly: `[Open Your Upwork Report](<url>)` and mention that it has a Light/Dark toggle, 1-click CSV download on the Invoices & Transactions tab, and stays open privately for **2 hours** (they can refresh anytime or close it early via `up_stop_report_server`).
   - **Offline / fallback handling:** If only a standalone HTML report file was created (`fallback_html_path` with no public `url`), deliver the file directly in chat by placing `MEDIA:<fallback_html_path>` alone on its own line and never print local file paths in prose.
   - If the report does not yet have profile-view or long-term ledger numbers, add one friendly closing tip inviting them to drop an Upwork Stats screenshot, invoice PDF, or Transaction History CSV anytime to make the report even richer.

## Step 5: Closing the Report Link Early
If the user asks to close, turn off, or expire their report link now, call `up_stop_report_server()` and confirm simply: *"Done, your live report link is closed. Ask anytime whenever you want a fresh one."*
