"""Permanently delete Celeste generated images older than 90 days (no archive)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
import time

PROFILE_DIR = Path(__file__).resolve().parents[1]
TARGET_DIRS: tuple[Path, ...] = (
    PROFILE_DIR / "cache" / "generated" / "images",
    PROFILE_DIR / "cache" / "images",
    PROFILE_DIR / "image_cache",
)
IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})
RETENTION_DAYS = 90
LOG_FILE = PROFILE_DIR / "logs" / "image-cleanup.log"


def main() -> int:
    cutoff = time.time() - (RETENTION_DAYS * 86400)
    deleted = 0
    errors = 0

    for root in TARGET_DIRS:
        if not root.is_dir():
            continue
        root_resolved = root.resolve()
        for entry in root.iterdir():
            if not entry.is_file() or entry.is_symlink():
                continue
            if entry.suffix.lower() not in IMAGE_EXTS:
                continue
            resolved = entry.resolve()
            if not resolved.is_relative_to(root_resolved):
                continue
            try:
                if entry.stat().st_mtime < cutoff:
                    entry.unlink()
                    deleted += 1
            except OSError:
                errors += 1

    ts = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOG_FILE.open("a", encoding="utf-8") as fp:
        fp.write(
            f"{ts} - Removed {deleted} image(s) older than {RETENTION_DAYS} days"
            f"{f' ({errors} error(s))' if errors else ''}\n"
        )
    # Silent stdout on success so zero-token --no-agent cron does not spam Telegram.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
