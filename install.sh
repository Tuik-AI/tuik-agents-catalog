#!/usr/bin/env bash
# Tuik Agents Catalog - 1-command self-hosted installer
#
# Inspect before running:
#   curl -fsSL https://tuik.ai/install.sh -o install.sh && less install.sh
#
# Interactive menu:
#   curl -fsSL https://tuik.ai/install.sh | bash
#
# Targeted install (with optional language: any of 29 built-in locales or any language name):
#   curl -fsSL https://tuik.ai/install.sh | bash -s -- tuik-linkedin-agent
#   curl -fsSL https://tuik.ai/install.sh | bash -s -- --agent linkedin --lang pt-PT
#
# Safe in-place template upgrade (preserves .env, config.yaml, DBs, workspace):
#   curl -fsSL https://tuik.ai/install.sh | bash -s -- --agent linkedin --upgrade
#
# Sandbox / dry-run test:
#   bash install.sh --agent linkedin --lang pt-PT --dry-run --home /tmp/tuik-test-home
set -euo pipefail

TUIK_REPO_OWNER="${TUIK_REPO_OWNER:-Tuik-AI}"
TUIK_REPO_NAME="${TUIK_REPO_NAME:-tuik-agents-catalog}"
TUIK_REPO_REF="${TUIK_REPO_REF:-main}"
TUIK_REPO_URL="${TUIK_REPO_URL:-https://github.com/${TUIK_REPO_OWNER}/${TUIK_REPO_NAME}.git}"
TUIK_TARBALL_URL="${TUIK_TARBALL_URL:-https://github.com/${TUIK_REPO_OWNER}/${TUIK_REPO_NAME}/archive/refs/heads/${TUIK_REPO_REF}.tar.gz}"

TMP_CATALOG_DIR=""
cleanup() {
  if [[ -n "$TMP_CATALOG_DIR" && -d "$TMP_CATALOG_DIR" ]]; then
    rm -rf "$TMP_CATALOG_DIR"
  fi
}
trap cleanup EXIT

find_python() {
  local cand
  for cand in python3 python; do
    if command -v "$cand" >/dev/null 2>&1; then
      if "$cand" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
        command -v "$cand"
        return 0
      fi
    fi
  done
  return 1
}

resolve_local_catalog() {
  # 1. Explicit env override
  if [[ -n "${TUIK_CATALOG_DIR:-}" && -f "${TUIK_CATALOG_DIR}/catalog.json" && -f "${TUIK_CATALOG_DIR}/installer/wizard.py" ]]; then
    printf '%s\n' "$TUIK_CATALOG_DIR"
    return 0
  fi

  # 2. Running directly from a local clone of the catalog repository
  if [[ -n "${BASH_SOURCE[0]:-}" && -f "${BASH_SOURCE[0]}" ]]; then
    local script_dir
    script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    if [[ -f "${script_dir}/catalog.json" && -f "${script_dir}/installer/wizard.py" ]]; then
      printf '%s\n' "$script_dir"
      return 0
    fi
  fi

  # 3. Current working directory is a catalog clone
  if [[ -f "./catalog.json" && -f "./installer/wizard.py" ]]; then
    pwd
    return 0
  fi

  return 1
}

fetch_remote_catalog() {
  local work_dir="$1"

  if command -v curl >/dev/null 2>&1 && command -v tar >/dev/null 2>&1; then
    local archive="${work_dir}/catalog.tar.gz"
    if curl -fsSL "$TUIK_TARBALL_URL" -o "$archive" 2>/dev/null; then
      tar -xzf "$archive" -C "$work_dir"
      rm -f "$archive"
      local extracted
      extracted="$(find "$work_dir" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
      if [[ -n "$extracted" && -f "${extracted}/catalog.json" ]]; then
        printf '%s\n' "$extracted"
        return 0
      fi
    fi
  fi

  if command -v git >/dev/null 2>&1; then
    local clone_dir="${work_dir}/repo"
    if git clone --depth 1 --branch "$TUIK_REPO_REF" "$TUIK_REPO_URL" "$clone_dir" >/dev/null 2>&1; then
      printf '%s\n' "$clone_dir"
      return 0
    fi
  fi

  echo "We could not download the Tuik Agents setup files right now." >&2
  echo "Check your internet connection and try again, or run a local copy if you have one." >&2
  return 1
}

print_missing_python_help() {
  local os_name
  os_name="$(uname -s 2>/dev/null || echo unknown)"
  echo "Python 3.10 or newer is needed to run Tuik Agents setup." >&2
  case "$os_name" in
    Darwin)
      echo "On Mac, download Python from https://www.python.org/downloads/ (or run: brew install python)." >&2
      ;;
    Linux)
      echo "Install Python 3 first, then re-run this command:" >&2
      echo "  Ubuntu/Debian: sudo apt-get update && sudo apt-get install -y python3" >&2
      echo "  Other Linux:   https://www.python.org/downloads/" >&2
      ;;
    *)
      echo "Download Python 3 from https://www.python.org/downloads/ and re-run setup." >&2
      ;;
  esac
}

main() {
  local py_bin
  if ! py_bin="$(find_python)"; then
    print_missing_python_help
    exit 1
  fi

  local catalog_dir=""
  if ! catalog_dir="$(resolve_local_catalog)"; then
    echo "Getting your Tuik Agents setup ready..."
    TMP_CATALOG_DIR="$(mktemp -d "${TMPDIR:-/tmp}/tuik-catalog.XXXXXX")"
    catalog_dir="$(fetch_remote_catalog "$TMP_CATALOG_DIR")"
  fi

  # Run without exec so trap cleanup EXIT always removes TMP_CATALOG_DIR.
  # Under `curl ... | bash`, fd 0 is the curl pipe; reattach /dev/tty when available
  # so wizard.py and any interactive child processes read cleanly from the terminal.
  if [[ ! -t 0 && -r /dev/tty ]] && ( : </dev/tty ) 2>/dev/null; then
    "$py_bin" "${catalog_dir}/installer/wizard.py" --catalog-dir "$catalog_dir" "$@" </dev/tty
  else
    "$py_bin" "${catalog_dir}/installer/wizard.py" --catalog-dir "$catalog_dir" "$@"
  fi
}

main "$@"
