<h1 align="center">🎯 Lead Sourcing Agent</h1>

<p align="center">
  <strong>Find ideal prospects, verify emails and phones, and sync clean leads to your CRM from Telegram or Slack.</strong><br/>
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

We built the **Lead Sourcing Agent** at [tuik.ai](https://tuik.ai) so you can run lead discovery straight from **Telegram or Slack** on your own server. It learns who your best customers are, spots companies showing real buying signals, verifies emails and phone numbers, drafts outreach, and pushes clean leads into your CRM or Google Sheets in one click. You pay only for the data you actually pull, with zero monthly fee from Tuik.

---

## 🧭 Quick Navigation

| I want to... | Go here |
|---|---|
| See everything the agent can find and sync | [What It Does](#-what-it-does) |
| Browse chat commands and controls | [Handy Commands](#-handy-commands) |
| Check spend caps and approval gates | [Safety & Spend Controls](#-safety--spend-controls) |
| See the keys and server needed | [What You Need](#-what-you-need) |
| Install it on my own server | [Quick Setup](#-quick-setup) |

---

## ✨ What It Does

### 🧭 Learns up to 3 target customer profiles
- **Fast setup three ways:** Let it study your past closed-won deals from HubSpot, Pipedrive, or Attio, scan your website, or walk through a 2-minute Q&A in chat.
- **Up to 3 separate buyer profiles:** Keep up to 3 different target audiences (across B2B or B2C) neatly separated and switch between them anytime.
- **Gets smarter over time:** Saves short notes on what works (like job titles that reply or disqualifiers to skip) so your next search is sharper.

### 🔍 Finds matching companies and decision-makers
- **Ask naturally:** Request one specific person, one company, or a targeted list by role, industry, company size, location, or recent LinkedIn activity.
- **Spots real buying signals:** Checks open job postings, recent funding rounds, company news, job changes, and the tools a company uses on its website so you reach out at the right moment.
- **Finds the full buying team:** Surfaces adjacent decision-makers inside target accounts, not just a single job title.

### ✅ Verifies emails and phone numbers honestly
- **Checks before adding:** Looks up work emails and phone numbers and labels each contact clearly as verified, risky/catch-all, or not found, with zero guessing.
- **Local memory saves money:** Contacts you already looked up stay cached on your server so checking them again costs `$0`.

### 🔌 1-click CRM, Google Sheets, and email outreach
Connect **HubSpot, Pipedrive, Attio, Google Sheets, Google Docs, Gmail, and Microsoft Outlook** with simple 1-click sign-in links right in chat:
- **Checks for duplicates first:** Reads your CRM before pushing new contacts so you do not clutter your pipeline.
- **Clean exports:** Push approved leads to your CRM, Google Sheets, or Google Docs, or download a clean CSV right in chat.
- **Confirm-first email outreach:** Draft or send outreach emails through your connected Gmail or Outlook account, always showing you a full preview to approve first.

### 🌍 Works in 4 languages
- Chat or send voice notes in **English (`en-US`)**, **Spanish (`es-ES`)**, **French (`fr-FR`)**, or **Portuguese (`pt-PT`)**. The agent matches whichever language you use, and you can set a default language anytime via `TUIK_AGENT_LANG` in `.env`.

---

## 💬 Handy Commands

Chat naturally in **Telegram or Slack**, or use quick shortcuts:

- `/icp`: View, create, or switch between your 3 target customer profiles
- `/find`: Search for matching companies or decision-makers
- `/signals`: Check hiring, funding, news, or website signals on target accounts
- `/enrich`: Look up verified emails and phone numbers for saved leads
- `/lists`: View, filter, or export your saved lead lists
- `/connect`: Link HubSpot, Pipedrive, Attio, Google Sheets, Google Docs, Gmail, or Outlook in one click
- `/reminders`: Set recurring lead-check or follow-up reminders
- `/credits`: Check your AI credit status
- `/new`: Start a fresh chat
- `/help`: Show the quick command guide

In **Slack**, workspace owners also get `/access add`, `/access remove`, and `/access list` to control which teammates can use the bot live without restarting anything.

---

## 🛡️ Safety & Spend Controls

- **Approval before every paid batch or write:** Before running a multi-lead search, enriching contacts, updating your CRM, or sending an email, the agent shows a clear preview (including estimated data cost) and waits for your approval button.
- **Built-in budget caps:** Set an optional daily spending ceiling and a per-search cap so costs can never surprise you.
- **Owner-controlled access:** Only the people you allow can talk to the bot. Everyone else is ignored silently.
- **Your server, your data:** Runs inside an isolated profile on your own machine with no access to unrelated files or tools.

---

## 🔑 What You Need

### Accounts (takes 3 minutes)
1. **[OpenRouter](https://openrouter.ai/settings/keys) (Required):** One key for chat, research, and voice notes.
2. **[treg.to](https://go.treg.to/marco) (Required):** Pay-as-you-go company search, buying signals, LinkedIn lookup, and email/phone verification.
3. **[Composio](https://app.composio.dev) (Recommended):** One key for 1-click sign-in to HubSpot, Pipedrive, Attio, Google Sheets, Google Docs, Gmail, and Outlook.
4. **Telegram or Slack:** A free Telegram bot from `@BotFather`, or a Slack app connected through our guided setup.

### Server
Runs 24/7 on any Ubuntu or Debian Linux server. A starter **Contabo 12 GB VPS ($9/month)** handles it comfortably:
- [Starter 12 GB VPS ($9/month)](https://www.kqzyfj.com/click-101540368-17323474)
- [Multi-agent 24 GB VPS ($16.80/month)](https://www.dpbolvw.net/click-101540368-17165317)

---

## 🚀 Quick Setup

### One-command install (easiest)

```bash
curl -fsSL https://raw.githubusercontent.com/Tuik-AI/tuik-free-agents-catalog/main/install.sh | bash -s -- tuik-lead-sourcing-agent
```

Using **Claude Code**, **Cursor**, **Codex**, or **Hermes Agent**? See [INSTALL_WITH_AI.md](../../INSTALL_WITH_AI.md) for a one-paste prompt.

### Option A: Guided free setup on tuik.ai (easiest)
Start the free guided setup (Telegram or Slack) on the [Lead Sourcing Agent page](https://tuik.ai/agents/lead-sourcing-agent).

### Option B: Self-install with Hermes Agent
Make sure [Hermes Agent](https://hermes-agent.nousresearch.com/docs) is installed on your Linux server, then run:

```bash
git clone https://github.com/Tuik-AI/tuik-free-agents-catalog.git
cd tuik-free-agents-catalog
bash install.sh --agent tuik-lead-sourcing-agent
```

Open `.env` and fill in your `OPENROUTER_API_KEY`, `TREG_TOKEN`, optional `COMPOSIO_API_KEY`, and your Telegram or Slack tokens (plus your optional daily spend cap or `TUIK_AGENT_LANG` if you want to default to `es-ES`, `fr-FR`, or `pt-PT`). If you are using Slack, add your Slack member ID to `config.yaml` so you have owner controls.

Start the agent:

```bash
hermes --profile tuik-lead-sourcing-agent gateway install
```

Open your bot in Telegram or Slack, send `/start`, and set up your first target customer profile.

---

## 👋 Wrap-Up

We built the Lead Sourcing Agent at [tuik.ai](https://tuik.ai) so founders and sales teams can pull verified, high-intent leads on demand without paying hundreds every month for bloated seat-based databases.
