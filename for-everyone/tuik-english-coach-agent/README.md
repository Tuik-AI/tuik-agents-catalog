<h1 align="center">🇬🇧 English Coach Agent 🇺🇸</h1>

<p align="center">
  <strong>A warm, private English tutor on Telegram for every level from A1 Beginner to C2 Proficiency.</strong><br/>
  Practise British or American English by text and voice notes, get gentle corrections, and build your personal vocabulary deck with one key.
</p>

<p align="center">
  <a href="#-what-your-coach-does">What Your Coach Does</a> •
  <a href="#-handy-telegram-commands">Commands</a> •
  <a href="#-privacy--safety">Privacy</a> •
  <a href="#-what-you-need">What You Need</a> •
  <a href="#-quick-setup">Quick Setup</a>
</p>

---

Learning English is much easier when you can practise a few minutes a day in real conversations instead of clicking through repetitive flashcard apps.

**English Coach Agent** is a friendly, private English tutor on Telegram built at [tuik.ai](https://tuik.ai). It teaches **British English** or **American English** (your choice, never mixed), adapts automatically to your level from **A1 Beginner to C2 Proficiency**, keeps practice immersive in English while supporting onboarding, menus, and grammar explanations in **English (`en-US`), Spanish (`es-ES`), French (`fr-FR`), and European Portuguese (`pt-PT`)**, and works naturally with both **text and voice notes**. Everything runs on your own server with **just one OpenRouter key**.

---

## 🧭 Quick Navigation

| I want to... | Go here |
|---|---|
| See everything English Coach helps you practise | [What Your Coach Does](#-what-your-coach-does) |
| Browse the one-tap Telegram commands | [Handy Telegram Commands](#-handy-telegram-commands) |
| Check privacy and safety boundaries | [Privacy & Safety](#-privacy--safety) |
| See what accounts and server are needed | [What You Need](#-what-you-need) |
| Install English Coach on my own server | [Quick Setup](#-quick-setup) |

---

## ✨ What Your Coach Does

### 🌍 English practice matched to your level (A1 to C2), with 4-language help
- **Real immersion without stress:** Conversations, quizzes, voice practice, and examples stay in English matched to your level (very short, simple everyday words at A1 and A2). Onboarding, menus, and brief grammar or feedback explanations also support **English (`en-US`), Spanish (`es-ES`), French (`fr-FR`), and European Portuguese (`pt-PT`)** whenever configured or requested.
- **Quick placement check:** Not sure of your level? Tap **Test My Level** (or write `test me`) for a quick 5-question check.
- **British or American, never mixed:** Pick your preferred variety once and every spelling, phrase, example, and tip follows it consistently.

### 🗣️ Text and voice-note practice
- **Speak freely:** Send a voice note anytime to practise speaking. Your coach reads what you said, responds naturally in text plus a spoken voice reply, and shares 1 or 2 helpful improvements.
- **Listen at your pace:** Ask to hear any word or sentence read aloud (automatically slower at A1 and A2 so every sound is clear).
- **Honest limits:** Voice notes arrive as written transcripts, so your coach cannot hear your accent directly and tells you so honestly. It focuses on text and audio only and never generates images or video.

### ✅ Clear, encouraging corrections
- Points out what worked first, then shows the better phrase, a short one-line reason, and a quick follow-up question so you use the fix right away.
- Remembers your recurring mistake patterns so future quizzes help you turn weak spots into strengths.

### 📚 Personal spaced-repetition word deck (`/words` & `/quiz`)
- Saves useful new English words and phrases with simple English meanings (never translations) and natural examples in your chosen variety.
- Brings back due words right when you need a refresher inside short 5-question quizzes, grading each recall so words stick long term.

### 💬 Role-play conversations and writing practice (`/practice`)
- Practise real-life moments tailored to your level: ordering food, travel, job interviews, work emails, everyday small talk, or debates.
- Get clear, practical feedback on short messages, emails, or paragraphs without ever feeling lectured.

---

## 💬 Handy Telegram Commands

Just chat or send a voice note anytime, tap the quick-start buttons on `/start`, or use a shortcut from the Telegram menu:

- `/start`: Open the welcome card with quick-start buttons
- `/level`: View or change your level (A1 to C2, or ask to be tested)
- `/dialect`: Switch between British English and American English
- `/practice`: Start a short real-life conversation
- `/quiz`: Take a 5-question quiz (mixing in due vocabulary words)
- `/words`: Learn 5 useful words or phrases and save them to your deck
- `/progress`: See your level, saved mistakes, and word deck progress
- `/credits`: Check your AI credit usage
- `/keys`: Add or update your OpenRouter API key right in chat
- `/new`: Start a fresh conversation
- `/help`: Show the quick guide

---

## 🛡️ Privacy & Safety

- **Your lessons stay private:** Runs on your own server with your own OpenRouter key. Your chats, voice notes, and learning profile are never sold or shared with a third-party app.
- **Private Telegram access:** Only the Telegram account(s) you allow can message your coach.
- **Locked-down boundaries:** Your coach stays strictly inside its English-coaching tools and cannot browse the web, run commands, generate images, or read other files on your server.

---

## 🔑 What You Need

### Accounts (takes 2 minutes)
1. **[OpenRouter](https://openrouter.ai/settings/keys) (Required):** One single key handles replies, voice-note transcription, and spoken audio replies.
2. **A Telegram bot:** Free from `@BotFather` in Telegram.

### Server
Runs 24/7 on any Ubuntu or Debian Linux server. A starter **Contabo 12 GB VPS ($9/month)** runs it smoothly:
- [Starter 12 GB VPS ($9/month)](https://www.kqzyfj.com/click-101540368-17323474)
- [Multi-agent 24 GB VPS ($16.80/month)](https://www.dpbolvw.net/click-101540368-17165317)

---

## 🚀 Quick Setup

### One-command install (easiest)

```bash
curl -fsSL https://tuik.ai/install.sh | bash -s -- tuik-english-coach-agent
```

Using **Claude Code**, **Cursor**, **Codex**, or **Hermes Agent**? Tell your agent: `Read https://tuik.ai/SKILL.md and install tuik-english-coach-agent for me.` (See [INSTALL_WITH_AI.md](../../INSTALL_WITH_AI.md).)

Make sure [Hermes Agent](https://hermes-agent.nousresearch.com/docs) is installed on your Linux server, copy this profile into `~/.hermes/profiles/tuik-english-coach-agent`, and run the bootstrap helper:

```bash
bash ~/.hermes/profiles/tuik-english-coach-agent/scripts/english-coach-bootstrap.sh
```

Open `~/.hermes/profiles/tuik-english-coach-agent/.env` (`chmod 600`) and add:
- `OPENROUTER_API_KEY`
- `TELEGRAM_BOT_TOKEN` and `TELEGRAM_ALLOWED_USERS`

Start your English Coach:

```bash
hermes --profile tuik-english-coach-agent gateway run
```

Open Telegram, tap `/start`, pick British or American English, and start practising right away.

---

## 👋 Wrap-Up

English Coach Agent was built at [tuik.ai](https://tuik.ai) to give learners a warm, patient, English-only tutor on Telegram with voice notes, honest feedback, and a personal vocabulary deck powered by a single key.
