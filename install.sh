#!/usr/bin/env bash
# Tuik Agents Catalog - 1-command self-hosted installer
#
# Inspect before running:
#   curl -fsSL https://tuik.ai/install.sh -o install.sh && less install.sh
#
# Interactive category menu:
#   curl -fsSL https://tuik.ai/install.sh | bash
#
# Targeted install (with optional language: any of 29 built-in locales or any language name):
#   curl -fsSL https://tuik.ai/install.sh | bash -s -- tuik-linkedin-agent
#   curl -fsSL https://tuik.ai/install.sh | bash -s -- --agent linkedin --lang pt-PT
#
# Safe in-place update (re-run the exact same install command; keeps your keys, settings, and history safe):
#   curl -fsSL https://tuik.ai/install.sh | bash -s -- tuik-linkedin-agent
#
# Sandbox / dry-run test:
#   bash install.sh --agent linkedin --lang pt-PT --dry-run --home /tmp/tuik-test-home
set -euo pipefail

TUIK_REPO_OWNER="${TUIK_REPO_OWNER:-Tuik-AI}"
TUIK_REPO_NAME="${TUIK_REPO_NAME:-tuik-agents-catalog}"
TUIK_REPO_REF="${TUIK_REPO_REF:-main}"
TUIK_REPO_URL="${TUIK_REPO_URL:-https://github.com/${TUIK_REPO_OWNER}/${TUIK_REPO_NAME}.git}"
TUIK_TARBALL_URL="${TUIK_TARBALL_URL:-https://github.com/${TUIK_REPO_OWNER}/${TUIK_REPO_NAME}/archive/refs/heads/${TUIK_REPO_REF}.tar.gz}"
TUIK_UV_INSTALL_URL="${TUIK_UV_INSTALL_URL:-https://astral.sh/uv/install.sh}"
TUIK_BOOTSTRAP_PYTHON_VERSION="${TUIK_BOOTSTRAP_PYTHON_VERSION:-3.12}"

TMP_WORK_DIR=""
RESOLVED_PYTHON=""

cleanup() {
  if [[ -n "$TMP_WORK_DIR" && -d "$TMP_WORK_DIR" ]]; then
    rm -rf "$TMP_WORK_DIR"
  fi
}
trap cleanup EXIT

ensure_tmp_dir() {
  if [[ -n "$TMP_WORK_DIR" && -d "$TMP_WORK_DIR" ]]; then
    return 0
  fi
  local tmp_base="${TMPDIR:-/tmp}"
  tmp_base="${tmp_base%/}"
  TMP_WORK_DIR="$(mktemp -d "${tmp_base}/tuik-setup.XXXXXX")"
}

prepend_path_dir() {
  local dir="$1"
  if [[ -d "$dir" ]]; then
    case ":${PATH}:" in
      *":${dir}:"*) ;;
      *) export PATH="${dir}:${PATH}" ;;
    esac
  fi
}

download_to_file() {
  local url="$1"
  local dest="$2"
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$url" -o "$dest" </dev/null 2>/dev/null && return 0
  fi
  if command -v wget >/dev/null 2>&1; then
    wget -qO "$dest" "$url" </dev/null 2>/dev/null && return 0
  fi
  return 1
}

is_usable_python() {
  local bin="$1"
  if [[ -z "$bin" || ! -f "$bin" || ! -x "$bin" ]]; then
    return 1
  fi

  # On macOS without Command Line Tools, /usr/bin/python3 is an Apple shim that
  # triggers a blocking GUI popup. Skip it cleanly when CLT is not installed.
  local os_name
  os_name="$(uname -s 2>/dev/null || echo unknown)"
  if [[ "$os_name" == "Darwin" && ( "$bin" == "/usr/bin/python3" || "$bin" == "/usr/bin/python" ) ]]; then
    if ! xcode-select -p </dev/null >/dev/null 2>&1; then
      return 1
    fi
  fi

  "$bin" -c 'import ssl, sys, urllib.request; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' </dev/null >/dev/null 2>&1
}

find_uv() {
  local cand
  if command -v uv >/dev/null 2>&1; then
    cand="$(command -v uv)"
    if [[ -f "$cand" && -x "$cand" ]]; then
      printf '%s\n' "$cand"
      return 0
    fi
  fi

  for cand in \
    "${HOME}/.local/bin/uv" \
    "${HOME}/.cargo/bin/uv" \
    "${HOME}/.hermes/bin/uv" \
    "/opt/homebrew/bin/uv" \
    "/usr/local/bin/uv" \
    "${HOME}/.hermes/tools/"uv-*/uv; do
    if [[ -f "$cand" && -x "$cand" ]]; then
      printf '%s\n' "$cand"
      return 0
    fi
  done
  return 1
}

find_python() {
  local name cand uv_bin uv_py

  # 1. Check standard python commands on PATH
  for name in python3 python3.14 python3.13 python3.12 python3.11 python3.10 python; do
    if command -v "$name" >/dev/null 2>&1; then
      cand="$(command -v "$name")"
      if is_usable_python "$cand"; then
        printf '%s\n' "$cand"
        return 0
      fi
    fi
  done

  # 2. Check common macOS, Homebrew, python.org, uv, and Hermes locations
  for cand in \
    "/opt/homebrew/bin/python3" \
    "/opt/homebrew/bin/python3.14" \
    "/opt/homebrew/bin/python3.13" \
    "/opt/homebrew/bin/python3.12" \
    "/opt/homebrew/bin/python3.11" \
    "/opt/homebrew/bin/python3.10" \
    "/opt/homebrew/opt/python@3.14/libexec/bin/python3" \
    "/opt/homebrew/opt/python@3.13/libexec/bin/python3" \
    "/opt/homebrew/opt/python@3.12/libexec/bin/python3" \
    "/opt/homebrew/opt/python@3.11/libexec/bin/python3" \
    "/usr/local/bin/python3" \
    "/usr/local/bin/python3.14" \
    "/usr/local/bin/python3.13" \
    "/usr/local/bin/python3.12" \
    "/usr/local/bin/python3.11" \
    "/usr/local/bin/python3.10" \
    "/usr/local/opt/python@3.14/libexec/bin/python3" \
    "/usr/local/opt/python@3.13/libexec/bin/python3" \
    "/usr/local/opt/python@3.12/libexec/bin/python3" \
    "/usr/local/opt/python@3.11/libexec/bin/python3" \
    "/Library/Frameworks/Python.framework/Versions/3."*/bin/python3 \
    "${HOME}/.local/bin/python3" \
    "${HOME}/.local/bin/python3.12" \
    "${HOME}/.local/share/uv/python/"*/bin/python3 \
    "${HOME}/.hermes/installs/"*/environments/*/venv/bin/python3 \
    "${HOME}/.hermes/tools/"*/bin/python3; do
    if is_usable_python "$cand"; then
      printf '%s\n' "$cand"
      return 0
    fi
  done

  # 3. Ask an existing uv binary if it already manages a Python 3.10+
  if uv_bin="$(find_uv)"; then
    uv_py="$(UV_NO_CONFIG=1 UV_NO_PROJECT=1 "$uv_bin" python find '>=3.10' </dev/null 2>/dev/null || true)"
    uv_py="${uv_py%$'\r'}"
    if is_usable_python "$uv_py"; then
      printf '%s\n' "$uv_py"
      return 0
    fi
  fi

  return 1
}

install_uv() {
  ensure_tmp_dir
  local uv_script="${TMP_WORK_DIR}/uv-install.sh"
  local uv_log="${TMP_WORK_DIR}/uv-install.log"
  if ! download_to_file "$TUIK_UV_INSTALL_URL" "$uv_script"; then
    return 1
  fi
  if ! sh "$uv_script" </dev/null >"$uv_log" 2>&1; then
    return 1
  fi
  prepend_path_dir "${HOME}/.local/bin"
  prepend_path_dir "${HOME}/.cargo/bin"
  return 0
}

install_python_via_uv() {
  local uv_bin=""
  if ! uv_bin="$(find_uv)"; then
    install_uv || return 1
    uv_bin="$(find_uv)" || return 1
  fi

  ensure_tmp_dir
  local py_log="${TMP_WORK_DIR}/uv-python-install.log"
  if ! UV_NO_CONFIG=1 UV_NO_PROJECT=1 "$uv_bin" python install "$TUIK_BOOTSTRAP_PYTHON_VERSION" </dev/null >"$py_log" 2>&1; then
    return 1
  fi

  local py_cand=""
  py_cand="$(UV_NO_CONFIG=1 UV_NO_PROJECT=1 "$uv_bin" python find --managed-python "$TUIK_BOOTSTRAP_PYTHON_VERSION" </dev/null 2>/dev/null || true)"
  if [[ -z "$py_cand" ]]; then
    py_cand="$(UV_NO_CONFIG=1 UV_NO_PROJECT=1 "$uv_bin" python find "$TUIK_BOOTSTRAP_PYTHON_VERSION" </dev/null 2>/dev/null || true)"
  fi
  py_cand="${py_cand%$'\r'}"

  if is_usable_python "$py_cand"; then
    RESOLVED_PYTHON="$py_cand"
    return 0
  fi

  if py_cand="$(find_python)"; then
    RESOLVED_PYTHON="$py_cand"
    return 0
  fi
  return 1
}

run_as_root() {
  if [[ "$(id -u 2>/dev/null || echo 1)" -eq 0 ]]; then
    "$@"
  else
    sudo -n "$@"
  fi
}

install_python_via_system_pkg() {
  local os_name
  os_name="$(uname -s 2>/dev/null || echo unknown)"
  ensure_tmp_dir
  local pkg_log="${TMP_WORK_DIR}/sys-python-install.log"

  if [[ "$os_name" == "Darwin" ]]; then
    local brew_bin=""
    if command -v brew >/dev/null 2>&1; then
      brew_bin="$(command -v brew)"
    elif [[ -x "/opt/homebrew/bin/brew" ]]; then
      brew_bin="/opt/homebrew/bin/brew"
    elif [[ -x "/usr/local/bin/brew" ]]; then
      brew_bin="/usr/local/bin/brew"
    fi
    if [[ -n "$brew_bin" ]]; then
      if HOMEBREW_NO_AUTO_UPDATE=1 "$brew_bin" install "python@${TUIK_BOOTSTRAP_PYTHON_VERSION}" </dev/null >"$pkg_log" 2>&1; then
        if RESOLVED_PYTHON="$(find_python)"; then
          return 0
        fi
      fi
    fi
    return 1
  fi

  if [[ "$os_name" == "Linux" ]]; then
    if [[ "$(id -u 2>/dev/null || echo 1)" -ne 0 ]]; then
      if ! command -v sudo >/dev/null 2>&1 || ! sudo -n true </dev/null >/dev/null 2>&1; then
        return 1
      fi
    fi

    if command -v apt-get >/dev/null 2>&1; then
      if run_as_root env DEBIAN_FRONTEND=noninteractive apt-get update -qq </dev/null >"$pkg_log" 2>&1 \
        && run_as_root env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3 </dev/null >>"$pkg_log" 2>&1; then
        if RESOLVED_PYTHON="$(find_python)"; then
          return 0
        fi
      fi
    elif command -v dnf >/dev/null 2>&1; then
      if run_as_root dnf install -y -q python3 </dev/null >"$pkg_log" 2>&1; then
        if RESOLVED_PYTHON="$(find_python)"; then
          return 0
        fi
      fi
    elif command -v yum >/dev/null 2>&1; then
      if run_as_root yum install -y -q python3 </dev/null >"$pkg_log" 2>&1; then
        if RESOLVED_PYTHON="$(find_python)"; then
          return 0
        fi
      fi
    elif command -v pacman >/dev/null 2>&1; then
      if run_as_root pacman -Sy --noconfirm python </dev/null >"$pkg_log" 2>&1; then
        if RESOLVED_PYTHON="$(find_python)"; then
          return 0
        fi
      fi
    elif command -v apk >/dev/null 2>&1; then
      if run_as_root apk add --no-cache python3 </dev/null >"$pkg_log" 2>&1; then
        if RESOLVED_PYTHON="$(find_python)"; then
          return 0
        fi
      fi
    fi
  fi

  return 1
}

ensure_python() {
  if RESOLVED_PYTHON="$(find_python)"; then
    return 0
  fi

  echo "Installing Python ${TUIK_BOOTSTRAP_PYTHON_VERSION} for Tuik Agents setup (takes a few seconds)..."
  if install_python_via_uv; then
    echo "Python ${TUIK_BOOTSTRAP_PYTHON_VERSION} is ready."
    return 0
  fi

  if install_python_via_system_pkg; then
    echo "Python ${TUIK_BOOTSTRAP_PYTHON_VERSION} is ready."
    return 0
  fi

  return 1
}

ensure_python_ssl_certs() {
  local py_bin="$1"
  if [[ -n "${SSL_CERT_FILE:-}" ]]; then
    return 0
  fi
  if "$py_bin" -c 'import ssl; ctx = ssl.create_default_context(); raise SystemExit(0 if ctx.get_ca_certs() else 1)' </dev/null >/dev/null 2>&1; then
    return 0
  fi
  local bundle
  for bundle in /etc/ssl/cert.pem /etc/ssl/certs/ca-certificates.crt /etc/pki/tls/certs/ca-bundle.crt; do
    if [[ -r "$bundle" ]]; then
      export SSL_CERT_FILE="$bundle"
      return 0
    fi
  done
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

  if command -v tar >/dev/null 2>&1; then
    local archive="${work_dir}/catalog.tar.gz"
    if download_to_file "$TUIK_TARBALL_URL" "$archive"; then
      if tar -xzf "$archive" -C "$work_dir" </dev/null 2>/dev/null; then
        rm -f "$archive"
        local extracted
        extracted="$(find "$work_dir" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
        if [[ -n "$extracted" && -f "${extracted}/catalog.json" ]]; then
          printf '%s\n' "$extracted"
          return 0
        fi
      else
        rm -f "$archive"
      fi
    fi
  fi

  if command -v git >/dev/null 2>&1; then
    local clone_dir="${work_dir}/repo"
    if git clone --depth 1 --branch "$TUIK_REPO_REF" "$TUIK_REPO_URL" "$clone_dir" </dev/null >/dev/null 2>&1; then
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
  echo "Could not install Python 3.10+ automatically on this machine." >&2
  case "$os_name" in
    Darwin)
      echo "On Mac, install Python from https://www.python.org/downloads/ (or run: brew install python), then re-run setup." >&2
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
  prepend_path_dir "${HOME}/.local/bin"
  prepend_path_dir "${HOME}/.cargo/bin"

  if ! ensure_python; then
    print_missing_python_help
    exit 1
  fi

  ensure_python_ssl_certs "$RESOLVED_PYTHON"

  local catalog_dir=""
  if ! catalog_dir="$(resolve_local_catalog)"; then
    echo "Getting your Tuik Agents setup ready..."
    ensure_tmp_dir
    local fetch_dir="${TMP_WORK_DIR}/catalog"
    mkdir -p "$fetch_dir"
    catalog_dir="$(fetch_remote_catalog "$fetch_dir")"
  fi

  # Run without exec so trap cleanup EXIT always removes TMP_WORK_DIR.
  # Under `curl ... | bash`, fd 0 is the curl pipe; reattach /dev/tty when available
  # so wizard.py and any interactive child processes read cleanly from the terminal.
  if [[ $# -gt 0 ]]; then
    if [[ ! -t 0 && -r /dev/tty ]] && ( : </dev/tty ) 2>/dev/null; then
      "$RESOLVED_PYTHON" "${catalog_dir}/installer/wizard.py" --catalog-dir "$catalog_dir" "$@" </dev/tty
    else
      "$RESOLVED_PYTHON" "${catalog_dir}/installer/wizard.py" --catalog-dir "$catalog_dir" "$@"
    fi
  else
    if [[ ! -t 0 && -r /dev/tty ]] && ( : </dev/tty ) 2>/dev/null; then
      "$RESOLVED_PYTHON" "${catalog_dir}/installer/wizard.py" --catalog-dir "$catalog_dir" </dev/tty
    else
      "$RESOLVED_PYTHON" "${catalog_dir}/installer/wizard.py" --catalog-dir "$catalog_dir"
    fi
  fi
}

if [[ $# -gt 0 ]]; then
  main "$@"
else
  main
fi
