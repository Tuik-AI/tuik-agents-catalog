"""Vault media path resolution, stripping, history normalization, and Telegram upload helpers."""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import inspect
import logging
import os
from pathlib import Path
import re
import sys
from typing import Any


def _load_sibling(name: str) -> Any:
    if __package__ and __package__ in sys.modules:
        return importlib.import_module(f".{name}", package=__package__)
    parent = Path(__file__).resolve().parent
    tag = hashlib.sha256(str(parent).encode("utf-8")).hexdigest()[:12]
    mod_name = f"tuikbrain_tg_{tag}_{name}"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, parent / f"{name}.py")
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {name} from {parent}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_providers = _load_sibling("providers")
PROFILE_DIR: Path = _providers.PROFILE_DIR

_LOG = logging.getLogger("tuikbrain_telegram.media")
_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
_MEDIA_DIRECTIVE_RE = re.compile(r"MEDIA:([^\s\n`\"'<>]+)")
_MEDIA_LINE_RE = re.compile(r"(?m)^[ \t]*MEDIA:([^\s\n`\"'<>]+)[ \t]*\n?")


def vault_dir(env_getter: Any = None) -> Path:
    if (PROFILE_DIR / ".tuikbrain").is_dir() and (PROFILE_DIR / "brain").is_dir():
        return PROFILE_DIR / "brain"
    tb_env = env_getter() if callable(env_getter) else {}
    return Path(tb_env.get("TUIKBRAIN_VAULT") or os.environ.get("TUIKBRAIN_VAULT", str(Path.home() / "brain")))


def resolve_vault_media_directives(text: str, *, env_getter: Any = None) -> tuple[str, bool]:
    if not text or "MEDIA:" not in text:
        return text, False
    vault_media = vault_dir(env_getter) / "media"
    if not vault_media.is_dir():
        return text, False
    vault_media_resolved = vault_media.resolve()
    changed = False

    def _replace(match: re.Match[str]) -> str:
        nonlocal changed
        raw_path = match.group(1).strip().rstrip(".,;)")
        if not raw_path or "\x00" in raw_path or raw_path.startswith(("http://", "https://")):
            return match.group(0)
        p = Path(raw_path)
        try:
            if p.is_absolute() and p.is_file():
                return match.group(0)
            candidate = (vault_media_resolved / p.name).resolve()
            if candidate.parent == vault_media_resolved and candidate.is_file():
                changed = True
                return f"MEDIA:{candidate}"
        except (OSError, ValueError):
            return match.group(0)
        return match.group(0)

    return _MEDIA_DIRECTIVE_RE.sub(_replace, text), changed


_DENIED_MEDIA_NAMES = frozenset({
    ".env", "config.yaml", "config.example.yaml", "auth.json", "state.db",
    "soul.md", "memory.md", "pending_removals.json", "jobs.json", "schema.yaml", "enrichment.yaml",
})


def allowed_media_roots(*, env_getter: Any = None) -> tuple[Path, ...]:
    roots = [
        vault_dir(env_getter) / "media",
        PROFILE_DIR / "image_cache",
        PROFILE_DIR / "audio_cache",
        PROFILE_DIR / "cache" / "images",
        PROFILE_DIR / "cache" / "generated" / "images",
        PROFILE_DIR / "cache" / "exports",
        PROFILE_DIR / "workspace" / "exports",
    ]
    out: list[Path] = []
    for r in roots:
        try:
            out.append(r.resolve())
        except OSError:
            out.append(r)
    return tuple(out)


def is_safe_media_path(path: Path, *, env_getter: Any = None) -> bool:
    if "\x00" in str(path):
        return False
    try:
        resolved = path.resolve()
    except (OSError, ValueError):
        return False
    if not resolved.is_file():
        return False
    if resolved.name.lower() in _DENIED_MEDIA_NAMES:
        return False
    for root in allowed_media_roots(env_getter=env_getter):
        try:
            resolved.relative_to(root)
            return True
        except ValueError:
            continue
    return False


def extract_and_strip_vault_media(text: str, *, env_getter: Any = None) -> tuple[str, list[Path]]:
    if not text or "MEDIA:" not in text:
        return text, []
    resolved_text, _ = resolve_vault_media_directives(text, env_getter=env_getter)
    found: list[Path] = []
    seen: set[str] = set()

    def _collect(match: re.Match[str]) -> str:
        raw_path = match.group(1).strip().rstrip(".,;)")
        if raw_path and not raw_path.startswith(("http://", "https://")) and ".." not in raw_path.replace("\\", "/").split("/"):
            p = Path(raw_path)
            if p.is_absolute() and is_safe_media_path(p, env_getter=env_getter):
                resolved = p.resolve()
                key = str(resolved)
                if key not in seen:
                    seen.add(key)
                    found.append(resolved)
        return ""

    stripped = _MEDIA_LINE_RE.sub(_collect, resolved_text)
    stripped = _MEDIA_DIRECTIVE_RE.sub(_collect, stripped)
    stripped = re.sub(r"\n{3,}", "\n\n", stripped).strip()
    return stripped, found


async def deliver_resolved_media(
    adapter: Any,
    chat_id: str,
    media_paths: list[Path],
    *,
    reply_to: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    for media_path in media_paths:
        is_image = media_path.suffix.lower() in _IMAGE_SUFFIXES
        if is_image:
            sender = (
                getattr(adapter, "send_image_file", None)
                or getattr(adapter, "send_image", None)
                or getattr(adapter, "send_document", None)
            )
        else:
            sender = getattr(adapter, "send_document", None) or getattr(adapter, "send_image_file", None)
        if not callable(sender):
            continue
        try:
            kwargs: dict[str, Any] = {}
            params = inspect.signature(sender).parameters
            if "reply_to" in params:
                kwargs["reply_to"] = reply_to
            if "metadata" in params:
                kwargs["metadata"] = metadata
            await sender(chat_id, str(media_path), **kwargs)
        except Exception as exc:
            _LOG.warning("Direct vault media delivery failed for %s: %s", media_path.name, exc)


def normalize_history_media_directives(text: str, *, env_getter: Any = None) -> tuple[str, bool]:
    """Rewrite absolute vault media refs to portable relative `MEDIA:media/<file>` for history storage."""
    if not text or "MEDIA:" not in text:
        return text, False
    vault_media = (vault_dir(env_getter) / "media").resolve()
    changed = False

    def _replace(match: re.Match[str]) -> str:
        nonlocal changed
        raw_path = match.group(1).strip().rstrip(".,;)")
        if not raw_path or "\x00" in raw_path or raw_path.startswith(("http://", "https://")):
            return match.group(0)
        try:
            candidate = (vault_media / Path(raw_path).name).resolve()
            if candidate.parent == vault_media and candidate.is_file():
                rel = f"MEDIA:media/{candidate.name}"
                if match.group(0) != rel:
                    changed = True
                return rel
        except (OSError, ValueError):
            return match.group(0)
        return match.group(0)

    return _MEDIA_DIRECTIVE_RE.sub(_replace, text), changed
