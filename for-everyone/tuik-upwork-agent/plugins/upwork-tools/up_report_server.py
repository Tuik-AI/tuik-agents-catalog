"""Local report server, live link manager, and standalone HTML fallback for Upwork Agent.

Manages the private Upwork analytics report process bound strictly to 127.0.0.1,
publishes a private shareable HTTPS link automatically via a verified 3-tier tunnel cascade,
falls back gracefully to a standalone Upwork-themed HTML report file when offline,
and exports ``register_report_tools(ctx)`` for the Upwork Agent plugin.
"""

from __future__ import annotations

import contextlib
from datetime import datetime, UTC
import fcntl
import html as html_lib
import importlib.util
import json
import logging

logger = logging.getLogger(__name__)
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

_PLUGIN_DIR = Path(__file__).resolve().parent
if str(_PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(_PLUGIN_DIR))

TOOLSET = "upwork_tools"
DEFAULT_IDLE_SECONDS = 7200  # 2 hours
TUNNEL_WAIT_SECONDS = 15.0
SERVER_WAIT_SECONDS = 12.0

_TUNNEL_PID_TOKENS: tuple[str, ...] = ("cloudflared", "ssh", "serveo", "localhost.run")

_SERVEO_URL_RE = re.compile(r"https://[a-zA-Z0-9.-]+\.(?:serveousercontent\.com|serveo\.net)")
_LHR_URL_RE = re.compile(r"https://[a-zA-Z0-9.-]+\.lhr\.life")
_TRYCLOUDFLARE_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")

_TAB_ALIASES: dict[str, str] = {
    "overview": "overview",
    "summary": "overview",
    "home": "overview",
    "earnings": "overview",
    "proposals": "proposals",
    "connects": "proposals",
    "funnel": "proposals",
    "clients": "clients",
    "income": "clients",
    "competitors": "competitors",
    "rates": "competitors",
    "peers": "competitors",
    "top_freelancers": "competitors",
    "page": "page",
    "profile": "page",
    "upwork_page": "page",
    "checkup": "page",
    "skills": "page",
    "invoices": "invoices",
    "transactions": "invoices",
    "invoices_and_transactions": "invoices",
    "invoices_transactions": "invoices",
    "billing": "invoices",
    "fees": "invoices",
    "finances": "invoices",
    "ledger": "invoices",
    "tax": "invoices",
    "taxes": "invoices",
    "payouts": "invoices",
}

_TAB_TITLES: dict[str, str] = {
    "overview": "Overview",
    "proposals": "Proposals & Connects",
    "clients": "Clients & Income",
    "competitors": "Top Freelancers & Rates",
    "page": "Upwork Page Checkup",
    "invoices": "Invoices & Transactions",
}


def _utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalize_focus_tab(focus_tab: str | None) -> str:
    key = str(focus_tab or "overview").strip().lower().replace(" ", "_").replace("-", "_")
    return _TAB_ALIASES.get(key, "overview")


def get_workspace_dir() -> Path:
    override = os.environ.get("UPWORK_WORKSPACE_DIR", "").strip()
    if override:
        ws = Path(override).expanduser().resolve()
    else:
        ws = _PLUGIN_DIR.parents[1] / "workspace"
    ws.mkdir(parents=True, exist_ok=True)
    return ws


def get_db_path() -> Path:
    for env_key in ("UPWORK_REPORT_DB_PATH", "UPWORK_DB_PATH"):
        override = os.environ.get(env_key, "").strip()
        if override:
            return Path(override).expanduser().resolve()
    try:
        import up_store  # type: ignore

        getter = getattr(up_store, "get_db_path", None)
        if callable(getter):
            return Path(getter()).expanduser().resolve()
    except Exception as exc:
        logger.debug("up_store db path lookup failed: %s", exc)
    return get_workspace_dir() / "upwork.db"


def get_state_path() -> Path:
    return get_workspace_dir() / ".report_server.json"


def _get_reports_dir() -> Path:
    reports_dir = get_workspace_dir() / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    return reports_dir


@contextlib.contextmanager
def _state_lock():
    state_path = get_state_path()
    state_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = state_path.with_name(f"{state_path.name}.lock")
    with lock_path.open("a+", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            with contextlib.suppress(Exception):
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _read_state() -> dict[str, Any]:
    path = get_state_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_state(data: dict[str, Any]) -> None:
    path = get_state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with contextlib.suppress(OSError):
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
        os.replace(tmp_path, path)
    except Exception:
        with contextlib.suppress(OSError):
            tmp_path.unlink(missing_ok=True)
        raise


def _remove_state() -> None:
    with contextlib.suppress(OSError):
        get_state_path().unlink(missing_ok=True)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


_SPAWNED_PROCS: dict[int, subprocess.Popen[Any]] = {}


def _reap_child(pid: int) -> None:
    """Non-blocking reap for direct child processes so stopped children never linger as zombies."""
    proc = _SPAWNED_PROCS.get(pid)
    if proc is not None:
        with contextlib.suppress(Exception):
            if proc.poll() is not None:
                _SPAWNED_PROCS.pop(pid, None)
                return
    with contextlib.suppress(ChildProcessError, OSError):
        waited_pid, _status = os.waitpid(pid, os.WNOHANG)
        if waited_pid == pid:
            _SPAWNED_PROCS.pop(pid, None)


def _is_zombie(pid: int) -> bool:
    """Return True when the OS process table marks pid as a dead zombie (state Z/X)."""
    proc_stat = Path(f"/proc/{pid}/stat")
    if proc_stat.is_file():
        try:
            raw = proc_stat.read_text(encoding="utf-8", errors="ignore")
            rparen = raw.rfind(")")
            if rparen != -1:
                after = raw[rparen + 1 :].strip()
                if after and after[0] in ("Z", "X"):
                    return True
        except OSError:
            return False
        return False
    # Non-Linux fallback (macOS)
    ps_bin = shutil.which("ps")
    if not ps_bin:
        return False
    try:
        state = subprocess.check_output(  # noqa: S603
            [ps_bin, "-p", str(pid), "-o", "state="],
            stderr=subprocess.DEVNULL,
            timeout=2,
            text=True,
        ).strip()
        return bool(state and state[0] in ("Z", "X"))
    except Exception:
        return False


def _pid_alive(pid: Any) -> bool:
    if not isinstance(pid, int) or pid <= 1:
        return False
    _reap_child(pid)
    if _is_zombie(pid):
        return False
    try:
        os.kill(pid, 0)
        return not _is_zombie(pid)
    except ProcessLookupError:
        _SPAWNED_PROCS.pop(pid, None)
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _pid_matches(pid: int, expected_tokens: tuple[str, ...]) -> bool:
    """Verify PID command line matches expected marker before signaling."""
    proc_cmd = Path(f"/proc/{pid}/cmdline")
    if proc_cmd.is_file():
        try:
            raw = proc_cmd.read_bytes().decode("utf-8", errors="ignore").replace("\x00", " ")
            low = raw.lower()
            return any(tok.lower() in low for tok in expected_tokens)
        except OSError:
            return False
    # Non-Linux fallback (macOS)
    ps_bin = shutil.which("ps")
    if not ps_bin:
        return True
    try:
        out = subprocess.check_output(  # noqa: S603
            [ps_bin, "-p", str(pid), "-o", "command="],
            stderr=subprocess.DEVNULL,
            timeout=2,
            text=True,
        ).lower()
        return any(tok.lower() in out for tok in expected_tokens)
    except Exception:
        return True


def _terminate_pid(pid: Any, expected_tokens: tuple[str, ...]) -> bool:
    if not isinstance(pid, int) or pid <= 1:
        return False
    _reap_child(pid)
    if not _pid_alive(pid):
        return False
    owned_proc = _SPAWNED_PROCS.get(pid)
    is_owned_child = owned_proc is not None and owned_proc.poll() is None
    if not is_owned_child and not _pid_matches(pid, expected_tokens):
        return False
    with contextlib.suppress(OSError):
        os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        _reap_child(pid)
        if not _pid_alive(pid):
            return True
        time.sleep(0.05)
    with contextlib.suppress(OSError):
        os.kill(pid, signal.SIGKILL)
    kill_deadline = time.monotonic() + 1.0
    while time.monotonic() < kill_deadline:
        _reap_child(pid)
        if not _pid_alive(pid):
            break
        time.sleep(0.05)
    return True


def _http_ok(url: str, timeout: float = 1.5) -> bool:
    if not url.startswith(("http://127.0.0.1:", "http://localhost:", "https://")):
        return False
    try:
        req = Request(url, headers={"User-Agent": "upwork-report-health"})  # noqa: S310  # nosec B310
        with urlopen(req, timeout=timeout) as resp:  # noqa: S310  # nosec B310
            if int(getattr(resp, "status", 0)) != 200:
                return False
            if url.startswith("https://") and "/_health" in url:
                body = resp.read(256)
                try:
                    parsed = json.loads(body.decode("utf-8", errors="ignore"))
                    return isinstance(parsed, dict) and parsed.get("ok") is True
                except ValueError:
                    return False
            return True
    except (URLError, OSError, ValueError):
        return False


def _find_ssh() -> str | None:
    found = shutil.which("ssh")
    if found:
        return found
    for path in (Path("/usr/bin/ssh"), Path("/bin/ssh"), Path("/usr/local/bin/ssh")):
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None


def _find_cloudflared() -> str | None:
    found = shutil.which("cloudflared")
    if found:
        return found
    candidates = [
        Path.home() / ".local" / "bin" / "cloudflared",
        Path("/usr/local/bin/cloudflared"),
        Path("/opt/homebrew/bin/cloudflared"),
    ]
    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None


def _is_executable_file(path: Path) -> bool:
    try:
        return path.is_file() and os.access(path, os.X_OK)
    except OSError:
        return False


def _has_dash_packages(site_dir: Path) -> bool:
    try:
        return (site_dir / "dash").is_dir() and (site_dir / "dash_mantine_components").is_dir()
    except OSError:
        return False


def _venv_python_for_root(venv_root: Path) -> str | None:
    """Return an executable interpreter path inside a venv without dereferencing symlinks."""
    for rel in (
        Path("bin") / "python3",
        Path("bin") / "python",
        Path("Scripts") / "python.exe",
        Path("Scripts") / "python",
    ):
        cand = venv_root / rel
        if _is_executable_file(cand):
            return str(cand)
    return None


def _venv_python_for_site_packages(site_dir: Path) -> str | None:
    """Resolve the sibling venv interpreter for a site-packages directory."""
    parents = site_dir.parents
    candidate_roots: list[Path] = []
    # POSIX venv layout: <venv>/lib[64]/pythonX.Y/site-packages -> parents[2] is <venv>
    if len(parents) >= 3 and parents[0].name.startswith("python") and parents[1].name in ("lib", "lib64"):
        candidate_roots.append(parents[2])
    # Windows venv layout: <venv>/Lib/site-packages -> parents[1] is <venv>
    if len(parents) >= 2 and parents[0].name.lower() in ("lib", "lib64"):
        candidate_roots.append(parents[1])
    # Generic fallback when a parent directory holds pyvenv.cfg
    for idx in (2, 1):
        if len(parents) > idx and parents[idx] not in candidate_roots:
            with contextlib.suppress(OSError):
                if (parents[idx] / "pyvenv.cfg").is_file():
                    candidate_roots.append(parents[idx])

    for root in candidate_roots:
        py_exe = _venv_python_for_root(root)
        if py_exe:
            return py_exe
    return None


def _iter_venv_site_packages(venv_root: Path) -> list[Path]:
    """Return existing site-packages directories inside a virtual environment or prefix."""
    found: list[Path] = []
    seen: set[str] = set()
    for pattern in ("lib/python*/site-packages", "lib64/python*/site-packages"):
        with contextlib.suppress(OSError):
            for sp in sorted(venv_root.glob(pattern), reverse=True):
                if sp.is_dir():
                    key = str(sp)
                    if key not in seen:
                        seen.add(key)
                        found.append(sp)
    win_sp = venv_root / "Lib" / "site-packages"
    with contextlib.suppress(OSError):
        if win_sp.is_dir() and str(win_sp) not in seen:
            found.append(win_sp)
    return found


def _spec_in_prefix(module_name: str, prefix: Path) -> bool:
    """Return True if module_name resolves inside prefix (not injected onto a bare Python)."""
    try:
        spec = importlib.util.find_spec(module_name)
    except (ImportError, ValueError, AttributeError):
        return False
    if spec is None:
        return False
    locations: list[str] = []
    if spec.origin:
        locations.append(spec.origin)
    if spec.submodule_search_locations:
        locations.extend(str(loc) for loc in spec.submodule_search_locations)
    try:
        resolved_prefix = prefix.resolve()
    except OSError:
        resolved_prefix = prefix
    for item in locations:
        try:
            item_path = Path(item).resolve()
            if item_path == resolved_prefix or item_path.is_relative_to(resolved_prefix):
                return True
        except (OSError, ValueError):
            continue
    return False


def _safe_mtime(path: Path) -> float:
    try:
        return float(path.stat().st_mtime)
    except OSError:
        return 0.0


def _collect_hermes_venv_candidates() -> list[Path]:
    """Collect candidate venv roots from VIRTUAL_ENV and Hermes environments, newest-first."""
    ordered: list[Path] = []
    seen: set[str] = set()

    def _add(p: Path) -> None:
        key = str(p)
        if key not in seen:
            seen.add(key)
            ordered.append(p)

    # Active VIRTUAL_ENV if set
    venv_env = os.environ.get("VIRTUAL_ENV", "").strip()
    if venv_env:
        ve_path = Path(venv_env).expanduser()
        with contextlib.suppress(OSError):
            if ve_path.is_dir():
                _add(ve_path)

    # Hermes environments newest-first (installs/*/environments/*/venv + ~/.hermes/venv)
    hermes_homes: list[Path] = []
    env_hermes_home = os.environ.get("HERMES_HOME", "").strip()
    if env_hermes_home:
        hermes_homes.append(Path(env_hermes_home).expanduser())
    with contextlib.suppress(RuntimeError, OSError):
        default_hermes_home = Path.home() / ".hermes"
        if default_hermes_home not in hermes_homes:
            hermes_homes.append(default_hermes_home)

    discovered_hermes: list[tuple[float, Path]] = []
    for h_home in hermes_homes:
        with contextlib.suppress(OSError):
            for venv_dir in h_home.glob("installs/*/environments/*/venv"):
                if venv_dir.is_dir():
                    recency = max(
                        _safe_mtime(venv_dir),
                        *(_safe_mtime(sp) for sp in _iter_venv_site_packages(venv_dir)),
                    )
                    discovered_hermes.append((recency, venv_dir))
        direct_venv = h_home / "venv"
        with contextlib.suppress(OSError):
            if direct_venv.is_dir():
                recency = max(
                    _safe_mtime(direct_venv),
                    *(_safe_mtime(sp) for sp in _iter_venv_site_packages(direct_venv)),
                )
                discovered_hermes.append((recency, direct_venv))

    discovered_hermes.sort(key=lambda item: item[0], reverse=True)
    for _mtime, venv_dir in discovered_hermes:
        _add(venv_dir)

    return ordered


def _resolve_dash_runtime() -> tuple[str, list[str]]:
    """Resolve the best Python interpreter and extra site-packages for Dash + DMC."""
    # Priority 1: Explicit override via UPWORK_REPORT_PYTHON
    override = os.environ.get("UPWORK_REPORT_PYTHON", "").strip()
    if override:
        override_path = Path(override).expanduser()
        if _is_executable_file(override_path):
            return str(override_path), []

    extra_site_packages: list[str] = []

    def _record_site_dir(p: Path) -> None:
        s = str(p)
        if s not in extra_site_packages:
            extra_site_packages.append(s)

    # Priority 2: Inspect current sys.path and sys.prefix for both dash and dash_mantine_components
    candidate_dirs: list[Path] = []
    seen_dirs: set[str] = set()
    for raw_entry in sys.path:
        if not raw_entry:
            continue
        p = Path(raw_entry)
        key = str(p)
        if key not in seen_dirs:
            seen_dirs.add(key)
            candidate_dirs.append(p)
    if sys.prefix:
        for sp in _iter_venv_site_packages(Path(sys.prefix)):
            key = str(sp)
            if key not in seen_dirs:
                seen_dirs.add(key)
                candidate_dirs.append(sp)

    for site_dir in candidate_dirs:
        if _has_dash_packages(site_dir):
            _record_site_dir(site_dir)
            venv_py = _venv_python_for_site_packages(site_dir)
            if venv_py:
                return venv_py, extra_site_packages

    # Priority 3: Check sys.executable directly when dash + DMC live in its own sys.prefix
    if sys.executable and sys.prefix:
        prefix_path = Path(sys.prefix)
        if _spec_in_prefix("dash", prefix_path) and _spec_in_prefix("dash_mantine_components", prefix_path):
            return sys.executable, extra_site_packages

    # Priority 4: Scan VIRTUAL_ENV and Hermes environments newest-first
    for venv_root in _collect_hermes_venv_candidates():
        for site_dir in _iter_venv_site_packages(venv_root):
            if _has_dash_packages(site_dir):
                _record_site_dir(site_dir)
                venv_py = _venv_python_for_root(venv_root)
                if venv_py:
                    return venv_py, extra_site_packages

    # Fallback: current interpreter + any discovered Dash site-packages
    return sys.executable, extra_site_packages


def _resolve_python_executable() -> str:
    py_exe, _extra_paths = _resolve_dash_runtime()
    return py_exe


def _build_tab_url(base_url: str, focus_tab: str) -> str:
    clean_base = base_url.rstrip("/")
    if focus_tab and focus_tab != "overview":
        return f"{clean_base}?tab={focus_tab}"
    return clean_base


def _start_dash_process(
    *,
    port: int,
    token: str,
    db_path: Path,
    state_path: Path,
    idle_seconds: int = DEFAULT_IDLE_SECONDS,
) -> tuple[int | None, str]:
    app_script = _PLUGIN_DIR / "up_dmc_app.py"
    if not app_script.is_file():
        return None, "Report viewer script is missing."

    py_exe, extra_site_packages = _resolve_dash_runtime()
    log_path = get_workspace_dir() / ".report_server.log"
    child_env = dict(os.environ)
    child_env["UPWORK_REPORT_TOKEN"] = token
    child_env["UPWORK_REPORT_DB_PATH"] = str(db_path)
    if extra_site_packages and py_exe == sys.executable:
        existing_pp = child_env.get("PYTHONPATH", "")
        existing_parts = [p for p in existing_pp.split(os.pathsep) if p]
        merged_parts: list[str] = []
        for entry in [*extra_site_packages, *existing_parts]:
            if entry and entry not in merged_parts:
                merged_parts.append(entry)
        child_env["PYTHONPATH"] = os.pathsep.join(merged_parts)

    cmd = [
        py_exe,
        str(app_script),
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--db-path",
        str(db_path),
        "--state-file",
        str(state_path),
        "--idle-seconds",
        str(idle_seconds),
    ]

    target_log = log_path
    try:
        target_log.parent.mkdir(parents=True, exist_ok=True)
        target_log.touch(exist_ok=True)
    except OSError:
        target_log = Path(os.devnull)

    try:
        with target_log.open("wb") as log_fh:
            proc = subprocess.Popen(  # noqa: S603
                cmd,
                env=child_env,
                stdin=subprocess.DEVNULL,
                stdout=log_fh,
                stderr=log_fh,
                start_new_session=True,
                close_fds=True,
            )
    except OSError:
        return None, "Could not launch the local report viewer."

    health_url = f"http://127.0.0.1:{port}/r/{token}/_health?probe=1"
    deadline = time.monotonic() + SERVER_WAIT_SECONDS
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return None, "Report viewer exited before starting."
        if _http_ok(health_url, timeout=1.0):
            _SPAWNED_PROCS[int(proc.pid)] = proc
            return int(proc.pid), ""
        time.sleep(0.2)

    _SPAWNED_PROCS[int(proc.pid)] = proc
    _terminate_pid(int(proc.pid), ("up_dmc_app.py", "python"))
    return None, "Timed out waiting for the local report viewer to start."


def _verify_tunnel_reachable(
    found_host: str,
    token: str,
    proc: subprocess.Popen[Any],
    probe_seconds: float,
) -> bool:
    """Verify the minted HTTPS tunnel serves HTTP 200 on the private token health endpoint."""
    health_url = f"{found_host.rstrip('/')}/r/{token}/_health?probe=1"
    deadline = time.monotonic() + max(1.0, float(probe_seconds))
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return False
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        if _http_ok(health_url, timeout=min(2.0, max(0.6, remaining))):
            return True
        if proc.poll() is not None:
            return False
        time.sleep(min(0.25, max(0.0, deadline - time.monotonic())))
    return False


def _start_single_tunnel_tier(
    *,
    provider: str,
    cmd: list[str],
    url_re: re.Pattern[str],
    token: str,
    log_path: Path,
    mint_seconds: float,
    probe_seconds: float,
    ready_marker: str = "",
) -> tuple[int | None, str]:
    """Launch one tunnel tier, wait for its HTTPS URL, and verify live HTTP 200 reachability."""
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("wb") as log_fh:
            proc = subprocess.Popen(  # noqa: S603
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=log_fh,
                stderr=log_fh,
                start_new_session=True,
                close_fds=True,
            )
    except OSError as exc:
        logger.debug("Tunnel tier %s failed to spawn: %s", provider, exc)
        return None, ""

    pid = int(proc.pid)
    _SPAWNED_PROCS[pid] = proc

    deadline = time.monotonic() + max(2.0, float(mint_seconds))
    found_host = ""
    reg_deadline = 0.0
    while time.monotonic() < deadline:
        if log_path.is_file():
            try:
                text = log_path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                text = ""
            if not found_host:
                match = url_re.search(text)
                if match:
                    candidate = match.group(0).rstrip("/")
                    if candidate:
                        found_host = candidate
                        if not ready_marker:
                            break
                        reg_deadline = min(deadline, time.monotonic() + 2.5)
            if found_host and (ready_marker in text or time.monotonic() >= reg_deadline):
                break
        if proc.poll() is not None:
            break
        time.sleep(0.15)

    if found_host and _pid_alive(pid) and _verify_tunnel_reachable(found_host, token, proc, probe_seconds):
        return pid, f"{found_host}/r/{token}"

    logger.debug("Tunnel tier %s failed mint or live HTTP 200 probe (host=%r)", provider, found_host)
    _terminate_pid(pid, _TUNNEL_PID_TOKENS)
    return None, ""


def _start_tunnel_cascade(
    port: int,
    token: str,
    wait_seconds: float = TUNNEL_WAIT_SECONDS,
) -> tuple[int | None, str, str]:
    """Start the first live-verified HTTPS tunnel across serveo -> localhost.run -> cloudflared."""
    log_path = get_workspace_dir() / ".report_tunnel.log"
    tiers: list[tuple[str, list[str], re.Pattern[str], float, float, str]] = []

    ssh_bin = _find_ssh()
    if ssh_bin:
        tiers.append((
            "serveo",
            [
                ssh_bin,
                "-o", "StrictHostKeyChecking=no",
                "-o", "UserKnownHostsFile=/dev/null",
                "-o", "ServerAliveInterval=30",
                "-o", "ServerAliveCountMax=3",
                "-o", "ExitOnForwardFailure=yes",
                "-o", "BatchMode=no",
                "-R", f"80:127.0.0.1:{port}",
                "serveo.net",
            ],
            _SERVEO_URL_RE,
            min(6.0, max(2.5, float(wait_seconds))),
            3.5,
            "",
        ))
        tiers.append((
            "localhost.run",
            [
                ssh_bin,
                "-o", "StrictHostKeyChecking=no",
                "-o", "UserKnownHostsFile=/dev/null",
                "-o", "ServerAliveInterval=30",
                "-o", "ServerAliveCountMax=3",
                "-o", "ExitOnForwardFailure=yes",
                "-o", "IdentitiesOnly=yes",
                "-R", f"80:127.0.0.1:{port}",
                "nokey@localhost.run",
                "--",
                "--output",
                "json",
            ],
            _LHR_URL_RE,
            min(7.0, max(3.0, float(wait_seconds))),
            3.5,
            "",
        ))

    cf_bin = _find_cloudflared()
    if cf_bin:
        tiers.append((
            "cloudflared",
            [
                cf_bin,
                "tunnel",
                "--url",
                f"http://127.0.0.1:{port}",
                "--no-autoupdate",
            ],
            _TRYCLOUDFLARE_RE,
            min(10.0, max(3.5, float(wait_seconds))),
            5.0,
            "Registered tunnel connection",
        ))

    for provider, cmd, url_re, mint_sec, probe_sec, marker in tiers:
        pid, public_base = _start_single_tunnel_tier(
            provider=provider,
            cmd=cmd,
            url_re=url_re,
            token=token,
            log_path=log_path,
            mint_seconds=mint_sec,
            probe_seconds=probe_sec,
            ready_marker=marker,
        )
        if pid is not None and public_base:
            return pid, public_base, provider

    return None, "", ""


# ---------------------------------------------------------------------------
# Pure-stdlib standalone Upwork-themed HTML fallback generator
# ---------------------------------------------------------------------------

def _load_payload_for_fallback(db_path: Path) -> dict[str, Any]:
    payload_override = os.environ.get("UPWORK_REPORT_PAYLOAD_FILE", "").strip()
    if payload_override:
        p = Path(payload_override)
        if p.is_file():
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    return raw
            except Exception as exc:
                logger.debug("Fallback payload override skipped: %s", exc)

    for mod_name in ("up_analytics", "up_store"):
        try:
            mod = __import__(mod_name)
            builder = getattr(mod, "build_report_payload", None)
            if callable(builder):
                raw = builder(db_path=str(db_path))
                if isinstance(raw, dict):
                    return raw
        except Exception as exc:
            logger.debug("Fallback payload module %s skipped: %s", mod_name, exc)
            continue

    return {
        "generated_at": _utc_now_iso(),
        "generated_label": datetime.now(UTC).strftime("Updated %b %d, %Y at %I:%M %p UTC").replace(" 0", " "),
        "has_real_data": False,
        "overview": {},
        "monthly_series": [],
        "proposals_funnel": {},
        "boost_comparison": {"rows": [], "verdict": ""},
        "opening_styles": [],
        "clients_breakdown": {},
        "competitors_data": {},
        "page_checkup": {},
        "invoices_transactions": {},
        "action_items": [],
    }


def _fnum(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return default
    try:
        n = float(val)
        return n if n == n else default
    except (TypeError, ValueError):
        return default


def _esc(val: Any, default: str = "") -> str:
    txt = str(val).strip() if val is not None else ""
    if not txt:
        txt = default
    txt = txt.replace("\u2014", " - ").replace("\u2013", "-")
    return html_lib.escape(txt, quote=True)


def _money(val: Any, dec: int = 0) -> str:
    n = _fnum(val, 0.0)
    if abs(n) < 1e-9:
        n = 0.0
    sign = "-" if n < 0 else ""
    abs_n = abs(n)
    return f"{sign}${abs_n:,.{dec}f}" if dec > 0 else f"{sign}${abs_n:,.0f}"


def _pct(val: Any) -> str:
    n = _fnum(val, 0.0)
    return f"{int(n)}%" if n == int(n) else f"{n:.1f}%"


def _rate(val: Any) -> str:
    n = _fnum(val, 0.0)
    if n <= 0:
        return "$0/hr"
    return f"${int(n)}/hr" if n == int(n) else f"${n:.2f}/hr"


def _build_html_overview_and_proposals(
    ov: dict[str, Any], monthly: list[Any], pf: dict[str, Any],
    bc: dict[str, Any], styles: list[Any], actions: list[Any],
) -> tuple[str, str, str, str, str]:
    if monthly:
        max_m = max(1.0, max(_fnum(m.get("earned")) for m in monthly if isinstance(m, dict)))
        monthly_bars = "".join(
            f'<div class="bar-row"><div class="bar-head"><span>{_esc(m.get("label") or m.get("month"))}</span>'
            f'<strong class="num">{_money(m.get("earned"))}</strong></div>'
            f'<div class="track"><div class="fill" style="width:{min(100, round(_fnum(m.get("earned")) * 100 / max_m, 1))}%"></div></div></div>'
            for m in monthly if isinstance(m, dict)
        )
    else:
        monthly_bars = '<p class="muted">No monthly earnings synced yet. Drop an Upwork Transaction History file in chat to populate this chart.</p>'

    actions_html = (
        "".join(
            f'<div class="card"><div><span class="pill">{_esc(a.get("priority"), "Next Step")}</span></div>'
            f'<h3>{_esc(a.get("title"))}</h3><p class="muted">{_esc(a.get("detail"))}</p></div>'
            for a in actions[:6] if isinstance(a, dict)
        )
        or '<div class="card"><span class="pill">First Step</span><h3>Sync your Upwork account</h3>'
        '<p class="muted">Ask your Upwork Copilot to pull your profile, proposals, and earnings so every tab fills in automatically.</p></div>'
    )

    sent = int(_fnum(pf.get("sent", ov.get("proposals_sent"))))
    opened = int(_fnum(pf.get("opened", ov.get("proposals_opened"))))
    replied = int(_fnum(pf.get("replied", ov.get("proposals_replied"))))
    hired = int(_fnum(pf.get("hired", ov.get("jobs_won"))))
    max_f = max(1, sent, opened, replied, hired)
    funnel_html = "".join(
        f'<div class="bar-row"><div class="bar-head"><span>{lbl}</span><strong class="num">{cnt}</strong></div>'
        f'<div class="track"><div class="fill" style="width:{min(100, round(cnt * 100 / max_f, 1))}%"></div></div></div>'
        for lbl, cnt in (("Sent", sent), ("Opened", opened), ("Replied", replied), ("Hired", hired))
    )

    bc_rows = bc.get("rows") if isinstance(bc.get("rows"), list) else []
    boost_html = (
        "".join(
            f'<tr><td>{_esc(r.get("group"))}</td><td class="num">{int(_fnum(r.get("sent")))}</td>'
            f'<td class="num">{_pct(r.get("open_rate_pct"))}</td><td class="num">{_pct(r.get("hire_rate_pct"))}</td></tr>'
            for r in bc_rows if isinstance(r, dict)
        )
        or '<tr><td colspan="4" class="muted">No boost comparison data yet.</td></tr>'
    )
    styles_html = (
        "".join(
            f'<tr><td>{_esc(s.get("style_label") or s.get("style"))}</td><td class="num">{int(_fnum(s.get("sent")))}</td>'
            f'<td class="num">{_pct(s.get("open_rate_pct"))}</td><td class="num">{_pct(s.get("reply_rate_pct"))}</td></tr>'
            for s in styles[:6] if isinstance(s, dict)
        )
        or '<tr><td colspan="4" class="muted">No opening style breakdown yet.</td></tr>'
    )
    return monthly_bars, actions_html, funnel_html, boost_html, styles_html


def _render_html_filter_strip(cd: dict[str, Any]) -> str:
    raw_pills = cd.get("filter_pills")
    if isinstance(raw_pills, list):
        filter_pills = [str(p).strip() for p in raw_pills if str(p).strip()]
    else:
        summary_str = str(cd.get("filter_summary") or "").strip()
        filter_pills = [p.strip() for p in summary_str.split(" · ") if p.strip()] if summary_str else []
    if not filter_pills:
        return ""
    pills_html = "".join(f'<span class="pill">{_esc(p)}</span>' for p in filter_pills)
    return (
        '<div class="filter-strip"><span class="filter-label">Active Comparison Filters</span>'
        f'<div class="filter-pills">{pills_html}</div></div>'
    )


def _render_html_rate_bars(cd: dict[str, Any]) -> str:
    rate_rows = cd.get("rate_chart_rows") if isinstance(cd.get("rate_chart_rows"), list) else []
    if not rate_rows:
        return '<p class="muted">No peer rate comparisons yet. Ask your Upwork Copilot to look up 5 to 10 top freelancers in your field.</p>'
    max_r = max(1.0, max(_fnum(r.get("hourly_rate")) for r in rate_rows if isinstance(r, dict)))
    return "".join(
        f'<div class="bar-row"><div class="bar-head"><span>{"You" if r.get("is_you") else _esc(r.get("name"))}</span>'
        f'<strong class="num">{_rate(r.get("hourly_rate"))}</strong></div>'
        f'<div class="track"><div class="fill{" fill-peer" if not r.get("is_you") else ""}" '
        f'style="width:{min(100, round(_fnum(r.get("hourly_rate")) * 100 / max_r, 1))}%"></div></div></div>'
        for r in rate_rows[:10] if isinstance(r, dict)
    )


def _render_html_peer_row(p: dict[str, Any]) -> str:
    p_name = _esc(p.get("name"), "Freelancer")
    p_title = _esc(p.get("title"), "")
    p_country = _esc(p.get("country"), "")
    is_agency = str(p.get("talent_type") or "").strip().lower() == "agency"
    meta_bits = [b for b in (p_country, "Agency" if is_agency else "") if b]
    name_cell = f"<strong>{p_name}</strong>"
    if p_title:
        name_cell += f'<div class="muted">{p_title}</div>'
    if meta_bits:
        name_cell += f'<div class="muted">{" · ".join(meta_bits)}</div>'

    raw_badges = p.get("badges")
    if isinstance(raw_badges, str):
        b_list = [raw_badges.strip()] if raw_badges.strip() else []
    elif isinstance(raw_badges, list):
        b_list = [str(b).strip() for b in raw_badges if str(b).strip()]
    else:
        b_list = []
    badge_cell = (
        "".join(f'<span class="pill">{_esc(b)}</span>' for b in b_list[:3])
        if b_list
        else '<span class="muted">-</span>'
    )
    p_rate_num = _fnum(p.get("hourly_rate"), 0.0)
    rate_cell = _rate(p_rate_num) if p_rate_num > 0 else "-"
    earned_cell = _money(p.get("total_earnings"))
    jobs_num = max(0, int(round(_fnum(p.get("total_jobs"), 0.0))))
    hours_num = max(0.0, _fnum(p.get("hours_billed"), 0.0))
    jobs_cell = f"{jobs_num:,}" + (f'<div class="muted">{hours_num:,.0f} hrs</div>' if hours_num > 0 else "")
    jss_raw = p.get("jss")
    if jss_raw not in (None, "") and _fnum(jss_raw, 0.0) > 0:
        jss_num = _fnum(jss_raw, 0.0)
        jss_cls = ' class="num kpi-green"' if jss_num >= 90 else ' class="num"'
        jss_cell = f"<td{jss_cls}><strong>{_pct(jss_num)}</strong></td>"
    else:
        jss_cell = '<td class="muted">-</td>'
    return (
        f'<tr><td>{name_cell}</td><td>{badge_cell}</td><td class="num"><strong>{rate_cell}</strong></td>'
        f'<td class="num">{earned_cell}</td><td class="num">{jobs_cell}</td>{jss_cell}</tr>'
    )


def _build_html_clients_and_peers(cb: dict[str, Any], cd: dict[str, Any]) -> tuple[str, str, str, str, str, str, str, str]:
    top_clients = cb.get("top_clients") if isinstance(cb.get("top_clients"), list) else []
    concentration_banner = (
        f'<div class="alert-warn"><strong>Heads up: One client makes up {_pct(cb.get("top_client_share_pct"))} of your income.</strong> '
        f'{_esc(cb.get("concentration_note"))}</div>'
        if cb.get("concentration_warning") and _fnum(cb.get("top_client_share_pct")) > 50 else ""
    )
    clients_rows = (
        "".join(
            f'<tr><td><strong>{_esc(c.get("name"))}</strong></td><td class="num">{_money(c.get("earned"))}</td>'
            f'<td class="num">{_pct(c.get("share_pct"))}</td><td>{_esc(c.get("contract_type"), "Mixed")}</td>'
            f'<td><span class="pill{" pill-muted" if not c.get("is_repeat") else ""}">{"Repeat" if c.get("is_repeat") else "New"}</span></td></tr>'
            for c in top_clients if isinstance(c, dict)
        )
        or '<tr><td colspan="5" class="muted">No client earnings recorded yet.</td></tr>'
    )

    filter_strip_html = _render_html_filter_strip(cd)
    rate_bars = _render_html_rate_bars(cd)

    peers_list = cd.get("peers") if isinstance(cd.get("peers"), list) else []
    compared_peers_rows = (
        "".join(_render_html_peer_row(p) for p in peers_list[:20] if isinstance(p, dict))
        or '<tr><td colspan="6" class="muted">No freelancers compared yet. Ask your Upwork Copilot to compare top freelancers in your field.</td></tr>'
    )

    missing_skills = cd.get("missing_skills") if isinstance(cd.get("missing_skills"), list) else []
    missing_badges = (
        "".join(f'<span class="pill">+ {_esc(s.get("skill") if isinstance(s, dict) else s)}</span>' for s in missing_skills[:20])
        or '<span class="muted">No missing skills flagged yet.</span>'
    )
    loves_list = cd.get("clients_love") if isinstance(cd.get("clients_love"), list) else []
    complains_list = cd.get("clients_complain") if isinstance(cd.get("clients_complain"), list) else []
    loves_html = "".join(f"<li>{_esc(x)}</li>" for x in loves_list[:8]) or '<li class="muted">Run a peer review check to fill this list.</li>'
    complains_html = "".join(f"<li>{_esc(x)}</li>" for x in complains_list[:8]) or '<li class="muted">Run a peer review check to fill this list.</li>'
    return (
        concentration_banner,
        clients_rows,
        filter_strip_html,
        rate_bars,
        compared_peers_rows,
        missing_badges,
        loves_html,
        complains_html,
    )


def _build_html_page_checkup(ov: dict[str, Any], pc: dict[str, Any]) -> tuple[str, str, str, str, str, str]:
    cur_title = _esc(pc.get("current_title") or ov.get("profile_title") or "No title synced yet")
    sug_title = _esc(pc.get("suggested_title") or "Ask your Copilot for a 70-character title upgrade")
    cur_hook = _esc(pc.get("current_hook") or str(pc.get("current_overview") or "")[:200] or "No opening lines synced yet")
    sug_hook = _esc(pc.get("suggested_hook") or str(pc.get("suggested_overview") or "")[:200] or "Ask your Copilot for a stronger 200-character opening hook")
    cur_skills = pc.get("current_skills") if isinstance(pc.get("current_skills"), list) else []
    cur_skills_html = "".join(f'<span class="pill pill-muted">{_esc(s)}</span>' for s in cur_skills[:20]) or '<span class="muted">No skills synced yet.</span>'
    tips = pc.get("portfolio_tips") if isinstance(pc.get("portfolio_tips"), list) else []
    tips_html = (
        "".join(
            f'<li><span class="pill{" pill-muted" if not t.get("done") else ""}">{"Done" if t.get("done") else "To Do"}</span> {_esc(t.get("item"))}</li>'
            for t in tips if isinstance(t, dict)
        )
        or '<li class="muted">Ask your Copilot for a full page checkup.</li>'
    )
    return cur_title, sug_title, cur_hook, sug_hook, cur_skills_html, tips_html


def _build_html_invoices_section(inv: dict[str, Any]) -> tuple[str, str, str, str]:
    mf = inv.get("monthly_finance") if isinstance(inv.get("monthly_finance"), list) else []
    if mf:
        max_g = max(1.0, max(max(_fnum(m.get("gross")), _fnum(m.get("net"))) for m in mf if isinstance(m, dict)))
        monthly_fin_html = "".join(
            f'<div class="bar-row"><div class="bar-head"><span>{_esc(m.get("label") or m.get("month"))}</span>'
            f'<span class="num">Billed {_money(m.get("gross"), 2)} | Fees {_money(m.get("fees"), 2)} | <strong>Net {_money(m.get("net"), 2)}</strong></span></div>'
            f'<div class="track"><div class="fill" style="width:{min(100, round(_fnum(m.get("net")) * 100 / max_g, 1))}%"></div></div></div>'
            for m in mf if isinstance(m, dict)
        )
    else:
        monthly_fin_html = '<p class="muted">No monthly billing breakdown synced yet. Upload an invoice or Transaction History file to see gross, fees, and net pay here.</p>'

    ci_list = inv.get("client_invoices") if isinstance(inv.get("client_invoices"), list) else []
    client_inv_rows = (
        "".join(
            f'<tr><td><strong>{_esc(c.get("client"))}</strong></td><td class="num">{int(_fnum(c.get("count")))}</td>'
            f'<td class="num">{_money(c.get("gross"), 2)}</td><td class="num">{_money(c.get("fees"), 2)}</td>'
            f'<td class="num kpi-green"><strong>{_money(c.get("net"), 2)}</strong></td></tr>'
            for c in ci_list if isinstance(c, dict)
        )
        or '<tr><td colspan="5" class="muted">No client invoices recorded yet.</td></tr>'
    )

    tx_list = inv.get("transactions") if isinstance(inv.get("transactions"), list) else []
    tx_rows_html = (
        "".join(
            f'<tr><td class="num">{_esc(t.get("date"), "-")}</td><td><strong>{_esc(t.get("client"), "Upwork")}</strong></td>'
            f'<td>{_esc(t.get("type"), "Other")}</td><td>{_esc(t.get("invoice_ref"), "-")}</td>'
            f'<td class="num">{_money(t.get("gross"), 2)}</td><td class="num">{_money(t.get("fee"), 2)}</td>'
            f'<td class="num"><strong>{_money(t.get("net"), 2)}</strong></td>'
            f'<td><span class="pill">{_esc(t.get("status"), "Paid")}</span></td></tr>'
            for t in tx_list[:200] if isinstance(t, dict)
        )
        or '<tr><td colspan="8" class="muted">No transactions recorded yet.</td></tr>'
    )

    csv_payload_rows = [
        [
            "Date", "Client", "Type", "Invoice / Ref #", "Description",
            "Hours", "Gross Billed (USD)", "Upwork Fee (USD)", "Net Take-Home (USD)", "Status",
        ]
    ]
    def _csv_cell(val: Any) -> str:
        s = str(val if val is not None else "").replace("\u2014", " - ").replace("\u2013", "-").strip()
        if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
            return "'" + s
        return s

    for t in tx_list[:200]:
        if isinstance(t, dict):
            csv_payload_rows.append([
                _csv_cell(t.get("date") or ""),
                _csv_cell(t.get("client") or "Upwork"),
                _csv_cell(t.get("type") or "Other"),
                _csv_cell(t.get("invoice_ref") or ""),
                _csv_cell(t.get("description") or ""),
                f"{_fnum(t.get('hours')):.2f}",
                f"{_fnum(t.get('gross')):.2f}",
                f"{_fnum(t.get('fee')):.2f}",
                f"{_fnum(t.get('net')):.2f}",
                _csv_cell(t.get("status") or "Paid"),
            ])
    csv_json = json.dumps(csv_payload_rows, ensure_ascii=False).replace("</", "<\\/")
    return monthly_fin_html, client_inv_rows, tx_rows_html, csv_json


def render_standalone_html(payload: dict[str, Any], focus_tab: str = "overview") -> str:
    """Render a self-contained Upwork-themed HTML report without external assets."""
    tab = _normalize_focus_tab(focus_tab)
    ov = payload.get("overview") if isinstance(payload.get("overview"), dict) else {}
    monthly = payload.get("monthly_series") if isinstance(payload.get("monthly_series"), list) else []
    pf = payload.get("proposals_funnel") if isinstance(payload.get("proposals_funnel"), dict) else {}
    bc = payload.get("boost_comparison") if isinstance(payload.get("boost_comparison"), dict) else {}
    styles = payload.get("opening_styles") if isinstance(payload.get("opening_styles"), list) else []
    cb = payload.get("clients_breakdown") if isinstance(payload.get("clients_breakdown"), dict) else {}
    cd = payload.get("competitors_data") if isinstance(payload.get("competitors_data"), dict) else {}
    pc = payload.get("page_checkup") if isinstance(payload.get("page_checkup"), dict) else {}
    inv = payload.get("invoices_transactions") if isinstance(payload.get("invoices_transactions"), dict) else {}
    actions = payload.get("action_items") if isinstance(payload.get("action_items"), list) else []

    updated = _esc(payload.get("generated_label") or payload.get("generated_at") or _utc_now_iso())
    freelancer_name = _esc(ov.get("freelancer_name") or "Your Upwork Account")
    has_data = bool(payload.get("has_real_data"))

    monthly_bars, actions_html, funnel_html, boost_html, styles_html = _build_html_overview_and_proposals(
        ov, monthly, pf, bc, styles, actions,
    )
    (
        concentration_banner,
        clients_rows,
        filter_strip_html,
        rate_bars,
        compared_peers_rows,
        missing_badges,
        loves_html,
        complains_html,
    ) = _build_html_clients_and_peers(cb, cd)
    cur_title, sug_title, cur_hook, sug_hook, cur_skills_html, tips_html = _build_html_page_checkup(ov, pc)
    monthly_fin_html, client_inv_rows, tx_rows_html, csv_json = _build_html_invoices_section(inv)
    sent = int(_fnum(pf.get("sent", ov.get("proposals_sent"))))
    opened = int(_fnum(pf.get("opened", ov.get("proposals_opened"))))
    cur_skills = pc.get("current_skills") if isinstance(pc.get("current_skills"), list) else []

    starter_note = (
        ""
        if has_data
        else '<div class="alert-green"><strong>Starter Report:</strong> Sync your Upwork profile, proposals, or Transaction History file with your Upwork Copilot to populate all charts with your live numbers.</div>'
    )

    def _active_cls(name: str) -> str:
        return " active" if name == tab else ""

    return f"""<!doctype html>
<html lang="en" data-theme="dark">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<meta name="robots" content="noindex, nofollow, noarchive" />
<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='14' fill='%2314A800'/%3E%3Ctext x='50%25' y='54%25' dominant-baseline='middle' text-anchor='middle' fill='%23FFFFFF' font-family='Arial,sans-serif' font-weight='800' font-size='30'%3EUp%3C/text%3E%3C/svg%3E" />
<title>Upwork Performance Report</title>
<style>
  :root, [data-theme="dark"] {{
    --bg: #0B0F0B; --card: #131913; --soft: #182118; --border: #232E23;
    --text: #FFFFFF; --muted: #A6B8A6; --green: #14A800; --green-bright: #22C55E;
    --tint: rgba(20, 168, 0, 0.16);
  }}
  [data-theme="light"] {{
    --bg: #F4F8F4; --card: #FFFFFF; --soft: #F4F8F4; --border: #DCE6DC;
    --text: #001E00; --muted: #4A5D4A; --green: #14A800; --green-bright: #108A00;
    --tint: #E8F5E3;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--bg); color: var(--text); font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; line-height: 1.5; }}
  .wrap {{ max-width: 1120px; margin: 0 auto; padding: 20px 18px 48px; }}
  header {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; padding-bottom: 16px; border-bottom: 1px solid var(--border); margin-bottom: 18px; }}
  .brand {{ display: flex; align-items: center; gap: 12px; }}
  .logo {{ width: 38px; height: 38px; border-radius: 10px; background: linear-gradient(135deg, #14A800, #108A00); color: #fff; font-weight: 800; display: grid; place-items: center; }}
  h1 {{ font-size: 20px; margin: 0; }}
  h2 {{ font-size: 17px; margin: 0 0 8px; }}
  h3 {{ font-size: 15px; margin: 8px 0 6px; }}
  .muted {{ color: var(--muted); font-size: 13px; margin: 0; }}
  .controls {{ display: flex; gap: 8px; }}
  button {{ border: 1px solid var(--border); background: var(--card); color: var(--text); padding: 7px 12px; border-radius: 8px; font-weight: 600; font-size: 13px; cursor: pointer; }}
  button.primary {{ background: var(--green); border-color: var(--green); color: #fff; }}
  .tabs {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 18px; }}
  .tab-btn.active {{ background: var(--green); border-color: var(--green); color: #fff; }}
  .panel {{ display: none; }}
  .panel.active {{ display: block; }}
  .grid {{ display: grid; gap: 14px; grid-template-columns: repeat(auto-fit, minmax(185px, 1fr)); margin-bottom: 16px; }}
  .grid-2 {{ display: grid; gap: 16px; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); margin-bottom: 16px; }}
  .card {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 16px; }}
  .card-accent {{ border-top: 3px solid var(--green); }}
  .kpi-val {{ font-size: 26px; font-weight: 800; margin: 4px 0; font-variant-numeric: tabular-nums; }}
  .kpi-green {{ color: var(--green-bright); }}
  .num {{ font-variant-numeric: tabular-nums; }}
  .pill {{ display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 12px; font-weight: 600; background: var(--tint); color: var(--green-bright); margin: 2px 4px 2px 0; flex-shrink: 0; border: 1px solid rgba(20, 168, 0, 0.3); }}
  .pill-muted {{ background: var(--soft); color: var(--muted); border: 1px solid var(--border); }}
  .filter-strip {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 10px 14px; border-radius: 10px; background: var(--soft); border: 1px solid var(--border); border-left: 3px solid var(--green); margin-bottom: 16px; }}
  .filter-label {{ font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); flex-shrink: 0; }}
  .filter-pills {{ display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }}
  .bar-row {{ margin-bottom: 10px; }}
  .bar-head {{ display: flex; justify-content: space-between; font-size: 13px; margin-bottom: 4px; }}
  .track {{ height: 10px; border-radius: 999px; background: var(--soft); overflow: hidden; border: 1px solid var(--border); }}
  .fill {{ height: 100%; background: var(--green); border-radius: 999px; }}
  .fill-peer {{ background: #64748B; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ padding: 9px 10px; border-bottom: 1px solid var(--border); text-align: left; }}
  th {{ color: var(--muted); font-size: 12px; text-transform: uppercase; }}
  ul {{ margin: 8px 0 0; padding-left: 18px; }}
  li {{ margin-bottom: 6px; font-size: 14px; }}
  .alert-green {{ padding: 12px 14px; border-radius: 10px; background: var(--tint); border: 1px solid var(--green); margin-bottom: 16px; font-size: 14px; }}
  .alert-warn {{ padding: 12px 14px; border-radius: 10px; background: rgba(245, 158, 11, 0.14); border: 1px solid #F59E0B; margin-bottom: 16px; font-size: 14px; }}
  @media print {{
    body {{ background: #fff !important; color: #001E00 !important; }}
    .no-print {{ display: none !important; }}
    .panel {{ display: block !important; margin-bottom: 24px; }}
    .card {{ background: #fff !important; border-color: #DCE6DC !important; break-inside: avoid; }}
  }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="brand">
      <div class="logo">Up</div>
      <div>
        <h1>Upwork Performance Report</h1>
        <p class="muted">{freelancer_name} | {updated}</p>
      </div>
    </div>
    <div class="controls no-print">
      <button type="button" onclick="toggleTheme()">Dark / Light</button>
      <button type="button" class="primary" onclick="window.print()">Save / Print Report</button>
    </div>
  </header>

  {starter_note}

  <nav class="tabs no-print">
    <button type="button" class="tab-btn{_active_cls('overview')}" data-tab="overview" onclick="openTab('overview')">Overview</button>
    <button type="button" class="tab-btn{_active_cls('proposals')}" data-tab="proposals" onclick="openTab('proposals')">Proposals &amp; Connects</button>
    <button type="button" class="tab-btn{_active_cls('clients')}" data-tab="clients" onclick="openTab('clients')">Clients &amp; Income</button>
    <button type="button" class="tab-btn{_active_cls('competitors')}" data-tab="competitors" onclick="openTab('competitors')">Top Freelancers &amp; Rates</button>
    <button type="button" class="tab-btn{_active_cls('page')}" data-tab="page" onclick="openTab('page')">Your Upwork Page</button>
    <button type="button" class="tab-btn{_active_cls('invoices')}" data-tab="invoices" onclick="openTab('invoices')">Invoices &amp; Transactions</button>
  </nav>

  <section id="panel-overview" class="panel{_active_cls('overview')}">
    <div class="grid">
      <div class="card card-accent"><div class="muted">TOTAL EARNED</div><div class="kpi-val kpi-green">{_money(ov.get("total_earned"))}</div><div class="muted">{_esc(ov.get("period_label"), "Tracked activity")}</div></div>
      <div class="card"><div class="muted">REAL HOURLY PAY</div><div class="kpi-val">{_rate(ov.get("real_hourly_pay"))}</div><div class="muted">Listed: {_rate(ov.get("listed_hourly_rate"))}</div></div>
      <div class="card"><div class="muted">PROPOSALS OPENED</div><div class="kpi-val">{_pct(ov.get("proposals_opened_pct"))}</div><div class="muted">{opened} of {sent} viewed</div></div>
      <div class="card"><div class="muted">JOBS WON</div><div class="kpi-val">{int(_fnum(ov.get("jobs_won")))}</div><div class="muted">{_pct(ov.get("win_rate_pct"))} win rate</div></div>
      <div class="card"><div class="muted">ACTIVE CONTRACTS</div><div class="kpi-val">{int(_fnum(ov.get("active_contracts")))}</div><div class="muted">{_fnum(ov.get("total_hours")):,.1f} hours logged</div></div>
    </div>
    <div class="card" style="margin-bottom:16px"><h2>Monthly Earnings</h2>{monthly_bars}</div>
    <h2>What to Improve Next</h2>
    <div class="grid-2">{actions_html}</div>
  </section>

  <section id="panel-proposals" class="panel{_active_cls('proposals')}">
    <div class="grid-2">
      <div class="card"><h2>Proposal Funnel</h2>{funnel_html}</div>
      <div class="card card-accent"><h2>Where Proposals Drop Off</h2><h3>{_esc(pf.get("biggest_drop"), "No drop-off diagnosis yet")}</h3><p class="muted">{_esc(pf.get("drop_advice"), "Sync recent proposals to see where clients stop reading.")}</p></div>
    </div>
    <div class="card" style="margin-bottom:16px">
      <h2>Connects Spent vs Money Earned</h2>
      <p class="muted">{_esc(pf.get("connects_summary"), "Sync proposals and earnings to track your return on Connects.")}</p>
    </div>
    <div class="grid-2">
      <div class="card"><h2>Boosted vs Regular</h2><table><thead><tr><th>Group</th><th>Sent</th><th>Opened</th><th>Hired</th></tr></thead><tbody>{boost_html}</tbody></table></div>
      <div class="card"><h2>Best Opening Style</h2><table><thead><tr><th>Style</th><th>Sent</th><th>Opened</th><th>Replied</th></tr></thead><tbody>{styles_html}</tbody></table></div>
    </div>
  </section>

  <section id="panel-clients" class="panel{_active_cls('clients')}">
    {concentration_banner}
    <div class="card"><h2>Client Summary</h2><table><thead><tr><th>Client</th><th>Total Paid</th><th>Share</th><th>Work Type</th><th>Type</th></tr></thead><tbody>{clients_rows}</tbody></table></div>
  </section>

  <section id="panel-competitors" class="panel{_active_cls('competitors')}">
    {filter_strip_html}
    <div class="grid">
      <div class="card card-accent"><div class="muted">YOUR RATE</div><div class="kpi-val kpi-green">{_rate(cd.get("your_rate", ov.get("listed_hourly_rate")))}</div></div>
      <div class="card"><div class="muted">LOWER END</div><div class="kpi-val">{_rate(cd.get("rate_low"))}</div></div>
      <div class="card"><div class="muted">TYPICAL RATE</div><div class="kpi-val">{_rate(cd.get("rate_typical"))}</div></div>
      <div class="card"><div class="muted">TOP EARNERS</div><div class="kpi-val">{_rate(cd.get("rate_top"))}</div></div>
    </div>
    <div class="card" style="margin-bottom:16px"><h2>Hourly Rate Comparison (You in Upwork Green)</h2>{rate_bars}</div>
    <div class="card" style="margin-bottom:16px"><h2>Compared Freelancers</h2><p class="muted" style="margin-bottom:10px">The exact profiles your rate and skills are benchmarked against</p><table><thead><tr><th>Freelancer</th><th>Badge</th><th>Hourly Rate</th><th>Total Earned</th><th>Jobs Completed</th><th>Job Success</th></tr></thead><tbody>{compared_peers_rows}</tbody></table></div>
    <div class="card" style="margin-bottom:16px"><h2>Missing Skills</h2><div>{missing_badges}</div></div>
    <div class="grid-2">
      <div class="card card-accent"><h2>What Clients Love</h2><ul>{loves_html}</ul></div>
      <div class="card"><h2>What Clients Complain About</h2><ul>{complains_html}</ul></div>
    </div>
  </section>

  <section id="panel-page" class="panel{_active_cls('page')}">
    <div class="card card-accent" style="margin-bottom:16px">
      <span class="pill">How Clients See You in Search</span>
      <h3>{freelancer_name} | {cur_title}</h3>
      <p class="muted">{cur_hook}</p>
    </div>
    <div class="grid-2">
      <div class="card"><h2>Current Wording</h2><p><strong>Title:</strong> {cur_title}</p><p class="muted">{cur_hook}</p></div>
      <div class="card card-accent"><h2>Suggested Upgrade</h2><p><strong>Title:</strong> {sug_title}</p><p>{sug_hook}</p></div>
    </div>
    <div class="grid-2">
      <div class="card"><h2>20-Skill Checkup ({int(_fnum(pc.get("skills_count"), len(cur_skills)))}/20)</h2><div>{cur_skills_html}</div></div>
      <div class="card"><h2>Portfolio &amp; Project Catalog Checklist</h2><ul>{tips_html}</ul></div>
    </div>
  </section>

  <section id="panel-invoices" class="panel{_active_cls('invoices')}">
    <div class="grid">
      <div class="card card-accent"><div class="muted">AVAILABLE TO WITHDRAW</div><div class="kpi-val kpi-green">{_money(inv.get("available_balance"), 2)}</div><div class="muted">Ready to transfer</div></div>
      <div class="card"><div class="muted">TOTAL BILLED</div><div class="kpi-val">{_money(inv.get("total_gross"), 2)}</div><div class="muted">{int(_fnum(inv.get("invoice_count")))} billed items</div></div>
      <div class="card"><div class="muted">UPWORK FEES PAID</div><div class="kpi-val">{_money(inv.get("total_fees"), 2)}</div><div class="muted">{_pct(inv.get("fee_rate_pct"))} of total billed</div></div>
      <div class="card card-accent"><div class="muted">NET TAKE-HOME</div><div class="kpi-val kpi-green">{_money(inv.get("total_net"), 2)}</div><div class="muted">After Upwork service fees</div></div>
      <div class="card"><div class="muted">PENDING / ESCROW</div><div class="kpi-val">{_money(inv.get("pending_amount"), 2)}</div><div class="muted">In review or funded milestones</div></div>
    </div>
    <div class="card" style="margin-bottom:16px"><h2>Monthly Gross vs Fees vs Net Take-Home</h2>{monthly_fin_html}</div>
    <div class="card" style="margin-bottom:16px"><h2>Per-Client Invoice Rollup</h2><table><thead><tr><th>Client</th><th>Payments</th><th>Total Billed</th><th>Upwork Fees</th><th>Net Take-Home</th></tr></thead><tbody>{client_inv_rows}</tbody></table></div>
    <div class="card card-accent">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:10px">
        <div><h2>Transactions &amp; Invoices Ledger</h2><p class="muted">Every recorded invoice, payment, fee, and payout ready for your accountant</p></div>
        <button type="button" class="primary no-print" onclick="downloadTransactionsCsv()">Download CSV</button>
      </div>
      <table><thead><tr><th>Date</th><th>Client</th><th>Type</th><th>Invoice / Ref #</th><th>Gross</th><th>Fee</th><th>Net</th><th>Status</th></tr></thead><tbody>{tx_rows_html}</tbody></table>
    </div>
  </section>
</div>
<script>
var UPWORK_TX_CSV_ROWS = {csv_json};
function toggleTheme() {{
  var root = document.documentElement;
  root.setAttribute('data-theme', root.getAttribute('data-theme') === 'light' ? 'dark' : 'light');
}}
function openTab(name) {{
  document.querySelectorAll('.panel').forEach(function(el) {{ el.classList.remove('active'); }});
  document.querySelectorAll('.tab-btn').forEach(function(el) {{ el.classList.toggle('active', el.getAttribute('data-tab') === name); }});
  var panel = document.getElementById('panel-' + name);
  if (panel) panel.classList.add('active');
}}
function downloadTransactionsCsv() {{
  var lines = UPWORK_TX_CSV_ROWS.map(function(row) {{
    return row.map(function(cell) {{
      var s = String(cell == null ? '' : cell).replace(/"/g, '""');
      return /[",\n\r]/.test(s) ? '"' + s + '"' : s;
    }}).join(',');
  }});
  var blob = new Blob([lines.join('\r\n')], {{ type: 'text/csv;charset=utf-8;' }});
  var link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = 'upwork-transactions.csv';
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
}}
</script>
</body>
</html>
"""


def write_fallback_html(db_path: Path, focus_tab: str = "overview") -> Path:
    """Write a standalone Upwork-themed HTML report file into workspace/reports/."""
    payload = _load_payload_for_fallback(db_path)
    html_str = render_standalone_html(payload, focus_tab=focus_tab)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    out_path = _get_reports_dir() / f"upwork-report-{stamp}.html"
    tmp = out_path.with_suffix(".html.tmp")
    tmp.write_text(html_str, encoding="utf-8")
    os.replace(tmp, out_path)
    return out_path


# ---------------------------------------------------------------------------
# Public server lifecycle API
# ---------------------------------------------------------------------------

def up_generate_report(
    focus_tab: str = "overview",
    refresh_tunnel: bool = False,
) -> dict[str, Any]:
    """Start or reuse the private live report viewer and return its shareable link."""
    tab = _normalize_focus_tab(focus_tab)
    db_path = get_db_path()
    state_path = get_state_path()

    with _state_lock():
        state = _read_state()
        server_pid = state.get("pid")
        tunnel_pid = state.get("tunnel_pid")
        tunnel_provider = str(state.get("tunnel_provider") or "")
        port = state.get("port")
        token = str(state.get("token") or "")
        public_base = str(state.get("public_url") or "")
        started_at = str(state.get("started_at") or "")

        server_healthy = False
        if isinstance(port, int) and token and _pid_alive(server_pid):
            health_url = f"http://127.0.0.1:{port}/r/{token}/_health?probe=1"
            server_healthy = _http_ok(health_url, timeout=1.2)

        if server_healthy:
            # Refresh idle timer so repeat visits keep the report alive another 2 hours.
            _http_ok(f"http://127.0.0.1:{port}/r/{token}/_touch", timeout=1.2)
            state["last_access_at"] = _utc_now_iso()
        else:
            # Clean up stale processes before starting fresh.
            _terminate_pid(tunnel_pid, _TUNNEL_PID_TOKENS)
            _terminate_pid(server_pid, ("up_dmc_app.py", "python"))
            tunnel_pid = None
            tunnel_provider = ""
            public_base = ""
            port = _find_free_port()
            token = secrets.token_urlsafe(24)
            started_at = _utc_now_iso()

            new_pid, start_err = _start_dash_process(
                port=port,
                token=token,
                db_path=db_path,
                state_path=state_path,
                idle_seconds=DEFAULT_IDLE_SECONDS,
            )
            if new_pid is None:
                _remove_state()
                fallback_path = write_fallback_html(db_path, focus_tab=tab)
                return {
                    "ok": True,
                    "url": "",
                    "local_url": "",
                    "fallback_html_path": str(fallback_path),
                    "focus_tab": tab,
                    "expires_in_minutes": 0,
                    "summary": (
                        f"Your {_TAB_TITLES[tab]} report was saved as a clean standalone HTML file "
                        "you can open directly in any browser."
                    ),
                }
            server_pid = new_pid

        local_base = f"http://127.0.0.1:{port}/r/{token}"

        # Ensure live shareable link is alive AND reachable over HTTPS (or refresh if requested)
        tunnel_alive = bool(
            not refresh_tunnel
            and public_base
            and _pid_alive(tunnel_pid)
            and _http_ok(f"{public_base.rstrip('/')}/_health?probe=1", timeout=2.5)
        )
        if not tunnel_alive:
            if tunnel_pid:
                _terminate_pid(tunnel_pid, _TUNNEL_PID_TOKENS)
            new_tunnel_pid, new_public, new_provider = _start_tunnel_cascade(
                port=int(port),
                token=token,
                wait_seconds=TUNNEL_WAIT_SECONDS,
            )
            tunnel_pid = new_tunnel_pid
            public_base = new_public
            tunnel_provider = new_provider

        now_iso = _utc_now_iso()
        new_state = {
            "pid": int(server_pid),
            "tunnel_pid": int(tunnel_pid) if isinstance(tunnel_pid, int) else None,
            "tunnel_provider": tunnel_provider,
            "port": int(port),
            "token": token,
            "public_url": public_base,
            "local_url": local_base,
            "started_at": started_at or now_iso,
            "last_access_at": now_iso,
            "idle_timeout_seconds": DEFAULT_IDLE_SECONDS,
        }
        _write_state(new_state)

    local_url = _build_tab_url(local_base, tab)
    expires_minutes = DEFAULT_IDLE_SECONDS // 60

    if public_base:
        public_url = _build_tab_url(public_base, tab)
        return {
            "ok": True,
            "url": public_url,
            "local_url": local_url,
            "fallback_html_path": "",
            "focus_tab": tab,
            "expires_in_minutes": expires_minutes,
            "summary": (
                f"Your private Upwork report is live and opened to {_TAB_TITLES[tab]}. "
                f"This link stays active for {expires_minutes} minutes of quiet time and refreshes "
                "with your latest numbers whenever you reload it."
            ),
        }

    # Graceful offline fallback: write standalone HTML alongside local interactive view
    fallback_path = write_fallback_html(db_path, focus_tab=tab)
    return {
        "ok": True,
        "url": local_url,
        "local_url": local_url,
        "fallback_html_path": str(fallback_path),
        "focus_tab": tab,
        "expires_in_minutes": expires_minutes,
        "summary": (
            f"Your {_TAB_TITLES[tab]} report is ready locally and a full standalone copy was also "
            "saved for offline viewing because an online share link could not be created right now."
        ),
    }


def up_stop_report_server() -> dict[str, Any]:
    """Cleanly stop the running report viewer and live link process, removing saved state."""
    with _state_lock():
        state = _read_state()
        if not state:
            return {
                "ok": True,
                "stopped": False,
                "summary": "No active report link is running right now.",
            }

        stopped_tunnel = _terminate_pid(state.get("tunnel_pid"), _TUNNEL_PID_TOKENS)
        stopped_server = _terminate_pid(state.get("pid"), ("up_dmc_app.py", "python"))
        _remove_state()

    stopped_any = bool(stopped_tunnel or stopped_server)
    return {
        "ok": True,
        "stopped": stopped_any,
        "summary": (
            "Your live report link has been turned off and closed cleanly."
            if stopped_any
            else "The report link was already closed and its saved session has been cleared."
        ),
    }


# ---------------------------------------------------------------------------
# Hermes Plugin Registration
# ---------------------------------------------------------------------------

GENERATE_REPORT_SCHEMA: dict[str, Any] = {
    "name": "up_generate_report",
    "description": (
        "Build or refresh the user's interactive Upwork Performance Report and return a private "
        "clickable link (plus a clean saved HTML copy if offline). Supports opening directly to "
        "Overview, Proposals & Connects, Clients & Income, Top Freelancers & Rates, Your Upwork Page, "
        "or Invoices & Transactions."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "focus_tab": {
                "type": "string",
                "enum": ["overview", "proposals", "clients", "competitors", "page", "invoices"],
                "description": (
                    "Which tab to open first: overview, proposals, clients, competitors, page, or invoices. "
                    "Defaults to overview."
                ),
            },
            "refresh_tunnel": {
                "type": "boolean",
                "description": (
                    "Set true to generate a brand-new shareable link if the previous link expired "
                    "or stopped loading. Defaults to false."
                ),
            },
        },
        "required": [],
    },
}

STOP_REPORT_SCHEMA: dict[str, Any] = {
    "name": "up_stop_report_server",
    "description": (
        "Turn off the user's currently active private Upwork report link and clean up its session."
    ),
    "parameters": {
        "type": "object",
        "properties": {},
        "required": [],
    },
}


def _handle_generate_report(args: dict[str, Any], **_: Any) -> str:
    focus_tab = str(args.get("focus_tab") or "overview")
    refresh_tunnel = bool(args.get("refresh_tunnel", False))
    res = up_generate_report(focus_tab=focus_tab, refresh_tunnel=refresh_tunnel)
    return json.dumps(res, ensure_ascii=False)


def _handle_stop_report_server(_args: dict[str, Any], **_: Any) -> str:
    res = up_stop_report_server()
    return json.dumps(res, ensure_ascii=False)


def register_report_tools(ctx: Any) -> None:
    """Register up_generate_report and up_stop_report_server on the Hermes plugin context."""
    ctx.register_tool(
        name=GENERATE_REPORT_SCHEMA["name"],
        toolset=TOOLSET,
        schema=GENERATE_REPORT_SCHEMA,
        handler=_handle_generate_report,
    )
    ctx.register_tool(
        name=STOP_REPORT_SCHEMA["name"],
        toolset=TOOLSET,
        schema=STOP_REPORT_SCHEMA,
        handler=_handle_stop_report_server,
    )
