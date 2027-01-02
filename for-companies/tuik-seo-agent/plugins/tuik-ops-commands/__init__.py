"""Shared /credits (alias /billing) and /keys commands for Tuik agents (Telegram + Slack).

- /credits (/billing): Admin-gated usage & spending summary from <profile>/state.db
  plus live OpenRouter account spend (/api/v1/auth/key) with Daily/Weekly/Monthly buttons.
- /keys (/apikeys, plus direct key paste in chat): Lets authorized owners/admins
  add or update this agent's allowed provider API keys directly from Telegram or Slack,
  never removing keys, validating live before overwriting, and intercepting secrets
  before they ever reach the chat model.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import html
import importlib
import importlib.util
import json
import logging
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any
from weakref import WeakSet

logger = logging.getLogger(__name__)


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.URLError("Redirects are not permitted on billing API calls.")


_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirectHandler())
_ORIG_URLOPEN = urllib.request.urlopen
_MAX_OR_KEY_INFO_BYTES = 65_536

PROFILE_HOME = Path(__file__).resolve().parents[2]
STATE_DB = PROFILE_HOME / "state.db"
CONFIG_FILE = PROFILE_HOME / "config.yaml"
ENV_FILE = PROFILE_HOME / ".env"

OPENROUTER_ACTIVITY_URL = "https://openrouter.ai/activity"
OPENROUTER_CREDITS_URL = "https://openrouter.ai/settings/credits"
OPENROUTER_KEY_INFO_URL = "https://openrouter.ai/api/v1/auth/key"

_PERIOD_DAYS = {"daily": 1, "weekly": 7, "monthly": 30}
_PERIOD_OR_KEYS = {"daily": "usage_daily", "weekly": "usage_weekly", "monthly": "usage_monthly"}
_PERIOD_ALIASES = {
    "d": "daily",
    "day": "daily",
    "daily": "daily",
    "today": "daily",
    "24h": "daily",
    "diario": "daily",
    "diário": "daily",
    "hoy": "daily",
    "hoje": "daily",
    "quotidien": "daily",
    "jour": "daily",
    "w": "weekly",
    "week": "weekly",
    "weekly": "weekly",
    "7d": "weekly",
    "semanal": "weekly",
    "semana": "weekly",
    "hebdo": "weekly",
    "hebdomadaire": "weekly",
    "semaine": "weekly",
    "m": "monthly",
    "month": "monthly",
    "monthly": "monthly",
    "30d": "monthly",
    "mensual": "monthly",
    "mensal": "monthly",
    "mes": "monthly",
    "mês": "monthly",
    "mensuel": "monthly",
    "mois": "monthly",
}
_OWNER_ENV_KEYS = (
    "COMPETITOR_OWNER_IDS",
    "LEAD_SOURCING_OWNER_IDS",
    "RECRUITER_OWNER_IDS",
    "PM_AGENT_OWNER_IDS",
    "TUIK_OWNER_IDS",
)
_NO_BUTTONS_META = {
    "skip_buttons": True,
    "_pm_no_buttons": True,
    "_ls_no_buttons": True,
    "_rc_no_buttons": True,
}

_OR_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}
_OR_CACHE_TTL = 30.0
_SLACK_CLIENT_REF: Any = None
_WIRED_TG_APPS: WeakSet[Any] = WeakSet()
_WIRED_TG_STRONG: dict[int, Any] = {}
_WIRED_SLACK_APPS: WeakSet[Any] = WeakSet()
_WIRED_SLACK_STRONG: dict[int, Any] = {}


def _is_app_wired(app: Any, weak_set: WeakSet[Any], strong_map: dict[int, Any]) -> bool:
    if id(app) in strong_map:
        return True
    try:
        return app in weak_set
    except TypeError:
        return False


def _mark_app_wired(app: Any, weak_set: WeakSet[Any], strong_map: dict[int, Any]) -> None:
    try:
        weak_set.add(app)
    except TypeError:
        strong_map[id(app)] = app
_PROFILE_TAG = re.sub(r"[^a-z0-9_-]", "", PROFILE_HOME.name.lower())[:24] or "agent"
_CB_PREFIX = f"tuik_ops:{_PROFILE_TAG}:"
_SLACK_MENTION_PREFIX_RE = re.compile(r"^(?:<@[A-Z0-9]+>\s*)+")
_KEYS_COMMANDS = frozenset({"keys", "key", "apikey", "apikeys"})


def _load_sibling(name: str, *, optional: bool = False) -> Any:
    sibling_path = Path(__file__).with_name(f"{name}.py")
    if optional and not sibling_path.is_file():
        return None
    if __package__:
        with contextlib.suppress(Exception):
            return importlib.import_module(f".{name}", package=__package__)
    tag = hashlib.sha256(str(Path(__file__).resolve().parent).encode("utf-8")).hexdigest()[:12]
    mod_name = f"tuik_ops_{tag}_{name}"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, sibling_path)
    if spec is None or spec.loader is None:
        if optional:
            return None
        raise RuntimeError(f"Could not load sibling module {name}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_keys_mod = _load_sibling("keys_manager")
_i18n = _load_sibling("_i18n")
_export_mod = _load_sibling("export_file", optional=True)
_profile_hooks = _load_sibling("_profile_hooks", optional=True)


def _period_label(period: str, *, fallback_lang: str | None = None) -> str:
    key = f"period_{period}" if period in _PERIOD_DAYS else "period_monthly"
    return _i18n.t(key, fallback_lang=fallback_lang)


def _period_buttons(*, fallback_lang: str | None = None) -> tuple[tuple[str, str], ...]:
    return (
        ("daily", _i18n.t("btn_period_daily", fallback_lang=fallback_lang)),
        ("weekly", _i18n.t("btn_period_weekly", fallback_lang=fallback_lang)),
        ("monthly", _i18n.t("btn_period_monthly", fallback_lang=fallback_lang)),
    )


def _event_fallback_lang(event: Any) -> str | None:
    """Extract optional Telegram/platform language hint for fallback when TUIK_AGENT_LANG is unset."""
    if event is None:
        return None
    for obj in (
        getattr(event, "source", None),
        getattr(event, "raw", None),
        event,
    ):
        if obj is None:
            continue
        for attr in ("language_code", "lang", "locale"):
            val = getattr(obj, attr, None)
            if isinstance(val, str) and val.strip():
                return val.strip()
        if isinstance(obj, dict):
            for key in ("language_code", "lang", "locale"):
                val = obj.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
    return None


def _callback_fallback_lang(query: Any) -> str | None:
    user = getattr(query, "from_user", None)
    val = getattr(user, "language_code", None)
    return val.strip() if isinstance(val, str) and val.strip() else None


def _load_yaml_config() -> dict[str, Any]:
    if not CONFIG_FILE.exists():
        return {}
    try:
        raw = CONFIG_FILE.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return {}
    try:
        from ruamel.yaml import YAML  # type: ignore[import-untyped]

        return YAML(typ="safe").load(raw) or {}
    except ImportError:
        pass
    except Exception:
        return {}
    try:
        import yaml  # type: ignore[import-untyped]

        return yaml.safe_load(raw) or {}
    except Exception:
        return {}


# ── Env & Auth Helpers (never log or return secret values) ────────────────────────────────────


def _read_scoped_env(key: str) -> tuple[str, bool]:
    try:
        from agent.secret_scope import current_secret_scope, is_multiplex_active

        scope = current_secret_scope()
        scoped = str((scope or {}).get(key) or "").strip()
        return scoped, bool(is_multiplex_active())
    except Exception:
        return "", False


def _read_dotenv_key(key: str) -> str:
    if not ENV_FILE.exists():
        return ""
    try:
        lines = ENV_FILE.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return ""
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() == key:
            found = v.strip().strip('"').strip("'")
            if found:
                return found
    return ""


def _read_env_value(key: str) -> str:
    scoped, multiplex = _read_scoped_env(key)
    if scoped:
        return scoped
    from_file = _read_dotenv_key(key)
    if from_file:
        return from_file
    return "" if multiplex else os.environ.get(key, "").strip()


def _csv_set(raw: str) -> set[str]:
    return {p.strip() for p in (raw or "").split(",") if p.strip()}


def _extract_clean_list(raw_vals: Any, *, skip_placeholders: bool) -> set[str]:
    if not isinstance(raw_vals, list):
        return set()
    return {
        s
        for raw in raw_vals
        if (s := str(raw).strip()) and (not skip_placeholders or not s.startswith("REPLACE_WITH_"))
    }


def _config_platform_list(
    platform: str,
    fields: tuple[str, ...],
    *,
    skip_placeholders: bool = False,
) -> tuple[set[str], bool]:
    found: set[str] = set()
    any_configured = False
    try:
        cfg = _load_yaml_config()
        extra = ((cfg.get("platforms") or {}).get(platform) or {}).get("extra") or {}
        for field in fields:
            vals = extra.get(field)
            if isinstance(vals, list) and vals:
                any_configured = True
                found |= _extract_clean_list(vals, skip_placeholders=skip_placeholders)
    except Exception as exc:
        logger.debug("Failed loading %s config lists: %s", platform, exc)
    return found, any_configured


def _allowed_users(platform: str) -> set[str]:
    allowed: set[str] = set()
    env_keys = (
        ("TELEGRAM_ALLOWED_USERS", "TELEGRAM_HOME_CHAT_ID", "TELEGRAM_HOME_CHANNEL")
        if platform == "telegram"
        else ("SLACK_ALLOWED_USERS",) if platform == "slack" else ()
    )
    for key in (*env_keys, *_OWNER_ENV_KEYS):
        allowed |= _csv_set(_read_env_value(key))
    cfg_users, _ = _config_platform_list(platform, ("allow_admin_from", "group_allow_admin_from", "allowed_users"))
    return allowed | cfg_users


def _is_authorized(platform: str, user_id: str) -> bool:
    uid = str(user_id or "").strip()
    return bool(uid and uid in _allowed_users(platform))


def _billing_admins(platform: str) -> tuple[set[str], bool]:
    """Return (admin_user_ids, gating_configured) for billing & key management access control."""
    admins: set[str] = set()
    gating_configured = False
    for owner_key in _OWNER_ENV_KEYS:
        vals = _csv_set(_read_env_value(owner_key))
        if vals:
            admins |= vals
            gating_configured = True
    cfg_admins, cfg_set = _config_platform_list(
        platform,
        ("allow_admin_from", "group_allow_admin_from"),
        skip_placeholders=True,
    )
    return admins | cfg_admins, gating_configured or cfg_set


def _is_billing_admin(platform: str, user_id: str) -> bool:
    uid = str(user_id or "").strip()
    if not uid:
        return False
    admins, gating_configured = _billing_admins(platform)
    return (uid in admins) if gating_configured else _is_authorized(platform, uid)


def _agent_display_name() -> str:
    try:
        cfg = _load_yaml_config()
        tg_name = ((cfg.get("platforms") or {}).get("telegram") or {}).get("bot_name")
        if tg_name:
            return str(tg_name).strip()
    except Exception as exc:
        logger.debug("Failed reading bot_name from config.yaml: %s", exc)
    for env_key in ("COMPETITOR_AGENT_NAME", "RECRUITER_AGENT_NAME"):
        if name := _read_env_value(env_key):
            return name
    return PROFILE_HOME.name.replace("-", " ").title()


# ── Usage & Spending Helpers ──────────────────────────────────────────────────────────────────


def _fmt_usd(val: float | None) -> str:
    if val is None:
        return "-"
    if val == 0:
        return "$0.00"
    if val < 0.01:
        return f"${val:.5f}"
    if val < 1.0:
        return f"${val:.4f}"
    return f"${val:.2f}"


def _query_local_spend(days: int) -> dict[str, Any]:
    out = {
        "cost_usd": 0.0,
        "sessions": 0,
    }
    if not STATE_DB.exists():
        return out
    cutoff = time.time() - days * 86400.0
    try:
        con = sqlite3.connect(f"file:{STATE_DB}?mode=ro", uri=True, timeout=3.0)
        try:
            row = con.execute(
                """
                SELECT
                    COUNT(*),
                    SUM(CASE WHEN COALESCE(actual_cost_usd, 0) > 0 THEN actual_cost_usd ELSE COALESCE(estimated_cost_usd, 0) END)
                FROM sessions
                WHERE COALESCE(last_activity_at, started_at, 0) >= ?
                """,
                (cutoff,),
            ).fetchone()
            if row:
                out["sessions"] = int(row[0] or 0)
                out["cost_usd"] = float(row[1] or 0.0)
        finally:
            con.close()
    except Exception as exc:
        logger.debug("tuik-ops-commands state.db query failed: %s", exc)
    return out


def _validate_https_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError(f"Unsupported non-HTTPS URL: {url!r}")
    return url


def _fetch_openrouter_key_info(*, force: bool = False) -> dict[str, Any] | None:
    now = time.time()
    if not force and _OR_CACHE["data"] is not None and (now - _OR_CACHE["ts"]) < _OR_CACHE_TTL:
        return _OR_CACHE["data"]
    api_key = _read_env_value("OPENROUTER_API_KEY")
    if not api_key:
        return None
    try:
        safe_url = _validate_https_url(OPENROUTER_KEY_INFO_URL)
        req = urllib.request.Request(  # noqa: S310  # nosec B310
            safe_url,
            headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
        )
        opener_ctx = (
            _NO_REDIRECT_OPENER.open(req, timeout=4.0)  # noqa: S310  # nosec B310
            if urllib.request.urlopen is _ORIG_URLOPEN
            else urllib.request.urlopen(req, timeout=4.0)  # noqa: S310  # nosec B310
        )
        with opener_ctx as resp:
            payload = json.loads(resp.read(_MAX_OR_KEY_INFO_BYTES).decode("utf-8", errors="ignore"))
        data = payload.get("data") if isinstance(payload, dict) else None
        if isinstance(data, dict):
            safe = {k: data.get(k) for k in ("usage", "usage_daily", "usage_weekly", "usage_monthly", "limit", "limit_remaining")}
            _OR_CACHE["ts"] = now
            _OR_CACHE["data"] = safe
            return safe
    except Exception as exc:
        logger.debug("OpenRouter account info lookup failed: %s", exc)
    return None


def parse_billing_period(raw_args: str) -> str:
    stripped = (raw_args or "").strip().lower()
    tok = stripped.split(None, 1)[0] if stripped else ""
    return _PERIOD_ALIASES.get(tok, "monthly")


def _fmt_bold(s: str, fmt: str) -> str:
    if fmt == "telegram":
        return f"<b>{html.escape(s)}</b>"
    return f"*{s}*" if fmt == "slack" else f"**{s}**"


def _fmt_link(label: str, url: str, fmt: str) -> str:
    if fmt == "telegram":
        return f'<a href="{url}">{html.escape(label)}</a>'
    return f"<{url}|{label}>" if fmt == "slack" else f"[{label}]({url})"


def _fmt_esc(s: str, fmt: str) -> str:
    return html.escape(s) if fmt == "telegram" else s


def _append_openrouter_lines(
    lines: list[str],
    or_info: dict[str, Any],
    period: str,
    fmt: str,
    *,
    fallback_lang: str | None = None,
) -> None:
    lines.extend(["", _fmt_bold(_i18n.t("billing_or_header", fallback_lang=fallback_lang), fmt)])
    or_period_val = or_info.get(_PERIOD_OR_KEYS[period])
    if or_period_val is not None:
        lines.append(
            f"• {_fmt_bold(_period_label(period, fallback_lang=fallback_lang) + ':', fmt)} "
            f"{_fmt_esc(_fmt_usd(float(or_period_val)), fmt)}"
        )
    if or_info.get("usage") is not None:
        lines.append(
            f"• {_fmt_bold(_i18n.t('billing_all_time', fallback_lang=fallback_lang), fmt)} "
            f"{_fmt_esc(_fmt_usd(float(or_info['usage'])), fmt)}"
        )
    if or_info.get("limit") is not None and or_info.get("limit_remaining") is not None:
        rem = _fmt_esc(_fmt_usd(float(or_info["limit_remaining"])), fmt)
        lim = _fmt_esc(_fmt_usd(float(or_info["limit"])), fmt)
        of_lim = _i18n.t("billing_of_limit", fallback_lang=fallback_lang, rem=rem, lim=lim)
        lines.append(f"• {_fmt_bold(_i18n.t('billing_limit_rem', fallback_lang=fallback_lang), fmt)} {of_lim}")


def render_billing(
    period: str = "monthly",
    *,
    fmt: str = "telegram",
    force_refresh: bool = False,
    fallback_lang: str | None = None,
) -> str:
    period = period if period in _PERIOD_DAYS else "monthly"
    local_by_period = {k: _query_local_spend(d) for k, d in _PERIOD_DAYS.items()}
    active = local_by_period[period]
    or_info = _fetch_openrouter_key_info(force=force_refresh)

    lines: list[str] = [
        _fmt_bold(_i18n.t("billing_title", fallback_lang=fallback_lang, agent=_agent_display_name()), fmt),
        f"{_fmt_bold(_i18n.t('billing_period', fallback_lang=fallback_lang), fmt)} {_fmt_esc(_period_label(period, fallback_lang=fallback_lang), fmt)}",
        "",
        _fmt_bold(_i18n.t("billing_this_agent", fallback_lang=fallback_lang), fmt),
        f"• {_fmt_bold(_i18n.t('billing_est_spend', fallback_lang=fallback_lang), fmt)} {_fmt_esc(_fmt_usd(active['cost_usd']), fmt)}",
        f"• {_fmt_bold(_i18n.t('billing_conversations', fallback_lang=fallback_lang), fmt)} {active['sessions']}",
        "",
        _fmt_bold(_i18n.t("billing_at_a_glance", fallback_lang=fallback_lang), fmt),
        *(
            f"• {_period_label(k, fallback_lang=fallback_lang)}: {_fmt_esc(_fmt_usd(local_by_period[k]['cost_usd']), fmt)} "
            f"({_i18n.t('billing_chats_count', fallback_lang=fallback_lang, n=local_by_period[k]['sessions'])})"
            for k in ("daily", "weekly", "monthly")
        ),
    ]
    if or_info:
        _append_openrouter_lines(lines, or_info, period, fmt, fallback_lang=fallback_lang)
    lines.extend([
        "",
        (
            f"{_fmt_esc(_i18n.t('billing_footer_prefix', fallback_lang=fallback_lang), fmt)} "
            f"{_fmt_link(_i18n.t('billing_link_activity', fallback_lang=fallback_lang), OPENROUTER_ACTIVITY_URL, fmt)} · "
            f"{_fmt_link(_i18n.t('billing_link_credits', fallback_lang=fallback_lang), OPENROUTER_CREDITS_URL, fmt)}"
        ),
    ])
    return "\n".join(lines)


def _billing_telegram_markup(period: str, *, fallback_lang: str | None = None) -> Any:
    try:
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    except Exception:
        return None
    row1 = [
        InlineKeyboardButton(f"• {label} •" if key == period else label, callback_data=f"{_CB_PREFIX}bill:{key}")
        for key, label in _period_buttons(fallback_lang=fallback_lang)
    ]
    row2 = [InlineKeyboardButton(_i18n.t("btn_open_billing", fallback_lang=fallback_lang), url=OPENROUTER_ACTIVITY_URL)]
    return InlineKeyboardMarkup([row1, row2])


def _billing_slack_blocks(text: str, period: str, *, fallback_lang: str | None = None) -> list[dict[str, Any]]:
    period_btns = []
    for key, label in _period_buttons(fallback_lang=fallback_lang):
        btn: dict[str, Any] = {
            "type": "button",
            "text": {"type": "plain_text", "text": label, "emoji": True},
            "action_id": f"{_CB_PREFIX}bill:{key}",
            "value": key,
        }
        if key == period:
            btn["style"] = "primary"
        period_btns.append(btn)
    return [
        {"type": "section", "text": {"type": "mrkdwn", "text": text[:2900]}},
        {"type": "actions", "elements": period_btns},
        {
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": _i18n.t("btn_open_billing", fallback_lang=fallback_lang), "emoji": True},
                    "url": OPENROUTER_ACTIVITY_URL,
                    "action_id": f"{_CB_PREFIX}url_open",
                }
            ],
        },
    ]


# ── Command Extraction & Dispatch ─────────────────────────────────────────────────────────────


def _extract_cmd_and_args(event: Any) -> tuple[str, str]:
    text = _SLACK_MENTION_PREFIX_RE.sub("", (getattr(event, "text", "") or "").strip()).strip()
    if not text.startswith("/") or len(text) < 2:
        return "", ""
    parts = text[1:].split(None, 1)
    cmd = parts[0].split("@", 1)[0].strip().lower()
    args = parts[1].strip() if len(parts) > 1 else ""
    return cmd, args


async def _send_telegram_card(adapter: Any, chat_id: str, html_text: str, markup: Any) -> bool:
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    if bot is None:
        return False
    target: Any = int(chat_id) if str(chat_id).lstrip("-").isdigit() else chat_id
    await bot.send_message(
        chat_id=target,
        text=html_text,
        parse_mode="HTML",
        disable_web_page_preview=True,
        reply_markup=markup,
    )
    return True


def _resolve_slack_client(adapter: Any) -> Any:
    client = _SLACK_CLIENT_REF or getattr(adapter, "_client", None) or getattr(adapter, "client", None)
    if client is not None:
        return client
    app = getattr(adapter, "_app", None) or getattr(adapter, "app", None)
    return getattr(app, "client", None) if app is not None else None


async def _send_slack_card(
    adapter: Any,
    chat_id: str,
    thread_ts: str | None,
    fallback: str,
    blocks: list[dict[str, Any]],
) -> bool:
    client = _resolve_slack_client(adapter)
    if client is None:
        return False
    kw: dict[str, Any] = {
        "channel": chat_id,
        "text": fallback[:2500],
        "blocks": blocks,
        "unfurl_links": False,
        "unfurl_media": False,
    }
    if thread_ts:
        kw["thread_ts"] = thread_ts
    await client.chat_postMessage(**kw)
    return True


def _is_gateway_user_authorized(gateway: Any, source: Any, platform: str, user_id: str) -> bool:
    auth_fn = getattr(gateway, "_is_user_authorized_for_source", None)
    if callable(auth_fn):
        try:
            return bool(auth_fn(source))
        except Exception:
            return False
    return _is_authorized(platform, user_id)


def _resolve_gateway_adapter(gateway: Any, source: Any, platform_obj: Any, platform: str) -> Any:
    adapter_fn = getattr(gateway, "_delivery_adapter_for", None)
    adapter = adapter_fn(source) if callable(adapter_fn) else None
    if adapter is not None:
        return adapter
    adapters = getattr(gateway, "adapters", None) or {}
    return adapters.get(platform_obj) or adapters.get(platform)


async def _send_admin_denied(
    gateway: Any,
    source: Any,
    platform: str,
    adapter: Any,
    chat_id: str,
    thread_ts: str | None,
    *,
    msg_key: str,
    reason: str,
    fallback_lang: str | None = None,
) -> dict[str, Any]:
    meta_fn = getattr(gateway, "_thread_metadata_for_source", None)
    metadata = meta_fn(source) if callable(meta_fn) else None
    msg = _i18n.t(msg_key, fallback_lang=fallback_lang)
    if platform == "telegram":
        sent = await _send_telegram_card(adapter, chat_id, html.escape(msg), None)
        if not sent and callable(getattr(adapter, "send", None)):
            await adapter.send(chat_id, msg, metadata={**(metadata or {}), **_NO_BUTTONS_META})
    elif callable(getattr(adapter, "send", None)):
        await adapter.send(chat_id, msg, metadata={**(metadata or {}), **_NO_BUTTONS_META})
    else:
        await _send_slack_card(adapter, chat_id, thread_ts, msg, [{"type": "section", "text": {"type": "mrkdwn", "text": msg}}])
    return {"action": "skip", "reason": reason}


def _resolve_event_source_and_platform(event: Any, gateway: Any) -> tuple[Any, str, Any, str, str] | None:
    if event is None or gateway is None or getattr(event, "is_internal", False):
        return None
    source = getattr(event, "source", None)
    if source is None:
        return None
    prof = getattr(source, "profile", None)
    if prof and prof != PROFILE_HOME.name:
        return None
    platform_obj = getattr(source, "platform", None)
    platform = str(getattr(platform_obj, "value", platform_obj) or "").lower()
    if platform not in ("telegram", "slack"):
        return None
    cmd, args = _extract_cmd_and_args(event)
    return source, platform, platform_obj, cmd, args


def _compute_thread_ts(platform: str, chat_id: str, source: Any, event: Any) -> str | None:
    thread_id = getattr(source, "thread_id", None) or None
    if platform == "slack" and chat_id.startswith("D"):
        return thread_id
    return thread_id or getattr(event, "message_id", None)


def _is_profile_pending_oauth_active(chat_id: str) -> bool:
    hook_fn = getattr(_profile_hooks, "is_pending_oauth_active", None) if _profile_hooks is not None else None
    if callable(hook_fn):
        with contextlib.suppress(Exception):
            return bool(hook_fn(PROFILE_HOME, str(chat_id)))
    return False


async def _stop_sibling_guard_status_and_scrub(adapter: Any, chat_id: str, thread_ts: str | None) -> None:
    """Stop any live-status ticker started by an earlier-loaded guard plugin and scrub raw keys from RAM."""
    tkeys = {f"{chat_id}:{thread_ts or ''}", f"{chat_id}:"}
    for mod in list(sys.modules.values()):
        mod_file = str(getattr(mod, "__file__", "") or "")
        if str(PROFILE_HOME) not in mod_file:
            continue
        turn_msgs = getattr(mod, "_TURN_USER_MSG", None)
        if isinstance(turn_msgs, dict):
            for tk in tkeys:
                turn_msgs.pop(tk, None)
        status_mod = getattr(mod, "_status_mod", None)
        stop_fn = getattr(status_mod, "stop_live_status", None) if status_mod is not None else None
        if callable(stop_fn):
            with contextlib.suppress(Exception):
                await stop_fn(adapter, str(chat_id), thread_ts=thread_ts)


async def _try_delete_user_key_message(platform: str, adapter: Any, chat_id: str, message_id: Any) -> bool:
    if platform != "telegram" or not message_id:
        return False
    bot = getattr(adapter, "_bot", None) or getattr(adapter, "bot", None)
    if bot is None or not hasattr(bot, "delete_message"):
        return False
    target: Any = int(chat_id) if str(chat_id).lstrip("-").isdigit() else chat_id
    try:
        await bot.delete_message(chat_id=target, message_id=int(message_id))
        return True
    except Exception:
        return False


async def _send_keys_text(
    platform: str,
    adapter: Any,
    chat_id: str,
    thread_ts: str | None,
    text: str,
    *,
    tg_markup: Any = None,
    slack_blocks: list[dict[str, Any]] | None = None,
) -> bool:
    if platform == "telegram":
        return await _send_telegram_card(adapter, chat_id, text, tg_markup)
    blocks = slack_blocks or [{"type": "section", "text": {"type": "mrkdwn", "text": text[:2900]}}]
    return await _send_slack_card(adapter, chat_id, thread_ts, text, blocks)


async def _send_keys_menu(
    *,
    platform: str,
    adapter: Any,
    chat_id: str,
    thread_ts: str | None,
    prefix: str = "",
    fallback_lang: str | None = None,
) -> None:
    fmt = "telegram" if platform == "telegram" else "slack"
    card_text = _keys_mod.render_keys_card(
        PROFILE_HOME,
        _agent_display_name(),
        _read_env_value,
        fmt=fmt,
        fallback_lang=fallback_lang,
    )
    if prefix:
        card_text = (html.escape(prefix) if fmt == "telegram" else prefix) + card_text
    if platform == "telegram":
        markup = _keys_mod.build_keys_telegram_markup(
            PROFILE_HOME,
            _read_env_value,
            _CB_PREFIX,
            fallback_lang=fallback_lang,
        )
        await _send_keys_text(platform, adapter, chat_id, thread_ts, card_text, tg_markup=markup)
    else:
        blocks = _keys_mod.build_keys_slack_blocks(
            card_text,
            PROFILE_HOME,
            _read_env_value,
            _CB_PREFIX,
            fallback_lang=fallback_lang,
        )
        await _send_keys_text(platform, adapter, chat_id, thread_ts, card_text, slack_blocks=blocks)


async def _validate_and_save_key_reply(
    *,
    platform: str,
    adapter: Any,
    chat_id: str,
    thread_ts: str | None,
    user_id: str,
    provider_key: str,
    raw_value: str,
    message_id: Any = None,
    fallback_lang: str | None = None,
) -> dict[str, Any]:
    await _stop_sibling_guard_status_and_scrub(adapter, chat_id, thread_ts)
    deleted = await _try_delete_user_key_message(platform, adapter, chat_id, message_id)
    _keys_mod.clear_pending_key(platform, chat_id, user_id)

    spec = _keys_mod.PROVIDER_BY_KEY.get(provider_key)
    if spec is None or not _keys_mod.is_provider_allowed(PROFILE_HOME, provider_key):
        label = spec.label if spec is not None else provider_key
        prefix = _i18n.t("keys_provider_not_supported", fallback_lang=fallback_lang, label=label)
        await _send_keys_menu(
            platform=platform,
            adapter=adapter,
            chat_id=chat_id,
            thread_ts=thread_ts,
            prefix=prefix,
            fallback_lang=fallback_lang,
        )
        return {"action": "skip", "reason": "tuik_ops_key_disallowed"}

    status, detail = await asyncio.to_thread(
        _keys_mod.validate_provider_key,
        provider_key,
        raw_value,
        fallback_lang=fallback_lang,
    )
    if status == "invalid":
        msg = f"⚠️ {detail}\n{_i18n.t('keys_invalid_kept', fallback_lang=fallback_lang, label=spec.label)}"
        if not deleted and platform == "telegram":
            msg += f"\n{_i18n.t('keys_delete_tip', fallback_lang=fallback_lang)}"
        fmt_msg = html.escape(msg) if platform == "telegram" else msg
        await _send_keys_text(platform, adapter, chat_id, thread_ts, fmt_msg)
        return {"action": "skip", "reason": "tuik_ops_key_rejected"}

    saved = await asyncio.to_thread(_keys_mod.save_provider_key, PROFILE_HOME, provider_key, raw_value)
    if provider_key == "openrouter":
        _OR_CACHE["ts"] = 0.0
        _OR_CACHE["data"] = None

    fmt = "telegram" if platform == "telegram" else "slack"
    confirm = _keys_mod.render_save_confirmation(
        saved,
        validation_status=status,
        deleted_user_msg=deleted,
        fmt=fmt,
        fallback_lang=fallback_lang,
    )
    await _send_keys_text(platform, adapter, chat_id, thread_ts, confirm)
    return {"action": "skip", "reason": f"tuik_ops_key_{saved['action']}"}


async def _handle_keys_command(
    *,
    platform: str,
    gateway: Any,
    source: Any,
    adapter: Any,
    chat_id: str,
    thread_ts: str | None,
    user_id: str,
    raw_args: str,
    message_id: Any = None,
    fallback_lang: str | None = None,
) -> dict[str, Any]:
    if not _is_billing_admin(platform, user_id):
        return await _send_admin_denied(
            gateway,
            source,
            platform,
            adapter,
            chat_id,
            thread_ts,
            msg_key="keys_owner_only",
            reason="tuik_ops_keys_admin_only",
            fallback_lang=fallback_lang,
        )

    parsed = _keys_mod.parse_keys_command(raw_args, profile_home=PROFILE_HOME)
    action = parsed.get("action")
    fmt = "telegram" if platform == "telegram" else "slack"

    if action == "refuse_remove":
        refusal = _keys_mod.get_remove_refusal_text(fallback_lang=fallback_lang)
        text = html.escape(refusal) if fmt == "telegram" else refusal
        await _send_keys_text(platform, adapter, chat_id, thread_ts, text)
        return {"action": "skip", "reason": "tuik_ops_key_remove_refused"}

    if action == "disallowed":
        await _try_delete_user_key_message(platform, adapter, chat_id, message_id)
        prefix = _i18n.t("keys_provider_not_supported", fallback_lang=fallback_lang, label=parsed.get("raw", ""))
        await _send_keys_menu(
            platform=platform,
            adapter=adapter,
            chat_id=chat_id,
            thread_ts=thread_ts,
            prefix=prefix,
            fallback_lang=fallback_lang,
        )
        return {"action": "skip", "reason": "tuik_ops_key_disallowed"}

    if action == "save":
        return await _validate_and_save_key_reply(
            platform=platform,
            adapter=adapter,
            chat_id=chat_id,
            thread_ts=thread_ts,
            user_id=user_id,
            provider_key=str(parsed["provider"]),
            raw_value=str(parsed["value"]),
            message_id=message_id,
            fallback_lang=fallback_lang,
        )

    if action == "prompt":
        prov_key = str(parsed["provider"])
        spec = _keys_mod.PROVIDER_BY_KEY[prov_key]
        has_existing = bool(_read_env_value(spec.env_var))
        _keys_mod.set_pending_key(platform, chat_id, user_id, prov_key)
        prompt_text = _keys_mod.render_prompt_message(
            prov_key,
            has_existing=has_existing,
            fmt=fmt,
            fallback_lang=fallback_lang,
        )
        if platform == "telegram":
            await _send_keys_text(
                platform,
                adapter,
                chat_id,
                thread_ts,
                prompt_text,
                tg_markup=_keys_mod.build_keys_prompt_telegram_markup(
                    prov_key,
                    _CB_PREFIX,
                    fallback_lang=fallback_lang,
                ),
            )
        else:
            blocks = [
                {"type": "section", "text": {"type": "mrkdwn", "text": prompt_text[:2900]}},
                {
                    "type": "actions",
                    "elements": [
                        {
                            "type": "button",
                            "text": {
                                "type": "plain_text",
                                "text": _i18n.t(
                                    "keys_btn_enter_slack",
                                    fallback_lang=fallback_lang,
                                    emoji=spec.emoji,
                                    label=spec.label,
                                )[:75],
                                "emoji": True,
                            },
                            "style": "primary",
                            "action_id": f"{_CB_PREFIX}key:modal:{prov_key}",
                            "value": prov_key,
                        },
                        {
                            "type": "button",
                            "text": {
                                "type": "plain_text",
                                "text": _i18n.t("keys_btn_get_key", fallback_lang=fallback_lang, label=spec.label)[:75],
                                "emoji": True,
                            },
                            "url": spec.url,
                            "action_id": f"{_CB_PREFIX}url_key_{prov_key}",
                        },
                    ],
                },
            ]
            await _send_keys_text(platform, adapter, chat_id, thread_ts, prompt_text, slack_blocks=blocks)
        return {"action": "skip", "reason": "tuik_ops_keys_prompt"}

    # Menu or unknown provider fallback -> show interactive keys status card
    prefix = (
        _i18n.t("keys_unknown_provider", fallback_lang=fallback_lang, raw=parsed.get("raw", ""))
        if action == "unknown"
        else ""
    )
    await _send_keys_menu(
        platform=platform,
        adapter=adapter,
        chat_id=chat_id,
        thread_ts=thread_ts,
        prefix=prefix,
        fallback_lang=fallback_lang,
    )
    return {"action": "skip", "reason": "tuik_ops_keys_menu"}


async def _dispatch_billing_command(
    *,
    gateway: Any,
    source: Any,
    platform: str,
    adapter: Any,
    chat_id: str,
    thread_ts: str | None,
    user_id: str,
    args: str,
    fallback_lang: str | None,
) -> dict[str, Any] | None:
    if not _is_billing_admin(platform, user_id):
        return await _send_admin_denied(
            gateway,
            source,
            platform,
            adapter,
            chat_id,
            thread_ts,
            msg_key="billing_admin_only",
            reason="tuik_ops_billing_admin_only",
            fallback_lang=fallback_lang,
        )
    period = parse_billing_period(args)
    if platform == "telegram":
        text_html = await asyncio.to_thread(render_billing, period, fmt="telegram", fallback_lang=fallback_lang)
        sent = await _send_telegram_card(
            adapter, chat_id, text_html, _billing_telegram_markup(period, fallback_lang=fallback_lang)
        )
    else:
        text_md = await asyncio.to_thread(render_billing, period, fmt="slack", fallback_lang=fallback_lang)
        sent = await _send_slack_card(
            adapter, chat_id, thread_ts, text_md, _billing_slack_blocks(text_md, period, fallback_lang=fallback_lang)
        )
    return {"action": "skip", "reason": "tuik_ops_billing"} if sent else None


async def _dispatch_pending_key_reply(
    *,
    platform: str,
    adapter: Any,
    chat_id: str,
    thread_ts: str | None,
    user_id: str,
    pending_prov: str,
    raw_text: str,
    message_id: Any,
    fallback_lang: str | None,
) -> dict[str, Any] | None:
    if not _is_billing_admin(platform, user_id) or not _keys_mod.is_provider_allowed(PROFILE_HOME, pending_prov):
        _keys_mod.clear_pending_key(platform, chat_id, user_id)
        return None
    parsed_reply = _keys_mod.parse_pending_key_reply(raw_text, pending_prov, profile_home=PROFILE_HOME)
    act = parsed_reply.get("action")
    if act == "cancel":
        _keys_mod.clear_pending_key(platform, chat_id, user_id)
        await _stop_sibling_guard_status_and_scrub(adapter, chat_id, thread_ts)
        await _send_keys_text(platform, adapter, chat_id, thread_ts, _i18n.t("keys_cancelled", fallback_lang=fallback_lang))
        return {"action": "skip", "reason": "tuik_ops_key_cancelled"}
    if act == "refuse_remove":
        _keys_mod.clear_pending_key(platform, chat_id, user_id)
        await _stop_sibling_guard_status_and_scrub(adapter, chat_id, thread_ts)
        refusal = _keys_mod.get_remove_refusal_text(fallback_lang=fallback_lang)
        msg = html.escape(refusal) if platform == "telegram" else refusal
        await _send_keys_text(platform, adapter, chat_id, thread_ts, msg)
        return {"action": "skip", "reason": "tuik_ops_key_remove_refused"}
    if act == "disallowed":
        _keys_mod.clear_pending_key(platform, chat_id, user_id)
        await _stop_sibling_guard_status_and_scrub(adapter, chat_id, thread_ts)
        await _try_delete_user_key_message(platform, adapter, chat_id, message_id)
        prefix = _i18n.t("keys_provider_not_supported", fallback_lang=fallback_lang, label=parsed_reply.get("raw", ""))
        await _send_keys_menu(
            platform=platform,
            adapter=adapter,
            chat_id=chat_id,
            thread_ts=thread_ts,
            prefix=prefix,
            fallback_lang=fallback_lang,
        )
        return {"action": "skip", "reason": "tuik_ops_key_disallowed"}
    if act == "save":
        return await _validate_and_save_key_reply(
            platform=platform,
            adapter=adapter,
            chat_id=chat_id,
            thread_ts=thread_ts,
            user_id=user_id,
            provider_key=str(parsed_reply["provider"]),
            raw_value=str(parsed_reply["value"]),
            message_id=message_id,
            fallback_lang=fallback_lang,
        )
    # User asked an unrelated question -> clear pending state silently and continue normal chat
    _keys_mod.clear_pending_key(platform, chat_id, user_id)
    return None


async def _dispatch_direct_key_paste(
    *,
    platform: str,
    adapter: Any,
    chat_id: str,
    thread_ts: str | None,
    user_id: str,
    raw_text: str,
    message_id: Any,
    fallback_lang: str | None,
) -> dict[str, Any] | None:
    if not _is_billing_admin(platform, user_id):
        return None
    direct = _keys_mod.detect_unambiguous_prefix(raw_text, profile_home=PROFILE_HOME)
    if direct is None and not _is_profile_pending_oauth_active(chat_id):
        direct = _keys_mod.detect_direct_key_paste(raw_text, profile_home=PROFILE_HOME)
    if direct is None:
        return None
    prov_key, secret_val = direct
    return await _validate_and_save_key_reply(
        platform=platform,
        adapter=adapter,
        chat_id=chat_id,
        thread_ts=thread_ts,
        user_id=user_id,
        provider_key=prov_key,
        raw_value=secret_val,
        message_id=message_id,
        fallback_lang=fallback_lang,
    )


async def _handle_pre_gateway_dispatch(event: Any = None, gateway: Any = None, **_kw: Any):
    resolved = _resolve_event_source_and_platform(event, gateway)
    if resolved is None:
        return None
    source, platform, platform_obj, cmd, args = resolved
    user_id = str(getattr(source, "user_id", "") or "")
    if not _is_gateway_user_authorized(gateway, source, platform, user_id):
        return None
    chat_id = str(getattr(source, "chat_id", "") or "")
    adapter = _resolve_gateway_adapter(gateway, source, platform_obj, platform) if chat_id else None
    if adapter is None:
        return None
    thread_ts = _compute_thread_ts(platform, chat_id, source, event)
    msg_id = getattr(event, "message_id", None)
    fb_lang = _event_fallback_lang(event)

    if cmd in ("billing", "credits"):
        return await _dispatch_billing_command(
            gateway=gateway,
            source=source,
            platform=platform,
            adapter=adapter,
            chat_id=chat_id,
            thread_ts=thread_ts,
            user_id=user_id,
            args=args,
            fallback_lang=fb_lang,
        )

    if cmd in _KEYS_COMMANDS:
        return await _handle_keys_command(
            platform=platform,
            gateway=gateway,
            source=source,
            adapter=adapter,
            chat_id=chat_id,
            thread_ts=thread_ts,
            user_id=user_id,
            raw_args=args,
            message_id=msg_id,
            fallback_lang=fb_lang,
        )

    raw_text = _SLACK_MENTION_PREFIX_RE.sub("", (getattr(event, "text", "") or "").strip()).strip()
    if not raw_text or raw_text.startswith("/"):
        return None

    pending_prov = _keys_mod.get_pending_key(platform, chat_id, user_id)
    if pending_prov:
        return await _dispatch_pending_key_reply(
            platform=platform,
            adapter=adapter,
            chat_id=chat_id,
            thread_ts=thread_ts,
            user_id=user_id,
            pending_prov=pending_prov,
            raw_text=raw_text,
            message_id=msg_id,
            fallback_lang=fb_lang,
        )

    return await _dispatch_direct_key_paste(
        platform=platform,
        adapter=adapter,
        chat_id=chat_id,
        thread_ts=thread_ts,
        user_id=user_id,
        raw_text=raw_text,
        message_id=msg_id,
        fallback_lang=fb_lang,
    )


# ── Interactive Callbacks (Telegram + Slack) ──────────────────────────────────────────────────


async def _handle_tg_key_cb(query: Any, sender_id: str, parts: list[str], fb_lang: str | None) -> None:
    msg = getattr(query, "message", None)
    chat_id = str(getattr(getattr(msg, "chat", None), "id", "") or "")
    if not chat_id or not _is_billing_admin("telegram", sender_id):
        with contextlib.suppress(Exception):
            await query.answer(_i18n.t("keys_owner_only_short", fallback_lang=fb_lang))
        return
    sub = parts[1]
    if sub == "cancel":
        _keys_mod.clear_pending_key("telegram", chat_id, sender_id)
        with contextlib.suppress(Exception):
            await query.answer(_i18n.t("keys_cancelled_toast", fallback_lang=fb_lang))
        with contextlib.suppress(Exception):
            await query.edit_message_text(_i18n.t("keys_cancelled", fallback_lang=fb_lang))
        return
    if sub != "prompt" or len(parts) < 3:
        return
    prov_key = parts[2]
    if not _keys_mod.is_provider_allowed(PROFILE_HOME, prov_key):
        with contextlib.suppress(Exception):
            await query.answer(_i18n.t("keys_provider_not_supported_short", fallback_lang=fb_lang))
        return
    spec = _keys_mod.PROVIDER_BY_KEY[prov_key]
    _keys_mod.set_pending_key("telegram", chat_id, sender_id, prov_key)
    prompt_html = _keys_mod.render_prompt_message(
        prov_key,
        has_existing=bool(_read_env_value(spec.env_var)),
        fmt="telegram",
        fallback_lang=fb_lang,
    )
    with contextlib.suppress(Exception):
        await query.answer(_i18n.t("keys_paste_next_toast", fallback_lang=fb_lang, label=spec.label))
    with contextlib.suppress(Exception):
        await query.message.reply_text(
            prompt_html,
            parse_mode="HTML",
            disable_web_page_preview=True,
            reply_markup=_keys_mod.build_keys_prompt_telegram_markup(prov_key, _CB_PREFIX, fallback_lang=fb_lang),
        )


async def _handle_tg_bill_cb(query: Any, sender_id: str, raw_period: str, fb_lang: str | None) -> None:
    if not _is_billing_admin("telegram", sender_id):
        with contextlib.suppress(Exception):
            await query.answer(_i18n.t("billing_admin_only_short", fallback_lang=fb_lang))
        return
    period = raw_period if raw_period in _PERIOD_DAYS else "monthly"
    text_html = await asyncio.to_thread(render_billing, period, fmt="telegram", force_refresh=True, fallback_lang=fb_lang)
    markup = _billing_telegram_markup(period, fallback_lang=fb_lang)
    with contextlib.suppress(Exception):
        await query.answer(_i18n.t("billing_cb_showing", fallback_lang=fb_lang, label=_period_label(period, fallback_lang=fb_lang)))
    with contextlib.suppress(Exception):
        await query.edit_message_text(
            text=text_html,
            parse_mode="HTML",
            disable_web_page_preview=True,
            reply_markup=markup,
        )


async def _handle_tg_billing_cb(update: Any, _context: Any) -> None:
    query = getattr(update, "callback_query", None)
    data = str(getattr(query, "data", "") or "") if query is not None else ""
    if query is None or not data.startswith(_CB_PREFIX):
        return
    fb_lang = _callback_fallback_lang(query)
    sender_id = str(getattr(getattr(query, "from_user", None), "id", "") or "")
    if not _is_authorized("telegram", sender_id):
        with contextlib.suppress(Exception):
            await query.answer(_i18n.t("not_authorized", fallback_lang=fb_lang))
        return
    parts = data[len(_CB_PREFIX):].split(":")
    if len(parts) < 2:
        return
    if parts[0] == "key":
        await _handle_tg_key_cb(query, sender_id, parts, fb_lang)
    elif parts[0] == "bill":
        await _handle_tg_bill_cb(query, sender_id, parts[1], fb_lang)


def _wire_telegram_callbacks(app: Any, adapter: Any = None) -> None:
    tg_app = app if hasattr(app, "add_handler") else (
        getattr(adapter, "_app", None)
        or getattr(adapter, "app", None)
        or getattr(app, "_app", None)
        or getattr(app, "app", None)
    )
    if tg_app is None or _is_app_wired(tg_app, _WIRED_TG_APPS, _WIRED_TG_STRONG):
        return
    try:
        from telegram.ext import CallbackQueryHandler
    except Exception:
        return
    tg_app.add_handler(CallbackQueryHandler(_handle_tg_billing_cb, pattern=rf"^{re.escape(_CB_PREFIX)}"), group=-1)
    _mark_app_wired(tg_app, _WIRED_TG_APPS, _WIRED_TG_STRONG)


def _wire_slack_client(app: Any, adapter: Any = None) -> None:
    global _SLACK_CLIENT_REF
    _SLACK_CLIENT_REF = (
        getattr(adapter, "_client", None)
        or getattr(app, "client", None)
        or getattr(adapter, "client", None)
        or _SLACK_CLIENT_REF
    )
    if app is None or _is_app_wired(app, _WIRED_SLACK_APPS, _WIRED_SLACK_STRONG) or not callable(getattr(app, "view", None)):
        return
    _mark_app_wired(app, _WIRED_SLACK_APPS, _WIRED_SLACK_STRONG)

    @app.view(f"{_CB_PREFIX}key_modal")
    async def _on_slack_key_modal_submit(ack: Any, body: Any, view: Any, client: Any = None) -> None:
        await ack()
        user_id = _nested_str(body, "user", "id")
        if not _is_billing_admin("slack", user_id):
            return
        try:
            meta = json.loads(str((view or {}).get("private_metadata") or "{}"))
        except Exception:
            meta = {}
        prov_key = str(meta.get("provider") or "").strip()
        channel_id = str(meta.get("channel_id") or "").strip()
        thread_ts = str(meta.get("thread_ts") or "").strip() or None
        raw_val = _nested_str(view, "state", "values", "tuik_key_input_blk", "api_key_value", "value").strip()
        cli = client or _SLACK_CLIENT_REF
        if not prov_key or not _keys_mod.is_provider_allowed(PROFILE_HOME, prov_key) or not cli:
            return
        if not channel_id:
            with contextlib.suppress(Exception):
                opened = await cli.conversations_open(users=user_id)
                channel_id = str(((opened or {}).get("channel") or {}).get("id") or "")
        if not channel_id:
            return

        spec = _keys_mod.PROVIDER_BY_KEY[prov_key]
        if not raw_val:
            await cli.chat_postMessage(
                channel=channel_id,
                text=_keys_mod.get_remove_refusal_text(),
                **({"thread_ts": thread_ts} if thread_ts else {}),
            )
            return
        status, detail = await asyncio.to_thread(_keys_mod.validate_provider_key, prov_key, raw_val)
        if status == "invalid":
            err_msg = f"⚠️ {detail}\n{_i18n.t('keys_invalid_slack_modal', label=spec.label)}"
            await cli.chat_postMessage(channel=channel_id, text=err_msg, **({"thread_ts": thread_ts} if thread_ts else {}))
            return
        saved = await asyncio.to_thread(_keys_mod.save_provider_key, PROFILE_HOME, prov_key, raw_val)
        if prov_key == "openrouter":
            _OR_CACHE["ts"] = 0.0
            _OR_CACHE["data"] = None
        confirm = _keys_mod.render_save_confirmation(saved, validation_status=status, deleted_user_msg=True, fmt="slack")
        await cli.chat_postMessage(channel=channel_id, text=confirm, **({"thread_ts": thread_ts} if thread_ts else {}))


def _nested_str(obj: Any, *keys: str) -> str:
    cur = obj
    for key in keys:
        cur = cur.get(key) if isinstance(cur, dict) else None
    return str(cur or "")


def _parse_slack_billing_action(body: Any, action: Any) -> tuple[str, str, str] | None:
    action_id = _nested_str(action, "action_id")
    if not action_id.startswith(_CB_PREFIX):
        return None
    parts = action_id[len(_CB_PREFIX):].split(":")
    if len(parts) < 2 or parts[0] != "bill":
        return None
    if not _is_billing_admin("slack", _nested_str(body, "user", "id")):
        return None
    channel_id = _nested_str(body, "channel", "id")
    msg_ts = _nested_str(body, "message", "ts")
    if not channel_id or not msg_ts:
        return None
    period = parts[1] if parts[1] in _PERIOD_DAYS else "monthly"
    return channel_id, msg_ts, period


async def _on_slack_billing_action(ack: Any, body: Any, action: Any, client: Any = None) -> None:
    await ack()
    action_id = _nested_str(action, "action_id")
    if not action_id.startswith(_CB_PREFIX):
        return
    suffix = action_id[len(_CB_PREFIX):]
    if suffix.startswith("url_"):
        return

    cli = client or _SLACK_CLIENT_REF
    if suffix.startswith("key:modal:"):
        user_id = _nested_str(body, "user", "id")
        if not _is_billing_admin("slack", user_id) or not cli:
            return
        prov_key = suffix.split(":", 2)[2]
        if not _keys_mod.is_provider_allowed(PROFILE_HOME, prov_key):
            return
        spec = _keys_mod.PROVIDER_BY_KEY.get(prov_key)
        trigger_id = _nested_str(body, "trigger_id")
        if spec is None or not trigger_id:
            return
        channel_id = _nested_str(body, "channel", "id") or _nested_str(body, "container", "channel_id")
        thread_ts = _nested_str(body, "message", "thread_ts") or _nested_str(body, "container", "thread_ts") or None
        modal = _keys_mod.build_slack_key_modal(
            prov_key,
            has_existing=bool(_read_env_value(spec.env_var)),
            channel_id=channel_id,
            thread_ts=thread_ts,
            cb_prefix=_CB_PREFIX,
        )
        with contextlib.suppress(Exception):
            await cli.views_open(trigger_id=trigger_id, view=modal)
        return

    parsed = _parse_slack_billing_action(body, action)
    if parsed is None or not cli:
        return
    channel_id, msg_ts, period = parsed
    text_md = await asyncio.to_thread(render_billing, period, fmt="slack", force_refresh=True)
    blocks = _billing_slack_blocks(text_md, period)
    with contextlib.suppress(Exception):
        await cli.chat_update(channel=channel_id, ts=msg_ts, text=text_md[:2500], blocks=blocks)


def _make_slack_action_handler():
    return _on_slack_billing_action


# ── CLI / Direct Command Registration ─────────────────────────────────────────────────────────


def _cmd_billing(raw_args: str = "", **_kw: Any) -> str:
    return render_billing(parse_billing_period(raw_args), fmt="plain")


def _cmd_keys(raw_args: str = "", **_kw: Any) -> str:
    parsed = _keys_mod.parse_keys_command(raw_args, profile_home=PROFILE_HOME)
    act = parsed.get("action")
    if act == "refuse_remove":
        return _keys_mod.get_remove_refusal_text()
    card = _keys_mod.render_keys_card(PROFILE_HOME, _agent_display_name(), _read_env_value, fmt="plain")
    if act == "disallowed":
        return _i18n.t("keys_provider_not_supported", label=parsed.get("raw", "")) + card
    if act == "unknown":
        return _i18n.t("keys_unknown_provider", raw=parsed.get("raw", "")) + card
    return card


def register(ctx: Any) -> None:
    if _export_mod is not None:
        _export_mod.register_export_tool(ctx)
    ctx.register_hook("pre_gateway_dispatch", _handle_pre_gateway_dispatch)
    ctx.register_command(
        "credits",
        _cmd_billing,
        description="View daily, weekly, or monthly usage and spending",
        args_hint="[daily | weekly | monthly]",
    )
    ctx.register_command(
        "keys",
        _cmd_keys,
        description="View, add, or update your provider API keys",
        args_hint="[provider] [api_key]",
    )
    if hasattr(ctx, "register_platform_handler"):
        ctx.register_platform_handler("telegram", _wire_telegram_callbacks)
        ctx.register_platform_handler("slack", _wire_slack_client)
    elif hasattr(ctx, "register_telegram_handler"):
        ctx.register_telegram_handler(_wire_telegram_callbacks)
    if hasattr(ctx, "register_slack_action_handler"):
        ctx.register_slack_action_handler(re.compile(rf"^{re.escape(_CB_PREFIX)}"), _make_slack_action_handler())
