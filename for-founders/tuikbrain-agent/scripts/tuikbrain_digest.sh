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
TUIKBRAIN_BIN="${TUIKBRAIN_BIN:-$(command -v tuikbrain || echo "$HOME/.local/bin/tuikbrain")}"

# Quiet empty-brain guard: if 0 apps are connected AND 0 notes were saved in the last 7 days,
# exit silently without spamming Telegram every morning.
if status_json="$("$TUIKBRAIN_BIN" digest --hours 168 2>/dev/null)"; then
  if printf '%s' "$status_json" | python3 -c '
import json, sys
try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(1)
if not isinstance(data, dict) or data.get("error"):
    sys.exit(1)
connected = data.get("connected_sources")
recent = data.get("new_or_updated_count")
if isinstance(connected, list) and len(connected) == 0 and isinstance(recent, int) and recent == 0:
    sys.exit(0)
sys.exit(1)
' 2>/dev/null; then
    exit 0
  fi
fi

exec "$TUIKBRAIN_BIN" digest --hours 24 --sync --text
