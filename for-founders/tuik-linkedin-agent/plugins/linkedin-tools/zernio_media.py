"""Local media-path validation for Zernio publishing."""

from __future__ import annotations

import contextlib
import os
from pathlib import Path

MAX_IMAGE_BYTES = 8 * 1024 * 1024
IMAGE_MIME_BY_EXT = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}


def _candidate_roots() -> list[Path]:
    profile_root = Path(__file__).resolve().parents[2]
    candidates = [
        profile_root / "cache" / "generated" / "images",
        profile_root / "cache" / "images",
        profile_root / "image_cache",
        profile_root / "workspace",
        Path.home() / ".hermes" / "cache" / "generated" / "images",
        Path.home() / ".hermes" / "cache" / "images",
        Path.home() / ".hermes" / "image_cache",
    ]
    hermes_home = os.environ.get("HERMES_HOME", "").strip()
    if hermes_home:
        hh = Path(hermes_home)
        candidates.extend(
            [
                hh / "cache" / "generated" / "images",
                hh / "cache" / "images",
                hh / "image_cache",
                hh / "workspace",
            ]
        )
    return candidates


def allowed_media_roots() -> list[Path]:
    roots: list[Path] = []
    for root in _candidate_roots():
        with contextlib.suppress(OSError):
            resolved = root.resolve()
            if resolved not in roots:
                roots.append(resolved)
    return roots


def _resolve_existing_image(raw: str) -> tuple[Path | None, str]:
    path = Path(raw)
    try:
        resolved = path.resolve(strict=True)
    except FileNotFoundError:
        return None, "Image file not found on disk — please generate or attach the image first."
    except OSError:
        return None, "Invalid image path."
    if not resolved.is_file():
        return None, "Image path must point to a file."
    return resolved, ""


def _check_image_file(resolved: Path) -> str:
    if resolved.suffix.lower() not in IMAGE_MIME_BY_EXT:
        return f"Unsupported image format '{resolved.suffix.lower()}' (use PNG, JPEG, GIF, or WebP)."
    size = resolved.stat().st_size
    if size <= 0:
        return "Image file is empty."
    if size > MAX_IMAGE_BYTES:
        return "Image exceeds LinkedIn's 8 MB file size limit."
    return ""


def validate_local_media_path(
    image_path: str,
    *,
    allowed_roots: list[Path] | None = None,
) -> tuple[bool, str, Path | None]:
    raw = (image_path or "").strip()
    if not raw:
        return False, "image_path cannot be empty.", None
    if raw.startswith("file://") or ".." in Path(raw).parts:
        return False, "Invalid image path.", None
    resolved, err = _resolve_existing_image(raw)
    if resolved is None:
        return False, err, None
    err = _check_image_file(resolved)
    if err:
        return False, err, None
    roots = allowed_roots if allowed_roots is not None else allowed_media_roots()
    if not any(resolved == root or resolved.is_relative_to(root) for root in roots):
        return False, "Image path must stay inside the LinkedIn agent's image cache.", None
    return True, "", resolved
