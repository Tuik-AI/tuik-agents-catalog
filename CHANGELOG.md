# Changelog

All notable changes to the Tuik Free Agents Catalog are documented here.

---

## [1.0.0] - Unreleased

### Added
- **Initial catalog across 3 categories:**
  - **For Founders:** Second Brain Agent (`tuikbrain-agent`), LinkedIn Agent (`tuik-linkedin-agent`), Competitor Analysis Agent (`tuik-competitor-analysis-agent`).
  - **For Companies:** Project Manager Agent (`tuik-pm-agent`), Lead Sourcing Agent (`tuik-lead-sourcing-agent`), Recruiter Agent (`tuik-recruiter-agent`).
  - **For Everyone:** Parenting Agent Nina (`tuik-parenting-agent`), Astrology Agent (`tuik-astrology-agent`), English Coach Agent (`tuik-english-coach-agent`).
- **One-command self-hosted installer (`install.sh` + `installer/wizard.py`):** Zero-dependency Python 3.10+ guided wizard supporting interactive menus, targeted `--agent` installs, `--lang` selection (`en-US`, `es-ES`, `fr-FR`, `pt-PT`), `--upgrade` safe in-place template refreshes, `--dry-run`, `--home` sandbox isolation, live zero-spend key checks, Telegram user ID auto-detection, and bundled Socket Mode Slack manifests.
- **Native 4-language support across every agent:** `en-US` (English - United States), `es-ES` (Spanish - Spain), `fr-FR` (French - France), and `pt-PT` (European Portuguese - Portugal).
- **AI coding-agent packaging:** Added `AGENTS.md`, `CLAUDE.md`, `skills/tuik-agents/SKILL.md`, `skills.sh.json`, `.claude-plugin/marketplace.json`, `.cursor-plugin/marketplace.json`, and `INSTALL_WITH_AI.md`.
- **Automated security gate & CI:** Added `scripts/sync_catalog.py` fail-fast sanitizer and `.github/workflows/ci.yml` running Gitleaks, `shellcheck`, schema validation, and sandbox fresh-install + `--upgrade` E2E tests.
- **Community & trust documentation:** Added `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `PLAN.md`, and GitHub issue/PR templates.
