"""Bridge to the canonical rule module kept beside the standalone guard hook."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

_RULES_MODULE = "linkedin_agent_guard_rules"
_NET_MODULE = "linkedin_agent_guard_net"


def _load_hook_module(mod_name: str, filename: str) -> ModuleType:
    cached = sys.modules.get(mod_name)
    if cached is not None:
        return cached
    path = Path(__file__).resolve().parents[2] / "agent-hooks" / filename
    spec = importlib.util.spec_from_file_location(mod_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load guard helper from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


rules = _load_hook_module(_RULES_MODULE, "guard_rules.py")
net = _load_hook_module(_NET_MODULE, "guard_net.py")

LOCAL_HOSTS = net.LOCAL_HOSTS
MAX_USER_CRONS = rules.MAX_USER_CRONS
SYSTEM_CRON_PREFIX = rules.SYSTEM_CRON_PREFIX
approval_gate_lock = rules.approval_gate_lock
approval_gate_path = rules.approval_gate_path
consume_live_approval = rules.consume_live_approval
consume_unattached_confirmations = rules.consume_unattached_confirmations
evaluate_live_approval = rules.evaluate_live_approval
extract_chat_id = rules.extract_chat_id
is_active_cron = rules.is_active_cron
is_blocked_host = net.is_blocked_host
is_blocked_ip_address = net.is_blocked_ip_address
is_system_cron = rules.is_system_cron
mutate_approval_gate = rules.mutate_approval_gate
norm_draft_hash = rules.norm_draft_hash
normalize_mode = rules.normalize_mode
pending_confirmations_path = rules.pending_confirmations_path
pop_pending_confirmation = rules.pop_pending_confirmation
queue_pending_confirmation = rules.queue_pending_confirmation
read_approval_gate = rules.read_approval_gate
strip_quote_block = rules.strip_quote_block
write_private_json = rules.write_private_json
