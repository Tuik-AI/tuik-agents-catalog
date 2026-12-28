#!/bin/sh
unset PYTHONPATH PYTHONHOME VIRTUAL_ENV
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
exec python3 "$SCRIPT_DIR/cleanup_generated_images.py"
