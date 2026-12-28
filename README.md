<h1 align="center">Tuik Free Agents Catalog</h1>

<p align="center">
  <strong>9 ready-to-run AI agents you install in one command and own completely.</strong><br/>
  No monthly fee from Tuik. No lock-in. Runs privately on your own computer or $9/month Linux server.
</p>

<p align="center">
  <a href="#one-command-install">One-Command Install</a> •
  <a href="#the-9-free-agents">The 9 Agents</a> •
  <a href="#ask-your-ai-agent-to-install-it">Ask Your AI to Install</a> •
  <a href="#need-a-247-server">24/7 Server</a> •
  <a href="#custom-agents-for-your-company">Custom Agents</a>
</p>

---

Most AI tools charge $49 to $1,000 a month per seat, trap your data inside someone else's account, and still take hours to wire up.

We built the **Tuik Free Agents Catalog** at [tuik.ai](https://tuik.ai) so anyone can run practical, battle-tested AI agents inside **Telegram** or **Slack** on hardware they control. Every agent is free forever, locked down inside its own isolated folder, and powered by your own pay-as-you-go accounts.

---

## One-Command Install

Open your terminal (on your Mac, Linux computer, or Ubuntu server) and run:

```bash
curl -fsSL https://raw.githubusercontent.com/Tuik-AI/tuik-free-agents-catalog/main/install.sh | bash
```

Want to jump straight to one specific agent? Pass its name at the end:

```bash
curl -fsSL https://raw.githubusercontent.com/Tuik-AI/tuik-free-agents-catalog/main/install.sh | bash -s -- tuik-linkedin-agent
```

The installer walks you through everything step by step:

1. Checks whether you want to run on a 24/7 server or your current machine.
2. Lets you pick any of the 9 agents across **For Founders**, **For Companies**, and **For Everyone**.
3. Installs [Hermes Agent](https://hermes-agent.nousresearch.com/docs) automatically if you do not have it yet.
4. Creates a fresh, isolated profile for your agent (never touching your other setups).
5. Asks only for the keys that specific agent needs and checks each key live.
6. Connects Telegram (auto-detecting your user ID when you tap `/start`) or Slack (using the bundled app setup file) and starts your agent.

---

## Ask Your AI Agent to Install It

Already using **Claude Code**, **Cursor**, **Codex**, or **Hermes Agent**? Copy and paste this prompt into your coding assistant and let it handle the whole setup for you:

> Install an agent from `https://github.com/Tuik-AI/tuik-free-agents-catalog` following `INSTALL_WITH_AI.md`. First ask me whether I am installing on a 24/7 Linux server or my local machine (and share the Contabo $9/mo 12 GB or $16.80/mo 24 GB server links from `catalog.json` if I need one). Then show me the 9 agents grouped by For Founders, For Companies, and For Everyone, let me pick one, read `catalog.json` for its exact required and optional keys (showing the signup links from `catalog.json`), run `install.sh` to create an isolated profile without touching `default`, and walk me through connecting Telegram or Slack.

See [INSTALL_WITH_AI.md](INSTALL_WITH_AI.md) for the full agent-guided setup instructions and quick one-line prompts for each of the 9 agents.

---

## The 9 Free Agents

### For Founders

Daily personal agents built for solo founders and executives on Telegram.

| Agent | Channel | What it does | Accounts needed | Quick install command |
|---|---|---|---|---|
| [**Second Brain Agent**](for-founders/tuikbrain-agent/README.md) | Telegram | Saves notes, meetings, voice memos, screenshots, and contacts in your own Markdown folder, searches everything fast, and sends pre-meeting briefs and follow-up nudges. | [OpenRouter](https://openrouter.ai/settings/keys), [Composio](https://dashboard.composio.dev/settings/api-keys), optional [treg.to](https://go.treg.to/marco) | `... \| bash -s -- tuikbrain-agent` |
| [**LinkedIn Agent**](for-founders/tuik-linkedin-agent/README.md) | Telegram | Learns your real writing voice, turns a 60-second voice note into hook choices and a clean post, creates optional visuals, and publishes only after you tap Approve. | [OpenRouter](https://openrouter.ai/settings/keys), [treg.to](https://go.treg.to/marco), optional [Zernio](https://zernio.link/marco-rodrigues) | `... \| bash -s -- tuik-linkedin-agent` |
| [**Competitor Analysis Agent**](for-founders/tuik-competitor-analysis-agent/README.md) | Telegram | Tracks up to 3 of your brands, maps competitors, checks pricing and site setup, pulls real customer reviews, and draws positioning maps. | [OpenRouter](https://openrouter.ai/settings/keys), [treg.to](https://go.treg.to/marco), optional [Context.dev](https://link.context.dev/marco-rodrigues) | `... \| bash -s -- tuik-competitor-analysis-agent` |

### For Companies

Team-ready agents with approval checks, spend limits, and live teammate access controls.

| Agent | Channel | What it does | Accounts needed | Quick install command |
|---|---|---|---|---|
| [**Project Manager Agent**](for-companies/tuik-pm-agent/README.md) | Slack | Connects directly to Notion with 1-click sign-in, tracks open tasks, drafts product specs, files bug tickets from Slack threads, and previews every edit first. | [OpenRouter](https://openrouter.ai/settings/keys), Notion sign-in | `... \| bash -s -- tuik-pm-agent` |
| [**Lead Sourcing Agent**](for-companies/tuik-lead-sourcing-agent/README.md) | Telegram or Slack | Builds up to 3 customer profiles, finds matching B2B and B2C prospects with buying signals, verifies emails and phones, and syncs clean lists to your CRM or Google Sheets. | [OpenRouter](https://openrouter.ai/settings/keys), [treg.to](https://go.treg.to/marco), optional [Composio](https://dashboard.composio.dev/settings/api-keys), optional [Zernio](https://zernio.link/marco-rodrigues) | `... \| bash -s -- tuik-lead-sourcing-agent` |
| [**Recruiter Agent**](for-companies/tuik-recruiter-agent/README.md) | Telegram or Slack | Reads job descriptions and resumes (PDF, Word, CSV), pulls applicant CVs from Gmail or Outlook, sources matching LinkedIn profiles, verifies contacts, and builds hiring briefs. | [OpenRouter](https://openrouter.ai/settings/keys), [treg.to](https://go.treg.to/marco), optional [Composio](https://dashboard.composio.dev/settings/api-keys) | `... \| bash -s -- tuik-recruiter-agent` |

### For Everyone

Private everyday companions on Telegram that need just one OpenRouter account.

| Agent | Channel | What it does | Accounts needed | Quick install command |
|---|---|---|---|---|
| [**Parenting Agent (Nina)**](for-everyone/tuik-parenting-agent/README.md) | Telegram | Warm parenting companion in 8 languages for daily baby logs, sleep, pumped milk expiry alerts, safe first foods, and printable fridge checklists. | [OpenRouter](https://openrouter.ai/settings/keys) | `... \| bash -s -- tuik-parenting-agent` |
| [**Astrology Agent**](for-everyone/tuik-astrology-agent/README.md) | Telegram | Personal astrology companion for natal charts, daily transits, moon cycles, compatibility readings, and custom chart artwork using real ephemeris math. | [OpenRouter](https://openrouter.ai/settings/keys) | `... \| bash -s -- tuik-astrology-agent` |
| [**English Coach Agent**](for-everyone/tuik-english-coach-agent/README.md) | Telegram | Patient daily English tutor for voice and text practice at your exact level (British or American), with gentle corrections and spaced word review. | [OpenRouter](https://openrouter.ai/settings/keys) | `... \| bash -s -- tuik-english-coach-agent` |

*(Replace `...` in the table above with `curl -fsSL https://raw.githubusercontent.com/Tuik-AI/tuik-free-agents-catalog/main/install.sh`.)*

---

## Need a 24/7 Server?

You can run any agent on your own Mac or Linux computer for free. If you want your Telegram or Slack agent to reply around the clock even when your laptop is closed, a small Ubuntu 24.04 server works great:

- **[Contabo 12 GB VPS ($9/month)](https://www.kqzyfj.com/click-101540368-17323474)**: Enough room for 1 private agent running 24/7.
- **[Contabo 24 GB VPS ($16.80/month)](https://www.dpbolvw.net/click-101540368-17165317)**: Comfortable room to run multiple agents side by side.

---

## Accounts and Transparent Referral Note

You pay the providers directly for what you use (usually $5 to $30 a month depending on how heavily you chat) and **$0 to Tuik**:

- **[OpenRouter](https://openrouter.ai/settings/keys)** (Required for all 9 agents): One single key handles AI replies, web lookup, photo reading, and voice notes. [Add $10 to $20 in credits here](https://openrouter.ai/settings/credits).
- **[treg.to](https://go.treg.to/marco)** (Referral link): Pay-as-you-go LinkedIn, X, company, and verified contact research for LinkedIn, Competitor, Lead Sourcing, Recruiter, and optional Second Brain enrichment.
- **[Zernio](https://zernio.link/marco-rodrigues)** (Referral link): Optional 1-tap LinkedIn connection for publishing, scheduling, and approved outreach.
- **[Context.dev](https://link.context.dev/marco-rodrigues)** (Referral link): Optional G2, Google Maps, and Reddit review data plus brand visuals for Competitor Analysis.
- **[Composio](https://dashboard.composio.dev/settings/api-keys)**: 1-click sign-in links for Gmail, Outlook, Calendar, Notion, Drive, Slack, Google Sheets, and CRMs.

**Transparency note:** The Contabo, treg.to, Zernio, and Context.dev links above are referral links. Using them costs you nothing extra and helps fund free updates and new agents in this open-source catalog.

---

## Safety and Privacy Built In

Every agent in this catalog ships with strict privacy boundaries out of the box:

- **Your server, your data:** Notes, drafts, family logs, resumes, and keys live on your own machine, never on Tuik servers.
- **Isolated profiles:** Each agent lives in its own `~/.hermes/profiles/<agent-name>` folder and never touches your other profiles or files.
- **Strict safety guards:** Shell access, arbitrary file reads, and private network requests are blocked by default.
- **Approval before external actions:** Publishing a LinkedIn post, writing to Notion, syncing to a CRM, or running paid lead lookups always asks for your explicit approval first.
- **Zero secrets in this repo:** Every template is automatically audited before publishing so no personal IDs, API keys, or local server paths ever enter the catalog.

---

## Custom Agents for Your Company

These 9 agents are free forever for anyone to self-host. If your team wants a private AI agent custom-built around your internal tools, databases, approvals, and workflows, we build and hand over production systems at [tuik.ai](https://tuik.ai).

- Browse more workflows and book a call at **[tuik.ai](https://tuik.ai)**.
- Curious how this open-source catalog is structured and maintained? Read [PLAN.md](PLAN.md).
