# Security Policy

Security and privacy are core to the Tuik Free Agents Catalog. Every agent runs on hardware you control, with your own API keys, and zero telemetry or cloud custody by Tuik.

---

## Built-In Security Boundaries

Every agent in this catalog enforces these defaults out of the box:

1. **Isolated profiles:** The installer always writes to `~/.hermes/profiles/<agent-slug>` and never reads or modifies `~/.hermes/profiles/default` or unrelated profiles.
2. **Fail-closed pre-tool guard hooks:** Every agent ships with an executable `agent-hooks/guard-*.py` hook configured with `fail_closed: true`. Shell execution, arbitrary file access, code execution, browser automation, skill mutation, and private/SSRF network URLs are blocked by default.
3. **Outbound leak defense:** Every agent filters outbound replies to catch stray stack traces, private paths, and credential patterns before a message reaches Telegram or Slack.
4. **Strict credential permissions:** API keys and bot tokens live only in `~/.hermes/profiles/<agent-slug>/.env` with `0600` (owner read/write only) file permissions.
5. **Approval before external writes or spend:** Publishing posts, updating Notion pages, syncing CRM records, or running paid lead lookups stages a preview and requires explicit user confirmation first.
6. **Zero telemetry:** Neither `install.sh`, `installer/wizard.py`, nor the bundled agents send analytics, usage metrics, or error reports back to Tuik.

---

## Outbound Network Disclosure

During installation and runtime, connections go strictly to the services you choose to configure:

- **Installer (`install.sh` / `installer/wizard.py`):** GitHub (downloads this catalog when not running from a local clone), `hermes-agent.nousresearch.com` (only if you confirm installing Hermes Agent), and optional live zero-spend key checks against OpenRouter, treg.to, Zernio, Composio, Context.dev, Telegram, or Slack when you paste a key.
- **Inspect before running:** You can always review the installer locally first:
  ```bash
  curl -fsSL https://tuik.ai/install.sh -o install.sh && less install.sh
  ```

---

## Automated Repository Audit Gate

Every commit and pull request runs through CI (`scripts/sync_catalog.py --audit-only` + Gitleaks + `shellcheck`) verifying:
- Zero API keys, bot tokens, or private keys in tracked files or commit history.
- Zero personal user IDs or hardcoded machine root paths.
- Zero runtime databases (`.db`, `.sqlite`), live `.env` files, `config.yaml`, `sessions/`, `memories/`, or compiled `.so` binaries.

---

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.

Instead, report vulnerabilities privately via either channel:

1. **GitHub Private Vulnerability Reporting:** Open the **Security** tab on `Tuik-AI/tuik-free-agents-catalog` and click **Report a vulnerability**.
2. **Email:** Send details and reproduction steps to **marco@tuik.ai** with `[SECURITY]` in the subject line.

We acknowledge reports within 48 hours and work with reporters on a verified fix before public disclosure.
