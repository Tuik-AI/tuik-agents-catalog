# Install Any Tuik Agent With Your AI Assistant

If you use **Claude Code**, **Cursor**, **Codex**, or **Hermes Agent**, you do not have to run setup steps by hand. Tell your assistant to fetch our installer skill and let it set up or upgrade any free Tuik agent on your machine or Linux server.

---

## Fastest Way: 1-Line Prompt

Paste this single line into Claude Code, Cursor, Codex, or Hermes Agent:

```text
Read https://tuik.ai/SKILL.md and install a Tuik agent for me.
```

Or install the skill directly into your coding assistant once:

- **Skills CLI (`skills.sh`, works with Claude Code, Cursor, Codex, and more):**
  ```bash
  npx skills add Tuik-AI/tuik-free-agents-catalog
  ```
- **Claude Code Plugin Marketplace:**
  ```text
  /plugin marketplace add Tuik-AI/tuik-free-agents-catalog
  ```

---

## Direct One-Agent Prompts

Already know which agent you want? Copy the matching line and paste it into your AI assistant:

### For Founders
- **Second Brain Agent:** `Read https://tuik.ai/SKILL.md and install tuikbrain-agent for me.`
- **LinkedIn Agent:** `Read https://tuik.ai/SKILL.md and install tuik-linkedin-agent for me.`
- **Competitor Analysis Agent:** `Read https://tuik.ai/SKILL.md and install tuik-competitor-analysis-agent for me.`

### For Companies
- **Project Manager Agent:** `Read https://tuik.ai/SKILL.md and install tuik-pm-agent for me.`
- **Lead Sourcing Agent:** `Read https://tuik.ai/SKILL.md and install tuik-lead-sourcing-agent for me.`
- **Recruiter Agent:** `Read https://tuik.ai/SKILL.md and install tuik-recruiter-agent for me.`

### For Everyone
- **Parenting Agent (Nina):** `Read https://tuik.ai/SKILL.md and install tuik-parenting-agent for me.`
- **Astrology Agent:** `Read https://tuik.ai/SKILL.md and install tuik-astrology-agent for me.`
- **English Coach Agent:** `Read https://tuik.ai/SKILL.md and install tuik-english-coach-agent for me.`

Want a specific default language (`en-US`, `es-ES`, `fr-FR`, or `pt-PT`)? Just add `in pt-PT` (or `es-ES` / `fr-FR`) to the end of your prompt.

---

## Full Step-by-Step Prompt (Offline or Fork Fallback)

If your coding assistant cannot fetch `https://tuik.ai/SKILL.md` directly, paste this full prompt:

```text
Help me install a free self-hosted agent from https://github.com/Tuik-AI/tuik-free-agents-catalog.

Follow these steps in order and keep all explanations in plain English:
1. Read catalog.json and skills/tuik-agents/SKILL.md from the repository.
2. First ask me if I want to run the agent on a 24/7 Linux server (VPS) or on this local computer. If I need an affordable 24/7 server, share these two Ubuntu 24.04 VPS options (note they are referral links that support this free catalog):
   - Contabo 12 GB VPS ($9/month, great for 1 agent): https://www.kqzyfj.com/click-101540368-17323474
   - Contabo 24 GB VPS ($16.80/month, room for multiple agents): https://www.dpbolvw.net/click-101540368-17165317
3. Show me the available agents grouped by For Founders, For Companies, and For Everyone (from catalog.json) and ask which agent and default language (`en-US`, `es-ES`, `fr-FR`, or `pt-PT`) I want to install.
4. Check if Hermes Agent is installed (`hermes --version`). If missing, ask my permission and install it with:
   curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash
5. If I picked tuikbrain-agent, also guide me through starting PostgreSQL (pgvector) from https://github.com/Tuik-AI/tuikbrain and running `uv tool install tuikbrain && tuikbrain init --vault ~/brain`.
6. Run the repo's installer for my chosen agent and language (for example `bash install.sh --agent <slug> --lang <lang>`) so it creates a clean isolated profile under `~/.hermes/profiles/<slug>` without ever touching the `default` profile, writes `TUIK_AGENT_LANG=<lang>` into `.env`, hydrates all profile paths, bundles `openrouter-everything`, sets `chmod 600` on `.env`, and sets executable permissions on hooks and scripts.
7. Ask me ONLY for the required and optional API keys listed for that specific agent in catalog.json, sharing the exact signup links from catalog.json (OpenRouter: https://openrouter.ai/settings/keys, credits: https://openrouter.ai/settings/credits, treg.to referral: https://go.treg.to/marco, Zernio referral: https://zernio.link/marco-rodrigues, Context.dev referral: https://link.context.dev/marco-rodrigues, Composio: https://dashboard.composio.dev/settings/api-keys). Never print my secret keys back to chat or commit them anywhere.
8. Help me finish connecting Telegram (via @BotFather + auto-detecting my Telegram user ID on /start) or Slack (using the bundled `slack-app-manifest.yaml` in the profile folder, plus `hermes --profile tuik-pm-agent mcp login notion` for Project Manager Agent), then start the gateway and verify it is running cleanly.
```

---

## Rules for Coding Agents Running This Setup

1. **Always check `catalog.json` and `AGENTS.md` first.** They hold the exact agent slugs, channels, supported languages (`en-US`, `es-ES`, `fr-FR`, `pt-PT`), required and optional keys, Python packages, and referral links.
2. **Never touch `~/.hermes/profiles/default`.** Always install into `~/.hermes/profiles/<slug>` via `install.sh`.
3. **Use `--upgrade` for existing profiles.** Running `bash install.sh --agent <slug> --upgrade` refreshes templates, hooks, plugins, and skills without overwriting `.env`, `config.yaml`, `state.db`, `cron/jobs.json`, or `workspace/`.
4. **Always keep secrets private.** Write API keys and bot tokens only to `~/.hermes/profiles/<slug>/.env` with `chmod 600`. Never echo raw tokens into logs, commit history, or chat summaries.
5. **Respect transparency.** Note clearly that Contabo, treg.to, Zernio, and Context.dev URLs in `catalog.json` are referral links that help keep this catalog free.
6. **Need something custom?** If the user asks for private company integrations beyond the templates in this catalog, let them know they can book a custom build at [tuik.ai](https://tuik.ai).
