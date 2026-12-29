<h1 align="center">🧰 Tuik Agents Catalog</h1>

<p align="center">
  <strong>Free self-hosted AI agents that run on Telegram and Slack.</strong><br/>
  Installed in one command on your own computer or a $9/month cloud server, with new agents added regularly.
</p>

<p align="center">
  <a href="https://github.com/Tuik-AI/tuik-agents-catalog/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/Tuik-AI/tuik-agents-catalog/ci.yml?branch=main&label=CI%20Security%20Audit&style=flat-square" alt="CI Security Audit" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-313131?style=flat-square" alt="MIT License" /></a>
  <a href="SECURITY.md"><img src="https://img.shields.io/badge/Telemetry-Zero-2e7d32?style=flat-square" alt="Zero Telemetry" /></a>
  <a href="https://tuik.ai"><img src="https://img.shields.io/badge/Built%20by-tuik.ai-313131?style=flat-square" alt="Visit tuik.ai" /></a>
</p>

Tuik Agents Catalog is a free, MIT-licensed collection of self-hosted AI agents for Telegram and Slack built by [tuik.ai](https://tuik.ai). Founders, teams, and individuals install any agent in one command on a Mac, Linux computer, or $9/month cloud server, pay $0 to Tuik, and keep full control of their accounts and data.

---

## 🚀 How do you install a free agent in one command?

Run this on your Mac, Linux computer, or Ubuntu server:

```bash
curl -fsSL https://tuik.ai/install.sh | bash
```

Jump straight to a specific agent, pick your language, or safely update an existing setup:

```bash
curl -fsSL https://tuik.ai/install.sh | bash -s -- tuik-linkedin-agent
curl -fsSL https://tuik.ai/install.sh | bash -s -- --agent tuik-pm-agent --lang pt-PT
curl -fsSL https://tuik.ai/install.sh | bash -s -- --agent tuik-linkedin-agent --upgrade
```

- **Telegram setup in 1 tap:** The guided installer gives you a single `@tuikmanagerbot` link to create your private bot in Telegram, hands the token directly to your machine (immediately wiping it from `tuik.ai`), and starts your bot live. Prefer zero contact with `tuik.ai` during setup? You can paste an existing Telegram bot token instead.
- **Slack setup in 1 click:** For Slack agents, the installer opens a pre-filled Slack app link so you connect your workspace in minutes without editing config files.

**Inspect before running:**

```bash
curl -fsSL https://tuik.ai/install.sh -o install.sh && less install.sh
```

---

## 📱 See the agents in action

<table align="center">
  <tr>
    <td align="center" valign="top" width="50%">
      <a href="for-founders/tuikbrain-agent/README.md"><img src="assets/examples/second-brain-telegram.jpg" alt="Second Brain Agent running in Telegram saving books, ideas, and open consultation follow-ups" width="280" /></a><br/>
      <a href="for-founders/tuikbrain-agent/README.md"><strong>Second Brain Agent</strong></a><br/>
      Saves books, ideas, and open follow-ups from one chat.
    </td>
    <td align="center" valign="top" width="50%">
      <a href="for-companies/tuik-lead-sourcing-agent/README.md"><img src="assets/examples/lead-sourcing-telegram.jpg" alt="Lead Sourcing Agent running in Telegram showing a 6-cluster X buyer intent sweep plan with estimated cost before running" width="280" /></a><br/>
      <a href="for-companies/tuik-lead-sourcing-agent/README.md"><strong>Lead Sourcing Agent</strong></a><br/>
      Plans a 6-cluster buyer sweep with cost estimate before running.
    </td>
  </tr>
  <tr>
    <td align="center" valign="top" width="50%">
      <a href="for-founders/tuik-competitor-analysis-agent/README.md"><img src="assets/examples/competitor-analysis-telegram.jpg" alt="Competitor Analysis Agent running in Telegram generating a Tuik vs Lindy 2x2 market positioning chart" width="280" /></a><br/>
      <a href="for-founders/tuik-competitor-analysis-agent/README.md"><strong>Competitor Analysis Agent</strong></a><br/>
      Builds a live 2x2 positioning map right inside Telegram.
    </td>
    <td align="center" valign="top" width="50%">
      <a href="for-founders/tuik-linkedin-agent/README.md"><img src="assets/examples/linkedin-agent-telegram.jpg" alt="LinkedIn Agent running in Telegram offering infographic visual options with one-tap approval buttons" width="280" /></a><br/>
      <a href="for-founders/tuik-linkedin-agent/README.md"><strong>LinkedIn Agent</strong></a><br/>
      Pitches infographic options with one-tap approval buttons.
    </td>
  </tr>
</table>

<p align="center"><em>Real screenshots from Telegram. Short video walkthroughs are coming soon.</em></p>

---

## 💰 How much do self-hosted AI agents cost compared to SaaS?

You pay the underlying providers directly for what you actually use, and **$0 to Tuik**:

| Typical monthly software stack | Typical cost | With Tuik Agents Catalog |
|---|---|---|
| LinkedIn ghostwriter tools ([Taplio](https://tuik.ai/vs/taplio), AuthoredUp) | $49 to $149/month | **$9/mo cloud server + ~$5 to $15/mo** pay-as-you-go usage |
| B2B lead databases ([Apollo](https://tuik.ai/vs/apollo), Clay, Lusha seats) | $59 to $1,000/month | **$9/mo cloud server + ~$20 to $80/mo** pay-as-you-go lookups |
| Recruiting & CV screening SaaS seats | $150 to $400/month | **$9/mo cloud server + pay-as-you-go** per search |
| Competitor tracking & review intel suites | $150 to $1,800/month | **$9/mo cloud server + ~$15 to $50/mo** pay-as-you-go |
| Personal notes, parenting & language apps | $30 to $120/month | **$9/mo cloud server (or free on your Mac) + ~$5/mo** OpenRouter |

Detailed side-by-side comparisons: [Tuik vs Taplio](https://tuik.ai/vs/taplio) · [Tuik vs Apollo](https://tuik.ai/vs/apollo) · [Tuik vs n8n](https://tuik.ai/vs/n8n) · [Tuik vs Claude Agents](https://tuik.ai/vs/claude-agents) · [Tuik vs Grok Bot](https://tuik.ai/vs/grok-bot)

---

## 🧩 Which free self-hosted AI agents are included?

This catalog grows over time as we build and open-source new agents. Every agent installs cleanly into its own isolated folder and never touches your other setups.

### 🚀 For Founders

Personal daily agents for solo founders and executives running on Telegram.

| Agent | Channel | What it does | Accounts needed | 1-command install |
|---|---|---|---|---|
| 🧠 [**Second Brain Agent**](for-founders/tuikbrain-agent/README.md) ([guide](https://tuik.ai/agents/second-brain-agent) · [engine](https://github.com/Tuik-AI/tuikbrain)) | Telegram | Connects to open-source [Tuik Brain](https://github.com/Tuik-AI/tuikbrain) to save notes, meetings, voice memos, screenshots, and contacts in plain Markdown files, search fast, and send pre-call briefs and follow-up nudges. | [OpenRouter](https://openrouter.ai/settings/keys), [Composio](https://dashboard.composio.dev/settings/api-keys), [treg.to](https://go.treg.to/marco) | `curl -fsSL https://tuik.ai/install.sh \| bash -s -- tuikbrain-agent` |
| ✍️ [**LinkedIn Agent**](for-founders/tuik-linkedin-agent/README.md) ([guide](https://tuik.ai/agents/linkedin-agent)) | Telegram | Learns your real writing voice, turns a 60-second voice note into 3 hook options and a clean draft, adds optional visuals, and publishes only after you tap Approve. | [OpenRouter](https://openrouter.ai/settings/keys), [treg.to](https://go.treg.to/marco), [Zernio](https://zernio.link/marco-rodrigues) | `curl -fsSL https://tuik.ai/install.sh \| bash -s -- tuik-linkedin-agent` |
| 🕵️ [**Competitor Analysis Agent**](for-founders/tuik-competitor-analysis-agent/README.md) ([guide](https://tuik.ai/agents/competitor-analysis-agent)) | Telegram | Tracks up to 3 of your brands, maps competitors, checks pricing and site setup, pulls real customer reviews, and builds visual positioning maps. | [OpenRouter](https://openrouter.ai/settings/keys), [treg.to](https://go.treg.to/marco), [Context.dev](https://link.context.dev/marco-rodrigues) | `curl -fsSL https://tuik.ai/install.sh \| bash -s -- tuik-competitor-analysis-agent` |

### 🏢 For Companies

Team-ready agents with approval previews, spend limits, and live `/access` teammate controls.

| Agent | Channel | What it does | Accounts needed | 1-command install |
|---|---|---|---|---|
| 📋 [**Project Manager Agent**](for-companies/tuik-pm-agent/README.md) ([guide](https://tuik.ai/agents/project-manager-agent)) | Slack | Connects to Notion in one click, tracks open tasks, drafts product specs, files bug tickets from Slack threads or screenshots, and previews every edit first. | [OpenRouter](https://openrouter.ai/settings/keys), Notion sign-in | `curl -fsSL https://tuik.ai/install.sh \| bash -s -- tuik-pm-agent` |
| 🎯 [**Lead Sourcing Agent**](for-companies/tuik-lead-sourcing-agent/README.md) ([guide](https://tuik.ai/agents/lead-sourcing-agent)) | Telegram or Slack | Builds up to 3 target customer profiles, finds matching B2B and B2C prospects with buying signals, verifies emails and phones, and syncs clean lists to your CRM or Sheets. | [OpenRouter](https://openrouter.ai/settings/keys), [treg.to](https://go.treg.to/marco), [Composio](https://dashboard.composio.dev/settings/api-keys), [Zernio](https://zernio.link/marco-rodrigues) | `curl -fsSL https://tuik.ai/install.sh \| bash -s -- tuik-lead-sourcing-agent` |
| 🧲 [**Recruiter Agent**](for-companies/tuik-recruiter-agent/README.md) ([guide](https://tuik.ai/agents/recruiter-agent)) | Telegram or Slack | Reads job descriptions and resumes (PDF, Word, CSV), pulls applicant CVs from Gmail or Outlook, sources matching LinkedIn profiles, verifies contacts, and prepares hiring briefs. | [OpenRouter](https://openrouter.ai/settings/keys), [treg.to](https://go.treg.to/marco), [Composio](https://dashboard.composio.dev/settings/api-keys) | `curl -fsSL https://tuik.ai/install.sh \| bash -s -- tuik-recruiter-agent` |

### 💛 For Everyone

Warm, private everyday companions on Telegram.

| Agent | Channel | What it does | Accounts needed | 1-command install |
|---|---|---|---|---|
| 🍼 [**Parenting Agent**](for-everyone/tuik-parenting-agent/README.md) | Telegram | Warm multilingual parenting partner for baby logs, sleep tracking, pumped milk expiry alerts, safe first-food prep, and printable fridge checklists. | [OpenRouter](https://openrouter.ai/settings/keys) | `curl -fsSL https://tuik.ai/install.sh \| bash -s -- tuik-parenting-agent` |
| ✨ [**Astrology Agent**](for-everyone/tuik-astrology-agent/README.md) | Telegram | Personal astrology companion for natal charts, daily transits, moon cycles, compatibility readings, and custom chart artwork powered by real ephemeris math. | [OpenRouter](https://openrouter.ai/settings/keys) | `curl -fsSL https://tuik.ai/install.sh \| bash -s -- tuik-astrology-agent` |
| 🗣️ [**English Coach Agent**](for-everyone/tuik-english-coach-agent/README.md) | Telegram | Patient daily English tutor for voice and text practice at your exact level (British or American), with gentle corrections and spaced word review. | [OpenRouter](https://openrouter.ai/settings/keys) | `curl -fsSL https://tuik.ai/install.sh \| bash -s -- tuik-english-coach-agent` |

---

## 🌍 Which languages do the agents speak?

Every agent in this catalog speaks **4 languages** natively across replies, welcome menus, commands, and status messages:

| Language | Installer flag | Notes |
|---|---|---|
| **English (United States)** | `en-US` | Default when you do not pick another language |
| **Spanish (Spain)** | `es-ES` | Natural Castilian Spanish phrasing |
| **French (France)** | `fr-FR` | Natural everyday French phrasing |
| **Portuguese (Portugal)** | `pt-PT` | Authentic European Portuguese phrasing |

Pick your default language during setup, or chat and send voice notes in any of the 4 languages anytime. (English Coach Agent focuses strictly on coaching English.)

---

## 🖥️ Do you need a 24/7 cloud server?

Every agent runs for free on your Mac or Linux computer. If you want your Telegram or Slack agent awake 24/7 for morning briefs, voice memos on the go, and instant team replies even when your laptop is closed, grab an affordable Ubuntu 24.04 cloud server:

- **Starter 12 GB server ($9/month):** Plenty of room for 1 private agent running 24/7. [Get the Contabo 12 GB server offer](https://www.kqzyfj.com/click-101540368-17323474)
- **Multi-agent 24 GB server ($16.80/month):** Comfortable room to run several agents side by side. [Get the Contabo 24 GB server offer](https://www.dpbolvw.net/click-101540368-17165317)

---

## 🔑 Which accounts do you need?

1. **[OpenRouter](https://openrouter.ai/settings/keys):** Used by every agent. One single key handles chat, web lookup, photo reading, and voice notes. [Add $10 to $20 in credits here](https://openrouter.ai/settings/credits).
2. **[treg.to](https://go.treg.to/marco):** Pay-as-you-go LinkedIn, X, company, and verified email/phone lookup for LinkedIn, Competitor Analysis, Lead Sourcing, Recruiter, and Second Brain contact research.
3. **[Zernio](https://zernio.link/marco-rodrigues):** 1-tap LinkedIn and X connection for publishing, scheduling, and approved outreach on LinkedIn Agent and Lead Sourcing Agent.
4. **[Context.dev](https://link.context.dev/marco-rodrigues):** G2, Google Maps, and Reddit review data plus competitor logos and brand colors for Competitor Analysis Agent.
5. **[Composio](https://dashboard.composio.dev/settings/api-keys):** One key for 1-click sign-in links across Gmail, Outlook, Calendar, Notion, Drive, Slack, Google Sheets, and CRMs.

---

## 🤝 Free self-hosted catalog or custom build at tuik.ai?

Every agent here is MIT-licensed and free forever. If your company needs private agents wired into internal tools, databases, or custom approval rules, we build and hand them over directly at **[tuik.ai](https://tuik.ai)**:

| What you need | Free Self-Hosted Catalog (this repo) | Custom Build at [tuik.ai](https://tuik.ai) |
|---|---|---|
| **Cost to Tuik** | **$0 forever** (MIT open source) | Fixed project scope, zero monthly Tuik retainer |
| **Ownership & privacy** | Runs on your server, your keys, your data | Runs on your infrastructure, full code ownership |
| **Integrations** | Built-in Telegram, Slack, Notion, CRM, Gmail, Outlook | Custom internal ERPs, Postgres/BigQuery, Stripe, billing, and proprietary APIs |
| **Workflows & guardrails** | Proven out-of-the-box templates | Tailored to your team's exact roles, approval chains, and compliance rules |
| **Setup & rollout** | 1-command self-install | Built, QA-tested, and handed over live to your team in days |

Want to talk through a custom build for your team? [Visit tuik.ai](https://tuik.ai) or [book a quick discovery call](https://calendar.app.google/SGfZy7pituzWKgFP9).

---

## ❓ Frequently asked questions

### Are these AI agents really free?
Yes. Every agent in this catalog is open source under the MIT License and costs **$0 to Tuik forever**. You pay only for the underlying model and data providers you choose to connect (usually $5 to $30/month for personal use) plus optional $9/month cloud hosting if you want 24/7 uptime.

### Does Tuik see my messages, files, or API keys?
No. Every agent runs directly on your own computer or Linux server with your own accounts, zero telemetry, and zero cloud hosting by Tuik. Read [SECURITY.md](SECURITY.md) for full privacy details.

### Should I run an agent on my Mac or a 24/7 cloud server?
Running locally on a Mac or Linux laptop is free and great for testing or working during desk hours. If you want instant Telegram or Slack replies, morning briefs, and scheduled reminders even while your laptop is closed, a $9/month Ubuntu cloud server keeps your agent online around the clock.

### Should I pick Telegram or Slack?
Solo founders and personal users usually prefer **Telegram** because voice memos, quick buttons, and mobile replies feel effortless. Teams usually prefer **Slack** so teammates can share an agent in channels with owner-managed `/access` controls.

### What if my company needs a custom AI agent?
If you want a private self-hosted agent connected to internal databases, ERPs, billing tools, or custom team approvals, [visit tuik.ai](https://tuik.ai) or [book a discovery call](https://calendar.app.google/SGfZy7pituzWKgFP9).
