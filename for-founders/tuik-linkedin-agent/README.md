<h1 align="center">✍️ LinkedIn Agent</h1>

<p align="center">
  <strong>Turn a 60-second Telegram voice note into a LinkedIn post that actually sounds like you.</strong><br/>
  Learns your real voice, pitches hooks first, designs optional visuals, and publishes only when you tap Approve.
</p>

<p align="center">
  <a href="#-what-it-does">What It Does</a> •
  <a href="#-handy-telegram-commands">Commands</a> •
  <a href="#-safety--ownership">Safety</a> •
  <a href="#-what-you-need">What You Need</a> •
  <a href="#-quick-setup">Quick Setup</a>
</p>

---

Most AI LinkedIn tools spit out the same cheesy hooks, fake inspiration, and corporate buzzwords that everyone scrolls right past. And you still end up paying $49 to $149 a month for a tool that makes you sound like a robot.

We built the **LinkedIn Agent** at [tuik.ai](https://tuik.ai) to feel like a real ghostwriter living inside your Telegram chat. Send a 60-second voice note after a client call, pick the opening hook you like best in one tap, optionally add a founder photo or clean infographic, and publish or schedule straight to LinkedIn only after you approve.

---

## 🧭 Quick Navigation

| I want to... | Go here |
|---|---|
| See everything the LinkedIn Agent can do | [What It Does](#-what-it-does) |
| Browse the one-tap Telegram commands | [Handy Telegram Commands](#-handy-telegram-commands) |
| Check publishing and privacy safety | [Safety & Ownership](#-safety--ownership) |
| See the accounts and server needed | [What You Need](#-what-you-need) |
| Install it on my own server | [Quick Setup](#-quick-setup) |

---

## ✨ What It Does

### 🎙️ Learns your real voice (and what you hate)
- **Starts with your own writing:** Paste up to 4 posts or articles you wrote, drop your LinkedIn profile link so it imports them for you, or do a quick 5-minute voice interview about your stories and opinions.
- **Anti-examples included:** Save up to 2 examples of styles you never want to sound like so the agent stays far away from cringe tones.
- **Zero robotic writing:** Every draft goes through a strict plain-English check before you ever see it, cutting out fake punchlines, corporate fluff, and telltale AI phrasing.

### 🗣️ 60-second voice note to finished post
- Hold the Telegram mic button while walking or right after a meeting and ramble through an idea, lesson, or customer story.
- The agent keeps your natural phrasing and real stakes instead of flattening it into generic advice.

### 🪝 Pick your favorite hook first
- Before writing a full post, the agent pitches **3 short opening hooks** with one-tap buttons (`Hook 1`, `Hook 2`, `Hook 3`, or `3 Fresh Hooks`).
- Tap the one that grabs you, and it drafts the full post around that angle.
- Drafts appear inside clean shaded cards in Telegram so the post copy is easy to read and review.

### 🎨 Optional founder photos and clean infographics
- **Credible visuals:** Add a realistic founder/business photo (using up to 10 reference photos of you or your brand) or turn a key idea into a crisp data infographic.
- **Keep it text-only whenever you want:** One tap switches between text-only, photo, or infographic, and approved visuals upload automatically when you publish.

### 📅 One-tap publishing, scheduling, and reminders
- Connect your LinkedIn personal profile or company page in one tap using [Zernio](https://zernio.link/marco-rodrigues).
- Links are automatically placed in the first comment instead of hurting post reach.
- Tap **Publish Now** or **Schedule Best Slot** when you are happy with the draft.
- Set up to 5 personal posting reminders with `/reminders` so you stay consistent without naggy alerts.

---

## 💬 Handy Telegram Commands

Chat naturally or tap a shortcut from the Telegram menu:

- `/style`: View or update your voice examples and anti-examples
- `/ideas`: Brainstorm fresh post angles or research trending posts in your niche
- `/drafts`: Review or continue posts in progress
- `/connect`: Link your LinkedIn profile or company page in one tap
- `/reminders`: Add, pause, or delete posting reminders
- `/credits`: Check your AI credit status
- `/new`: Start a fresh chat
- `/help`: Show the quick command guide

---

## 🛡️ Safety & Ownership

- **Nothing goes live without your tap:** Publishing, scheduling, or canceling a LinkedIn post always requires your explicit approval button first.
- **Strictly private:** Only your Telegram account can message the bot.
- **Isolated workspace:** Runs on your own server with no access to your private files, shell, or unrelated apps.
- **Zero monthly software fee from Tuik:** You own the agent, the voice profile, and your drafts.

---

## 🌍 Languages

Works in **English (`en-US`)**, **Spanish (`es-ES`)**, **French (`fr-FR`)**, and **European Portuguese (`pt-PT`)**. Set your preferred default with `TUIK_AGENT_LANG` in `.env` (defaults to `en-US`), or write and send voice notes in any of these 4 languages and the agent replies and drafts in that language.

---

## 🔑 What You Need

### Accounts (takes 3 minutes)
1. **[OpenRouter](https://openrouter.ai/settings/keys) (Required):** One key for writing, voice transcription, and optional post images.
2. **[treg.to](https://go.treg.to/marco) (Required):** Reads your LinkedIn profile to learn your voice and researches live LinkedIn posts in your space.
3. **[Zernio](https://zernio.link/marco-rodrigues) (Required):** Handles 1-tap LinkedIn sign-in, publishing, scheduling, and post stats.
4. **A Telegram bot:** Free from `@BotFather` in Telegram (or created automatically through our guided setup).

### Server
Runs 24/7 on any Ubuntu or Debian Linux server. A starter **Contabo 12 GB VPS ($9/month)** is plenty:
- [Starter 12 GB VPS ($9/month)](https://www.kqzyfj.com/click-101540368-17323474)
- [Multi-agent 24 GB VPS ($16.80/month)](https://www.dpbolvw.net/click-101540368-17165317)

---

## 🚀 Quick Setup

### One-command install (easiest)

```bash
curl -fsSL https://raw.githubusercontent.com/Tuik-AI/tuik-free-agents-catalog/main/install.sh | bash -s -- tuik-linkedin-agent
```

Using **Claude Code**, **Cursor**, **Codex**, or **Hermes Agent**? See [INSTALL_WITH_AI.md](../../INSTALL_WITH_AI.md) for a one-paste prompt.

### Option A: Guided free setup on tuik.ai (easiest)
Start the free guided setup on the [LinkedIn Agent page](https://tuik.ai/agents/linkedin-agent).

### Option B: Self-install with Hermes Agent
Make sure [Hermes Agent](https://hermes-agent.nousresearch.com/docs) is installed on your Linux server, then run:

```bash
git clone https://github.com/Tuik-AI/tuik-free-agents-catalog.git
cd tuik-free-agents-catalog
bash install.sh --agent tuik-linkedin-agent
```

Open `~/.hermes/profiles/tuik-linkedin-agent/.env` (`chmod 600`) and fill in:
- `OPENROUTER_API_KEY`
- `TELEGRAM_BOT_TOKEN` and `TELEGRAM_ALLOWED_USERS`
- `TREG_TOKEN`
- `ZERNIO_API_KEY`

Start the bot:

```bash
hermes --profile tuik-linkedin-agent gateway run
```

Open Telegram, tap `/start`, share up to 4 posts you have written (or your LinkedIn URL), send `/connect` to link your account, and record your first voice note.

---

## 👋 Wrap-Up

We built the LinkedIn Agent at [tuik.ai](https://tuik.ai) so founders can show up consistently on LinkedIn in their real voice, without hiring a monthly ghostwriter or sounding like every other AI post in the feed.
