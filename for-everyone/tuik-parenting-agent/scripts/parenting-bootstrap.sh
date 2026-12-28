#!/usr/bin/env bash
set -euo pipefail

# Install or initialize parenting-agent (Nina) Hermes profile from this repo.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEMPLATE_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
PROFILE_NAME="${1:-tuik-parenting-agent}"
TARGET_DIR="${HOME}/.hermes/profiles/${PROFILE_NAME}"

echo "Installing ${PROFILE_NAME} into ${TARGET_DIR}..."
mkdir -p "${HOME}/.hermes/profiles" "${TARGET_DIR}/workspace" "${TARGET_DIR}/cron"

TEMPLATE_REAL="$(realpath "${TEMPLATE_DIR}")"
TARGET_REAL="$(realpath "${TARGET_DIR}")"

if [[ "${TEMPLATE_REAL}" != "${TARGET_REAL}" ]]; then
  for item in .no-bundled-skills .env.example profile.yaml SOUL.md config.example.yaml README.md; do
    if [[ -f "${TEMPLATE_DIR}/${item}" ]]; then
      cp -f "${TEMPLATE_DIR}/${item}" "${TARGET_DIR}/${item}"
    fi
  done

  for dir in agent-hooks plugins scripts skills; do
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

if [[ ! -f "${TARGET_DIR}/config.yaml" && -f "${TARGET_DIR}/config.example.yaml" ]]; then
  cp -f "${TARGET_DIR}/config.example.yaml" "${TARGET_DIR}/config.yaml"
  chmod 600 "${TARGET_DIR}/config.yaml"
fi

if [[ ! -f "${TARGET_DIR}/cron/jobs.json" ]]; then
  echo '{"jobs": []}' > "${TARGET_DIR}/cron/jobs.json"
fi

chmod +x "${TARGET_DIR}/agent-hooks/guard-parenting.py" "${TARGET_DIR}/scripts/parenting-bootstrap.sh" "${TARGET_DIR}/scripts/parenting-claim.py"
echo "✓ ${PROFILE_NAME} ready at ${TARGET_DIR}"
