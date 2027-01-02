"""Profile staging, in-place safe upgrades, .env I/O, and setup checkpoint helpers."""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from . import oauth_helper
    from .runtime_env import find_hermes_binary
except ImportError:  # pragma: no cover - direct script execution
    import oauth_helper  # type: ignore[no-redef]
    from runtime_env import find_hermes_binary  # type: ignore[no-redef]

SETUP_STATE_FILENAME = ".tuik_setup_state.json"
SETUP_STEP_MILESTONES: tuple[str, ...] = (
    "language",
    "engine",
    "files",
    "keys",
    "channel",
    "oauth",
    "launch",
)

LEGACY_RUNTIME_MARKERS: tuple[str, ...] = (
    "state.db",
    "gateway.lock",
    "auth.json",
    "projects.db",
    "bot_relay/roster.json",
)

# Paths preserved verbatim during in-place updates so user secrets, settings, DBs, and notes are never overwritten.
UPGRADE_PROTECTED_FILES = frozenset({
    ".env",
    SETUP_STATE_FILENAME,
    "config.yaml",
    "auth.json",
    "state.db",
    "projects.db",
    "cron/jobs.json",
})

UPGRADE_PROTECTED_DIRS = frozenset({
    "workspace",
    "sessions",
    "memories",
    "runtime",
    "logs",
    "cache",
    "audio_cache",
    "image_cache",
    "backups",
    "plugin-data",
    "pairing",
    "mcp-tokens",
})

_REUSABLE_PROVIDER_KEYS: tuple[str, ...] = (
    "OPENROUTER_API_KEY",
    "TREG_TOKEN",
    "ZERNIO_API_KEY",
    "COMPOSIO_API_KEY",
    "CONTEXT_DEV_API_KEY",
)

_HYDRATE_SUFFIXES = frozenset({".yaml", ".yml", ".json", ".sh", ".py", ".md", ".example", ".txt"})


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: UP017


def _dedup_strings(items: Any) -> list[str]:
    if not isinstance(items, list):
        return []
    out: list[str] = []
    for item in items:
        cleaned = str(item).strip()
        if cleaned and cleaned not in out:
            out.append(cleaned)
    return out


# ── .env atomic helpers ──────────────────────────────────────────────────────────────────────


def _parse_env_line(line: str) -> tuple[str, str] | None:
    stripped = line.strip()
    if not stripped or stripped.startswith("#") or "=" not in stripped:
        return None
    key, raw_val = stripped.split("=", 1)
    key = key.strip()
    val = raw_val.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
        val = val[1:-1]
    return (key, val) if key and val else None


def read_env_file(env_path: Path) -> dict[str, str]:
    """Read existing KEY=VALUE pairs from a profile .env file."""
    if not env_path.is_file():
        return {}
    data: dict[str, str] = {}
    with contextlib.suppress(OSError):
        for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            parsed = _parse_env_line(line)
            if parsed is not None:
                data[parsed[0]] = parsed[1]
    return data


def _matched_env_key(line: str, remaining: dict[str, str]) -> str | None:
    stripped = line.strip()
    if not stripped or "=" not in stripped:
        return None
    if not stripped.startswith("#"):
        cand = stripped.split("=", 1)[0].strip()
        return cand if cand in remaining else None
    cand = stripped.lstrip("# ").split("=", 1)[0].strip()
    return cand if cand in remaining and remaining[cand] != "" else None


def _merge_env_lines(lines: list[str], updates: dict[str, str]) -> str:
    remaining = {k: v for k, v in updates.items() if v is not None}
    out: list[str] = []
    seen: set[str] = set()
    for line in lines:
        matched = _matched_env_key(line, remaining)
        if matched is None:
            out.append(line)
            continue
        if matched not in seen:
            out.append(f"{matched}={remaining[matched]}")
            seen.add(matched)
    for k, v in remaining.items():
        if k not in seen and v != "":
            out.append(f"{k}={v}")
    return "\n".join(out).rstrip("\n") + "\n"


def write_env_atomic(env_path: Path, updates: dict[str, str], *, template_path: Path | None = None) -> None:
    """Atomically write or update KEY=VALUE pairs in env_path with private owner-only access."""
    env_path.parent.mkdir(parents=True, exist_ok=True)
    if env_path.is_file():
        lines = env_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    elif template_path is not None and template_path.is_file():
        lines = template_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    else:
        lines = []

    payload = _merge_env_lines(lines, updates)
    fd, tmp_name = tempfile.mkstemp(prefix=".env.tmp.", dir=str(env_path.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.replace(tmp_name, env_path)
        os.chmod(env_path, 0o600)
    except Exception:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def _sibling_profile_envs(home_dir: Path, profile_dir: Path) -> list[dict[str, str]]:
    profiles_root = home_dir / ".hermes" / "profiles"
    if not profiles_root.is_dir():
        return []
    target_resolved = profile_dir.resolve()
    entries: list[tuple[float, Path]] = []
    for entry in profiles_root.iterdir():
        env_f = entry / ".env"
        if not env_f.is_file() or entry.resolve() == target_resolved:
            continue
        try:
            mtime = env_f.stat().st_mtime
        except OSError:
            mtime = 0.0
        entries.append((mtime, env_f))
    entries.sort(key=lambda item: item[0], reverse=True)
    return [read_env_file(env_f) for _, env_f in entries]


def collect_saved_provider_keys(
    home_dir: Path,
    profile_dir: Path,
    *,
    include_tuikbrain: bool = False,
) -> dict[str, str]:
    """Collect allowlisted provider keys from env, target profile, tuikbrain, or sibling profiles under home_dir."""
    sources: list[dict[str, str]] = [
        {k: v for k in _REUSABLE_PROVIDER_KEYS if (v := os.environ.get(k, "").strip())},
        read_env_file(profile_dir / ".env"),
    ]
    if include_tuikbrain:
        sources.append(read_env_file(home_dir / ".tuikbrain" / ".env"))
    root_env = home_dir / ".hermes" / ".env"
    if root_env.is_file():
        sources.append(read_env_file(root_env))
    sources.extend(_sibling_profile_envs(home_dir, profile_dir))

    merged: dict[str, str] = {}
    for src in sources:
        for key in _REUSABLE_PROVIDER_KEYS:
            val = src.get(key, "").strip()
            if key not in merged and val:
                merged[key] = val
    return merged


# ── Setup state checkpoint & install status ──────────────────────────────────────────────────


def load_setup_state(profile_dir: Path) -> dict[str, Any] | None:
    """Load <profile_dir>/.tuik_setup_state.json if present and valid."""
    state_path = profile_dir / SETUP_STATE_FILENAME
    if not state_path.is_file():
        return None
    try:
        raw = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    state = dict(raw)
    state["completed_steps"] = _dedup_strings(state.get("completed_steps"))
    raw_channels = state.get("channels")
    state["channels"] = [str(c).strip().lower() for c in raw_channels if str(c).strip()] if isinstance(raw_channels, list) else []
    return state


def save_setup_state(profile_dir: Path, state: dict[str, Any]) -> dict[str, Any]:
    """Atomically save <profile_dir>/.tuik_setup_state.json privately."""
    profile_dir.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = dict(state)
    payload.setdefault("status", "in_progress")
    payload.setdefault("slug", profile_dir.name)
    payload.setdefault("lang", None)
    payload["channels"] = [str(c).strip().lower() for c in (payload.get("channels") or []) if str(c).strip()]
    payload["completed_steps"] = _dedup_strings(payload.get("completed_steps"))
    payload["updated_at"] = _utc_now_iso()

    state_path = profile_dir / SETUP_STATE_FILENAME
    data = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".tuik_setup_state.tmp.", dir=str(profile_dir))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(data)
        os.replace(tmp_name, state_path)
        os.chmod(state_path, 0o600)
    except Exception:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise
    return payload


def _clean_channels(channels: list[str]) -> list[str]:
    return [str(c).strip().lower() for c in channels if str(c).strip()]


def _mark_setup_steps(
    profile_dir: Path,
    step_names: tuple[str, ...] | list[str],
    *,
    slug: str | None = None,
    lang: str | None = None,
    channels: list[str] | None = None,
    status: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    state = load_setup_state(profile_dir) or {
        "status": "in_progress",
        "slug": slug or profile_dir.name,
        "lang": None,
        "channels": [],
        "completed_steps": [],
        "updated_at": "",
    }
    if slug:
        state["slug"] = slug
    if lang is not None:
        state["lang"] = lang
    if channels is not None:
        state["channels"] = _clean_channels(channels)
    state["completed_steps"] = _dedup_strings([*(state.get("completed_steps") or []), *step_names])
    cur_status = str(state.get("status") or "").strip().lower()
    state["status"] = status if status is not None else (cur_status if cur_status in ("in_progress", "complete") else "in_progress")
    if extra:
        state.update({k: v for k, v in extra.items() if v is not None})
    return save_setup_state(profile_dir, state)


def mark_setup_step(
    profile_dir: Path,
    step_name: str,
    *,
    slug: str | None = None,
    lang: str | None = None,
    channels: list[str] | None = None,
    status: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Record a completed setup milestone in <profile_dir>/.tuik_setup_state.json."""
    return _mark_setup_steps(
        profile_dir,
        (step_name,) if step_name else (),
        slug=slug,
        lang=lang,
        channels=channels,
        status=status,
        extra=extra,
    )


def _remove_setup_state(profile_dir: Path) -> None:
    with contextlib.suppress(OSError):
        state_path = profile_dir / SETUP_STATE_FILENAME
        if state_path.is_file():
            state_path.unlink()


def _is_specific_channel_configured(env_data: dict[str, str], channel: str) -> bool:
    ch = (channel or "").strip().lower()
    if ch == "telegram":
        return bool(env_data.get("TELEGRAM_BOT_TOKEN", "").strip())
    if ch == "slack":
        return bool(env_data.get("SLACK_BOT_TOKEN", "").strip() and env_data.get("SLACK_APP_TOKEN", "").strip())
    return False


def _has_configured_channel(env_data: dict[str, str], agent: dict[str, Any] | None = None) -> bool:
    allowed = {str(c).strip().lower() for c in (agent.get("channels") or [])} if agent else {"telegram", "slack"}
    return any(_is_specific_channel_configured(env_data, ch) for ch in allowed)


def _resolve_agent_from_hint(slug: str, catalog_or_agent: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(catalog_or_agent, dict):
        return None
    agents_list = catalog_or_agent.get("agents")
    if isinstance(agents_list, list):
        return next((ag for ag in agents_list if isinstance(ag, dict) and ag.get("slug") == slug), None)
    return catalog_or_agent


def _has_all_agent_keys(env_data: dict[str, str], agent: dict[str, Any] | None) -> bool:
    if agent is None:
        return True
    return all(
        bool(env_data.get(env_var, "").strip())
        for spec in agent.get("required_env", [])
        if (env_var := spec.get("env_var", ""))
    )


def _status_from_state_file(profile_dir: Path) -> str | None:
    state = load_setup_state(profile_dir)
    if state is None:
        return None
    st = str(state.get("status") or "").strip().lower()
    return {"complete": "installed", "in_progress": "incomplete"}.get(st)


def _get_slug_install_status(home_dir: Path, slug: str, agent: dict[str, Any] | None = None) -> str:
    if not slug or slug == "default":
        return "not_installed"
    profile_dir = home_dir / ".hermes" / "profiles" / slug
    if not profile_dir.is_dir():
        return "not_installed"

    state_status = _status_from_state_file(profile_dir)
    if state_status is not None:
        return state_status
    if not any((profile_dir / marker).is_file() for marker in ("config.yaml", "SOUL.md", ".env")):
        return "not_installed"
    if any((profile_dir / rel).is_file() for rel in LEGACY_RUNTIME_MARKERS):
        return "installed"

    env_data = read_env_file(profile_dir / ".env")
    return "installed" if (_has_all_agent_keys(env_data, agent) and _has_configured_channel(env_data, agent)) else "incomplete"


def get_agent_install_status(home_dir: Path, agent: dict[str, Any]) -> str:
    """Return 'not_installed', 'incomplete', or 'installed' for a catalog agent."""
    return _get_slug_install_status(home_dir, str(agent.get("slug") or ""), agent=agent)


def is_agent_installed(home_dir: Path, slug: str, catalog_or_agent: dict[str, Any] | None = None) -> bool:
    """Return True when an agent is fully installed under home_dir."""
    return _get_slug_install_status(home_dir, slug, agent=_resolve_agent_from_hint(slug, catalog_or_agent)) == "installed"


def is_agent_incomplete(home_dir: Path, slug: str, agent: dict[str, Any] | None = None) -> bool:
    """Return True when an agent setup was started but not finished yet."""
    return _get_slug_install_status(home_dir, slug, agent=_resolve_agent_from_hint(slug, agent)) == "incomplete"


def _agent_oauth_specs(agent: dict[str, Any]) -> list[dict[str, str]]:
    specs: list[dict[str, str]] = []
    if agent.get("needs_notion_oauth"):
        specs.append({
            "provider_label": "Notion",
            "server_name": "notion",
            "server_url": "https://mcp.notion.com/mcp",
            "intro": "",
            "confirm": "Sign in to your Notion workspace now?",
            "preview": "Will open Notion 1-click sign-in so your agent can access your workspace.",
            "skip_hint": "finish this later",
        })
    if agent.get("needs_upwork_oauth"):
        specs.append({
            "provider_label": "Upwork",
            "server_name": "upwork",
            "server_url": "https://mcp.upwork.com/mcp",
            "intro": "Sign in to Upwork once so your agent can check your Upwork page, jobs, messages, and stats.",
            "confirm": "Sign in to your Upwork account now?",
            "preview": "Will open Upwork 1-click sign-in so your agent can access your Upwork account.",
            "skip_hint": "do this later inside Telegram",
        })
    return specs


def _incomplete_sort_key(home_dir: Path, agent: dict[str, Any]) -> float:
    profile_dir = home_dir / ".hermes" / "profiles" / agent["slug"]
    state = load_setup_state(profile_dir)
    if state and state.get("updated_at"):
        with contextlib.suppress(ValueError):
            return datetime.fromisoformat(str(state["updated_at"]).replace("Z", "+00:00")).timestamp()
    best = 0.0
    for cand in (profile_dir / SETUP_STATE_FILENAME, profile_dir / ".env", profile_dir / "config.yaml", profile_dir):
        with contextlib.suppress(OSError):
            if cand.exists():
                best = max(best, cand.stat().st_mtime)
    return best


def _find_incomplete_agents(catalog: dict[str, Any], home_dir: Path) -> list[dict[str, Any]]:
    incomplete = [ag for ag in catalog.get("agents", []) if get_agent_install_status(home_dir, ag) == "incomplete"]
    incomplete.sort(key=lambda ag: _incomplete_sort_key(home_dir, ag), reverse=True)
    return incomplete


def _summarize_keys_progress(agent: dict[str, Any], env_data: dict[str, str], done: list[str], next_parts: list[str]) -> None:
    req_specs = list(agent.get("required_env", []))
    total = len(req_specs)
    if not total:
        return
    saved = sum(1 for spec in req_specs if env_data.get(spec["env_var"], "").strip())
    if saved == total:
        done.append("Account keys")
    elif saved > 0:
        done.append(f"Account keys ({saved} of {total} saved)")
        next_parts.append(f"finish account keys ({total - saved} remaining)")
    else:
        next_parts.append("enter your account keys")


def _summarize_channel_targets(
    allowed: list[str],
    chosen: list[str],
    configured: list[str],
) -> list[str]:
    if chosen:
        pending = [ch for ch in chosen if ch not in configured]
        return [" & ".join(c.title() for c in pending)] if pending else []
    if configured:
        return []
    labels = [c.title() for c in allowed]
    if len(labels) > 1:
        return [" or ".join(labels)]
    return [labels[0]] if labels else ["your chat app"]


def _summarize_channel_and_oauth_progress(
    agent: dict[str, Any],
    profile_dir: Path,
    state: dict[str, Any],
    env_data: dict[str, str],
    completed_set: set[str],
    done: list[str],
    next_parts: list[str],
) -> None:
    allowed = _clean_channels(list(agent.get("channels") or []))
    chosen = [c for c in _clean_channels(list(state.get("channels") or [])) if c in allowed]
    configured = [ch for ch in allowed if _is_specific_channel_configured(env_data, ch)]
    if configured:
        done.append(" & ".join(c.title() for c in configured))

    targets = _summarize_channel_targets(allowed, chosen, configured)
    for spec in _agent_oauth_specs(agent):
        if oauth_helper.has_valid_signin(profile_dir, spec["server_name"]) or "oauth" in completed_set:
            done.append(spec["provider_label"])
        else:
            targets.append(spec["provider_label"])
    if targets:
        next_parts.append("connect " + " & ".join(targets))


def _summarize_setup_progress(home_dir: Path, agent: dict[str, Any]) -> tuple[str, str]:
    """Return plain-English (completed_summary, next_up_summary) for an unfinished setup."""
    profile_dir = home_dir / ".hermes" / "profiles" / agent["slug"]
    state = load_setup_state(profile_dir) or {}
    completed_set = set(state.get("completed_steps") or [])
    env_data = read_env_file(profile_dir / ".env")

    done: list[str] = []
    next_parts: list[str] = []
    if "language" in completed_set or state.get("lang") or env_data.get("TUIK_AGENT_LANG", "").strip():
        done.append("Language")
    (done if find_hermes_binary(home_dir) else next_parts).append(
        "Agent engine" if find_hermes_binary(home_dir) else "install the agent engine"
    )
    has_files = "files" in completed_set or (profile_dir / "config.yaml").is_file()
    (done if has_files else next_parts).append("Files" if has_files else "set up agent files")

    _summarize_keys_progress(agent, env_data, done, next_parts)
    _summarize_channel_and_oauth_progress(agent, profile_dir, state, env_data, completed_set, done, next_parts)

    completed_text = ", ".join(done) if done else "Started"
    if not next_parts:
        return completed_text, "Start your agent"
    first = next_parts[0][0].upper() + next_parts[0][1:]
    return completed_text, f"{', '.join([first, *next_parts[1:]])}, then start your agent"


# ── Hydration, staging, and in-place safe upgrade ────────────────────────────────────────────


def _hydrate_file(fpath: Path, replacements: dict[str, str]) -> bool:
    if fpath.suffix.lower() not in _HYDRATE_SUFFIXES:
        return False
    try:
        text = fpath.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return False
    updated = text
    for placeholder, value in replacements.items():
        if placeholder in updated:
            updated = updated.replace(placeholder, value)
    if updated == text:
        return False
    fpath.write_text(updated, encoding="utf-8")
    return True


def _prune_skipped_dirs(rel_root: Path, dirnames: list[str], skip_dirs: frozenset[str]) -> bool:
    """Prune skip_dirs in-place. Return True when the current directory should be skipped entirely."""
    if not skip_dirs:
        return False
    if rel_root == Path("."):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs]
        return False
    if rel_root.parts and rel_root.parts[0] in skip_dirs:
        dirnames[:] = []
        return True
    return False


def hydrate_profile_placeholders(
    profile_dir: Path,
    home_dir: Path,
    *,
    skip_rel_paths: frozenset[str] = frozenset(),
    skip_dirs: frozenset[str] = frozenset(),
) -> int:
    """Replace __HERMES_PROFILE_DIR__ and __TUIKBRAIN_VAULT__ in config & scripts."""
    replacements = {
        "__HERMES_PROFILE_DIR__": str(profile_dir),
        "__TUIKBRAIN_VAULT__": str(home_dir / "brain"),
    }
    hydrated_files = 0
    for root_str, dirnames, filenames in os.walk(profile_dir):
        root_path = Path(root_str)
        rel_root = root_path.relative_to(profile_dir)
        if _prune_skipped_dirs(rel_root, dirnames, skip_dirs):
            continue
        for fname in filenames:
            rel_posix = (rel_root / fname).as_posix() if rel_root != Path(".") else fname
            if rel_posix not in skip_rel_paths and _hydrate_file(root_path / fname, replacements):
                hydrated_files += 1
    return hydrated_files


def update_slack_admin_in_config(config_path: Path, slack_user_id: str) -> None:
    """Write the owner's Slack member ID into allow_admin_from and group_allow_admin_from."""
    if not config_path.is_file() or not slack_user_id:
        return
    text = config_path.read_text(encoding="utf-8")
    if "REPLACE_WITH_SLACK_ADMIN_USER_ID" in text:
        text = text.replace("REPLACE_WITH_SLACK_ADMIN_USER_ID", slack_user_id)
    else:
        text = re.sub(r"(allow_admin_from:\s*)\[\s*\]", rf"\1\n        - {slack_user_id}", text)
    config_path.write_text(text, encoding="utf-8")


def _chmod_profile_executables(profile_dir: Path) -> None:
    for folder in ("agent-hooks", "scripts"):
        fdir = profile_dir / folder
        if not fdir.is_dir():
            continue
        for item in fdir.iterdir():
            if item.is_file() and item.suffix in (".py", ".sh"):
                os.chmod(item, 0o700)


def _replace_managed_dir(src_dir: Path, dest_dir: Path) -> None:
    """Stage and atomically replace a catalog-managed directory without leaving stale files."""
    if not src_dir.is_dir():
        return
    dest_dir.parent.mkdir(parents=True, exist_ok=True)
    tmp_root = Path(tempfile.mkdtemp(prefix=f".tuik-upgrade-{dest_dir.name}-", dir=str(dest_dir.parent)))
    staged = tmp_root / dest_dir.name
    backup = tmp_root / "previous"
    moved_old = False
    try:
        shutil.copytree(src_dir, staged)
        if dest_dir.is_symlink() or dest_dir.is_file():
            dest_dir.unlink()
        elif dest_dir.exists():
            os.replace(dest_dir, backup)
            moved_old = True
        os.replace(staged, dest_dir)
        moved_old = False
    except Exception:
        if moved_old and backup.exists() and not dest_dir.exists():
            with contextlib.suppress(OSError):
                os.replace(backup, dest_dir)
        raise
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


def _sync_catalog_managed_dirs(src_agent_dir: Path, profile_dir: Path) -> tuple[set[str], set[tuple[str, str]]]:
    replaced_top: set[str] = set()
    for managed_top in ("skills", "agent-hooks"):
        src_managed = src_agent_dir / managed_top
        if src_managed.is_dir() and managed_top not in UPGRADE_PROTECTED_DIRS:
            _replace_managed_dir(src_managed, profile_dir / managed_top)
            replaced_top.add(managed_top)

    replaced_nested: set[tuple[str, str]] = set()
    for container_name in ("plugins", "hooks"):
        src_container = src_agent_dir / container_name
        if not src_container.is_dir() or container_name in UPGRADE_PROTECTED_DIRS:
            continue
        dest_container = profile_dir / container_name
        dest_container.mkdir(parents=True, exist_ok=True)
        for child in sorted(src_container.iterdir()):
            if child.is_dir() and child.name not in UPGRADE_PROTECTED_DIRS:
                _replace_managed_dir(child, dest_container / child.name)
                replaced_nested.add((container_name, child.name))
    return replaced_top, replaced_nested


def _filter_upgrade_walk_dirs(
    rel_root: Path,
    dirnames: list[str],
    replaced_top: set[str],
    replaced_nested: set[tuple[str, str]],
) -> bool:
    """Prune protected/already-replaced dirs in place. Return True to skip current dir."""
    if rel_root == Path("."):
        dirnames[:] = [d for d in sorted(dirnames) if d not in UPGRADE_PROTECTED_DIRS and d not in replaced_top]
        return False
    if len(rel_root.parts) == 1 and rel_root.parts[0] in ("plugins", "hooks"):
        dirnames[:] = [d for d in sorted(dirnames) if (rel_root.parts[0], d) not in replaced_nested]
        return False
    if rel_root.parts and rel_root.parts[0] in UPGRADE_PROTECTED_DIRS:
        dirnames[:] = []
        return True
    return False


def _copy_remaining_upgrade_files(
    src_agent_dir: Path,
    profile_dir: Path,
    replaced_top: set[str],
    replaced_nested: set[tuple[str, str]],
) -> None:
    for root_str, dirnames, filenames in os.walk(src_agent_dir):
        root_path = Path(root_str)
        rel_root = root_path.relative_to(src_agent_dir)
        if _filter_upgrade_walk_dirs(rel_root, dirnames, replaced_top, replaced_nested):
            continue
        dest_root = profile_dir / rel_root
        dest_root.mkdir(parents=True, exist_ok=True)
        for fname in filenames:
            rel_file = (rel_root / fname).as_posix() if rel_root != Path(".") else fname
            if rel_file not in UPGRADE_PROTECTED_FILES:
                shutil.copy2(root_path / fname, dest_root / fname)


def _sync_shared_plugins(catalog_dir: Path, agent: dict[str, Any], profile_dir: Path, *, atomic: bool) -> None:
    shared_src_root = catalog_dir / "shared-plugins"
    shared_plugins = list(agent.get("shared_plugins") or ["openrouter-everything", "model-providers/openrouter-everything"])
    for plugin_rel in shared_plugins:
        src_plugin = shared_src_root / plugin_rel
        dest_plugin = profile_dir / "plugins" / plugin_rel
        if not src_plugin.is_dir():
            continue
        if atomic:
            _replace_managed_dir(src_plugin, dest_plugin)
        else:
            if dest_plugin.exists():
                shutil.rmtree(dest_plugin)
            shutil.copytree(src_plugin, dest_plugin)


def _ensure_yaml_list_entry(lines: list[str], section_header: str, entry: str, *, nested_under: str | None = None) -> list[str]:
    """Idempotently append a YAML list item under a top-level or one-level-nested key (stdlib-only)."""
    target_val = entry.strip()
    out: list[str] = []
    in_parent = nested_under is None
    parent_indent = -1
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        indent = len(line) - len(line.lstrip(" "))
        if nested_under is not None:
            if stripped == f"{nested_under}:" and indent == 0:
                in_parent = True
                parent_indent = indent
                out.append(line)
                i += 1
                continue
            if in_parent and stripped and not stripped.startswith("#") and indent <= parent_indent:
                in_parent = False
        if in_parent and stripped == f"{section_header}: []":
            out.append(f"{' ' * indent}{section_header}:\n")
            out.append(f"{' ' * (indent + 2)}- {target_val}\n")
            i += 1
            continue
        if in_parent and stripped == f"{section_header}:":
            out.append(line)
            sec_indent = indent
            i += 1
            block: list[str] = []
            item_indent = sec_indent + 2
            present = False
            while i < len(lines):
                nxt = lines[i]
                n_strip = nxt.strip()
                n_ind = len(nxt) - len(nxt.lstrip(" "))
                if n_strip and not n_strip.startswith("#"):
                    if n_strip.startswith("- ") and n_ind >= sec_indent:
                        item_indent = n_ind
                        val = n_strip[2:].strip().strip('"').strip("'")
                        if val == target_val:
                            present = True
                    elif n_ind <= sec_indent:
                        break
                block.append(nxt)
                i += 1
            out.extend(block)
            if not present:
                out.append(f"{' ' * item_indent}- {target_val}\n")
            continue
        out.append(line)
        i += 1
    return out


def _ensure_export_support_in_config(config_path: Path, profile_dir: Path) -> None:
    """Idempotently enable tuik_ops toolset & cache/exports media dir in an existing config.yaml."""
    (profile_dir / "cache" / "exports").mkdir(parents=True, exist_ok=True)
    if not config_path.is_file():
        return
    try:
        orig = config_path.read_text(encoding="utf-8")
    except OSError:
        return
    lines = orig.splitlines(keepends=True)
    if any(ln.strip() in ("toolsets:", "toolsets: []") for ln in lines):
        lines = _ensure_yaml_list_entry(lines, "toolsets", "tuik_ops")
    for plat in ("cli", "telegram", "slack"):
        lines = _ensure_yaml_list_entry(lines, plat, "tuik_ops", nested_under="platform_toolsets")
    export_dir = str((profile_dir / "cache" / "exports").resolve())
    if any(ln.strip() in ("media_delivery_allow_dirs:", "media_delivery_allow_dirs: []") for ln in lines):
        lines = _ensure_yaml_list_entry(lines, "media_delivery_allow_dirs", export_dir, nested_under="gateway")
    elif any(ln.strip() == "gateway:" for ln in lines):
        new_lines: list[str] = []
        inserted = False
        for ln in lines:
            new_lines.append(ln)
            if not inserted and ln.strip() == "gateway:" and not ln.startswith(" "):
                new_lines.append(f"  media_delivery_allow_dirs:\n    - {export_dir}\n")
                inserted = True
        lines = new_lines
    else:
        if lines and not lines[-1].endswith("\n"):
            lines[-1] = lines[-1] + "\n"
        lines.append(f"gateway:\n  media_delivery_allow_dirs:\n    - {export_dir}\n")
    updated = "".join(lines)
    if updated != orig:
        config_path.write_text(updated, encoding="utf-8")


def upgrade_isolated_profile(
    *,
    catalog_dir: Path,
    agent: dict[str, Any],
    home_dir: Path,
    dry_run: bool,
    write_files: bool,
    fmt: dict[str, Any],
) -> Path:
    """Refresh templates, hooks, plugins, and skills in place without touching user data."""
    slug = agent["slug"]
    if slug == "default":
        raise ValueError("Refusing to upgrade the default profile.")

    src_agent_dir = catalog_dir / agent["path"]
    if not src_agent_dir.is_dir():
        raise FileNotFoundError(f"Agent template folder missing: {src_agent_dir}")

    profile_dir = home_dir / ".hermes" / "profiles" / slug
    if not profile_dir.is_dir():
        print(fmt["red"](f"\n  {agent['title']} is not installed on this machine yet."), file=sys.stderr)
        print("  Run the standard setup first (without --upgrade) to install it.", file=sys.stderr)
        raise SystemExit(2)

    if not write_files:
        print(fmt["dim"](f"  [preview] Would update {agent['title']} while keeping your keys, settings, and history safe."))
        return profile_dir

    replaced_top, replaced_nested = _sync_catalog_managed_dirs(src_agent_dir, profile_dir)
    _copy_remaining_upgrade_files(src_agent_dir, profile_dir, replaced_top, replaced_nested)
    _sync_shared_plugins(catalog_dir, agent, profile_dir, atomic=True)
    hydrate_profile_placeholders(profile_dir, home_dir, skip_rel_paths=UPGRADE_PROTECTED_FILES, skip_dirs=UPGRADE_PROTECTED_DIRS)
    _ensure_export_support_in_config(profile_dir / "config.yaml", profile_dir)
    _chmod_profile_executables(profile_dir)

    env_file = profile_dir / ".env"
    if env_file.is_file() and (env_file.stat().st_mode & 0o777) != 0o600:
        os.chmod(env_file, 0o600)

    tag = "[preview] Updated" if dry_run else "Updated"
    print(fmt["green"](f"  {fmt['ok_sym']} {tag} {agent['title']}. Your keys, settings, and history were kept safe."))
    return profile_dir


def _copy_agent_templates(src_agent_dir: Path, profile_dir: Path) -> None:
    for root_str, _, filenames in os.walk(src_agent_dir):
        root_path = Path(root_str)
        dest_root = profile_dir / root_path.relative_to(src_agent_dir)
        dest_root.mkdir(parents=True, exist_ok=True)
        for fname in filenames:
            shutil.copy2(root_path / fname, dest_root / fname)


def _initialize_profile_configs(profile_dir: Path, home_dir: Path, lang: str) -> None:
    cfg_example = profile_dir / "config.example.yaml"
    cfg_live = profile_dir / "config.yaml"
    if cfg_example.is_file():
        shutil.copy2(cfg_example, cfg_live)
        os.chmod(cfg_live, 0o600)

    cron_example = profile_dir / "cron" / "jobs.example.json"
    cron_live = profile_dir / "cron" / "jobs.json"
    if cron_example.is_file() and not cron_live.is_file():
        shutil.copy2(cron_example, cron_live)

    hydrate_profile_placeholders(profile_dir, home_dir)
    for sub in ("workspace/exports", "cache/exports", "cache/images", "cache/audio", "audio_cache", "image_cache"):
        (profile_dir / sub).mkdir(parents=True, exist_ok=True)
    _chmod_profile_executables(profile_dir)
    write_env_atomic(profile_dir / ".env", {"TUIK_AGENT_LANG": lang}, template_path=profile_dir / ".env.example")


def _record_initial_setup_state(profile_dir: Path, home_dir: Path, agent: dict[str, Any], lang: str) -> None:
    agent_channels = list(agent.get("channels") or [])
    initial_milestones = ("language", "engine", "files") if find_hermes_binary(home_dir) else ("language", "files")
    _mark_setup_steps(
        profile_dir,
        initial_milestones,
        slug=agent["slug"],
        lang=lang,
        channels=agent_channels if len(agent_channels) == 1 else [],
        status="in_progress",
    )


def stage_isolated_profile(
    *,
    catalog_dir: Path,
    agent: dict[str, Any],
    home_dir: Path,
    lang: str,
    dry_run: bool,
    write_files: bool,
    fmt: dict[str, Any],
) -> Path:
    """Copy template files + shared plugins into an isolated agent directory."""
    slug = agent["slug"]
    if slug == "default":
        raise ValueError("Refusing to write to the default profile.")

    src_agent_dir = catalog_dir / agent["path"]
    if not src_agent_dir.is_dir():
        raise FileNotFoundError(f"Agent template folder missing: {src_agent_dir}")

    profile_dir = home_dir / ".hermes" / "profiles" / slug
    if not write_files:
        print(fmt["dim"](f"  [preview] Would set up {agent['title']} in its own private space."))
        return profile_dir

    if (profile_dir / "config.yaml").is_file():
        backup_dir = profile_dir / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(profile_dir / "config.yaml", backup_dir / f"config.yaml.{time.strftime('%Y%m%d-%H%M%S')}.bak")

    profile_dir.mkdir(parents=True, exist_ok=True)
    _copy_agent_templates(src_agent_dir, profile_dir)
    _sync_shared_plugins(catalog_dir, agent, profile_dir, atomic=False)
    _initialize_profile_configs(profile_dir, home_dir, lang)

    if not dry_run:
        _record_initial_setup_state(profile_dir, home_dir, agent, lang)

    msg = f"[preview] Set up {agent['title']} in its own private space." if dry_run else f"{agent['title']} is set up in its own private space."
    print(fmt["green"](f"  {fmt['ok_sym']} {msg}"))
    return profile_dir
