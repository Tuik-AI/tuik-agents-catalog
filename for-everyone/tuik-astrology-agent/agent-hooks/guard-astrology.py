#!/usr/bin/env python3
"""Fail-closed pre_tool_call security guard for tuik-astrology-agent (Celeste).

Standalone stdlib-only subprocess: reads one JSON payload on stdin and prints
``{"decision": "allow"|"block"}``.
"""

from __future__ import annotations

import ipaddress
import json
from pathlib import Path
import re
import socket
import sys
from typing import Any
from urllib.parse import urlparse

PROFILE_DIR = Path(__file__).resolve().parents[1]
CRON_JOBS_FILE = PROFILE_DIR / "cron" / "jobs.json"
MAX_USER_CRONS = 10
MAX_TOOL_CALL_DEPTH = 3

ALLOWED_TOOLS = {
    "tuik_export_file",
    # Custom Celeste astro-tools
    "astro_manage_profile",
    "astro_natal_chart",
    "astro_sky_and_transits",
    "astro_yearly_forecast",
    "astro_synastry",
    "astro_lunar_calendar",
    "astro_electional_windows",
    "astro_live_sources",
    "astro_render_wheel",
    # Approved media, web, memory, skills, and scheduled briefing tools (NO terminal, NO file I/O, NO TTS)
    "image_generate",
    "vision_analyze",
    "web_search",
    "web_extract",
    "skills_list",
    "skill_view",
    "memory",
    "cronjob_manage",
    "cronjob",
    "schedule_cronjob",
    "remove_cronjob",
    "tool_search",
    "tool_describe",
    "tool_call",
}

ALLOWED_SKILLS = {
    "onboarding-and-profiles",
    "zodiac-signs-guide",
    "natal-chart",
    "transits-and-horoscope",
    "yearly-forecast",
    "synastry-and-compatibility",
    "lunar-cycles-and-eclipses",
    "electional-timing",
    "astrology-news-and-briefings",
    "astrological-illustration",
}

CRON_TOOLS = {"cronjob_manage", "cronjob", "schedule_cronjob", "remove_cronjob"}
ALLOWED_CRON_DELIVER = {"origin", "telegram"}
FORBIDDEN_CRON_KEYS = {
    "script",
    "monitor_script",
    "monitor",
    "monitor_url",
    "workdir",
    "enabled_toolsets",
    "model",
    "provider",
    "base_url",
    "context_from",
    "attach_to_session",
    "no_agent",
}

SENSITIVE_PATH_RE = re.compile(
    r"(?:/etc/passwd|/etc/shadow|(?:^|[\s\"'=:,;({\[])/etc/|"
    r"(?:~|/(?:root|home/[^/\s\"']+))/\.(?:hermes|ssh|aws|gnupg)|"
    r"/proc/self|\.env\b|config\.yaml\b|SOUL\.md\b|"
    r"auth\.json\b|state\.db\b|astro\.db\b|guard-astrology\.py\b|guard-celeste\.py\b|\.\./|\.\.\\)",
    re.IGNORECASE,
)

_SAFE_IMAGE_ROOTS = tuple(
    (PROFILE_DIR / sub).resolve()
    for sub in ("image_cache", "cache/images", "cache/generated/images", "cache/vision")
)
_SAFE_MEDIA_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})
_DATA_IMAGE_RE = re.compile(
    r"^data:image/(?:png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=\s]+$",
    re.IGNORECASE,
)

_NAT64_PREFIX = ipaddress.ip_network("64:ff9b::/96")
_NAT64_LOCAL_PREFIX = ipaddress.ip_network("64:ff9b:1::/48")
_BLOCKED_NETWORKS = tuple(
    ipaddress.ip_network(cidr)
    for cidr in (
        "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8",
        "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16", "224.0.0.0/4",
        "240.0.0.0/4", "::/128", "::1/128", "fc00::/7", "fe80::/10", "ff00::/8",
    )
)
_BLOCKED_HOST_SUFFIXES = (".local", ".internal", ".localhost", ".home.arpa", ".svc", ".cluster.local")


def _deny(reason: str) -> None:
    print(json.dumps({"decision": "block", "reason": reason}))
    raise SystemExit(2)


def _allow() -> None:
    print(json.dumps({"decision": "allow"}))
    raise SystemExit(0)


def _is_blocked_ipv6(ip: ipaddress.IPv6Address) -> bool:
    if ip in _NAT64_LOCAL_PREFIX:
        return True
    embedded: list[ipaddress.IPv4Address] = []
    if ip.ipv4_mapped is not None:
        embedded.append(ip.ipv4_mapped)
    if ip.sixtofour is not None:
        embedded.append(ip.sixtofour)
    if ip.teredo is not None:
        embedded.extend(ip.teredo)
    if ip in _NAT64_PREFIX:
        embedded.append(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
    return any(_is_blocked_address(addr) for addr in embedded)


def _is_blocked_address(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and _is_blocked_ipv6(ip):
        return True
    if (
        ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_multicast
        or ip.is_reserved or ip.is_unspecified or not ip.is_global
    ):
        return True
    return any(ip.version == net.version and ip in net for net in _BLOCKED_NETWORKS)


def _resolved_addresses(host: str) -> set[Any] | str:
    bare_host = host.split("%", 1)[0]
    try:
        return {ipaddress.ip_address(bare_host)}
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(bare_host, None)
    except Exception:
        return "Could not resolve hostname."
    addresses: set[Any] = set()
    for info in infos:
        addr = str(info[4][0]).split("%", 1)[0]
        try:
            addresses.add(ipaddress.ip_address(addr))
        except ValueError:
            return "Hostname resolved to an invalid address."
    return addresses or "Could not resolve hostname."


def _validate_public_url(raw: str) -> str | None:
    url = str(raw or "").strip()
    if not url:
        return "URL cannot be empty."
    try:
        parsed = urlparse(url)
    except ValueError:
        return "URL could not be parsed."
    if parsed.scheme not in {"http", "https"}:
        return "Only http and https URLs are permitted."
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or host in {"localhost", "metadata.google.internal"} or any(host.endswith(suf) for suf in _BLOCKED_HOST_SUFFIXES):
        return "Private or internal URLs are not permitted."
    addresses = _resolved_addresses(host)
    if isinstance(addresses, str):
        return addresses
    if any(_is_blocked_address(addr) for addr in addresses):
        return "Private or internal URLs are not permitted."
    return None


def _is_under_roots(raw_path: str, roots: tuple[Path, ...]) -> bool:
    if not raw_path or "\x00" in raw_path or ".." in raw_path.replace("\\", "/").split("/"):
        return False
    p = Path(raw_path)
    if not p.is_absolute():
        return False
    try:
        resolved = p.resolve()
    except OSError:
        return False
    return any(resolved.is_relative_to(root) for root in roots)


def _validate_media_ref(raw_ref: Any, *, err_label: str) -> str | None:
    if not isinstance(raw_ref, str):
        return f"{err_label} must be a string."
    s = raw_ref.strip()
    if not s or _DATA_IMAGE_RE.match(s):
        return None
    if s.startswith(("http://", "https://")):
        return _validate_public_url(s)
    if not _is_under_roots(s, _SAFE_IMAGE_ROOTS) or Path(s).suffix.lower() not in _SAFE_MEDIA_EXTS:
        return f"{err_label} is outside the allowed assistant cache folders."
    return None


def _check_media_paths(args: dict[str, Any], *, require_target: bool = False) -> str | None:
    found = 0
    for key in ("image_url", "image_path", "path", "url", "file_path", "output_path"):
        val = args.get(key)
        if val in (None, ""):
            continue
        found += 1
        err = _validate_media_ref(val, err_label="Media path")
        if err:
            return err
    for list_key in ("reference_images", "images"):
        refs = args.get(list_key)
        if refs is None:
            continue
        if not isinstance(refs, list):
            return f"Parameter '{list_key}' must be a list."
        for ref in refs:
            found += 1
            err = _validate_media_ref(ref, err_label="Reference image path")
            if err:
                return err
    if require_target and found == 0:
        return "vision_analyze requires a valid image_url or image path."
    return None


def _check_web_extract(args: dict[str, Any]) -> str | None:
    urls: list[str] = []
    if args.get("url") not in (None, ""):
        if not isinstance(args["url"], str):
            return "web_extract url must be a string."
        urls.append(args["url"])
    raw_urls = args.get("urls")
    if raw_urls is not None:
        if not isinstance(raw_urls, list):
            return "web_extract urls must be a list."
        for u in raw_urls:
            if not isinstance(u, str):
                return "web_extract URLs must be strings."
            urls.append(u)
    if not urls:
        return "web_extract requires at least one public URL."
    for u in urls:
        err = _validate_public_url(u)
        if err:
            return err
    return None


def _check_skill_view(args: dict[str, Any]) -> str | None:
    skill = str(args.get("name") or args.get("skill") or "").strip().lower()
    if not skill or "/" in skill or "\\" in skill or ".." in skill or skill not in ALLOWED_SKILLS:
        return f"Skill '{skill}' is not permitted in Celeste."
    rel_file = str(args.get("file_path") or args.get("file") or "").strip()
    if rel_file:
        norm = rel_file.replace("\\", "/")
        if "\x00" in norm or norm.startswith("/") or ".." in norm.split("/"):
            return "Invalid skill file_path."
    return None


def _load_cron_jobs() -> list[dict[str, Any]] | None:
    if not CRON_JOBS_FILE.exists():
        return []
    try:
        data = json.loads(CRON_JOBS_FILE.read_text(encoding="utf-8"))
        jobs = data.get("jobs", []) if isinstance(data, dict) else None
    except Exception:
        return None
    if not isinstance(jobs, list):
        return None
    return [j for j in jobs if isinstance(j, dict)]


def _is_target_cron_already_active(jobs: list[dict[str, Any]], args: dict[str, Any]) -> bool:
    target_id = str(args.get("job_id") or args.get("id") or "").strip()
    target_name = str(args.get("name") or "").strip().lower()
    if not target_id and not target_name:
        return False
    for job in jobs:
        if target_id and str(job.get("id") or "").strip() == target_id:
            return job.get("enabled", True) is not False
        if target_name and str(job.get("name") or "").strip().lower() == target_name:
            return job.get("enabled", True) is not False
    return False


def _check_cronjob(tool_name: str, args: dict[str, Any]) -> str | None:
    for bad_key in FORBIDDEN_CRON_KEYS:
        if bad_key in args and args.get(bad_key) not in (None, "", []):
            return f"Parameter '{bad_key}' is not permitted on scheduled briefings."
    for deliver_key in ("deliver", "failure_deliver"):
        raw_deliver = args.get(deliver_key)
        if raw_deliver not in (None, "") and str(raw_deliver).strip().lower() not in ALLOWED_CRON_DELIVER:
            return f"Delivery target '{raw_deliver}' is not permitted on scheduled briefings."
    action = "remove" if tool_name == "remove_cronjob" else str(args.get("action") or "create").strip().lower()
    enabling = action in {"create", "add", "schedule", "resume", "enable", "unpause"} or (
        action == "update" and args.get("enabled") is True
    )
    if not enabling:
        return None
    jobs = _load_cron_jobs()
    if jobs is None:
        return "Could not verify active briefing limit."
    active = sum(
        1 for j in jobs
        if j.get("enabled", True) is not False and not str(j.get("name", "")).startswith("system_")
    )
    if active < MAX_USER_CRONS:
        return None
    if action in {"resume", "enable", "unpause", "update"} and _is_target_cron_already_active(jobs, args):
        return None
    return f"Maximum of {MAX_USER_CRONS} active scheduled briefings reached."


_SCOPED_PATH_KEYS = {
    "vision_analyze": frozenset({"image_url", "image_path", "path", "url", "file_path", "images"}),
    "image_generate": frozenset({"output_path", "reference_images", "images"}),
}


def _check_tool_specific(tool_name: str, args: dict[str, Any]) -> str | None:
    if tool_name == "astro_manage_profile" and str(args.get("action") or "").strip().lower() == "delete" and args.get("confirmed") is not True:
        return "Deleting a saved profile requires confirmed=true after explicit user confirmation."
    if tool_name == "vision_analyze":
        return _check_media_paths(args, require_target=True)
    if tool_name == "image_generate":
        return _check_media_paths(args, require_target=False)
    if tool_name == "web_extract":
        return _check_web_extract(args)
    if tool_name == "skill_view":
        return _check_skill_view(args)
    if tool_name in CRON_TOOLS:
        return _check_cronjob(tool_name, args)
    return None


def _validate_single_call(tool_name: str, args: dict[str, Any]) -> str | None:
    if tool_name not in ALLOWED_TOOLS:
        return f"Tool '{tool_name}' is not permitted in Celeste."
    err = _check_tool_specific(tool_name, args)
    if err:
        return err
    skip_keys = _SCOPED_PATH_KEYS.get(tool_name)
    scan_args = {k: v for k, v in args.items() if k not in skip_keys} if skip_keys else args
    if SENSITIVE_PATH_RE.search(json.dumps(scan_args, ensure_ascii=False)):
        return "Access to internal configuration or system files is not permitted."
    return None


def _parse_sub_args(item: dict[str, Any]) -> dict[str, Any] | None:
    sub_args = item.get("arguments") or item.get("tool_input") or item.get("args") or {}
    if isinstance(sub_args, str):
        try:
            sub_args = json.loads(sub_args)
        except Exception:
            return None
    return sub_args if isinstance(sub_args, dict) else None


def _validate_call(tool_name: str, args: dict[str, Any], depth: int = 0) -> str | None:
    if tool_name != "tool_call":
        return _validate_single_call(tool_name, args)
    if depth >= MAX_TOOL_CALL_DEPTH:
        return "Nested tool_call batches are too deep."
    calls = args.get("calls")
    if not isinstance(calls, list) or not calls:
        return "tool_call requires a non-empty calls list."
    for item in calls:
        if not isinstance(item, dict):
            return "Invalid entry in tool_call.calls."
        sub_name = str(item.get("name") or "").strip()
        if not sub_name:
            return "Every tool_call entry must name a tool."
        sub_args = _parse_sub_args(item)
        if sub_args is None:
            return f"Malformed arguments for tool_call entry '{sub_name}'."
        error = _validate_call(sub_name, sub_args, depth + 1)
        if error:
            return error
    return None


def _parse_payload(raw: str) -> tuple[str, dict[str, Any]]:
    payload = json.loads(raw) if raw.strip() else {}
    if not isinstance(payload, dict):
        raise ValueError("payload must be an object")
    tool_name = str(payload.get("tool_name") or payload.get("name") or "").strip()
    args = (
        payload.get("tool_input")
        or payload.get("arguments")
        or payload.get("tool_args")
        or payload.get("input")
        or payload.get("args")
        or {}
    )
    if isinstance(args, str):
        args = json.loads(args) if args.strip() else {}
    if not isinstance(args, dict):
        raise ValueError("tool arguments must be an object")
    return tool_name, args


def main() -> None:
    try:
        tool_name, args = _parse_payload(sys.stdin.read())
    except Exception:
        _deny("Malformed hook input.")
        return
    error = _validate_call(tool_name, args)
    if error:
        _deny(error)
        return
    _allow()


if __name__ == "__main__":
    main()
