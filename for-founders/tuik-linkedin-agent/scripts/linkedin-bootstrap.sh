#!/usr/bin/env bash
set -euo pipefail

# Install or initialize linkedin-agent Hermes profile from this repo.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEMPLATE_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
PROFILE_NAME="${1:-tuik-linkedin-agent}"
TARGET_DIR="${HOME}/.hermes/profiles/${PROFILE_NAME}"

echo "Installing ${PROFILE_NAME} into ${TARGET_DIR}..."
mkdir -p "${HOME}/.hermes/profiles"

if [[ -d "${TARGET_DIR}" ]]; then
  echo "Target ${TARGET_DIR} already exists: updating shell files while preserving .env, config.yaml, cron/jobs.json, and workspace/..."
else
  mkdir -p "${TARGET_DIR}"
fi

# Preserve existing allow_admin_from block if updating an already-claimed profile (pure stdlib)
EXISTING_ADMIN_IDS=""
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
  mkdir -p "${TARGET_DIR}/cron"
  if [[ -f "${TEMPLATE_DIR}/cron/jobs.example.json" ]]; then
    cp -f "${TEMPLATE_DIR}/cron/jobs.example.json" "${TARGET_DIR}/cron/jobs.example.json"
  fi
fi

if [[ ! -f "${TARGET_DIR}/config.yaml" ]]; then
  if [[ -f "${TEMPLATE_DIR}/config.example.yaml" ]]; then
    cp -f "${TEMPLATE_DIR}/config.example.yaml" "${TARGET_DIR}/config.yaml"
  elif [[ -f "${TEMPLATE_DIR}/config.yaml" ]]; then
    cp -f "${TEMPLATE_DIR}/config.yaml" "${TARGET_DIR}/config.yaml"
  fi
fi

mkdir -p "${TARGET_DIR}/cron"
if [[ ! -f "${TARGET_DIR}/cron/jobs.json" ]]; then
  if [[ -f "${TEMPLATE_DIR}/cron/jobs.example.json" ]]; then
    cp -f "${TEMPLATE_DIR}/cron/jobs.example.json" "${TARGET_DIR}/cron/jobs.json"
  elif [[ -f "${TEMPLATE_DIR}/cron/jobs.json" ]]; then
    cp -f "${TEMPLATE_DIR}/cron/jobs.json" "${TARGET_DIR}/cron/jobs.json"
  fi
fi

# Remove legacy renamed skill dir if upgrading an existing profile
rm -rf "${TARGET_DIR}/skills/baoyu-infographic"

mkdir -p "${TARGET_DIR}/workspace"
chmod +x "${TARGET_DIR}/agent-hooks/guard-linkedin.py" "${TARGET_DIR}/scripts/linkedin-bootstrap.sh"

# Resolve absolute pre_tool_call hook path, restore allow_admin_from, and register allowlist entry
HOOK_PATH="${TARGET_DIR}/agent-hooks/guard-linkedin.py"
python3 - "${TARGET_DIR}" "${HOOK_PATH}" "${EXISTING_ADMIN_IDS:-[]}" <<'PY'
import json, os, re, sys
from datetime import datetime, timezone
from pathlib import Path

target = Path(sys.argv[1])
hook_path = Path(sys.argv[2]).resolve()
admin_ids = json.loads(sys.argv[3]) if len(sys.argv) > 3 else []

# Update config.yaml hook command to exact absolute path and preserve allow_admin_from
cfg_file = target / "config.yaml"
txt = cfg_file.read_text(encoding="utf-8")
txt = txt.replace("__HERMES_PROFILE_DIR__/agent-hooks/guard-linkedin.py", str(hook_path))
if admin_ids:
    formatted = "\n".join(f'        - "{uid}"' for uid in admin_ids)
    txt = re.sub(r"(^\s*allow_admin_from:\s*)\[\]", f"\\1\n{formatted}", txt, count=1, flags=re.MULTILINE)
cfg_file.write_text(txt, encoding="utf-8")

# Write shell-hooks-allowlist.json matching hook mtime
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

if [[ ! -f "${TARGET_DIR}/.env" ]]; then
  cp "${TARGET_DIR}/.env.example" "${TARGET_DIR}/.env"
  chmod 600 "${TARGET_DIR}/.env"
  echo "Created ${TARGET_DIR}/.env (mode 600): fill in OPENROUTER_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_ALLOWED_USERS, TREG_TOKEN, and ZERNIO_API_KEY."
fi

# Ensure required shared plugins (openrouter-everything + advanced-delegation) are installed in this profile.
# Prefer the local catalog shared-plugins/ directory first; fall back to GitHub only if absent.
CATALOG_ROOT="$(cd "${TEMPLATE_DIR}/../.." && pwd)"
SHARED_PLUGINS_DIR="${CATALOG_ROOT}/shared-plugins"

install_shared_plugin() {
  local plugin_name="$1"
  local fallback_url="$2"
  local local_src="${SHARED_PLUGINS_DIR}/${plugin_name}"
  local dest_dir="${TARGET_DIR}/plugins/${plugin_name}"

  if [[ -d "${local_src}" ]]; then
    echo "Installing ${plugin_name} from local catalog shared-plugins/ into ${PROFILE_NAME}..."
    mkdir -p "${dest_dir}"
    rsync -a --exclude '__pycache__' --exclude '*.pyc' --exclude 'tests' "${local_src}/" "${dest_dir}/" 2>/dev/null || \
      cp -a "${local_src}/." "${dest_dir}/"
  elif [[ ! -d "${dest_dir}" ]] && command -v hermes >/dev/null 2>&1; then
    echo "Installing ${plugin_name} from ${fallback_url} into ${PROFILE_NAME}..."
    hermes --profile "${PROFILE_NAME}" plugins install "${fallback_url}" || true
  fi

  if command -v hermes >/dev/null 2>&1; then
    hermes --profile "${PROFILE_NAME}" plugins enable "${plugin_name}" || true
  fi
}

install_shared_plugin "openrouter-everything" "https://github.com/dadhalfdev/openrouter-everything"
install_shared_plugin "advanced-delegation" "https://github.com/NousResearch/hermes-official-plugins.git#advanced-delegation"

if command -v hermes >/dev/null 2>&1; then
  echo "Running config check..."
  hermes --profile "${PROFILE_NAME}" config check || true
  echo "Refreshing session prompts for ${PROFILE_NAME}..."
  hermes --profile "${PROFILE_NAME}" sessions refresh-prompts || true
fi

echo "Done! Start on Telegram with: hermes --profile ${PROFILE_NAME} gateway run"
