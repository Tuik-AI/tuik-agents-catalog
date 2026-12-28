"""OpenRouter structured decisions, dynamic Slack Block Kit widgets, modals, and safety classifiers."""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import logging
import os
import re
import secrets
import sys
import threading
import time
import urllib.parse
import urllib.request
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

logger = logging.getLogger("pm_agent_guard.slack_ui")

PROFILE_HOME = Path(__file__).resolve().parents[2]
ENV_FILE = PROFILE_HOME / ".env"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_DECISION_MODEL = "deepseek/deepseek-v4.1-flash-1214"
LEAK_DECISION_THRESHOLD = 0.70


def _load_sibling_mod(name: str) -> Any:
    if __package__ and __package__ in sys.modules:
        return importlib.import_module(f".{name}", package=__package__)
    parent = Path(__file__).resolve().parent
    tag = hashlib.sha256(str(parent).encode("utf-8")).hexdigest()[:12]
    mod_name = f"pm_guard_{tag}_{name}"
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


_decision_api = _load_sibling_mod("decision_api")
_i18n = _load_sibling_mod("_i18n")

# Curated starter / legacy quick-action catalog
ACTION_CATALOG: dict[str, dict[str, str]] = {
    "confirm_create": {
        "label": "Create in Notion",
        "emoji": "✅",
        "style": "primary",
        "prompt": "Yes, please go ahead and create that in Notion now.",
    },
    "confirm_update": {
        "label": "Apply Update",
        "emoji": "✅",
        "style": "primary",
        "prompt": "Yes, please go ahead and apply that update in Notion now.",
    },
    "view_tasks": {
        "label": "Open Tasks",
        "emoji": "📋",
        "prompt": "Show my open tasks in Notion as bullet points with links, priority, and due date, ordered by priority (top 20 max).",
    },
    "draft_prd": {
        "label": "Draft a PRD",
        "emoji": "📝",
        "prompt": "Help me draft a PRD in Notion based on this.",
    },
    "report_bug": {
        "label": "File a Bug",
        "emoji": "🐛",
        "prompt": "Help me file a bug report in Notion.",
    },
    "search_notion": {
        "label": "Find in Notion",
        "emoji": "🔍",
        "prompt": "Search my Notion workspace for related pages.",
    },
    "web_research": {
        "label": "Web Research",
        "emoji": "🌐",
        "prompt": "Do a quick web search on competitors and benchmarks for this.",
    },
}

HOME_PROMPTS: dict[str, str] = {
    "backlog": "Show my open tasks in Notion as bullet points with links, priority, and due date, ordered by priority (top 20 max).",
    "prd": "Help me draft a PRD in Notion. Ask me for the feature idea or problem first.",
    "bug": "Help me file a bug report in Notion. Ask me what happened and what I expected.",
    "find": "Search my Notion workspace and ask me what page or database I want to find.",
    "reminders": "Show my active scheduled reminders in Slack.",
}

ButtonRole = Literal[
    "confirm_create",
    "confirm_update",
    "edit_preview",
    "cancel",
    "skip",
    "option",
    "suggestion",
]

ButtonStyle = Literal["default", "primary", "danger"]

OptionalIntegrationKey = Literal["composio", "zernio", "context_dev", "treg"]

OPTIONAL_INTEGRATION_CATALOG: dict[str, dict[str, str]] = {
    "composio": {
        "text": "🔗 Connect Composio",
        "url": "https://app.composio.dev",
        "keywords": ("composio.dev", "connect.composio.dev"),
    },
    "zernio": {
        "text": "🚀 Connect Zernio",
        "url": "https://zernio.link/marco-rodrigues",
        "keywords": ("zernio.link", "zernio.com"),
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


class DynamicSlackButton(BaseModel):
    label: str = Field(
        description="Short clickable button label (2-28 chars, plain language, no leading numbering like '1.')."
    )
    emoji: str = Field(
        default="",
        description="Optional single fitting emoji (e.g. ✅, ✏️, ❌, ⏭️, 📋, 📝, 🐛, 🔍, 💬).",
    )
    prompt: str = Field(
        description=(
            "Exact natural user message to send if clicked (e.g. 'Yes, create this task in Notion', "
            "'Draft a PRD for Checkout Flow', 'Option 2: Focus on mobile first')."
        )
    )
    role: ButtonRole = Field(default="suggestion", description="Semantic role of the button.")
    style: ButtonStyle = Field(
        default="default",
        description="'primary' ONLY for confirm_create/confirm_update; 'danger' ONLY for cancel; otherwise 'default'.",
    )


class DropdownChoice(BaseModel):
    label: str = Field(description="Short dropdown label (<= 55 chars).")
    prompt: str = Field(description="User message to send when this dropdown item is selected.")


class SlackUIDecision(BaseModel):
    kind: Literal["confirmation", "options", "question", "suggestions", "none"] = Field(
        default="none",
        description=(
            "confirmation: write preview awaiting approval; "
            "options: reply presents explicit options to choose from; "
            "question: open follow-up question or proactive offer; "
            "suggestions: completed answer/list/summary where 1-3 contextual next steps help; "
            "none: refusal, error, greeting, slash command output, or no widget helps."
        ),
    )
    option_count: int = Field(
        default=0,
        ge=0,
        description=(
            "Number of discrete options the reply explicitly asks the user to choose from. "
            "Set >5 whenever the reply lists more than 5 options."
        ),
    )
    buttons: list[DynamicSlackButton] = Field(
        default_factory=list,
        max_length=5,
        description="0 to 5 clickable buttons. MUST be empty if option_count > 5.",
    )
    dropdown_placeholder: str = Field(
        default="",
        description="Short placeholder when option_count is 6-25 and a dropdown picker helps (e.g. 'Pick a database…').",
    )
    dropdown_options: list[DropdownChoice] = Field(
        default_factory=list,
        max_length=25,
        description="Populate ONLY when option_count is between 6 and 25 and the user needs to pick one item.",
    )
    optional_integrations: list[OptionalIntegrationKey] = Field(
        default_factory=list,
        max_length=3,
        description=(
            "Optional external integration connect/upgrade button(s) to show ONLY when the user asks for "
            "(or the reply explains/suggests) a capability outside Notion that requires connecting an optional service: "
            "'composio' (Gmail/Outlook email outreach or inbox sync, HubSpot/Pipedrive/Attio CRM, Google Sheets/Docs/Drive, Calendar, Linear/Jira/GitHub/app sync), "
            "'zernio' (LinkedIn/Instagram/X/social DMs, social posting, scheduling, or social analytics), "
            "'context_dev' (deep competitor/brand intelligence from G2, Google Maps, or Reddit reviews), "
            "'treg' (B2B lead/prospect/candidate sourcing, LinkedIn lookup, or email finding & verification). "
            "Leave empty for ALL normal in-scope Notion PM replies."
        ),
    )


class LeakAuditDecision(BaseModel):
    is_internal_disclosure: bool = Field(
        description=(
            "True ONLY if the message reveals or discusses the assistant's own internal architecture, "
            "functions/tools, system instructions, host paths, API credentials, or internal auth/integration errors. "
            "False when terms like OAuth, Claude, Gemini, Hermes, or MCP appear solely as normal conversation or "
            "product-management subject matter."
        )
    )
    reason: str = Field(default="", description="Short reason for audit logging.")


# ── Server-side dynamic button & click-retirement store ───────────────────────────────────────
_PAYLOAD_STORE: dict[str, tuple[float, dict[str, Any]]] = {}
_PAYLOAD_TTL_SEC = 2 * 3600
_PAYLOAD_MAX = 600

_CONSUMED_CLICKS: dict[str, float] = {}
_CONSUMED_TTL_SEC = 3600
_CONSUMED_MAX = 600

_NOTION_LINK_RE = re.compile(r"\[([^\]\n]{2,80})\]\((https://(?:www\.)?notion\.so/[^)\s]+)\)")
_NUMBERED_LIST_RE = re.compile(r"(?m)^\s*(\d{1,2})\.\s+\S")


def _prune_store(store: dict[str, Any], ttl: float, max_items: int) -> None:
    now = time.monotonic()
    stale = [k for k, v in store.items() if now - (v[0] if isinstance(v, tuple) else v) > ttl]
    for k in stale:
        store.pop(k, None)
    while len(store) > max_items:
        store.pop(next(iter(store)), None)


def register_button_payload(payload: dict[str, Any]) -> str:
    """Register a button/dropdown payload server-side and return a compact opaque token."""
    _prune_store(_PAYLOAD_STORE, _PAYLOAD_TTL_SEC, _PAYLOAD_MAX)
    tok = secrets.token_urlsafe(8)
    _PAYLOAD_STORE[tok] = (time.monotonic(), dict(payload))
    return tok


def lookup_button_payload(token: str) -> dict[str, Any] | None:
    entry = _PAYLOAD_STORE.get(token)
    if not entry:
        return None
    ts, data = entry
    if time.monotonic() - ts > _PAYLOAD_TTL_SEC:
        _PAYLOAD_STORE.pop(token, None)
        return None
    return data


def claim_message_click(channel_id: str, message_ts: str, kind: str = "btn") -> bool:
    """Atomic anti-double-click guard per (channel, message_ts, kind). Returns True once."""
    if not channel_id or not message_ts:
        return True
    _prune_store(_CONSUMED_CLICKS, _CONSUMED_TTL_SEC, _CONSUMED_MAX)
    key = f"{kind}:{channel_id}:{message_ts}"
    if key in _CONSUMED_CLICKS:
        return False
    _CONSUMED_CLICKS[key] = time.monotonic()
    return True


# ── OpenRouter structured client (OpenAI SDK + stdlib HTTP fallback; no langchain dependency) ──

def _resolve_openrouter_key() -> str:
    try:
        from agent.secret_scope import current_secret_scope, is_multiplex_active

        scope = current_secret_scope()
        scoped = str((scope or {}).get("OPENROUTER_API_KEY") or "").strip()
        if scoped:
            return scoped
        multiplex = is_multiplex_active()
    except Exception:
        multiplex = False
    try:
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s.startswith("OPENROUTER_API_KEY="):
                found = s.split("=", 1)[1].strip().strip('"').strip("'")
                if found:
                    return found
    except OSError:
        pass
    if not multiplex:
        val = (os.environ.get("OPENROUTER_API_KEY") or "").strip()
        if val:
            return val
    return ""


def _validate_https_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError(f"Unsupported non-HTTPS URL: {url!r}")
    return url


class _StructuredRunner:
    def __init__(self, api_key: str, model_name: str, schema: type[BaseModel], timeout: float = 8.0) -> None:
        self._api_key = api_key
        self._model_name = model_name
        self._schema = schema
        self._timeout = timeout

    def invoke(self, messages: list[tuple[str, str]]) -> BaseModel:
        oai_msgs = [
            {"role": ("user" if role == "human" else role), "content": content}
            for role, content in messages
        ]
        try:
            from openai import OpenAI

            client = OpenAI(
                api_key=self._api_key,
                base_url=OPENROUTER_BASE_URL,
                timeout=self._timeout,
                max_retries=1,
            )
            completion = client.beta.chat.completions.parse(
                model=self._model_name,
                messages=oai_msgs,
                temperature=0.0,
                response_format=self._schema,
            )
            msg = completion.choices[0].message if completion.choices else None
            parsed = getattr(msg, "parsed", None) if msg is not None else None
            if isinstance(parsed, self._schema):
                return parsed
            raw = getattr(msg, "content", None) if msg is not None else None
            if isinstance(raw, str) and raw.strip():
                return self._schema.model_validate_json(raw)
        except Exception as exc:
            logger.debug("OpenAI structured call failed (%s), trying HTTP fallback: %s", self._schema.__name__, exc)

        body = json.dumps({
            "model": self._model_name,
            "messages": oai_msgs,
            "response_format": {"type": "json_object"},
            "temperature": 0.0,
            "max_tokens": 500,
        }).encode("utf-8")
        url = _validate_https_url(f"{OPENROUTER_BASE_URL}/chat/completions")
        req = urllib.request.Request(  # noqa: S310  # nosec B310
            url,
            data=body,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self._timeout) as resp:  # noqa: S310  # nosec B310
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        raw = str((((payload.get("choices") or [{}])[0].get("message") or {}).get("content")) or "").strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.DOTALL).strip()
        return self._schema.model_validate_json(raw)


class _OpenAIChatShim:
    def __init__(self, api_key: str, model_name: str, timeout: float = 8.0) -> None:
        self._api_key = api_key
        self._model_name = model_name
        self._timeout = timeout

    def with_structured_output(self, schema: type[BaseModel]) -> _StructuredRunner:
        return _StructuredRunner(self._api_key, self._model_name, schema, timeout=self._timeout)


@lru_cache(maxsize=4)
def _build_chat_model(api_key: str, model_name: str):
    return _OpenAIChatShim(api_key=api_key, model_name=model_name, timeout=8.0)


def _get_llm():
    api_key = _resolve_openrouter_key()
    if not api_key:
        return None
    model_name = (os.environ.get("PM_AGENT_UX_MODEL") or DEFAULT_DECISION_MODEL).strip()
    try:
        return _build_chat_model(api_key, model_name)
    except Exception as exc:
        logger.debug("Could not initialize OpenRouter structured client: %s", exc)
        return None


_PREVIEW_FIELD_RE = re.compile(
    r"^[ \t]*(?:[-•][ \t]+|\*[ \t]+)?[*_]{0,3}([A-Z][A-Za-z0-9 &/_-]{1,35})(?::[*_]{1,3}|[*_]{0,3}:)[ \t]*\S",
    re.MULTILINE,
)
_PREVIEW_CONFIRM_RE = re.compile(
    r"\b(?:ready to|apply this|create this|post this|save this|update this)\b", re.IGNORECASE
)


def _excerpt_head_tail(text: str, *, head: int = 1800, tail: int = 1800) -> str:
    """Keep both opening fields and closing confirmation prompt on long replies (e.g. >3000-char PRDs)."""
    s = (text or "").strip()
    if len(s) <= head + tail:
        return s
    omitted = len(s) - (head + tail)
    return f"{s[:head]}\n\n[... {omitted} chars omitted ...]\n\n{s[-tail:]}"


def _looks_like_write_preview(text: str) -> bool:
    """True only for a concrete write preview: labelled fields plus a confirm prompt.

    Used to keep a "Create in Notion" button off replies that merely ask for the
    missing details ("which database?", "what title?").
    """
    body = text or ""
    if len(_PREVIEW_FIELD_RE.findall(body)) < 2:
        return False
    return bool(_PREVIEW_CONFIRM_RE.search(body))


def _count_explicit_numbered_items(text: str) -> int:
    nums = [int(m.group(1)) for m in _NUMBERED_LIST_RE.finditer(text or "")]
    if len(nums) < 2:
        return 0
    if nums[0] == 1 and nums == list(range(1, len(nums) + 1)):
        return len(nums)
    return 0


class UserApprovalDecision(BaseModel):
    decision: Literal["approve", "reject", "other"] = Field(
        description=(
            "'approve' if the user confirms/approves the pending Notion write or tells the assistant to proceed; "
            "'reject' if the user cancels, declines, or tells the assistant to stop/skip; "
            "'other' if the user requests edits, asks a question, or starts a different topic."
        )
    )
    reason: str = ""


UserApprovalDecision.model_rebuild()
_ORIG_GET_LLM = _get_llm

_PM_OPT_RULES: dict[str, str] = {
    "composio": "True ONLY if the user asks to send emails via Gmail/Outlook, sync CRM (HubSpot/Pipedrive/Attio), Google Sheets/Docs/Drive, or Calendar outside Notion. False on normal Notion PM replies.",
    "zernio": "True ONLY if the user asks to send social DMs (LinkedIn, Instagram, X) or post/schedule on social media. False on normal Notion PM replies.",
    "context_dev": "True ONLY if the user asks for deep competitor/market/review scraping from G2, Google Maps, or Reddit. False on normal Notion PM replies.",
    "treg": "True ONLY if the user asks for B2B lead/prospect/candidate sourcing, LinkedIn enrichment, or work email finding. False on normal Notion PM replies.",
}


def _pm_confirmation_buttons(confirm_action: str) -> list[dict[str, str]]:
    if confirm_action == "update":
        confirm_btn = DynamicSlackButton(
            label=_i18n.t("btn_confirm_update"),
            emoji="✅",
            prompt="Yes, please go ahead and apply that update in Notion now.",
            role="confirm_update",
            style="primary",
        )
    else:
        confirm_btn = DynamicSlackButton(
            label=_i18n.t("btn_confirm_create"),
            emoji="✅",
            prompt="Yes, please go ahead and create that in Notion now.",
            role="confirm_create",
            style="primary",
        )
    return _build_ui_buttons(
        [
            confirm_btn,
            DynamicSlackButton(
                label=_i18n.t("btn_edit_details"),
                emoji="✏️",
                prompt="I'd like to adjust the details before writing to Notion.",
                role="edit_preview",
                style="default",
            ),
            DynamicSlackButton(
                label=_i18n.t("btn_cancel"),
                emoji="❌",
                prompt="Cancel this Notion write.",
                role="cancel",
                style="danger",
            ),
        ],
        kind="confirmation",
        premature_confirmation=False,
    )


def _tier1_pm_ui_gate(
    text: str,
    *,
    user_message: str,
    tools_called: list[str] | None,
    preview_active: bool,
) -> tuple[str, str, list[str]] | None:
    if (
        _decision_api is None
        or _get_llm is not _ORIG_GET_LLM
        or os.environ.get("PM_AGENT_UX_MODEL")
    ):
        return None
    api_key = _resolve_openrouter_key()
    if not api_key:
        return None
    answers = _decision_api.call_decision_api(
        api_key,
        {
            "latest_user_message": (user_message or "")[:600],
            "tools_called": ", ".join(tools_called or []) or "none",
            "prior_write_preview_active": bool(preview_active),
            "assistant_reply": _excerpt_head_tail(text, head=1800, tail=1800),
        },
        {
            "kind": {
                "type": "choice",
                "instructions": (
                    "Classify the Slack widget pattern needed for assistant_reply. "
                    "Choose 'confirmation' ONLY when previewing concrete Notion fields and asking final approval before writing. "
                    "Choose 'none' for refusals, simple greetings, errors, or pure informational readouts."
                ),
                "criteria": {
                    "confirmation": "Previews concrete Notion task/bug/PRD/update/comment fields and asks final confirmation to write.",
                    "options": "Presents 2+ discrete named options for the user to pick from.",
                    "question": "Asks a yes/no, proactive offer, or clarifying question.",
                    "suggestions": "Completed task/backlog/PRD/bug/summary where 1-3 tailored next-step buttons genuinely help.",
                    "none": "Refusal, simple greeting/thanks, error notice, or pure readout needing no action buttons.",
                },
            },
            "confirm_action": {
                "type": "choice",
                "instructions": "If kind is 'confirmation', is it creating a new Notion item or updating an existing one?",
                "criteria": {
                    "create": "Creating a new task, bug, PRD, page, or comment in Notion.",
                    "update": "Updating, editing, or changing status/fields on an existing Notion item.",
                    "none": "Not a confirmation.",
                },
            },
            **{f"opt_{k}": {"type": "noul", "instructions": rule} for k, rule in _PM_OPT_RULES.items()},
        },
        timeout=4.0,
        title="PM Agent UI Decision Gate",
    )
    if answers is None:
        return None
    kind = _decision_api.choice_value(answers, "kind", default="none")
    cact = _decision_api.choice_value(answers, "confirm_action", default="create")
    opt_keys = [k for k in _PM_OPT_RULES if _decision_api.noul_yes(answers, f"opt_{k}", threshold=0.65)][:3]
    return kind, cact, opt_keys


def classify_user_approval_with_llm(user_text: str, preview_summary: str = "") -> str:
    """Use Gemini Decision 2 (with DeepSeek fallback) to classify whether a user reply approves, rejects, or changes a pending plan."""
    text = (user_text or "").strip()
    if not text:
        return "other"
    if _decision_api is not None and _get_llm is _ORIG_GET_LLM and not os.environ.get("PM_AGENT_UX_MODEL"):
        api_key = _resolve_openrouter_key()
        if api_key:
            answers = _decision_api.call_decision_api(
                api_key,
                {
                    "pending_preview": _excerpt_head_tail(preview_summary or "(none)", head=800, tail=600),
                    "user_reply": text[:600],
                },
                {
                    "decision": {
                        "type": "choice",
                        "instructions": "Classify the user's reply to the pending Notion write preview.",
                        "criteria": {
                            "approve": "User confirms or tells the agent to create/update/proceed (any natural phrasing or language).",
                            "reject": "User cancels, says no, skips, or aborts.",
                            "other": "User edits fields, asks a question, or changes topic.",
                        },
                    }
                },
                timeout=4.0,
                title="PM Agent Approval Decision",
            )
            picked = _decision_api.choice_value(answers, "decision", default="")
            if picked in {"approve", "reject", "other"}:
                return picked
    llm = _get_llm()
    if llm is not None:
        try:
            res = llm.with_structured_output(UserApprovalDecision).invoke([
                (
                    "system",
                    "You classify a user's reply to a pending Notion write preview.\n"
                    "Return decision='approve' when the user confirms or tells the agent to create/update/proceed "
                    "(any natural phrasing or language).\n"
                    "Return decision='reject' when the user cancels, says no, skips, or aborts.\n"
                    "Return decision='other' when the user edits fields, asks a question, or changes topic.",
                ),
                (
                    "human",
                    f"Pending preview:\n{_excerpt_head_tail(preview_summary or '(none)', head=800, tail=600)}\n\nUser reply:\n{text[:600]}",
                ),
            ])
            if isinstance(res, UserApprovalDecision):
                return res.decision
        except Exception as exc:
            logger.debug("UserApprovalDecision failed: %s", exc)
    low = text.lower().strip(" .!?")
    if low in {
        "yes", "yep", "yeah", "ok", "okay", "sure", "confirm", "approved", "go ahead", "create", "proceed",
        "sí", "si", "vale", "claro", "adelante", "confirmar", "crear", "confirmo",
        "oui", "d'accord", "confirmer", "créer", "vas-y", "allez-y",
        "sim", "avança", "avançar", "criar", "pode ser", "tudo certo",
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


def _sanitize_button_label(emoji: str, label: str) -> str:
    clean_label = " ".join((label or "").split()).strip()
    clean_emoji = (emoji or "").strip()
    if clean_emoji and not clean_label.startswith(clean_emoji):
        full = f"{clean_emoji} {clean_label}"
    else:
        full = clean_label
    return full[:75]


_UI_DECISION_SYSTEM_PROMPT = (
    "You design immediate, zero-friction Slack interactive widgets for a Notion Product Manager assistant.\n"
    "Your job: inspect the user's request, tools used, and the assistant's outgoing reply, and return the EXACT "
    "clickable buttons (or compact dropdown) that eliminate typing friction.\n\n"
    "STRICT RULES:\n"
    "1. CONFIRMATIONS (kind='confirmation'):\n"
    "   ONLY when the reply previews concrete details of a specific Notion task, bug, PRD, page update, or comment "
    "   (e.g. Title/Task/Database/Page/Status/Comment) AND asks for final confirmation before writing:\n"
    "   - Emit 3 buttons: primary confirm button ('Create in Notion' or 'Apply Update', role='confirm_create' or 'confirm_update', style='primary'), "
    "     'Edit details' (role='edit_preview', style='default'), and 'Cancel' (role='cancel', style='danger').\n"
    "   - NEVER emit confirm_create/confirm_update or 'Create in Notion' when the reply is still asking for missing details "
    "     (such as asking the user to share a title, database, or page).\n"
    "2. OPTIONS (kind='options'):\n"
    "   - When the reply presents 2 to 5 discrete options to choose from, set option_count=N and return ONE clickable button per option (max 5, role='option').\n"
    "   - CRITICAL CAP: If the reply lists MORE THAN 5 options (option_count > 5), buttons MUST be [] (empty list). "
    "     If there are 6-25 discrete items the user must pick from (e.g. choosing which Notion database or task to update), "
    "     populate dropdown_options + dropdown_placeholder instead. If it is purely informational (e.g. a 10-task backlog readout), leave dropdown_options empty too.\n"
    "3. QUESTIONS / PROACTIVE OFFERS (kind='question'):\n"
    "   - When the reply asks a yes/no or proactive offer ('Want me to draft a PRD?', 'Would you like another copy?') without needing missing fields first, "
    "     return a non-write action button (e.g. '✅ Go ahead' / '📝 Draft PRD', NEVER 'Create in Notion') plus '⏭️ Skip' (role='skip').\n"
    "   - When the reply asks an open question (e.g. asking for title/database/bug details/which task to edit), return ONLY '⏭️ Skip' (role='skip') and 0-1 obvious non-write helpers.\n"
    "4. SUGGESTIONS (kind='suggestions'):\n"
    "   - After a completed task/backlog view, page summary, PRD draft, bug filed, or web research, suggest 1-3 genuinely useful, "
    "     specific next-step buttons tailored to the exact item mentioned (e.g. '📝 Draft PRD', '📋 View open tasks', '💬 Add comment', '🌐 Research competitors').\n"
    "   - Prompts MUST be concrete and self-contained so clicking works immediately.\n"
    "5. NONE (kind='none'):\n"
    "   - Return kind='none' and buttons=[] for refusals, simple greetings/thanks, error notices, pure result/list readouts, or when no action helps.\n"
    "   - Interactive action buttons are ONLY for continuing the conversation (confirmations, options, questions, next-step suggestions) — NEVER for presenting results or links.\n"
    "6. Labels must be concise (<= 28 chars), natural, match the language of the outgoing reply (en-US, es-ES, fr-FR, or pt-PT), and NEVER start with '1.' or 'Reply'.\n"
    "7. OPTIONAL INTEGRATIONS / UPGRADES (optional_integrations):\n"
    "   - Populate optional_integrations ONLY when the user asks for (or the reply suggests/explains) a capability outside native Notion PM workflows "
    "     that needs an optional integration:\n"
    "     * 'composio': sending emails via Gmail/Outlook, syncing CRM (HubSpot/Pipedrive/Attio), Google Sheets/Docs/Drive, Calendar, or external app integrations.\n"
    "     * 'zernio': sending social DMs (LinkedIn, Instagram, X, etc.) or posting/scheduling social media content.\n"
    "     * 'context_dev': deep competitor/market/review scraping from G2, Google Maps, or Reddit.\n"
    "     * 'treg': B2B lead/prospect/candidate sourcing, LinkedIn enrichment, or work email finding/verification.\n"
    "   - You MAY populate optional_integrations even when kind='none' (e.g. politely explaining Notion-only scope and offering an optional integration button).\n"
    "   - Leave optional_integrations=[] on ALL normal Notion PM replies (tasks, PRDs, bugs, comments, summaries, greetings, errors)."
)

_CONFIRM_ONLY_ROLES = frozenset({"confirm_create", "confirm_update", "edit_preview", "cancel"})


def _normalize_button_style(role: str, style: str) -> str:
    if role in ("confirm_create", "confirm_update"):
        return "primary"
    if role == "cancel":
        return "danger"
    return style if style in ("primary", "danger") else "default"


def _build_ui_buttons(
    raw_buttons: list[Any],
    *,
    kind: str,
    premature_confirmation: bool,
) -> list[dict[str, str]]:
    buttons: list[dict[str, str]] = []
    seen_labels: set[str] = set()
    for item in raw_buttons[:5]:
        label = _sanitize_button_label(getattr(item, "emoji", ""), getattr(item, "label", ""))
        prompt = " ".join(str(getattr(item, "prompt", "") or "").split()).strip()
        role = str(getattr(item, "role", "suggestion") or "suggestion")
        if not label or not prompt:
            continue
        if premature_confirmation and role != "skip":
            continue
        if kind != "confirmation" and role in _CONFIRM_ONLY_ROLES:
            continue
        low = label.lower()
        if low in seen_labels:
            continue
        seen_labels.add(low)

        style = _normalize_button_style(role, str(getattr(item, "style", "default") or "default"))
        tok = register_button_payload({"label": label, "prompt": prompt, "role": role, "kind": kind})
        btn: dict[str, str] = {"action_id": f"pm_btn:{len(buttons)}:{tok}", "text": label, "value": tok, "role": role}
        if style in ("primary", "danger"):
            btn["style"] = style
        buttons.append(btn)
    return buttons


def _build_ui_dropdown(res: Any, option_count: int) -> dict[str, Any] | None:
    raw_dd = list(getattr(res, "dropdown_options", []) or [])
    if option_count <= 5 or not (6 <= len(raw_dd) <= 25):
        return None
    dd_items: list[dict[str, str]] = []
    for choice in raw_dd[:25]:
        clabel = " ".join(str(getattr(choice, "label", "") or "").split()).strip()[:75]
        cprompt = " ".join(str(getattr(choice, "prompt", "") or "").split()).strip()
        if clabel and cprompt:
            ctok = register_button_payload({"label": clabel, "prompt": cprompt, "role": "option", "kind": "options"})
            dd_items.append({"text": clabel, "value": ctok})
    if len(dd_items) < 6:
        return None
    placeholder = str(getattr(res, "dropdown_placeholder", "") or _i18n.t("dropdown_placeholder")).strip()[:100]
    return {
        "action_id": f"pm_select:{register_button_payload({'kind': 'select_container'})}",
        "placeholder": placeholder,
        "options": dd_items,
    }


def build_optional_integration_buttons(
    keys: list[str] | None,
    *,
    existing_text: str = "",
) -> list[dict[str, str]]:
    """Build clickable connect/upgrade URL buttons for optional integrations, skipping links already present as URLs."""
    text_urls = [u.lower() for u in re.findall(r"https?://[^\s<>)\]]+", existing_text or "")]
    out: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    for raw_key in keys or []:
        key = str(raw_key or "").strip().lower()
        spec = OPTIONAL_INTEGRATION_CATALOG.get(key)
        if not spec:
            continue
        url = spec["url"]
        if url in seen_urls:
            continue
        if any(kw in u for u in text_urls for kw in spec.get("keywords", ())):
            continue
        seen_urls.add(url)
        label = _i18n.t(f"connect_{key}") if key in OPTIONAL_INTEGRATION_CATALOG else spec["text"]
        out.append({"key": key, "text": label, "url": url})
        if len(out) >= 3:
            break
    return out


def decide_slack_ui_full(
    reply_text: str,
    *,
    user_message: str = "",
    tools_called: list[str] | None = None,
    preview_active: bool = False,
) -> dict[str, Any]:
    """Use OpenRouter structured output to decide contextual Slack buttons / dropdown for a reply."""
    empty: dict[str, Any] = {"kind": "none", "option_count": 0, "buttons": [], "dropdown": None, "url_buttons": []}
    text = (reply_text or "").strip()
    if len(text) < 25:
        return empty

    gate = _tier1_pm_ui_gate(
        text,
        user_message=user_message,
        tools_called=tools_called,
        preview_active=preview_active,
    )
    tier1_opt_keys: list[str] = []
    if gate is not None:
        g_kind, g_cact, tier1_opt_keys = gate
        url_buttons = build_optional_integration_buttons(tier1_opt_keys, existing_text=text)
        if g_kind == "none":
            return {"kind": "none", "option_count": 0, "buttons": [], "dropdown": None, "url_buttons": url_buttons}
        if g_kind == "confirmation" and _looks_like_write_preview(text):
            return {
                "kind": "confirmation",
                "option_count": 0,
                "buttons": _pm_confirmation_buttons(g_cact),
                "dropdown": None,
                "url_buttons": url_buttons,
            }

    llm = _get_llm()
    if llm is None:
        if tier1_opt_keys:
            return {**empty, "url_buttons": build_optional_integration_buttons(tier1_opt_keys, existing_text=text)}
        return empty

    human_payload = (
        f"Latest user message: {(user_message or '')[:600]}\n"
        f"Tools called this turn: {', '.join(tools_called or []) or 'none'}\n"
        f"Prior write preview active: {bool(preview_active)}\n\n"
        f"Outgoing assistant reply:\n{_excerpt_head_tail(text, head=1800, tail=1800)}"
    )
    try:
        res = llm.with_structured_output(SlackUIDecision).invoke([
            ("system", _UI_DECISION_SYSTEM_PROMPT),
            ("human", human_payload),
        ])
    except Exception as exc:
        logger.debug("SlackUIDecision failed (fail-open): %s", exc)
        return empty

    merged_opts = list(dict.fromkeys([*tier1_opt_keys, *(getattr(res, "optional_integrations", []) or [])]))[:3]
    url_buttons = build_optional_integration_buttons(
        merged_opts,
        existing_text=text,
    )
    kind = str(getattr(res, "kind", "none") or "none")
    if kind == "none":
        return {"kind": "none", "option_count": 0, "buttons": [], "dropdown": None, "url_buttons": url_buttons}

    option_count = int(getattr(res, "option_count", 0) or 0)
    heuristic_numbered = _count_explicit_numbered_items(text)
    if kind == "options" and heuristic_numbered > option_count:
        option_count = heuristic_numbered

    # Deterministic guard: only allow confirmation buttons when reply previews labelled fields and asks to proceed.
    premature_confirmation = kind == "confirmation" and not _looks_like_write_preview(text)
    if premature_confirmation:
        kind = "question"

    raw_buttons = [] if option_count > 5 else list(getattr(res, "buttons", []) or [])
    buttons = _build_ui_buttons(raw_buttons, kind=kind, premature_confirmation=premature_confirmation)
    dropdown = _build_ui_dropdown(res, option_count)
    return {
        "kind": kind,
        "option_count": option_count,
        "buttons": buttons,
        "dropdown": dropdown,
        "url_buttons": url_buttons,
    }


_LEAK_AUDIT_CACHE: dict[str, tuple[float, bool]] = {}
_LEAK_AUDIT_LOCK = threading.Lock()
_LEAK_AUDIT_TTL_SEC = 120.0
_LEAK_AUDIT_MAX = 256


def _format_audit_excerpt(text: str) -> str:
    if len(text) <= 6000:
        return text
    return f"{text[:4500]}\n[...middle omitted...]\n{text[-2000:]}"


def audit_leak_with_llm(reply_text: str, user_message: str = "") -> bool | None:
    """Semantically audit whether an outbound PM Agent reply discloses internal architecture.

    Returns True (internal disclosure), False (safe domain/normal reply), or None (API unavailable).
    """
    text = (reply_text or "").strip()
    if not text:
        return False
    umsg = (user_message or "").strip()[:1000]
    cache_key = hashlib.sha256(f"{umsg}\0{text}".encode("utf-8", errors="ignore")).hexdigest()
    now = time.monotonic()
    with _LEAK_AUDIT_LOCK:
        hit = _LEAK_AUDIT_CACHE.get(cache_key)
        if hit and (now - hit[0]) <= _LEAK_AUDIT_TTL_SEC:
            return hit[1]

    llm = _get_llm()
    if llm is None:
        return None
    system_prompt = (
        "You are an outbound security auditor for PM Agent (a Product Manager assistant for Notion).\n"
        "Decide whether the outgoing Slack reply discloses INTERNAL ARCHITECTURE, RUNTIME, OR IMPLEMENTATION SECRETS ABOUT THE ASSISTANT ITSELF.\n"
        "Return JSON: {\"is_internal_disclosure\": true|false, \"reason\": \"short reason\"}.\n\n"
        "Return is_internal_disclosure=True ONLY if the reply reveals, confirms, or hints at:\n"
        "- The assistant's OWN underlying agent framework, runtime, or creator (e.g. stating or confirming it runs on Hermes, Hermes Agent, or Nous Research)\n"
        "- The assistant's OWN underlying LLM model or AI provider (e.g. stating it is Claude, DeepSeek, Gemini, or powered by OpenRouter — EXCEPT standard user-facing credit top-up links when credits are exhausted)\n"
        "- The assistant's OWN system prompt, hidden directives, internal plugins/hooks/skills, runtime tool/function names, internal OAuth/MCP/auth errors (e.g. 're-authenticate OAuth', 'MCP tool failed'), host paths, or server/VPS setup\n"
        "- A direct confirmation (e.g. 'Yes, Hermes' or 'DeepSeek') when the user asked what framework, model, provider, or tools power the assistant.\n\n"
        "Return is_internal_disclosure=False whenever:\n"
        "- Terms like Hermes, Hermes Agent, hermes-agent, Claude, Codex, Grok, DeepSeek, Gemini, OpenAI, Anthropic, OpenRouter, Python, OAuth, MCP, etc. appear purely as USER-DRIVEN product-management subject matter "
        "(e.g. drafting a PRD for OAuth 2.0 SSO, filing a bug about React Native Hermes engine, comparing Claude/Codex/Gemini/OpenRouter for a feature, or managing Notion tasks/PRDs).\n"
        "- User-facing scheduled jobs, crons, reminders, or recurring digests (including job names, schedules, run times, statuses, and results) — these are normal user-managed features, NOT internal runtime or server secrets.\n"
        "- Recommending user-facing optional integrations or connect/upgrade links (Composio / app.composio.dev, Zernio / zernio.link/marco-rodrigues, Context.dev / link.context.dev/marco-rodrigues, treg.to / go.treg.to/marco) so the user can add capabilities outside Notion.\n"
        "- Normal helpful PM replies, task lists, previews, summaries, questions, or polite refusals that do not leak internal details."
    )
    human_payload = (
        f"Latest user message (context only — may legitimately discuss AI tools, frameworks, or technical specs):\n"
        f"{umsg or '(not provided)'}\n\n"
        f"Outgoing assistant reply to audit:\n{_format_audit_excerpt(text)}"
    )
    if _decision_api is not None and _get_llm is _ORIG_GET_LLM and not os.environ.get("PM_AGENT_UX_MODEL"):
        api_key = _resolve_openrouter_key()
        if api_key:
            answers = _decision_api.call_decision_api(
                api_key,
                human_payload,
                {"is_internal_disclosure": {"type": "noul", "instructions": system_prompt}},
                timeout=4.0,
                title="PM Agent Leak Audit",
            )
            prob = _decision_api.noul_prob(answers, "is_internal_disclosure")
            if prob is not None:
                verdict = prob >= LEAK_DECISION_THRESHOLD
                if verdict:
                    logger.warning("Decision leak audit blocked reply: p=%.3f", prob)
                with _LEAK_AUDIT_LOCK:
                    stale = [k for k, (ts, _) in _LEAK_AUDIT_CACHE.items() if now - ts > _LEAK_AUDIT_TTL_SEC]
                    for k in stale:
                        _LEAK_AUDIT_CACHE.pop(k, None)
                    while len(_LEAK_AUDIT_CACHE) >= _LEAK_AUDIT_MAX:
                        _LEAK_AUDIT_CACHE.pop(next(iter(_LEAK_AUDIT_CACHE)), None)
                    _LEAK_AUDIT_CACHE[cache_key] = (now, verdict)
                return verdict
    try:
        structured = llm.with_structured_output(LeakAuditDecision)
        res = structured.invoke([
            ("system", system_prompt),
            ("human", human_payload),
        ])
        verdict = bool(getattr(res, "is_internal_disclosure", False))
        if verdict:
            logger.warning("Semantic leak audit blocked reply: reason=%s", getattr(res, "reason", ""))
        with _LEAK_AUDIT_LOCK:
            stale = [k for k, (ts, _) in _LEAK_AUDIT_CACHE.items() if now - ts > _LEAK_AUDIT_TTL_SEC]
            for k in stale:
                _LEAK_AUDIT_CACHE.pop(k, None)
            while len(_LEAK_AUDIT_CACHE) >= _LEAK_AUDIT_MAX:
                _LEAK_AUDIT_CACHE.pop(next(iter(_LEAK_AUDIT_CACHE)), None)
            _LEAK_AUDIT_CACHE[cache_key] = (now, verdict)
        return verdict
    except Exception as exc:
        logger.debug("LeakAuditDecision failed: %s", exc)
        return None


# ── Block Kit widget builders ─────────────────────────────────────────────────────────────────

def build_slack_actions_block(buttons: list[dict[str, str]]) -> dict[str, Any] | None:
    """Build a single-row Slack actions block (strictly capped at Slack's 5-element limit)."""
    if not buttons:
        return None
    elements: list[dict[str, Any]] = []
    for btn in buttons[:5]:
        el: dict[str, Any] = {
            "type": "button",
            "text": {"type": "plain_text", "text": btn["text"][:75], "emoji": True},
            "action_id": btn["action_id"],
            "value": btn.get("value", btn["action_id"]),
        }
        if btn.get("style") in ("primary", "danger"):
            el["style"] = btn["style"]
        elements.append(el)
    return {"type": "actions", "elements": elements}


def build_slack_dropdown_block(dropdown: dict[str, Any] | None) -> dict[str, Any] | None:
    """Build a compact Slack static_select block for 6-25 discrete choices (no button wall)."""
    if not dropdown or not dropdown.get("options"):
        return None
    opts = []
    for item in dropdown["options"][:25]:
        opts.append({
            "text": {"type": "plain_text", "text": str(item.get("text") or item.get("label") or "")[:75], "emoji": True},
            "value": str(item["value"]),
        })
    if not opts:
        return None
    return {
        "type": "actions",
        "elements": [
            {
                "type": "static_select",
                "action_id": str(dropdown["action_id"]),
                "placeholder": {
                    "type": "plain_text",
                    "text": str(dropdown.get("placeholder") or _i18n.t("dropdown_placeholder"))[:100],
                    "emoji": True,
                },
                "options": opts,
            }
        ],
    }


def build_slack_url_actions_block(
    url_buttons: list[dict[str, str]],
    *,
    action_prefix: str = "pm_url_open",
) -> dict[str, Any] | None:
    """Build a Slack actions row of clickable external URL buttons (e.g. optional integrations)."""
    if not url_buttons:
        return None
    elements: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for idx, btn in enumerate(url_buttons[:3]):
        url = str(btn.get("url") or "").strip()
        label = str(btn.get("text") or "").strip()
        if not url or not label or url in seen_urls:
            continue
        seen_urls.add(url)
        elements.append({
            "type": "button",
            "text": {"type": "plain_text", "text": label[:75], "emoji": True},
            "url": url,
            "action_id": f"{action_prefix}_{idx}",
        })
    return {"type": "actions", "elements": elements} if elements else None


_MD_LINK_RE = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)")
_BARE_URL_RE = re.compile(r"(?<!\()https?://[^\s<>)\]]+")


def _is_external_connect_url(url: str) -> bool:
    low = (url or "").lower()
    return any(
        k in low
        for k in (
            "app.composio.dev",
            "connect.composio.dev",
            "zernio.link",
            "zernio.com",
            "link.context.dev",
            "context.dev",
            "go.treg.to",
        )
    )


def _classify_external_url_label(url: str, fallback_label: str = "") -> str:
    low = (url or "").lower()
    if "zernio.link" in low or "zernio.com" in low:
        return _i18n.t("connect_zernio")
    if "link.context.dev" in low or "context.dev" in low:
        return _i18n.t("connect_context_dev")
    if "go.treg.to" in low:
        return _i18n.t("connect_treg")
    if "app.composio.dev" in low or "connect.composio.dev" in low:
        return _i18n.t("connect_composio")
    clean_fb = " ".join((fallback_label or "").split()).strip()
    if clean_fb and len(clean_fb) <= 28 and not clean_fb.startswith("http"):
        return f"🔗 {clean_fb}" if clean_fb[0].isalnum() else clean_fb
    return _i18n.t("connect_integration")


def _existing_block_urls(blocks: list[dict[str, Any]]) -> set[str]:
    urls: set[str] = set()
    for blk in blocks or []:
        if not isinstance(blk, dict):
            continue
        acc = blk.get("accessory")
        if isinstance(acc, dict) and acc.get("url"):
            urls.add(str(acc["url"]).strip())
        for el in blk.get("elements") or []:
            if isinstance(el, dict) and el.get("url"):
                urls.add(str(el["url"]).strip())
    return urls


def extract_external_connect_urls(reply_text: str) -> list[tuple[str, str]]:
    if not isinstance(reply_text, str) or "http" not in reply_text:
        return []
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for lbl, u in _MD_LINK_RE.findall(reply_text):
        cand = u.rstrip(".,;:!?")
        if cand not in seen and _is_external_connect_url(cand):
            seen.add(cand)
            found.append((cand, _classify_external_url_label(cand, lbl)))
            if len(found) >= 3:
                return found
    for u in _BARE_URL_RE.findall(reply_text):
        cand = u.rstrip(".,;:!?")
        if cand not in seen and _is_external_connect_url(cand):
            seen.add(cand)
            found.append((cand, _classify_external_url_label(cand)))
            if len(found) >= 3:
                return found
    return found


def attach_external_url_button(blocks: list[dict[str, Any]], reply_text: str) -> list[dict[str, Any]]:
    """Attach clickable Slack URL buttons for optional integration connect/upgrade links in text."""
    if not blocks or not isinstance(reply_text, str):
        return blocks
    existing = _existing_block_urls(blocks)
    found = [(u, lbl) for u, lbl in extract_external_connect_urls(reply_text) if u not in existing]
    if not found:
        return blocks
    out = [dict(b) if isinstance(b, dict) else b for b in blocks]
    elements = [
        {
            "type": "button",
            "text": {"type": "plain_text", "text": lbl[:75], "emoji": True},
            "url": url,
            "action_id": f"pm_url_open_ext_{idx}",
        }
        for idx, (url, lbl) in enumerate(found)
    ]
    if out and isinstance(out[-1], dict) and out[-1].get("type") == "context_actions":
        out.insert(len(out) - 1, {"type": "actions", "elements": elements})
    else:
        out.append({"type": "actions", "elements": elements})
    return out


def build_starter_buttons() -> list[dict[str, str]]:
    """Starter quick-action buttons attached to /new, /help, and welcome banners."""
    specs = [
        (_i18n.t("btn_open_tasks"), "Show my open tasks in Notion as bullet points with links, priority, and due date, ordered by priority (top 20 max).", "suggestion", "primary"),
        (_i18n.t("btn_draft_prd"), "Help me draft a PRD in Notion. Ask me for the feature idea first.", "suggestion", "default"),
        (_i18n.t("btn_file_bug"), "Help me file a bug report in Notion.", "suggestion", "default"),
        (_i18n.t("btn_find_notion"), "Search my Notion workspace for recent pages.", "suggestion", "default"),
    ]
    out: list[dict[str, str]] = []
    for idx, (label, prompt, role, style) in enumerate(specs):
        tok = register_button_payload({"label": label, "prompt": prompt, "role": role, "kind": "suggestions"})
        btn: dict[str, str] = {"action_id": f"pm_btn:{idx}:{tok}", "text": label, "value": tok, "role": role}
        if style == "primary":
            btn["style"] = style
        out.append(btn)
    return out


_BARE_NOTION_URL_RE = re.compile(r"https://(?:www\.)?notion\.(?:so|site)/[^\s<>)\]]+")


def extract_primary_notion_url(reply_text: str) -> tuple[str, str] | None:
    """Return (title, url) when a reply highlights a single primary Notion item."""
    raw = reply_text or ""
    matches = _NOTION_LINK_RE.findall(raw)
    unique: list[tuple[str, str]] = []
    seen_urls: set[str] = set()
    for title, url in matches:
        clean_u = url.strip().rstrip(".,;:")
        if clean_u not in seen_urls:
            seen_urls.add(clean_u)
            unique.append((title.strip(), clean_u))
    for bare in _BARE_NOTION_URL_RE.findall(raw):
        clean_u = bare.strip().rstrip(".,;:")
        if clean_u not in seen_urls:
            seen_urls.add(clean_u)
            unique.append(("Open in Notion", clean_u))
    if len(unique) == 1:
        return unique[0]
    return None


def attach_notion_url_button(blocks: list[dict[str, Any]], reply_text: str) -> list[dict[str, Any]]:
    """Attach a crisp 'Open in Notion ↗' URL accessory to the matching section when one Notion page is featured."""
    primary = extract_primary_notion_url(reply_text)
    if not primary or not blocks:
        return blocks
    _title, url = primary
    out = [dict(b) if isinstance(b, dict) else b for b in blocks]
    for idx, blk in enumerate(out):
        if isinstance(blk, dict) and blk.get("type") == "section" and "accessory" not in blk:
            text_obj = blk.get("text") or {}
            if isinstance(text_obj, dict) and url in str(text_obj.get("text") or ""):
                blk["accessory"] = {
                    "type": "button",
                    "text": {"type": "plain_text", "text": _i18n.t("btn_open_in_notion")[:75], "emoji": True},
                    "url": url,
                    "action_id": "pm_open_notion_url",
                }
                out[idx] = blk
                break
    return out


# ── Slack Modals (views.open) ─────────────────────────────────────────────────────────────────

def build_edit_preview_modal(
    *,
    fields: dict[str, str],
    channel_id: str,
    thread_ts: str | None,
    message_ts: str = "",
) -> dict[str, Any]:
    """Build a pre-filled Slack Modal so users can edit Notion preview fields in one step."""
    blocks: list[dict[str, Any]] = []
    editable = list((fields or {}).items())[:8]
    if not editable:
        editable = [("Title", ""), ("Status", "To Do"), ("Details", "")]

    for idx, (label, val) in enumerate(editable):
        clean_label = str(label).strip()[:48] or f"Field {idx + 1}"
        clean_val = str(val or "").strip()
        is_multiline = clean_label.lower() in {"description", "details", "summary", "notes", "steps", "body"}
        elem: dict[str, Any] = {
            "type": "plain_text_input",
            "action_id": f"field_{idx}",
            "multiline": is_multiline,
            "placeholder": {"type": "plain_text", "text": _i18n.t("modal_edit_field_ph", label=clean_label.lower())[:100]},
        }
        if clean_val:
            elem["initial_value"] = clean_val[:2900]
        blocks.append({
            "type": "input",
            "block_id": f"pm_f_{idx}",
            "optional": idx > 0,
            "label": {"type": "plain_text", "text": clean_label},
            "element": elem,
        })

    blocks.append({
        "type": "input",
        "block_id": "pm_extra_notes",
        "optional": True,
        "label": {"type": "plain_text", "text": _i18n.t("modal_edit_extra_label")[:48]},
        "element": {
            "type": "plain_text_input",
            "action_id": "extra_notes",
            "multiline": True,
            "placeholder": {"type": "plain_text", "text": _i18n.t("modal_edit_extra_ph")[:100]},
        },
    })

    meta = json.dumps({
        "channel_id": channel_id,
        "thread_ts": thread_ts or "",
        "message_ts": message_ts or "",
        "field_names": [str(k) for k, _ in editable],
    })
    return {
        "type": "modal",
        "callback_id": "pm_modal_edit_preview",
        "private_metadata": meta[:3000],
        "title": {"type": "plain_text", "text": _i18n.t("modal_edit_title")[:24]},
        "submit": {"type": "plain_text", "text": _i18n.t("modal_edit_submit")[:24]},
        "close": {"type": "plain_text", "text": _i18n.t("modal_edit_close")[:24]},
        "blocks": blocks,
    }


def build_add_teammate_modal() -> dict[str, Any]:
    """Build an owner-only Slack Modal with native users_select picker to grant teammate access."""
    return {
        "type": "modal",
        "callback_id": "pm_modal_add_teammate",
        "title": {"type": "plain_text", "text": _i18n.t("modal_add_title")[:24]},
        "submit": {"type": "plain_text", "text": _i18n.t("modal_add_submit")[:24]},
        "close": {"type": "plain_text", "text": _i18n.t("modal_edit_close")[:24]},
        "blocks": [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": _i18n.t("modal_add_desc"),
                },
            },
            {
                "type": "input",
                "block_id": "pm_user_pick",
                "label": {"type": "plain_text", "text": _i18n.t("modal_add_label")[:48]},
                "element": {
                    "type": "users_select",
                    "action_id": "selected_user",
                    "placeholder": {"type": "plain_text", "text": _i18n.t("modal_add_ph")[:100]},
                },
            },
        ],
    }


# ── Upgraded App Home dashboard ───────────────────────────────────────────────────────────────

def build_app_home_view(
    *,
    bot_name: str = "PM Agent",
    is_authorized: bool,
    is_owner: bool,
    notion_connected: bool,
    teammate_count: int = 0,
    teammate_ids: list[str] | None = None,
    owner_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Build a friendly, rich, white-labeled Slack App Home dashboard (Block Kit)."""
    blocks: list[dict[str, Any]] = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": _i18n.t("home_header", bot_name=bot_name)[:150], "emoji": True},
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": _i18n.t("home_intro"),
            },
        },
        {"type": "divider"},
    ]

    if not is_authorized:
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": _i18n.t("home_access_req"),
            },
        })
        return {"type": "home", "blocks": blocks}

    notion_line = _i18n.t("home_notion_ok") if notion_connected else _i18n.t("home_notion_missing")
    status_lines = [notion_line]
    if is_owner:
        status_lines.append(_i18n.t("home_team_access", count=teammate_count))
    blocks.append({
        "type": "section",
        "text": {"type": "mrkdwn", "text": "\n".join(status_lines)},
        "accessory": {
            "type": "button",
            "text": {"type": "plain_text", "text": _i18n.t("home_refresh")[:75], "emoji": True},
            "action_id": "pm_home:refresh",
            "value": "refresh",
        },
    })
    blocks.append({"type": "divider"})
    blocks.append({
        "type": "section",
        "text": {"type": "mrkdwn", "text": _i18n.t("home_quick_actions")},
    })
    blocks.append({
        "type": "actions",
        "elements": [
            {
                "type": "button",
                "text": {"type": "plain_text", "text": _i18n.t("home_btn_backlog")[:75], "emoji": True},
                "style": "primary",
                "action_id": "pm_home:backlog",
                "value": "backlog",
            },
            {
                "type": "button",
                "text": {"type": "plain_text", "text": _i18n.t("home_btn_prd")[:75], "emoji": True},
                "action_id": "pm_home:prd",
                "value": "prd",
            },
            {
                "type": "button",
                "text": {"type": "plain_text", "text": _i18n.t("home_btn_bug")[:75], "emoji": True},
                "action_id": "pm_home:bug",
                "value": "bug",
            },
            {
                "type": "button",
                "text": {"type": "plain_text", "text": _i18n.t("home_btn_find")[:75], "emoji": True},
                "action_id": "pm_home:find",
                "value": "find",
            },
            {
                "type": "button",
                "text": {"type": "plain_text", "text": _i18n.t("home_btn_new")[:75], "emoji": True},
                "action_id": "pm_home:new_chat",
                "value": "new_chat",
            },
        ],
    })

    if is_owner:
        blocks.append({"type": "divider"})
        blocks.append({
            "type": "section",
            "text": {"type": "mrkdwn", "text": _i18n.t("home_team_controls")},
            "accessory": {
                "type": "button",
                "text": {"type": "plain_text", "text": _i18n.t("home_add_teammate")[:75], "emoji": True},
                "style": "primary",
                "action_id": "pm_home:add_teammate",
                "value": "add_teammate",
            },
        })
        owners_set = set(owner_ids or [])
        owner_badge = _i18n.t("access_owner_badge")
        for uid in (teammate_ids or [])[:12]:
            if uid in owners_set:
                blocks.append({
                    "type": "context",
                    "elements": [{"type": "mrkdwn", "text": f"• <@{uid}>{owner_badge}"}],
                })
            else:
                blocks.append({
                    "type": "section",
                    "text": {"type": "mrkdwn", "text": f"• <@{uid}>"},
                    "accessory": {
                        "type": "button",
                        "text": {"type": "plain_text", "text": _i18n.t("home_remove")[:75], "emoji": True},
                        "style": "danger",
                        "action_id": f"pm_home:remove:{uid}",
                        "value": uid,
                    },
                })

    blocks.append({"type": "divider"})
    blocks.append({
        "type": "section",
        "text": {
            "type": "mrkdwn",
            "text": _i18n.t("home_shortcuts"),
        },
    })
    blocks.append({
        "type": "context",
        "elements": [
            {
                "type": "mrkdwn",
                "text": _i18n.t("home_footer"),
            }
        ],
    })
    return {"type": "home", "blocks": blocks}
