<h1 align="center">🤝 Recruiter Agent</h1>

<p align="center">
  <strong>Screen resumes, source matching LinkedIn profiles, and build hiring manager briefs straight from Telegram or Slack.</strong><br/>
  Drop CVs, pull applicant emails, draft outreach, and export clean Word or PDF shortlists on your own server.
</p>

<p align="center">
  <a href="#-what-it-does">What It Does</a> •
  <a href="#-handy-commands">Commands</a> •
  <a href="#-safety--spend-controls">Safety and Spend</a> •
  <a href="#-what-you-need">What You Need</a> •
  <a href="#-quick-setup">Quick Setup</a>
</p>

---

Hiring gets messy fast. Job descriptions sit in Google Docs, resumes pile up in Gmail, LinkedIn sourcing takes hours of tab-switching, and hiring managers still wait days for a clean shortlist.

We built the **Recruiter Agent** at [tuik.ai](https://tuik.ai) so solo recruiters and hiring teams can run their entire screening and sourcing loop inside **Telegram or Slack**. Drop a job description and a folder of resumes, pull incoming applicant CVs from Gmail or Outlook, search LinkedIn for active candidates, draft outreach emails, and send polished Word or PDF Hiring Manager Briefs right from chat.

---

## 🧭 Quick Navigation

| I want to... | Go here |
|---|---|
| See everything the Recruiter Agent can do | [What It Does](#-what-it-does) |
| Browse chat commands and controls | [Handy Commands](#-handy-commands) |
| Check approval gates and privacy | [Safety & Spend Controls](#-safety--spend-controls) |
| See the keys and server needed | [What You Need](#-what-you-need) |
| Install it on my own server | [Quick Setup](#-quick-setup) |

---

## ✨ What It Does

### 📋 Organizes open roles without manual data entry
- **Drop any job description format:** Send a PDF, Word file (`.docx`/`.doc`), text file, spreadsheet, Google Doc link, or pasted text. The agent turns it into a structured role scorecard automatically.
- **Talk naturally:** Refer to roles the way you actually talk (*"the Lisbon Python role"*). It finds the right role automatically, or gives you quick one-tap buttons if two roles sound similar.

### 📄 Reads resumes and matches both ways
- **Handles messy real-world CVs:** Upload single PDFs or Word docs, ZIP folders of resumes, CSV/Excel candidate sheets, or even photos of printed resumes.
- **Matches in both directions:** Rank your whole talent pool against an open role, or drop a strong CV and ask which of your open roles fits them best. Every match comes with clear strengths, honest gaps, and suggested screening questions.

### 📬 Pulls inbox applicants and drafts outreach (Gmail & Outlook)
- Connect **Gmail, Microsoft Outlook, Google Sheets, Google Docs, and Google Drive** with 1-click sign-in links right in chat.
- Pulls applicant CV attachments and emailed applications automatically without importing the same email twice.
- Drafts personalized outreach, screening invites, or follow-up emails in Gmail or Outlook. Sending an email directly always waits for your explicit approval first.

### 🔎 Sources LinkedIn candidates and verifies contact details
- Turns your role scorecard into targeted LinkedIn candidate searches (including optional `#OpenToWork` checks).
- Looks up verified work emails and phone numbers, labeling each honestly as verified, risky, or not found.
- Remembers candidates you already checked in your local database so looking them up again costs `$0`.

### 📑 Exports ready-to-share shortlists and briefs
- **In-chat browsing:** Clean candidate cards for smaller lists (up to 20) and easy page-by-page navigation for bigger shortlists (21 to 100).
- **One-click exports:** Automatically builds a CSV for lists over 100 candidates, syncs to Google Sheets or Google Docs, and generates polished **Word (`.docx`)** and **PDF Hiring Manager Briefs** delivered straight in chat.

### 🌍 Works in 4 languages
- Chat or send voice notes in **English (`en-US`)**, **Spanish (`es-ES`)**, **French (`fr-FR`)**, or **Portuguese (`pt-PT`)**. The agent switches automatically to match your message, and you can set a default language anytime via `TUIK_AGENT_LANG` in `.env`.

---

## 💬 Handy Commands

Chat naturally in **Telegram or Slack**, or use quick shortcuts:

- `/roles`: View, add, switch, or refine open job descriptions
- `/inbox`: Pull new candidate resumes from connected Gmail or Outlook
- `/match`: Rank candidates against a role (or match a CV to all open roles)
- `/source`: Search LinkedIn for matching candidates
- `/enrich`: Look up verified emails and phone numbers for shortlisted people
- `/pool`: Browse, filter, or update stages across your local talent pool
- `/connect`: Link Gmail, Outlook, Google Sheets, Google Docs, or Google Drive in one click
- `/reminders`: Set follow-up reminders for active hiring pipelines
- `/credits`: Check your AI credit status
- `/new`: Start a fresh chat
- `/help`: Show the quick command guide

In **Slack**, workspace owners can also add or remove teammates live with `/access add`, `/access remove`, and `/access list`.

---

## 🛡️ Safety & Spend Controls

- **Approval before every email send or paid lookup:** Before sending an email directly, running a multi-candidate LinkedIn search, or paying for contact enrichment, the agent shows you the exact preview and estimated cost and waits for your confirmation.
- **Optional spend limits:** Set a daily spending cap and a per-search cap so data lookups stay strictly within budget.
- **Private talent pool on your own server:** Candidate resumes, notes, and shortlists stay on your own machine instead of a third-party SaaS database.
- **Owner-controlled access:** Only the people you allow can message the bot.

---

## 🔑 What You Need

### Accounts (takes 3 minutes)
1. **[OpenRouter](https://openrouter.ai/settings/keys) (Required):** One key for chat, resume reading, scanned CV reading, and candidate scoring.
2. **[treg.to](https://go.treg.to/marco) (Recommended):** Pay-as-you-go LinkedIn sourcing and verified email/phone lookups.
3. **[Composio](https://app.composio.dev) (Recommended):** One key for 1-click sign-in to Gmail, Microsoft Outlook, Google Docs, Google Sheets, and Google Drive.
4. **Telegram or Slack:** A free Telegram bot from `@BotFather`, or a Slack app connected through our guided setup.

### Server
Runs 24/7 on any Ubuntu or Debian Linux server. A starter **Contabo 12 GB VPS ($9/month)** handles it comfortably:
- [Starter 12 GB VPS ($9/month)](https://www.kqzyfj.com/click-101540368-17323474)
- [Multi-agent 24 GB VPS ($16.80/month)](https://www.dpbolvw.net/click-101540368-17165317)

---

## 🚀 Quick Setup

### One-command install (easiest)

```bash
curl -fsSL https://raw.githubusercontent.com/Tuik-AI/tuik-free-agents-catalog/main/install.sh | bash -s -- tuik-recruiter-agent
```

Using **Claude Code**, **Cursor**, **Codex**, or **Hermes Agent**? See [INSTALL_WITH_AI.md](../../INSTALL_WITH_AI.md) for a one-paste prompt.

### Option A: Guided free setup on tuik.ai (easiest)
Start the free guided setup (Telegram or Slack) on the [Recruiter Agent page](https://tuik.ai/agents/recruiter-agent).

### Option B: Self-install with Hermes Agent
Make sure [Hermes Agent](https://hermes-agent.nousresearch.com/docs) is installed on your Linux server, then run:

```bash
git clone https://github.com/Tuik-AI/tuik-free-agents-catalog.git
cd tuik-free-agents-catalog
bash install.sh --agent tuik-recruiter-agent
```

Open `.env` and fill in your `OPENROUTER_API_KEY`, optional `TREG_TOKEN` and `COMPOSIO_API_KEY`, your Telegram or Slack tokens, and optional `TUIK_AGENT_LANG` if you want to default to `es-ES`, `fr-FR`, or `pt-PT`. Then start the agent:

```bash
hermes --profile tuik-recruiter-agent gateway install
```

Open your bot in Telegram or Slack, send `/start`, paste your first job description, and drop a few CVs to see it rank candidates immediately.

---

## 👋 Wrap-Up

We built the Recruiter Agent at [tuik.ai](https://tuik.ai) so recruiters and founders can screen resumes, source strong candidates, and send crisp hiring briefs in minutes without paying for a stack of per-seat hiring software.
