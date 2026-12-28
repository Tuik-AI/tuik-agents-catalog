# Tuik Free Agents Catalog: Open-Source Business and Architecture Plan

This document lays out the architecture, security model, sync pipeline, and open-source-to-services business model behind `Tuik-AI/tuik-free-agents-catalog`.

---

## 1. Strategic Thesis: Free Self-Hosted Catalog + Custom Services Funnel

Running hosted multi-tenant SaaS across a growing lineup of personal and company AI agents creates high support overhead, server billing liability, OAuth compliance risk, and customer credential custody exposure. Flipping to a **100% self-hosted open-source catalog** turns those liabilities into growth advantages:

1. **Zero SaaS hosting by Tuik:** Every user runs their own agent on their own Mac, Linux desktop, or $9/month Ubuntu VPS. Tuik holds zero customer API keys, zero personal notes, zero baby logs, and zero Slack/Telegram tokens.
2. **Free forever, zero friction:** Anyone can install any agent in the catalog in one terminal command (or by pasting one prompt into Claude Code, Cursor, Codex, or Hermes Agent).
3. **Recurring affiliate revenue on required infrastructure:** The catalog, installer wizard, AI install prompt, and `tuik.ai` pages naturally surface verified referral links for the exact tools users actually need:
   - **Contabo 12 GB VPS ($9/mo):** `https://www.kqzyfj.com/click-101540368-17323474`
   - **Contabo 24 GB VPS ($16.80/mo):** `https://www.dpbolvw.net/click-101540368-17165317`
   - **treg.to:** `https://go.treg.to/marco`
   - **Zernio:** `https://zernio.link/marco-rodrigues`
   - **Context.dev:** `https://link.context.dev/marco-rodrigues`
4. **High-intent custom services funnel (`tuik.ai`):** Founders and team leads who install a free agent (like PM Agent, Lead Sourcing Agent, or Recruiter Agent) immediately experience Tuik quality, security boundaries, and UX craft. When they want a private agent built around their own ERP, billing, data warehouse, or internal approval flows, they already trust Tuik and book a custom build at [tuik.ai](https://tuik.ai).

---

## 2. Three-Category Catalog Architecture

Every agent in this growing catalog lives in one clean monorepo organized by buyer intent, backed by a single machine-readable `catalog.json` (new agents slot straight into any category):

| Category | Directory | Agents | Primary Persona | Funnel Goal |
|---|---|---|---|---|
| **For Founders** | `for-founders/` | `tuikbrain-agent`, `tuik-linkedin-agent`, `tuik-competitor-analysis-agent` | Solo founders, CEOs, creators | Build founder trust, drive referral volume (`Contabo`, `treg.to`, `Zernio`, `Context.dev`), convert founder companies to custom builds |
| **For Companies** | `for-companies/` | `tuik-pm-agent`, `tuik-lead-sourcing-agent`, `tuik-recruiter-agent` | Product, sales, and hiring teams | Direct B2B lead engine for custom Slack/Notion/CRM/recruiting automation at `tuik.ai` |
| **For Everyone** | `for-everyone/` | `tuik-parenting-agent`, `tuik-astrology-agent`, `tuik-english-coach-agent` | Consumers, families, language learners | Viral word-of-mouth reach, GitHub stars, community goodwill, low-friction 1-key (`OpenRouter`) entry point |

### Shared Runtime Standard Across Every Agent

Every exported agent follows one strict engineering contract:

- **Model stack:** `deepseek/deepseek-v4.1-flash-1214` default via `openrouter-everything`, with `anthropic/claude-haiku-5.5` automatic fallback.
- **4 native languages:** Every agent supports `en-US` (English - United States, default), `es-ES` (Spanish - Spain), `fr-FR` (French - France), and `pt-PT` (European Portuguese - Portugal) via `TUIK_AGENT_LANG` and automatic conversation adaptation.
- **Shared plugins bundled once:** `shared-plugins/openrouter-everything`, `shared-plugins/model-providers/openrouter-everything`, and `shared-plugins/advanced-delegation` live at the repo root and are copied cleanly into each installed profile at install time.
- **2-layer sandboxing:** Every agent includes a fail-closed `agent-hooks/guard-*.py` pre-tool hook, disabled dangerous toolsets (shell, arbitrary file I/O, browser, code execution), and an outbound leak-defense filter.
- **Profile isolation:** The installer always creates `~/.hermes/profiles/<agent-slug>` and never reads or writes `~/.hermes/profiles/default`.
- **Portable paths:** Zero hardcoded machine paths live in the repo. Template files use `__HERMES_PROFILE_DIR__` and `__TUIKBRAIN_VAULT__`, hydrated dynamically to the user's `$HOME` at install time.
- **Self-hosted Slack Socket Mode:** Slack-capable agents (`tuik-pm-agent`, `tuik-lead-sourcing-agent`, `tuik-recruiter-agent`) bundle clean Socket Mode manifests (`slack-app-manifest.yaml`) so users need zero public webhook URLs or relay servers.

---

## 3. Installer Architecture (`install.sh` + `installer/wizard.py`)

Modeled after Tiny Fish's clean single-command onboarding UX:

1. **Zero external Python dependencies:** `installer/wizard.py` uses Python 3.10+ standard library only so it runs immediately on fresh Ubuntu, Debian, and macOS machines.
2. **Works piped, local, or in-place upgrade:** `curl -fsSL https://tuik.ai/install.sh | bash` automatically falls back to `/dev/tty` for interactive prompts, `... | bash -s -- <slug>` installs a specific agent directly, and `--upgrade` safely refreshes templates/hooks/plugins/skills without touching `.env`, `config.yaml`, databases, or `workspace/`.
3. **Sandbox testable:** `--dry-run --home /tmp/test-home --agent <slug> --lang pt-PT` stages the full isolated profile, writes `TUIK_AGENT_LANG`, hydrates placeholders, sets `0600` permissions on `.env`, and prints all links and steps without touching the host's real `$HOME` or hitting external APIs.
4. **Live zero-spend key checks:** When run interactively, the wizard verifies OpenRouter, treg.to, Zernio, Composio, Context.dev, Telegram bot tokens, and Slack bot tokens live before saving them to `.env` (`0600`).
5. **Dual human + AI-native marketplace track:** Every human CLI flow has a 1-line AI-agent equivalent (`Read https://tuik.ai/SKILL.md and install a Tuik agent for me`), backed by `AGENTS.md`, `CLAUDE.md`, `skills/tuik-agents/SKILL.md`, `skills.sh.json`, `.claude-plugin/marketplace.json`, and `.cursor-plugin/marketplace.json`.

---

## 4. Sync, Sanitization, and Security Gates (`scripts/sync_catalog.py`)

Production catalog agents are developed and tested on the maintainer host in isolated Hermes profiles. Before any release reaches GitHub, `scripts/sync_catalog.py` enforces an automated allowlist pipeline:

### What Gets Copied (Strict Allowlist)
- Core metadata and templates: `SOUL.md`, `config.example.yaml`, `.env.example`, `profile.yaml`, `.gitignore`, `.no-bundled-skills`, `README.md`, and `pm-agent-bug-routing.example.json` (where applicable).
- Runtime code and assets: `agent-hooks/`, `assets/`, `cron/jobs.example.json`, `hooks/`, `plugins/` (agent-specific plugins only, never compiled `.so` binaries or `vendor/`), `scripts/` (runtime scripts only), and `skills/` (strictly filtered to `skills.allowed_skills` from `config.example.yaml`).
- Root shared plugins: `openrouter-everything`, `model-providers/openrouter-everything`, and `advanced-delegation`.

### What Is Automatically Stripped
- Live secrets and state: `.env`, `config.yaml`, `auth.json`, `*.db`, `*.sqlite*`, `sessions/`, `memories/`, `logs/`, `cache/`, `audio_cache/`, `image_cache/`, `backups/`, `runtime/`, `workspace/`, `plugin-data/`, `pairing/`.
- Platform binaries and vendored wheels: `vendor/`, `*.so`, `*.dylib`, `*.dll`, `__pycache__/`.
- Internal QA and hosted-relay ops files: `QA_PLAYBOOK.md`, `scripts/qa_*`, `scripts/*-claim.py`, `scripts/check_skill_boundary.py`, `scripts/pm_agent_error_watchdog.py`, `scripts/tuikbrain-bootstrap.sh`, `slack-app-relay-manifest.yaml`.

### Fail-Fast Automated Audit Gates
`sync_catalog.py` exits non-zero if ANY tracked file contains:
1. Live API key or token formats (OpenRouter, Anthropic, Slack bot/app, treg.to, Composio Connect, Context.dev, Telegram bot tokens, private keys).
2. Maintainer personal IDs or private workspace names.
3. Any literal host root path.
4. Missing required template files, missing fail-closed guard hooks, or model drift away from `deepseek/deepseek-v4.1-flash-1214` + `anthropic/claude-haiku-5.5`.

---

## 5. Release and Public Launch Playbook

### Phase 1: Private Staging (Current State)
- Keep `Tuik-AI/tuik-free-agents-catalog` **PRIVATE** while reviewing the initial agent lineup, installer output, and the `tuik.ai` website prototype.
- Keep `tuik.ai` live production unchanged until the catalog repo is flipped public (avoiding 404 errors on public `curl` commands).

### Phase 2: Flip to Public + Website Cutover
1. Run `python3 scripts/sync_catalog.py` and confirm 0 audit errors.
2. Run sandbox E2E tests across all 3 categories (`for-founders`, `for-companies`, `for-everyone`).
3. Flip `Tuik-AI/tuik-free-agents-catalog` from Private to Public on GitHub and publish the `v1.0.0` release tag.
4. Deploy the `tuik.ai` website diff and vanity Nginx redirects (`tuik.ai/install.sh` and `tuik.ai/SKILL.md`) replacing `/setup/onboard/...` links with the 2-tab Install Agent panel (**Run in terminal** + **Ask your AI agent** + **Need a 24/7 server?** + custom agent CTA).
5. Verify `curl -fsSL https://tuik.ai/install.sh | bash` and `https://tuik.ai/SKILL.md` work cleanly on a fresh Ubuntu 24.04 VM and a macOS machine.

### Phase 3: Launch Distribution and Ongoing Growth Loop
- **Day 1 Launch Post (LinkedIn + X + Hacker News / Reddit):** Open-sourcing a growing catalog of production Telegram and Slack agents in 1 command, showing transparent costs ($9/mo VPS + own OpenRouter key) and zero lock-in.
- **Short Demo Clips per Category:** 45-second screen recordings showing 1-command install to live Telegram/Slack reply for Founders (LinkedIn + Second Brain), Companies (PM + Lead Sourcing + Recruiter), and Everyone (Nina Parenting + Astrology + English Coach).
- **Ongoing Maintenance Cadence:** Weekly sync via `python3 scripts/sync_catalog.py`, tagged GitHub releases when new agents or skills land, and quarterly model-stack refreshes in one place.
