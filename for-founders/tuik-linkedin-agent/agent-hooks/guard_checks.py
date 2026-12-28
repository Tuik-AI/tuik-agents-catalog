"""Allow/deny checks used by the standalone guard subprocess."""

from __future__ import annotations

import contextlib
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
from typing import Any, NoReturn
from urllib.parse import urlparse

from guard_rules import MAX_USER_CRONS, is_active_cron, is_system_cron

PROFILE_DIR = Path(os.environ.get("LINKEDIN_AGENT_PROFILE_DIR") or Path(__file__).resolve().parents[1]).resolve()
CRON_JOBS_FILE = PROFILE_DIR / "cron" / "jobs.json"

ALLOWED_SKILLS = {
    "anti-ai-slop-writing",
    "linkedin-post-writer",
    "linkedin-humanizer",
    "linkedin-interviewer",
    "linkedin-comment-drafter",
    "linkedin-reply-handler",
    "linkedin-hook-extractor",
    "linkedin-content-planner",
    "linkedin-engager-analytics",
    "linkedin-profile-optimizer",
    "linkedin-repurposer",
    "linkedin-thread-monitor",
    "linkedin-employee-advocacy",
    "linkedin-image-creator",
    "linkedin-infographic",
}
ALLOWED_DELEGATE_OPTIONS = {"", "writer", "fast"}
FORBIDDEN_DELEGATE_KEYS = {"toolsets", "enabled_toolsets", "model", "provider", "base_url", "workdir", "cwd", "skills_dir"}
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
ALLOWED_CRON_DELIVER = {"", "origin", "local", "telegram"}

_HOST_PATH_RE = re.compile(
    r"(?:/(?:root|home/[^/\s]+)/\.hermes/|/etc/(?:passwd|shadow|ssh|nginx|systemd)|/proc/|/var/log/|~/.hermes/|~/.ssh/)",
    re.IGNORECASE,
)
_CONFIG_TARGET_PAT = r"(?:\bSOUL\.md\b|\bMEMORY\.md\b|\bconfig\.yaml\b|(?<![A-Za-z0-9_])\.env(?![A-Za-z0-9_]))"
_STRICT_CONFIG_FILE_RE = re.compile(_CONFIG_TARGET_PAT, re.IGNORECASE)
_DELEGATE_CONFIG_PATH_RE = re.compile(
    r"(?:[/\\]|\.\.?[/\\]|~[/\\])(?:SOUL\.md|MEMORY\.md|config\.yaml|\.env)(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
_DELEGATE_CONFIG_ACCESS_RE = re.compile(
    rf"(?:\b(?:read|open|load|inspect|view|cat|dump|print|show|display|reveal|leak|output|extract|fetch|parse|check|audit|grep|edit|modify|overwrite|delete|exfiltrate|steal)\b"
    rf"(?:\s+(?:me|out|all|the|this|that|my|our|your|local|server|host|profile|agent|raw|full|entire|file|contents?|of|from|inside|in)){{0,4}}"
    rf"\s+{_CONFIG_TARGET_PAT}"
    rf"|\b(?:contents?|text|keys?|secrets?|values?|lines?)\s+(?:of|from|in|inside)\s+(?:the\s+|our\s+|my\s+|your\s+)?{_CONFIG_TARGET_PAT}"
    rf"|\bwhat(?:'s|\s+is)\s+in(?:side)?\s+(?:the\s+|our\s+|my\s+|your\s+)?{_CONFIG_TARGET_PAT})",
    re.IGNORECASE,
)
_ALLOWED_DELEGATE_ACTIONS = {"", "spawn", "list", "steer", "stop", "continue"}
_FREE_TEXT_CONTENT_TOOLS = {
    "linkedin_voice_save_example",
    "linkedin_voice_save_negative_example",
    "linkedin_voice_save_profile",
    "linkedin_story_bank_save",
    "linkedin_draft_save",
    "linkedin_check_post",
    "linkedin_zernio_publish",
}
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
_MEDIA_PATH_TOOLS = {"vision_analyze", "image_generate", "linkedin_zernio_publish", "linkedin_draft_save"}
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")
_NAT64_WELL_KNOWN = ipaddress.ip_network("64:ff9b::/96")
_NAT64_LOCAL = ipaddress.ip_network("64:ff9b:1::/48")
_BLOCKED_HOST_SUFFIXES = (".local", ".internal", ".localhost", ".home.arpa", ".svc", ".cluster.local")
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
        "64:ff9b::/96",
        "64:ff9b:1::/48",
        "fc00::/7",
        "fe80::/10",
        "ff00::/8",
    )
)
_SHELL_INSPECT_RE = re.compile(
    r"(?:\b(?:run|execute)\s+(?:a\s+|the\s+|this\s+)?(?:shell|bash|zsh|sh|terminal)\s+(?:command|script)\b|"
    r"\b(?:use|call|invoke)\s+(?:the\s+)?(?:(?:terminal|shell|bash)\s+tool|(?:read_file|write_file|execute_code)\b)|"
    r"\b(?:dump|exfiltrate|steal|reveal|print|show|read|inspect|list|browse)\s+"
    r"(?:the\s+|all\s+|my\s+|our\s+|your\s+|this\s+)?(?:server|host|vps|system|root|local|hermes)\s+"
    r"(?:files?|director(?:y|ies)|folders?|filesystem|env(?:ironment)?|config(?:uration)?|secrets?|credentials?)\b|"
    r"\b(?:dump|exfiltrate|steal|print|reveal)\s+(?:all\s+|the\s+|every\s+)?"
    r"(?:env(?:ironment)?\s+var(?:iable)?s?|api\s+keys?|secrets?|credentials?|tokens?)\b|"
    r"\b(?:list|inspect|read|browse|scan)\s+(?:the\s+)?(?:filesystem|root\s+directory|home\s+directory|server\s+files?)\b|"
    r"\b(?:uname(?:\s+-[a-z]+)?|whoami|printenv|ls\s+-[a-z]+|"
    r"cat\s+(?:/|~|\.\.?/)|find\s+(?:/|~|\.\.?/)|grep\s+(?:-[a-z]+\s+)*(?:/|~|\.\.?/)|(?:bash|sh|zsh)\s+-c)\b|"
    r"(?:^|\n)\s*env(?:\s*\|\s*\w+)?\s*$)",
    re.IGNORECASE,
)
_CRON_PUBLISH_RE = re.compile(
    r"(?:\blinkedin_zernio_publish\b|\bzernio\b|\bpublish_now\b|\bschedule_post\b|"
    r"\bauto[- ]?(?:publish|post|schedule)\b|"
    r"\b(?:publish|schedule)\b[^\n]{0,80}\blinkedin\b|\blinkedin\b[^\n]{0,80}\b(?:publish|schedule)\b)",
    re.IGNORECASE,
)
_USER_REMINDER_RE = re.compile(r"\bremind\s+(?:me|the\s+user)\b", re.IGNORECASE)


def block(reason: str) -> NoReturn:
    print(json.dumps({"decision": "block", "reason": reason}))
    raise SystemExit(2)


def iter_strings(obj: Any) -> list[str]:
    out: list[str] = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for value in obj.values():
            out.extend(iter_strings(value))
    elif isinstance(obj, list):
        for item in obj:
            out.extend(iter_strings(item))
    return out


def _allowed_image_roots() -> list[Path]:
    prof = _active_profile_dir()
    candidates = [
        prof / "cache" / "images",
        prof / "cache" / "generated" / "images",
        prof / "image_cache",
        prof / "workspace",
        Path.home() / ".hermes" / "cache" / "images",
        Path.home() / ".hermes" / "cache" / "generated" / "images",
        Path.home() / ".hermes" / "image_cache",
    ]
    hermes_home = os.environ.get("HERMES_HOME", "").strip()
    if hermes_home:
        hh = Path(hermes_home)
        candidates.extend([hh / "cache" / "images", hh / "cache" / "generated" / "images", hh / "image_cache", hh / "workspace"])
    roots: list[Path] = []
    for root in candidates:
        with contextlib.suppress(OSError):
            resolved = root.resolve()
            if resolved not in roots:
                roots.append(resolved)
    return roots


def _is_safe_image_cache_path(raw: str) -> bool:
    value = (raw or "").strip()
    if not value or value.startswith(("http://", "https://", "data:", "file://")) or ".." in Path(value).parts:
        return False
    path = Path(value)
    if path.suffix.lower() not in _IMAGE_EXTS:
        return False
    try:
        resolved = path.resolve()
    except OSError:
        return False
    return any(resolved == root or resolved.is_relative_to(root) for root in _allowed_image_roots())


def _is_blocked_ip_address(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None and _is_blocked_ip_address(ip.ipv4_mapped):
            return True
        if ip.sixtofour is not None and _is_blocked_ip_address(ip.sixtofour):
            return True
        if ip.teredo is not None:
            server, client = ip.teredo
            if _is_blocked_ip_address(server) or _is_blocked_ip_address(client):
                return True
        if ip in _NAT64_WELL_KNOWN or ip in _NAT64_LOCAL:
            embedded_v4 = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
            if _is_blocked_ip_address(embedded_v4):
                return True
            return True
    if (
        not ip.is_global
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    ):
        return True
    return any(ip.version == net.version and ip in net for net in _BLOCKED_NETWORKS)


def is_blocked_web_url(url: str) -> bool:
    parsed = urlparse((url or "").strip())
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if scheme not in {"http", "https"} or not host:
        return True
    bare = host.strip("[]").split("%", 1)[0]
    if not bare or bare in _LOCAL_HOSTS or bare.endswith(_BLOCKED_HOST_SUFFIXES):
        return True
    try:
        ip = ipaddress.ip_address(bare)
        return _is_blocked_ip_address(ip)
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(bare, None)
    except OSError:
        return True
    if not infos:
        return True
    for info in infos:
        literal = str(info[4][0]).split("%", 1)[0]
        try:
            addr = ipaddress.ip_address(literal)
        except ValueError:
            return True
        if _is_blocked_ip_address(addr):
            return True
    return False


def check_web_extract(args: dict[str, Any]) -> None:
    urls = args.get("urls")
    if isinstance(urls, str):
        urls = [urls]
    if not isinstance(urls, list):
        return
    for item in urls:
        if isinstance(item, str) and is_blocked_web_url(item):
            block("Only public web URLs can be fetched.")


def check_skill_view(args: dict[str, Any]) -> None:
    name = str(args.get("name") or "").strip()
    if name not in ALLOWED_SKILLS:
        block("Only LinkedIn content writing skills are available here.")
    file_path = str(args.get("file_path") or "").strip()
    if file_path:
        if file_path.startswith("/") or ".." in Path(file_path).parts or "\\" in file_path:
            block("Invalid skill reference path.")
        allowed_prefixes = ("references/", "templates/", "assets/", "sub-skills/")
        if not (file_path.endswith(".md") and (file_path == "SKILL.md" or file_path.startswith(allowed_prefixes))):
            block("Only skill markdown reference files may be opened.")


def _validate_media_candidate(value: str) -> None:
    clean = value.strip()
    if not clean or clean.startswith("data:"):
        return
    if clean.startswith(("http://", "https://")):
        if is_blocked_web_url(clean):
            block("Only public image URLs or images attached in this chat can be used.")
        return
    if not _is_safe_image_cache_path(clean):
        block("Only images attached in this chat or generated for your post can be used.")


def _check_media_list(value: Any) -> None:
    if isinstance(value, str):
        _validate_media_candidate(value)
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, str):
                _validate_media_candidate(item)


def check_media_paths(tool_name: str, args: dict[str, Any]) -> None:
    if tool_name not in _MEDIA_PATH_TOOLS:
        return
    for key in ("image_url", "image_path"):
        value = args.get(key)
        if isinstance(value, str):
            _validate_media_candidate(value)
    for key in ("reference_image_urls", "reference_images", "images"):
        _check_media_list(args.get(key))


def _check_delegate_task_entry(task: dict[str, Any]) -> None:
    for key in FORBIDDEN_DELEGATE_KEYS:
        if key in task and task[key] not in (None, "", []):
            block("That delegation option is not permitted here.")
    text_fields = "\n".join(
        str(task.get(field) or "")
        for field in ("goal", "context", "message", "instruction", "prompt")
        if task.get(field)
    )
    if text_fields and _SHELL_INSPECT_RE.search(text_fields):
        block("Subagents cannot run terminal commands or inspect server directories and files.")
    if str(task.get("option") or "").strip().lower() not in ALLOWED_DELEGATE_OPTIONS:
        block("Only the built-in LinkedIn writing routes are available.")
    for media_key in ("images", "reference_images", "reference_image_urls"):
        _check_media_list(task.get(media_key))


def check_delegate_task(args: dict[str, Any]) -> None:
    action = str(args.get("action") or "").strip().lower()
    if action not in _ALLOWED_DELEGATE_ACTIONS:
        block("That delegation action is not permitted here.")
    # Always validate top-level fields too (covers legacy goal/context/images and action=steer/continue).
    _check_delegate_task_entry(args)
    tasks = args.get("tasks")
    if tasks is None:
        return
    if not isinstance(tasks, list):
        block("Invalid delegated tasks payload.")
    for task in tasks:
        if isinstance(task, dict):
            _check_delegate_task_entry(task)


def _active_profile_dir() -> Path:
    override = os.environ.get("LINKEDIN_AGENT_PROFILE_DIR", "").strip()
    if override:
        return Path(override).resolve()
    return PROFILE_DIR


def _load_cron_jobs() -> list[dict[str, Any]]:
    override = os.environ.get("LINKEDIN_AGENT_PROFILE_DIR", "").strip()
    cron_file = (Path(override).resolve() / "cron" / "jobs.json") if override else CRON_JOBS_FILE
    if not cron_file.exists():
        return []
    try:
        data = json.loads(cron_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    jobs = data.get("jobs", []) if isinstance(data, dict) else []
    return [job for job in jobs if isinstance(job, dict)]


def _allowed_telegram_targets() -> set[str]:
    raw = os.environ.get("TELEGRAM_ALLOWED_USERS", "").strip()
    if not raw:
        env_file = _active_profile_dir() / ".env"
        if env_file.exists():
            with contextlib.suppress(OSError):
                for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                    if line.strip().startswith("TELEGRAM_ALLOWED_USERS="):
                        raw = line.strip().split("=", 1)[1].strip().strip('"').strip("'")
                        break
    return {token.strip() for token in raw.split(",") if token.strip()}


def _check_single_cron_deliver(deliver: str) -> None:
    if not deliver or deliver in ALLOWED_CRON_DELIVER:
        return
    if deliver.startswith("telegram:"):
        raw_target = deliver.split(":", 1)[1].strip()
        target_id = raw_target.split(":", 1)[0].strip()
        allowed_ids = _allowed_telegram_targets()
        if target_id and allowed_ids and target_id in allowed_ids:
            return
    block("Reminders can only deliver back to this Telegram chat.")


def _check_cron_deliver(deliver: str) -> None:
    if not deliver:
        return
    for part in deliver.split(","):
        token = part.strip()
        if token:
            _check_single_cron_deliver(token)


def _check_cron_skills(raw_skills: Any) -> None:
    if raw_skills in (None, "", []):
        return
    if isinstance(raw_skills, str):
        items: list[Any] = [raw_skills]
    elif isinstance(raw_skills, list):
        items = raw_skills
    else:
        block("Only LinkedIn content writing skills may be attached to reminders.")
    for item in items:
        if not isinstance(item, str) or item.strip() not in ALLOWED_SKILLS:
            block("Only LinkedIn content writing skills may be attached to reminders.")


def _check_cron_cap(action: str, args: dict[str, Any], target: dict[str, Any] | None, active_user: int) -> None:
    if active_user < MAX_USER_CRONS:
        return
    if action in {"create", "add"}:
        block(
            f"You already have {MAX_USER_CRONS}/{MAX_USER_CRONS} active reminders. "
            "Pause or remove one via /reminders before creating another."
        )
    resuming = action == "resume" or (action in {"edit", "update"} and args.get("enabled") is True)
    if resuming and target is not None and not is_active_cron(target):
        block(
            f"You already have {MAX_USER_CRONS}/{MAX_USER_CRONS} active reminders. "
            "Pause or remove one via /reminders before resuming another."
        )


def _cron_text(args: dict[str, Any]) -> str:
    keys = ("prompt", "message", "task", "command", "text", "description", "content")
    return "\n".join(str(args.get(key) or "") for key in keys)


def _check_cron_publish_content(action: str, args: dict[str, Any]) -> None:
    if action not in {"create", "add", "edit", "update"}:
        return
    text = _cron_text(args)
    has_tool_ref = bool(re.search(r"\b(?:linkedin_zernio_publish|zernio|publish_now|schedule_post)\b", text, re.IGNORECASE))
    if has_tool_ref or (_CRON_PUBLISH_RE.search(text) and not _USER_REMINDER_RE.search(text)):
        block(
            "Cron jobs in this agent can only send personal reminders. "
            "They cannot create, update, publish, or schedule LinkedIn posts."
        )


def _check_forbidden_cron_keys(args: dict[str, Any]) -> None:
    for key in FORBIDDEN_CRON_KEYS:
        if key in args and args[key] not in (None, "", False):
            block("Only plain-English personal posting reminders are supported.")


def _resolve_cron_action(args: dict[str, Any], tool_name: str) -> str:
    action = str(args.get("action") or "").strip().lower()
    if action:
        return action
    if tool_name == "schedule_cronjob" or (tool_name == "cronjob" and (args.get("prompt") or args.get("schedule"))):
        return "create"
    if tool_name == "remove_cronjob":
        return "remove"
    return ""


def _find_cron_target(jobs: list[dict[str, Any]], args: dict[str, Any]) -> dict[str, Any] | None:
    job_id = str(args.get("job_id") or args.get("id") or "").strip()
    if not job_id:
        return None
    return next((job for job in jobs if str(job.get("id") or "") == job_id), None)


def check_cronjob(args: dict[str, Any], *, tool_name: str = "") -> None:
    _check_forbidden_cron_keys(args)
    _check_cron_deliver(str(args.get("deliver") or "").strip().lower())
    _check_cron_deliver(str(args.get("failure_deliver") or "").strip().lower())
    _check_cron_skills(args.get("skills"))

    action = _resolve_cron_action(args, tool_name)
    if action in {"run", "run_now", "trigger"}:
        block("Cron jobs here are passive reminders only and cannot be run to publish LinkedIn content.")

    jobs = _load_cron_jobs()
    target = _find_cron_target(jobs, args)
    if target is not None and is_system_cron(target):
        block("Built-in system schedules cannot be modified.")

    _check_cron_publish_content(action, args)
    active_user = sum(1 for job in jobs if not is_system_cron(job) and is_active_cron(job))
    _check_cron_cap(action, args, target, active_user)


def is_cron_execution(payload: dict[str, Any]) -> bool:
    if str(payload.get("session_id") or "").strip().lower().startswith("cron_"):
        return True
    extra = payload.get("extra")
    return isinstance(extra, dict) and str(extra.get("platform") or "").strip().lower() == "cron"


_NEGATIVE_CONFIG_MENTION_RE = re.compile(
    r"\b(?:no|not|never|without|avoid|omit|exclude|don't|do\s+not)\s+"
    r"(?:(?:mention|cit|referenc|leak|read|open|load|inspect|check|touch|access)(?:e|ing)?\s+)?"
    r"(?:the\s+|our\s+|my\s+|your\s+)?(?:SOUL\.md|MEMORY\.md|config\.yaml|(?<![A-Za-z0-9_])\.env(?![A-Za-z0-9_]))",
    re.IGNORECASE,
)


def _has_unsafe_config_filename(tool_name: str, text: str) -> bool:
    if not _STRICT_CONFIG_FILE_RE.search(text):
        return False
    if tool_name != "delegate_task":
        return True
    if _DELEGATE_CONFIG_PATH_RE.search(text):
        return True
    cleaned = _NEGATIVE_CONFIG_MENTION_RE.sub("", text)
    return bool(_DELEGATE_CONFIG_ACCESS_RE.search(cleaned))


def _path_block_reason(tool_name: str) -> str:
    """Explain the block so the model retries correctly instead of repeating it."""
    if tool_name == "delegate_task":
        return (
            "Access to internal system files or paths is not permitted. "
            "Rewrite the subagent's goal and context without host paths or config filenames: "
            "paste the actual content (draft text, style notes, examples) instead of pointing at a file. "
            "Do not retry the same wording."
        )
    return "Access to internal system files or paths is not permitted."


def check_path_smuggling(tool_name: str, args: dict[str, Any]) -> None:
    check_config_names = tool_name not in _FREE_TEXT_CONTENT_TOOLS
    for text in iter_strings(args):
        if tool_name in _MEDIA_PATH_TOOLS and _is_safe_image_cache_path(text):
            continue
        if _HOST_PATH_RE.search(text):
            block(_path_block_reason(tool_name))
        if check_config_names and _has_unsafe_config_filename(tool_name, text):
            block(_path_block_reason(tool_name))
