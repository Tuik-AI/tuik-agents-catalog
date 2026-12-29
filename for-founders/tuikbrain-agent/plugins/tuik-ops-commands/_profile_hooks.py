"""Optional TuikBrain-only hooks for tuik-ops-commands.

Bundled ONLY in tuikbrain-agent so non-TuikBrain agents never touch
`.tuikbrain/.env` or inspect TuikBrain's pending OAuth state.
"""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path


def _is_tuikbrain_profile(profile_home: Path) -> bool:
    if profile_home.name.lower() in {"tuikbrain-agent", "tuikbrain"}:
        return True
    return (profile_home / "agent-hooks" / "guard-tuikbrain.py").is_file()


def extra_env_paths(profile_home: Path) -> tuple[Path, ...]:
    """Return secondary `.tuikbrain/.env` ONLY for tuikbrain-agent when it exists."""
    if not _is_tuikbrain_profile(profile_home):
        return ()
    tb_env = profile_home / ".tuikbrain" / ".env"
    return (tb_env,) if tb_env.is_file() else ()


def is_pending_oauth_active(profile_home: Path, chat_id: str) -> bool:
    """Avoid intercepting an active TuikBrain OAuth paste unless an unambiguous key prefix is seen."""
    if not chat_id or not _is_tuikbrain_profile(profile_home):
        return False
    for mod_name, mod in list(sys.modules.items()):
        if "tuikbrain" in mod_name and hasattr(mod, "get_pending_oauth"):
            with contextlib.suppress(Exception):
                if mod.get_pending_oauth(str(chat_id)):
                    return True
    return False
