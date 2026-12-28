## Summary

- What does this pull request change, and why?

## Related Issue

- Closes # (if applicable)

## Checklist

- [ ] No secrets, personal IDs, `.env`, `config.yaml`, databases, or hardcoded host root paths are included.
- [ ] Ran `python3 scripts/sync_catalog.py --audit-only` and confirmed exit code `0`.
- [ ] Ran `bash -n install.sh` and confirmed syntax passes.
- [ ] Tested affected agent(s) with `--dry-run --non-interactive --home /tmp/tuik-pr-test` (and `--upgrade` if touching installer or templates).
- [ ] Updated `README.md`, `catalog.json`, or `CHANGELOG.md` where relevant using plain English (no em dashes, en dashes, or prose semicolons).
