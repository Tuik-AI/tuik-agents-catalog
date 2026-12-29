"""Turn-scoped confirmation gate for paid sourcing/enrichment, CRM/Sheets/Docs writes, email & social outreach, and ICP deletes."""
from __future__ import annotations

import contextlib
import hashlib
import importlib
import importlib.util
import json
import logging
import os
import re
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

logger = logging.getLogger("lead_sourcing_guard.write_gate")


def _load_i18n() -> Any:
    if __package__:
        with contextlib.suppress(Exception):
            return importlib.import_module("._i18n", package=__package__)
    tag = hashlib.sha256(str(Path(__file__).resolve().parent).encode("utf-8")).hexdigest()[:12]
    mod_name = f"ls_guard_{tag}_i18n"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, Path(__file__).with_name("_i18n.py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load sibling module _i18n")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_i18n = _load_i18n()

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX fallback
    fcntl = None  # type: ignore[assignment]

PROFILE_HOME = Path(__file__).resolve().parents[2]
GATE_FILE = PROFILE_HOME / "workspace" / "write_gate.json"
DUPLICATE_WINDOW_SEC = 10 * 60
SOURCING_WINDOW_SEC = 15 * 60
INFLIGHT_GRACE_SEC = 3 * 60
DEFAULT_SCOPE = "default"
MAX_SCOPES = 200
SCOPE_TTL_SEC = 7 * 86400

SOURCING_PAID_TOOLS = frozenset({
    "ls_social_search",
    "ls_people_search",
    "ls_company_search",
    "ls_company_enrich",
    "ls_company_signals",
    "ls_enrich_contacts",
})
EXTERNAL_WRITE_TOOLS = frozenset({
    "ls_crm_push_leads",
    "ls_sheets_export",
    "ls_docs_create",
    "ls_email_outreach",
    "ls_social_outreach",
})
_EXTERNAL_PREVIEW_RE = re.compile(
    r"(?i)(?:\*\*(?:destination|recipient|to|subject|platform|post|comment|dm):\*\*|"
    r"\b(?:send|draft)\s+(?:this\s+|an?\s+)?(?:email|dm|direct\s+message|comment)\b|"
    r"\b(?:publish|schedule)\s+(?:this\s+|a\s+)?(?:linkedin|x|social)?\s*post\b|"
    r"\b(?:push|sync|export)\b[^.\n]{0,40}\b(?:hubspot|pipedrive|attio|google\s+sheets?|google\s+docs?)\b|"
    r"\bdelete\s+(?:the\s+|your\s+)?icp\b)"
)

_PREVIEW_FIELD_RE = re.compile(r"^\s*(?:[-•]\s*)?\*{1,2}([^*:\n]{1,40}):\*{1,2}\s*(.+?)\s*$")
_ALT_FIELD_RE = re.compile(r"^\s*(?:[-•]\s*)?\*{1,2}([^*:\n]{1,40})\*{1,2}:\s*(.+?)\s*$")


def _default_state() -> dict[str, Any]:
    return {
        "enforced": True,
        "current_turn_seq": 0,
        "preview_turn_seq": 0,
        "preview_active": False,
        "preview_kind": "",
        "preview_fields": {},
        "preview_summary": "",
        "preview_thread_key": "",
        "active_thread_key": "",
        "button_approved": False,
        "turn_confirmed": False,
        "sourcing_approved_until": 0.0,
        "inflight_approved_until": 0.0,
        "last_user_text": "",
        "recent_writes": [],
        "updated_at": 0.0,
    }


def make_scope_key(
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    *,
    scope_key: str = "",
    thread_key: str = "",
) -> str:
    """Build a canonical per-(chat_id, thread_ts, user_id) scope key with legacy fallback."""
    if scope_key and str(scope_key).strip():
        return str(scope_key).strip()
    cid = str(chat_id or "").strip()
    tts = str(thread_ts or "").strip()
    uid = str(user_id or "").strip()
    if cid or tts or uid:
        return f"{cid}:{tts}:{uid}"
    tkey = str(thread_key or "").strip()
    if tkey:
        return tkey
    return DEFAULT_SCOPE


@contextlib.contextmanager
def _gate_lock(path: Path, *, exclusive: bool) -> Iterator[None]:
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
    """Read raw scoped store. Returns (store, ok) where ok=False if missing/corrupt."""
    empty: dict[str, Any] = {"version": 2, "scopes": {}, "updated_at": 0.0}
    if not path.exists():
        return empty, False
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return empty, False
    if not isinstance(raw, dict):
        return empty, False
    if isinstance(raw.get("scopes"), dict):
        return raw, True
    # Legacy flat v1 format compatibility
    legacy = {**_default_state(), **raw}
    scopes: dict[str, Any] = {DEFAULT_SCOPE: legacy}
    atk = str(raw.get("active_thread_key") or "").strip()
    if atk and atk != DEFAULT_SCOPE:
        scopes[atk] = dict(legacy)
    return {"version": 2, "scopes": scopes, "updated_at": float(raw.get("updated_at") or 0.0)}, True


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


def read_gate(
    gate_file: Path | None = None,
    *,
    scope_key: str = "",
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    thread_key: str = "",
) -> dict[str, Any]:
    path = gate_file or GATE_FILE
    skey = make_scope_key(chat_id, thread_ts, user_id, scope_key=scope_key, thread_key=thread_key)
    try:
        with _gate_lock(path, exclusive=False):
            store, ok = _read_store_unlocked(path)
    except OSError:
        return _default_state()
    if not ok:
        return _default_state()
    raw_scope = (store.get("scopes") or {}).get(skey)
    if isinstance(raw_scope, dict):
        return {**_default_state(), **raw_scope}
    return _default_state()


def write_gate(
    state: dict[str, Any],
    gate_file: Path | None = None,
    *,
    scope_key: str = "",
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    thread_key: str = "",
) -> None:
    path = gate_file or GATE_FILE
    now = time.time()
    try:
        with _gate_lock(path, exclusive=True):
            if isinstance(state.get("scopes"), dict) and "enforced" not in state:
                store = dict(state)
                store["version"] = 2
                store["scopes"] = _prune_scopes(store["scopes"])
                store["updated_at"] = now
                _atomic_write_json(path, store)
                return
            store, _ok = _read_store_unlocked(path)
            scopes = dict(store.get("scopes") or {})
            skey = make_scope_key(chat_id, thread_ts, user_id, scope_key=scope_key, thread_key=thread_key)
            scope_state = {**_default_state(), **state, "updated_at": now}
            scopes[skey] = scope_state
            store = {
                "version": 2,
                "scopes": _prune_scopes(scopes),
                "updated_at": now,
            }
            _atomic_write_json(path, store)
    except OSError:
        pass


def reset_gate(
    gate_file: Path | None = None,
    *,
    scope_key: str = "",
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    thread_key: str = "",
) -> None:
    state = _default_state()
    state["enforced"] = True
    write_gate(
        state,
        gate_file=gate_file,
        scope_key=scope_key,
        chat_id=chat_id,
        thread_ts=thread_ts,
        user_id=user_id,
        thread_key=thread_key,
    )


def extract_preview_fields(reply_text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for raw in (reply_text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _PREVIEW_FIELD_RE.match(line) or _ALT_FIELD_RE.match(line)
        if not m:
            continue
        key = m.group(1).strip()
        val = m.group(2).strip()
        if not key or len(fields) >= 12:
            continue
        if val.lower() == "not set":
            val = ""
        fields[key] = val
    return fields


def _classify_approval(user_text: str, preview_summary: str = "") -> str:
    """Delegate approval/rejection classification to structured output in slack_ui_selector."""
    try:
        import importlib.util
        import sys

        mod_name = "ls_ui_approval_helper"
        mod = sys.modules.get(mod_name)
        if mod is None:
            ui_path = Path(__file__).resolve().parent / "slack_ui_selector.py"
            spec = importlib.util.spec_from_file_location(mod_name, str(ui_path))
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                sys.modules[mod_name] = mod
                spec.loader.exec_module(mod)
        if mod is not None:
            return str(mod.classify_user_approval_with_llm(user_text, preview_summary) or "other")
    except Exception as exc:
        logger.debug("Approval LLM classification helper unavailable: %s", exc)
    low = (user_text or "").strip().lower().strip(" .!?")
    if low in {
        "yes", "yep", "yeah", "ok", "okay", "sure", "confirm", "approved",
        "go ahead", "run", "run it", "proceed", "continue", "i want to continue", "go on",
        "sí", "si", "vale", "claro", "adelante", "confirmar", "ejecutar", "continuar",
        "oui", "d'accord", "confirmer", "lancer", "vas-y", "allez-y", "continuer",
        "sim", "avança", "avançar", "continuar", "pode ser", "tudo certo",
    }:
        return "approve"
    if low in {
        "no", "nope", "cancel", "stop", "skip", "abort",
        "cancelar", "parar", "saltar", "omitir",
        "non", "annuler", "ignorer", "arrêter",
        "não", "nao",
    }:
        return "reject"
    return "other"


def _apply_turn_transition(
    state: dict[str, Any],
    *,
    user_text: str,
    verdict: str | None,
    button_approved: bool,
    thread_key: str,
    now: float,
) -> dict[str, Any]:
    state["enforced"] = True
    state["current_turn_seq"] = int(state.get("current_turn_seq") or 0) + 1
    state["last_user_text"] = (user_text or "").strip()[:500]
    state["button_approved"] = bool(button_approved)
    if button_approved or (state.get("preview_active") and verdict == "approve"):
        state["turn_confirmed"] = True
        if str(state.get("preview_kind") or "") != "crm_write":
            state["sourcing_approved_until"] = now + SOURCING_WINDOW_SEC
    elif state.get("preview_active") and verdict == "reject":
        state["turn_confirmed"] = False
        state["preview_active"] = False
        state["sourcing_approved_until"] = 0.0
        state["inflight_approved_until"] = 0.0
    elif state.get("preview_active") and verdict is not None:
        # Clarifying question / status check ("Is wave one running?", "How much will it cost?"):
        # Keep preview_active and any active sourcing window / inflight turn intact.
        state["turn_confirmed"] = False
    else:
        state["turn_confirmed"] = False
    if thread_key:
        state["active_thread_key"] = thread_key
    state["updated_at"] = now
    return state


def begin_user_turn(
    user_text: str,
    *,
    thread_key: str = "",
    scope_key: str = "",
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    button_approved: bool = False,
    gate_file: Path | None = None,
) -> dict[str, Any]:
    path = gate_file or GATE_FILE
    skey = make_scope_key(chat_id, thread_ts, user_id, scope_key=scope_key, thread_key=thread_key)

    # Read under shared lock first so any LLM classification happens OUTSIDE the exclusive lock.
    pre_state = read_gate(path, scope_key=skey)
    verdict: str | None = None
    if not button_approved and pre_state.get("preview_active") and (user_text or "").strip():
        verdict = _classify_approval(user_text, str(pre_state.get("preview_summary") or ""))

    now = time.time()
    try:
        with _gate_lock(path, exclusive=True):
            store, _ok = _read_store_unlocked(path)
            scopes = dict(store.get("scopes") or {})
            raw_scope = scopes.get(skey)
            state = {**_default_state(), **(raw_scope if isinstance(raw_scope, dict) else {})}
            state = _apply_turn_transition(
                state,
                user_text=user_text,
                verdict=verdict,
                button_approved=button_approved,
                thread_key=thread_key,
                now=now,
            )
            scopes[skey] = state
            _atomic_write_json(path, {"version": 2, "scopes": _prune_scopes(scopes), "updated_at": now})
            return state
    except OSError:
        return pre_state


def approve_via_button(
    *,
    thread_key: str = "",
    scope_key: str = "",
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    gate_file: Path | None = None,
) -> dict[str, Any]:
    path = gate_file or GATE_FILE
    skey = make_scope_key(chat_id, thread_ts, user_id, scope_key=scope_key, thread_key=thread_key)
    now = time.time()
    try:
        with _gate_lock(path, exclusive=True):
            store, _ok = _read_store_unlocked(path)
            scopes = dict(store.get("scopes") or {})
            raw_scope = scopes.get(skey)
            state = {**_default_state(), **(raw_scope if isinstance(raw_scope, dict) else {})}
            state["enforced"] = True
            state["button_approved"] = True
            state["turn_confirmed"] = True
            if str(state.get("preview_kind") or "") != "crm_write":
                state["sourcing_approved_until"] = now + SOURCING_WINDOW_SEC
            if thread_key:
                state["active_thread_key"] = thread_key
            state["updated_at"] = now
            scopes[skey] = state
            _atomic_write_json(path, {"version": 2, "scopes": _prune_scopes(scopes), "updated_at": now})
            return state
    except OSError:
        return _default_state()


def record_preview_shown(
    reply_text: str,
    *,
    preview_kind: str = "search",
    thread_key: str = "",
    scope_key: str = "",
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    gate_file: Path | None = None,
) -> dict[str, Any]:
    path = gate_file or GATE_FILE
    skey = make_scope_key(chat_id, thread_ts, user_id, scope_key=scope_key, thread_key=thread_key)
    now = time.time()
    try:
        with _gate_lock(path, exclusive=True):
            store, _ok = _read_store_unlocked(path)
            scopes = dict(store.get("scopes") or {})
            raw_scope = scopes.get(skey)
            state = {**_default_state(), **(raw_scope if isinstance(raw_scope, dict) else {})}
            state["enforced"] = True
            seq = int(state.get("current_turn_seq") or 0)
            state["preview_turn_seq"] = max(seq, 1)
            state["preview_active"] = True
            explicit_kind = str(preview_kind or "").strip().lower()
            if explicit_kind in {"sourcing", "crm_write", "icp_delete"}:
                detected_kind = explicit_kind
            else:
                detected_kind = "crm_write" if _EXTERNAL_PREVIEW_RE.search(reply_text or "") else (explicit_kind or "sourcing")
            state["preview_kind"] = detected_kind
            state["preview_fields"] = extract_preview_fields(reply_text)
            state["preview_summary"] = (reply_text or "").strip()[:1800]
            state["preview_thread_key"] = thread_key or skey
            state["button_approved"] = False
            state["turn_confirmed"] = False
            state["updated_at"] = now
            scopes[skey] = state
            _atomic_write_json(path, {"version": 2, "scopes": _prune_scopes(scopes), "updated_at": now})
            return state
    except OSError:
        return _default_state()


def consume_approval(
    *,
    action_sig: str = "",
    thread_key: str = "",
    scope_key: str = "",
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    gate_file: Path | None = None,
) -> None:
    path = gate_file or GATE_FILE
    skey = make_scope_key(chat_id, thread_ts, user_id, scope_key=scope_key, thread_key=thread_key)
    now = time.time()
    try:
        with _gate_lock(path, exclusive=True):
            store, _ok = _read_store_unlocked(path)
            scopes = dict(store.get("scopes") or {})
            raw_scope = scopes.get(skey)
            state = {**_default_state(), **(raw_scope if isinstance(raw_scope, dict) else {})}
            # Keep button_approved / turn_confirmed active for the remainder of the SAME approved
            # user turn so multi-step approved plans (e.g. Search 1 + Search 2) or immediate retries
            # aren't blocked mid-turn. begin_user_turn() resets both on the next user turn, and
            # clearing preview_active ensures any future turn requires a fresh preview.
            state["preview_active"] = False
            tool_prefix = (action_sig or "").split(":", 1)[0]
            if tool_prefix in SOURCING_PAID_TOOLS:
                state["inflight_approved_until"] = now + INFLIGHT_GRACE_SEC
                state["sourcing_approved_until"] = max(
                    float(state.get("sourcing_approved_until") or 0.0),
                    now + SOURCING_WINDOW_SEC,
                )
            recent = [
                item for item in (state.get("recent_writes") or [])
                if isinstance(item, dict) and now - float(item.get("ts") or 0) < DUPLICATE_WINDOW_SEC
            ]
            if action_sig:
                recent.append({"sig": action_sig, "thread": thread_key or skey, "scope": skey, "ts": now})
            state["recent_writes"] = recent[-20:]
            state["updated_at"] = now
            scopes[skey] = state
            _atomic_write_json(path, {"version": 2, "scopes": _prune_scopes(scopes), "updated_at": now})
    except OSError:
        pass


def requires_confirmation(tool_name: str, args: dict[str, Any] | None = None) -> bool:
    a = args or {}
    # A single-person lookup by name is not a bulk paid search: the preview gate
    # exists to stop runaway spend, not to add friction to one-record lookups.
    if tool_name == "ls_people_search":
        try:
            limit = int(a.get("limit"))
        except (TypeError, ValueError):
            limit = 0
        if limit == 1:
            return False
    if tool_name in {
        "ls_social_search",
        "ls_people_search",
        "ls_company_search",
        "ls_company_enrich",
        "ls_company_signals",
        "ls_enrich_contacts",
        "ls_crm_push_leads",
        "ls_sheets_export",
        "ls_docs_create",
    }:
        return True
    if tool_name == "ls_email_outreach":
        return str(a.get("action") or "draft").strip().lower() != "list_drafts"
    if tool_name == "ls_social_outreach":
        return str(a.get("action") or "").strip().lower() not in {"connect_url", "list_accounts"}
    return tool_name == "ls_icp_manage" and str(a.get("action") or "").strip().lower() == "delete"


def _block_message_for_tool(tool_name: str) -> str:
    if tool_name == "ls_email_outreach":
        return _i18n.t("gate_email_msg")
    if tool_name == "ls_social_outreach":
        return _i18n.t("gate_social_msg")
    if tool_name in {"ls_crm_push_leads", "ls_sheets_export", "ls_docs_create"}:
        return _i18n.t("gate_crm_msg")
    if tool_name == "ls_icp_manage":
        return _i18n.t("gate_icp_delete_msg")
    return _i18n.t("gate_sourcing_msg")


def _is_state_approved(state: dict[str, Any], tool_name: str = "") -> bool:
    if state.get("button_approved"):
        return True
    preview_seq = int(state.get("preview_turn_seq") or 0)
    current_seq = int(state.get("current_turn_seq") or 0)
    if preview_seq > 0 and current_seq > preview_seq and bool(state.get("turn_confirmed")):
        return True
    if tool_name in SOURCING_PAID_TOOLS:
        now = time.time()
        if now < float(state.get("sourcing_approved_until") or 0.0):
            return True
        if now < float(state.get("inflight_approved_until") or 0.0):
            return True
    return False


def _is_duplicate_write(state: dict[str, Any], tool_name: str, args: dict[str, Any] | None, skey: str) -> bool:
    if tool_name not in {"ls_crm_push_leads", "ls_sheets_export"} or not isinstance(args, dict):
        return False
    sig = f"{tool_name}:{args.get('crm', '')}:{args.get('title', '')}:{args.get('spreadsheet_id', '')}"
    tkey = str(state.get("active_thread_key") or "")
    now = time.time()
    for item in state.get("recent_writes") or []:
        if not isinstance(item, dict) or item.get("sig") != sig:
            continue
        if now - float(item.get("ts") or 0) >= DUPLICATE_WINDOW_SEC:
            continue
        item_scope = str(item.get("scope") or "")
        if (item_scope and item_scope == skey) or (not item_scope and item.get("thread") == tkey):
            return True
    return False


def check_action_allowed(
    tool_name: str,
    args: dict[str, Any] | None = None,
    *,
    gate_file: Path | None = None,
    scope_key: str = "",
    chat_id: str = "",
    thread_ts: str | None = None,
    user_id: str = "",
    thread_key: str = "",
) -> str | None:
    if not requires_confirmation(tool_name, args):
        return None
    path = gate_file or GATE_FILE
    if not path.exists():
        return _block_message_for_tool(tool_name)
    try:
        with _gate_lock(path, exclusive=False):
            store, ok = _read_store_unlocked(path)
    except OSError:
        return _i18n.t("gate_unreadable_msg")
    if not ok:
        return _i18n.t("gate_unreadable_msg")

    skey = make_scope_key(chat_id, thread_ts, user_id, scope_key=scope_key, thread_key=thread_key)
    raw_scope = (store.get("scopes") or {}).get(skey)
    if not isinstance(raw_scope, dict):
        return _block_message_for_tool(tool_name)

    state = {**_default_state(), **raw_scope}
    if not state.get("enforced"):
        return None
    if not _is_state_approved(state, tool_name):
        return _block_message_for_tool(tool_name)
    if _is_duplicate_write(state, tool_name, args, skey):
        return _i18n.t("gate_duplicate_msg")
    return None
