# Claude Code Instructions (`CLAUDE.md`)

Read and follow [AGENTS.md](AGENTS.md) and [skills/tuik-agents/SKILL.md](skills/tuik-agents/SKILL.md) whenever installing, upgrading, or modifying agents in `Tuik-AI/tuik-free-agents-catalog`.

Key invariants:
- Read `catalog.json` before prompting the user for anything.
- Never read or modify `~/.hermes/profiles/default`. Always target `~/.hermes/profiles/<slug>`.
- Use `bash install.sh --agent <slug> --lang <en-US|es-ES|fr-FR|pt-PT>` for fresh installs and `bash install.sh --agent <slug> --upgrade` for safe in-place upgrades.
- Keep `.env` at `0600` permissions and never echo raw secrets or tokens into chat or git commits.
- When contributing changes to this repo, verify `python3 scripts/sync_catalog.py --audit-only` exits `0`.
