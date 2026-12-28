"""Tuik Brain CLI wrapper and instant Telegram slash commands."""

from __future__ import annotations

import asyncio
import hashlib
import importlib
import importlib.util
import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess  # noqa: S404  # nosec B404
import sys
from typing import Any
from urllib.parse import parse_qs, urlparse


def _load_sibling(name: str) -> Any:
    if __package__ and __package__ in sys.modules:
        return importlib.import_module(f".{name}", package=__package__)
    parent = Path(__file__).resolve().parent
    tag = hashlib.sha256(str(parent).encode("utf-8")).hexdigest()[:12]
    mod_name = f"tuikbrain_tg_{tag}_{name}"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, parent / f"{name}.py")
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {name} from {parent}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_providers = _load_sibling("providers")
_text_utils = _load_sibling("text_utils")
_reminders = _load_sibling("reminders")
_state = _load_sibling("state")
_button_selector = _load_sibling("button_selector")

PROFILE_DIR: Path = _providers.PROFILE_DIR
PROVIDER_LABELS: dict[str, str] = _providers.PROVIDER_LABELS
CONNECT_APP_CATALOG: dict[str, str] = _providers.CONNECT_APP_CATALOG
CONNECT_ALIAS_NORM: dict[str, str] = _providers.CONNECT_ALIAS_NORM
CONNECT_MENU_APPS: list[tuple[str, str, str, str]] = _providers.CONNECT_MENU_APPS
CONNECT_DIGITS: dict[str, tuple[str, str]] = _providers.CONNECT_DIGITS
LOCAL_OAUTH_PORT_PROVIDER: dict[str, tuple[str, str]] = _providers.LOCAL_OAUTH_PORT_PROVIDER
OPENROUTER_TOPUP_URL: str = _providers.OPENROUTER_TOPUP_URL
COMPOSIO_TOPUP_URL: str = _providers.COMPOSIO_TOPUP_URL
TREG_TOPUP_URL: str = _providers.TREG_TOPUP_URL
WELCOME_TEXT: str = _providers.WELCOME_TEXT
STARTER_WELCOME_TEXT: str = _providers.STARTER_WELCOME_TEXT
TIMEZONE_QUICK_PICKS: tuple[tuple[str, str], ...] = _providers.TIMEZONE_QUICK_PICKS

_LOG = logging.getLogger("tuikbrain_telegram.commands")
_RUN_TB_GETTER: Any = None
_REMOVE_APPROVAL_MOD: Any | None = None

CONNECT_BUTTON_GRID: tuple[tuple[tuple[str, str], tuple[str, str]], ...] = (
    (("📧 Gmail", "gmail"), ("📅 Calendar", "googlecalendar")),
    (("📝 Notion", "notion"), ("💬 Slack", "slack")),
    (("🎙️ Granola", "granola"), ("🎧 Fireflies", "fireflies")),
    (("📁 Google Drive", "googledrive"), ("📋 ClickUp", "clickup")),
    (("🧡 HubSpot", "hubspot"), ("📨 Outlook", "outlook")),
)

_LOOP_LINE_RE = re.compile(r"•\s+`(\d+)`\s+\*\*(.+?)\*\*")
_LOCAL_LOOKUP_MAP: dict[str, str] = {
    **{re.sub(r"[^a-z0-9]", "", k.lower()): v for k, v in CONNECT_ALIAS_NORM.items()},
    **{re.sub(r"[^a-z0-9]", "", p.slug.lower()): p.slug for p in _providers.PROVIDERS},
    **{re.sub(r"[^a-z0-9]", "", p.label.lower()): p.slug for p in _providers.PROVIDERS},
    "firefliesai": "fireflies",
    "granolamcp": "granola",
    "o365": "outlook",
}
_CONNECT_NON_ALIAS_WORDS = frozenset({"status", "disconnect", "remove", "unlink", "help", "how", "why", "what"})


def _remove_approval() -> Any:
    global _REMOVE_APPROVAL_MOD
    if _REMOVE_APPROVAL_MOD is None:
        path = PROFILE_DIR / "agent-hooks" / "remove_approval.py"
        spec = importlib.util.spec_from_file_location("tuikbrain_remove_approval", path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Unable to load remove_approval from {path}")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _REMOVE_APPROVAL_MOD = mod
    return _REMOVE_APPROVAL_MOD


def set_run_tb_getter(getter: Any) -> None:
    global _RUN_TB_GETTER
    _RUN_TB_GETTER = getter


def _resolve_tuikbrain_bin() -> str:
    env_bin = os.environ.get("TUIKBRAIN_BIN", "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    for cand in (
        shutil.which("tuikbrain") or "",
        str(Path.home() / ".local" / "bin" / "tuikbrain"),
        "/usr/local/bin/tuikbrain",
    ):
        if cand and Path(cand).is_file():
            return cand
    return "tuikbrain"


def _load_env_entries(env_file: Path, env: dict[str, str], *, override: bool) -> None:
    if not env_file.exists():
        return
    for raw in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and (override or key not in env):
            env[key] = val


def tuikbrain_env() -> dict[str, str]:
    env = dict(os.environ)
    env.pop("PYTHONHOME", None)
    env.pop("PYTHONPATH", None)
    isolated_home = PROFILE_DIR / ".tuikbrain"
    if isolated_home.is_dir():
        env["TUIKBRAIN_HOME"] = str(isolated_home)
        if (PROFILE_DIR / "brain").exists():
            env["TUIKBRAIN_VAULT"] = str(PROFILE_DIR / "brain")
        env["TUIK_AGENT_ENV_PATH"] = str(PROFILE_DIR / ".env")
        env_files = (isolated_home / ".env", PROFILE_DIR / ".env")
        override = True
    else:
        env_files = (PROFILE_DIR / ".env", Path.home() / ".tuikbrain" / ".env")
        override = False
    for env_file in env_files:
        _load_env_entries(env_file, env, override=override)
    return env


def run_tb_sync(args: list[str], timeout_s: int = 45, *, stdin_text: str | None = None) -> dict[str, Any]:
    cmd = [_resolve_tuikbrain_bin(), *args]
    try:
        proc = subprocess.run(  # noqa: S603  # nosec B603
            cmd,
            input=stdin_text,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            env=tuikbrain_env(),
        )
    except subprocess.TimeoutExpired:
        _LOG.warning("tuikbrain CLI timed out: %s", args[:2])
        return {"error": "That took a bit longer than expected. Please try again in a moment."}
    except Exception as exc:
        _LOG.warning("tuikbrain CLI spawn error (%s): %s", args[:2], type(exc).__name__)
        return {"error": str(exc)}

    out = (proc.stdout or "").strip()
    if out:
        try:
            data = json.loads(out)
            if isinstance(data, dict):
                if data.get("error"):
                    _LOG.warning("tuikbrain CLI JSON error (%s rc=%s): %s", args[:2], proc.returncode, str(data.get("error"))[:200])
                return data
        except json.JSONDecodeError:
            pass
        return {"ok": proc.returncode == 0, "text": out}

    err = (proc.stderr or "").strip()
    _LOG.warning("tuikbrain CLI failed (%s rc=%s): %s", args[:2], proc.returncode, err[:240])
    return {"error": err or f"Command exited with status {proc.returncode}"}


async def default_run_tb(args: list[str], timeout_s: int = 45, *, stdin_text: str | None = None) -> dict[str, Any]:
    return await asyncio.to_thread(run_tb_sync, args, timeout_s, stdin_text=stdin_text)


async def call_tb(args: list[str], timeout_s: int = 45, *, stdin_text: str | None = None) -> dict[str, Any]:
    runner = _RUN_TB_GETTER() if callable(_RUN_TB_GETTER) else default_run_tb
    return await runner(args, timeout_s, stdin_text=stdin_text)


def format_summary(data: dict[str, Any]) -> str:
    if data.get("error"):
        return f"⚠️ Could not load daily summary: {_text_utils.friendly_cli_error(str(data['error']))}"
    for key in ("text", "summary_markdown"):
        val = data.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    lines = ["🧠 **Today's Brain Summary**\n"]
    counts = data.get("counts") or {}
    if isinstance(counts, dict) and counts:
        total = sum(v for v in counts.values() if isinstance(v, int))
        lines.append(f"📚 **Saved notes:** {total}")
    loops = data.get("open_loops") or []
    if not loops:
        lines.append("\n✅ No open follow-ups right now.")
        return "\n".join(lines)
    lines.append(f"\n✅ **Open follow-ups ({len(loops)}):**")
    for item in loops[:8]:
        title = str(item.get("title") or "").strip()
        due = f" (due {item['due_date']})" if item.get("due_date") else ""
        person = _format_loop_person(item)
        lines.append(f"• {title}{person}{due}")
    return "\n".join(lines)


async def cmd_summary(args: str = "") -> str:
    hours = str(max(1, min(int(args.strip()), 168))) if args.strip().isdigit() else "24"
    data = await call_tb(["digest", "--hours", hours, "--text"])
    return format_summary(data)


async def cmd_search(args: str = "") -> str:
    query = args.strip()
    if not query:
        return "🔍 Usage: `/search <topic, person, company, or meeting>`"
    data = await call_tb(["search", query, "--limit", "8", "--json"])
    if data.get("error"):
        return f"⚠️ Search failed: {_text_utils.friendly_cli_error(str(data['error']))}"
    results = data.get("hits") or data.get("results") or []
    safe_q = _text_utils.sanitize_md_inline(query)
    if not results:
        return (
            f"🔍 **No saved notes matched '{safe_q}'**\n\n"
            "Send me a quick note or voice memo to save it, "
            "or tap **Connect Apps** below to sync your tools."
        )
    lines = [f"🔍 **Search results for '{safe_q}':**\n"]
    for item in results[:8]:
        title = _text_utils.sanitize_md_inline(str(item.get("title") or item.get("slug") or "Note"))
        cat = _text_utils.sanitize_md_inline(str(item.get("page_type") or item.get("category") or "note"))
        snippet = _text_utils.sanitize_md_inline(str(item.get("snippet") or item.get("summary") or ""))
        if len(snippet) > 140:
            snippet = snippet[:137] + "..."
        lines.append(f"• **{title}** ({cat}): {snippet}" if snippet else f"• **{title}** ({cat})")
    return "\n".join(lines)


def _format_loop_person(lp: dict[str, Any]) -> str:
    cp = _text_utils.sanitize_md_inline(str(lp.get("counterparty") or "").strip())
    if cp:
        return f" ({cp})"
    owner = str(lp.get("owner") or "").strip()
    if owner and owner.lower() not in {"me", "them"}:
        return f" ({_text_utils.sanitize_md_inline(owner)})"
    return ""


def _partition_open_loops(loops: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    mine: list[dict[str, Any]] = []
    theirs: list[dict[str, Any]] = []
    for lp in loops:
        if not isinstance(lp, dict):
            continue
        owner_low = str(lp.get("owner") or "").strip().lower()
        if owner_low == "them" or (owner_low not in {"", "me"}):
            theirs.append(lp)
        else:
            mine.append(lp)
    return mine, theirs


def render_loops_view(loops: list[dict[str, Any]], *, chat_id: str = "") -> str:
    if not loops:
        if chat_id:
            _state.store_open_loops(chat_id, [])
        return "✅ You're all caught up, no open follow-ups!"

    mine, theirs = _partition_open_loops(loops)
    mine_shown = mine[:15]
    theirs_shown = theirs[: max(0, 15 - len(mine_shown))]
    displayed = mine_shown + theirs_shown
    _state.store_open_loops(chat_id, displayed)

    lines = [f"✅ **Open Follow-Ups ({len(loops)}):**\n"]
    if mine_shown:
        lines.append("🤝 **Your Promises**")
        for lp in mine_shown:
            lid = lp.get("id") or ""
            title = _text_utils.sanitize_md_inline(str(lp.get("title") or "").strip())
            person = _format_loop_person(lp)
            due = f" (due {lp['due_date']})" if lp.get("due_date") else ""
            lines.append(f"• `{lid}` **{title}**{person}{due}")
        if theirs_shown:
            lines.append("")
    if theirs_shown:
        lines.append("⏳ **Waiting on Others**")
        for lp in theirs_shown:
            lid = lp.get("id") or ""
            title = _text_utils.sanitize_md_inline(str(lp.get("title") or "").strip())
            person = _format_loop_person(lp)
            due = f" (due {lp['due_date']})" if lp.get("due_date") else ""
            lines.append(f"• `{lid}` **{title}**{person}{due}")

    lines.append("\nTap a button below to mark one done (or use `/loops done <id>`).")
    return "\n".join(lines)


def build_loops_button_rows(text: str, *, chat_id: str = "") -> list[list[dict[str, str]]]:
    if not (text or "").strip().startswith("✅ **Open Follow-Ups"):
        return []
    items: list[tuple[str, str]] = []
    cached = _state.get_open_loops(chat_id)
    for lp in cached:
        lid = str(lp.get("id") or "").strip()
        title = str(lp.get("title") or "").strip()
        if lid.isdigit():
            items.append((lid, title or f"#{lid}"))
    if not items:
        for match in _LOOP_LINE_RE.finditer(text):
            items.append((match.group(1), match.group(2).strip()))
    rows: list[list[dict[str, str]]] = []
    for lid, title in items[:6]:
        btn_label = _truncate_button_text(f"✅ Done: {title}", 44)
        rows.append([{"text": btn_label, "callback_data": f"tb:lp:done:{lid}"}])
    return rows


def _lookup_cached_loop_title(chat_id: str, lid: int) -> str:
    for lp in _state.get_open_loops(chat_id):
        try:
            if int(lp.get("id") or 0) == lid:
                return str(lp.get("title") or "").strip()
        except (TypeError, ValueError):
            continue
    return ""


async def cmd_loops(args: str = "", *, chat_id: str = "") -> str:
    tokens = args.strip().split()
    sub = tokens[0].lower() if tokens else "list"
    if sub == "dismiss":
        if len(tokens) < 2:
            return "⚠️ Usage: `/loops dismiss <id>` (see IDs with `/loops`)."
        raw_id = tokens[1].lstrip("#")
        if not raw_id.isdigit():
            return "⚠️ Please pass a numeric follow-up ID (e.g. `/loops dismiss 12`)."
        lid = int(raw_id)
        loop_title = _lookup_cached_loop_title(chat_id, lid)
        summary = f"Remove follow-up #{lid}" + (f" ({loop_title})" if loop_title else "")
        entry = _remove_approval().queue_pending_removal(
            PROFILE_DIR,
            kind="dismiss_loop",
            summary=summary,
            button_label="Remove Follow-Up",
            args={"loop_id": lid, "title": loop_title},
            chat_id=chat_id,
            attached=True,
        )
        approval_rows = _remove_approval().build_approval_button_rows([entry])
        _state.store_dynamic_button_rows("loop_dismiss", chat_id, approval_rows)
        title_part = f" (**{_text_utils.sanitize_md_inline(loop_title)}**)" if loop_title else ""
        return (
            "⚠️ **Confirm Follow-Up Removal**\n\n"
            f"Remove follow-up **#{lid}**{title_part}?\n"
            "Tap **Approve** below to confirm, or **Cancel** to keep it."
        )

    if sub in {"done", "reopen"} and len(tokens) >= 2:
        loop_id = tokens[1].lstrip("#")
        data = await call_tb(["loops", "--action", sub, "--id", loop_id])
        if data.get("error"):
            return f"⚠️ Could not update follow-up: {_text_utils.friendly_cli_error(str(data['error']))}"
        return f"✅ Updated follow-up `{loop_id}` ({sub})."

    data = await call_tb(["loops", "--action", "list", "--status", "open"])
    if data.get("error"):
        return f"⚠️ Could not load follow-ups: {_text_utils.friendly_cli_error(str(data['error']))}"
    loops = data.get("loops") or []
    return render_loops_view(loops, chat_id=chat_id)


async def cmd_undo(_args: str = "") -> str:
    data = await call_tb(["undo"])
    if data.get("error"):
        return f"⚠️ {_text_utils.friendly_cli_error(str(data['error']))}"
    msg = data.get("message") or data.get("summary")
    if msg:
        return f"↩️ {str(msg).strip()}"
    action = str(data.get("action_undone") or "change").replace("_", " ")
    target = str(data.get("title") or data.get("slug") or "").strip()
    return f"↩️ Undid {action} for **{target}**." if target else f"↩️ Reverted your last {action}."


_SYNC_ERR_STATUSES = frozenset({"error", "partial_error", "auth_error", "credits_exhausted", "failed", "expired"})
_SYNC_AUTH_HINTS = (
    "401",
    "403",
    "unauthorized",
    "unauthenticated",
    "expired",
    "revoked",
    "invalid_grant",
    "invalid token",
    "token",
    "re-auth",
    "reauth",
    "sign in",
    "reconnect",
    "auth_error",
    "not_authorized",
    "login required",
)


_CREDIT_ERR_KEYWORDS = ("credit", "payment", "afford", "limit", "balance")
_CREDIT_PROVIDERS: tuple[tuple[str, str, str, str], ...] = (
    ("openrouter", "OpenRouter", "credits_openrouter", "Credits low on OpenRouter. Top up to resume AI indexing."),
    ("treg", "treg.to", "credits_treg", "Credits low on treg.to. Top up to resume web research."),
    ("composio", "Composio", "credits_composio", "Credits low on Composio. Top up to resume app syncing."),
)


def _is_credits_sync_error(low_st: str, low_err: str, err_text: str, node: dict[str, Any]) -> bool:
    if low_st == "credits_exhausted" or node.get("credits_exhausted") or "credits_exhausted" in low_err:
        return True
    if "insufficient credit" in low_err or _text_utils._CREDIT_ERR_RE.search(err_text or ""):
        return True
    return "402" in low_err and any(w in low_err for w in _CREDIT_ERR_KEYWORDS)


def _credit_sync_issue(low_err: str, canon: str) -> dict[str, str]:
    for slug, label, action_kind, message in _CREDIT_PROVIDERS:
        if slug in low_err or (slug == "composio" and canon == "composio"):
            return {"slug": slug, "label": label, "action_kind": action_kind, "message": message}
    slug, label, action_kind, message = _CREDIT_PROVIDERS[0]
    return {"slug": slug, "label": label, "action_kind": action_kind, "message": message}


def _classify_sync_issue(slug: str, status: str, err_text: str, node: dict[str, Any]) -> dict[str, str]:
    canon = _canon_provider(slug)
    low_st = (status or "").strip().lower()
    low_err = (err_text or "").strip().lower()
    if _is_credits_sync_error(low_st, low_err, err_text, node):
        return _credit_sync_issue(low_err, canon)

    app_label = PROVIDER_LABELS.get(canon, canon.title() if canon else "Connected app")
    reconnect_slug = canon if canon in CONNECT_APP_CATALOG else ""
    is_auth = (
        low_st in {"auth_error", "expired"}
        or bool(node.get("auth_error"))
        or any(h in low_err for h in _SYNC_AUTH_HINTS)
    )
    if is_auth:
        msg = (
            f"**{app_label}** needs you to sign in again."
            if reconnect_slug
            else "One or more connected apps need you to sign in again."
        )
        return {"slug": reconnect_slug, "label": app_label, "action_kind": "reconnect", "message": msg}

    clean_err = _text_utils.friendly_cli_error(err_text) if err_text else "temporary sync error"
    clean_line = " ".join(clean_err.splitlines()).strip()[:160]
    msg = f"**{app_label}** couldn't sync ({clean_line})." if reconnect_slug else f"Sync issue: {clean_line}"
    return {"slug": reconnect_slug, "label": app_label, "action_kind": "reconnect", "message": msg}


def collect_sync_issues(data: dict[str, Any] | None) -> list[dict[str, str]]:
    """Walk `native` and nested `composio` (`toolkits`/`accounts`/`results`) for connector errors."""
    if not isinstance(data, dict):
        return []
    issues: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()

    def _add(issue: dict[str, str]) -> None:
        key = (issue["slug"], issue["action_kind"], issue["message"])
        if key not in seen:
            seen.add(key)
            issues.append(issue)

    def _walk(slug: str, node: Any) -> None:
        if not isinstance(node, dict):
            return
        before = len(issues)

        toolkits = node.get("toolkits")
        if isinstance(toolkits, dict):
            for tk_name, tk_val in toolkits.items():
                _walk(str(tk_name), tk_val)

        results = node.get("results")
        if isinstance(results, dict):
            for rk, rv in results.items():
                _walk(str(rk), rv)
        elif isinstance(results, list):
            for item in results:
                if isinstance(item, dict):
                    item_slug = str(item.get("toolkit") or item.get("provider") or item.get("app") or slug)
                    _walk(item_slug, item)

        accounts = node.get("accounts")
        if isinstance(accounts, dict):
            for _aid, aval in accounts.items():
                if isinstance(aval, dict):
                    acc_slug = str(aval.get("toolkit") or aval.get("provider") or slug)
                    _walk(acc_slug, aval)
        elif isinstance(accounts, list):
            for aval in accounts:
                if isinstance(aval, dict):
                    acc_slug = str(aval.get("toolkit") or aval.get("provider") or slug)
                    _walk(acc_slug, aval)

        st = str(node.get("status") or "").strip().lower()
        err_txt = str(node.get("error") or "").strip()
        is_err = (
            st in _SYNC_ERR_STATUSES
            or bool(node.get("credits_exhausted"))
            or bool(node.get("auth_error"))
            or (bool(err_txt) and st != "skipped")
        )
        if is_err and (len(issues) == before or (err_txt and st not in {"ok"})):
            child_slugs = {i["slug"] for i in issues[before:]}
            canon = _canon_provider(slug)
            if len(issues) == before or (canon not in child_slugs and canon != "composio"):
                _add(_classify_sync_issue(slug, st, err_txt, node))

    native = data.get("native")
    if isinstance(native, dict):
        for name, node in native.items():
            _walk(str(name), node)

    top_comp = data.get("composio")
    if isinstance(top_comp, dict) and not (isinstance(native, dict) and native.get("composio") is top_comp):
        _walk("composio", top_comp)

    raw_errs = data.get("errors")
    if isinstance(raw_errs, list) and not issues:
        for item in raw_errs:
            if isinstance(item, dict):
                item_slug = str(item.get("toolkit") or item.get("provider") or item.get("connector") or "")
                _walk(item_slug, item)
            elif isinstance(item, str) and item.strip():
                _add(_classify_sync_issue("", "error", item.strip(), {}))

    return issues


def build_sync_issue_button_rows(issues: list[dict[str, str]]) -> list[list[dict[str, str]]]:
    reconnect_btns: list[dict[str, str]] = []
    seen_cb: set[str] = set()
    url_btns: list[dict[str, str]] = []
    seen_url: set[str] = set()

    for issue in issues:
        kind = issue.get("action_kind") or ""
        slug = issue.get("slug") or ""
        label = issue.get("label") or ""
        if kind == "credits_openrouter" and OPENROUTER_TOPUP_URL not in seen_url:
            seen_url.add(OPENROUTER_TOPUP_URL)
            url_btns.append({"text": "💳 Top Up OpenRouter", "url": OPENROUTER_TOPUP_URL})
        elif kind == "credits_composio" and COMPOSIO_TOPUP_URL not in seen_url:
            seen_url.add(COMPOSIO_TOPUP_URL)
            url_btns.append({"text": "💳 Top Up Composio", "url": COMPOSIO_TOPUP_URL})
        elif kind == "credits_treg" and TREG_TOPUP_URL not in seen_url:
            seen_url.add(TREG_TOPUP_URL)
            url_btns.append({"text": "💳 Top Up treg.to", "url": TREG_TOPUP_URL})
        elif kind == "reconnect":
            cb = f"tb:cn:{slug}" if slug in CONNECT_APP_CATALOG else "tb:connect"
            btn_txt = _truncate_button_text(f"🔗 Reconnect {label}", 28) if slug in CONNECT_APP_CATALOG else "🔗 Reconnect"
            if cb not in seen_cb:
                seen_cb.add(cb)
                reconnect_btns.append({"text": btn_txt, "callback_data": cb})

    rows: list[list[dict[str, str]]] = []
    buf: list[dict[str, str]] = []
    for btn in reconnect_btns[:4]:
        buf.append(btn)
        if len(buf) == 2:
            rows.append(buf)
            buf = []
    if buf:
        rows.append(buf)
    for ubtn in url_btns[:2]:
        rows.append([ubtn])
    if not rows:
        rows.append([{"text": "🔗 Reconnect", "callback_data": "tb:connect"}])
    return rows


def _fallback_sync_buttons_from_text(text: str) -> list[list[dict[str, str]]]:
    low = (text or "").lower()
    rows: list[list[dict[str, str]]] = []
    reconnects: list[dict[str, str]] = []
    for p in _providers.PROVIDERS:
        if p.slug == "google":
            continue
        if f"**{p.label.lower()}**" in low:
            reconnects.append({"text": _truncate_button_text(f"🔗 Reconnect {p.label}", 28), "callback_data": f"tb:cn:{p.slug}"})
    buf: list[dict[str, str]] = []
    for btn in reconnects[:4]:
        buf.append(btn)
        if len(buf) == 2:
            rows.append(buf)
            buf = []
    if buf:
        rows.append(buf)
    if "openrouter" in low:
        rows.append([{"text": "💳 Top Up OpenRouter", "url": OPENROUTER_TOPUP_URL}])
    if "composio" in low:
        rows.append([{"text": "💳 Top Up Composio", "url": COMPOSIO_TOPUP_URL}])
    if "treg.to" in low:
        rows.append([{"text": "💳 Top Up treg.to", "url": TREG_TOPUP_URL}])
    if not rows:
        rows.append([{"text": "🔗 Reconnect", "callback_data": "tb:connect"}])
    return rows


async def cmd_sync(_args: str = "", *, chat_id: str = "") -> str:
    data = await call_tb(["ingest"], timeout_s=120)
    if data.get("error"):
        friendly = _text_utils.friendly_cli_error(str(data["error"]))
        return friendly if friendly.startswith("💳 ") else f"⚠️ Sync failed: {friendly}"

    vault_sync = data.get("vault_sync") if isinstance(data.get("vault_sync"), dict) else {}
    indexed = vault_sync.get("indexed_pages")
    added = data.get("added") or data.get("ingested")

    issues = collect_sync_issues(data)
    if issues:
        btn_rows = build_sync_issue_button_rows(issues)
        _state.store_dynamic_button_rows("sync_issues", chat_id, btn_rows)
        count_note = ""
        if isinstance(indexed, int) and indexed > 0:
            count_note = f" (updated {indexed} note(s))"
        elif isinstance(added, int) and added > 0:
            count_note = f" (imported {added} new note(s))"
        lines = [f"⚠️ **Sync finished with issues{count_note}**\n"]
        for issue in issues[:6]:
            lines.append(f"• {issue['message']}")
        lines.append("\nTap a button below to reconnect or top up.")
        return "\n".join(lines)

    if isinstance(indexed, int):
        return f"🔄 **Sync complete!** Updated {indexed} note(s)."
    if isinstance(added, int):
        return f"🔄 **Sync complete!** Imported {added} new note(s)."
    summary = str(data.get("summary") or data.get("status") or "Sync completed.").strip()
    return f"🔄 {summary}"


def _format_categories(cats: Any) -> list[str]:
    if isinstance(cats, dict):
        return [
            f"• **{cname}**: {meta.get('description', '') if isinstance(meta, dict) else meta}"
            for cname, meta in cats.items()
        ]
    if isinstance(cats, list):
        return [
            f"• **{c.get('name', '')}**: {c.get('description', '')}" if isinstance(c, dict) else f"• **{c}**"
            for c in cats
        ]
    return []


async def cmd_customize(args: str = "") -> str:
    if args.strip():
        return (
            "Tell me in plain language how you'd like to customize your Brain "
            "(e.g. `Add a category called Deals`, `Link deals to companies`, or `Keep voice memos brief`)."
        )
    data = await call_tb(["customize", "--action", "show"])
    if data.get("error"):
        return f"⚠️ Could not load Brain categories: {_text_utils.friendly_cli_error(str(data['error']))}"
    lines = ["🧩 **Your Tuik Brain Categories:**\n", *_format_categories(data.get("categories"))]
    lines.append("\nAdd a category anytime by saying: `Add a category called Deals with fields stage, value, owner`.")
    return "\n".join(lines)


async def cmd_reminders(_args: str = "") -> str:
    return _reminders.render_reminders_view()


_APP_EMOJIS: dict[str, str] = {
    "gmail": "📧",
    "googlecalendar": "📅",
    "outlook": "📨",
    "googledrive": "📁",
    "notion": "📝",
    "slack": "💬",
    "hubspot": "🟠",
    "clickup": "✅",
    "granola": "🎙️",
    "granola_mcp": "🎙️",
    "fireflies": "🎧",
    "google": "🔗",
}

_DISPLAY_PROVIDER_ORDER: tuple[str, ...] = (
    "gmail",
    "googlecalendar",
    "outlook",
    "googledrive",
    "notion",
    "slack",
    "hubspot",
    "clickup",
    "granola",
    "fireflies",
    "google",
)


def _canon_provider(slug: str) -> str:
    s = str(slug or "").strip().lower()
    return "granola" if s == "granola_mcp" else s


def _iter_raw_connection_accounts(data: dict[str, Any]) -> list[dict[str, Any]]:
    raw_items: list[dict[str, Any]] = []
    comp = data.get("composio")
    if isinstance(comp, dict) and isinstance(comp.get("accounts"), list):
        raw_items.extend(a for a in comp["accounts"] if isinstance(a, dict))
    for entry in data.get("native") or []:
        if isinstance(entry, dict) and isinstance(entry.get("accounts"), list):
            raw_items.extend(a for a in entry["accounts"] if isinstance(a, dict))
    return raw_items


def _normalize_connected_account(raw: dict[str, Any]) -> dict[str, Any] | None:
    raw_tk = str(raw.get("toolkit") or raw.get("provider") or "").strip().lower()
    prov = _canon_provider(raw_tk)
    aid = str(raw.get("id") or "").strip()
    if not prov or not aid:
        return None
    status = str(raw.get("status") or "").upper()
    active = bool(raw.get("active")) if "active" in raw else status == "ACTIVE"
    return {
        "id": aid,
        "provider": prov,
        "toolkit": raw_tk or prov,
        "app_label": PROVIDER_LABELS.get(prov, prov.title()),
        "emoji": _APP_EMOJIS.get(prov, "🔗"),
        "alias": str(raw.get("alias") or "").strip(),
        "email": str(raw.get("email") or "").strip(),
        "account_name": str(raw.get("account_name") or "").strip(),
        "active": active,
        "status": status or ("ACTIVE" if active else "UNKNOWN"),
        "editable": True,
    }


def collect_connected_accounts(data: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Extract all connected individual accounts (email, name, label, status) from `tuikbrain connections` JSON."""
    if not isinstance(data, dict) or data.get("error"):
        return []
    seen: set[tuple[str, str]] = set()
    accounts: list[dict[str, Any]] = []
    for raw in _iter_raw_connection_accounts(data):
        acct = _normalize_connected_account(raw)
        if acct is None:
            continue
        key = (acct["provider"], acct["id"])
        if key not in seen:
            seen.add(key)
            accounts.append(acct)

    order_idx = {p: i for i, p in enumerate(_DISPLAY_PROVIDER_ORDER)}
    accounts.sort(key=lambda a: (order_idx.get(a["provider"], 99), a.get("email") or a.get("alias") or a["id"]))
    return accounts


def _format_account_identity(acct: dict[str, Any]) -> str:
    prov = str(acct.get("provider") or "")
    email = str(acct.get("email") or "").strip()
    name = str(acct.get("account_name") or "").strip()
    alias = str(acct.get("alias") or "").strip()
    if prov == "notion" and name and email and name.lower() != email.lower():
        return f"**{name}** (`{email}`)"
    if email and name and prov not in {"gmail", "googledrive"} and name.lower() != email.lower():
        return f"`{email}` ({name})"
    if email:
        return f"`{email}`"
    if name:
        return f"**{name}**"
    if alias:
        return f"**{alias}**"
    return f"`{acct.get('id') or 'account'}`"


def _account_fallback_desc(acct: dict[str, Any]) -> str:
    for key in ("email", "account_name", "alias", "id"):
        val = str(acct.get(key) or "").strip()
        if val:
            return val
    return "account"


def _format_account_plain_desc(acct: dict[str, Any], *, compact: bool = False) -> str:
    prov = str(acct.get("provider") or "")
    email = str(acct.get("email") or "").strip()
    name = str(acct.get("account_name") or "").strip()
    if compact:
        return name if (prov == "notion" and name) else _account_fallback_desc(acct)
    if email and name and name.lower() != email.lower():
        if prov == "notion":
            return f"{name} ({email})"
        if prov not in {"gmail", "googledrive"}:
            return f"{email} ({name})"
    return _account_fallback_desc(acct)


def _account_status_warning(acct: dict[str, Any], *, short: bool = False) -> str:
    if acct.get("active", True):
        return ""
    status = str(acct.get("status") or "").upper()
    if status == "INITIATED":
        return " ⏳ *pending*" if short else " ⏳ *pending sign-in*"
    return " ⚠️ *expired*" if short else " ⚠️ *sign-in expired*"


def _connected_standalone_apps(data: dict[str, Any], account_providers: set[str]) -> list[str]:
    """Return canonical provider slugs connected without multi-account Composio rows (e.g. direct API/OAuth)."""
    statuses = status_map_from_connections(data)
    extras: list[str] = []
    for prov in _DISPLAY_PROVIDER_ORDER:
        if prov in account_providers or prov == "google":
            continue
        if statuses.get(prov):
            extras.append(prov)
    return extras


def render_connect_menu(conn_or_status: dict[str, Any] | None = None) -> str:
    data = conn_or_status or {}
    is_full_payload = isinstance(data, dict) and any(k in data for k in ("composio", "native", "granola", "fireflies", "notion", "google"))
    statuses = status_map_from_connections(data) if is_full_payload else {str(k): bool(v) for k, v in data.items()}
    accounts = collect_connected_accounts(data) if is_full_payload else []

    lines: list[str] = []
    if is_full_payload:
        grouped: dict[str, list[dict[str, Any]]] = {}
        for acct in accounts:
            grouped.setdefault(acct["provider"], []).append(acct)
        standalone = _connected_standalone_apps(data, set(grouped.keys()))

        lines.append("🔌 **Connected Apps & Accounts**\n")
        if grouped or standalone:
            for prov in _DISPLAY_PROVIDER_ORDER:
                accts = grouped.get(prov)
                if accts:
                    emoji = _APP_EMOJIS.get(prov, "🔗")
                    app_label = PROVIDER_LABELS.get(prov, prov.title())
                    count_note = f" ({len(accts)} connected)" if len(accts) > 1 else ""
                    lines.append(f"{emoji} **{app_label}**{count_note}")
                    for acct in accts:
                        ident = _format_account_identity(acct)
                        alias = acct.get("alias") or ""
                        lbl_txt = f" · label: **{alias}**" if alias else " · *no label yet*"
                        warn = _account_status_warning(acct, short=False)
                        lines.append(f"• {ident}{lbl_txt}{warn}")
                    lines.append("")
                elif prov in standalone:
                    emoji = _APP_EMOJIS.get(prov, "🔗")
                    app_label = PROVIDER_LABELS.get(prov, prov.title())
                    lines.append(f"{emoji} **{app_label}**: Connected\n")
        else:
            lines.append("*No external apps connected yet.*\n")
        lines.append("➕ **Connect an App or Add Another Account**\n")
    else:
        lines.append("🔌 **Connect an App**\n")

    for num, slug, label, desc in CONNECT_MENU_APPS:
        badge = "✅ " if statuses.get(slug) else ""
        lines.append(f"{num}. {badge}**{label}**: {desc}")
    lines.append(
        "\nTap an app below to connect in 1 tap (or type `/connect <name> <label>`, e.g. `/connect gmail Work`, or `/labels`)."
    )
    return "\n".join(lines)


def render_label_picker(conn_data: dict[str, Any] | None, *, chat_id: str = "") -> str:
    accounts = [a for a in collect_connected_accounts(conn_data) if a.get("editable")]
    if chat_id:
        _state.store_label_accounts(chat_id, accounts)
    if not accounts:
        return (
            "✏️ **Edit Account Labels**\n\n"
            "No connected accounts with editable labels yet. Use `/connect` first to link Gmail, Google Calendar, or another app."
        )
    lines = [
        "✏️ **Edit Account Labels**\n",
        "Tap an account below to add or change its label:\n",
    ]
    for idx, acct in enumerate(accounts, start=1):
        ident = _format_account_identity(acct)
        alias = acct.get("alias") or ""
        lbl_txt = f"label: **{alias}**" if alias else "*no label yet*"
        warn = _account_status_warning(acct, short=True)
        lines.append(f"{idx}. {acct['emoji']} **{acct['app_label']}**: {ident} · {lbl_txt}{warn}")
    lines.append("\n*(Or type `/labels <number> <new label>`, e.g. `/labels 4 Personal`.)*")
    return "\n".join(lines)


def render_label_prompt(acct: dict[str, Any]) -> str:
    app_label = str(acct.get("app_label") or acct.get("provider") or "App")
    emoji = str(acct.get("emoji") or "🔗")
    ident = _format_account_identity(acct)
    alias = str(acct.get("alias") or "").strip()
    cur_txt = f"**{alias}**" if alias else "*none*"
    return (
        f"✏️ **Rename {emoji} {app_label} Account**\n\n"
        f"**Account:** {ident}\n"
        f"**Current label:** {cur_txt}\n\n"
        "Send the new label in your next message (for example `Personal`, `Work`, or `Marco Tuik`), or tap Cancel."
    )


def _truncate_button_text(text: str, max_len: int = 58) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 1].rstrip() + "…"


def build_connect_button_rows(text: str, *, chat_id: str = "") -> list[list[dict[str, str]]]:
    s = (text or "").strip()
    if s.startswith(("🔌 **Connected Apps", "🔌 **Connect an App**")):
        rows: list[list[dict[str, str]]] = [
            [{"text": btn_label, "callback_data": f"tb:cn:{slug}"} for btn_label, slug in pair]
            for pair in CONNECT_BUTTON_GRID
        ]
        rows.append(
            [
                {"text": "✏️ Edit Labels", "callback_data": "tb:labels"},
                {"text": "🔄 Sync Now", "callback_data": "tb:sync"},
            ]
        )
        return rows
    if s.startswith("✏️ **Edit Account Labels**"):
        accounts: list[dict[str, Any]] = []
        if chat_id:
            # Read cached ordered list stored by render_label_picker
            idx = 0
            while True:
                item = _state.resolve_label_account(chat_id, str(idx))
                if item is None:
                    break
                accounts.append(item)
                idx += 1
        rows = []
        for idx, acct in enumerate(accounts):
            aid = str(acct.get("id") or "")
            cb_data = f"tb:lbl:{aid}" if aid and len(f"tb:lbl:{aid}") <= 64 else f"tb:lbl:{idx}"
            short_ident = _format_account_plain_desc(acct, compact=True)
            if len(short_ident) > 36:
                short_ident = short_ident[:35] + "…"
            lbl = str(acct.get("alias") or "no label").strip()
            btn_text = _truncate_button_text(f"{acct['emoji']} {short_ident} · {lbl}")
            rows.append([{"text": btn_text, "callback_data": cb_data}])
        rows.append([{"text": "⬅️ Back to Connected Apps", "callback_data": "tb:connect"}])
        return rows
    if s.startswith("✏️ **Rename "):
        return [[{"text": "✖️ Cancel", "callback_data": "tb:lbl_cancel"}]]
    if s.startswith("✅ **Account Label Updated**"):
        return [[
            {"text": "✏️ Edit Another Label", "callback_data": "tb:labels"},
            {"text": "🔌 Back to Apps", "callback_data": "tb:connect"},
        ]]
    return []


def render_timezone_picker() -> str:
    return (
        "🌍 **Choose Your Timezone**\n\n"
        "Pick your region below so daily summaries and scheduled reminders arrive at the right local time:"
    )


def render_custom_timezone_prompt() -> str:
    return (
        "🌍 **Enter Your Timezone**\n\n"
        "Send your city, IANA zone, or UTC offset in your next message, for example:\n"
        "• `New York`, `London`, `Berlin`, `Dubai`, `Singapore`, `Tokyo`\n"
        "• `America/Toronto`, `Asia/Kolkata`, `UTC+2`, or `UTC-5`\n\n"
        "Or tap Cancel to keep your current schedule."
    )


def build_timezone_button_rows() -> list[list[dict[str, str]]]:
    rows: list[list[dict[str, str]]] = []
    buf: list[dict[str, str]] = []
    for label, tz_name in TIMEZONE_QUICK_PICKS:
        buf.append({"text": label, "callback_data": f"tb:tz:{tz_name}"})
        if len(buf) == 2:
            rows.append(buf)
            buf = []
    buf.append({"text": "✏️ Custom City / UTC", "callback_data": "tb:tz:custom"})
    rows.append(buf)
    return rows


def build_starter_button_rows() -> list[list[dict[str, str]]]:
    return [
        [{"text": "🔗 Connect Gmail & Calendar", "callback_data": "tb:start:connect"}],
        [{"text": "🎙️ Try a 10-sec Voice Note", "callback_data": "tb:start:voice"}],
        [{"text": "🌍 Set My Timezone", "callback_data": "tb:start:tz"}],
    ]


def build_static_button_rows(text: str, *, chat_id: str = "") -> list[list[dict[str, str]]]:
    s = (text or "").strip()
    if s.startswith(("🧠 **Hey, welcome to your Second Brain!", "🧠 **Welcome to Tuik Brain —")):
        return build_starter_button_rows()
    if s.startswith("🌍 **Choose Your Timezone**"):
        return build_timezone_button_rows()
    if s.startswith("🌍 **Enter Your Timezone**"):
        return [[{"text": "✖️ Cancel", "callback_data": "tb:tz_cancel"}]]
    if s.startswith("🔍 **No saved notes matched "):
        return [[{"text": "🔗 Connect Apps", "callback_data": "tb:connect"}]]
    if s.startswith("⚠️ **Sync finished with issues"):
        return _state.peek_dynamic_button_rows("sync_issues", chat_id, consume=True) or _fallback_sync_buttons_from_text(s)
    if s.startswith("✅ **Open Follow-Ups"):
        return build_loops_button_rows(s, chat_id=chat_id)
    if s.startswith("⚠️ **Confirm Follow-Up Removal**"):
        return _state.peek_dynamic_button_rows("loop_dismiss", chat_id, consume=True)
    return build_connect_button_rows(s, chat_id=chat_id)


async def is_brain_empty(*, timeout_s: int = 5) -> bool:
    """Fast, fail-safe check: True only when 0 connected apps AND 0 saved notes."""
    try:
        data = await asyncio.wait_for(
            call_tb(["digest", "--hours", "24"], timeout_s=timeout_s),
            timeout=timeout_s + 0.5,
        )
    except Exception:
        return False
    if not isinstance(data, dict) or data.get("error"):
        return False
    total = data.get("total_items")
    connected = data.get("connected_sources")
    if not isinstance(total, int) or not isinstance(connected, list):
        return False
    return total == 0 and len(connected) == 0


async def render_start_message() -> str:
    if await is_brain_empty():
        return STARTER_WELCOME_TEXT
    return WELCOME_TEXT


async def apply_account_rename(acct: dict[str, Any], new_alias: str) -> str:
    clean_alias = " ".join((new_alias or "").split()).strip()[:48]
    if not clean_alias:
        return "⚠️ Please provide a non-empty label."
    toolkit = str(acct.get("toolkit") or acct.get("provider") or "").strip()
    aid = str(acct.get("id") or "").strip()
    if not (toolkit and aid):
        return "⚠️ Could not identify which account to rename. Tap `/labels` to pick an account again."
    data = await call_tb(["rename-account", toolkit, "--account-id", aid, "--alias", clean_alias], timeout_s=25)
    if data.get("error"):
        return f"⚠️ Could not update label: {_text_utils.friendly_cli_error(str(data['error']))}"
    app_label = str(acct.get("app_label") or PROVIDER_LABELS.get(toolkit, toolkit.title()))
    emoji = str(acct.get("emoji") or _APP_EMOJIS.get(toolkit, "🔗"))
    ident = _format_account_identity(acct)
    return (
        "✅ **Account Label Updated**\n\n"
        f"{emoji} **{app_label}**: {ident}\n"
        f"**New label:** **{clean_alias}**"
    )


async def cmd_labels(args: str = "", *, chat_id: str = "") -> str:
    conn_data = await call_tb(["connections"], timeout_s=15)
    if conn_data.get("error"):
        return f"⚠️ Could not load connected accounts: {_text_utils.friendly_cli_error(str(conn_data['error']))}"
    raw = args.strip()
    accounts = collect_connected_accounts(conn_data)
    if chat_id:
        _state.store_label_accounts(chat_id, accounts)
    if not raw:
        return render_label_picker(conn_data, chat_id=chat_id)

    parts = raw.split(None, 1)
    selector = parts[0].strip()
    new_alias = parts[1].strip() if len(parts) > 1 else ""
    matched: dict[str, Any] | None = None
    if selector.isdigit():
        idx = int(selector) - 1
        if 0 <= idx < len(accounts):
            matched = accounts[idx]
    else:
        low = selector.lower()
        exact = [
            a
            for a in accounts
            if low in {str(a.get("email") or "").lower(), str(a.get("id") or "").lower(), str(a.get("alias") or "").lower()}
        ]
        if len(exact) == 1:
            matched = exact[0]
    if not matched:
        return render_label_picker(conn_data, chat_id=chat_id)
    if not new_alias:
        if chat_id:
            _state.set_pending_label_edit(chat_id, matched)
        return render_label_prompt(matched)
    return await apply_account_rename(matched, new_alias)


def _mark_native_statuses(out: dict[str, bool], native_entries: Any) -> None:
    for entry in native_entries or []:
        if not (isinstance(entry, dict) and entry.get("connected")):
            continue
        prov = str(entry.get("provider") or "").lower()
        if prov:
            out["granola" if prov == "granola_mcp" else prov] = True
        for svc in entry.get("services") or []:
            s_low = str(svc or "").lower()
            if s_low:
                out["granola" if s_low == "granola_mcp" else s_low] = True


def _mark_composio_statuses(out: dict[str, bool], comp: Any) -> None:
    if not isinstance(comp, dict):
        return
    for tk, info in (comp.get("toolkits") or {}).items():
        if isinstance(info, dict) and info.get("connected"):
            tk_low = str(tk).lower()
            out["granola" if tk_low == "granola_mcp" else tk_low] = True
    for acct in comp.get("accounts") or []:
        if isinstance(acct, dict) and str(acct.get("status") or "").lower() in {"active", "connected"}:
            tk_low = str(acct.get("toolkit") or "").lower()
            if tk_low:
                out["granola" if tk_low == "granola_mcp" else tk_low] = True


def status_map_from_connections(data: dict[str, Any]) -> dict[str, bool]:
    out: dict[str, bool] = {}
    if not isinstance(data, dict) or data.get("error"):
        return out
    _mark_native_statuses(out, data.get("native"))
    _mark_composio_statuses(out, data.get("composio"))
    for slug in ("granola", "fireflies", "notion", "google"):
        node = data.get(slug)
        if isinstance(node, dict) and (node.get("connected") or node.get("configured")):
            out[slug] = True
    return out


def extract_connect_args(slug: str, *, alias: str = "", code: str = "", key: str = "") -> tuple[list[str], str | None]:
    """Build CLI args and optional stdin payload (secrets never pass through argv)."""
    if slug == "google":
        cmd = ["connect", "google", "--code", code] if code else ["connect", "google", "--paste"]
        if alias:
            cmd.extend(["--alias", alias])
        return cmd, None
    if slug in {"granola", "fireflies", "notion"}:
        if code:
            oauth_flag = ["--oauth"] if slug == "granola" else []
            return ["connect", slug, *oauth_flag, "--code", code], None
        if key:
            return ["connect", slug, "--key", "-"], key
    cmd = ["connect", slug]
    if alias:
        cmd.extend(["--alias", alias])
    return cmd, None


def _format_non_url_connect_response(label: str, data: dict[str, Any]) -> str:
    sub_links: list[tuple[str, str]] = []
    for key, val in data.items():
        if not isinstance(val, dict):
            continue
        sub_url = str(val.get("auth_url") or val.get("redirect_url") or val.get("connect_url") or "").strip()
        if sub_url:
            sub_slug = _canon_provider(str(key).replace("_", ""))
            sub_label = PROVIDER_LABELS.get(sub_slug, str(key).replace("_", " ").title())
            sub_links.append((sub_label, sub_url))
    if sub_links:
        lines = [f"🔗 **Connect {label}**\n"]
        for sub_label, sub_url in sub_links:
            lines.append(f"• **{sub_label}:** [Tap here to sign in]({sub_url})")
        lines.append("\nTap each link to sign in. Once approved, it activates automatically.")
        return "\n".join(lines)

    for key in ("message", "instructions", "summary", "text"):
        raw_msg = data.get(key)
        if isinstance(raw_msg, str) and raw_msg.strip():
            msg = raw_msg.strip()
            if not (msg.startswith("{") and msg.endswith("}")) and "tuikbrain " not in msg.lower():
                clean = _text_utils.friendly_cli_error(msg)
                return f"ℹ️ **{label}:** {clean}"

    status = str(data.get("status") or "").strip().replace("_", " ")
    if status:
        return f"ℹ️ **{label}:** {status.capitalize()}. Use `/connect` to check status or try again."
    return f"ℹ️ **{label}:** Couldn't generate a sign-in link right now. Please try `/connect` again in a moment."


def render_connect_link(slug: str, label: str, data: dict[str, Any], *, chat_id: str = "") -> str:
    if data.get("error"):
        return f"⚠️ Could not start **{label}** connection: {_text_utils.friendly_cli_error(str(data['error']))}"
    status = str(data.get("status") or "").lower()
    if status == "connected":
        if chat_id:
            _state.clear_pending_oauth(chat_id)
        acct = f" ({data['account']})" if data.get("account") else ""
        return f"✅ **{label}** is connected{acct}! Syncing recent items in the background."
    url = str(data.get("auth_url") or data.get("redirect_url") or data.get("connect_url") or "").strip()
    if not url:
        return _format_non_url_connect_response(label, data)
    if status == "pending_oauth" or "127.0.0.1" in str(data.get("instructions") or ""):
        if chat_id:
            _state.set_pending_oauth(chat_id, slug, label)
        key_hint = (
            f"\n\n*(Or paste a {label} API key directly right here if you prefer.)*"
            if slug in {"fireflies", "granola", "notion"}
            else ""
        )
        return (
            f"🔗 **Connect {label}**\n\n"
            f"[Tap here to sign in]({url})\n\n"
            "1. Tap the button below and approve access in your browser.\n"
            "2. Your browser will redirect to a `http://127.0.0.1:...` page (it won't load, and that's expected).\n"
            "3. Copy that full `127.0.0.1` URL from your address bar and paste it back here in chat to finish connecting."
            f"{key_hint}"
        )
    return (
        f"🔗 **Connect {label}**\n\n"
        f"[Tap here to sign in]({url})\n\n"
        "Tap the button below to sign in. Once you approve access you can close the tab, and it activates automatically. "
        "The button stays valid for about 10 minutes."
    )


async def complete_paste_oauth_url(pasted_url: str, *, provider_hint: str = "") -> str:
    parsed = urlparse(pasted_url.strip())
    prov = provider_hint
    label = PROVIDER_LABELS.get(prov, prov.title()) if prov else ""
    if not prov:
        prov, label = LOCAL_OAUTH_PORT_PROVIDER.get(str(parsed.port or ""), ("", ""))
    if not prov:
        return "⚠️ That local redirect URL doesn't match a supported connector. Try `/connect` again."
    qs = parse_qs(parsed.query)
    if qs.get("error"):
        desc = (qs.get("error_description") or qs.get("error") or ["access denied"])[0]
        return f"⚠️ **{label}** authorization wasn't completed ({desc}). Run `/connect {prov}` to try again."

    cmd_args, stdin_text = extract_connect_args(prov, code=pasted_url.strip())
    data = await call_tb(cmd_args, timeout_s=45, stdin_text=stdin_text)
    if data.get("error"):
        return f"⚠️ Could not finish **{label}** sign-in: {_text_utils.friendly_cli_error(str(data['error']))}"
    if str(data.get("status") or "").lower() == "connected":
        _state.track_bg_task(asyncio.create_task(call_tb(["ingest"], timeout_s=120)))
    return render_connect_link(prov, label, data)


async def _show_connect_menu() -> str:
    conn_data = await call_tb(["connections"], timeout_s=15)
    if conn_data.get("error"):
        return render_connect_menu({})
    return render_connect_menu(conn_data)


_LOCAL_OAUTH_PREFIXES = (
    "http://127.0.0.1",
    "http://localhost",
    "https://127.0.0.1",
    "https://localhost",
)


def _match_local_provider(tokens: list[str]) -> tuple[str, list[str]]:
    if len(tokens) >= 2:
        two_norm = re.sub(r"[^a-z0-9]", "", (tokens[0] + tokens[1]).lower())
        if two_norm in _LOCAL_LOOKUP_MAP:
            return _LOCAL_LOOKUP_MAP[two_norm], tokens[2:]
    one_norm = re.sub(r"[^a-z0-9]", "", tokens[0].lower())
    if one_norm in _LOCAL_LOOKUP_MAP:
        return _LOCAL_LOOKUP_MAP[one_norm], tokens[1:]
    return "", []


def _looks_like_provider_key(slug: str, tok: str) -> bool:
    if slug not in {"granola", "fireflies", "notion"}:
        return False
    if not _button_selector._SECRET_TOKEN_RE.fullmatch(tok):
        return False
    return not (re.fullmatch(r"[a-z]+", tok.lower()) and len(tok) < 28)


def _parse_connect_rest_tokens(slug: str, rest: list[str]) -> tuple[str, str, str] | None:
    if any("?" in tok and not tok.lower().startswith(_LOCAL_OAUTH_PREFIXES[:2]) for tok in rest):
        return None
    if any(tok.lower() in _CONNECT_NON_ALIAS_WORDS for tok in rest):
        return None

    fields = {"alias": "", "key": "", "code": ""}
    plain_words: list[str] = []
    idx = 0
    while idx < len(rest):
        tok = rest[idx]
        low = tok.lower()
        if low in {"--code", "--key", "--alias"} and idx + 1 < len(rest):
            val = rest[idx + 1]
            fields[low[2:]] = val[:48] if low == "--alias" else val
            idx += 2
            continue
        if low.startswith("--"):
            return None
        if low.startswith(_LOCAL_OAUTH_PREFIXES):
            fields["code"] = tok
        elif _looks_like_provider_key(slug, tok):
            fields["key"] = tok
        else:
            plain_words.append(tok)
        idx += 1

    if plain_words:
        if len(plain_words) > 3:
            return None
        cand_alias = re.sub(r"[^a-zA-Z0-9._ -]", "", " ".join(plain_words))[:48].strip()
        if not cand_alias:
            return None
        fields["alias"] = fields["alias"] or cand_alias
    return fields["alias"], fields["key"], fields["code"]


def resolve_connect_local(raw: str) -> dict[str, str] | None:
    """Deterministically resolve `/connect <slug/alias> [alias|url|key]` before calling Haiku."""
    tokens = (raw or "").strip().split()
    if not tokens:
        return None
    slug, rest = _match_local_provider(tokens)
    if not slug:
        return None
    if not rest:
        return {"provider": slug, "alias": "", "secret": "", "code_url": ""}
    parsed = _parse_connect_rest_tokens(slug, rest)
    if parsed is None:
        return None
    alias, key_val, code_url = parsed
    return {"provider": slug, "alias": alias, "secret": key_val, "code_url": code_url}


async def _execute_connect_flow(
    slug: str,
    *,
    alias: str = "",
    code_url: str = "",
    api_key: str = "",
    chat_id: str = "",
) -> str:
    label = PROVIDER_LABELS.get(slug, slug.title())
    cmd_args, stdin_text = extract_connect_args(slug, alias=alias, code=code_url, key=api_key)
    data = await call_tb(cmd_args, timeout_s=45, stdin_text=stdin_text)
    if str(data.get("status") or "").lower() == "connected" and (api_key or code_url):
        if chat_id:
            _state.clear_pending_oauth(chat_id)
        _state.track_bg_task(asyncio.create_task(call_tb(["ingest"], timeout_s=120)))
    return render_connect_link(slug, label, data, chat_id=chat_id)


async def cmd_connect(args: str = "", *, chat_id: str = "") -> str:
    raw = args.strip()
    if not raw or raw.lower() in {"status", "list", "accounts", "show"}:
        return await _show_connect_menu()
    if raw.lower() in {"labels", "label", "rename"}:
        return await cmd_labels("", chat_id=chat_id)

    tokens = raw.split()
    first = tokens[0].lower()
    if first in CONNECT_DIGITS:
        slug, label = CONNECT_DIGITS[first]
        alias = " ".join(tokens[1:]).strip()[:48] if len(tokens) > 1 and not tokens[1].startswith("--") else ""
        cmd_args, stdin_text = extract_connect_args(slug, alias=alias)
        data = await call_tb(cmd_args, timeout_s=30, stdin_text=stdin_text)
        return render_connect_link(slug, label, data, chat_id=chat_id)

    local = resolve_connect_local(raw)
    if local is not None:
        return await _execute_connect_flow(
            local["provider"],
            alias=local["alias"],
            code_url=local["code_url"],
            api_key=local["secret"],
            chat_id=chat_id,
        )

    resolved = await asyncio.to_thread(_button_selector.resolve_connect_command, raw)
    slug = str(resolved.get("provider") or "") if resolved.get("ran") and resolved.get("action") != "status" else ""
    if slug:
        return await _execute_connect_flow(
            slug,
            alias=str(resolved.get("alias") or ""),
            code_url=str(resolved.get("code_url") or ""),
            api_key=str(resolved.get("secret") or ""),
            chat_id=chat_id,
        )
    return await _show_connect_menu()


async def handle_tb_builtin_command(cmd: str, args: str, *, chat_id: str = "") -> str:
    handlers = {
        "summary": lambda: cmd_summary(args),
        "search": lambda: cmd_search(args),
        "loops": lambda: cmd_loops(args, chat_id=chat_id),
        "reminders": lambda: cmd_reminders(args),
        "revert": lambda: cmd_undo(args),
        "undo": lambda: cmd_undo(args),
        "sync": lambda: cmd_sync(args, chat_id=chat_id),
        "customize": lambda: cmd_customize(args),
        "connect": lambda: cmd_connect(args, chat_id=chat_id),
        "labels": lambda: cmd_labels(args, chat_id=chat_id),
    }
    fn = handlers.get(cmd)
    return await fn() if fn else ""
