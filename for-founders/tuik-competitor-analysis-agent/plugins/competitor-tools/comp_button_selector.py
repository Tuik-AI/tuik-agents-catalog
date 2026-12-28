"""Structured-output decision routers for competitor-analysis-agent.

Two tiny routers replace long regex heuristics:
1. ``CompetitorUIDecision`` picks Telegram follow-up buttons & grammatical URL replacements.
2. ``BrandFocusIntentDecision`` detects when a user message switches their active brand.

Uses ``openai.OpenAI`` (OpenRouter endpoint) with a stdlib ``urllib.request`` fallback so it
works cleanly in Hermes Python 3.14 without LangChain dependencies.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib
import importlib.util
import json
import logging
import os
from pathlib import Path
import re
import sys
from typing import Any, Generic, Literal, TypeVar
import urllib.request

from pydantic import BaseModel, Field

_DIR = str(Path(__file__).resolve().parent)
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

from comp_http_utils import get_env_var, is_non_actionable_text  # noqa: E402

_LOG = logging.getLogger("competitor_tools.button_selector")

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
ROUTER_MODEL = "deepseek/deepseek-v4.1-flash-1214"


def _load_decision_api() -> Any:
    if __package__ and __package__ in sys.modules:
        return importlib.import_module(".decision_api", package=__package__)
    parent = Path(__file__).resolve().parent
    tag = hashlib.sha256(str(parent).encode("utf-8")).hexdigest()[:12]
    mod_name = f"competitor_tools_{tag}_decision_api"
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
_ORIG_URLOPEN = urllib.request.urlopen


def _using_mocked_llm_transport() -> bool:
    """Respect unit tests that mock `openai` or `urllib.request.urlopen` for chat completions."""
    if urllib.request.urlopen is not _ORIG_URLOPEN:
        return True
    oa = sys.modules.get("openai")
    return oa is not None and not getattr(oa, "__file__", None)

SUGGESTED_ACTIONS = Literal[
    "discover_competitors",
    "teardown_pricing_tech",
    "fetch_reviews",
    "marketing_and_posts",
    "swot_and_matrix",
    "switch_brand_focus",
]
_VALID_SUGGESTED_ACTIONS = frozenset({
    "discover_competitors",
    "teardown_pricing_tech",
    "fetch_reviews",
    "marketing_and_posts",
    "swot_and_matrix",
    "switch_brand_focus",
})

OPTIONAL_INTEGRATION_KEYS = Literal["composio", "zernio", "context_dev", "treg"]
_VALID_OPTIONAL_INTEGRATIONS = frozenset({"composio", "zernio", "context_dev", "treg"})

OPTIONAL_INTEGRATION_CATALOG: dict[str, dict[str, Any]] = {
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


class UrlButtonSpec(BaseModel):
    url: str = Field(description="Exact URL found in the assistant response.")
    label: str = Field(
        description="Short, clear button label (max 28 chars), e.g. '🌐 Visit Website' or '💳 Top Up Credits'."
    )
    inline_replacement: str = Field(
        default="the button below",
        description=(
            "Grammatical phrase that replaces the raw URL in the prose sentence so the sentence "
            "reads naturally (e.g. 'the button below' after 'using', or 'via the button below' after a verb)."
        ),
    )


class CompetitorUIDecision(BaseModel):
    url_buttons: list[UrlButtonSpec] = Field(
        default_factory=list,
        description="Up to 3 external URLs extracted from the response to turn into clean Telegram URL buttons.",
    )
    show_brand_focus_selector: bool = Field(
        default=False,
        description="True ONLY when the assistant is explicitly asking the user which of their brands to focus on.",
    )
    suggested_actions: list[SUGGESTED_ACTIONS] = Field(
        default_factory=list,
        description="Up to 3 most relevant next competitor-analysis actions to show as inline buttons.",
    )
    optional_integrations: list[OPTIONAL_INTEGRATION_KEYS] = Field(
        default_factory=list,
        description=(
            "Optional external integration connect/upgrade button(s) ONLY when the user asks for "
            "(or the reply explains/suggests) a capability outside native competitor research or missing a key: "
            "'composio' (Gmail/Outlook cold outreach or inbox sync, HubSpot/Pipedrive/Attio CRM, Google Sheets/Docs/Drive), "
            "'zernio' (LinkedIn/Instagram/X/social DMs, social posting, scheduling, or social analytics), "
            "'context_dev' (unconfigured G2/Google Maps/Reddit deep review scraping), "
            "'treg' (unconfigured B2B lead/company/contact sourcing or email verification). "
            "Leave empty for ALL normal in-scope competitor research replies."
        ),
    )


class BrandFocusIntentDecision(BaseModel):
    is_switching_or_setting_focus: bool = Field(
        default=False,
        description="True when the user is explicitly selecting or switching which of their own saved brands is the focus.",
    )
    matched_brand_name_or_slot: str = Field(
        default="",
        description="The saved brand name or slot number ('1', '2', '3') the user wants to focus on, or empty string.",
    )


_ModelT = TypeVar("_ModelT", bound=BaseModel)


def _strip_json_fences(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.DOTALL).strip()
    return text


def _validate_schema_dict(schema: type[_ModelT], data: Any) -> _ModelT | None:  # noqa: UP047
    if not isinstance(data, dict):
        return None
    cleaned = dict(data)
    if schema is CompetitorUIDecision:
        raw_actions = cleaned.get("suggested_actions")
        if isinstance(raw_actions, list):
            cleaned["suggested_actions"] = [a for a in raw_actions if isinstance(a, str) and a in _VALID_SUGGESTED_ACTIONS]
        else:
            cleaned["suggested_actions"] = []
        raw_urls = cleaned.get("url_buttons")
        if isinstance(raw_urls, list):
            cleaned["url_buttons"] = [
                item for item in raw_urls if isinstance(item, dict) and item.get("url") and item.get("label")
            ]
        else:
            cleaned["url_buttons"] = []
        raw_opt = cleaned.get("optional_integrations")
        if isinstance(raw_opt, list):
            cleaned["optional_integrations"] = [
                k for k in raw_opt if isinstance(k, str) and k in _VALID_OPTIONAL_INTEGRATIONS
            ][:3]
        else:
            cleaned["optional_integrations"] = []
    try:
        return schema.model_validate(cleaned)
    except Exception:
        return None


def _parse_schema_json(schema: type[_ModelT], raw: str) -> _ModelT | None:  # noqa: UP047
    cleaned = _strip_json_fences(raw)
    if not cleaned:
        return None
    try:
        data = json.loads(cleaned)
    except Exception:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
        except Exception:
            return None
    return _validate_schema_dict(schema, data)


def _schema_json_instruction(schema: type[BaseModel]) -> str:
    if schema is CompetitorUIDecision:
        return (
            "Respond ONLY with valid JSON matching: "
            '{"url_buttons": [{"url": "...", "label": "...", "inline_replacement": "the button below"}], '
            '"show_brand_focus_selector": false, '
            '"suggested_actions": ["discover_competitors"|"teardown_pricing_tech"|"fetch_reviews"|'
            '"marketing_and_posts"|"swot_and_matrix"|"switch_brand_focus"], '
            '"optional_integrations": ["composio"|"zernio"|"context_dev"|"treg"]}.'
        )
    if schema is BrandFocusIntentDecision:
        return (
            "Respond ONLY with valid JSON matching: "
            '{"is_switching_or_setting_focus": false, "matched_brand_name_or_slot": ""}.'
        )
    return f"Respond ONLY with valid JSON conforming to schema: {json.dumps(schema.model_json_schema())}"


class _OpenRouterStructuredClient(Generic[_ModelT]):  # noqa: UP046
    """OpenAI SDK primary + stdlib urllib fallback structured-output caller."""

    def __init__(self, schema: type[_ModelT], api_key: str, *, model: str = "", timeout: float = 10.0) -> None:
        self.schema = schema
        self.api_key = api_key
        self.model = (model or os.environ.get("COMPETITOR_ROUTER_MODEL") or ROUTER_MODEL).strip()
        self.timeout = timeout

    def _invoke_openai_sdk(self, messages: list[dict[str, str]]) -> _ModelT | None:
        try:
            from openai import OpenAI
        except Exception:
            return None

        try:
            client = OpenAI(
                api_key=self.api_key,
                base_url=OPENROUTER_BASE_URL,
                timeout=self.timeout,
                max_retries=1,
            )
        except Exception:
            return None

        # 1. Try native structured parse (OpenAI SDK beta parse)
        try:
            completion = client.beta.chat.completions.parse(
                model=self.model,
                messages=messages,  # type: ignore[arg-type]
                temperature=0.0,
                max_tokens=450,
                response_format=self.schema,
            )
            msg = completion.choices[0].message if completion.choices else None
            parsed = getattr(msg, "parsed", None) if msg is not None else None
            if isinstance(parsed, self.schema):
                return parsed
            raw = getattr(msg, "content", None) if msg is not None else None
            if isinstance(raw, str) and raw.strip():
                result = _parse_schema_json(self.schema, raw)
                if result is not None:
                    return result
        except Exception as exc:
            _LOG.debug("OpenAI SDK beta parse failed, trying json_object create: %s", exc)

        # 2. Fallback to standard chat.completions.create with json_object
        try:
            completion = client.chat.completions.create(
                model=self.model,
                messages=messages,  # type: ignore[arg-type]
                temperature=0.0,
                max_tokens=450,
                response_format={"type": "json_object"},
            )
            msg = completion.choices[0].message if completion.choices else None
            raw = getattr(msg, "content", None) if msg is not None else None
            if isinstance(raw, str) and raw.strip():
                return _parse_schema_json(self.schema, raw)
        except Exception as exc:
            _LOG.debug("OpenAI SDK json_object failed, trying urllib fallback: %s", exc)
        return None

    def _invoke_urllib(self, messages: list[dict[str, str]]) -> _ModelT | None:
        body = json.dumps({
            "model": self.model,
            "messages": messages,
            "response_format": {"type": "json_object"},
            "temperature": 0.0,
            "max_tokens": 450,
        }).encode("utf-8")
        url = f"{OPENROUTER_BASE_URL}/chat/completions"
        if not url.startswith("https://"):
            return None
        req = urllib.request.Request(  # noqa: S310  # nosec B310
            url,
            data=body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310  # nosec B310
                payload = json.loads(resp.read().decode("utf-8", errors="replace"))
            raw = str((((payload.get("choices") or [{}])[0].get("message") or {}).get("content")) or "").strip()
            return _parse_schema_json(self.schema, raw)
        except Exception as exc:
            _LOG.debug("OpenRouter urllib structured fallback failed: %s", exc)
            return None

    def invoke(self, prompt: str) -> _ModelT | None:
        messages = [
            {"role": "system", "content": _schema_json_instruction(self.schema)},
            {"role": "user", "content": prompt},
        ]
        res = self._invoke_openai_sdk(messages)
        if res is not None:
            return res
        return self._invoke_urllib(messages)


def _get_structured_llm(schema: type[_ModelT]) -> _OpenRouterStructuredClient[_ModelT] | None:  # noqa: UP047
    api_key = get_env_var("OPENROUTER_API_KEY")
    if not api_key:
        return None
    return _OpenRouterStructuredClient(schema, api_key)


def _dedupe_actions(actions: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for act in actions:
        if act and act not in seen:
            seen.add(act)
            out.append(act)
        if len(out) >= 2:
            break
    return out


def build_optional_integration_buttons(
    keys: list[str] | None,
    *,
    existing_text: str = "",
    existing_urls: set[str] | None = None,
) -> list[dict[str, str]]:
    """Build clickable connect/upgrade URL buttons for optional integrations, skipping URLs already present."""
    text_urls = [u.lower() for u in re.findall(r"https?://[^\s<>)\]]+", existing_text or "")]
    seen_urls = set(existing_urls or set())
    lower_seen = {u.lower() for u in seen_urls}
    out: list[dict[str, str]] = []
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
        out.append({"text": str(spec["text"]), "url": url})
        if len(out) >= 3:
            break
    return out


def _is_connect_or_billing_url(url: str) -> bool:
    low = (url or "").lower()
    return any(
        k in low
        for k in (
            "treg.to",
            "context.dev",
            "openrouter.ai",
            "composio",
            "zernio.link",
            "zernio.com",
            "/oauth",
            "oauth2",
            "authorize",
        )
    )


def _fallback_url_specs(extracted_urls: list[str]) -> list[UrlButtonSpec]:
    """Only turn billing/OAuth/integration-connect links into URL buttons — keep result/company/social links clickable inline."""
    specs: list[UrlButtonSpec] = []
    for url in extracted_urls:
        if not _is_connect_or_billing_url(url):
            continue
        low_url = url.lower()
        if "zernio.link" in low_url or "zernio.com" in low_url:
            label = "🚀 Connect Zernio"
        elif "link.context.dev" in low_url:
            label = "🔍 Connect Context.dev"
        elif "go.treg.to" in low_url:
            label = "⚡ Connect treg.to"
        elif "app.composio.dev" in low_url and "billing" not in low_url:
            label = "🔗 Connect Composio"
        elif any(k in low_url for k in ("treg.to", "context.dev", "openrouter.ai", "billing")):
            label = "💳 Top Up Credits"
        else:
            label = "🔗 Connect Account"
        specs.append(UrlButtonSpec(url=url, label=label, inline_replacement="the button below"))
        if len(specs) >= 3:
            break
    return specs


def _looks_non_actionable(text: str) -> bool:
    return is_non_actionable_text(text)


def heuristic_ui_decision(
    response_text: str,
    extracted_urls: list[str],
    has_active_brand: bool,
    has_competitors: bool,
) -> CompetitorUIDecision:
    """Deterministic (no-LLM) routing used for static messages and as the LLM fallback."""
    text = (response_text or "").strip()
    if not text or _looks_non_actionable(text):
        return CompetitorUIDecision()
    ask_focus = "which of your brands" in text.lower() or "select a focus brand" in text.lower()
    actions: list[str] = []
    if has_active_brand and not ask_focus:
        actions = ["discover_competitors"] if not has_competitors else ["teardown_pricing_tech", "fetch_reviews"]

    return CompetitorUIDecision(
        url_buttons=_fallback_url_specs(extracted_urls),
        show_brand_focus_selector=ask_focus,
        suggested_actions=actions,  # type: ignore[arg-type]
    )


_COMP_ACTION_RULES: dict[str, str] = {
    "discover_competitors": "True if discovering or mapping new competitors is a strong logical next step after this reply (False for greetings, errors, refusals, or delete confirmations).",
    "teardown_pricing_tech": "True if tearing down competitor pricing, positioning, or tech stack is a logical next step after this reply.",
    "fetch_reviews": "True if pulling G2, Google Maps, Trustpilot, or Reddit customer reviews is a logical next step after this reply.",
    "marketing_and_posts": "True if analyzing competitor social posts, ad angles, or marketing campaigns is a logical next step after this reply.",
    "swot_and_matrix": "True if generating a SWOT analysis or visual positioning matrix chart is a logical next step after this reply.",
    "switch_brand_focus": "True ONLY if switching the active user brand is relevant as a next step.",
}

_COMP_OPT_RULES: dict[str, str] = {
    "composio": "True ONLY if the user asks to send cold emails via Gmail/Outlook, sync a CRM (HubSpot/Pipedrive/Attio), or connect Google Sheets/Docs/Drive. False on normal competitor research.",
    "zernio": "True ONLY if the user asks to send social DMs (LinkedIn, Instagram, X) or publish/schedule social media content. False on normal competitor research.",
    "context_dev": "True ONLY if the user needs deep G2/Google Maps/Reddit review scraping and Context.dev is not yet configured. False on normal working research.",
    "treg": "True ONLY if the user asks for B2B lead/prospect sourcing, verified work email finding, or treg.to is not yet configured. False on normal working research.",
}

_COMP_REPL_CRITERIA: dict[str, str] = {
    "use_below": "URL starts a sentence or follows ':', '.', or '—' -> replace with 'Use the button below'.",
    "the_below": "URL is preceded by 'using', 'via', 'tap', 'click', or 'open' -> replace with 'the button below'.",
    "via_below": "URL follows a noun phrase without a preposition -> replace with 'via the button below'.",
}
_COMP_REPL_TEXT: dict[str, str] = {
    "use_below": "Use the button below",
    "the_below": "the button below",
    "via_below": "via the button below",
}


def _decide_ui_with_decision_api(
    text: str,
    action_urls: list[str],
    *,
    has_active_brand: bool,
    has_competitors: bool,
    user_message: str = "",
) -> CompetitorUIDecision | None:
    if _decision_api is None or _using_mocked_llm_transport() or os.environ.get("COMPETITOR_ROUTER_MODEL"):
        return None
    api_key = get_env_var("OPENROUTER_API_KEY")
    if not api_key:
        return None
    state = {
        "has_active_brand": has_active_brand,
        "has_competitors": has_competitors,
        "latest_user_message": (user_message or "")[:500],
        "action_urls": action_urls[:3],
        "assistant_reply": text[:2500],
    }
    questions: dict[str, dict[str, Any]] = {
        "show_brand_focus_selector": {
            "type": "noul",
            "instructions": "True ONLY if assistant_reply explicitly asks the user which of their own brands they want to focus on.",
        },
        **{f"act_{k}": {"type": "noul", "instructions": rule} for k, rule in _COMP_ACTION_RULES.items()},
        **{f"opt_{k}": {"type": "noul", "instructions": rule} for k, rule in _COMP_OPT_RULES.items()},
    }
    for i, u in enumerate(action_urls[:3]):
        questions[f"url_{i}_repl"] = {
            "type": "choice",
            "instructions": f"Pick the grammatical inline replacement phrase for URL {u[:140]} inside assistant_reply.",
            "criteria": _COMP_REPL_CRITERIA,
        }

    answers = _decision_api.call_decision_api(
        api_key,
        state,
        questions,
        timeout=4.0,
        title="Competitor Agent UI Decision",
    )
    if answers is None:
        return None

    show_focus = _decision_api.noul_yes(answers, "show_brand_focus_selector", threshold=0.65)
    scored: list[tuple[float, str]] = []
    if not show_focus:
        for k in _COMP_ACTION_RULES:
            prob = _decision_api.noul_prob(answers, f"act_{k}")
            if prob is not None and prob >= 0.62:
                scored.append((prob, k))
    scored.sort(reverse=True)
    actions = _dedupe_actions([k for _, k in scored])
    opt_keys = [
        k for k in _COMP_OPT_RULES if _decision_api.noul_yes(answers, f"opt_{k}", threshold=0.65)
    ][:3]
    url_specs = _fallback_url_specs(action_urls[:3])
    for i, spec in enumerate(url_specs):
        rk = _decision_api.choice_value(answers, f"url_{i}_repl", default="the_below")
        spec.inline_replacement = _COMP_REPL_TEXT.get(rk, "the button below")

    return CompetitorUIDecision(
        url_buttons=url_specs,
        show_brand_focus_selector=show_focus,
        suggested_actions=actions,  # type: ignore[arg-type]
        optional_integrations=opt_keys,  # type: ignore[arg-type]
    )


def decide_telegram_ui(
    response_text: str,
    extracted_urls: list[str],
    has_active_brand: bool,
    has_competitors: bool,
    use_llm: bool = True,
    user_message: str = "",
) -> CompetitorUIDecision:
    """Pick Telegram buttons & URL replacements for one outbound message (Decision Model -> LLM -> heuristic fallback)."""
    text = (response_text or "").strip()
    if not text or _looks_non_actionable(text):
        return CompetitorUIDecision()

    action_urls = [u for u in (extracted_urls or []) if _is_connect_or_billing_url(u)]
    if use_llm:
        dec = _decide_ui_with_decision_api(
            text,
            action_urls,
            has_active_brand=has_active_brand,
            has_competitors=has_competitors,
            user_message=user_message,
        )
        if dec is not None:
            return dec

    chain = _get_structured_llm(CompetitorUIDecision) if use_llm else None
    if chain is not None:
        with contextlib.suppress(Exception):
            prompt = (
                "You are the Telegram UI router for a non-technical Competitor Analysis Assistant.\n"
                f"Active brand set: {has_active_brand} | Competitors tracked: {has_competitors}\n"
                f"Latest user message: {(user_message or '')[:500]}\n"
                f"Action/billing URLs in message: {action_urls}\n\n"
                "Rules:\n"
                "1. Buttons are ONLY for continuing the conversation (brand selection, next-step choices, or billing/OAuth/optional-integration links) — "
                "NEVER turn result URLs (competitor websites, LinkedIn/X posts, reviews, articles) into buttons; keep result links clickable inline.\n"
                "2. Only create UrlButtonSpec entries for URLs present in `Action/billing URLs in message` (otherwise return url_buttons=[]).\n"
                "3. Set `show_brand_focus_selector=True` ONLY if the message asks the user which of their own brands "
                "they want to focus on.\n"
                "4. Pick at most 2 UNIQUE `suggested_actions` that logically follow this reply (never repeat the same action twice; "
                "return an empty list [] for greetings, errors, security/out-of-scope refusals, or delete-confirmation prompts).\n"
                "5. `optional_integrations`: populate ONLY when the user asks for (or the reply explains/suggests) a capability "
                "outside native competitor research OR when a required integration key is missing:\n"
                "   - 'composio': sending cold emails via Gmail/Outlook, CRM sync (HubSpot/Pipedrive/Attio), Google Sheets/Docs/Drive.\n"
                "   - 'zernio': sending social DMs (LinkedIn, Instagram, X, etc.) or posting/scheduling social media content.\n"
                "   - 'context_dev': deep G2/Google Maps/Reddit review scraping when Context.dev is not yet connected.\n"
                "   - 'treg': B2B lead/prospect sourcing, contact finding/email verification, or when treg.to is not yet connected.\n"
                "   Leave `optional_integrations=[]` on ALL normal in-scope competitor teardowns, reviews, SWOTs, brand lists, greetings, or errors.\n\n"
                f"Assistant reply:\n{text[:2500]}"
            )
            res = chain.invoke(prompt)
            if isinstance(res, CompetitorUIDecision):
                res.url_buttons = [u for u in (res.url_buttons or []) if _is_connect_or_billing_url(u.url)]
                res.suggested_actions = _dedupe_actions(list(res.suggested_actions))  # type: ignore[assignment]
                res.optional_integrations = [
                    k for k in (res.optional_integrations or []) if k in _VALID_OPTIONAL_INTEGRATIONS
                ][:3]
                return res

    return heuristic_ui_decision(text, extracted_urls, has_active_brand, has_competitors)



def detect_brand_focus_switch(user_message: str, saved_brands: list[dict]) -> BrandFocusIntentDecision:
    """Detect whether the user is asking to switch active brand focus among their saved brands."""
    msg = (user_message or "").strip()
    if not msg or not saved_brands:
        return BrandFocusIntentDecision()

    if _decision_api is not None and not _using_mocked_llm_transport() and not os.environ.get("COMPETITOR_ROUTER_MODEL"):
        api_key = get_env_var("OPENROUTER_API_KEY")
        if api_key:
            criteria: dict[str, str] = {
                "none": "User is NOT switching or choosing which of their saved brands to focus on.",
            }
            slot_to_name: dict[str, str] = {}
            for idx, b in enumerate(saved_brands[:6], start=1):
                key = f"slot_{b.get('slot', idx)}"
                bname = str(b.get("name") or f"Brand {idx}")
                criteria[key] = f"User is explicitly switching focus to Slot {b.get('slot', idx)}: {bname} ({b.get('domain', '')})."
                slot_to_name[key] = bname
            answers = _decision_api.call_decision_api(
                api_key,
                {"user_message": msg[:500], "saved_brands": [
                    {"slot": b.get("slot"), "name": b.get("name"), "domain": b.get("domain", "")}
                    for b in saved_brands[:6]
                ]},
                {
                    "brand_focus": {
                        "type": "choice",
                        "instructions": "Decide whether the user message explicitly switches or sets which saved brand is the active focus.",
                        "criteria": criteria,
                    }
                },
                timeout=4.0,
                title="Competitor Brand Focus Router",
            )
            if answers is not None:
                picked = _decision_api.choice_value(answers, "brand_focus", min_confidence=0.60, default="none")
                if picked in slot_to_name:
                    return BrandFocusIntentDecision(
                        is_switching_or_setting_focus=True,
                        matched_brand_name_or_slot=slot_to_name[picked],
                    )
                return BrandFocusIntentDecision(is_switching_or_setting_focus=False, matched_brand_name_or_slot="")

    chain = _get_structured_llm(BrandFocusIntentDecision)
    brand_list = ", ".join(f"Slot {b.get('slot')}: {b.get('name')} ({b.get('domain', '')})" for b in saved_brands)
    if chain is not None:
        with contextlib.suppress(Exception):
            prompt = (
                "Decide whether the user message is explicitly choosing or switching which of their saved brands "
                "is the active focus of the conversation.\n"
                f"Saved user brands: {brand_list}\n"
                f"User message: {msg[:500]}"
            )
            res = chain.invoke(prompt)
            if isinstance(res, BrandFocusIntentDecision):
                return res

    low = msg.lower()
    if any(k in low for k in ("focus on", "switch to", "use brand", "for my brand", "analyze for")):
        # Match longer brand names first with word boundaries so "Relevance AI" wins over "AI".
        ordered = sorted(saved_brands, key=lambda b: len(str(b.get("name") or "")), reverse=True)
        for brand in ordered:
            name = str(brand.get("name") or "").strip().lower()
            if name and re.search(rf"\b{re.escape(name)}\b", low):
                return BrandFocusIntentDecision(
                    is_switching_or_setting_focus=True,
                    matched_brand_name_or_slot=str(brand.get("name")),
                )
    return BrandFocusIntentDecision()
