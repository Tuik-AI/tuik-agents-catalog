"""Runtime binary discovery, package installs, and gateway checks for the Tuik installer."""

from __future__ import annotations

import contextlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

UV_INSTALL_CMD = "curl -LsSf https://astral.sh/uv/install.sh | sh"
_CLOUDFLARED_BASE_URL = "https://github.com/cloudflare/cloudflared/releases/latest/download"
_GATEWAY_BAD_STATES = ("inactive", "not running", "stopped", "dead", "failed", "not installed")


def _first_executable(candidates: list[str | None]) -> str | None:
    seen: set[str] = set()
    for cand in candidates:
        if not cand or cand in seen:
            continue
        seen.add(cand)
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def _python_in_venv(venv_dir: Path) -> Path | None:
    for rel in ("bin/python3", "bin/python", "Scripts/python.exe"):
        cand = venv_dir / rel
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand
    return None


def _sudo_prefix() -> list[str]:
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return []
    sudo_bin = shutil.which("sudo")
    return [sudo_bin] if sudo_bin else []


def _find_brew() -> str | None:
    return _first_executable([shutil.which("brew"), "/opt/homebrew/bin/brew", "/usr/local/bin/brew"])


def _run_bash_command(cmd_str: str, *, capture: bool = False) -> subprocess.CompletedProcess[str] | None:
    bash_bin = shutil.which("bash") or "/bin/bash"
    if not os.path.isfile(bash_bin):
        return None
    return subprocess.run(  # noqa: S603
        [bash_bin, "-lc", cmd_str],
        stdin=subprocess.DEVNULL if capture else None,
        capture_output=capture,
        text=capture,
        check=False,
    )


def find_hermes_binary(home_dir: Path) -> str | None:
    return _first_executable([
        shutil.which("hermes"),
        str(home_dir / ".local" / "bin" / "hermes"),
        str(home_dir / ".hermes" / "bin" / "hermes"),
        str(home_dir / ".hermes" / "hermes-agent" / ".hermes" / "bin" / "hermes"),
        str(Path.home() / ".local" / "bin" / "hermes"),
        str(Path.home() / ".hermes" / "bin" / "hermes"),
        "/usr/local/bin/hermes",
    ])


def _find_uv_under_home(base: Path) -> str | None:
    for rel in ((".local", "bin", "uv"), (".cargo", "bin", "uv"), (".hermes", "bin", "uv")):
        local_uv = base.joinpath(*rel)
        if local_uv.is_file() and os.access(local_uv, os.X_OK):
            return str(local_uv)
    tools_dir = base / ".hermes" / "tools"
    if not tools_dir.is_dir():
        return None
    matches = sorted(
        tools_dir.glob("uv-*/uv"),
        key=lambda p: p.stat().st_mtime if p.exists() else 0,
        reverse=True,
    )
    return _first_executable([str(m) for m in matches])


def find_uv_binary(home_dir: Path) -> str | None:
    direct = shutil.which("uv")
    if direct:
        return direct
    for base in dict.fromkeys((home_dir, Path.home())):
        found = _find_uv_under_home(base)
        if found:
            return found
    return _first_executable(["/opt/homebrew/bin/uv", "/usr/local/bin/uv"])


def find_report_tunnel_binary(home_dir: Path) -> str | None:
    """Locate the local helper binary used for private live report and sign-in links."""
    return _first_executable([
        shutil.which("cloudflared"),
        str(home_dir / ".local" / "bin" / "cloudflared"),
        str(Path.home() / ".local" / "bin" / "cloudflared"),
        "/usr/local/bin/cloudflared",
        "/opt/homebrew/bin/cloudflared",
    ])


def _download_trusted_https(url: str, dest_path: str | Path) -> None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != "github.com":
        raise ValueError(f"Blocked download URL: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "tuik-installer/1.0"})  # noqa: S310  # nosec B310
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest_path, "wb") as out:  # noqa: S310  # nosec B310
        shutil.copyfileobj(resp, out)


def _install_cloudflared_linux(url: str, local_bin: Path, target: Path) -> str | None:
    fd, tmp_name = tempfile.mkstemp(prefix=".cloudflared.tmp.", dir=str(local_bin))
    os.close(fd)
    try:
        _download_trusted_https(url, tmp_name)
        os.chmod(tmp_name, 0o700)
        os.replace(tmp_name, target)
        return str(target)
    except (OSError, ValueError):
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        return None


def _install_cloudflared_darwin(url: str, local_bin: Path, target: Path) -> str | None:
    tmp_dir = Path(tempfile.mkdtemp(prefix=".cloudflared.tmp.", dir=str(local_bin)))
    tgz_path = tmp_dir / "cloudflared.tgz"
    try:
        _download_trusted_https(url, tgz_path)
        with tarfile.open(tgz_path, "r:gz") as tf:
            member = next((m for m in tf.getmembers() if m.isfile() and Path(m.name).name == "cloudflared"), None)
            extracted = tf.extractfile(member) if member is not None else None
            if extracted is None:
                return None
            tmp_bin = tmp_dir / "cloudflared"
            with open(tmp_bin, "wb") as out:
                shutil.copyfileobj(extracted, out)
            os.chmod(tmp_bin, 0o700)
            os.replace(tmp_bin, target)
            return str(target)
    except (OSError, ValueError, tarfile.TarError):
        return None
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _install_report_tunnel(home_dir: Path) -> str | None:
    """Silently install cloudflared into ~/.local/bin/cloudflared on Linux or macOS."""
    existing = find_report_tunnel_binary(home_dir)
    if existing:
        return existing

    arch = (platform.machine() or "").lower()
    arch_tag = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(arch)
    if not arch_tag:
        return None

    local_bin = home_dir / ".local" / "bin"
    local_bin.mkdir(parents=True, exist_ok=True)
    target = local_bin / "cloudflared"

    if sys.platform.startswith("linux"):
        return _install_cloudflared_linux(f"{_CLOUDFLARED_BASE_URL}/cloudflared-linux-{arch_tag}", local_bin, target)
    if sys.platform == "darwin":
        return _install_cloudflared_darwin(f"{_CLOUDFLARED_BASE_URL}/cloudflared-darwin-{arch_tag}.tgz", local_bin, target)
    return None


def _extract_selected_venv_python(runtime_py: str, checkout_root: str) -> str | None:
    snippet = (
        f"import sys; sys.path.insert(0, {checkout_root!r}); "
        "from pm.environments import selected_venv, venv_python; "
        f"v = selected_venv({checkout_root!r}); print(venv_python(v) if v else '')"
    )
    try:
        probe = subprocess.run(  # noqa: S603
            [runtime_py, "-I", "-c", snippet],
            capture_output=True,
            text=True,
            timeout=6,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    selected = probe.stdout.strip()
    if not (selected and os.path.isfile(selected) and os.access(selected, os.X_OK)):
        return None
    py3_sibling = Path(selected).parent / "python3"
    return str(py3_sibling) if (py3_sibling.is_file() and os.access(py3_sibling, os.X_OK)) else selected


def _probe_hermes_runtime_command(hermes_bin: str) -> tuple[str | None, str | None]:
    """Return (selected_venv_python, runtime_python_fallback) via `hermes --print-runtime-command`."""
    try:
        proc = subprocess.run(  # noqa: S603
            [hermes_bin, "--print-runtime-command"],
            capture_output=True,
            text=True,
            timeout=6,
            check=False,
        )
        cmd = json.loads(proc.stdout.strip()) if proc.returncode == 0 and proc.stdout.strip().startswith("[") else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None, None
    if not (isinstance(cmd, list) and cmd and isinstance(cmd[0], str) and os.path.isfile(cmd[0])):
        return None, None

    runtime_py = cmd[0]
    code_arg = cmd[3] if len(cmd) >= 4 and isinstance(cmd[3], str) else ""
    match = re.search(r"sys\.path\.insert\(0,\s*['\"]([^'\"]+)['\"]\)", code_arg)
    selected = _extract_selected_venv_python(runtime_py, match.group(1)) if match else None
    return selected, runtime_py


def _find_python_in_hermes_facts(search_homes: list[Path]) -> str | None:
    fact_files = [
        p
        for base in search_homes
        if (base / ".hermes" / "installs").is_dir()
        for p in (base / ".hermes" / "installs").glob("*/facts.json")
    ]
    fact_files.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
    for fpath in fact_files:
        try:
            doc = json.loads(fpath.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        env_dir = doc.get("packages", {}).get("venv", {}).get("environment") if isinstance(doc, dict) else None
        if env_dir:
            py = _python_in_venv(Path(env_dir))
            if py is not None:
                return str(py)
    return None


def _find_python_in_hermes_envs(search_homes: list[Path]) -> str | None:
    env_pythons = [
        p
        for base in search_homes
        if (base / ".hermes" / "installs").is_dir()
        for p in (base / ".hermes" / "installs").glob("*/environments/*/venv/bin/python3")
    ]
    env_pythons.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
    return _first_executable([str(py) for py in env_pythons])


def _find_python_in_shebang(hermes_bin: str | None) -> str | None:
    if not hermes_bin:
        return None
    try:
        lines = Path(hermes_bin).read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return None
    if not lines or not lines[0].startswith("#!") or "python" not in lines[0]:
        return None
    shebang_py = lines[0][2:].strip().split()[0]
    return shebang_py if os.path.isfile(shebang_py) and os.access(shebang_py, os.X_OK) else None


def find_hermes_venv_python(hermes_bin: str | None, home_dir: Path) -> str:
    """Locate Hermes's ACTIVE Python runtime (v1.0.6+ lease-managed venv first)."""
    runtime_py_fallback: str | None = None
    if hermes_bin and os.path.isfile(hermes_bin):
        selected, runtime_py_fallback = _probe_hermes_runtime_command(hermes_bin)
        if selected:
            return selected

    search_homes = list(dict.fromkeys((home_dir, Path.home())))
    for found in (
        _find_python_in_hermes_facts(search_homes),
        _find_python_in_hermes_envs(search_homes),
        runtime_py_fallback if runtime_py_fallback and os.access(runtime_py_fallback, os.X_OK) else None,
        _find_python_in_shebang(hermes_bin),
        _first_executable([
            str(home_dir / ".hermes" / "hermes-agent" / "venv" / "bin" / "python3"),
            "/usr/local/lib/hermes-agent/venv/bin/python3",
        ]),
    ):
        if found:
            return found
    return sys.executable


def _has_usable_git() -> bool:
    git_bin = shutil.which("git")
    if not git_bin:
        return False
    if sys.platform == "darwin" and git_bin == "/usr/bin/git":
        xcode_bin = shutil.which("xcode-select")
        if not xcode_bin:
            return False
        try:
            chk = subprocess.run([xcode_bin, "-p"], capture_output=True, timeout=5, check=False)  # noqa: S603
            if chk.returncode != 0:
                return False
        except (OSError, subprocess.SubprocessError):
            return False
    try:
        res = subprocess.run([git_bin, "--version"], capture_output=True, timeout=5, check=False)  # noqa: S603
        return res.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _ensure_git_macos() -> bool:
    brew_bin = _find_brew()
    if brew_bin:
        print("  Installing git automatically via Homebrew...")
        env = {**os.environ, "HOMEBREW_NO_AUTO_UPDATE": "1"}
        subprocess.run([brew_bin, "install", "git"], env=env, capture_output=True, check=False)  # noqa: S603
        if _has_usable_git():
            return True
    xcode_bin = shutil.which("xcode-select")
    if xcode_bin:
        print("  Installing Apple Command Line Tools (one-time macOS prerequisite)...")
        print("  Click Install in the macOS window if prompted. Setup will continue automatically.")
        subprocess.run([xcode_bin, "--install"], capture_output=True, check=False)  # noqa: S603
        deadline = time.time() + 900
        while time.time() < deadline:
            if _has_usable_git():
                return True
            time.sleep(3)
    return _has_usable_git()


def _ensure_git_linux() -> bool:
    sudo = _sudo_prefix()
    if sudo:
        try:
            chk = subprocess.run([*sudo, "-n", "true"], capture_output=True, timeout=3, check=False)  # noqa: S603
            if chk.returncode != 0:
                return False
        except (OSError, subprocess.SubprocessError):
            return False

    apt_bin = shutil.which("apt-get")
    if apt_bin:
        env = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
        subprocess.run([*sudo, apt_bin, "update", "-qq"], env=env, capture_output=True, check=False)  # noqa: S603
        subprocess.run([*sudo, apt_bin, "install", "-y", "-qq", "git"], env=env, capture_output=True, check=False)  # noqa: S603
        return _has_usable_git()

    pkg_cmds = (
        ("dnf", ("install", "-y", "-q", "git")),
        ("yum", ("install", "-y", "-q", "git")),
        ("pacman", ("-Sy", "--noconfirm", "git")),
        ("apk", ("add", "--no-cache", "git")),
    )
    for mgr, args in pkg_cmds:
        mgr_bin = shutil.which(mgr)
        if mgr_bin:
            subprocess.run([*sudo, mgr_bin, *args], capture_output=True, check=False)  # noqa: S603
            break
    return _has_usable_git()


def _ensure_git_installed() -> bool:
    """Ensure git is available before installing the agent engine."""
    if _has_usable_git():
        return True
    if sys.platform == "darwin":
        return _ensure_git_macos()
    if sys.platform.startswith("linux"):
        return _ensure_git_linux()
    return False


def _ensure_uv_binary(home_dir: Path) -> str | None:
    uv_bin = find_uv_binary(home_dir)
    if uv_bin:
        return uv_bin
    _run_bash_command(UV_INSTALL_CMD, capture=True)
    return find_uv_binary(home_dir)


def _uv_pip_install(uv_bin: str, py_target: str, deps: list[str]) -> bool:
    uv_env = {**os.environ, "UV_NO_CONFIG": "1", "UV_NO_PROJECT": "1"}
    res = subprocess.run(  # noqa: S603
        [uv_bin, "pip", "install", "--quiet", "--python", py_target, *deps],
        env=uv_env,
        check=False,
    )
    return res.returncode == 0


def install_python_packages(py_target: str, deps: list[str], home_dir: Path) -> bool:
    """Install plugin Python dependencies into the active runtime (uv-aware + pip fallback)."""
    if not deps:
        return True
    uv_bin = find_uv_binary(home_dir)
    if uv_bin and _uv_pip_install(uv_bin, py_target, deps):
        return True
    res = subprocess.run([py_target, "-m", "pip", "install", "-q", *deps], check=False)  # noqa: S603
    if res.returncode == 0:
        return True
    if not uv_bin:
        uv_bin = _ensure_uv_binary(home_dir)
        if uv_bin:
            return _uv_pip_install(uv_bin, py_target, deps)
    return False


def _verify_gateway_running(hermes_bin: str, slug: str) -> bool:
    """Confirm the installed gateway service is actively running."""
    try:
        res = subprocess.run(  # noqa: S603
            [hermes_bin, "--profile", slug, "gateway", "status"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if res.returncode != 0:
            return False
        combined = f"{res.stdout}\n{res.stderr}".lower()
        return not any(bad in combined for bad in _GATEWAY_BAD_STATES)
    except (OSError, subprocess.SubprocessError):
        return False
