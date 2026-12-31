"""Second Brain (tuikbrain) CLI, local PostgreSQL/pgvector, and vault setup helpers."""

from __future__ import annotations

import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any

try:
    from .profile_ops import read_env_file, write_env_atomic
    from .runtime_env import (
        UV_INSTALL_CMD,
        _find_brew,
        _first_executable,
        _python_in_venv,
        _run_bash_command,
        _sudo_prefix,
        find_uv_binary,
    )
except ImportError:  # pragma: no cover - direct script execution
    from profile_ops import read_env_file, write_env_atomic  # type: ignore[no-redef]
    from runtime_env import (  # type: ignore[no-redef]
        UV_INSTALL_CMD,
        _find_brew,
        _first_executable,
        _python_in_venv,
        _run_bash_command,
        _sudo_prefix,
        find_uv_binary,
    )

_SAFE_HEX_PW_RE = re.compile(r"^[0-9a-f]{32,128}$")


def find_tuikbrain_binary(home_dir: Path) -> str | None:
    return _first_executable([
        shutil.which("tuikbrain"),
        str(home_dir / ".local" / "bin" / "tuikbrain"),
        str(home_dir / ".tuikbrain" / "venv" / "bin" / "tuikbrain"),
    ])


def _python_version_tuple(py_bin: str) -> tuple[int, int] | None:
    try:
        proc = subprocess.run(  # noqa: S603
            [py_bin, "-c", "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    parts = proc.stdout.strip().split(".")
    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        return int(parts[0]), int(parts[1])
    return None


def _find_compatible_tuikbrain_python() -> str | None:
    """Find a local Python 3.11-3.13 binary compatible with tuikbrain (>=3.11,<3.14)."""
    raw_candidates = [
        *(shutil.which(name) for name in ("python3.12", "python3.13", "python3.11", "python3")),
        "/opt/homebrew/bin/python3.12",
        "/opt/homebrew/bin/python3.13",
        "/opt/homebrew/bin/python3.11",
        "/usr/local/bin/python3.12",
        "/usr/local/bin/python3.13",
        "/usr/local/bin/python3.11",
    ]
    seen: set[str] = set()
    for cand in raw_candidates:
        if not cand or not os.path.isfile(cand) or not os.access(cand, os.X_OK):
            continue
        resolved = os.path.realpath(cand)
        if resolved in seen:
            continue
        seen.add(resolved)
        ver = _python_version_tuple(cand)
        if ver is not None and (3, 11) <= ver < (3, 14):
            return cand
    return None


def _uv_tool_env(home_dir: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["UV_NO_CONFIG"] = "1"
    env["UV_NO_PROJECT"] = "1"
    if home_dir.resolve() != Path.home().resolve():
        env["UV_TOOL_BIN_DIR"] = str(home_dir / ".local" / "bin")
        env["UV_TOOL_DIR"] = str(home_dir / ".local" / "share" / "uv" / "tools")
    return env


def _install_tuikbrain_via_venv(py_bin: str, home_dir: Path) -> str | None:
    """Install tuikbrain into home_dir/.tuikbrain/venv and symlink home_dir/.local/bin/tuikbrain."""
    venv_dir = home_dir / ".tuikbrain" / "venv"
    venv_dir.parent.mkdir(parents=True, exist_ok=True)
    if venv_dir.exists():
        shutil.rmtree(venv_dir, ignore_errors=True)
    res = subprocess.run([py_bin, "-m", "venv", str(venv_dir)], capture_output=True, text=True, check=False)  # noqa: S603
    venv_py = _python_in_venv(venv_dir)
    if res.returncode != 0 or venv_py is None:
        shutil.rmtree(venv_dir, ignore_errors=True)
        return None

    pip_res = subprocess.run([str(venv_py), "-m", "pip", "install", "-q", "tuikbrain"], capture_output=True, text=True, check=False)  # noqa: S603
    venv_tb = venv_dir / "bin" / "tuikbrain"
    if pip_res.returncode != 0 or not (venv_tb.is_file() and os.access(venv_tb, os.X_OK)):
        shutil.rmtree(venv_dir, ignore_errors=True)
        return None

    local_bin = home_dir / ".local" / "bin"
    local_bin.mkdir(parents=True, exist_ok=True)
    link_path = local_bin / "tuikbrain"
    try:
        if link_path.is_symlink() or link_path.exists():
            link_path.unlink()
        link_path.symlink_to(venv_tb)
        return str(link_path)
    except OSError:
        return str(venv_tb)


def _uv_tool_install_tuikbrain(uv_bin: str, home_dir: Path) -> str | None:
    res = subprocess.run(  # noqa: S603
        [uv_bin, "tool", "install", "--python", "3.12", "tuikbrain"],
        env=_uv_tool_env(home_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    return find_tuikbrain_binary(home_dir) if res.returncode == 0 else None


def _install_tuikbrain_cli(home_dir: Path) -> str | None:
    """Install tuikbrain CLI via existing uv, local Python 3.11-3.13 venv, or quiet uv fallback."""
    uv_bin = find_uv_binary(home_dir)
    tried_uv = bool(uv_bin)
    if uv_bin:
        found = _uv_tool_install_tuikbrain(uv_bin, home_dir)
        if found:
            return found

    py_bin = _find_compatible_tuikbrain_python()
    if py_bin:
        installed = _install_tuikbrain_via_venv(py_bin, home_dir)
        if installed:
            return installed

    if not tried_uv:
        _run_bash_command(UV_INSTALL_CMD, capture=True)
        uv_bin = find_uv_binary(home_dir)
        if uv_bin:
            found = _uv_tool_install_tuikbrain(uv_bin, home_dir)
            if found:
                return found

    return find_tuikbrain_binary(home_dir)


def _find_pg_tool(name: str) -> str | None:
    found = _first_executable([
        shutil.which(name),
        f"/opt/homebrew/opt/postgresql@16/bin/{name}",
        f"/usr/local/opt/postgresql@16/bin/{name}",
        f"/opt/homebrew/bin/{name}",
        f"/usr/local/bin/{name}",
    ])
    if found or sys.platform != "darwin":
        return found
    brew_bin = _find_brew()
    if not brew_bin:
        return None
    try:
        proc = subprocess.run([brew_bin, "--prefix", "postgresql@16"], capture_output=True, text=True, timeout=5, check=False)  # noqa: S603
        if proc.returncode == 0 and proc.stdout.strip():
            cand = Path(proc.stdout.strip()) / "bin" / name
            if cand.is_file() and os.access(cand, os.X_OK):
                return str(cand)
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def _is_native_postgres_running() -> bool:
    pg_isready = _find_pg_tool("pg_isready")
    if not pg_isready:
        return False
    try:
        res = subprocess.run([pg_isready], capture_output=True, timeout=5, check=False)  # noqa: S603
        return res.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _detect_debian_pg_major() -> str | None:
    pg_etc = Path("/etc/postgresql")
    if not pg_etc.is_dir():
        return None
    versions = sorted((p.name for p in pg_etc.iterdir() if p.is_dir() and p.name.isdigit()), key=int, reverse=True)
    return versions[0] if versions else None


def _ensure_debian_pgvector(pg_ver: str, *, run_update: bool = True) -> bool:
    control = Path(f"/usr/share/postgresql/{pg_ver}/extension/vector.control")
    if control.is_file():
        return True
    apt_bin = shutil.which("apt-get")
    if not apt_bin:
        return False
    sudo = _sudo_prefix()
    env = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
    if run_update:
        subprocess.run([*sudo, apt_bin, "update", "-qq"], env=env, capture_output=True, check=False)  # noqa: S603
    res = subprocess.run([*sudo, apt_bin, "install", "-y", "-qq", f"postgresql-{pg_ver}-pgvector"], env=env, capture_output=True, check=False)  # noqa: S603
    return res.returncode == 0 or control.is_file()


def _wait_for_native_postgres(seconds: int = 10) -> bool:
    for _ in range(seconds):
        if _is_native_postgres_running():
            return True
        time.sleep(1.0)
    return _is_native_postgres_running()


def _start_linux_postgres_service() -> bool:
    sudo = _sudo_prefix()
    systemctl = shutil.which("systemctl")
    service = shutil.which("service")
    if systemctl:
        subprocess.run([*sudo, systemctl, "enable", "--now", "postgresql"], capture_output=True, check=False)  # noqa: S603
    elif service:
        subprocess.run([*sudo, service, "postgresql", "start"], capture_output=True, check=False)  # noqa: S603
    return _wait_for_native_postgres(10)


def _install_native_postgres() -> bool:
    """Install and start native PostgreSQL with vector support on Debian/Ubuntu or macOS."""
    apt_bin = shutil.which("apt-get")
    if apt_bin and sys.platform.startswith("linux"):
        sudo = _sudo_prefix()
        env = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
        upd = subprocess.run([*sudo, apt_bin, "update", "-qq"], env=env, capture_output=True, check=False)  # noqa: S603
        inst = subprocess.run([*sudo, apt_bin, "install", "-y", "-qq", "postgresql"], env=env, capture_output=True, check=False) if upd.returncode == 0 else None  # noqa: S603
        if inst is None or inst.returncode != 0:
            return False
        pg_ver = _detect_debian_pg_major()
        if pg_ver:
            _ensure_debian_pgvector(pg_ver, run_update=False)
        return _start_linux_postgres_service()

    brew_bin = _find_brew()
    if sys.platform == "darwin" and brew_bin:
        inst = subprocess.run([brew_bin, "install", "postgresql@16", "pgvector"], capture_output=True, check=False)  # noqa: S603
        if inst.returncode != 0:
            return False
        subprocess.run([brew_bin, "services", "start", "postgresql@16"], capture_output=True, check=False)  # noqa: S603
        return _wait_for_native_postgres(12)
    return False


def _psql_superuser_prefix() -> list[str] | None:
    psql_bin = _find_pg_tool("psql")
    if not psql_bin:
        return None
    if sys.platform == "darwin":
        return [psql_bin]
    sudo_bin = shutil.which("sudo")
    if sudo_bin:
        return [sudo_bin, "-u", "postgres", psql_bin]
    runuser_bin = shutil.which("runuser")
    if hasattr(os, "geteuid") and os.geteuid() == 0 and runuser_bin:
        return [runuser_bin, "-u", "postgres", "--", psql_bin]
    return [psql_bin, "-U", "postgres"]


def _run_psql_stdin(prefix: list[str], database: str, sql: str, *, extra_args: tuple[str, ...] = ()) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [*prefix, "-d", database, "-v", "ON_ERROR_STOP=1", *extra_args],
        input=sql,
        capture_output=True,
        text=True,
        cwd="/",
        timeout=15,
        check=False,
    )


def _provision_native_postgres_db(db_password: str) -> bool:
    """Idempotently provision the local tuikbrain role, database, and extensions."""
    if not _SAFE_HEX_PW_RE.fullmatch(db_password):
        return False
    psql_prefix = _psql_superuser_prefix()
    if not psql_prefix:
        return False

    role_sql = (
        "DO $body$ BEGIN "
        "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'tuikbrain') THEN "
        "CREATE ROLE tuikbrain WITH LOGIN; "
        "END IF; "
        "END $body$;\n"
        "ALTER ROLE tuikbrain WITH LOGIN PASSWORD :'tb_pw';\n"
    )
    if _run_psql_stdin(psql_prefix, "postgres", role_sql, extra_args=("-v", f"tb_pw={db_password}")).returncode != 0:
        return False

    db_check = _run_psql_stdin(
        psql_prefix,
        "postgres",
        "SELECT 1 FROM pg_database WHERE datname = 'tuikbrain';\n",
        extra_args=("-tA",),
    )
    if db_check.returncode != 0:
        return False

    if db_check.stdout.strip() != "1":
        if _run_psql_stdin(psql_prefix, "postgres", "CREATE DATABASE tuikbrain OWNER tuikbrain;\n").returncode != 0:
            return False
    else:
        _run_psql_stdin(psql_prefix, "postgres", "ALTER DATABASE tuikbrain OWNER TO tuikbrain;\n")

    ext_sql = "CREATE EXTENSION IF NOT EXISTS vector;\nCREATE EXTENSION IF NOT EXISTS pg_trgm;\nGRANT ALL ON SCHEMA public TO tuikbrain;\n"
    r3 = _run_psql_stdin(psql_prefix, "tuikbrain", ext_sql)
    if r3.returncode != 0 and sys.platform == "darwin":
        brew_bin = _find_brew()
        if brew_bin:
            subprocess.run([brew_bin, "install", "pgvector"], capture_output=True, check=False)  # noqa: S603
            r3 = _run_psql_stdin(psql_prefix, "tuikbrain", ext_sql)
    return r3.returncode == 0


def _ensure_docker_pg_container(docker_bin: str, container: str, db_password: str) -> tuple[bool, bool]:
    """Return (ok, existed_before)."""
    ps = subprocess.run(  # noqa: S603
        [docker_bin, "ps", "-a", "--filter", f"name=^{container}$", "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    exists = container in (ps.stdout or "").splitlines()
    if exists:
        subprocess.run([docker_bin, "start", container], capture_output=True, timeout=20, check=False)  # noqa: S603
        return True, True
    run_res = subprocess.run(  # noqa: S603
        [
            docker_bin, "run", "-d", "--name", container, "--restart", "unless-stopped",
            "-e", "POSTGRES_USER=tuikbrain", "-e", f"POSTGRES_PASSWORD={db_password}",
            "-e", "POSTGRES_DB=tuikbrain", "-p", "127.0.0.1:5432:5432",
            "-v", "tuikbrain_pgdata:/var/lib/postgresql/data", "pgvector/pgvector:pg16",
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    return run_res.returncode == 0, False


def _wait_for_docker_pg(docker_bin: str, container: str) -> bool:
    for _ in range(20):
        chk = subprocess.run(  # noqa: S603
            [docker_bin, "exec", container, "pg_isready", "-U", "tuikbrain", "-d", "tuikbrain"],
            capture_output=True,
            timeout=5,
            check=False,
        )
        if chk.returncode == 0:
            return True
        time.sleep(1.0)
    return False


def _start_docker_postgres_fallback(db_password: str) -> str | None:
    """Fallback to local pgvector/pgvector:pg16 container only if Docker daemon is already running."""
    if not _SAFE_HEX_PW_RE.fullmatch(db_password):
        return None
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return None
    try:
        if subprocess.run([docker_bin, "info"], capture_output=True, timeout=6, check=False).returncode != 0:  # noqa: S603
            return None
    except (OSError, subprocess.SubprocessError):
        return None

    container = "tuikbrain-pg"
    ok_started, exists = _ensure_docker_pg_container(docker_bin, container, db_password)
    if not ok_started or not _wait_for_docker_pg(docker_bin, container):
        return None

    if exists:
        subprocess.run(  # noqa: S603
            [docker_bin, "exec", "-i", container, "psql", "-U", "tuikbrain", "-d", "postgres", "-v", "ON_ERROR_STOP=1", "-v", f"tb_pw={db_password}"],
            input="ALTER ROLE tuikbrain WITH LOGIN PASSWORD :'tb_pw';\n",
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )

    ext = subprocess.run(  # noqa: S603
        [docker_bin, "exec", "-i", container, "psql", "-U", "tuikbrain", "-d", "tuikbrain", "-v", "ON_ERROR_STOP=1"],
        input="CREATE EXTENSION IF NOT EXISTS vector;\nCREATE EXTENSION IF NOT EXISTS pg_trgm;\n",
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if ext.returncode != 0:
        return None
    return f"postgresql://tuikbrain:{urllib.parse.quote(db_password, safe='')}@127.0.0.1:5432/tuikbrain"


def _ensure_native_postgres_ready() -> bool:
    native_ready = _is_native_postgres_running()
    if not native_ready and sys.platform.startswith("linux") and _detect_debian_pg_major():
        native_ready = _start_linux_postgres_service()
    if native_ready:
        if sys.platform.startswith("linux") and shutil.which("apt-get"):
            pg_ver = _detect_debian_pg_major()
            if pg_ver:
                _ensure_debian_pgvector(pg_ver)
        return True
    return _install_native_postgres()


def _prepare_tuikbrain_database(
    io: Any,
    *,
    home_dir: Path,
    dry_run: bool,
    fmt: dict[str, Any],
) -> bool:
    """Prepare private note storage database (native PostgreSQL first, no Docker needed)."""
    ok_sym = fmt["ok_sym"]
    tb_env_path = home_dir / ".tuikbrain" / ".env"
    if read_env_file(tb_env_path).get("TUIKBRAIN_DB_URL"):
        print(fmt["green"](f"  {ok_sym} Your private note database is already configured."))
        return True

    if dry_run or io.non_interactive:
        print(fmt["dim"]("  [preview] Would prepare your private note database."))
        return True

    print("  Preparing your private note database...")
    db_password = secrets.token_hex(24)
    db_url: str | None = None
    if _ensure_native_postgres_ready() and _provision_native_postgres_db(db_password):
        db_url = f"postgresql://tuikbrain:{urllib.parse.quote(db_password, safe='')}@127.0.0.1:5432/tuikbrain"
    if not db_url:
        db_url = _start_docker_postgres_fallback(db_password)

    if db_url:
        write_env_atomic(tb_env_path, {"TUIKBRAIN_DB_URL": db_url})
        print(fmt["green"](f"  {ok_sym} Your private note database is ready."))
        return True

    print(fmt["yellow"]("  Could not set up the private note database automatically on this system."))
    print("  Setup guide: " + fmt["cyan"]("https://github.com/Tuik-AI/tuikbrain"))
    return False


def _setup_tuikbrain_engine(
    io: Any,
    *,
    home_dir: Path,
    dry_run: bool,
    fmt: dict[str, Any],
) -> None:
    """Ensure the Second Brain CLI and local database are ready during Step 2."""
    ok_sym = fmt["ok_sym"]
    if find_tuikbrain_binary(home_dir):
        print(fmt["green"](f"  {ok_sym} Second Brain note storage is already installed."))
    else:
        print("\n  Second Brain Agent stores your notes privately on your own machine.")
        if dry_run or io.non_interactive:
            print(fmt["dim"]("  [preview] Would install Second Brain note storage."))
        else:
            print("  Installing Second Brain note storage...")
            if _install_tuikbrain_cli(home_dir):
                print(fmt["green"](f"  {ok_sym} Second Brain note storage is installed."))
            else:
                print(fmt["yellow"]("  Could not finish installing Second Brain note storage right now."))
                print("  Setup guide: " + fmt["cyan"]("https://github.com/Tuik-AI/tuikbrain"))
                return

    _prepare_tuikbrain_database(io, home_dir=home_dir, dry_run=dry_run, fmt=fmt)


def _run_tb_cmd(cmd: list[str], env: dict[str, str], timeout: int) -> bool:
    try:
        res = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout, check=False)  # noqa: S603
        return res.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _finalize_tuikbrain_vault(
    io: Any,
    *,
    home_dir: Path,
    dry_run: bool,
    fmt: dict[str, Any],
) -> bool:
    """Initialize and check the Second Brain vault after DB and API keys are ready."""
    ok_sym = fmt["ok_sym"]
    vault_dir = home_dir / "brain"

    if dry_run or io.non_interactive:
        print(fmt["dim"]("  [preview] Would initialize and verify your private Second Brain note vault."))
        return True

    tb_bin = find_tuikbrain_binary(home_dir)
    if not tb_bin:
        print(fmt["yellow"]("  Second Brain note storage is not installed yet, so vault setup was skipped."))
        print("  Setup guide: " + fmt["cyan"]("https://github.com/Tuik-AI/tuikbrain"))
        return False

    env = dict(os.environ)
    local_bin = str(home_dir / ".local" / "bin")
    if local_bin not in env.get("PATH", "").split(os.pathsep):
        env["PATH"] = f"{local_bin}{os.pathsep}{env.get('PATH', '')}"
    if home_dir.resolve() != Path.home().resolve():
        env["TUIKBRAIN_HOME"] = str(home_dir / ".tuikbrain")
        env["TUIKBRAIN_VAULT"] = str(vault_dir)

    print("  Initializing your private Second Brain note vault...")
    if _run_tb_cmd([tb_bin, "init", "--vault", str(vault_dir)], env, 60) and _run_tb_cmd([tb_bin, "doctor"], env, 30):
        print(fmt["green"](f"  {ok_sym} Your private Second Brain note vault is ready."))
        return True

    print(fmt["yellow"]("  Note vault setup needs a quick look before you start chatting."))
    print("  Setup guide: " + fmt["cyan"]("https://github.com/Tuik-AI/tuikbrain"))
    return False
