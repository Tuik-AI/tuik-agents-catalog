<h1 align="center">🧰 Tuik Free Agents Catalog</h1>

<p align="center">
  <strong>Free self-hosted AI agents for founders, companies, and everyday life.</strong><br/>
  Installed in one command on your own computer or a $9/month Linux server, with new agents added regularly.
</p>

<p align="center">
  <a href="https://github.com/Tuik-AI/tuik-free-agents-catalog/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/Tuik-AI/tuik-free-agents-catalog/ci.yml?branch=main&label=CI%20Security%20Audit&style=flat-square" alt="CI Security Audit" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-313131?style=flat-square" alt="MIT License" /></a>
  <a href="#-speaks-4-languages-out-of-the-box"><img src="https://img.shields.io/badge/Languages-en--US%20%7C%20es--ES%20%7C%20fr--FR%20%7C%20pt--PT-9e3b30?style=flat-square" alt="4 Languages" /></a>
  <a href="SECURITY.md"><img src="https://img.shields.io/badge/Telemetry-Zero-2e7d32?style=flat-square" alt="Zero Telemetry" /></a>
  <a href="https://tuik.ai"><img src="https://img.shields.io/badge/Built%20by-tuik.ai-313131?style=flat-square" alt="Visit tuik.ai" /></a>
</p>

> **Using Claude Code, Cursor, Codex, or Hermes?**
> Tell your agent: `Read https://tuik.ai/SKILL.md and install a Tuik agent for me.`

---

## 🚀 Install in One Command

Run this on your Mac, Linux computer, or Ubuntu server:

```bash
curl -fsSL https://tuik.ai/install.sh | bash
```

Jump straight to one agent (with optional `--lang` or safe in-place `--upgrade`):

```bash
curl -fsSL https://tuik.ai/install.sh | bash -s -- tuik-linkedin-agent
curl -fsSL https://tuik.ai/install.sh | bash -s -- --agent tuik-pm-agent --lang pt-PT
curl -fsSL https://tuik.ai/install.sh | bash -s -- --agent tuik-linkedin-agent --upgrade
```

**Inspect before running:**

```bash
curl -fsSL https://tuik.ai/install.sh -o install.sh && less install.sh
```

*(Prefer GitHub raw directly for forks or mirrors? Use `https://raw.githubusercontent.com/Tuik-AI/tuik-free-agents-catalog/main/install.sh`. Using Claude Code, Cursor, or Skills CLI? Run `npx skills add Tuik-AI/tuik-free-agents-catalog` or see [INSTALL_WITH_AI.md](INSTALL_WITH_AI.md).)*

### Preview of the interactive picker (`install.sh --list`)

```text
Tuik Free Agents Catalog (self-hosted agents)

  For Founders - Daily personal agents for solo founders and executives on Telegram.
    - tuikbrain-agent (Telegram)
    - tuik-linkedin-agent (Telegram)
    - tuik-competitor-analysis-agent (Telegram)

  For Companies - Team-ready agents for product, sales, and hiring on Slack or Telegram.
    - tuik-pm-agent (Slack)
    - tuik-lead-sourcing-agent (Telegram + Slack)
    - tuik-recruiter-agent (Telegram + Slack)

  For Everyone - Private everyday companions on Telegram.
    - tuik-parenting-agent (Telegram)
    - tuik-astrology-agent (Telegram)
    - tuik-english-coach-agent (Telegram)
```

---

## 💬 What It Actually Looks Like in Chat

### 1. LinkedIn Agent (Telegram: 60-second voice note to approved post)

```text
You: [Voice note, 0:54] "Just got off a call with a founder paying $1,100/mo across three
     lead tools and still getting bounced emails. Let's write about why owning your own
     stack beats per-seat markups."

LinkedIn Agent:
  Pick an opening hook:
  [Hook 1] "A founder showed me his $1,100/month sales stack today. Half the emails bounced."
  [Hook 2] "Most teams do not have a lead problem. They have a per-seat subscription problem."
  [Hook 3] "We replaced a $1,100/month outreach stack with a $9 server and pay-as-you-go data."
  [3 Fresh Hooks]

You: [Tap Hook 1]

LinkedIn Agent:
  > A founder showed me his $1,100/month sales stack today.
  > Half the emails still bounced.
  > ... (finished post in your own writing voice, zero AI filler)

  [Publish Now]  [Schedule Best Slot]  [Add Visual]  [Edit]
```

### 2. Project Manager Agent (Slack: bug screenshot to Notion ticket with approval)

```text
You (in #product-bugs): @Project Manager Agent [uploads screenshot] Checkout button freezes
     on mobile Safari after applying a coupon code.

Project Manager Agent:
  Ready to create this Notion bug ticket (requested by @Alex):
  - Title: Mobile Safari checkout freezes after coupon code applied
  - Priority: High
  - Steps & screenshot summary extracted cleanly
  - Suggested owner: @Sara

  [Create in Notion]  [Edit Fields]  [Cancel]
```

### 3. Parenting Agent Nina (Telegram: milk expiry and first-foods safety)

```text
You: [Photo of cut grapes on a toddler plate] Safe for Leo (10 months)? Also check my milk stash.

Nina:
  Quick safety heads-up before you serve that plate: those grapes are cut in halves,
  which is still a choking hazard at 10 months. Quarter them lengthwise into thin strips first.

  Milk stash check (4 bags in fridge):
  - 1 bag (120 mL, pumped 3 days ago): Use by tomorrow morning!
  - 3 bags in freezer: Safe through next month.

  [Print 7-Day Milk Plan PDF]  [Log Today's Feed]
```

---

## 💰 What This Replaces (Monthly Cost Math)

You pay the underlying providers directly for what you actually use, and **$0 to Tuik**:

| Typical monthly software stack | Typical cost | With Tuik Free Agents Catalog |
|---|---|---|
| LinkedIn ghostwriter tools (Taplio, AuthoredUp) | $49 to $149/month | **$9/mo VPS + ~$5 to $15/mo** pay-as-you-go APIs |
| B2B lead databases (Apollo, Clay, Lusha seats) | $59 to $1,000/month | **$9/mo VPS + ~$20 to $80/mo** pay-as-you-go lookups |
| Recruiting & CV screening SaaS seats | $150 to $400/month | **$9/mo VPS + pay-as-you-go** per search |
| Competitor tracking & review intel suites | $150 to $1,800/month | **$9/mo VPS + ~$15 to $50/mo** pay-as-you-go |
| Personal notes, parenting & language apps | $30 to $120/month | **$9/mo VPS (or free on your Mac) + ~$5/mo** OpenRouter |

---

## 🧩 Browse the Catalog

This catalog grows over time as we build and open-source new agents. Every command below installs into its own isolated profile and never touches your `default` setup.

### 🚀 For Founders

Personal daily agents for solo founders and executives running on Telegram.

| Agent | Channel | What it does | Accounts needed | 1-command install |
|---|---|---|---|---|
| 🧠 [**Second Brain Agent**](for-founders/tuikbrain-agent/README.md) | Telegram | Saves notes, meetings, voice memos, screenshots, and contacts in plain Markdown files, searches fast, and sends pre-call briefs and follow-up nudges. | [OpenRouter](https://openrouter.ai/settings/keys), [Composio](https://dashboard.composio.dev/settings/api-keys), optional [treg.to](https://go.treg.to/marco) | `curl -fsSL https://tuik.ai/install.sh \| bash -s -- tuikbrain-agent` |
| ✍️ [**LinkedIn Agent**](for-founders/tuik-linkedin-agent/README.md) | Telegram | Learns your real writing voice, turns a 60-second voice note into 3 hook options and a clean draft, adds optional visuals, and publishes only after you tap Approve. | [OpenRouter](https://openrouter.ai/settings/keys), [treg.to](https://go.treg.to/marco), optional [Zernio](https://zernio.link/marco-rodrigues) | `curl -fsSL https://tuik.ai/install.sh \| bash -s -- tuik-linkedin-agent` |
| 🕵️ [**Competitor Analysis Agent**](for-founders/tuik-competitor-analysis-agent/README.md) | Telegram | Tracks up to 3 of your brands, maps competitors, checks pricing and site setup, pulls real customer reviews, and builds visual positioning maps. | [OpenRouter](https://openrouter.ai/settings/keys), [treg.to](https://go.treg.to/marco), optional [Context.dev](https://link.context.dev/marco-rodrigues) | `curl -fsSL https://tuik.ai/install.sh \| bash -s -- tuik-competitor-analysis-agent` |

### 🏢 For Companies

Team-ready agents with approval previews, spend limits, and live `/access` teammate controls.

| Agent | Channel | What it does | Accounts needed | 1-command install |
|---|---|---|---|---|
| 📋 [**Project Manager Agent**](for-companies/tuik-pm-agent/README.md) | Slack | Connects to Notion in one click, tracks open tasks, drafts product specs, files bug tickets from Slack threads or screenshots, and previews every edit first. | [OpenRouter](https://openrouter.ai/settings/keys), Notion sign-in | `curl -fsSL https://tuik.ai/install.sh \| bash -s -- tuik-pm-agent` |
| 🎯 [**Lead Sourcing Agent**](for-companies/tuik-lead-sourcing-agent/README.md) | Telegram or Slack | Builds up to 3 target customer profiles, finds matching B2B and B2C prospects with buying signals, verifies emails and phones, and syncs clean lists to your CRM or Sheets. | [OpenRouter](https://openrouter.ai/settings/keys), [treg.to](https://go.treg.to/marco), optional [Composio](https://dashboard.composio.dev/settings/api-keys), optional [Zernio](https://zernio.link/marco-rodrigues) | `curl -fsSL https://tuik.ai/install.sh \| bash -s -- tuik-lead-sourcing-agent` |
| 🧲 [**Recruiter Agent**](for-companies/tuik-recruiter-agent/README.md) | Telegram or Slack | Reads job descriptions and resumes (PDF, Word, CSV), pulls applicant CVs from Gmail or Outlook, sources matching LinkedIn profiles, verifies contacts, and prepares hiring briefs. | [OpenRouter](https://openrouter.ai/settings/keys), [treg.to](https://go.treg.to/marco), optional [Composio](https://dashboard.composio.dev/settings/api-keys) | `curl -fsSL https://tuik.ai/install.sh \| bash -s -- tuik-recruiter-agent` |

### 💛 For Everyone

Warm, private everyday companions on Telegram that need just one OpenRouter account.

| Agent | Channel | What it does | Accounts needed | 1-command install |
|---|---|---|---|---|
| 🍼 [**Parenting Agent (Nina)**](for-everyone/tuik-parenting-agent/README.md) | Telegram | Warm multilingual parenting partner for baby logs, sleep tracking, pumped milk expiry alerts, safe first-food prep, and printable fridge checklists. | [OpenRouter](https://openrouter.ai/settings/keys) | `curl -fsSL https://tuik.ai/install.sh \| bash -s -- tuik-parenting-agent` |
| ✨ [**Astrology Agent**](for-everyone/tuik-astrology-agent/README.md) | Telegram | Personal astrology companion for natal charts, daily transits, moon cycles, compatibility readings, and custom chart artwork powered by real ephemeris math. | [OpenRouter](https://openrouter.ai/settings/keys) | `curl -fsSL https://tuik.ai/install.sh \| bash -s -- tuik-astrology-agent` |
| 🗣️ [**English Coach Agent**](for-everyone/tuik-english-coach-agent/README.md) | Telegram | Patient daily English tutor for voice and text practice at your exact level (British or American), with gentle corrections and spaced word review. | [OpenRouter](https://openrouter.ai/settings/keys) | `curl -fsSL https://tuik.ai/install.sh \| bash -s -- tuik-english-coach-agent` |

---

## 🌍 Speaks 4 Languages Out of the Box

Every agent in this catalog supports **4 native locales** cleanly across replies, welcome menus, commands, and status messages:

| Code | Language | Notes |
|---|---|---|
| `en-US` | **English (United States)** | Default if you do not pass `--lang` |
| `es-ES` | **Spanish (Spain)** | Natural Castilian Spanish phrasing |
| `fr-FR` | **French (France)** | Natural everyday French phrasing |
| `pt-PT` | **Portuguese (Portugal)** | Authentic European Portuguese phrasing |

Pick your default language during setup (`--lang pt-PT`, `--lang es-ES`, `--lang fr-FR`, or `--lang en-US`), or chat and send voice notes in any of the 4 languages anytime.

---

## 🖥️ Need a 24/7 Server?

Every agent runs for free on your Mac or Linux computer. If you want your Telegram or Slack agent awake 24/7 for morning briefs, voice memos on the go, and instant team replies even when your laptop is closed, grab an affordable Ubuntu 24.04 VPS:

- **Starter 12 GB VPS ($9/month):** Plenty of room for 1 private agent running 24/7. [Get the Contabo 12 GB VPS offer](https://www.kqzyfj.com/click-101540368-17323474)
- **Multi-agent 24 GB VPS ($16.80/month):** Comfortable room to run several agents side by side. [Get the Contabo 24 GB VPS offer](https://www.dpbolvw.net/click-101540368-17165317)

---

## 🔑 Accounts and Transparent Referral Note

1. **[OpenRouter](https://openrouter.ai/settings/keys) (Required for every agent):** One single key handles chat, web lookup, photo reading, and voice notes. [Add $10 to $20 in credits here](https://openrouter.ai/settings/credits).
2. **[treg.to](https://go.treg.to/marco) (Referral link):** Pay-as-you-go LinkedIn, X, company, and verified email/phone lookup for LinkedIn, Competitor Analysis, Lead Sourcing, Recruiter, and optional Second Brain contact research.
3. **[Zernio](https://zernio.link/marco-rodrigues) (Referral link):** Optional 1-tap LinkedIn connection for publishing, scheduling, and approved outreach.
4. **[Context.dev](https://link.context.dev/marco-rodrigues) (Referral link):** Optional G2, Google Maps, and Reddit review data plus competitor logos and brand colors.
5. **[Composio](https://dashboard.composio.dev/settings/api-keys):** One key for 1-click sign-in links across Gmail, Outlook, Calendar, Notion, Drive, Slack, Google Sheets, and CRMs.

**Honest referral note:** The Contabo, treg.to, Zernio, and Context.dev links above are referral links. They cost you nothing extra and help fund free updates, fixes, and new agents in this catalog.

---

## 🤝 Free Self-Hosted vs Custom Build at tuik.ai

Every agent here is MIT-licensed and free forever. If your company needs private agents wired into internal tools, databases, or custom approval rules, we build and hand them over directly at **[tuik.ai](https://tuik.ai)**:

| What you need | Free Self-Hosted Catalog (this repo) | Custom Build at [tuik.ai](https://tuik.ai) |
|---|---|---|
| **Cost to Tuik** | **$0 forever** (MIT open source) | Fixed project scope, zero monthly Tuik retainer |
| **Ownership & privacy** | Runs on your server, your keys, your data | Runs on your infrastructure, full code ownership |
| **Integrations** | Built-in Telegram, Slack, Notion, CRM, Gmail, Outlook | Custom internal ERPs, Postgres/BigQuery, Stripe, billing, and proprietary APIs |
| **Workflows & guardrails** | Proven out-of-the-box templates | Tailored to your team's exact roles, approval chains, and compliance rules |
| **Setup & rollout** | 1-command self-install (or ask your AI assistant) | Built, QA-tested, and handed over live to your team in days |

Want to talk through a custom build for your team? [Visit tuik.ai](https://tuik.ai) or [book a quick discovery call](https://calendar.app.google/SGfZy7pituzWKgFP9).

---

## 🛡️ Built for Privacy and Safety

Every agent ships with strict safety defaults verified on every push by GitHub Actions CI (read [SECURITY.md](SECURITY.md) for the full threat model and outbound host disclosure):

- **Your machine, your data:** Notes, voice memos, resumes, leads, and family logs stay strictly on your computer or server, with **zero telemetry** to Tuik.
- **Isolated profiles:** Each agent runs in `~/.hermes/profiles/<agent-name>` and never touches your `default` profile or unrelated files.
- **Fail-closed safety guards:** Shell commands, arbitrary file access, code execution, and private network requests are blocked by default.
- **Approval before external actions:** Publishing posts, editing Notion, syncing a CRM, or running paid lead lookups always previews first and waits for your tap.
- **Safe in-place upgrades:** `--upgrade` updates templates, hooks, and skills while keeping `.env`, `config.yaml`, databases, and `workspace/` untouched.

Interested in contributing a fix, translation, or new agent? Read [CONTRIBUTING.md](CONTRIBUTING.md) and [PLAN.md](PLAN.md).
