<h1 align="center">📋 Project Manager Agent</h1>

<p align="center">
  <strong>Turn messy Slack threads into clean Notion tasks, product specs, and bug tickets automatically.</strong><br/>
  Runs in Slack, connects directly to Notion, and never edits a page without your approval.
</p>

<p align="center">
  <a href="#-what-it-does">What It Does</a> •
  <a href="#-handy-slack-commands">Commands</a> •
  <a href="#-safety--team-controls">Safety and Access</a> •
  <a href="#-what-you-need">What You Need</a> •
  <a href="#-quick-setup">Quick Setup</a>
</p>

---

Important product decisions, bug reports, and feature ideas happen in Slack every day, and half of them disappear up the scroll bar before anyone updates Notion.

We built the **Project Manager Agent** at [tuik.ai](https://tuik.ai) to close that gap without forcing your team to learn another tool. It lives right inside your Slack workspace, connects to your Notion workspace with a simple one-time sign-in, tracks tasks, drafts product specs, and files clean bug tickets from threads or screenshots. Every change shows a preview first and stamps who requested it in Slack.

---

## 🧭 Quick Navigation

| I want to... | Go here |
|---|---|
| See everything the PM Agent handles in Slack | [What It Does](#-what-it-does) |
| Browse Slack commands and team controls | [Handy Slack Commands](#-handy-slack-commands) |
| Check Notion safety and access rules | [Safety & Team Controls](#-safety--team-controls) |
| See the accounts and server needed | [What You Need](#-what-you-need) |
| Install it on my own server | [Quick Setup](#-quick-setup) |

---

## ✨ What It Does

### 📌 Keeps Notion tasks and boards up to date from Slack
- **Instant answers:** Ask what is open this sprint, what is blocked, or what changed on a project without leaving Slack.
- **Turn threads into tasks:** Mention the agent in a Slack conversation or drop a screenshot of a bug, and it drafts a clean Notion task with owner, priority, and context.
- **One-click updates:** Change statuses, add comments, or update task fields directly from chat, always with a preview before anything is saved.

### 📝 Drafts product specs (PRDs) and breaks them into tasks
- **Structured specs in minutes:** Describe a feature idea in plain English (or share a messy Slack discussion) and the agent drafts a clear, complete product spec covering the problem, goals, scope, edge cases, and rollout plan.
- **Publishes to Notion when you approve:** Review the draft in Slack, tweak what you want, and publish it cleanly into Notion along with follow-up tasks.

### 🐛 Clean bug capture from screenshots and threads
- Drop a screenshot, error clip, or customer message in Slack and the agent turns it into a structured bug report in Notion with clear reproduction steps.
- Includes optional routing for feedback or bug reports about the PM Agent itself so your team can flag tweaks right in chat.

### 🎙️ Handles text, screenshots, and voice notes
- Send a quick voice note or screenshot in Slack, and the agent understands it cleanly using the same single OpenRouter key.

### 🌍 Works in 4 languages
- Chat or send voice notes in **English (`en-US`)**, **Spanish (`es-ES`)**, **French (`fr-FR`)**, or **Portuguese (`pt-PT`)**. The agent switches automatically to match your message, and you can set your default language anytime via `TUIK_AGENT_LANG` in `.env`.

---

## 💬 Handy Slack Commands

Chat naturally in DMs or channels, or use quick shortcuts:

- `/pm`: Open the quick PM menu and workspace overview
- `/tasks`: View open tasks, blockers, or sprint updates from Notion
- `/prd`: Draft a structured product spec from an idea or thread
- `/bug`: File a structured bug ticket from a thread or screenshot
- `/find`: Search pages, specs, and tasks across Notion
- `/reminders`: Set recurring standup or backlog check reminders
- `/new`: Start a fresh thread context
- `/help`: Show the quick command guide

### Owner-only team controls
The person who sets up the agent controls access right inside Slack (live, with no restart needed):
- `/access add name@company.com`: Allow a teammate to talk to the agent
- `/access remove name@company.com`: Remove a teammate's access
- `/access list`: See everyone who currently has access

---

## 🛡️ Safety & Team Controls

- **Approval before every Notion change:** The agent never creates or edits a Notion page, task, or comment without showing you a clear preview and waiting for your confirmation.
- **No accidental deletions:** Deleting pages, archiving databases, or wiping Notion content is permanently blocked.
- **Clear attribution on every edit:** Every page or comment created through Slack is clearly stamped with `Requested by <Name> via Slack`.
- **Owner-controlled access:** Anyone not on your allowed list is ignored silently.
- **Your server, your key:** Runs inside an isolated profile on your own server with zero monthly fee from Tuik.

---

## 🔑 What You Need

### Accounts (takes 3 minutes)
1. **[OpenRouter](https://openrouter.ai/settings/keys) (Required):** One single key covers chat, screenshot reading, web lookup, and voice notes.
2. **Notion account (Required):** Connects with a one-time sign-in link, so you do not need to hunt for a Notion developer key.
3. **Slack workspace (Required):** Connects through our guided setup (one dedicated private Slack app for your company).

### Server
Runs 24/7 on any Ubuntu or Debian Linux server. A starter **Contabo 12 GB VPS ($9/month)** is plenty:
- [Starter 12 GB VPS ($9/month)](https://www.kqzyfj.com/click-101540368-17323474)
- [Multi-agent 24 GB VPS ($16.80/month)](https://www.dpbolvw.net/click-101540368-17165317)

---

## 🚀 Quick Setup

### One-command install (easiest)

```bash
curl -fsSL https://raw.githubusercontent.com/Tuik-AI/tuik-free-agents-catalog/main/install.sh | bash -s -- tuik-pm-agent
```

Using **Claude Code**, **Cursor**, **Codex**, or **Hermes Agent**? See [INSTALL_WITH_AI.md](../../INSTALL_WITH_AI.md) for a one-paste prompt.

### Option A: Guided free setup on tuik.ai (easiest)
Start the free guided Slack + Notion setup on the [Project Manager Agent page](https://tuik.ai/agents/project-manager-agent).

### Option B: Self-install with Hermes Agent
Make sure [Hermes Agent](https://hermes-agent.nousresearch.com/docs) is installed on your Linux server, then run:

```bash
git clone https://github.com/Tuik-AI/tuik-free-agents-catalog.git
cd tuik-free-agents-catalog
bash install.sh --agent tuik-pm-agent
```

1. Open `.env` and fill in `OPENROUTER_API_KEY`, `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN`, `SLACK_ALLOWED_USERS`, and `PM_AGENT_OWNER_IDS` (plus optional `TUIK_AGENT_LANG` if you want to default to `es-ES`, `fr-FR`, or `pt-PT`).
2. In `config.yaml`, replace `REPLACE_WITH_SLACK_ADMIN_USER_ID` with your Slack member ID (`U...`) so you can run owner commands like `/access`.
3. Sign in to Notion once:

```bash
hermes --profile tuik-pm-agent mcp login notion
hermes --profile tuik-pm-agent mcp test notion
```

4. Start the agent:

```bash
hermes --profile tuik-pm-agent gateway run
```

Open Slack, message your PM Agent with `/help` or ask it to pull your open Notion tasks, and add teammates anytime with `/access add`.

---

## 👋 Wrap-Up

We built the Project Manager Agent at [tuik.ai](https://tuik.ai) so product and engineering teams stop losing decisions in Slack threads and keep Notion clean without spending hours every week moving cards by hand.
