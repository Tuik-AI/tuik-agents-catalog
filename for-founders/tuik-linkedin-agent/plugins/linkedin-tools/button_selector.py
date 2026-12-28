"""DeepSeek V4.1 Flash Contextual Telegram Button Decision Model.

Instead of hardcoding brittle stage flags or regexes that misfire on async turns,
hook pitches, image concept approvals, or open questions, this module uses a fast
structured JSON call on ``deepseek/deepseek-v4.1-flash-1214`` (via OpenRouter, zero extra
dependencies) to inspect the actual outgoing Telegram message + user request +
tools used in this reply and return ONLY the contextually appropriate inline
buttons from the verified callback catalog — or an empty list when no buttons fit.
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import logging
import os
from pathlib import Path
import re
import sys
from typing import Any, Literal
import urllib.error
import urllib.request

from http_utils import (
    OPENROUTER_CHAT_URL,
    build_openrouter_chat_request,
    extract_json_object,
    resolve_openrouter_key,
    validate_http_url,
)
try:
    from openai import OpenAI
except ImportError:
    OpenAI = None  # type: ignore[assignment,misc]
from pydantic import BaseModel, Field

_LOG = logging.getLogger("linkedin_tools.button_selector")
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_BUTTON_MODEL = "deepseek/deepseek-v4.1-flash-1214"
_BUTTON_CLIENTS: dict[tuple[str, float], Any] = {}


def _load_decision_api() -> Any:
    if __package__ and __package__ in sys.modules:
        return importlib.import_module(".decision_api", package=__package__)
    parent = Path(__file__).resolve().parent
    tag = hashlib.sha256(str(parent).encode("utf-8")).hexdigest()[:12]
    mod_name = f"linkedin_tools_{tag}_decision_api"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, parent / "decision_api.py")
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_decision_api = _load_decision_api()


OptionalIntegrationKey = Literal["composio", "zernio", "context_dev", "treg"]

OPTIONAL_INTEGRATION_CATALOG: dict[str, dict[str, Any]] = {
    "composio": {
        "text": "🔗 Connect Composio",
        "url": "https://app.composio.dev",
        "keywords": ("composio.dev", "connect.composio.dev"),
    },
    "zernio": {
        "text": "🚀 Connect Zernio",
        "url": "https://zernio.link/marco-rodrigues",
        "keywords": ("zernio.link", "zernio.com", "linkedin.com/oauth"),
    },
    "context_dev": {
        "text": "🔍 Connect Context.dev",
        "url": "https://link.context.dev/marco-rodrigues",
        "keywords": ("link.context.dev", "context.dev"),
    },
    "treg": {
        "text": "⚡ Connect treg.to",
        "url": "https://go.treg.to/marco",
        "keywords": ("go.treg.to", "treg.to"),
    },
}


class LinkedInButtonDecision(BaseModel):
    mode: str = Field(
        default="none",
        description="One of: none, hook_picker, visual_options, draft_visual_first, visual_review, publish_approval, onboarding, custom.",
    )
    rows: list[list[str]] = Field(default_factory=list, description="Custom rows of callback IDs when mode is custom.")
    labels: dict[str, str] = Field(default_factory=dict, description="Optional short custom button labels.")
    contains_full_post_draft: bool = Field(
        default=False,
        description="True ONLY when outgoing_assistant_message presents a complete multi-paragraph LinkedIn post draft inside a > blockquote (never true for 3 hooks or short comment options).",
    )
    optional_integrations: list[OptionalIntegrationKey] = Field(
        default_factory=list,
        description=(
            "Optional external integration connect/upgrade button(s) ONLY when the user asks for "
            "(or the reply explains/suggests) a capability requiring an optional integration: "
            "'composio' (Gmail/Outlook email outreach, HubSpot/Pipedrive/Attio CRM, Google Sheets/Docs/Drive, Notion), "
            "'zernio' (LinkedIn/Instagram/X/social DMs, cross-platform posting on Instagram/X, or unconfigured publishing setup — NEVER when a live LinkedIn OAuth link is already present), "
            "'context_dev' (deep G2/Google Maps/Reddit competitor & review research), "
            "'treg' (B2B lead/contact sourcing, verified email finding, or unconfigured LinkedIn research). "
            "Leave empty for ALL normal LinkedIn writing, hook, visual, voice, or publishing replies."
        ),
    )
    reason: str = Field(default="", description="Short reason <= 15 words.")

# Verified Telegram callback catalog (every callback_data MUST exist in linkedin-telegram's handler)
CALLBACK_CATALOG: dict[str, str] = {
    "li:pick_hook:1": "Hook 1",
    "li:pick_hook:2": "Hook 2",
    "li:pick_hook:3": "Hook 3",
    "li:fresh_hooks": "🔄 3 Fresh Hooks",
    "li:opt:1": "✅ Option 1",
    "li:opt:2": "✅ Option 2",
    "li:opt:other": "💡 Different Idea",
    "li:add_image": "🖼 Add Image",
    "li:infographic": "📊 Add Infographic",
    "li:rewrite": "✏️ Tweak Post",
    "li:humanize": "🧹 Humanize More",
    "li:keep_text": "✅ Keep Text Only",
    "li:retry_visual": "🔄 Try Different Visual",
    "li:publish": "🚀 Publish Now",
    "li:schedule": "🗓 Schedule Best Slot",
    "li:paste_examples": "📝 Paste My Posts",
    "li:import_url": "🔍 Import From My URL",
    "li:interview": "🎙 Style Interview",
    "li:add_anti_example": "🚫 Add Anti-Example",
}

PRESET_ROWS: dict[str, list[list[str]]] = {
    "none": [],
    "hook_picker": [
        ["li:pick_hook:1", "li:pick_hook:2", "li:pick_hook:3"],
        ["li:fresh_hooks"],
    ],
    "visual_options": [
        ["li:opt:1", "li:opt:2"],
        ["li:opt:other", "li:keep_text"],
    ],
    "draft_visual_first": [
        ["li:add_image", "li:infographic"],
        ["li:rewrite", "li:humanize"],
        ["li:keep_text"],
    ],
    "visual_review": [
        ["li:publish", "li:schedule"],
        ["li:retry_visual", "li:rewrite"],
    ],
    "publish_approval": [
        ["li:publish", "li:schedule"],
        ["li:rewrite", "li:humanize"],
        ["li:add_image", "li:infographic"],
    ],
    "onboarding": [
        ["li:paste_examples", "li:import_url"],
        ["li:interview", "li:add_anti_example"],
    ],
}

_SELECTOR_SYSTEM_PROMPT = (
    "You decide which Telegram inline buttons (if any) belong under an outgoing LinkedIn Assistant reply.\n"
    "Your #1 rule: buttons MUST strictly match what the outgoing assistant message is ACTUALLY asking the user to do right now. "
    "NEVER show Publish/Schedule buttons on hook pitches, visual concept pitches, clarifying questions, status updates, or published confirmations.\n\n"
    "Return ONLY compact valid JSON:\n"
    '  {"mode": "<one of: none | hook_picker | visual_options | draft_visual_first | visual_review | publish_approval | onboarding | custom>", '
    '"rows": [["<callback_id>", ...]], '
    '"labels": {"<callback_id>": "<optional short label <= 24 chars>"}, '
    '"optional_integrations": ["composio"|"zernio"|"context_dev"|"treg"], '
    '"reason": "<short reason <= 15 words>"}\n\n'
    "Modes (prefer exact preset mode unless custom subset is clearly cleaner):\n"
    "- hook_picker: ONLY when the assistant message ACTUALLY lists 2-3 numbered/labeled hook options right now (e.g. 'Hook 1 ... Hook 2 ... Hook 3 ...') and asks the user to pick one. NEVER use hook_picker if the assistant merely mentions 'hooks' or 'hook-style openings' in a comment summary or general offer without listing actual hooks.\n"
    "- visual_options: ONLY when the assistant message ACTUALLY pitches 'Option 1' and 'Option 2' for an image concept or infographic layout and is waiting for approval BEFORE generating.\n"
    "- draft_visual_first: ONLY when the assistant message presents a full LinkedIn text draft (inside a quote block, no image attached yet) and asks if they want to add an image/infographic, tweak it, or keep it text-only.\n"
    "- visual_review: Assistant just delivered a newly generated image/infographic (MEDIA attached) and asks whether to keep/use/publish it or try a different visual.\n"
    "- publish_approval: Assistant is asking the user to tap/confirm Publish Now or Schedule Best Slot (including when post is finalized OR when publish_gate_blocked occurred because the user typed 'publish/approve' in plain text instead of tapping a button), and the post has NOT been published/scheduled yet.\n"
    "- onboarding: Assistant is guiding the user to set up their writing voice (paste posts, import LinkedIn URL, style interview, anti-examples).\n"
    "- none: Post was ALREADY published/scheduled, assistant says no LinkedIn account is connected yet (the native Connect button is attached automatically), assistant confirmed creating/deleting a reminder, summarized a comment or offered a comment reply, displayed a multi-item list (posts, people, drafts), sent a brief status/ack ('working on it'), answered a general question, or asked an open-ended question where preset buttons would not fit.\n"
    "- custom: Pick only the exact matching callback IDs from this allowed list:\n"
    + ", ".join(sorted(CALLBACK_CATALOG.keys()))
    + "\n\nOptional Integrations (`optional_integrations`, max 3 — may be populated even when mode='none'):\n"
    "- 'composio': user asks to send cold emails via Gmail/Outlook, sync a CRM (HubSpot/Pipedrive/Attio), or connect Google Sheets/Docs/Drive/Notion.\n"
    "- 'zernio': user asks to send DMs on LinkedIn/Instagram/X/other social platforms, post on Instagram/X/other social channels, or needs Zernio publishing setup (NEVER include if a live LinkedIn OAuth link is already in the message).\n"
    "- 'context_dev': user asks for deep competitor/review scraping from G2, Google Maps, or Reddit.\n"
    "- 'treg': user asks for B2B lead/contact sourcing, verified work emails, or hits an unconfigured research token.\n"
    "- Leave `optional_integrations: []` on ALL normal LinkedIn writing, hooks, visuals, comments, reminders, voice, or publish replies."
)

def _rows_from_ids(
    row_ids: list[list[str]],
    custom_labels: dict[str, str] | None = None,
) -> list[list[dict[str, str]]]:
    labels = custom_labels or {}
    rows: list[list[dict[str, str]]] = []
    seen: set[str] = set()
    total = 0
    for row in row_ids:
        if not isinstance(row, list):
            continue
        clean_row: list[dict[str, str]] = []
        for cid in row:
            key = str(cid or "").strip()
            if key not in CALLBACK_CATALOG or key in seen:
                continue
            seen.add(key)
            label = str(labels.get(key) or "").strip()
            if not label or len(label) > 26:
                label = CALLBACK_CATALOG[key]
            clean_row.append({"text": label, "callback_data": key})
            total += 1
            if total >= 6:
                break
        if clean_row:
            rows.append(clean_row)
        if total >= 6:
            break
    return rows


def _build_selector_prompt(
    assistant_message: str,
    *,
    user_message: str,
    turn_tools: list[str],
    turn_events: list[str],
    has_media: bool,
) -> tuple[str, str]:
    payload = {
        "latest_user_message": (user_message or "")[:500],
        "tools_used_in_this_reply": turn_tools[:10],
        "turn_events": turn_events[:10],
        "has_generated_media_attached": bool(has_media),
        "outgoing_assistant_message": (assistant_message or "")[:2200],
    }
    return _SELECTOR_SYSTEM_PROMPT, json.dumps(payload, ensure_ascii=False)


def _hook_picker_is_unfounded(mode: str, cb_ids: set[str], low: str) -> bool:
    wants_hooks = mode == "hook_picker" or any(c.startswith("li:pick_hook:") or c == "li:fresh_hooks" for c in cb_ids)
    return wants_hooks and "hook" not in low


def _visual_options_are_unfounded(mode: str, cb_ids: set[str], low: str) -> bool:
    wants_visual = mode == "visual_options" or "li:opt:1" in cb_ids or "li:opt:2" in cb_ids
    return wants_visual and not any(w in low for w in ("option", "concept", "visual", "image", "infographic", "layout"))


def _visual_review_has_nothing_visual(mode: str, low: str, has_media: bool) -> bool:
    return mode == "visual_review" and not has_media and not any(w in low for w in ("image", "infographic", "visual"))


def _publish_already_reported_done(mode: str, cb_ids: set[str], low: str) -> bool:
    wants_publish = mode == "publish_approval" or "li:publish" in cb_ids or "li:schedule" in cb_ids
    reported_done = any(done in low for done in ("published on linkedin", "is now live", "has been published", "scheduled for "))
    asks_confirmation = any(ask in low for ask in ("tap", "ready to", "would you like", "publish now", "confirm"))
    return wants_publish and reported_done and not asks_confirmation


def _rows_contradict_reply(mode: str, cb_ids: set[str], low: str, has_media: bool) -> bool:
    return (
        _hook_picker_is_unfounded(mode, cb_ids, low)
        or _visual_options_are_unfounded(mode, cb_ids, low)
        or _visual_review_has_nothing_visual(mode, low, has_media)
        or _publish_already_reported_done(mode, cb_ids, low)
    )


def _validate_rows_against_message(
    mode: str,
    rows: list[list[dict[str, str]]],
    text: str,
    *,
    has_media: bool = False,
) -> tuple[str, list[list[dict[str, str]]]]:
    """Reject buttons whose action contradicts what the message actually says."""
    if not rows:
        return "none", []
    low = (text or "").lower()
    cb_ids = {str(btn.get("callback_data") or "") for row in rows for btn in row}
    if _rows_contradict_reply(mode, cb_ids, low, has_media):
        return "none", []
    return mode, rows


def _get_button_client(resolved_key: str, timeout_s: float) -> Any:
    cache_key = (resolved_key, timeout_s)
    client = _BUTTON_CLIENTS.get(cache_key)
    if client is None and OpenAI is not None:
        client = OpenAI(
            api_key=resolved_key,
            base_url=OPENROUTER_BASE_URL,
            timeout=timeout_s,
            max_retries=1,
            default_headers={
                "HTTP-Referer": "https://tuik.ai",
                "X-OpenRouter-Title": "Tuik LinkedIn Agent Button Selector",
            },
        )
        _BUTTON_CLIENTS[cache_key] = client
    return client


_ORIG_GET_BUTTON_CLIENT = _get_button_client

_MODE_CRITERIA: dict[str, str] = {
    "hook_picker": "ONLY when outgoing_assistant_message ACTUALLY lists 2-3 numbered/labeled hook options right now ('Hook 1 ... Hook 2 ... Hook 3 ...') and asks the user to pick one.",
    "visual_options": "ONLY when outgoing_assistant_message ACTUALLY pitches 'Option 1' and 'Option 2' for an image concept or infographic layout and waits for approval BEFORE generating.",
    "draft_visual_first": "ONLY when outgoing_assistant_message presents a complete multi-paragraph LinkedIn text draft (inside a quote block, no image attached yet) and asks to add an image/infographic, tweak, or keep text-only.",
    "visual_review": "Assistant just delivered a newly generated image/infographic (has_media=true) and asks whether to keep/use/publish it or try a different visual.",
    "publish_approval": "Assistant is asking the user to tap/confirm Publish Now or Schedule Best Slot (post NOT published/scheduled yet).",
    "onboarding": "Assistant is guiding the user to set up their writing voice (paste posts, import LinkedIn URL, style interview, anti-examples).",
    "custom": "Only if a small custom subset of callback buttons clearly fits better than any preset mode above.",
    "none": "Post already published/scheduled, no LinkedIn account connected yet, reminder confirmed, comment summary/offer, multi-item list, status update, general Q&A, or open-ended question.",
}

_LI_OPT_RULES: dict[str, str] = {
    "composio": "True ONLY if user asks to send cold emails via Gmail/Outlook, sync a CRM (HubSpot/Pipedrive/Attio), or connect Google Sheets/Docs/Drive/Notion. False on normal LinkedIn writing/publishing.",
    "zernio": "True ONLY if user asks to send DMs on LinkedIn/Instagram/X/other social platforms, post on Instagram/X, or needs unconfigured Zernio setup (NEVER True if a live LinkedIn OAuth link is already in the message).",
    "context_dev": "True ONLY if user asks for deep competitor/review scraping from G2, Google Maps, or Reddit. False on normal LinkedIn writing/publishing.",
    "treg": "True ONLY if user asks for B2B lead/contact sourcing, verified work emails, or hits an unconfigured research token. False on normal LinkedIn writing/publishing.",
}


def _select_buttons_with_decision_api(
    resolved_key: str,
    user_msg: str,
    *,
    timeout_s: float,
) -> tuple[dict[str, Any] | None, str]:
    if _decision_api is None:
        return None, ""
    questions: dict[str, dict[str, Any]] = {
        "mode": {
            "type": "choice",
            "instructions": (
                "Pick which Telegram inline button preset strictly matches what outgoing_assistant_message "
                "is ACTUALLY asking the user to do right now. NEVER pick publish_approval on hook pitches, "
                "visual pitches, clarifying questions, or already-published confirmations."
            ),
            "criteria": _MODE_CRITERIA,
        },
        "contains_full_post_draft": {
            "type": "noul",
            "instructions": "True ONLY when outgoing_assistant_message presents a complete multi-paragraph LinkedIn post draft inside a > blockquote (never true for 3 hooks or short comment options).",
        },
        **{f"opt_{k}": {"type": "noul", "instructions": rule} for k, rule in _LI_OPT_RULES.items()},
    }
    answers = _decision_api.call_decision_api(
        resolved_key,
        user_msg,
        questions,
        timeout=min(timeout_s, 4.0),
        title="Tuik LinkedIn Agent Button Decision",
    )
    if answers is None:
        return None, ""
    mode = _decision_api.choice_value(answers, "mode", default="none")
    if mode == "custom":
        # Rare custom row layout — let DeepSeek select exact custom callback subset
        return None, ""
    opt_keys = [
        k for k in _LI_OPT_RULES if _decision_api.noul_yes(answers, f"opt_{k}", threshold=0.65)
    ][:3]
    return (
        {
            "mode": mode,
            "rows": [],
            "labels": {},
            "contains_full_post_draft": _decision_api.noul_yes(answers, "contains_full_post_draft", threshold=0.60),
            "optional_integrations": opt_keys,
            "reason": "gemini-decision",
        },
        _decision_api.decision_model(),
    )


def _call_button_selector_api(
    *,
    btn_model: str,
    resolved_key: str,
    sys_prompt: str,
    user_msg: str,
    timeout_s: float,
) -> tuple[dict[str, Any] | None, str]:
    if OpenAI is not None:
        try:
            client = _get_button_client(resolved_key, timeout_s)
            parse_fn = getattr(getattr(client, "chat", None), "completions", None)
            parse_call = getattr(parse_fn, "parse", None) or getattr(
                getattr(getattr(client, "beta", None), "chat", None), "completions", None
            ).parse
            completion = parse_call(
                model=btn_model,
                messages=[
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user_msg},
                ],
                temperature=0.0,
                max_tokens=300,
                response_format=LinkedInButtonDecision,
                extra_body={"reasoning": {"effort": "none"}},
            )
            msg = completion.choices[0].message if getattr(completion, "choices", None) else None
            parsed = getattr(msg, "parsed", None) if msg is not None else None
            if isinstance(parsed, BaseModel):
                return parsed.model_dump(), ""
            raw_content = getattr(msg, "content", None) if msg is not None else None
            if isinstance(raw_content, str) and raw_content.strip():
                decision = extract_json_object(raw_content)
                if decision:
                    return decision, ""
        except Exception as exc:
            _LOG.debug("OpenAI button selector failed, falling back to urllib: %s", exc)

    req = build_openrouter_chat_request(
        api_key=resolved_key,
        model=btn_model,
        sys_prompt=sys_prompt,
        user_msg=user_msg,
        title="Tuik LinkedIn Agent Button Selector",
        max_tokens=300,
        temperature=0.0,
    )
    ok, err = validate_http_url(req.full_url)
    if not ok:
        return None, err
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310  # nosec B310
            payload = json.loads(resp.read().decode("utf-8"))
        content = str((((payload.get("choices") or [{}])[0]).get("message") or {}).get("content") or "")
        decision = extract_json_object(content)
        return (decision, "") if decision else (None, "invalid_json_response")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, ValueError) as exc:
        return None, f"request_error:{type(exc).__name__}"


def build_optional_integration_rows(
    keys: list[str] | None,
    *,
    existing_text: str = "",
    existing_urls: set[str] | None = None,
) -> list[list[dict[str, str]]]:
    """Build Telegram inline URL button rows for optional integrations, skipping URLs already present."""
    text_urls = [u.lower() for u in re.findall(r"https?://[^\s<>)\]]+", existing_text or "")]
    seen_urls = set(existing_urls or set())
    lower_seen = {u.lower() for u in seen_urls}
    rows: list[list[dict[str, str]]] = []
    for raw_key in keys or []:
        key = str(raw_key or "").strip().lower()
        spec = OPTIONAL_INTEGRATION_CATALOG.get(key)
        if not spec:
            continue
        url = str(spec["url"])
        if url in seen_urls:
            continue
        if any(kw in u for u in (*text_urls, *lower_seen) for kw in spec.get("keywords", ())):
            continue
        seen_urls.add(url)
        rows.append([{"text": str(spec["text"]), "url": url}])
        if len(rows) >= 3:
            break
    return rows


def select_telegram_buttons(
    assistant_message: str,
    *,
    user_message: str = "",
    turn_tools: list[str] | None = None,
    turn_events: list[str] | None = None,
    has_media: bool = False,
    api_key: str | None = None,
    model: str | None = None,
    timeout_s: float = 8.0,
) -> dict[str, Any]:
    """Use Haiku-5.5 structured JSON output to choose contextual Telegram buttons."""
    if os.environ.get("LINKEDIN_DISABLE_LLM_BUTTONS", "").strip().lower() in {"1", "true", "yes"}:
        return {"ran": False, "skipped_reason": "disabled_by_env", "rows": []}

    text = (assistant_message or "").strip()
    if not text:
        return {"ran": False, "skipped_reason": "empty_message", "rows": []}

    resolved_key = resolve_openrouter_key(api_key)
    if not resolved_key:
        return {"ran": False, "skipped_reason": "missing_openrouter_api_key", "rows": []}

    btn_model = (model or os.environ.get("LINKEDIN_BUTTON_MODEL") or DEFAULT_BUTTON_MODEL).strip()
    sys_prompt, user_msg = _build_selector_prompt(
        text,
        user_message=user_message,
        turn_tools=list(turn_tools or []),
        turn_events=list(turn_events or []),
        has_media=has_media,
    )
    decision: dict[str, Any] | None = None
    err = ""
    used_model = btn_model
    if (
        _get_button_client is _ORIG_GET_BUTTON_CLIENT
        and not model
        and not os.environ.get("LINKEDIN_BUTTON_MODEL")
    ):
        decision, dec_model = _select_buttons_with_decision_api(resolved_key, user_msg, timeout_s=timeout_s)
        if decision is not None and dec_model:
            used_model = dec_model
    if decision is None:
        decision, err = _call_button_selector_api(
            btn_model=btn_model,
            resolved_key=resolved_key,
            sys_prompt=sys_prompt,
            user_msg=user_msg,
            timeout_s=timeout_s,
        )
    if decision is None:
        return {"ran": False, "skipped_reason": err, "rows": []}

    mode = str(decision.get("mode") or "none").strip().lower()
    raw_labels = decision.get("labels") if isinstance(decision.get("labels"), dict) else {}
    custom_labels = {str(k): str(v) for k, v in raw_labels.items() if isinstance(k, str) and isinstance(v, str)}

    if mode in PRESET_ROWS:
        rows = _rows_from_ids(PRESET_ROWS[mode], custom_labels)
    elif mode == "custom":
        raw_rows = decision.get("rows")
        rows = _rows_from_ids(raw_rows if isinstance(raw_rows, list) else [], custom_labels)
    else:
        rows = []

    mode, rows = _validate_rows_against_message(mode, rows, text, has_media=has_media)
    raw_opt = decision.get("optional_integrations")
    opt_keys = raw_opt if isinstance(raw_opt, list) else []
    url_rows = build_optional_integration_rows(opt_keys, existing_text=text)
    return {
        "ran": True,
        "model": used_model,
        "mode": mode,
        "contains_full_post_draft": bool(decision.get("contains_full_post_draft")) or mode == "draft_visual_first",
        "reason": str(decision.get("reason") or "")[:120],
        "rows": rows,
        "url_rows": url_rows,
    }


__all__ = [
    "CALLBACK_CATALOG",
    "DEFAULT_BUTTON_MODEL",
    "OPENROUTER_CHAT_URL",
    "OPTIONAL_INTEGRATION_CATALOG",
    "PRESET_ROWS",
    "build_optional_integration_rows",
    "select_telegram_buttons",
]
