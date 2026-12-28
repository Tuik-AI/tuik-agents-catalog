<p align="center">
  <img src="https://raw.githubusercontent.com/Tuik-AI/tuikbrain/main/assets/banner.png" alt="Tuik Brain: A new brain, with zero headaches." width="100%" />
</p>

<h1 align="center">🧠 Second Brain Agent (Telegram)</h1>

<p align="center">
  <strong>A private Telegram assistant plugged straight into your Tuik Brain.</strong><br/>
  Send voice notes, drop screenshots, search past meetings and emails, and get pre-call briefs without opening ten apps.
</p>

<p align="center">
  <a href="#-what-it-does">What It Does</a> •
  <a href="#-automatic-daily-help">Daily Schedule</a> •
  <a href="#-handy-telegram-commands">Commands</a> •
  <a href="#-what-you-need">What You Need</a> •
  <a href="#-quick-setup">Quick Setup</a>
</p>

---

Have you ever walked into a call knowing you talked to this person two months ago, while the note is buried in an email, a Slack thread, or a meeting recap you cannot find in time?

We built the **Second Brain Agent** at [tuik.ai](https://tuik.ai) to fix that. It connects [Tuik Brain](https://github.com/Tuik-AI/tuikbrain) to your own private Telegram chat running 24/7 on your own server. You talk to it like a sharp chief of staff: send a quick voice memo after a call, forward a screenshot, or ask what you promised a client last Tuesday. Your notes stay in plain files you own, and you never pay a monthly subscription to Tuik.

---

## 🧭 Quick Navigation

| I want to... | Go here |
|---|---|
| See everything the Telegram agent can do | [What It Does](#-what-it-does) |
| Check the automatic briefs and reminders | [Automatic Daily Help](#-automatic-daily-help) |
| Browse the one-tap Telegram commands | [Handy Telegram Commands](#-handy-telegram-commands) |
| See the keys and server needed | [What You Need](#-what-you-need) |
| Install it step by step | [Quick Setup](#-quick-setup) |

---

## ✨ What It Does

### 📝 Save notes, voice memos, and screenshots in seconds
- **Just talk or type:** Send a text or hold the Telegram mic button after a call. The agent turns your ramble into a clean note, links the people and companies mentioned, and saves any to-dos into your follow-up list.
- **Search inside photos:** Drop a whiteboard photo or screenshot into chat and find it later just by describing what was on it.
- **Undo mistakes in one tap:** Every edit saves a backup first. Tap **Undo** (or type `/undo`) to put your last change right back.
- **Shape your own folders:** Starts with 8 simple folders (**People, Companies, Meetings, Projects, Ideas, Research, Notes, Media**), and you can add or change categories anytime in plain English.

### 🔍 Find anything in under 30 seconds
- **Search by idea:** Ask *"that pricing call where we talked about annual plans"* and it pulls together notes, emails, meeting recaps, and screenshots that match.
- **Search by exact detail:** Ask for a specific email address, phone number, invoice number, or link and it finds the exact match without guessing.
- **Clear answers with sources:** Ask a bigger question across everything you saved and get a straight answer with the notes it came from, plus a heads-up on what is still missing.

### 🔌 Connect 10 work apps in one click
Link **Gmail, Google Calendar, Outlook, Google Drive, Notion, Slack, HubSpot, ClickUp, Granola, and Fireflies** from clickable sign-in links right inside Telegram. You can link multiple accounts for the same app (like `work` and `personal`).
- **Act across your apps only after you tap Approve:** Ask it to draft or send an email, book a meeting, post in Slack, update HubSpot, or add a ClickUp task. It always shows you a full preview with **Cancel / Approve** buttons first, so nothing ever goes out behind your back.

### 🕵️ Quick research before meetings
- Look up a person's LinkedIn, role, recent posts, or company background before you hop on a call.
- Save the info to their contact note only when you ask, without ever overwriting your own private notes.

---

## ⏰ Automatic Daily Help

The agent runs **8 quiet background checks** so you get helpful nudges without noisy spam:

| When | What it sends you |
|---|---|
| **Every 15 minutes** | Spots calls starting in the next 5 to 30 minutes and sends a quick brief with who you are meeting and open promises. |
| **Every hour** | Pulls fresh emails, calendar events, Slack messages, Notion pages, HubSpot updates, ClickUp tasks, and meeting recaps quietly in the background. |
| **Daily at 02:00** | Connects people, companies, and projects across your last 7 days of notes and tidies up misfiled items. |
| **Daily at 08:00** | Morning recap of what arrived overnight, new captures, and your top open follow-ups. |
| **Daily at 09:00 & 15:00** | Checks that your connected apps and AI credits are healthy and alerts you only if something needs attention. |
| **Every 2 days at 10:00** | Suggests contacts missing background info and asks which ones you want looked up. |
| **Mon & Thu at 09:30** | Nudges you about overdue promises, items waiting on others for over 7 days, and key contacts going cold. |
| **Friday at 17:00** | Weekly review of closed vs open follow-ups and possible duplicate contacts to merge. |

---

## 💬 Handy Telegram Commands

- `/summary`: Today's recap of synced notes, calls, and open follow-ups
- `/search`: Search across notes, emails, meetings, contacts, and images
- `/loops`: See what you promised others and what you are waiting on
- `/connect`: Link or manage Gmail, Calendar, Outlook, Drive, Notion, Slack, HubSpot, ClickUp, Granola, or Fireflies
- `/labels`: Organize labels across multiple accounts (like `work` and `personal`)
- `/sync`: Pull fresh updates from your connected apps right now
- `/reminders`: View, pause, or delete your personal reminders
- `/customize`: Add or adjust folders and contact sections
- `/undo` (or `/revert`): Reverse your last save, edit, or follow-up update
- `/credits`: Check your AI credit balance
- `/new`: Start a fresh chat
- `/help`: Show the quick command list

---

## 🛡️ Built for Privacy & Ownership

- **Runs on your own server with your own keys:** Your notes live in plain text files on your machine, not locked inside a third-party SaaS app.
- **Strictly private:** Only your Telegram account can talk to the bot. Everyone else is ignored.
- **Safe boundaries:** The assistant can only work with your second brain and cannot poke around the rest of your server.
- **Approval before action:** Sending emails, booking calendar events, or editing connected apps always waits for your tap.

---

## 🌍 Languages

Works in **English (`en-US`)**, **Spanish (`es-ES`)**, **French (`fr-FR`)**, and **European Portuguese (`pt-PT`)**. Set your preferred default with `TUIK_AGENT_LANG` in `.env` (defaults to `en-US`), or write and send voice notes in any of these 4 languages and the assistant replies in that language.

---

## 🔑 What You Need

### Accounts (takes 3 minutes)
1. **[OpenRouter](https://openrouter.ai/settings/keys) (Required):** One key that runs chat, search, image reading, and voice messages.
2. **[Composio](https://app.composio.dev) (Recommended):** One key for 1-click sign-in across your 10 work apps.
3. **[treg.to](https://go.treg.to/marco) (Optional):** Powers deeper LinkedIn and company lookups before calls (capped at `$0.25` per lookup).
4. **A Telegram bot:** Free from `@BotFather` in Telegram (or created automatically through our guided setup).

### Server
Runs 24/7 on any Ubuntu or Debian Linux server. A starter **Contabo 12 GB VPS ($9/month)** easily runs Tuik Brain and your Telegram agent together:
- [Starter 12 GB VPS ($9/month)](https://www.kqzyfj.com/click-101540368-17323474)
- [Multi-agent 24 GB VPS ($16.80/month)](https://www.dpbolvw.net/click-101540368-17165317)

---

## 🚀 Quick Setup

### One-command install (easiest)

```bash
curl -fsSL https://raw.githubusercontent.com/Tuik-AI/tuik-free-agents-catalog/main/install.sh | bash -s -- tuikbrain-agent
```

Using **Claude Code**, **Cursor**, **Codex**, or **Hermes Agent**? See [INSTALL_WITH_AI.md](../../INSTALL_WITH_AI.md) for a one-paste prompt.

### Option A: Guided free setup on tuik.ai (easiest)
Skip the manual steps and walk through the free guided setup on the [Second Brain Agent page](https://tuik.ai/agents/second-brain-agent).

### Option B: Self-install with Hermes Agent
Make sure [Tuik Brain](https://github.com/Tuik-AI/tuikbrain) and [Hermes Agent](https://hermes-agent.nousresearch.com/docs) are installed on your server first, then run:

```bash
git clone https://github.com/Tuik-AI/tuik-free-agents-catalog.git
cd tuik-free-agents-catalog
bash install.sh --agent tuikbrain-agent
```

Next, open `.env` and add your keys (`OPENROUTER_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USERS`, optional `COMPOSIO_API_KEY` and `TREG_TOKEN`, and optional `TUIK_AGENT_LANG`). Update any default home directory path in `config.yaml` to match your server user, then start the bot:

```bash
hermes --profile tuikbrain-agent gateway run
```

Open your bot in Telegram, tap `/start`, and send `/connect` to link your first app.

---

## 👋 Wrap-Up

We built the Second Brain Agent at [tuik.ai](https://tuik.ai) so founders and operators can remember everything from their week in one private Telegram chat, without paying per-seat software fees or giving up control of their data.
