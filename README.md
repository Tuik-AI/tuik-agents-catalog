<p align="center">
  <img src="assets/banner.png" alt="Tuik Free Agents Catalog: Free AI agents, installed in 1 command." width="100%" />
</p>

<h1 align="center">🧰 Tuik Free Agents Catalog</h1>

<p align="center">
  <strong>Free self-hosted AI agents for founders, companies, and everyday life.</strong><br/>
  Installed in one command on your own computer or a $9/month Linux server, with new agents added regularly.
</p>

<p align="center">
  <a href="#-1-command-install">1-Command Install</a> •
  <a href="#-ask-your-ai-agent-to-install-it">Ask Your AI</a> •
  <a href="#-speaks-4-languages-out-of-the-box">4 Languages</a> •
  <a href="#-browse-the-catalog">Browse Catalog</a> •
  <a href="#-need-a-247-server">24/7 Server</a> •
  <a href="#-want-a-custom-agent-for-your-company">Custom Agents</a>
</p>

---

Have you ever tried to add AI to your daily work and realized twenty minutes later that you were signed up for four separate $99/month subscriptions, handing your private notes to someone else's cloud, and still copy-pasting between tabs?

We built the **Tuik Free Agents Catalog** at [tuik.ai](https://tuik.ai) to kill that setup tax for good. Instead of paying per-seat software fees for tools that trap your data, you get a growing catalog of **free, ready-to-use AI agents** running right inside **Telegram** or **Slack** on hardware you control. Every agent is free forever, locked inside its own private folder, works in **4 languages**, and uses your own pay-as-you-go accounts.

---

## 🧭 Quick Navigation

| I want to... | Go here |
|---|---|
| Install an agent in one terminal command | [1-Command Install](#-1-command-install) |
| Let Claude Code, Cursor, Codex, or Hermes install it for me | [Ask Your AI Agent to Install It](#-ask-your-ai-agent-to-install-it) |
| See the 4 supported languages | [Speaks 4 Languages Out of the Box](#-speaks-4-languages-out-of-the-box) |
| Browse the catalog (Founders, Companies, Everyone) | [Browse the Catalog](#-browse-the-catalog) |
| Pick a $9/month 24/7 Linux server and get my keys | [Need a 24/7 Server](#-need-a-247-server) |
| See how privacy and approval guards work | [Built for Privacy and Safety](#-built-for-privacy-and-safety) |
| Hire Tuik to build a custom agent for my team | [Want a Custom Agent for Your Company](#-want-a-custom-agent-for-your-company) |

---

## 🚀 1-Command Install

Open your terminal on a Mac, Linux computer, or Ubuntu server and run:

```bash
curl -fsSL https://raw.githubusercontent.com/Tuik-AI/tuik-free-agents-catalog/main/install.sh | bash
```

Want to jump straight to one agent (and pick your language right away)? Pass its name and optional `--lang` flag:

```bash
curl -fsSL https://raw.githubusercontent.com/Tuik-AI/tuik-free-agents-catalog/main/install.sh | bash -s -- tuik-linkedin-agent
curl -fsSL https://raw.githubusercontent.com/Tuik-AI/tuik-free-agents-catalog/main/install.sh | bash -s -- --agent tuik-pm-agent --lang pt-PT
```

### What the guided installer handles for you

1. **24/7 server check:** Asks whether you are on a 24/7 Linux server or your own laptop, and shares affordable Ubuntu server options if you want one.
2. **Pick your agent and language:** Choose any agent from the catalog across **For Founders**, **For Companies**, and **For Everyone**, plus your default language (`en-US`, `es-ES`, `fr-FR`, or `pt-PT`).
3. **Automatic engine setup:** Installs [Hermes Agent](https://hermes-agent.nousresearch.com/docs) automatically if missing, and guides Postgres setup if you choose Second Brain Agent.
4. **Clean isolated folder:** Creates a dedicated `~/.hermes/profiles/<agent-name>` setup and never touches your `default` profile or other agents.
5. **Only the keys you actually need:** Prompts strictly for that agent's required and optional keys, lets you skip optional ones, and checks every key live.
6. **Instant Telegram or Slack setup:** Auto-detects your Telegram user ID the moment you tap `/start`, or walks you through Slack with the bundled app setup file, then starts your agent.

---

## 🤖 Ask Your AI Agent to Install It

Already using **Claude Code**, **Cursor**, **Codex**, or **Hermes Agent**? Skip the manual steps and paste this single prompt into your coding assistant:

> Install an agent from `https://github.com/Tuik-AI/tuik-free-agents-catalog` following `INSTALL_WITH_AI.md`. First ask me whether I am installing on a 24/7 Linux server or my local machine (and share the Contabo $9/mo 12 GB or $16.80/mo 24 GB server links from `catalog.json` if I need one). Then show me the available catalog agents grouped by For Founders, For Companies, and For Everyone, ask which agent and default language (`en-US`, `es-ES`, `fr-FR`, or `pt-PT`) I want, read `catalog.json` for its exact required and optional keys with signup links, run `install.sh` with `--lang` to create an isolated profile without touching `default`, and walk me through connecting Telegram or Slack.

See [INSTALL_WITH_AI.md](INSTALL_WITH_AI.md) for direct one-line prompts for every single agent.

---

## 🌍 Speaks 4 Languages Out of the Box

Every agent in this catalog supports **4 native locales** cleanly across replies, welcome menus, commands, and status messages:

| Code | Language | Notes |
|---|---|---|
| `en-US` | **English (United States)** | Default if you do not pass `--lang` |
| `es-ES` | **Spanish (Spain)** | Natural Castilian Spanish phrasing |
| `fr-FR` | **French (France)** | Natural everyday French phrasing |
| `pt-PT` | **Portuguese (Portugal)** | Authentic European Portuguese phrasing |

Pick your default language during setup (with `--lang pt-PT`, `--lang es-ES`, `--lang fr-FR`, or `--lang en-US`), or just chat or send a voice note in any of the 4 languages anytime and your agent adapts naturally.

---

## 🧩 Browse the Catalog

This catalog grows over time as we build and open-source new agents. Every agent below installs in one command.

### 🚀 For Founders

Personal everyday agents for solo founders and executives running on Telegram.

| Agent | Channel | What it does for you | Accounts needed | Quick install |
|---|---|---|---|---|
| 🧠 [**Second Brain Agent**](for-founders/tuikbrain-agent/README.md) | Telegram | Saves notes, meetings, voice memos, screenshots, and contacts in your own Markdown folder, searches everything fast, and sends pre-call briefs and follow-up nudges. | [OpenRouter](https://openrouter.ai/settings/keys), [Composio](https://dashboard.composio.dev/settings/api-keys), optional [treg.to](https://go.treg.to/marco) | `... \| bash -s -- tuikbrain-agent` |
| ✍️ [**LinkedIn Agent**](for-founders/tuik-linkedin-agent/README.md) | Telegram | Learns your real writing voice, turns a 60-second voice note into 3 hook options and a clean draft, adds optional visuals, and publishes only after you tap Approve. | [OpenRouter](https://openrouter.ai/settings/keys), [treg.to](https://go.treg.to/marco), optional [Zernio](https://zernio.link/marco-rodrigues) | `... \| bash -s -- tuik-linkedin-agent` |
| 🕵️ [**Competitor Analysis Agent**](for-founders/tuik-competitor-analysis-agent/README.md) | Telegram | Tracks up to 3 of your brands, maps competitors, checks pricing and site setup, pulls real customer reviews, and builds visual positioning maps. | [OpenRouter](https://openrouter.ai/settings/keys), [treg.to](https://go.treg.to/marco), optional [Context.dev](https://link.context.dev/marco-rodrigues) | `... \| bash -s -- tuik-competitor-analysis-agent` |

### 🏢 For Companies

Team-ready agents with approval previews, spend limits, and live `/access` teammate controls.

| Agent | Channel | What it does for your team | Accounts needed | Quick install |
|---|---|---|---|---|
| 📋 [**Project Manager Agent**](for-companies/tuik-pm-agent/README.md) | Slack | Connects to Notion in one click, tracks open tasks, drafts product specs, files bug tickets from Slack threads or screenshots, and previews every edit first. | [OpenRouter](https://openrouter.ai/settings/keys), Notion sign-in | `... \| bash -s -- tuik-pm-agent` |
| 🎯 [**Lead Sourcing Agent**](for-companies/tuik-lead-sourcing-agent/README.md) | Telegram or Slack | Builds up to 3 target customer profiles, finds matching B2B and B2C prospects with buying signals, verifies emails and phones, and syncs clean lists to your CRM or Google Sheets. | [OpenRouter](https://openrouter.ai/settings/keys), [treg.to](https://go.treg.to/marco), optional [Composio](https://dashboard.composio.dev/settings/api-keys), optional [Zernio](https://zernio.link/marco-rodrigues) | `... \| bash -s -- tuik-lead-sourcing-agent` |
| 🧲 [**Recruiter Agent**](for-companies/tuik-recruiter-agent/README.md) | Telegram or Slack | Reads job descriptions and resumes (PDF, Word, CSV), pulls applicant CVs from Gmail or Outlook, sources matching LinkedIn profiles, verifies contacts, and prepares hiring briefs. | [OpenRouter](https://openrouter.ai/settings/keys), [treg.to](https://go.treg.to/marco), optional [Composio](https://dashboard.composio.dev/settings/api-keys) | `... \| bash -s -- tuik-recruiter-agent` |

### 💛 For Everyone

Warm, private everyday companions on Telegram that need just one OpenRouter account.

| Agent | Channel | What it does for you | Accounts needed | Quick install |
|---|---|---|---|---|
| 🍼 [**Parenting Agent (Nina)**](for-everyone/tuik-parenting-agent/README.md) | Telegram | Warm multilingual parenting partner for baby logs, sleep tracking, pumped milk expiry alerts, safe first-food prep, and printable fridge checklists. | [OpenRouter](https://openrouter.ai/settings/keys) | `... \| bash -s -- tuik-parenting-agent` |
| ✨ [**Astrology Agent**](for-everyone/tuik-astrology-agent/README.md) | Telegram | Personal astrology companion for natal charts, daily transits, moon cycles, compatibility readings, and custom chart artwork powered by real ephemeris math. | [OpenRouter](https://openrouter.ai/settings/keys) | `... \| bash -s -- tuik-astrology-agent` |
| 🗣️ [**English Coach Agent**](for-everyone/tuik-english-coach-agent/README.md) | Telegram | Patient daily English tutor for voice and text practice at your exact level (British or American), with gentle corrections and spaced word review. | [OpenRouter](https://openrouter.ai/settings/keys) | `... \| bash -s -- tuik-english-coach-agent` |

*(Replace `...` in the tables above with `curl -fsSL https://raw.githubusercontent.com/Tuik-AI/tuik-free-agents-catalog/main/install.sh`.)*

---

## 🖥️ Need a 24/7 Server?

Every agent runs for free on your Mac or Linux computer. If you want your Telegram or Slack agent awake 24/7 for morning briefs, voice memos on the go, and instant team replies even when your laptop is closed, grab an affordable Ubuntu 24.04 VPS:

- **Starter 12 GB VPS ($9/month):** Plenty of room for 1 private agent running 24/7. [Get the Contabo 12 GB VPS offer](https://www.kqzyfj.com/click-101540368-17323474)
- **Multi-agent 24 GB VPS ($16.80/month):** Comfortable room to run several agents side by side. [Get the Contabo 24 GB VPS offer](https://www.dpbolvw.net/click-101540368-17165317)

---

## 🔑 Accounts and Transparent Referral Note

You pay the providers directly for what you use (often $5 to $30 a month depending on how heavily you chat) and **$0 to Tuik**:

1. **[OpenRouter](https://openrouter.ai/settings/keys) (Required for every agent):** One single key handles chat, web lookup, photo reading, and voice notes. [Add $10 to $20 in credits here](https://openrouter.ai/settings/credits).
2. **[treg.to](https://go.treg.to/marco) (Referral link):** Pay-as-you-go LinkedIn, X, company, and verified email/phone lookup for LinkedIn, Competitor Analysis, Lead Sourcing, Recruiter, and optional Second Brain contact research.
3. **[Zernio](https://zernio.link/marco-rodrigues) (Referral link):** Optional 1-tap LinkedIn connection for publishing, scheduling, and approved outreach.
4. **[Context.dev](https://link.context.dev/marco-rodrigues) (Referral link):** Optional G2, Google Maps, and Reddit review data plus competitor logos and brand colors.
5. **[Composio](https://dashboard.composio.dev/settings/api-keys):** One key for 1-click sign-in links across Gmail, Outlook, Calendar, Notion, Drive, Slack, Google Sheets, and CRMs.

**Honest referral note:** The Contabo, treg.to, Zernio, and Context.dev links above are referral links. They cost you nothing extra and help fund free updates, fixes, and new agents in this catalog.

---

## 🛡️ Built for Privacy and Safety

Every agent ships with strict safety boundaries switched on from day one:

- **Your machine, your data:** Notes, voice memos, resumes, leads, and family logs stay on your own computer or server, never on Tuik servers.
- **Isolated profiles:** Each agent lives in `~/.hermes/profiles/<agent-name>` and cannot touch your `default` profile or other files.
- **Fail-closed safety guards:** Shell commands, arbitrary file access, and private network requests are blocked by default.
- **Approval before external actions:** Publishing a LinkedIn post, editing Notion, syncing a CRM, or running paid lead lookups always shows a clear preview and waits for your tap first.
- **Zero secrets in this catalog:** Every update runs through an automated security gate before publishing so no keys, personal IDs, or private server paths ever enter the repo.

---

## 🤝 Want a Custom Agent for Your Company?

Every agent in this catalog is free forever to self-host, and we add new ones regularly. If your company wants a private AI agent custom-built around your internal tools, databases, approval rules, and workflows, we build and hand over production systems you own at **[tuik.ai](https://tuik.ai)**.

- Book a quick call at **[tuik.ai](https://tuik.ai)** to talk through your team's workflow.
- Curious how this catalog is maintained and structured? Read [PLAN.md](PLAN.md).

---

## 👋 Wrap-Up

We built the Tuik Free Agents Catalog at [tuik.ai](https://tuik.ai) so founders, teams, and everyday users can run genuinely helpful AI agents they actually own, without paying monthly per-seat markups or spending a weekend debugging setup files.
