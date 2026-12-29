#!/usr/bin/env bash
set -euo pipefail
unset PYTHONPATH PYTHONHOME VIRTUAL_ENV
PROFILE_DIR="$(cd "$(dirname "$0")/.." && pwd)"
if [[ -d "$PROFILE_DIR/.tuikbrain" ]]; then
  export TUIKBRAIN_HOME="$PROFILE_DIR/.tuikbrain"
  [[ -d "$PROFILE_DIR/brain" ]] && export TUIKBRAIN_VAULT="$PROFILE_DIR/brain"
  export TUIK_AGENT_ENV_PATH="$PROFILE_DIR/.env"
fi
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
out="$("${TUIKBRAIN_BIN:-$(command -v tuikbrain || echo "$HOME/.local/bin/tuikbrain")}" ingest)"
if echo "$out" | grep -q '"errors": \[\]' && ! echo "$out" | grep -qi '"error":'; then
  exit 0
fi
echo "$out"
