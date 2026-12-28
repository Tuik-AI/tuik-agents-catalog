<h1 align="center">🌙 Astrology Agent (Celeste)</h1>

<p align="center">
  <strong>A warm, private astrology guide on Telegram that tracks all 12 signs, exact birth charts, yearly forecasts, and Moon cycles.</strong><br/>
  Calculates real planetary positions, draws watercolor chart wheels on pure white, remembers charts for family and friends, and sends scheduled sky briefings with one key.
</p>

<p align="center">
  <a href="#-what-celeste-does">What Celeste Does</a> •
  <a href="#-handy-telegram-commands">Commands</a> •
  <a href="#-privacy--safety">Privacy</a> •
  <a href="#-what-you-need">What You Need</a> •
  <a href="#-quick-setup">Quick Setup</a>
</p>

---

Most horoscope apps recycle vague one-liners, hide your birth chart behind pricey subscriptions, and never let you save charts for your partner, kids, or close friends in one private place.

**Celeste** is a private astrology companion on Telegram built at [tuik.ai](https://tuik.ai). She supports **English (`en-US`), Spanish (`es-ES`), French (`fr-FR`), and European Portuguese (`pt-PT`)** out of the box (and switches automatically when you write or send a voice note in your preferred language). Every planetary degree, Rising sign, eclipse, and Solar Return is calculated with real astronomical precision, paired with watercolor chart wheels and storybook illustrations on a pure white background. Everything runs on your own server with **just one OpenRouter key**.

---

## 🧭 Quick Navigation

| I want to... | Go here |
|---|---|
| See everything Celeste helps with every day | [What Celeste Does](#-what-celeste-does) |
| Browse the one-tap Telegram commands | [Handy Telegram Commands](#-handy-telegram-commands) |
| Check privacy and data safety | [Privacy & Safety](#-privacy--safety) |
| See what accounts and server are needed | [What You Need](#-what-you-need) |
| Install Celeste on my own server | [Quick Setup](#-quick-setup) |

---

## ✨ What Celeste Does

### 🗺️ Exact birth charts and watercolor wheels (`/chart`)
- **Real astronomical math:** Computes your Sun, Moon, Rising sign, 12 Houses, retrogrades, elements, and tightest aspects from your birth date, time, and city (and works smoothly even if you do not know your birth time).
- **Phone-ready chart art:** Draws crisp, hand-inked watercolor chart wheels on a pure white background so degrees and placements read clearly on a phone screen.

### ♈ All 12 zodiac signs and daily transits (`/signs` & `/today`)
- **Pick any sign in one tap:** Pulls fresh daily, weekly, monthly, or yearly perspectives for all 12 signs grounded in today's exact Moon phase and planetary transits.
- **Personal transit tracking:** Shows which planets are activating your birth chart right now plus exact dates coming up over the next week or month.

### 📅 Yearly forecasts, synastry, and timing (`/year`, `/synastry`, `/moon`)
- **Solar Return and year ahead:** Builds a full yearly forecast for your current city, including your Annual Profection, Lord of the Year, eclipses in your houses, and every Mercury retrograde window.
- **Multi-person directory (`/profiles`):** Save charts for family, partners, friends, or clients and compare any two people with full synastry readings and bi-wheel charts.
- **Lunar calendar and favorable dates:** Track exact New Moons, Full Moons, eclipses, and supportive date windows for launches, trips, or big decisions.

### 🔔 Scheduled briefings and storybook art (`/reminders` & `/art`)
- **Two kinds of automatic briefings:** Turn on a **General Sky Briefing** (all 12 signs and fresh astrology news), a **Personal Briefing** timed to your city, or both, up to 10 active briefings.
- **Pure-white illustrations:** Creates poetic, phone-friendly storybook illustrations for your Big Three, yearly cover card, Moon phases, or any zodiac sign.

---

## 💬 Handy Telegram Commands

Chat with Celeste naturally in any language (text or voice note), or tap a shortcut from the Telegram menu:

- `/chart`: Calculate and read a full birth chart with a watercolor wheel
- `/signs`: Pick any of the 12 zodiac signs for today's forecast
- `/today`: Check today's sky and your personal transits
- `/year`: Build your full yearly forecast, Solar Return, and Mercury retrograde dates
- `/moon`: See the current Moon phase, upcoming lunations, and eclipses
- `/synastry`: Compare two charts for relationship or partnership compatibility
- `/news`: Get fresh astrology news and transit updates
- `/art`: Create a pure-white storybook astrological illustration
- `/profiles`: View or manage saved charts for yourself, family, and friends
- `/reminders`: Manage your scheduled general and personal briefings
- `/credits`: Check your AI credit usage
- `/keys`: Add or update your OpenRouter API key privately
- `/new`: Start a fresh chat while keeping all saved profiles
- `/help`: Show the quick command guide

---

## 🛡️ Privacy & Safety

- **Your charts stay yours:** Runs on your own server with your own OpenRouter key. Your birth details, saved family charts, and private questions are never shared with a third-party app.
- **Private Telegram access:** Only the Telegram account(s) you allow can talk to Celeste.
- **Locked-down boundaries:** Celeste stays strictly inside her astrology tools and cannot access other files or programs on your server.
- **Thoughtful perspective:** Astrology is offered for reflection and planning, never for medical, legal, or guaranteed financial advice.

---

## 🔑 What You Need

### Accounts (takes 2 minutes)
1. **[OpenRouter](https://openrouter.ai/settings/keys) (Required):** One single key handles Celeste's replies, web lookups, illustrations, and voice-note transcription.
2. **A Telegram bot:** Free from `@BotFather` in Telegram.

### Server
Runs 24/7 on any Ubuntu or Debian Linux server. A starter **Contabo 12 GB VPS ($9/month)** runs Celeste smoothly:
- [Starter 12 GB VPS ($9/month)](https://www.kqzyfj.com/click-101540368-17323474)
- [Multi-agent 24 GB VPS ($16.80/month)](https://www.dpbolvw.net/click-101540368-17165317)

---

## 🚀 Quick Setup

### One-command install (easiest)

```bash
curl -fsSL https://raw.githubusercontent.com/Tuik-AI/tuik-free-agents-catalog/main/install.sh | bash -s -- tuik-astrology-agent
```

Using **Claude Code**, **Cursor**, **Codex**, or **Hermes Agent**? See [INSTALL_WITH_AI.md](../../INSTALL_WITH_AI.md) for a one-paste prompt.

Make sure [Hermes Agent](https://hermes-agent.nousresearch.com/docs) is installed on your Linux server, then copy this profile into `~/.hermes/profiles/tuik-astrology-agent` and install the astrology chart packages into your Hermes Python environment:

```bash
pip install -r ~/.hermes/profiles/tuik-astrology-agent/plugins/astro-tools/requirements.txt
cd ~/.hermes/profiles/tuik-astrology-agent
cp config.example.yaml config.yaml
cp cron/jobs.example.json cron/jobs.json
cp .env.example .env
chmod 600 .env
chmod +x agent-hooks/guard-astrology.py scripts/cleanup_generated_images.sh
```

Open `.env` and add `OPENROUTER_API_KEY`, `TELEGRAM_BOT_TOKEN`, and `TELEGRAM_ALLOWED_USERS`. Then start Celeste:

```bash
hermes --profile tuik-astrology-agent gateway run
```

Open Telegram, tap `/start`, and chat in any language you like.

---

## 👋 Wrap-Up

Celeste was built at [tuik.ai](https://tuik.ai) to give astrology lovers one warm, accurate, private home on Telegram for all 12 signs, exact birth charts, yearly forecasts, and custom chart art without monthly app subscriptions.
