"""Profile paths, constants, and tool-path bootstrap for the Telegram plugin."""

from __future__ import annotations

import os
from pathlib import Path
import sys

LINKEDIN_PROFILE = Path(__file__).resolve().parents[2].name
SLOW_TURN_DELAY_S = 5.0

_TOOLS_DIR = str(Path(__file__).resolve().parents[1] / "linkedin-tools")
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

_PLUGIN_DIR = str(Path(__file__).resolve().parent)
if _PLUGIN_DIR not in sys.path:
    sys.path.insert(0, _PLUGIN_DIR)


def profile_dir() -> Path:
    override = os.environ.get("LINKEDIN_AGENT_PROFILE_DIR", "").strip()
    if override:
        return Path(override).resolve()
    return Path(__file__).resolve().parents[2]


def state_db_path() -> Path:
    hermes_home = os.environ.get("HERMES_HOME", "")
    if hermes_home and Path(hermes_home).name == LINKEDIN_PROFILE:
        return Path(hermes_home) / "state.db"
    return profile_dir() / "state.db"


def cron_jobs_file() -> Path:
    hermes_home = os.environ.get("HERMES_HOME", "")
    if hermes_home and Path(hermes_home).name == LINKEDIN_PROFILE:
        return Path(hermes_home) / "cron" / "jobs.json"
    return profile_dir() / "cron" / "jobs.json"
