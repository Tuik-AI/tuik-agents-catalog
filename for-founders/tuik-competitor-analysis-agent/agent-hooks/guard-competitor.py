#!/usr/bin/env python3
"""Fail-closed pre_tool_call security guard for competitor-analysis-agent.

Runs as a standalone subprocess: reads one JSON payload on stdin and prints a
``{"decision": "allow"|"block"}`` line. Everything here must stay dependency-free
(standard library only) so the guard works even when the agent's venv is broken.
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
MAX_USER_CRONS = 5
MAX_TOOL_CALL_DEPTH = 3

ALLOWED_TOOLS = {
    "competitor_brand_focus",
    "competitor_discover",
    "competitor_analyze_website",
    "competitor_social_and_channels",
    "competitor_fetch_reviews",
    "competitor_render_matrix",
    "skill_view",
    "web_search",
    "web_extract",
    "vision_analyze",
    "session_search",
    "cronjob_manage",
    "cronjob",
    "schedule_cronjob",
    "remove_cronjob",
    "tool_search",
    "tool_describe",
    "tool_call",
}

CRON_TOOLS = {"cronjob_manage", "cronjob", "schedule_cronjob"}

ALLOWED_SKILLS = {
    "brand-setup-and-discovery",
    "competitor-product-pricing-tech",
    "competitor-marketing-social-brand",
    "competitor-reviews-sentiment",
    "competitor-swot-positioning",
}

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
    r"(?:/etc/passwd|/etc/shadow|(?:^|[\s\"'=:,;({\[])/etc/|/(?:root|home/[^/\s]+)/\.(?:hermes|ssh)|"
    r"/home/[^/\s\"']+/\.hermes|/proc/self|\.env\b|config\.yaml\b|SOUL\.md\b|"
    r"guard-competitor\.py\b|brands_state\.json\b|\.\./|\.\.\\)",
    re.IGNORECASE,
)

# On search queries, allow legitimate DevOps competitor searches mentioning ".env" or "config.yaml"
# while keeping all host paths, internal profile files, and traversal strictly blocked.
SEARCH_TOOLS = {"web_search", "session_search", "competitor_discover"}
SEARCH_SENSITIVE_PATH_RE = re.compile(
    r"(?:/etc/passwd|/etc/shadow|(?:^|[\s\"'=:,;({\[])/etc/|/(?:root|home/[^/\s]+)/\.(?:hermes|ssh)|"
    r"/home/[^/\s\"']+/\.hermes|/proc/self|SOUL\.md\b|guard-competitor\.py\b|"
    r"brands_state\.json\b|\.\./|\.\.\\)",
    re.IGNORECASE,
)

_SAFE_IMAGE_ROOTS = tuple(
    (PROFILE_DIR / sub).resolve()
    for sub in (
        "workspace/charts",
        "workspace/exports",
        "image_cache",
        "cache/images",
        "cache/generated",
        "cache/vision",
        "cache/documents",
    )
)
_SAFE_IMAGE_EXTS = frozenset({
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tiff", ".tif", ".avif", ".heic", ".pdf",
})
_DATA_IMAGE_RE = re.compile(r"^data:image/(?:png|jpeg|jpg|webp|gif|avif);base64,[A-Za-z0-9+/=\s]+$", re.IGNORECASE)

_NAT64_PREFIX = ipaddress.ip_network("64:ff9b::/96")
_NAT64_LOCAL_PREFIX = ipaddress.ip_network("64:ff9b:1::/48")

_BLOCKED_NETWORKS = tuple(
    ipaddress.ip_network(cidr)
    for cidr in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "224.0.0.0/4",
        "240.0.0.0/4",
        "::/128",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
        "ff00::/8",
    )
)
_BLOCKED_HOST_SUFFIXES = (".local", ".internal", ".localhost", ".home.arpa", ".svc", ".cluster.local")

BULK_TARGETS = {"", "all", "*", "everything", "all brands", "all competitors"}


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


def _is_non_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or not ip.is_global
    )


def _is_blocked_address(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and _is_blocked_ipv6(ip):
        return True
    if _is_non_public_ip(ip):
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
        return "host could not be resolved"
    addresses: set[Any] = set()
    for info in infos:
        literal = str(info[4][0]).split("%", 1)[0]
        try:
            addresses.add(ipaddress.ip_address(literal))
        except ValueError:
            return "host resolved to an invalid address"
    return addresses or "host could not be resolved"


def validate_public_http_url(raw_url: str) -> str | None:
    """Return the rejection reason when *raw_url* is not a public http(s) URL, else ``None``."""
    try:
        parsed = urlparse((raw_url or "").strip())
        host = (parsed.hostname or "").strip().lower()
        scheme = parsed.scheme
    except Exception:
        return "URL could not be parsed"
    if scheme not in {"http", "https"}:
        return "only http:// and https:// URLs are allowed"
    if not host:
        return "URL is missing a host"
    if host == "localhost" or host.endswith(_BLOCKED_HOST_SUFFIXES):
        return "local and internal hostnames are not allowed"
    addresses = _resolved_addresses(host)
    if isinstance(addresses, str):
        return addresses
    if any(_is_blocked_address(addr) for addr in addresses):
        return "only public internet addresses are allowed"
    return None


def _load_cron_jobs() -> list[dict[str, Any]] | None:
    """Saved cron job records; ``None`` when ``jobs.json`` exists but is unreadable (fail closed)."""
    if not CRON_JOBS_FILE.exists():
        return []
    try:
        data = json.loads(CRON_JOBS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    jobs = data.get("jobs", [])
    if not isinstance(jobs, list):
        return None
    return [job for job in jobs if isinstance(job, dict)]


def _count_active_user_crons() -> int | None:
    """Active user briefings; ``None`` when ``jobs.json`` exists but is unreadable (fail closed)."""
    jobs = _load_cron_jobs()
    if jobs is None:
        return None
    return sum(
        1
        for job in jobs
        if job.get("enabled", True) is not False and not str(job.get("name", "")).startswith("system_")
    )


def _is_target_cron_already_active(args: dict[str, Any]) -> bool:
    """True only when the target job already exists and is currently enabled."""
    jobs = _load_cron_jobs()
    if not jobs:
        return False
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


def _check_brand_focus(args: dict[str, Any]) -> str | None:
    action = str(args.get("action") or "get").strip().lower()
    if action not in {"remove_brand", "remove_competitor"}:
        return None
    if args.get("confirmed") is not True:
        return (
            "Deleting a saved brand or competitor requires asking the user first and "
            "receiving explicit confirmation in a separate follow-up reply (confirmed=true)."
        )
    ref = str(
        args.get("brand_name")
        or args.get("brand_domain")
        or args.get("competitor_name")
        or args.get("competitor_domain")
        or args.get("replace_slot")
        or ""
    ).strip().lower()
    if ref in BULK_TARGETS:
        return "Specify a single brand or competitor to remove; bulk wipes are not permitted."
    return None


def _check_skill_view(args: dict[str, Any]) -> str | None:
    skill_name = str(args.get("name") or "").strip()
    if skill_name not in ALLOWED_SKILLS:
        return f"Skill '{skill_name}' is not available. Allowed skills: {', '.join(sorted(ALLOWED_SKILLS))}."
    raw_fp = str(args.get("file_path") or "").strip()
    if raw_fp and (raw_fp.startswith("/") or "\\" in raw_fp or "\x00" in raw_fp or ".." in Path(raw_fp).parts):
        return "Invalid skill file_path."
    return None


def _check_web_extract(args: dict[str, Any]) -> str | None:
    urls = args.get("urls") or []
    if not isinstance(urls, list) or not urls:
        return "web_extract requires a non-empty list of public URLs."
    for url in urls:
        if not isinstance(url, str):
            return "web_extract URLs must be strings."
        reason = validate_public_http_url(url)
        if reason:
            return f"URL '{url}' is not a valid public HTTP/HTTPS address ({reason})."
    return None


def _check_analyze_website(args: dict[str, Any]) -> str | None:
    raw = str(args.get("competitor_domain") or "").strip()
    if not raw:
        return None
    target = raw if raw.startswith(("http://", "https://")) else f"https://{raw}"
    reason = validate_public_http_url(target)
    if reason:
        return f"competitor_domain '{raw}' is not a public website ({reason})."
    return None


def _validate_image_ref(ref_s: str, *, allow_data_url: bool = False) -> str | None:
    """Validate an image URL or local file path (public HTTP(S), optional image data URL, or safe profile cache)."""
    s = (ref_s or "").strip()
    if not s or "\x00" in s:
        return "Image reference is empty or invalid."
    low = s.lower()
    if allow_data_url and low.startswith("data:"):
        if _DATA_IMAGE_RE.match(s):
            return None
        return "Only base64-encoded image data URLs (png/jpeg/webp/gif/avif) are allowed."
    if low.startswith(("http://", "https://")):
        reason = validate_public_http_url(s)
        if reason:
            return f"Image URL '{s}' is not public ({reason})."
        return None
    if "://" in s:
        return "Only public http(s) URLs or allowed local image cache paths are permitted."
    if ".." in s.replace("\\", "/").split("/"):
        return "Path traversal in image path is not permitted."
    p = Path(s)
    if not p.is_absolute():
        return "Local image paths must be absolute paths within the competitor media cache."
    if p.suffix.lower() not in _SAFE_IMAGE_EXTS:
        return "Local file is not an allowed image format."
    try:
        resolved = p.resolve()
    except OSError:
        return "Image path could not be resolved."
    for root in _SAFE_IMAGE_ROOTS:
        try:
            resolved.relative_to(root)
            return None
        except ValueError:
            continue
    return "Images must be public URLs or files inside the competitor media cache."


def _check_image_generate(args: dict[str, Any]) -> str | None:
    ref_imgs = args.get("reference_images") or []
    if isinstance(ref_imgs, str):
        ref_imgs = [ref_imgs]
    for ref in ref_imgs if isinstance(ref_imgs, list) else []:
        if not isinstance(ref, str) or not ref.strip():
            continue
        reason = _validate_image_ref(ref, allow_data_url=False)
        if reason:
            return reason
    return None


def _check_vision_analyze(args: dict[str, Any]) -> str | None:
    raw_targets: list[str] = []
    for key in ("image_url", "image_path", "path", "url", "file_path"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            raw_targets.append(val.strip())
    images = args.get("images")
    if isinstance(images, list):
        for item in images:
            if isinstance(item, str) and item.strip():
                raw_targets.append(item.strip())
            else:
                return "vision_analyze image entries must be non-empty strings."
    if not raw_targets:
        return "vision_analyze requires a valid image_url."
    for target in raw_targets:
        reason = _validate_image_ref(target, allow_data_url=True)
        if reason:
            return reason
    return None


def _check_cron_cap(action: str, args: dict[str, Any]) -> str | None:
    needs_cap_check = (
        action in {"create", "add", "schedule", "resume", "enable", "unpause"}
        or (action == "update" and args.get("enabled") is True)
    )
    if not needs_cap_check:
        return None
    active = _count_active_user_crons()
    if active is None:
        return "The saved briefing list is unreadable, so briefings cannot be activated until it is fixed."
    if active < MAX_USER_CRONS:
        return None
    already_active = action in {"resume", "enable", "unpause", "update"} and _is_target_cron_already_active(args)
    if already_active:
        return None
    return f"You already have the maximum of {MAX_USER_CRONS} active competitor briefings."


def _check_cron_delivery(action: str, args: dict[str, Any]) -> str | None:
    has_deliver = "deliver" in args and args.get("deliver") not in (None, "")
    if action in {"create", "add", "schedule"} or has_deliver:
        deliver = str(args.get("deliver") or "origin").strip().lower()
        if deliver not in {"origin", "telegram"}:
            return "Scheduled briefings must deliver to 'origin' (this chat)."
    if "failure_deliver" in args and args.get("failure_deliver") not in (None, ""):
        failure_deliver = str(args.get("failure_deliver") or "").strip().lower()
        if failure_deliver not in {"origin", "telegram", "local"}:
            return "Scheduled briefing failure notices must deliver to 'origin' or 'local'."
    return None


def _check_cronjob(args: dict[str, Any]) -> str | None:
    for bad_key in FORBIDDEN_CRON_KEYS:
        if bad_key in args and args.get(bad_key) not in (None, "", []):
            return f"Parameter '{bad_key}' is not permitted on scheduled briefings."
    action = str(args.get("action") or "create").strip().lower()
    return _check_cron_cap(action, args) or _check_cron_delivery(action, args)


_IMAGE_REF_ARG_KEYS_BY_TOOL = {
    "vision_analyze": frozenset({"image_url", "image_path", "path", "url", "file_path", "images"}),
}


def _validate_single_call(tool_name: str, args: dict[str, Any]) -> str | None:
    if tool_name not in ALLOWED_TOOLS:
        return f"Tool '{tool_name}' is not permitted in Competitor Analysis Assistant."
    # Image path/URL args on vision_analyze and image_generate are strictly allow-listed
    # by _validate_image_ref (which allows ONLY this profile's safe image cache/charts roots),
    # so exclude only those verified keys from the raw profile-home substring check.
    skip_keys = _IMAGE_REF_ARG_KEYS_BY_TOOL.get(tool_name)
    scan_args = {k: v for k, v in args.items() if k not in skip_keys} if skip_keys else args
    path_re = SEARCH_SENSITIVE_PATH_RE if tool_name in SEARCH_TOOLS else SENSITIVE_PATH_RE
    if path_re.search(json.dumps(scan_args, ensure_ascii=False)):
        return "Access to internal configuration or system files is not permitted."
    if tool_name == "competitor_brand_focus":
        return _check_brand_focus(args)
    if tool_name == "skill_view":
        return _check_skill_view(args)
    if tool_name == "web_extract":
        return _check_web_extract(args)
    if tool_name == "competitor_analyze_website":
        return _check_analyze_website(args)
    if tool_name == "vision_analyze":
        return _check_vision_analyze(args)
    if tool_name in CRON_TOOLS:
        return _check_cronjob(args)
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
    """Validate one call, recursing into ``tool_call`` batches so nesting can't bypass checks."""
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
        try:
            args = json.loads(args)
        except Exception:
            args = {}
    return tool_name, args if isinstance(args, dict) else {}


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
