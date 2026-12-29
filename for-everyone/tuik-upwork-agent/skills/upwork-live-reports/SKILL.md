---
name: upwork-live-reports
description: "Builds and shares private interactive Upwork-themed HTML reports via up_generate_report, ingests Upwork Transaction History or Timesheets CSV exports and Upwork Stats screenshots dropped in Telegram, and explains every number in plain everyday English."
version: 1.0.0
---

# Interactive Live Upwork Reports and Stats Imports

Use this skill when the user taps `/stats`, asks for their numbers, earnings, proposal win rate, Connects return, client breakdown, or live report, or drops a CSV export or Upwork Stats screenshot into Telegram.

## Zero Technical Jargon Rule (CRITICAL)
When talking about reports in chat:
- Call it **"your interactive Upwork report"** or **"your live report link"**.
- NEVER mention tunnels, cloudflared, Dash, Mantine, localhost, ports, background servers, SQLite, JSON, RoAS, EHR, LTV, or P75/P90.
- Use plain everyday freelancer terms everywhere: **Total Earned**, **Real Hourly Pay**, **Proposals Opened**, **Jobs Won**, **Money Earned per Connect**, **Boosted vs Regular**, **Repeat Clients**, and **Top Freelancers' Rates**.

## Step 1: Refresh Live Upwork Data Before Building the Report
Before opening a report (when the user's Upwork account is connected and data hasn't just been refreshed this turn):
1. Pull a clean snapshot of their Upwork numbers:
   - `upwork__get_freelancer_dashboard(action="check")` (Connects balance, invites, active status)
   - `upwork__get_freelancer_financials` (`summary`, `transactions`, `connects_balance`)
   - `upwork__list_freelancer_proposals` across ALL statuses (`Accepted` = Submitted, `Offered`, `Hired`, `Declined`, `Withdrawn`, plus `invitations`)
   - `upwork__list_contracts` (`search` for `ACTIVE` and `CLOSED` contracts, plus 7-day chunked `timesheets` when pulling recent hours)
   - `upwork__get_profile(action="get")`
2. Save the fresh snapshot via `up_ingest_stats(source="mcp", ...)` so the interactive report always shows current numbers.

## Step 2: Handle Dropped Screenshots and CSV Exports (`up_ingest_stats`)
Upwork's live connection does not expose their private **"Stats and trends"** chart numbers (profile views, search appearances, boost clicks, or historical Job Success Score), and long multi-year payout histories are easiest to reconcile from Upwork's own CSV downloads.

1. **Upwork Stats Page Screenshot dropped in chat:**
   - Read every visible number carefully using vision (profile views, search appearances, invites received, proposal views, Job Success Score, badges, date range).
   - Never guess blurry or cropped numbers. Only record what is clearly readable, and tell the user if anything was cut off.
   - Save the extracted numbers via `up_ingest_stats(source="screenshot", ...)`.
2. **Upwork Transaction History CSV or Timesheets CSV dropped in chat:**
   - Pass the file or CSV contents to `up_ingest_stats(source="csv", ...)` to import earnings, Upwork service fees, Connects spend, net payouts, client names, and exact logged hours.
3. Confirm in 2 to 3 crisp lines what was added (for example *"Added 48 transactions and 192 logged hours from your spreadsheet"*) and immediately offer or generate the updated interactive report.

## Step 3: Open the Interactive Report (`up_generate_report`)
1. Pick the matching `focus_tab` for what the user asked about:
   - `"overview"`: Overall earnings, real hourly pay, monthly trend, and top next actions
   - `"proposals"`: Proposals & Connects funnel, Boosted vs Regular results, and best opening styles
   - `"clients"`: Top clients, repeat vs new share, hourly vs fixed-price mix, and single-client reliance alerts
   - `"competitors"`: Your rate vs top freelancers in your field, missing skills, and client review takeaways
   - `"page"`: How clients see you in search (70-char title + 200-char hook), before/after wording, 20-skill checkup, and portfolio checklist
2. Call `up_generate_report(focus_tab=...)`.
3. Present the reply cleanly:
   - Share **3 to 4 quick headline highlights** right in Telegram so they get instant value without even leaving chat.
   - Share the private clickable link warmly: `[Open Your Upwork Report](<url>)` and mention that it has a Light/Dark toggle and stays open privately for **2 hours** (they can ask to refresh it anytime or ask to close it early via `up_stop_report_server`).
   - **Offline / fallback handling:** If only a standalone HTML report file was created (`fallback_html_path` with no public `url`), deliver the file directly in chat by placing `MEDIA:<fallback_html_path>` alone on its own line and never print local file paths in prose.
   - If the report does not yet have profile-view or long-term ledger numbers, add one friendly closing tip inviting them to drop a screenshot of their Upwork Stats page or their Transaction History spreadsheet anytime to make the report even richer.

## Step 4: Closing the Report Link Early
If the user asks to close, turn off, or expire their report link now, call `up_stop_report_server()` and confirm simply: *"Done, your live report link is closed. Ask anytime whenever you want a fresh one."*
