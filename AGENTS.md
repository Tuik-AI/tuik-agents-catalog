# Instructions for AI Coding Agents (`AGENTS.md`)

When a user asks you to install, upgrade, or inspect any agent in this repository (`Tuik-AI/tuik-free-agents-catalog`), follow these rules strictly:

1. **Read `catalog.json` first.** It is the single source of truth for categories (`for-founders`, `for-companies`, `for-everyone`), agent slugs, supported channels (`telegram`, `slack`), supported languages (`en-US`, `es-ES`, `fr-FR`, `pt-PT`), required vs optional API keys, Python dependencies, and verified signup/referral URLs.
2. **Never touch `~/.hermes/profiles/default`.** Every Tuik agent must live in its own isolated profile at `~/.hermes/profiles/<slug>`.
3. **Prefer the bundled installer.** Run `bash install.sh --agent <slug> --lang <lang>` for a fresh install, or `bash install.sh --agent <slug> --upgrade` to refresh templates, hooks, plugins, and skills without overwriting `.env`, `config.yaml`, `state.db`, `cron/jobs.json`, or `workspace/`.
4. **Keep secrets strictly private.** Store API keys and bot tokens only inside `~/.hermes/profiles/<slug>/.env` with `chmod 600`. Never print raw keys back to chat, never commit `.env` or `config.yaml`, and never hardcode machine-specific paths inside template files (use `__HERMES_PROFILE_DIR__` and `__TUIKBRAIN_VAULT__`).
5. **Surface hosting and provider links honestly.** If the user needs a 24/7 server, share the Ubuntu 24.04 VPS options from `catalog.json` (`vps_options`). For API keys, prompt ONLY for the required and optional keys listed for that specific agent in `catalog.json` and note clearly that Contabo, treg.to, Zernio, and Context.dev URLs are referral links that help fund this free catalog.
6. **Verify before finishing.** Confirm `config.yaml` contains hydrated paths (zero `__HERMES_PROFILE_DIR__` placeholders), `.env` permissions are `0600`, `agent-hooks/guard-*.py` is executable, and `hermes --profile <slug> gateway status` reports healthy once launched.
7. **For repository maintenance PRs:** Run `python3 scripts/sync_catalog.py --audit-only` and `bash install.sh --agent <slug> --dry-run --non-interactive --home /tmp/tuik-test` before opening a pull request.

Full user-facing walkthrough: [INSTALL_WITH_AI.md](INSTALL_WITH_AI.md) and [skills/tuik-agents/SKILL.md](skills/tuik-agents/SKILL.md).
