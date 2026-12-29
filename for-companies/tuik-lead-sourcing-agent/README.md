<p align="center">
  <img src="assets/slack-icon.png" alt="Lead Sourcing Agent" width="120" />
</p>

<h1 align="center">🎯 Lead Sourcing Agent</h1>

<p align="center">
  <strong>Find ideal prospects, verify emails and phones, run approved email and social outreach, and sync clean leads to your CRM from Telegram or Slack.</strong><br/>
  Pay only for the leads you pull, with zero per-seat subscriptions and approval before every spend or send.
</p>

<p align="center">
  <a href="#-what-it-does">What It Does</a> •
  <a href="#-handy-commands">Commands</a> •
  <a href="#-safety--spend-controls">Safety and Spend</a> •
  <a href="#-what-you-need">What You Need</a> •
  <a href="#-quick-setup">Quick Setup</a>
</p>

---

Most sales teams end up paying $350 to $1,000 a month across per-seat lead databases and contact tools, only to deal with expiring credits and bounced emails.

We built the **Lead Sourcing Agent** at [tuik.ai](https://tuik.ai) so you can run lead discovery straight from **Telegram or Slack** on your own server. It learns who your best customers are, spots companies showing real buying signals, verifies emails and phone numbers, runs confirm-first email and LinkedIn/X outreach, and pushes clean leads into your CRM or Google Sheets in one click. You pay only for the data you actually pull, with zero monthly fee from Tuik.

---

## 🧭 Quick Navigation

| I want to... | Go here |
|---|---|
| See everything the agent can find and sync | [What It Does](#-what-it-does) |
| Browse chat commands and controls | [Handy Commands](#-handy-commands) |
| Check spend caps and approval gates | [Safety & Spend Controls](#-safety--spend-controls) |
| See the accounts and server needed | [What You Need](#-what-you-need) |
| Install it on my own server | [Quick Setup](#-quick-setup) |

---

## Example in Telegram

<p align="center">
  <img src="../../assets/examples/lead-sourcing-telegram.jpg" alt="Lead Sourcing Agent in Telegram presenting a 6-cluster X buying-intent sweep with estimated cost before asking for approval" width="320" />
</p>
<p align="center"><em>Reviewing a 6-cluster X intent sweep and its estimated $0.10 cost before approving the search.</em></p>

---

## ✨ What It Does

### 🧭 Learns up to 3 target customer profiles
- **Fast setup three ways:** Let it study your past closed-won deals from HubSpot, Pipedrive, or Attio, scan your website, or walk through a 2-minute Q&A in chat.
- **Up to 3 separate buyer profiles:** Keep up to 3 different target audiences (across B2B or B2C) neatly separated and switch between them anytime.
- **Gets smarter over time:** Saves short notes on what works (like job titles that reply or disqualifiers to skip) so your next search is sharper.

### 🔍 Finds matching companies and decision-makers
- **Ask naturally:** Request one specific person, one company, or a targeted list by role, industry, company size, location, or recent LinkedIn and X activity.
- **Spots real buying signals:** Checks open job postings, recent funding rounds, company news, job changes, and the tools a company uses on its website so you reach out at the right moment.
- **Finds the full buying team:** Surfaces adjacent decision-makers inside target accounts, not just a single job title.

### ✅ Verifies emails and phone numbers honestly
- **Checks before adding:** Looks up work emails and phone numbers and labels each contact clearly as verified, risky/catch-all, or not found, with zero guessing.
- **Local memory saves money:** Contacts you already looked up stay cached on your server so checking them again costs `$0`.

### 🔌 1-click CRM, Google Sheets, email, and social outreach
Connect **HubSpot, Pipedrive, Attio, Google Sheets, Google Docs, Gmail, Microsoft Outlook, LinkedIn, and X** with simple 1-click sign-in links right in chat:
- **Checks for duplicates first:** Reads your CRM before pushing new contacts so you do not clutter your pipeline.
- **Clean exports:** Push approved leads to your CRM, Google Sheets, or Google Docs, or download a clean CSV right in chat.
- **Confirm-first email and social outreach:** Draft or send emails through Gmail or Outlook, and send LinkedIn or X DMs, comments, or posts through Zernio, always showing you a full preview to approve first.

### 🌍 Works in 4 languages
- Chat or send voice notes in **English**, **Spanish**, **French**, or **Portuguese**. The agent automatically replies in whichever language you use and switches immediately if you change languages mid-chat.

---

## 💬 Handy Commands

Chat naturally in **Telegram or Slack**, or use quick shortcuts:

- `/icp`: View, create, or switch between your 3 target customer profiles
- `/find`: Search for matching companies or decision-makers
- `/signals`: Check hiring, funding, news, or website signals on target accounts
- `/enrich`: Look up verified emails and phone numbers for saved leads
- `/lists`: View, filter, or export your saved lead lists
- `/connect`: Link HubSpot, Pipedrive, Attio, Google Sheets, Google Docs, Gmail, Outlook, LinkedIn, or X in one click
- `/reminders`: Set recurring lead-check or follow-up reminders
- `/credits`: Check your AI credit status
- `/keys`: View, add, or update your connected provider API keys right in chat (owner only)
- `/stop`: Stop the current run immediately
- `/new`: Start a fresh chat
- `/help`: Show the quick command guide

In **Slack**, workspace owners also get `/access add`, `/access remove`, and `/access list` to control which teammates can use the bot live without restarting anything.

---

## 🛡️ Safety & Spend Controls

- **Approval before every paid batch or write:** Before running a multi-lead search, enriching contacts, updating your CRM, or sending an email or social message, the agent shows a clear preview (including estimated data cost) and waits for your approval button.
- **Built-in budget caps:** Set an optional daily spending ceiling and a per-search cap so costs can never surprise you.
- **Owner-controlled access:** Only the people you allow can talk to the bot. Everyone else is ignored silently.
- **Your server, your data:** Runs inside an isolated profile on your own machine with no access to unrelated files or tools.

---

## 🔑 What You Need

### Accounts (takes 3 minutes)
1. **[OpenRouter](https://openrouter.ai/settings/keys):** One key for chat, research, and voice notes.
2. **[treg.to](https://go.treg.to/marco):** Pay-as-you-go company search, buying signals, LinkedIn lookup, and email/phone verification.
3. **[Composio](https://dashboard.composio.dev/settings/api-keys):** One key for 1-click sign-in to HubSpot, Pipedrive, Attio, Google Sheets, Google Docs, Gmail, and Outlook.
4. **[Zernio](https://zernio.link/marco-rodrigues):** Handles approved LinkedIn and X outreach straight from chat.
5. **Telegram or Slack:** Created in 1 tap through the guided setup (via `@tuikmanagerbot` or your own Telegram bot token, or a pre-filled Slack app link).

### Server
Runs 24/7 on any Ubuntu or Debian Linux server. A starter **Contabo 12 GB VPS ($9/month)** handles it comfortably:
- [Starter 12 GB VPS ($9/month)](https://www.kqzyfj.com/click-101540368-17323474)
- [Multi-agent 24 GB VPS ($16.80/month)](https://www.dpbolvw.net/click-101540368-17165317)

---

## 🚀 Quick Setup

### One-command install (easiest)

```bash
curl -fsSL https://tuik.ai/install.sh | bash -s -- tuik-lead-sourcing-agent
```

The guided setup wizard walks you through connecting your Telegram bot or Slack app, pasting your four provider keys, choosing your default language, and starting the background service automatically.

### Manual clone option

```bash
git clone https://github.com/Tuik-AI/tuik-agents-catalog.git
cd tuik-agents-catalog
bash install.sh --agent tuik-lead-sourcing-agent
```

Once running, open your bot in Telegram or Slack, send `/start`, and set up your first target customer profile. You can update any provider key anytime straight from chat with `/keys`.

---

## 👋 Wrap-Up

We built the Lead Sourcing Agent at [tuik.ai](https://tuik.ai) so founders and sales teams can pull verified, high-intent leads on demand without paying hundreds every month for bloated seat-based databases.

---

[Back to Tuik Agents Catalog](../../README.md) · [Lead Sourcing Agent guide on tuik.ai](https://tuik.ai/agents/lead-sourcing-agent) · [Compare Lead Sourcing Agent vs Apollo](https://tuik.ai/vs/apollo)
