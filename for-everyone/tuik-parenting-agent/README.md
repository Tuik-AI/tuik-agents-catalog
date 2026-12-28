<h1 align="center">💛 Parenting Agent</h1>

<p align="center">
  <strong>A warm, caring parenting partner on Telegram that remembers your family and keeps daily baby care organized.</strong><br/>
  Track feeds, sleep, pumped milk expiry, and starting solids, check food photos, and print fridge-ready PDF guides with one key.
</p>

<p align="center">
  <a href="#-what-it-does">What It Does</a> •
  <a href="#-handy-telegram-commands">Commands</a> •
  <a href="#-privacy--safety">Privacy</a> •
  <a href="#-what-you-need">What You Need</a> •
  <a href="#-quick-setup">Quick Setup</a>
</p>

---

At 2 a.m. with a crying baby, the last thing any parent wants is five different tracking apps, conflicting forum posts, or a cold robotic answer.

**Parenting Agent** is a warm, private parenting companion on Telegram built at [tuik.ai](https://tuik.ai) alongside [BLW Solids Tracker](https://blw.kareninatech.com/) and [MilkDrop Planner](https://drop.kareninatech.com/). It talks like a thoughtful, supportive parent friend, speaks **8 languages** naturally (including both European Portuguese and Brazilian Portuguese), remembers your children's ages and allergies, tracks your pumped milk stash and first foods, and sends printable PDF sheets straight into chat. Everything runs on your own server with **just one OpenRouter key**.

---

## 🧭 Quick Navigation

| I want to... | Go here |
|---|---|
| See everything Parenting Agent helps with every day | [What It Does](#-what-it-does) |
| Browse the one-tap Telegram commands | [Handy Telegram Commands](#-handy-telegram-commands) |
| Check privacy and family data safety | [Privacy & Safety](#-privacy--safety) |
| See what accounts and server are needed | [What You Need](#-what-you-need) |
| Install Parenting Agent on my own server | [Quick Setup](#-quick-setup) |

---

## ✨ What It Does

### 🍼 Pumped milk stash and expiry alerts (`/milk`)
- **Log bags in seconds:** Add pumped milk bags by text, quick voice note, photo of your stash, or CSV import (in `oz` or `mL`), and mark bags used in one tap.
- **No wasted milk:** Tracks CDC and AAP storage timelines so you see right away which bags are safe, coming due soon, or expiring within 24 hours, with optional morning nudges.
- **Fridge-ready printouts:** Generates a printable **7-Day Use-Oldest-First PDF** right inside Telegram so anyone feeding the baby knows which bag to grab next.

### 🥑 Starting solids and choking-safety guide (`/solids`)
- **82-food safety library:** Checks readiness guidelines and shows safe ways to cut and serve 82 common first foods by age, flagging choking hazards clearly.
- **Foods-tried and allergy log:** Keeps track of every food your baby has tried, cleared allergens, and foods they refused (with gentle retry ideas).
- **Printable 30-day checklist:** Sends a **30-Day First Foods Fridge Checklist PDF** straight in chat.

### 📸 Photo-first help in real life
- Snap a photo of a cut strawberry, grape, or toddler plate for a quick safety check.
- Photograph a snack ingredient label to check for honey, added salt, or family allergens.
- Snap a picture of a paper feeding or sleep chart from daycare to log it automatically.

### 📝 Daily diary and handoff sheets (`/log` & `/sleep`)
- Log feeds, naps, diapers, symptoms, and sweet milestones by typing or sending a voice note while holding your baby.
- Export clean, printable **Caregiver / Sitter Handoff PDFs** and **Pediatrician Visit Prep PDFs** whenever you need them.

### 👨‍👩‍👧 Family memory across 4 core languages (and more) (`/family`)
- Remembers your role (mom, dad, caregiver), preferred language, local time of day, kids' ages, allergies, and sleep routines automatically.
- Ready out of the box in **English (`en-US`), Spanish (`es-ES`), French (`fr-FR`), and European Portuguese (`pt-PT`)**, and also speaks Brazilian Portuguese, German, Italian, and Dutch naturally (including voice notes).
- Backed by **25 structured parenting guides** covering newborns, breastfeeding, sleep, discipline, co-parenting, childcare, blended families, and toddler life.

---

## 💬 Handy Telegram Commands

Just chat naturally (or send a voice note), or tap a shortcut from the Telegram menu:

- `/family`: View or update kids' ages, allergies, language, and timezone
- `/log`: Record feeds, diapers, symptoms, or daily notes, or print care sheets
- `/sleep`: Track naps, bedtime routines, and sleep stretches
- `/solids`: Check safe food prep, log first foods and allergens, or print the 30-day checklist
- `/milk`: Manage your pumped milk stash, check expiry dates, or print the 7-day plan
- `/reminders`: Set gentle reminders (like morning milk expiry checks or medicine times)
- `/credits`: Check your AI credit status
- `/new`: Start a fresh chat
- `/help`: Show the quick guide

---

## 🛡️ Privacy & Safety

- **Your family data stays private:** Runs on your own server with your own OpenRouter key. Your baby logs, photos, and family notes are never sold or shared with a third-party app.
- **Private Telegram access:** Only the Telegram account(s) you allow can talk to your agent.
- **Locked-down boundaries:** Parenting Agent stays strictly inside its parenting tools and cannot access other files or programs on your server.
- **Practical support, not a doctor:** For urgent symptoms or medical emergencies, it always encourages contacting your pediatrician or emergency care.

---

## 🔑 What You Need

### Accounts (takes 2 minutes)
1. **[OpenRouter](https://openrouter.ai/settings/keys) (Required):** One single key handles replies, photo checks, web lookup, and voice messages.
2. **A Telegram bot:** Free from `@BotFather` in Telegram.

### Server
Runs 24/7 on any Ubuntu or Debian Linux server. A starter **Contabo 12 GB VPS ($9/month)** runs it smoothly:
- [Starter 12 GB VPS ($9/month)](https://www.kqzyfj.com/click-101540368-17323474)
- [Multi-agent 24 GB VPS ($16.80/month)](https://www.dpbolvw.net/click-101540368-17165317)

---

## 🚀 Quick Setup

### One-command install (easiest)

```bash
curl -fsSL https://tuik.ai/install.sh | bash -s -- tuik-parenting-agent
```

Using **Claude Code**, **Cursor**, **Codex**, or **Hermes Agent**? Tell your agent: `Read https://tuik.ai/SKILL.md and install tuik-parenting-agent for me.` (See [INSTALL_WITH_AI.md](../../INSTALL_WITH_AI.md).)

Make sure [Hermes Agent](https://hermes-agent.nousresearch.com/docs) is installed on your Linux server, then run:

```bash
git clone https://github.com/Tuik-AI/tuik-free-agents-catalog.git
cd tuik-free-agents-catalog
bash install.sh --agent tuik-parenting-agent
```

Open `~/.hermes/profiles/tuik-parenting-agent/.env` (`chmod 600`) and add:
- `OPENROUTER_API_KEY`
- `TELEGRAM_BOT_TOKEN` and `TELEGRAM_ALLOWED_USERS`

Start Parenting Agent:

```bash
hermes --profile tuik-parenting-agent gateway run
```

Open Telegram, tap `/start`, introduce your family, and chat in whichever language feels most like home.

---

## 👋 Wrap-Up

Parenting Agent was built at [tuik.ai](https://tuik.ai) to give parents one warm, dependable place on Telegram for daily baby tracking, food safety, milk stash planning, and honest support without juggling five apps or subscriptions.
