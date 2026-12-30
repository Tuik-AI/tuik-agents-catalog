"""Clean confirm-first HITL write gate for Upwork Agent.

Tracks turn-scoped approval state per Telegram chat/thread/user in ``workspace/write_gate.json``
(shared with the standalone ``agent-hooks/guard-upwork.py`` subprocess) and one-shot pending
confirmations for destructive local actions (e.g. deleting reminders).
"""

from __future__ import annotations

from collections.abc import Iterator
import contextlib
import hashlib
import importlib
import importlib.util
import json
import logging
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import time
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX fallback
    fcntl = None  # type: ignore[assignment]

logger = logging.getLogger("upwork_guard.write_gate")

PROFILE_HOME = Path(__file__).resolve().parents[2]
GATE_FILE = PROFILE_HOME / "workspace" / "write_gate.json"
CONFIRMATIONS_FILE = PROFILE_HOME / "workspace" / "pending_confirmations.json"

DEFAULT_SCOPE = "default"
MAX_SCOPES = 200
SCOPE_TTL_SEC = 7 * 86400
DUPLICATE_WINDOW_SEC = 10 * 60
APPROVAL_WINDOW_SEC = 5 * 60
CONFIRMATION_TTL_SEC = 10 * 60
MAX_PENDING_CONFIRMATIONS = 16


def _load_sibling(name: str) -> Any:
    if __package__ and __package__ in sys.modules:
        with contextlib.suppress(Exception):
            return importlib.import_module(f".{name}", package=__package__)
    parent = Path(__file__).resolve().parent
    tag = hashlib.sha256(str(parent).encode("utf-8")).hexdigest()[:12]
    mod_name = f"upwork_guard_{tag}_{name}"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, parent / f"{name}.py")
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_i18n = _load_sibling("_i18n")
_decision = _load_sibling("decision_api")

# ── Tool classification (kept 100% synced with agent-hooks/guard-upwork.py) ─────────────────

UPWORK_ALWAYS_READ_TOOLS = frozenset({
    "mcp__upwork__list_resources",
    "mcp__upwork__read_resource",
    "upwork__list_accounts",
    "upwork__get_account",
    "upwork__get_agency",
    "upwork__get_agency_dashboard",
    "upwork__get_client_dashboard",
    "upwork__get_client_financials",
    "upwork__get_freelancer_dashboard",
    "upwork__get_freelancer_financials",
    "upwork__get_freelancer_work",
    "upwork__get_job_posting",
    "upwork__get_messages",
    "upwork__get_preview",
    "upwork__get_profile",
    "upwork__get_rate_insights",
    "upwork__get_tool_help",
    "upwork__get_upload_status",
    "upwork__find_freelancers",
    "upwork__find_jobs",
    "upwork__find_saved_jobs",
    "upwork__list_client_invitations",
    "upwork__list_client_proposals",
    "upwork__list_contracts",
    "upwork__list_freelancer_proposals",
    "upwork__list_milestones",
    "upwork__list_offers",
    "upwork__search_help_center",
})

UPWORK_ALWAYS_WRITE_TOOLS = frozenset({
    "upwork__confirm_preview",
    "upwork__send_message",
    "upwork__update_account",
    "upwork__update_agency",
    "upwork__post_job",
    "upwork__manage_job",
    "upwork__update_contract",
    "upwork__end_contract",
    "upwork__respond_to_offer",
    "upwork__submit_milestones",
    "upwork__manage_invitations",
    "upwork__manage_interviews",
    "upwork__manage_attachments",
    "upwork__start_attachment_upload",
    "upwork__confirm_attachment_upload",
    "upwork__submit_feedback",
})

# Multi-action Upwork MCP tools: allow listed READ sub-actions freely; require HITL for all other actions.
UPWORK_MULTI_ACTION_READ_SUBACTIONS: dict[str, frozenset[str]] = {
    "upwork__manage_proposals": frozenset({"preview", "get", "list", "get_preview", "list_highlights"}),
    "upwork__manage_meetings": frozenset({
        "list", "list_meetings", "upcoming", "list_recaps",
        "get_meeting_summary", "get_full_transcript", "free_slots", "get",
    }),
    "upwork__manage_portfolio": frozenset({"list", "get"}),
    "upwork__update_profile": frozenset({"list_certificates", "get", "list", "preview"}),
    "upwork__boost_profile": frozenset({"get_status", "get", "list", "status"}),
    "upwork__manage_offers": frozenset({"get", "list"}),
    "upwork__manage_milestones": frozenset({"get", "list"}),
    "upwork__manage_talent_lists": frozenset({"list_lists", "list_talents", "lists_for_talent", "list", "get"}),
    "upwork__manage_client_proposals": frozenset({"decline_reasons", "list", "get"}),
    "upwork__invite_freelancer": frozenset({"list_jobs", "list", "get"}),
    "upwork__manage_uma_shortlist": frozenset({"check", "status", "list", "get"}),
    "upwork__save_job": frozenset({"hide_status", "list", "get"}),
    "upwork__set_tool_mode": frozenset({"get"}),
    "upwork__set_tool_permission": frozenset({"get"}),
    "upwork__agency_rooms": frozenset({"", "list", "get", "read"}),
}

REPORT_TOOLS_NO_HITL = frozenset({
    "up_generate_report",
    "up_stop_report_server",
    "up_upwork_auth_start",
    "up_upwork_auth_complete",
    "up_read_invoice_file",
    "up_export_transactions_csv",
})

CALENDAR_READ_ACTIONS = frozenset({
    "list_events", "list", "get_event", "get", "find_slots", "free_slots", "availability", "status",
})
ENRICH_FREE_ACTIONS = frozenset({
    "estimate", "estimate_cost", "preview", "status", "list", "get", "cache_only",
})
CRM_READ_ACTIONS = frozenset({"list", "read", "get", "status", "search"})
EMAIL_READ_ACTIONS = frozenset({"list_drafts", "preview", "status"})

_DUPLICATE_GUARD_TOOLS = frozenset({
    "up_send_email",
    "up_crm_sync_contact",
    "up_calendar_action",
    "upwork__send_message",
    "upwork__confirm_preview",
})

_PREVIEW_FIELD_RE = re.compile(r"^\s*(?:[-•*]\s*)?\*{1,2}([^*:\n]{1,40}):\*{1,2}\s*(.+?)\s*$")
_ALT_FIELD_RE = re.compile(r"^\s*(?:[-•*]\s*)?\*{1,2}([^*:\n]{1,40})\*{1,2}:\s*(.+?)\s*$")


def canonical_tool_name(tool_name: str) -> str:
    """Normalize Hermes MCP prefixed Upwork tool names into canonical `upwork__<name>` form."""
    name = (tool_name or "").strip()
    if name in {"mcp__upwork__list_resources", "mcp__upwork__read_resource"}:
        return name
    for prefix in ("mcp__upwork__upwork__", "mcp_upwork_upwork__", "mcp__upwork__"):
        if name.startswith(prefix):
            return "upwork__" + name[len(prefix):]
    return name


def _extract_action(args: dict[str, Any] | None) -> str:
    if not isinstance(args, dict):
        return ""
    raw = args.get("action")
    if raw is None and isinstance(args.get("params"), dict):
        raw = args["params"].get("action")
    return str(raw or "").strip().lower()


def _enrich_batch_size(args: dict[str, Any] | None) -> int:
    if not isinstance(args, dict):
        return 0
    if args.get("use_saved_contacts") is True:
        try:
            lim = int(args.get("limit") or 10)
            return max(lim, 2)
        except (TypeError, ValueError):
            return 2
    for key in ("contacts", "people", "items", "targets", "records", "names"):
        val = args.get(key)
        if isinstance(val, list):
            return len(val)
    for key in ("batch_size", "count", "limit"):
        raw = args.get(key)
        try:
            n = int(raw)  # type: ignore[arg-type]
            if n > 0:
                return n
        except (TypeError, ValueError):
            pass
    return 1 if any(args.get(k) for k in ("name", "full_name", "linkedin_url", "email", "company", "contact_key", "domain")) else 0


def requires_confirmation(tool_name: str, args: dict[str, Any] | None = None) -> bool:
    """Return True iff the tool invocation is a write, external send, or paid lookup requiring HITL."""
    canon = canonical_tool_name(tool_name)
    a = args if isinstance(args, dict) else {}

    if canon in REPORT_TOOLS_NO_HITL or canon in UPWORK_ALWAYS_READ_TOOLS:
        return False
    if canon in UPWORK_ALWAYS_WRITE_TOOLS:
        return True
    if canon in UPWORK_MULTI_ACTION_READ_SUBACTIONS:
        act = _extract_action(a)
        return act not in UPWORK_MULTI_ACTION_READ_SUBACTIONS[canon]

    if canon == "up_send_email":
        return _extract_action(a) not in EMAIL_READ_ACTIONS
    if canon == "up_crm_sync_contact":
        return _extract_action(a) not in CRM_READ_ACTIONS
    if canon == "up_calendar_action":
        return _extract_action(a) not in CALENDAR_READ_ACTIONS
    if canon == "up_enrich_contacts":
        act = _extract_action(a)
        if act in ENRICH_FREE_ACTIONS:
            return False
        if a.get("estimate_only") is True or a.get("dry_run") is True or a.get("cache_only") is True:
            return False
        if _enrich_batch_size(a) > 1:
            return True
        return not (a.get("paid") is False or a.get("free_only") is True)

    return False


def preview_kind_for_tool(tool_name: str) -> str:
    canon = canonical_tool_name(tool_name)
    if canon == "up_send_email":
        return "email_send"
    if canon == "up_crm_sync_contact":
        return "crm_sync"
    if canon == "up_calendar_action":
        return "calendar_write"
    if canon == "up_enrich_contacts":
        return "paid_enrich"
    if canon.startswith("upwork__"):
        return "upwork_write"
    return "generic_write"


def _default_state() -> dict[str, Any]:
    return {
        "enforced": True,
        "current_turn_seq": 0,
        "preview_turn_seq": 0,
        "preview_active": False,
        "preview_kind": "",
        "preview_fields": {},
        "preview_summary": "",
        "active_scope": "",
        "button_approved": False,
        "turn_confirmed": False,
        "approved_until": 0.0,
        "last_user_text": "",
        "recent_writes": [],
        "updated_at": 0.0,
    }


def make_scope_key(
    chat_id: str = "",
    thread_id: str | None = None,
    user_id: str = "",
    *,
    scope_key: str = "",
) -> str:
    """Build a canonical per-(chat_id, thread_id, user_id) scope key."""
    if scope_key and str(scope_key).strip():
        return str(scope_key).strip()
    cid = str(chat_id or "").strip()
    tid = str(thread_id or "").strip()
    uid = str(user_id or "").strip()
    if cid or tid or uid:
        return f"{cid}:{tid}:{uid}"
    return DEFAULT_SCOPE


@contextlib.contextmanager
def _file_lock(path: Path, *, exclusive: bool) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    with open(lock_path, "a+", encoding="utf-8") as lock_fh:
        if fcntl is not None:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        try:
            yield
        finally:
            if fcntl is not None:
                with contextlib.suppress(OSError):
                    fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.flush()
            with contextlib.suppress(OSError):
                os.fsync(fh.fileno())
        with contextlib.suppress(OSError):
            os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, path)
    except Exception:
        with contextlib.suppress(OSError):
            tmp_path.unlink(missing_ok=True)
        raise


def _read_store_unlocked(path: Path) -> tuple[dict[str, Any], bool]:
    empty: dict[str, Any] = {"version": 2, "scopes": {}, "updated_at": 0.0}
    if not path.exists():
        return empty, False
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty, False
    if not isinstance(raw, dict):
        return empty, False
    if isinstance(raw.get("scopes"), dict):
        return raw, True
    legacy = {**_default_state(), **raw}
    return {"version": 2, "scopes": {DEFAULT_SCOPE: legacy}, "updated_at": float(raw.get("updated_at") or 0.0)}, True


def _prune_scopes(scopes: dict[str, Any]) -> dict[str, Any]:
    now = time.time()
    kept = {
        k: v
        for k, v in scopes.items()
        if isinstance(v, dict)
        and (
            k == DEFAULT_SCOPE
            or not v.get("updated_at")
            or (now - float(v.get("updated_at") or 0.0)) <= SCOPE_TTL_SEC
        )
    }
    if len(kept) > MAX_SCOPES:
        ordered = sorted(
            kept.items(),
            key=lambda kv: (kv[0] == DEFAULT_SCOPE, float(kv[1].get("updated_at") or 0.0)),
            reverse=True,
        )
        kept = dict(ordered[:MAX_SCOPES])
    return kept


def _select_scope_entry(scopes: dict[str, Any], skey: str, chat_id: str = "") -> dict[str, Any] | None:
    cand = scopes.get(skey)
    if isinstance(cand, dict):
        return cand
    # Match by chat_id prefix when hook payload lacks thread_id or user_id
    cid = str(chat_id or (skey.split(":", 1)[0] if ":" in skey else "")).strip()
    if cid:
        best: dict[str, Any] | None = None
        best_ts = -1.0
        for key, val in scopes.items():
            if not isinstance(val, dict):
                continue
            if key == cid or key.startswith(f"{cid}:"):
                ts = float(val.get("updated_at") or 0.0)
                if ts > best_ts:
                    best_ts = ts
                    best = val
        if best is not None:
            return best
    return None


def read_gate(
    gate_file: Path | None = None,
    *,
    scope_key: str = "",
    chat_id: str = "",
    thread_id: str | None = None,
    user_id: str = "",
) -> dict[str, Any]:
    path = gate_file or GATE_FILE
    skey = make_scope_key(chat_id, thread_id, user_id, scope_key=scope_key)
    try:
        with _file_lock(path, exclusive=False):
            store, ok = _read_store_unlocked(path)
    except OSError:
        return _default_state()
    if not ok:
        return _default_state()
    entry = _select_scope_entry(store.get("scopes") or {}, skey, chat_id=chat_id)
    return {**_default_state(), **entry} if isinstance(entry, dict) else _default_state()


def reset_gate(
    gate_file: Path | None = None,
    *,
    scope_key: str = "",
    chat_id: str = "",
    thread_id: str | None = None,
    user_id: str = "",
) -> None:
    path = gate_file or GATE_FILE
    skey = make_scope_key(chat_id, thread_id, user_id, scope_key=scope_key)
    now = time.time()
    try:
        with _file_lock(path, exclusive=True):
            store, _ok = _read_store_unlocked(path)
            scopes = dict(store.get("scopes") or {})
            state = _default_state()
            state["active_scope"] = skey
            state["updated_at"] = now
            scopes[skey] = state
            _atomic_write_json(path, {"version": 2, "scopes": _prune_scopes(scopes), "updated_at": now})
    except OSError:
        pass


def extract_preview_fields(reply_text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for raw in (reply_text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _PREVIEW_FIELD_RE.match(line) or _ALT_FIELD_RE.match(line)
        if not m:
            continue
        k, v = m.group(1).strip(), m.group(2).strip()
        if k and len(fields) < 12:
            fields[k] = "" if v.lower() == "not set" else v
    return fields


def _apply_turn_transition(
    state: dict[str, Any],
    *,
    user_text: str,
    verdict: str | None,
    button_approved: bool,
    skey: str,
    now: float,
) -> dict[str, Any]:
    state["enforced"] = True
    state["current_turn_seq"] = int(state.get("current_turn_seq") or 0) + 1
    state["last_user_text"] = (user_text or "").strip()[:500]
    state["active_scope"] = skey
    state["button_approved"] = bool(button_approved)
    if button_approved or (state.get("preview_active") and verdict == "approve"):
        state["turn_confirmed"] = True
        state["approved_until"] = now + APPROVAL_WINDOW_SEC
    elif state.get("preview_active") and verdict == "reject":
        state["turn_confirmed"] = False
        state["preview_active"] = False
        state["approved_until"] = 0.0
    elif state.get("preview_active") and verdict is not None:
        # User asked a clarifying question or requested a tweak: keep preview_active, do not approve yet.
        state["turn_confirmed"] = False
        state["approved_until"] = 0.0
    else:
        state["turn_confirmed"] = False
        state["approved_until"] = 0.0
    state["updated_at"] = now
    return state


def begin_user_turn(
    user_text: str,
    *,
    scope_key: str = "",
    chat_id: str = "",
    thread_id: str | None = None,
    user_id: str = "",
    button_approved: bool = False,
    gate_file: Path | None = None,
) -> dict[str, Any]:
    path = gate_file or GATE_FILE
    skey = make_scope_key(chat_id, thread_id, user_id, scope_key=scope_key)
    pre_state = read_gate(path, scope_key=skey, chat_id=chat_id)
    verdict: str | None = None
    if not button_approved and pre_state.get("preview_active") and (user_text or "").strip():
        if _decision is not None:
            verdict = _decision.classify_user_approval(user_text, str(pre_state.get("preview_summary") or ""))
        else:
            verdict = "other"

    now = time.time()
    try:
        with _file_lock(path, exclusive=True):
            store, _ok = _read_store_unlocked(path)
            scopes = dict(store.get("scopes") or {})
            raw_scope = _select_scope_entry(scopes, skey, chat_id=chat_id)
            state = {**_default_state(), **(raw_scope if isinstance(raw_scope, dict) else {})}
            state = _apply_turn_transition(
                state,
                user_text=user_text,
                verdict=verdict,
                button_approved=button_approved,
                skey=skey,
                now=now,
            )
            scopes[skey] = state
            _atomic_write_json(path, {"version": 2, "scopes": _prune_scopes(scopes), "updated_at": now})
            return state
    except OSError:
        return pre_state


def approve_via_button(
    *,
    scope_key: str = "",
    chat_id: str = "",
    thread_id: str | None = None,
    user_id: str = "",
    gate_file: Path | None = None,
) -> dict[str, Any]:
    path = gate_file or GATE_FILE
    skey = make_scope_key(chat_id, thread_id, user_id, scope_key=scope_key)
    now = time.time()
    try:
        with _file_lock(path, exclusive=True):
            store, _ok = _read_store_unlocked(path)
            scopes = dict(store.get("scopes") or {})
            raw_scope = _select_scope_entry(scopes, skey, chat_id=chat_id)
            state = {**_default_state(), **(raw_scope if isinstance(raw_scope, dict) else {})}
            state["enforced"] = True
            state["current_turn_seq"] = max(int(state.get("current_turn_seq") or 0), int(state.get("preview_turn_seq") or 0)) + 1
            state["button_approved"] = True
            state["turn_confirmed"] = True
            state["approved_until"] = now + APPROVAL_WINDOW_SEC
            state["active_scope"] = skey
            state["updated_at"] = now
            scopes[skey] = state
            _atomic_write_json(path, {"version": 2, "scopes": _prune_scopes(scopes), "updated_at": now})
            return state
    except OSError:
        return _default_state()


def reject_via_button(
    *,
    scope_key: str = "",
    chat_id: str = "",
    thread_id: str | None = None,
    user_id: str = "",
    gate_file: Path | None = None,
) -> dict[str, Any]:
    path = gate_file or GATE_FILE
    skey = make_scope_key(chat_id, thread_id, user_id, scope_key=scope_key)
    now = time.time()
    try:
        with _file_lock(path, exclusive=True):
            store, _ok = _read_store_unlocked(path)
            scopes = dict(store.get("scopes") or {})
            raw_scope = _select_scope_entry(scopes, skey, chat_id=chat_id)
            state = {**_default_state(), **(raw_scope if isinstance(raw_scope, dict) else {})}
            state["enforced"] = True
            state["preview_active"] = False
            state["button_approved"] = False
            state["turn_confirmed"] = False
            state["approved_until"] = 0.0
            state["active_scope"] = skey
            state["updated_at"] = now
            scopes[skey] = state
            _atomic_write_json(path, {"version": 2, "scopes": _prune_scopes(scopes), "updated_at": now})
            return state
    except OSError:
        return _default_state()


def record_preview_shown(
    reply_text: str,
    *,
    preview_kind: str = "generic_write",
    scope_key: str = "",
    chat_id: str = "",
    thread_id: str | None = None,
    user_id: str = "",
    gate_file: Path | None = None,
) -> dict[str, Any]:
    path = gate_file or GATE_FILE
    skey = make_scope_key(chat_id, thread_id, user_id, scope_key=scope_key)
    now = time.time()
    try:
        with _file_lock(path, exclusive=True):
            store, _ok = _read_store_unlocked(path)
            scopes = dict(store.get("scopes") or {})
            raw_scope = _select_scope_entry(scopes, skey, chat_id=chat_id)
            state = {**_default_state(), **(raw_scope if isinstance(raw_scope, dict) else {})}
            state["enforced"] = True
            seq = int(state.get("current_turn_seq") or 0)
            state["preview_turn_seq"] = max(seq, 1)
            state["preview_active"] = True
            state["preview_kind"] = str(preview_kind or "generic_write").strip().lower()
            state["preview_fields"] = extract_preview_fields(reply_text)
            state["preview_summary"] = (reply_text or "").strip()[:1800]
            state["active_scope"] = skey
            state["button_approved"] = False
            state["turn_confirmed"] = False
            state["approved_until"] = 0.0
            state["updated_at"] = now
            scopes[skey] = state
            _atomic_write_json(path, {"version": 2, "scopes": _prune_scopes(scopes), "updated_at": now})
            return state
    except OSError:
        return _default_state()


def consume_approval(
    *,
    action_sig: str = "",
    scope_key: str = "",
    chat_id: str = "",
    thread_id: str | None = None,
    user_id: str = "",
    gate_file: Path | None = None,
) -> None:
    """Record a completed write and clear preview_active so the next user turn requires a fresh preview."""
    path = gate_file or GATE_FILE
    skey = make_scope_key(chat_id, thread_id, user_id, scope_key=scope_key)
    now = time.time()
    try:
        with _file_lock(path, exclusive=True):
            store, _ok = _read_store_unlocked(path)
            scopes = dict(store.get("scopes") or {})
            raw_scope = _select_scope_entry(scopes, skey, chat_id=chat_id)
            state = {**_default_state(), **(raw_scope if isinstance(raw_scope, dict) else {})}
            state["preview_active"] = False
            recent = [
                item for item in (state.get("recent_writes") or [])
                if isinstance(item, dict) and now - float(item.get("ts") or 0.0) < DUPLICATE_WINDOW_SEC
            ]
            if action_sig:
                recent.append({"sig": action_sig, "scope": skey, "ts": now})
            state["recent_writes"] = recent[-20:]
            state["updated_at"] = now
            scopes[skey] = state
            _atomic_write_json(path, {"version": 2, "scopes": _prune_scopes(scopes), "updated_at": now})
    except OSError:
        pass


def build_action_signature(tool_name: str, args: dict[str, Any] | None = None) -> str:
    canon = canonical_tool_name(tool_name)
    if canon not in _DUPLICATE_GUARD_TOOLS or not isinstance(args, dict):
        return ""
    if canon == "up_send_email":
        return f"{canon}:{args.get('to', '')}:{args.get('subject', '')}"
    if canon == "up_crm_sync_contact":
        return f"{canon}:{args.get('app', args.get('crm', ''))}:{args.get('email', args.get('name', ''))}"
    if canon == "up_calendar_action":
        return f"{canon}:{args.get('action', '')}:{args.get('title', args.get('summary', ''))}:{args.get('start', '')}"
    if canon == "upwork__send_message":
        params = args.get("params") if isinstance(args.get("params"), dict) else args
        body = str(params.get("message") or params.get("text") or "")[:120]
        return f"{canon}:{params.get('room_id', '')}:{hashlib.sha256(body.encode('utf-8')).hexdigest()[:12]}"
    if canon == "upwork__confirm_preview":
        params = args.get("params") if isinstance(args.get("params"), dict) else args
        return f"{canon}:{params.get('preview_id', args.get('preview_id', ''))}"
    return ""


def _is_state_approved(state: dict[str, Any]) -> bool:
    if state.get("button_approved") is True:
        return True
    preview_seq = int(state.get("preview_turn_seq") or 0)
    current_seq = int(state.get("current_turn_seq") or 0)
    if preview_seq > 0 and current_seq > preview_seq and state.get("turn_confirmed") is True:
        return True
    return time.time() < float(state.get("approved_until") or 0.0)


def _is_duplicate_write(state: dict[str, Any], sig: str, skey: str) -> bool:
    if not sig:
        return False
    now = time.time()
    for item in state.get("recent_writes") or []:
        if not isinstance(item, dict) or item.get("sig") != sig:
            continue
        if now - float(item.get("ts") or 0.0) >= DUPLICATE_WINDOW_SEC:
            continue
        item_scope = str(item.get("scope") or "")
        if not item_scope or item_scope == skey:
            return True
    return False


def _block_message_for_tool(tool_name: str, lang: str | None = None) -> str:
    kind = preview_kind_for_tool(tool_name)
    key_map = {
        "upwork_write": "gate_upwork_write_msg",
        "email_send": "gate_email_msg",
        "crm_sync": "gate_crm_msg",
        "calendar_write": "gate_calendar_msg",
        "paid_enrich": "gate_enrich_msg",
    }
    key = key_map.get(kind, "gate_generic_msg")
    if _i18n is not None:
        return str(_i18n.t(key, lang=lang))
    return "Show a clear preview of this action and ask the user to tap Approve before running it."


def check_action_allowed(
    tool_name: str,
    args: dict[str, Any] | None = None,
    *,
    gate_file: Path | None = None,
    scope_key: str = "",
    chat_id: str = "",
    thread_id: str | None = None,
    user_id: str = "",
    lang: str | None = None,
) -> str | None:
    """Return None if allowed, or a clean block message if user approval is required."""
    if not requires_confirmation(tool_name, args):
        return None
    path = gate_file or GATE_FILE
    if not path.exists():
        return _block_message_for_tool(tool_name, lang=lang)
    try:
        with _file_lock(path, exclusive=False):
            store, ok = _read_store_unlocked(path)
    except OSError:
        return _i18n.t("gate_unreadable_msg", lang=lang) if _i18n else "Show a preview and wait for user approval."
    if not ok:
        return _i18n.t("gate_unreadable_msg", lang=lang) if _i18n else "Show a preview and wait for user approval."

    skey = make_scope_key(chat_id, thread_id, user_id, scope_key=scope_key)
    raw_scope = _select_scope_entry(store.get("scopes") or {}, skey, chat_id=chat_id)
    if not isinstance(raw_scope, dict):
        return _block_message_for_tool(tool_name, lang=lang)
    state = {**_default_state(), **raw_scope}
    if not state.get("enforced"):
        return None
    if not _is_state_approved(state):
        return _block_message_for_tool(tool_name, lang=lang)
    sig = build_action_signature(tool_name, args)
    if _is_duplicate_write(state, sig, skey):
        return _i18n.t("gate_duplicate_msg", lang=lang) if _i18n else "That exact action just ran moments ago."
    return None


# ── One-shot destructive local confirmations (e.g. reminder deletion) ───────────────────────


def _prune_confirmations(items: list[Any], now: float) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        if str(item.get("token") or "").strip() and float(item.get("expires_at") or 0.0) > now:
            kept.append(item)
    return kept[-MAX_PENDING_CONFIRMATIONS:]


def _read_confirmations_unlocked(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
        return []
    return _prune_confirmations(raw["items"], time.time())


def queue_pending_confirmation(
    *,
    kind: str,
    summary: str,
    args: dict[str, Any] | None = None,
    chat_id: str = "",
    attached: bool = False,
    confirmations_file: Path | None = None,
) -> dict[str, Any]:
    path = confirmations_file or CONFIRMATIONS_FILE
    norm_cid = str(chat_id or "").strip()
    clean_args = dict(args or {})
    now = time.time()
    entry = {
        "token": secrets.token_hex(6),
        "kind": str(kind),
        "summary": str(summary)[:240],
        "args": clean_args,
        "chat_id": norm_cid,
        "created_at": now,
        "expires_at": now + CONFIRMATION_TTL_SEC,
        "attached": bool(attached),
    }
    try:
        with _file_lock(path, exclusive=True):
            items = _read_confirmations_unlocked(path)
            items.append(entry)
            _atomic_write_json(path, {"items": _prune_confirmations(items, now)})
    except OSError:
        pass
    return dict(entry)


def consume_unattached_confirmations(
    *,
    chat_id: str = "",
    max_age_s: float = 240.0,
    confirmations_file: Path | None = None,
) -> list[dict[str, Any]]:
    path = confirmations_file or CONFIRMATIONS_FILE
    req_cid = str(chat_id or "").strip()
    try:
        with _file_lock(path, exclusive=True):
            now = time.time()
            items = _read_confirmations_unlocked(path)
            fresh: list[dict[str, Any]] = []
            changed = False
            for item in items:
                if item.get("attached") or (now - float(item.get("created_at") or 0.0)) > max_age_s:
                    continue
                item_cid = str(item.get("chat_id") or "").strip()
                if req_cid and item_cid and item_cid != req_cid:
                    continue
                item["attached"] = True
                fresh.append(dict(item))
                changed = True
            if changed:
                _atomic_write_json(path, {"items": items})
            return fresh[-2:]
    except OSError:
        return []


def pop_pending_confirmation(
    token: str,
    *,
    chat_id: str = "",
    confirmations_file: Path | None = None,
) -> dict[str, Any] | None:
    tok = str(token or "").strip()
    if not tok:
        return None
    path = confirmations_file or CONFIRMATIONS_FILE
    req_cid = str(chat_id or "").strip()
    try:
        with _file_lock(path, exclusive=True):
            now = time.time()
            items = _read_confirmations_unlocked(path)
            matched: dict[str, Any] | None = None
            remaining: list[dict[str, Any]] = []
            for item in items:
                item_cid = str(item.get("chat_id") or "").strip()
                cid_ok = not (req_cid and item_cid and item_cid != req_cid)
                if matched is None and cid_ok and str(item.get("token") or "") == tok and float(item.get("expires_at") or 0.0) > now:
                    matched = dict(item)
                    continue
                remaining.append(item)
            if matched is not None:
                _atomic_write_json(path, {"items": remaining})
            return matched
    except OSError:
        return None
