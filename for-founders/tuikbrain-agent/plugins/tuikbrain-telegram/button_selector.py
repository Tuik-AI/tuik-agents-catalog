"""DeepSeek V4.1 Flash structured decision router for Tuik Brain Telegram UX."""

from __future__ import annotations

import contextvars
import hashlib
import http.client
import importlib
import importlib.util
import json
import logging
import os
from pathlib import Path
import re
import sys
import time
from typing import Any

from pydantic import BaseModel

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
_prompts = _load_sibling("button_prompts")
_decision_api = _load_sibling("decision_api")
CONNECT_APP_CATALOG: dict[str, str] = _providers.CONNECT_APP_CATALOG
_CONNECT_ALIAS_NORM: dict[str, str] = _providers.CONNECT_ALIAS_NORM
OPTIONAL_INTEGRATION_CATALOG: dict[str, dict[str, Any]] = _providers.OPTIONAL_INTEGRATION_CATALOG
_PROVIDER_LABELS: dict[str, str] = {p.slug: p.label for p in _providers.PROVIDERS}

ACTION_CATALOG: dict[str, dict[str, str]] = _prompts.ACTION_CATALOG
TelegramUIDecision = _prompts.TelegramUIDecision
ConnectCommandDecision = _prompts.ConnectCommandDecision
PendingOAuthReplyDecision = _prompts.PendingOAuthReplyDecision
PendingLabelReplyDecision = _prompts.PendingLabelReplyDecision
_UI_SYSTEM_PROMPT: str = _prompts.UI_SYSTEM_PROMPT
_CONNECT_SYSTEM_PROMPT: str = _prompts.CONNECT_SYSTEM_PROMPT
_PENDING_REPLY_SYSTEM_PROMPT: str = _prompts.PENDING_REPLY_SYSTEM_PROMPT
_PENDING_LABEL_SYSTEM_PROMPT: str = _prompts.PENDING_LABEL_SYSTEM_PROMPT

_LOG = logging.getLogger("tuikbrain_telegram.button_selector")
BUTTON_SELECTOR_MODEL = "deepseek/deepseek-v4.1-flash-1214"
DEFAULT_TIMEOUT_S = 8.0
_OPENROUTER_HOST = "openrouter.ai"
_OPENROUTER_PATH = "/api/v1/chat/completions"

_ACTIVE_SCHEMA: contextvars.ContextVar[type[BaseModel] | None] = contextvars.ContextVar(
    "_ACTIVE_SCHEMA",
    default=None,
)

_MUTATION_TOOLS = frozenset(
    {
        "brain_remember",
        "brain_edit",
        "brain_append",
        "brain_forget",
        "brain_restore",
        "brain_capture_voice",
        "brain_link",
    }
)
_SAVE_TOOLS = frozenset({"brain_remember", "brain_capture_voice"})
_CONNECTION_TOOLS = frozenset(
    {
        "brain_connections",
        "brain_connect",
        "brain_disconnect",
        "brain_rename_account",
    }
)

_SECRET_TOKEN_RE = re.compile(
    r"(?<!\S)(?:"
    r"(?:sk-or-v1-|sk-ant-|sk_|sk-|ntn_|secret_|grn_|ff_|xox[baprs]-|ghp_)[A-Za-z0-9._-]{8,}"
    r"|[A-Za-z0-9_-]{24,}"
    r")(?=$|[\s,.;:!?)'\"`])"
)
_URL_IN_TEXT_RE = re.compile(r"https?://[^\s<>\"'`]+", re.IGNORECASE)


def _read_env_file_secret(path: Path, name: str) -> str:
    try:
        if not path.is_file():
            return ""
        for raw_line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == name:
                return v.strip().strip("'\"")
    except OSError:
        return ""
    return ""


def _scoped_openrouter_key() -> tuple[str, bool]:
    try:
        from agent.secret_scope import current_secret_scope, is_multiplex_active

        multiplex = is_multiplex_active()
        scope = current_secret_scope()
        scoped = str((scope or {}).get("OPENROUTER_API_KEY") or "").strip()
        return scoped, multiplex
    except Exception as exc:
        _LOG.debug("secret_scope unavailable: %s", type(exc).__name__)
        return "", False


def _resolve_openrouter_api_key() -> str:
    scoped, multiplex = _scoped_openrouter_key()
    if scoped:
        return scoped
    profile_dir = Path(__file__).resolve().parents[2]
    candidates = [profile_dir / ".tuikbrain" / ".env", profile_dir / ".env"]
    if not (profile_dir / ".tuikbrain").is_dir():
        candidates.append(Path.home() / ".tuikbrain" / ".env")
    for candidate in candidates:
        found = _read_env_file_secret(candidate, "OPENROUTER_API_KEY")
        if found:
            return found
    if not multiplex:
        env_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
        if env_key:
            return env_key
    try:
        from hermes_cli.secrets import get_secret  # type: ignore[import-not-found]

        return str(get_secret("OPENROUTER_API_KEY") or "").strip()
    except Exception as exc:
        _LOG.debug("hermes_cli.secrets unavailable: %s", type(exc).__name__)
        return ""


def _strip_json_fences(raw: str) -> str:
    txt = (raw or "").strip()
    if txt.startswith("```"):
        return re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.DOTALL).strip()
    return txt


def _invoke_http_json(
    api_key: str,
    system_prompt: str,
    user_payload: dict[str, Any],
    *,
    max_tokens: int,
    timeout_s: float,
) -> tuple[dict[str, Any] | None, str]:
    body = json.dumps(
        {
            "model": BUTTON_SELECTOR_MODEL,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            "response_format": {"type": "json_object"},
            "reasoning": {"effort": "none"},
            "temperature": 0.0,
            "max_tokens": max_tokens,
        }
    ).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://tuikbrain.local",
        "X-OpenRouter-Title": "Tuik Brain Telegram Decision Router",
    }
    conn = http.client.HTTPSConnection(_OPENROUTER_HOST, timeout=timeout_s)
    try:
        conn.request("POST", _OPENROUTER_PATH, body=body, headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", errors="replace")
        if resp.status >= 400:
            return None, f"http_{resp.status}"
        payload = json.loads(raw)
        content = str((((payload.get("choices") or [{}])[0].get("message") or {}).get("content")) or "")
        parsed = json.loads(_strip_json_fences(content))
        return (parsed, "") if isinstance(parsed, dict) else (None, "invalid_json_type")
    except Exception as exc:
        return None, type(exc).__name__
    finally:
        conn.close()


def _parse_model_json(raw: str, target_schema: type[BaseModel]) -> tuple[dict[str, Any] | None, str]:
    cleaned = _strip_json_fences(raw)
    if not cleaned:
        return None, "invalid_structured_output"
    try:
        return target_schema.model_validate_json(cleaned).model_dump(), ""
    except Exception:
        try:
            parsed = json.loads(cleaned)
        except Exception as exc:
            return None, type(exc).__name__
        if isinstance(parsed, dict):
            try:
                return target_schema.model_validate(parsed).model_dump(), ""
            except Exception:
                return parsed, ""
        return None, "invalid_json_type"


def _invoke_openai_structured(
    api_key: str,
    system_prompt: str,
    user_payload: dict[str, Any],
    target_schema: type[BaseModel],
    *,
    max_tokens: int,
    timeout_s: float,
) -> tuple[dict[str, Any] | None, str]:
    from openai import OpenAI

    client = OpenAI(
        api_key=api_key,
        base_url=f"https://{_OPENROUTER_HOST}/api/v1",
        timeout=timeout_s,
        max_retries=1,
        default_headers={
            "HTTP-Referer": "https://tuikbrain.local",
            "X-OpenRouter-Title": "Tuik Brain Telegram Decision Router",
        },
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
    ]

    try:
        completion = client.beta.chat.completions.parse(
            model=BUTTON_SELECTOR_MODEL,
            messages=messages,
            temperature=0.0,
            max_tokens=max_tokens,
            extra_body={"reasoning": {"effort": "none"}},
            response_format=target_schema,
        )
        msg = completion.choices[0].message if completion.choices else None
        parsed = getattr(msg, "parsed", None) if msg is not None else None
        if isinstance(parsed, BaseModel):
            return parsed.model_dump(), ""
        raw = getattr(msg, "content", None) if msg is not None else None
        if isinstance(raw, str) and raw.strip():
            return _parse_model_json(raw, target_schema)
    except Exception as exc:
        status = getattr(exc, "status_code", None)
        if status in {401, 402, 403, 429} or (isinstance(status, int) and status >= 500):
            return None, f"http_{status}"
        _LOG.debug("beta.chat.completions.parse failed, trying chat.completions.create: %s", type(exc).__name__)

    completion = client.chat.completions.create(
        model=BUTTON_SELECTOR_MODEL,
        messages=messages,
        temperature=0.0,
        max_tokens=max_tokens,
        response_format={"type": "json_object"},
        extra_body={"reasoning": {"effort": "none"}},
    )
    msg = completion.choices[0].message if completion.choices else None
    raw = getattr(msg, "content", None) if msg is not None else None
    if isinstance(raw, str) and raw.strip():
        return _parse_model_json(raw, target_schema)
    return None, "invalid_structured_output"


def _call_haiku_decision_api(
    system_prompt: str,
    user_payload: dict[str, Any],
    *,
    schema: type[BaseModel] | None = None,
    max_tokens: int = 320,
    timeout_s: float = DEFAULT_TIMEOUT_S,
) -> tuple[dict[str, Any] | None, str]:
    api_key = _resolve_openrouter_api_key()
    if not api_key:
        return None, "missing_openrouter_key"

    target_schema = schema or _ACTIVE_SCHEMA.get() or TelegramUIDecision
    try:
        return _invoke_openai_structured(
            api_key,
            system_prompt,
            user_payload,
            target_schema,
            max_tokens=max_tokens,
            timeout_s=timeout_s,
        )
    except ImportError:
        parsed, err = _invoke_http_json(
            api_key,
            system_prompt,
            user_payload,
            max_tokens=max_tokens,
            timeout_s=timeout_s,
        )
        if isinstance(parsed, dict):
            try:
                return target_schema.model_validate(parsed).model_dump(), ""
            except Exception:
                return parsed, ""
        return parsed, err
    except Exception as exc:
        status = getattr(exc, "status_code", None)
        if status:
            return None, f"http_{status}"
        return None, type(exc).__name__


_ORIG_HAIKU_CALLER = _call_haiku_decision_api
_LOCALHOST_URL_RE = re.compile(r"https?://(?:127\.0\.0\.1|localhost)(?::\d+)?[^\s<>\"'`]*", re.IGNORECASE)
_LABEL_FILLER_RE = re.compile(
    r"(?i)\b(?:call\s+it|rename(?:\s+\w+){0,2}\s+to|change(?:\s+\w+){0,2}\s+to|set(?:\s+\w+){0,2}\s+to|make\s+it|label\s*:|please|thanks)\b"
)

_ACTION_DECISION_RULES: dict[str, str] = {
    "save_to_brain": (
        "True ONLY if reply_text presents unsaved research, web info, contact lookup, or pasted text "
        "and explicitly offers/asks whether to save it to Tuik Brain. False on OAuth sign-in prompts or already-saved notes."
    ),
    "clean_these_up": (
        "True ONLY if reply_text reviews duplicate contacts, stale follow-ups, or Brain Health tidy-up items "
        "and offers to clean, merge, or review them."
    ),
    "undo_last": (
        "True ONLY if mutated_brain is true AND reply_text confirms saving, editing, archiving, or updating a note or follow-up."
    ),
    "todays_summary": (
        "True ONLY on a welcome card or brief status card (NEVER on conversation resets, and False if reply_text already IS a summary)."
    ),
    "open_follow_ups": (
        "True ONLY on a welcome card or brief status card (NEVER on conversation resets, and False if reply_text already lists follow-ups)."
    ),
    "sync_now": (
        "True ONLY when connections were checked/healthy or a non-blocking sync makes sense right now (NEVER on pending OAuth sign-in prompts)."
    ),
    "edit_labels": (
        "True ONLY when a connection tool ran in this turn and reply_text lists connected accounts or asks which account to label/rename (NEVER on pending OAuth sign-in prompts)."
    ),
    "check_connections": (
        "True ONLY if the user hit a connection/sync snag and no direct Connect OAuth URL button is already included."
    ),
}

_OPT_DECISION_RULES: dict[str, str] = {
    "zernio": (
        "True ONLY if user asks to send DMs on LinkedIn, Instagram, X, or other social platforms, or publish/schedule social posts. "
        "False on normal notes, search, summaries, follow-ups, or OAuth prompts."
    ),
    "context_dev": (
        "True ONLY if user asks for deep competitor/brand intelligence from G2, Google Maps, or Reddit reviews. "
        "False on normal notes, search, summaries, or OAuth prompts."
    ),
    "treg": (
        "True ONLY if user asks for contact lookup, dossier enrichment, verified work email finding, or when treg.to research is unconfigured. "
        "False on normal notes, search, summaries, or OAuth prompts."
    ),
    "composio": (
        "True ONLY if user asks to connect Gmail/Outlook/CRM/Drive/Notion/Slack AND Composio itself is not yet configured "
        "(NEVER True if a live 1-click OAuth sign-in link is already in candidate_links)."
    ),
}

_URL_KIND_CRITERIA: dict[str, str] = {
    "ignore": "Search result, article, social profile/post, website, docs, or 127.0.0.1/localhost URL (keep inline, do NOT make a button).",
    **{
        f"oauth_{slug}": f"OAuth / app sign-in link specifically to connect {label}."
        for slug, label in _PROVIDER_LABELS.items()
    },
    "oauth_other": "OAuth / app sign-in link for an app not listed above.",
    "opt_zernio": "Optional integration upgrade/connect link for Zernio (zernio.link or zernio.com).",
    "opt_context_dev": "Optional integration upgrade/connect link for Context.dev (link.context.dev or context.dev).",
    "opt_treg": "Optional integration upgrade/connect link for treg.to (go.treg.to).",
    "opt_composio": "Optional integration setup link for Composio (app.composio.dev, non-billing).",
    "billing_openrouter": "OpenRouter credits/billing top-up link.",
    "keys_openrouter": "OpenRouter API keys settings link.",
    "billing_composio": "Composio billing management link.",
    "billing_treg": "treg.to credits top-up link.",
}

_URL_KIND_LABELS: dict[str, str] = {
    **{f"oauth_{slug}": f"🔗 Connect {label}" for slug, label in _PROVIDER_LABELS.items()},
    "opt_zernio": "🚀 Connect Zernio",
    "opt_context_dev": "🔍 Connect Context.dev",
    "opt_treg": "⚡ Connect treg.to",
    "opt_composio": "🔗 Connect Composio",
    "billing_openrouter": "💳 Top Up OpenRouter",
    "keys_openrouter": "🔑 OpenRouter Keys",
    "billing_composio": "💳 Manage Composio Billing",
    "billing_treg": "💳 Top Up treg.to",
}

_REPL_CRITERIA: dict[str, str] = {
    "use_below": "Link starts a sentence or follows punctuation like '.', ':', or '—' -> replace with 'Use the button below'.",
    "the_below": "Link is preceded by a verb or preposition like 'Tap', 'Click', 'Use', or 'via' -> replace with 'the button below'.",
    "via_below": "Link is preceded by a noun phrase without a preposition -> replace with 'via the button below'.",
}
_REPL_TEXT: dict[str, str] = {
    "use_below": "Use the button below",
    "the_below": "the button below",
    "via_below": "via the button below",
}


def _select_telegram_ui_with_decisions(
    payload: dict[str, Any],
    *,
    compact_links: list[dict[str, Any]],
    mutated_brain: bool,
    saved_in_turn: bool,
    tools_list: list[str],
) -> dict[str, Any] | None:
    api_key = _resolve_openrouter_api_key()
    if not api_key or _decision_api is None:
        return None
    allow_research_save = any("lookup" in t or "web_search" in t for t in tools_list)
    used_connections = _has_any_tool(tools_list, _CONNECTION_TOOLS)

    questions: dict[str, dict[str, Any]] = {}
    for aid, rule in _ACTION_DECISION_RULES.items():
        if aid == "undo_last" and not mutated_brain:
            continue
        if aid == "save_to_brain" and saved_in_turn and not allow_research_save:
            continue
        if aid == "edit_labels" and not used_connections:
            continue
        questions[f"act_{aid}"] = {"type": "noul", "instructions": rule}
    for opt_key, rule in _OPT_DECISION_RULES.items():
        questions[f"opt_{opt_key}"] = {"type": "noul", "instructions": rule}
    for item in compact_links:
        idx = int(item["index"])
        questions[f"url_{idx}_kind"] = {
            "type": "choice",
            "instructions": (
                f"Classify candidate_links index={idx} (url={item['url'][:160]}, "
                f"link_text={item['link_text'][:80]}, line_context={item['line_context'][:160]}) independently."
            ),
            "criteria": _URL_KIND_CRITERIA,
        }
        questions[f"url_{idx}_repl"] = {
            "type": "choice",
            "instructions": f"Pick the grammatical inline replacement phrase for candidate_links index={idx} in line_context.",
            "criteria": _REPL_CRITERIA,
        }

    answers = _decision_api.call_decision_api(
        api_key,
        payload,
        questions,
        timeout=4.0,
        title="Tuik Brain Telegram Decision Router",
    )
    if answers is None:
        return None

    url_buttons: list[dict[str, Any]] = []
    for item in compact_links:
        idx = int(item["index"])
        kind = _decision_api.choice_value(answers, f"url_{idx}_kind", default="ignore")
        if kind == "oauth_other":
            # Rare unknown OAuth app name — let DeepSeek synthesize the exact button label
            return None
        include = kind != "ignore" and kind in _URL_KIND_LABELS
        repl_key = _decision_api.choice_value(answers, f"url_{idx}_repl", default="use_below")
        url_buttons.append({
            "index": idx,
            "include": include,
            "label": _URL_KIND_LABELS.get(kind, "🔗 Open Link"),
            "inline_replacement": _REPL_TEXT.get(repl_key, "Use the button below"),
        })

    scored_actions: list[tuple[float, str]] = []
    for aid in _ACTION_DECISION_RULES:
        qkey = f"act_{aid}"
        if qkey not in questions:
            continue
        prob = _decision_api.noul_prob(answers, qkey)
        if prob is not None and prob >= 0.62:
            scored_actions.append((prob, aid))
    scored_actions.sort(reverse=True)
    action_ids = [aid for _, aid in scored_actions[:3]]
    if "save_to_brain" in action_ids and "discard_save" not in action_ids:
        action_ids.append("discard_save")

    opt_keys = [
        opt_key
        for opt_key in _OPT_DECISION_RULES
        if _decision_api.noul_yes(answers, f"opt_{opt_key}", threshold=0.65)
    ][:3]

    return {
        "url_buttons": url_buttons,
        "action_buttons": action_ids,
        "optional_integrations": opt_keys,
        "reason": "gemini-decision",
    }


def _mask_secrets_for_router(text: str) -> tuple[str, dict[str, str]]:
    """Replace token-like secrets outside URLs so raw keys never leave the host."""
    url_spans = [m.span() for m in _URL_IN_TEXT_RE.finditer(text or "")]
    restore: dict[str, str] = {}
    idx = 0

    def _repl(match: re.Match[str]) -> str:
        nonlocal idx
        s, e = match.span()
        if any(s >= u_start and e <= u_end for u_start, u_end in url_spans):
            return match.group(0)
        tok = match.group(0)
        if re.fullmatch(r"[a-z]+", tok.lower()) and len(tok) < 28:
            return tok
        placeholder = f"<SECRET_TOKEN_{idx}>"
        idx += 1
        restore[placeholder] = tok
        return placeholder

    return _SECRET_TOKEN_RE.sub(_repl, text or ""), restore


def _sanitize_button_label(raw: str, *, default: str = "🔗 Open Link") -> str:
    cleaned = " ".join(str(raw or "").split()).strip()
    if not cleaned:
        return default
    return (cleaned[:37].rstrip() + "…") if len(cleaned) > 38 else cleaned


def _pair_action_rows(action_ids: list[str]) -> list[list[dict[str, str]]]:
    rows: list[list[dict[str, str]]] = []
    if "save_to_brain" in action_ids:
        rows.append([dict(ACTION_CATALOG["save_to_brain"]), dict(ACTION_CATALOG["discard_save"])])
        action_ids = [a for a in action_ids if a not in {"save_to_brain", "discard_save"}]

    pair_buf: list[dict[str, str]] = []
    for aid in action_ids:
        spec = ACTION_CATALOG.get(aid)
        if not spec:
            continue
        pair_buf.append(dict(spec))
        if len(pair_buf) == 2:
            rows.append(pair_buf)
            pair_buf = []
    if pair_buf:
        rows.append(pair_buf)
    return rows


def _has_any_tool(tools_list: list[str], targets: frozenset[str]) -> bool:
    return any(t in targets or any(t.endswith(f"__{m}") for m in targets) for t in tools_list)


def _compact_candidate_links(candidate_links: list[dict[str, Any]] | tuple[dict[str, Any], ...]) -> list[dict[str, Any]]:
    compact: list[dict[str, Any]] = []
    for item in candidate_links[:6]:
        compact.append(
            {
                "index": int(item.get("index", len(compact))),
                "url": str(item.get("url") or "")[:300],
                "link_text": str(item.get("link_text") or "")[:100],
                "line_context": str(item.get("line_context") or "")[:220],
                "preceding_context": [str(x)[:160] for x in (item.get("preceding_context") or [])[:3]],
            }
        )
    return compact


def _parse_url_buttons(raw_urls: Any, valid_indices: set[int]) -> list[dict[str, Any]]:
    if not isinstance(raw_urls, list):
        return []
    url_buttons: list[dict[str, Any]] = []
    seen_idx: set[int] = set()
    for entry in raw_urls:
        if not isinstance(entry, dict):
            continue
        try:
            idx = int(entry.get("index", -1))
        except (TypeError, ValueError):
            continue
        if idx not in valid_indices or idx in seen_idx:
            continue
        seen_idx.add(idx)
        url_buttons.append(
            {
                "index": idx,
                "include": bool(entry.get("include", True)),
                "label": _sanitize_button_label(str(entry.get("label") or "")),
                "inline_replacement": str(entry.get("inline_replacement") or "Use the button below").strip()
                or "Use the button below",
            }
        )
    return url_buttons


def _filter_action_buttons(
    raw_actions: Any,
    *,
    mutated_brain: bool,
    saved_in_turn: bool,
    tools_list: list[str],
) -> list[str]:
    if not isinstance(raw_actions, list):
        return []
    allow_research_save = any("lookup" in t or "web_search" in t for t in tools_list)
    used_connections = _has_any_tool(tools_list, _CONNECTION_TOOLS)
    chosen: list[str] = []
    for raw_id in raw_actions:
        aid = str(raw_id or "").strip()
        if aid not in ACTION_CATALOG or aid in chosen:
            continue
        if aid == "undo_last" and not mutated_brain:
            continue
        if aid == "save_to_brain" and saved_in_turn and not allow_research_save:
            continue
        if aid == "edit_labels" and not used_connections:
            continue
        chosen.append(aid)
        if len(chosen) >= 3:
            break
    if "discard_save" in chosen and "save_to_brain" not in chosen:
        chosen = [a for a in chosen if a != "discard_save"]
    return chosen


def build_optional_integration_rows(
    keys: Any,
    *,
    existing_text: str = "",
    existing_urls: set[str] | None = None,
) -> list[list[dict[str, str]]]:
    """Build Telegram inline URL rows for optional integrations, skipping URLs already present."""
    if not isinstance(keys, list):
        return []
    text_urls = [u.lower() for u in _URL_IN_TEXT_RE.findall(existing_text or "")]
    seen_urls = set(existing_urls or set())
    lower_seen = {u.lower() for u in seen_urls}
    all_urls = (*text_urls, *lower_seen)
    has_live_oauth = any(
        any(h in u for h in ("connect.composio.dev", "/oauth", "oauth2", "authorize"))
        for u in all_urls
    )
    rows: list[list[dict[str, str]]] = []
    for raw_key in keys:
        key = str(raw_key or "").strip().lower()
        spec = OPTIONAL_INTEGRATION_CATALOG.get(key)
        if not spec:
            continue
        if key == "composio" and has_live_oauth:
            continue
        url = str(spec["url"])
        if url in seen_urls:
            continue
        if any(str(kw) in u for u in all_urls for kw in spec.get("keywords", ())):
            continue
        seen_urls.add(url)
        rows.append([{"text": str(spec["text"]), "url": url}])
        if len(rows) >= 3:
            break
    return rows


def select_telegram_ui(
    reply_text: str,
    *,
    user_message: str = "",
    turn_tools: list[str] | tuple[str, ...] = (),
    turn_events: list[str] | tuple[str, ...] = (),
    candidate_links: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    has_media: bool = False,
) -> dict[str, Any]:
    """Use Claude Haiku 5.5 to decide URL button labels and contextual action buttons."""
    tools_list = [str(t) for t in turn_tools if str(t)]
    events_list = [str(e) for e in turn_events if str(e)]
    mutated_brain = "mutated_brain" in events_list or _has_any_tool(tools_list, _MUTATION_TOOLS)
    saved_in_turn = "saved_in_turn" in events_list or _has_any_tool(tools_list, _SAVE_TOOLS)
    compact_links = _compact_candidate_links(candidate_links)

    payload = {
        "latest_user_message": (user_message or "")[:500],
        "tools_used_in_turn": tools_list[:12],
        "turn_events": events_list[:10],
        "mutated_brain": mutated_brain,
        "saved_in_turn": saved_in_turn,
        "has_media": bool(has_media),
        "candidate_links": compact_links,
        "reply_text": (reply_text or "")[:3000],
        "action_catalog": {k: v["text"] for k, v in ACTION_CATALOG.items()},
    }

    t0 = time.monotonic()
    decision: dict[str, Any] | None = None
    err = ""
    if _call_haiku_decision_api is _ORIG_HAIKU_CALLER:
        decision = _select_telegram_ui_with_decisions(
            payload,
            compact_links=compact_links,
            mutated_brain=mutated_brain,
            saved_in_turn=saved_in_turn,
            tools_list=tools_list,
        )
    if decision is None:
        tok = _ACTIVE_SCHEMA.set(TelegramUIDecision)
        try:
            decision, err = _call_haiku_decision_api(_UI_SYSTEM_PROMPT, payload, max_tokens=360)
        finally:
            _ACTIVE_SCHEMA.reset(tok)
    elapsed_ms = int((time.monotonic() - t0) * 1000)
    if decision is None:
        return {
            "ran": False,
            "url_buttons": [],
            "rows": [],
            "optional_url_rows": [],
            "reason": "",
            "error": err,
            "latency_ms": elapsed_ms,
        }

    valid_indices = {int(c["index"]) for c in compact_links}
    url_buttons = _parse_url_buttons(decision.get("url_buttons"), valid_indices)
    chosen_actions = _filter_action_buttons(
        decision.get("action_buttons"),
        mutated_brain=mutated_brain,
        saved_in_turn=saved_in_turn,
        tools_list=tools_list,
    )
    existing_candidate_urls = {str(c.get("url") or "") for c in compact_links if c.get("url")}
    optional_url_rows = build_optional_integration_rows(
        decision.get("optional_integrations"),
        existing_text=reply_text,
        existing_urls=existing_candidate_urls,
    )
    return {
        "ran": True,
        "url_buttons": url_buttons,
        "rows": _pair_action_rows(chosen_actions),
        "optional_url_rows": optional_url_rows,
        "reason": str(decision.get("reason") or "")[:160],
        "error": "",
        "latency_ms": elapsed_ms,
    }


def resolve_connect_command(raw_args: str) -> dict[str, Any]:
    """Parse natural `/connect ...` arguments via Claude Haiku 5.5 (with secret masking)."""
    clean = (raw_args or "").strip()
    if not clean:
        return {"ran": True, "action": "menu", "provider": "", "alias": "", "secret": "", "code_url": ""}

    masked_text, restore = _mask_secrets_for_router(clean)
    payload = {"input": masked_text[:300], "apps": CONNECT_APP_CATALOG}
    decision: dict[str, Any] | None = None
    err = ""
    if _call_haiku_decision_api is _ORIG_HAIKU_CALLER and _decision_api is not None:
        api_key = _resolve_openrouter_api_key()
        if api_key:
            prov_criteria = {
                "none": "No specific app/provider named or ambiguous.",
                **{k: v for k, v in CONNECT_APP_CATALOG.items()},
            }
            answers = _decision_api.call_decision_api(
                api_key,
                payload,
                {
                    "action": {
                        "type": "choice",
                        "instructions": "Classify the /connect command action.",
                        "criteria": {
                            "connect": "User wants to connect an app/provider.",
                            "status": "User asks to see current connection status.",
                            "menu": "Empty or unclear input; show connect menu.",
                        },
                    },
                    "provider": {
                        "type": "choice",
                        "instructions": "Pick the exact canonical provider key matching input, or 'none'.",
                        "criteria": prov_criteria,
                    },
                    "has_alias": {
                        "type": "noul",
                        "instructions": "True ONLY if the user explicitly specified a custom account label/alias (like 'work', 'personal', 'acme') in addition to the app name.",
                    },
                },
                timeout=4.0,
                title="Tuik Brain Connect Command Router",
            )
            if answers is not None and not _decision_api.noul_yes(answers, "has_alias", threshold=0.55):
                prov_choice = _decision_api.choice_value(answers, "provider", default="none")
                m_local = _LOCALHOST_URL_RE.search(clean)
                decision = {
                    "action": _decision_api.choice_value(answers, "action", default="connect"),
                    "provider": "" if prov_choice == "none" else prov_choice,
                    "alias": "",
                    "secret_placeholder": next(iter(restore.keys()), "") if len(restore) == 1 else "",
                    "code_url": m_local.group(0) if m_local else "",
                }
    if decision is None:
        tok = _ACTIVE_SCHEMA.set(ConnectCommandDecision)
        try:
            decision, err = _call_haiku_decision_api(_CONNECT_SYSTEM_PROMPT, payload, max_tokens=180)
        finally:
            _ACTIVE_SCHEMA.reset(tok)
    if decision is None:
        return {"ran": False, "action": "menu", "provider": "", "alias": "", "secret": "", "code_url": "", "error": err}

    action = str(decision.get("action") or "connect").strip().lower()
    if action not in {"connect", "status", "menu"}:
        action = "connect"
    prov = str(decision.get("provider") or "").strip().lower()
    prov = _CONNECT_ALIAS_NORM.get(re.sub(r"[^a-z0-9]", "", prov), prov)
    if prov not in CONNECT_APP_CATALOG:
        prov = ""
    if not prov and action == "connect":
        action = "menu"

    alias = re.sub(r"[^a-zA-Z0-9._ -]", "", " ".join(str(decision.get("alias") or "").split()))[:48].strip()
    secret_ph = str(decision.get("secret_placeholder") or "").strip()
    return {
        "ran": True,
        "action": action,
        "provider": prov,
        "alias": alias,
        "secret": restore.get(secret_ph, "") if secret_ph else "",
        "code_url": str(decision.get("code_url") or "").strip(),
        "error": "",
    }


def classify_pending_oauth_reply(
    raw_text: str,
    *,
    pending_provider: str,
    pending_label: str,
) -> dict[str, Any]:
    """Classify a plain-text reply during an active paste-mode OAuth flow without trapping chat."""
    clean = (raw_text or "").strip()
    if not clean:
        return {"ran": True, "kind": "normal_chat", "secret": "", "code_url_or_query": ""}

    masked_text, restore = _mask_secrets_for_router(clean)
    decision: dict[str, Any] | None = None
    err = ""
    if _call_haiku_decision_api is _ORIG_HAIKU_CALLER and _decision_api is not None:
        api_key = _resolve_openrouter_api_key()
        if api_key:
            answers = _decision_api.call_decision_api(
                api_key,
                {
                    "pending_provider": pending_provider,
                    "pending_label": pending_label or pending_provider,
                    "message": masked_text[:600],
                },
                {
                    "kind": {
                        "type": "choice",
                        "instructions": "Classify the user's reply during an active app-connection prompt so normal chat is never trapped.",
                        "criteria": {
                            "oauth_callback": "Message contains a localhost/127.0.0.1 redirect URL or code=...&state=... OAuth callback snippet.",
                            "api_key": "User is pasting an API key or integration token (<SECRET_TOKEN_N>).",
                            "cancel": "User explicitly says cancel, nevermind, or skip connecting this app.",
                            "normal_chat": "Anything else: questions, switching topics, asking about notes/calendar, or greetings.",
                        },
                    }
                },
                timeout=4.0,
                title="Tuik Brain Pending OAuth Router",
            )
            if answers is not None:
                k = _decision_api.choice_value(answers, "kind", default="normal_chat")
                m_local = _LOCALHOST_URL_RE.search(clean)
                decision = {
                    "kind": k,
                    "secret_placeholder": next(iter(restore.keys()), "") if (k == "api_key" and restore) else "",
                    "code_url_or_query": (m_local.group(0) if m_local else clean) if k == "oauth_callback" else "",
                }
    if decision is None:
        prompt = _PENDING_REPLY_SYSTEM_PROMPT.replace(
            "{pending_label}", pending_label or pending_provider
        ).replace("{pending_provider}", pending_provider)
        tok = _ACTIVE_SCHEMA.set(PendingOAuthReplyDecision)
        try:
            decision, err = _call_haiku_decision_api(prompt, {"message": masked_text[:600]}, max_tokens=160)
        finally:
            _ACTIVE_SCHEMA.reset(tok)
    if decision is None:
        return {"ran": False, "kind": "normal_chat", "secret": "", "code_url_or_query": "", "error": err}

    kind = str(decision.get("kind") or "normal_chat").strip().lower()
    if kind not in {"oauth_callback", "api_key", "cancel", "normal_chat"}:
        kind = "normal_chat"
    secret_ph = str(decision.get("secret_placeholder") or "").strip()
    secret = restore.get(secret_ph, "") if secret_ph else ""
    if kind == "api_key" and not secret and len(restore) == 1:
        secret = next(iter(restore.values()))
    code_val = str(decision.get("code_url_or_query") or "").strip() or (clean if kind == "oauth_callback" else "")

    return {"ran": True, "kind": kind, "secret": secret, "code_url_or_query": code_val, "error": ""}


def classify_pending_label_reply(
    raw_text: str,
    *,
    account_desc: str,
    current_alias: str = "",
) -> dict[str, Any]:
    """Classify a plain-text reply during an active interactive label-rename prompt."""
    clean = " ".join((raw_text or "").split()).strip()
    if not clean:
        return {"ran": True, "kind": "normal_chat", "label": ""}
    low = clean.lower()
    if low in {"cancel", "nevermind", "never mind", "skip", "stop", "keep it"}:
        return {"ran": True, "kind": "cancel", "label": ""}

    decision: dict[str, Any] | None = None
    err = ""
    if _call_haiku_decision_api is _ORIG_HAIKU_CALLER and _decision_api is not None:
        api_key = _resolve_openrouter_api_key()
        if api_key:
            answers = _decision_api.call_decision_api(
                api_key,
                {
                    "account_desc": account_desc or "connected account",
                    "current_alias": current_alias or "none",
                    "message": clean[:300],
                },
                {
                    "kind": {
                        "type": "choice",
                        "instructions": "The user was asked for a new account label. Classify their reply.",
                        "criteria": {
                            "new_label": "User sent a new label/tag for the account (e.g. 'Personal', 'Work', 'call it Consulting').",
                            "cancel": "User explicitly says cancel, nevermind, skip, or keep it.",
                            "normal_chat": "User ignored the rename prompt and asked a question or started another request.",
                        },
                    }
                },
                timeout=4.0,
                title="Tuik Brain Pending Label Router",
            )
            if answers is not None:
                k = _decision_api.choice_value(answers, "kind", default="normal_chat")
                if k in {"cancel", "normal_chat"}:
                    decision = {"kind": k, "label": ""}
                elif k == "new_label" and len(clean) <= 48 and len(clean.split()) <= 4 and not _LABEL_FILLER_RE.search(clean):
                    decision = {"kind": "new_label", "label": clean.strip("\"'` ")}
    if decision is None:
        prompt = _PENDING_LABEL_SYSTEM_PROMPT.replace(
            "{account_desc}", account_desc or "connected account"
        ).replace("{current_alias}", current_alias or "none")
        tok = _ACTIVE_SCHEMA.set(PendingLabelReplyDecision)
        try:
            decision, err = _call_haiku_decision_api(prompt, {"message": clean[:300]}, max_tokens=120)
        finally:
            _ACTIVE_SCHEMA.reset(tok)
    if decision is None:
        # Safe short-label fallback when decision router is unavailable offline/timeout
        if len(clean) <= 48 and "?" not in clean and len(clean.split()) <= 5:
            return {"ran": False, "kind": "new_label", "label": clean[:48], "error": err}
        return {"ran": False, "kind": "normal_chat", "label": "", "error": err}

    kind = str(decision.get("kind") or "normal_chat").strip().lower()
    if kind not in {"new_label", "cancel", "normal_chat"}:
        kind = "normal_chat"
    lbl = " ".join(str(decision.get("label") or "").split()).strip()[:48]
    if kind == "new_label" and not lbl:
        lbl = clean[:48]
    return {"ran": True, "kind": kind, "label": lbl, "error": ""}
