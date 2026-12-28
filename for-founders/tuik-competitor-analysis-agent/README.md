<h1 align="center">🎯 Competitor Analysis Agent</h1>

<p align="center">
  <strong>Track up to 3 of your own brands and break down any competitor straight from Telegram.</strong><br/>
  Pricing teardowns, real customer reviews, ad checks, social post breakdowns, and visual market maps in one private chat.
</p>

<p align="center">
  <a href="#-what-it-does">What It Does</a> •
  <a href="#-handy-telegram-commands">Commands</a> •
  <a href="#-safety--ownership">Safety</a> •
  <a href="#-what-you-need">What You Need</a> •
  <a href="#-quick-setup">Quick Setup</a>
</p>

---

Researching competitors usually turns into twenty open browser tabs, half-read review sites, and a messy spreadsheet nobody opens again.

We built the **Competitor Analysis Agent** at [tuik.ai](https://tuik.ai) so founders, marketers, and product teams can run deep competitor research directly in Telegram. Save up to 3 of your own brands, pick which one you are focusing on, and get clear breakdowns of who you are up against, what their customers complain about, how they sell, and where you can beat them.

---

## 🧭 Quick Navigation

| I want to... | Go here |
|---|---|
| See everything the agent can research | [What It Does](#-what-it-does) |
| Browse the one-tap Telegram commands | [Handy Telegram Commands](#-handy-telegram-commands) |
| Check privacy and safety guardrails | [Safety & Ownership](#-safety--ownership) |
| See the accounts and server needed | [What You Need](#-what-you-need) |
| Set it up on my own server | [Quick Setup](#-quick-setup) |

---

## ✨ What It Does

### 🏷️ Manage up to 3 of your own brands cleanly
- **Separate brand slots:** Save up to 3 of your own products or companies (for example, your main SaaS, a side project, and a client brand).
- **Zero mix-ups:** Every competitor list, review report, and chart stays strictly tied to your active brand. If you have not picked one yet, the agent asks you to tap the brand first.

### 🔎 Discover who you are really competing against
- **Direct and indirect rivals:** Finds lookalike companies, direct competitors, and bigger players in your space, complete with team size, funding, location, and who they sell to.
- **Saved workspace:** Keeps your tracked competitors organized so you can pull up or update any teardown without starting from scratch.

### 💰 Website, pricing, and messaging teardowns
For every competitor, the agent answers the five questions that actually help you win deals:
1. What customer frustrations do they promise to fix?
2. What bigger goal are their buyers chasing?
3. What concrete results do they claim to deliver?
4. What proof do they show, and where are the weak spots?
5. How do they price, package, and gate their plans?

It also checks the public tools running on their website (analytics, CRM, ad tracking, website platform) and pulls their visual brand style so you can see how they present themselves.

### 📣 Social posts, ads, and marketing channels
- **LinkedIn and X breakdowns:** Pulls recent posts from competitors and shows which opening hooks, stories, and calls to action get attention.
- **Channel check:** Reviews active paid ads (Meta, Google, LinkedIn), search keywords, and referral programs to see how they bring in customers.

### ⭐ Real customer reviews (what people love and hate)
Pulls real buyer praise, complaints, and reasons people switch across **G2, Google Maps, Trustpilot, ProductHunt, and Reddit**. You get the exact words unhappy customers use so you know what to build and what to say on your own landing page.

### 📊 Battlecards and visual 2x2 market maps
- Turns your research into a clear strengths, weaknesses, opportunities, and threats battlecard you can share with your team.
- Generates a crisp, ready-to-share **2x2 positioning chart image** right inside Telegram showing where you sit against every rival.

---

## 💬 Handy Telegram Commands

Use natural chat anytime, or tap a shortcut from the Telegram menu:

- `/brands`: View, add, or switch your active brand (up to 3 slots)
- `/competitors`: See or update the competitors tracked for your active brand
- `/teardown`: Run a website, pricing, messaging, and tools breakdown
- `/reviews`: Pull customer praise, complaints, and switching reasons
- `/marketing`: Inspect social posts, paid ads, and growth channels
- `/swot`: Generate a battlecard and visual 2x2 market positioning chart
- `/reminders`: Manage recurring competitor check-in reminders
- `/credits`: Check your AI credit status
- `/new`: Start a fresh chat
- `/help`: Show the quick command guide

You also get quick one-tap buttons after replies so you can jump straight to the next step without typing long prompts.

---

## 🛡️ Safety & Ownership

- **Your server, your keys, your research:** Runs on your own machine with zero monthly fee from Tuik.
- **Private access only:** Only your Telegram account can message the bot.
- **Locked-down boundaries:** The agent stays strictly inside its competitor research tools and cannot access your files or the rest of your server.
- **Real data only:** Reports pull from live websites, reviews, and public listings instead of making up stats.

---

## 🌍 Languages

Works in **English (`en-US`)**, **Spanish (`es-ES`)**, **French (`fr-FR`)**, and **European Portuguese (`pt-PT`)**. Set your preferred default with `TUIK_AGENT_LANG` in `.env` (defaults to `en-US`), or write and send voice notes in any of these 4 languages and the agent replies in that language.

---

## 🔑 What You Need

### Accounts (takes 3 minutes)
1. **[OpenRouter](https://openrouter.ai/settings/keys) (Required):** One key that powers chat, research summaries, and voice notes.
2. **[treg.to](https://go.treg.to/marco) (Required for full research):** Pulls LinkedIn and X posts, company details, ads, search data, and Trustpilot/ProductHunt reviews.
3. **[Context.dev](https://link.context.dev/marco-rodrigues) (Required for full research):** Pulls G2, Google Maps, and Reddit reviews, brand styles, and lookalike company search.
4. **A Telegram bot:** Free from `@BotFather` in Telegram (or created automatically through our guided setup).

### Server
Runs 24/7 on any Ubuntu or Debian Linux server. A starter **Contabo 12 GB VPS ($9/month)** is more than enough:
- [Starter 12 GB VPS ($9/month)](https://www.kqzyfj.com/click-101540368-17323474)
- [Multi-agent 24 GB VPS ($16.80/month)](https://www.dpbolvw.net/click-101540368-17165317)

---

## 🚀 Quick Setup

### One-command install (easiest)

```bash
curl -fsSL https://raw.githubusercontent.com/Tuik-AI/tuik-free-agents-catalog/main/install.sh | bash -s -- tuik-competitor-analysis-agent
```

Using **Claude Code**, **Cursor**, **Codex**, or **Hermes Agent**? See [INSTALL_WITH_AI.md](../../INSTALL_WITH_AI.md) for a one-paste prompt.

### Option A: Guided free setup on tuik.ai (easiest)
Follow the free guided setup on the [Competitor Analysis Agent page](https://tuik.ai/agents/competitor-analysis-agent).

### Option B: Self-install with Hermes Agent
Make sure [Hermes Agent](https://hermes-agent.nousresearch.com/docs) is installed on your Linux server, then run:

```bash
git clone https://github.com/Tuik-AI/tuik-free-agents-catalog.git
cd tuik-free-agents-catalog
bash install.sh --agent tuik-competitor-analysis-agent
```

Open `~/.hermes/profiles/tuik-competitor-analysis-agent/.env` (`chmod 600`) and add:
- `OPENROUTER_API_KEY`
- `TREG_TOKEN`
- `CONTEXT_DEV_API_KEY`
- `TELEGRAM_BOT_TOKEN` and `TELEGRAM_ALLOWED_USERS`

Start the bot:

```bash
hermes --profile tuik-competitor-analysis-agent gateway run
```

Open your bot in Telegram, tap `/start`, save your first brand, and ask it to inspect your top competitor.

---

## 👋 Wrap-Up

We built the Competitor Analysis Agent at [tuik.ai](https://tuik.ai) so founders and operators can turn hours of scattered competitor digging into a five-minute Telegram chat they actually own.
