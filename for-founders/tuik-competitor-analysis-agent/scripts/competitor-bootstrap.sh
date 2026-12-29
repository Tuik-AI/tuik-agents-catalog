#!/usr/bin/env bash
set -euo pipefail

# Install or initialize competitor-analysis-agent Hermes profile from this repo.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEMPLATE_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
PROFILE_NAME="${1:-tuik-competitor-analysis-agent}"
TARGET_DIR="${HOME}/.hermes/profiles/${PROFILE_NAME}"

echo "Installing ${PROFILE_NAME} into ${TARGET_DIR}..."
mkdir -p "${HOME}/.hermes/profiles" "${TARGET_DIR}/workspace/charts" "${TARGET_DIR}/cron"

if [[ -d "${TARGET_DIR}" && -f "${TARGET_DIR}/config.yaml" ]]; then
  echo "Target ${TARGET_DIR} already exists; updating shell files while preserving .env, config.yaml, cron/jobs.json, and workspace/..."
fi

# Preserve existing allow_admin_from block if updating an already-claimed profile (pure stdlib)
EXISTING_ADMIN_IDS="[]"
if [[ -f "${TARGET_DIR}/config.yaml" ]]; then
  EXISTING_ADMIN_IDS="$(python3 - "${TARGET_DIR}/config.yaml" <<'PY'
import json, re, sys
try:
    txt = open(sys.argv[1], encoding="utf-8").read()
    m = re.search(r"allow_admin_from:\s*(?:\[(.*?)\]|((?:\n\s+-\s+[^\n]+)+))", txt)
    ids = []
    if m:
        if m.group(1) is not None:
            ids = [x.strip().strip('"\'') for x in m.group(1).split(",") if x.strip()]
        elif m.group(2):
            ids = re.findall(r"-\s+['\"]?([^'\"\s#]+)['\"]?", m.group(2))
    print(json.dumps([x for x in ids if x]))
except Exception:
    print("[]")
PY
)"
fi

TEMPLATE_REAL="$(realpath "${TEMPLATE_DIR}")"
TARGET_REAL="$(realpath "${TARGET_DIR}")"

if [[ "${TEMPLATE_REAL}" != "${TARGET_REAL}" ]]; then
  for item in .no-bundled-skills .env.example profile.yaml SOUL.md config.example.yaml README.md; do
    if [[ -f "${TEMPLATE_DIR}/${item}" ]]; then
      cp -f "${TEMPLATE_DIR}/${item}" "${TARGET_DIR}/${item}"
    fi
  done

  for dir in agent-hooks assets hooks plugins scripts skills; do
    if [[ -d "${TEMPLATE_DIR}/${dir}" ]]; then
      mkdir -p "${TARGET_DIR}/${dir}"
      rsync -a --exclude '__pycache__' --exclude '*.pyc' --exclude 'tests' "${TEMPLATE_DIR}/${dir}/" "${TARGET_DIR}/${dir}/" 2>/dev/null || \
        cp -a "${TEMPLATE_DIR}/${dir}/." "${TARGET_DIR}/${dir}/"
    fi
  done
  if [[ -f "${TEMPLATE_DIR}/cron/jobs.example.json" ]]; then
    cp -f "${TEMPLATE_DIR}/cron/jobs.example.json" "${TARGET_DIR}/cron/jobs.example.json"
  fi
fi

if [[ ! -f "${TARGET_DIR}/config.yaml" && -f "${TEMPLATE_DIR}/config.example.yaml" ]]; then
  cp -f "${TEMPLATE_DIR}/config.example.yaml" "${TARGET_DIR}/config.yaml"
fi

if [[ ! -f "${TARGET_DIR}/cron/jobs.json" ]]; then
  if [[ -f "${TARGET_DIR}/cron/jobs.example.json" ]]; then
    cp -f "${TARGET_DIR}/cron/jobs.example.json" "${TARGET_DIR}/cron/jobs.json"
  else
    echo '{"jobs": []}' > "${TARGET_DIR}/cron/jobs.json"
  fi
fi

chmod +x "${TARGET_DIR}/agent-hooks/guard-competitor.py" "${TARGET_DIR}/scripts/competitor-bootstrap.sh"

# Resolve absolute pre_tool_call hook path, restore allow_admin_from, and register allowlist entry
HOOK_PATH="${TARGET_DIR}/agent-hooks/guard-competitor.py"
python3 - "${TARGET_DIR}" "${HOOK_PATH}" "${EXISTING_ADMIN_IDS:-[]}" <<'PY'
import json, re, sys
from datetime import datetime, timezone
from pathlib import Path

target = Path(sys.argv[1]).resolve()
hook_path = Path(sys.argv[2]).resolve()
admin_ids = json.loads(sys.argv[3]) if len(sys.argv) > 3 else []

cfg_file = target / "config.yaml"
if cfg_file.exists():
    txt = cfg_file.read_text(encoding="utf-8")
    txt = txt.replace("__HERMES_PROFILE_DIR__/agent-hooks/guard-competitor.py", str(hook_path))
    txt = txt.replace("__HERMES_PROFILE_DIR__", str(target))
    if admin_ids:
        formatted = "\n".join(f'        - "{uid}"' for uid in admin_ids)
        txt = re.sub(r"(^\s*allow_admin_from:\s*)\[\]", f"\\1\n{formatted}", txt, count=1, flags=re.MULTILINE)
    cfg_file.write_text(txt, encoding="utf-8")

mtime = datetime.fromtimestamp(hook_path.stat().st_mtime, tz=timezone.utc).isoformat().replace("+00:00", "Z")
now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
allow = {
    "approvals": [
        {
            "approved_at": now,
            "command": str(hook_path),
            "event": "pre_tool_call",
            "script_mtime_at_approval": mtime,
        }
    ]
}
(target / "shell-hooks-allowlist.json").write_text(json.dumps(allow, indent=2) + "\n", encoding="utf-8")
PY

if [[ ! -f "${TARGET_DIR}/.env" && -f "${TARGET_DIR}/.env.example" ]]; then
  cp "${TARGET_DIR}/.env.example" "${TARGET_DIR}/.env"
  chmod 600 "${TARGET_DIR}/.env"
  echo "Created ${TARGET_DIR}/.env (mode 600). Fill in OPENROUTER_API_KEY, TREG_TOKEN, CONTEXT_DEV_API_KEY, TELEGRAM_BOT_TOKEN, and TELEGRAM_ALLOWED_USERS."
fi

echo "✓ ${PROFILE_NAME} ready at ${TARGET_DIR}"
