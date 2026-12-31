#!/usr/bin/env python3
"""Purge generated and cached raster images older than N days (default 90).

Runs silently via Hermes `no_agent: true` cron so empty stdout produces no chat
notification. Stdlib-only and strictly confined to this profile's image cache
directories.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
import time

PROFILE_DIR = Path(__file__).resolve().parents[1]
TARGET_DIRS = (
    PROFILE_DIR / "cache" / "generated" / "images",
    PROFILE_DIR / "cache" / "images",
    PROFILE_DIR / "image_cache",
)
IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".avif"})


def purge_old_images(*, max_age_days: int = 90, dry_run: bool = False) -> int:
    cutoff = time.time() - max(1, int(max_age_days)) * 86400
    removed = 0
    for root in TARGET_DIRS:
        if not root.is_dir():
            continue
        try:
            resolved_root = root.resolve()
        except OSError:
            continue
        for entry in root.rglob("*"):
            if entry.is_symlink() or not entry.is_file():
                continue
            if entry.suffix.lower() not in IMAGE_EXTS:
                continue
            try:
                resolved = entry.resolve()
                if not resolved.is_relative_to(resolved_root):
                    continue
                stat = entry.stat()
                if stat.st_mtime < cutoff:
                    if not dry_run:
                        entry.unlink(missing_ok=True)
                    removed += 1
            except OSError:
                continue
    return removed


def main() -> int:
    parser = argparse.ArgumentParser(description="Clean up expired generated images for tuik-seo-agent.")
    parser.add_argument("--days", type=int, default=int(os.environ.get("SEO_IMAGE_RETENTION_DAYS", "90")))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    count = purge_old_images(max_age_days=args.days, dry_run=args.dry_run)
    if args.verbose:
        action = "Would remove" if args.dry_run else "Removed"
        print(f"{action} {count} image(s) older than {args.days} days.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
