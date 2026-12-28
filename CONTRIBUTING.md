# Contributing to Tuik Free Agents Catalog

Thank you for helping improve this self-hosted agent catalog! Contributions are welcome for bug fixes, clearer documentation, new language translations, installer improvements, and new agent templates.

---

## What Makes a Great Contribution

- **Bug fixes and UX polish:** Cleaner Telegram or Slack interactions, clearer error messages, or tighter guardrails.
- **Language improvements:** Better native phrasing for `en-US`, `es-ES`, `fr-FR`, and authentic European Portuguese (`pt-PT`), or proposals for additional locales.
- **Installer and docs improvements:** Better OS compatibility, clearer troubleshooting notes, or cleaner AI-agent skill instructions.
- **New self-hosted agent templates:** Open an **Agent Request** issue first so we can align on scope, guardrails, and category (`for-founders`, `for-companies`, or `for-everyone`).

---

## Standards Every Agent Must Meet

1. **Model stack:** Default `deepseek/deepseek-v4.1-flash-1214` with `anthropic/claude-haiku-5.5` fallback via `openrouter-everything`.
2. **Fail-closed security:** Include an executable `agent-hooks/guard-*.py`, disable dangerous toolsets (`terminal`, `file`, `browser`, `code_execution`, `skill_manage`), and keep `security.allow_private_urls: false`.
3. **Portable paths:** Never hardcode personal user paths or server root paths. Use `__HERMES_PROFILE_DIR__` and `__TUIKBRAIN_VAULT__` in templates so the installer hydrates them for every user.
4. **Zero secrets or runtime files:** Never commit `.env`, `config.yaml`, `*.db`, `*.sqlite`, `sessions/`, `memories/`, `logs/`, `vendor/`, or compiled `.so` binaries.
5. **Plain-English copy:** Write user-facing docs and prompts in clear, everyday language with zero technical jargon, zero AI filler, and no em dashes, en dashes, or semicolons in prose.

---

## Local Verification Before Opening a PR

Run these checks from the repository root before submitting your pull request:

```bash
# 1. Shell syntax check
bash -n install.sh

# 2. Security, secret, path, and completeness audit
python3 scripts/sync_catalog.py --audit-only

# 3. Sandbox install and safe --upgrade test (never touches your real ~/.hermes)
bash install.sh --agent tuik-linkedin-agent --lang pt-PT --dry-run --non-interactive --home /tmp/tuik-pr-test
bash install.sh --agent tuik-linkedin-agent --upgrade --dry-run --non-interactive --home /tmp/tuik-pr-test
rm -rf /tmp/tuik-pr-test
```

---

## Pull Request Process

1. Fork the repository and create a focused branch (`fix/...`, `feat/...`, or `docs/...`).
2. Keep changes scoped to one fix or feature per PR.
3. Fill out the PR checklist completely and confirm CI passes.
4. Maintainers review and merge cleanly to `main`.
