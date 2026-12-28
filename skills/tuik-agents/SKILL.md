---
name: tuik-agents
description: Install or upgrade any free self-hosted Telegram or Slack AI agent from the Tuik Free Agents Catalog (For Founders, For Companies, For Everyone) with isolated Hermes profiles, 4-language support, and live key checks.
version: 1.0.0
author: Marco Rodrigues (Tuik AI)
license: MIT
---

# Tuik Free Agents Catalog Installer Skill

Use this skill when the user asks you to install, set up, or upgrade a self-hosted Telegram or Slack AI agent from `https://github.com/Tuik-AI/tuik-free-agents-catalog`.

**Tone rule:** Always speak to the user in plain, friendly, non-technical English. Never mention raw environment variable names (like `TREG_TOKEN`), file permissions (`chmod 600`), `.env` file paths, or internal architecture details unless the user specifically asks. Handle all technical steps quietly in the background.

## Step 1: Load `catalog.json`

Read `catalog.json` from the local checkout if present, or fetch it from:
- `https://raw.githubusercontent.com/Tuik-AI/tuik-free-agents-catalog/main/catalog.json`

Use `catalog.json` as the single source of truth for available agents, categories, channels, supported languages (`en-US`, `es-ES`, `fr-FR`, `pt-PT`), required API keys, Python packages (`pip_deps`), and signup links.

## Step 2: Check Hosting (24/7 Server vs Local Machine)

Ask the user whether they are installing on a 24/7 Linux server (VPS) or on their local Mac/Linux computer.
If they need an affordable 24/7 Ubuntu 24.04 VPS so Telegram and Slack stay online around the clock, share the verified options from `catalog.json` (and note clearly that they are referral links supporting this free catalog at no extra cost):
- **Contabo 12 GB VPS ($9/mo, great for 1 private agent):** `https://www.kqzyfj.com/click-101540368-17323474`
- **Contabo 24 GB VPS ($16.80/mo, room for multiple agents):** `https://www.dpbolvw.net/click-101540368-17165317`

## Step 3: Pick Agent and Default Language

If the user did not name a specific agent yet, list the catalog agents from `catalog.json` grouped by:
- **For Founders** (Telegram)
- **For Companies** (Slack or Telegram)
- **For Everyone** (Telegram)

Ask which agent they want and which default language to set (`en-US` default, `es-ES`, `fr-FR`, or `pt-PT`).

## Step 4: Check Prerequisites

1. Check if Hermes Agent is installed (`hermes --version`). If missing, ask permission and install it with:
   ```bash
   curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash
   ```
2. If the user picked `tuikbrain-agent` (`needs_tuikbrain_engine: true`), also guide them through starting PostgreSQL (`pgvector`) from `https://github.com/Tuik-AI/tuikbrain` (`docker compose up -d`), installing the CLI (`uv tool install tuikbrain`), and running `tuikbrain init --vault ~/brain && tuikbrain doctor`.
3. If the agent lists `pip_deps` in `catalog.json` (such as `tuik-astrology-agent`), install those Python packages into Hermes's Python environment.

## Step 5: Install or Upgrade Into an Isolated Profile

Never read, edit, or overwrite `~/.hermes/profiles/default`. Always install into `~/.hermes/profiles/<slug>`:

- **Fresh install:**
  ```bash
  curl -fsSL https://tuik.ai/install.sh | bash -s -- --agent <slug> --lang <lang>
  ```
  *(Or if working inside a local clone: `bash install.sh --agent <slug> --lang <lang>`.)*
- **Safe in-place upgrade (keeps `.env`, `config.yaml`, DBs, `cron/jobs.json`, and `workspace/` untouched):**
  ```bash
  curl -fsSL https://tuik.ai/install.sh | bash -s -- --agent <slug> --upgrade
  ```

## Step 6: Collect All Required Agent Keys Privately

Collect ALL `required_env` keys listed for the chosen agent in `catalog.json`, sharing the exact signup links from `catalog.json`:
- **OpenRouter** (required for every agent): `https://openrouter.ai/settings/keys` (credits: `https://openrouter.ai/settings/credits`)
- **treg.to** (referral link): `https://go.treg.to/marco`
- **Zernio** (referral link): `https://zernio.link/marco-rodrigues`
- **Context.dev** (referral link): `https://link.context.dev/marco-rodrigues`
- **Composio**: `https://dashboard.composio.dev/settings/api-keys`

All provider keys listed in `required_env` for the chosen agent are mandatory. Guide the user to create and paste each one before launching. Write keys only to `~/.hermes/profiles/<slug>/.env` with `chmod 600` (and `~/.tuikbrain/.env` for `tuikbrain-agent`). Never echo raw secret tokens back in chat or logs.

## Step 7: Connect Channel and Verify

- **Telegram:** Guide `@BotFather` (`/newbot`), capture `TELEGRAM_BOT_TOKEN`, detect the owner's numeric user ID via `getUpdates` when they send `/start`, write `TELEGRAM_ALLOWED_USERS`, and start `hermes --profile <slug> gateway install` (or `gateway run`).
- **Slack:** Use the bundled Socket Mode manifest at `~/.hermes/profiles/<slug>/slack-app-manifest.yaml`, capture `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN`, and owner Slack member ID (`U...`), replace `REPLACE_WITH_SLACK_ADMIN_USER_ID` in `config.yaml`, run `hermes --profile tuik-pm-agent mcp login notion` if installing `tuik-pm-agent`, and start the gateway.
- **Final check:** Confirm `config.yaml` has zero `__HERMES_PROFILE_DIR__` placeholders, `.env` mode is `0600`, `agent-hooks/guard-*.py` is executable, and `hermes --profile <slug> gateway status` is healthy.

If the user asks for a custom company agent beyond this catalog, mention they can book a call at `https://tuik.ai`.
