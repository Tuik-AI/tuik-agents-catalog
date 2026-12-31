"""Specialized OpenRouter System-1 & Data tools (Decisions, Extractions, Rerank, Embeddings, Model Switcher/Validator)."""

from __future__ import annotations

import json
import logging
import math
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from .catalog import (
    CAPABILITY_SPECS,
    DEFAULTS,
    PROVIDER_ID,
    build_headers,
    describe_model_capabilities,
    get_configured_model,
    has_credentials,
    is_v1_decision_model,
    list_models_for_capability,
    resolve_credentials,
    save_plugin_config_key,
    validate_model_for_capability,
)

logger = logging.getLogger(__name__)


def _alpha_base_url(base_url: str) -> str:
    """Derive the alpha API root only from the canonical configured v1 layout."""
    try:
        parsed = urlsplit(base_url)
        # Accessing port also validates malformed values such as ':not-a-port'.
        _ = parsed.port
    except ValueError as exc:
        raise ValueError("Invalid OpenRouter API base URL.") from exc

    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or parsed.path.rstrip("/") != "/api/v1"
    ):
        raise ValueError(
            "OpenRouter alpha APIs require OPENROUTER_BASE_URL to be an HTTP(S) "
            "URL ending in /api/v1, without credentials, query parameters, or fragments."
        )
    return urlunsplit((parsed.scheme, parsed.netloc, "/api/alpha", "", ""))


def _prepare_validated_call(
    capability: str,
    explicit_model: str | None,
) -> tuple[str, str, str, dict[str, Any] | None, str | None]:
    """Resolve credentials and validate model adequacy. Returns (api_key, base_url, model_id, entry, error_json)."""
    api_key, base_url = resolve_credentials()
    if not api_key:
        return "", "", "", None, json.dumps({"success": False, "error": "OPENROUTER_API_KEY is not set."})

    model_id = get_configured_model(capability, explicit=explicit_model)
    valid, err_msg, entry = validate_model_for_capability(model_id, capability)
    if not valid:
        err_json = json.dumps(
            {"success": False, "error": err_msg, "error_type": "inadequate_model", "model": model_id},
            indent=2,
        )
        return "", "", model_id, entry, err_json
    return api_key, base_url, model_id, entry, None


def _post_openrouter_json(
    url: str,
    *,
    api_key: str,
    payload: dict[str, Any],
    model_id: str,
    api_label: str,
) -> tuple[dict[str, Any] | None, str | None]:
    import httpx

    try:
        resp = httpx.post(url, headers=build_headers(api_key), json=payload, timeout=30.0)
        if resp.status_code >= 400:
            return None, json.dumps(
                {
                    "success": False,
                    "error": f"OpenRouter {api_label} API error (HTTP {resp.status_code}): {resp.text[:400]}",
                    "model": model_id,
                },
                indent=2,
            )
        return resp.json(), None
    except Exception as exc:
        return None, json.dumps({"success": False, "error": f"{api_label} request failed: {exc}", "model": model_id})


# ---------------------------------------------------------------------------
# 1. openrouter_decide (~google/gemini-decision-latest via POST /api/v1/decisions,
#    with legacy alpha fallback via POST /api/alpha/decisions)
# ---------------------------------------------------------------------------
DECIDE_SCHEMA = {
    "name": "openrouter_decide",
    "description": (
        "Run fast System-1 probabilistic decision routing, classification, scoring, or triage using "
        f"OpenRouter's Decisions API (default model: '{DEFAULTS['decision']}'). Returns calibrated "
        "probabilities and confidence scores across your candidate choices or numeric criteria in a "
        "single forward pass. Routes `~`-prefixed decision models to POST /api/v1/decisions and legacy "
        "alpha models to POST /api/alpha/decisions."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "state": {
                "type": "string",
                "description": "The input context, user query, or document state to evaluate.",
            },
            "options": {
                "type": "object",
                "description": (
                    "Map of option_name -> description/criteria for a single choice question "
                    "(e.g. {'web_search': 'Needs live internet facts', 'code': 'Programming task'}). "
                    "Use either 'options' (simple) or 'questions' (multi-question)."
                ),
            },
            "instructions": {
                "type": "string",
                "description": "Optional instructions for the choice question when using 'options'.",
            },
            "questions": {
                "type": "object",
                "description": (
                    "Advanced multi-question schema mapping question_name -> "
                    "{type: 'choice'|'score'|'boolean', instructions: '...', criteria: {...}}."
                ),
            },
            "model": {
                "type": "string",
                "description": f"Optional model override (default: '{DEFAULTS['decision']}'). Validated for adequacy.",
            },
        },
        "required": ["state"],
    },
}


def _resolve_decision_url(base_url: str, model_id: str, entry: dict[str, Any] | None) -> tuple[str | None, str | None]:
    entry_endpoints = set((entry or {}).get("endpoints") or [])
    if is_v1_decision_model(model_id) or "/api/v1/decisions" in entry_endpoints:
        return f"{base_url}/decisions", None
    try:
        return f"{_alpha_base_url(base_url)}/decisions", None
    except ValueError as exc:
        return None, json.dumps({"success": False, "error": str(exc), "error_type": "unsupported_base_url"})


def _build_decision_questions(args: dict[str, Any]) -> dict[str, Any] | None:
    questions = args.get("questions")
    if isinstance(questions, dict) and questions:
        return questions
    options = args.get("options")
    if not isinstance(options, dict) or not options:
        return None
    return {
        "decision": {
            "type": "choice",
            "instructions": args.get("instructions") or "Select the best option for the given state.",
            "criteria": {str(k): str(v) for k, v in options.items()},
        }
    }


def handle_decide(args: dict[str, Any], **kwargs: Any) -> str:
    del kwargs
    state = (args.get("state") or "").strip()
    if not state:
        return json.dumps({"success": False, "error": "'state' is required for openrouter_decide."})

    api_key, base_url, model_id, entry, err = _prepare_validated_call("decision", args.get("model"))
    if err:
        return err

    decision_url, url_err = _resolve_decision_url(base_url, model_id, entry)
    if url_err or not decision_url:
        return url_err or json.dumps({"success": False, "error": "Invalid decision endpoint."})

    questions = _build_decision_questions(args)
    if questions is None:
        return json.dumps({
            "success": False,
            "error": "Provide either 'options' (dict of choice -> description) or 'questions' (full Decisions schema).",
        })

    data, req_err = _post_openrouter_json(
        decision_url,
        api_key=api_key,
        payload={"model": model_id, "state": state, "questions": questions},
        model_id=model_id,
        api_label="Decisions",
    )
    if req_err or data is None:
        return req_err or json.dumps({"success": False, "error": "Decisions request failed."})
    return json.dumps(
        {"success": True, "model": data.get("model") or model_id, "answers": data.get("answers"), "usage": data.get("usage")},
        indent=2,
    )


# ---------------------------------------------------------------------------
# 2. openrouter_extract_fields (cloudflare/clairic via POST /api/alpha/extractions)
# ---------------------------------------------------------------------------
EXTRACT_FIELDS_SCHEMA = {
    "name": "openrouter_extract_fields",
    "description": (
        "Extract typed structured fields (text, number, boolean, category, list) with character spans "
        "and calibrated confidence scores from raw text or documents using OpenRouter's System-1 "
        f"Extractions API (default model: '{DEFAULTS['extraction']}')."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "state": {
                "type": "string",
                "description": "The source text or document content to extract fields from.",
            },
            "fields": {
                "type": "object",
                "description": (
                    "Map of field_name -> field spec, e.g. "
                    "{'invoice_number': {'type': 'text'}, 'total': {'type': 'number', 'decimals': 2, 'unit': 'USD'}, "
                    "'contacts': {'type': 'list', 'items': 'text'}}."
                ),
            },
            "model": {
                "type": "string",
                "description": f"Optional model override (default: '{DEFAULTS['extraction']}'). Validated for adequacy.",
            },
        },
        "required": ["state", "fields"],
    },
}


def handle_extract_fields(args: dict[str, Any], **kwargs: Any) -> str:
    del kwargs
    state = (args.get("state") or "").strip()
    fields = args.get("fields")
    if not state or not isinstance(fields, dict) or not fields:
        return json.dumps({"success": False, "error": "Both 'state' and non-empty 'fields' dict are required."})

    api_key, base_url, model_id, _, err = _prepare_validated_call("extraction", args.get("model"))
    if err:
        return err
    try:
        alpha_base_url = _alpha_base_url(base_url)
    except ValueError as exc:
        return json.dumps({"success": False, "error": str(exc), "error_type": "unsupported_base_url"})

    data, req_err = _post_openrouter_json(
        f"{alpha_base_url}/extractions",
        api_key=api_key,
        payload={"model": model_id, "state": state, "fields": fields},
        model_id=model_id,
        api_label="Extractions",
    )
    if req_err or data is None:
        return req_err or json.dumps({"success": False, "error": "Extractions request failed."})
    return json.dumps(
        {"success": True, "model": data.get("model") or model_id, "answers": data.get("answers"), "usage": data.get("usage")},
        indent=2,
    )


# ---------------------------------------------------------------------------
# 3. openrouter_rerank (cohere/rerank-v3.5 via POST /api/v1/rerank)
# ---------------------------------------------------------------------------
RERANK_SCHEMA = {
    "name": "openrouter_rerank",
    "description": (
        "Rerank a list of candidate documents, search results, or passages by semantic relevance "
        f"to a query using OpenRouter's Rerank API (default model: '{DEFAULTS['rerank']}')."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "The search query or question to rank documents against.",
            },
            "documents": {
                "type": "array",
                "items": {"type": "string"},
                "description": "List of document strings to rank.",
            },
            "top_n": {
                "type": "integer",
                "description": "Optional number of top-ranked documents to return.",
            },
            "model": {
                "type": "string",
                "description": f"Optional model override (default: '{DEFAULTS['rerank']}'). Validated for adequacy.",
            },
        },
        "required": ["query", "documents"],
    },
}


def handle_rerank(args: dict[str, Any], **kwargs: Any) -> str:
    del kwargs
    query = (args.get("query") or "").strip()
    documents = args.get("documents")
    if not query or not isinstance(documents, list) or not documents:
        return json.dumps({"success": False, "error": "'query' and non-empty 'documents' list are required."})

    api_key, base_url, model_id, _, err = _prepare_validated_call("rerank", args.get("model"))
    if err:
        return err

    payload: dict[str, Any] = {"model": model_id, "query": query, "documents": [str(d) for d in documents]}
    if args.get("top_n"):
        payload["top_n"] = int(args["top_n"])

    data, req_err = _post_openrouter_json(
        f"{base_url}/rerank",
        api_key=api_key,
        payload=payload,
        model_id=model_id,
        api_label="Rerank",
    )
    if req_err or data is None:
        return req_err or json.dumps({"success": False, "error": "Rerank request failed."})
    return json.dumps(
        {"success": True, "model": data.get("model") or model_id, "results": data.get("results"), "usage": data.get("usage")},
        indent=2,
    )


# ---------------------------------------------------------------------------
# 4. openrouter_embed (google/gemini-embedding-2 via POST /api/v1/embeddings)
# ---------------------------------------------------------------------------
EMBED_SCHEMA = {
    "name": "openrouter_embed",
    "description": (
        "Generate dense vector embeddings for text strings using OpenRouter's Embeddings API "
        f"(default model: '{DEFAULTS['embeddings']}'). Returns embedding dimensions, vector preview, "
        "and cosine similarity matrix when multiple texts are supplied."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "input": {
                "type": "array",
                "items": {"type": "string"},
                "description": "List of text strings to embed.",
            },
            "include_vectors": {
                "type": "boolean",
                "description": "Whether to return the full float vectors (default false: returns dim + similarity matrix + preview).",
                "default": False,
            },
            "model": {
                "type": "string",
                "description": f"Optional model override (default: '{DEFAULTS['embeddings']}'). Validated for adequacy.",
            },
        },
        "required": ["input"],
    },
}


def _cosine_sim(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return round(dot / (na * nb), 6) if na and nb else 0.0


def _format_embed_response(body: dict[str, Any], model_id: str, *, include_vectors: bool) -> dict[str, Any]:
    vectors = [item.get("embedding") or [] for item in (body.get("data") or [])]
    dim = len(vectors[0]) if vectors else 0
    out: dict[str, Any] = {
        "success": True,
        "model": body.get("model") or model_id,
        "count": len(vectors),
        "dimensions": dim,
        "usage": body.get("usage"),
    }
    if len(vectors) > 1 and dim > 0:
        out["similarity_matrix"] = [[_cosine_sim(v1, v2) for v2 in vectors] for v1 in vectors]
    out["embeddings" if include_vectors else "vector_preview"] = vectors if include_vectors else [v[:5] for v in vectors]
    return out


def handle_embed(args: dict[str, Any], **kwargs: Any) -> str:
    del kwargs
    inputs = args.get("input")
    if isinstance(inputs, str):
        inputs = [inputs]
    if not isinstance(inputs, list) or not inputs:
        return json.dumps({"success": False, "error": "'input' (list of strings) is required."})

    api_key, base_url, model_id, _, err = _prepare_validated_call("embeddings", args.get("model"))
    if err:
        return err

    body, req_err = _post_openrouter_json(
        f"{base_url}/embeddings",
        api_key=api_key,
        payload={"model": model_id, "input": [str(x) for x in inputs]},
        model_id=model_id,
        api_label="Embeddings",
    )
    if req_err or body is None:
        return req_err or json.dumps({"success": False, "error": "Embeddings request failed."})
    return json.dumps(_format_embed_response(body, model_id, include_vectors=bool(args.get("include_vectors"))), indent=2)


# ---------------------------------------------------------------------------
# 5. openrouter_everything_config (Inspect, Validate, Switch Models, Activate All)
# ---------------------------------------------------------------------------
CONFIG_TOOL_SCHEMA = {
    "name": "openrouter_everything_config",
    "description": (
        "Inspect, validate, switch models per action, or activate OpenRouter Everything across all Hermes "
        "capabilities (text, web_search, web_fetch, image_gen, video_gen, tts, stt, decision, extraction, "
        "rerank, embeddings). Automatically validates model adequacy and rejects mismatched models (e.g. "
        "trying to use an image model for video generation) with clear explanations and recommendations."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["status", "set_model", "validate", "list_models", "activate_all", "reset_defaults"],
                "description": (
                    "Action to perform: 'status' (show current models & active backends), "
                    "'set_model' (switch model for a capability after adequacy validation), "
                    "'validate' (check if a model is adequate for a capability), "
                    "'list_models' (list compatible OpenRouter models for a capability), "
                    "'activate_all' (set openrouter-everything as the active provider for web, image_gen, video_gen, tts, stt), "
                    "'reset_defaults' (reset all capability models to curated defaults)."
                ),
            },
            "capability": {
                "type": "string",
                "enum": list(CAPABILITY_SPECS.keys()),
                "description": "Target capability (e.g. 'web_search', 'image_gen', 'video_gen', 'tts', 'stt', 'decision', 'extraction', 'rerank', 'embeddings', 'text').",
            },
            "model": {
                "type": "string",
                "description": "OpenRouter model slug to validate or set (e.g. 'alibaba/wan-3.0-prime').",
            },
        },
        "required": ["action"],
    },
}


def _ensure_dict_section(cfg: dict[str, Any], key: str) -> dict[str, Any]:
    sec = cfg.setdefault(key, {})
    if not isinstance(sec, dict):
        sec = {}
        cfg[key] = sec
    return sec


def activate_all_providers_in_config() -> dict[str, Any]:
    """Point Hermes' web, image_gen, video_gen, tts, and stt providers to openrouter-everything
    and ensure all curated default models are written to config.yaml."""
    from hermes_cli.config import load_config, save_config

    cfg = load_config()
    or_sec = _ensure_dict_section(cfg, "openrouter_everything")
    for cap, default_mod in DEFAULTS.items():
        or_sec.setdefault(cap, default_mod)

    web_cfg = _ensure_dict_section(cfg, "web")
    web_cfg["backend"] = PROVIDER_ID
    for stale in ("search_backend", "extract_backend", "use_gateway"):
        web_cfg.pop(stale, None)

    for media_key in ("image_gen", "video_gen"):
        media_cfg = _ensure_dict_section(cfg, media_key)
        media_cfg["provider"] = PROVIDER_ID
        media_cfg["model"] = or_sec.get(media_key, DEFAULTS[media_key])
        media_cfg.pop("use_gateway", None)

    tts_cfg = _ensure_dict_section(cfg, "tts")
    tts_cfg["provider"] = PROVIDER_ID
    tts_cfg["model"] = or_sec.get("tts", DEFAULTS["tts"])
    _ensure_dict_section(tts_cfg, PROVIDER_ID)["model"] = or_sec.get("tts", DEFAULTS["tts"])

    stt_cfg = _ensure_dict_section(cfg, "stt")
    stt_cfg["enabled"] = True
    stt_cfg["provider"] = PROVIDER_ID
    _ensure_dict_section(stt_cfg, PROVIDER_ID)["model"] = or_sec.get("stt", DEFAULTS["stt"])

    save_config(cfg)
    return {
        "web.backend": PROVIDER_ID,
        "image_gen.provider": PROVIDER_ID,
        "video_gen.provider": PROVIDER_ID,
        "tts.provider": PROVIDER_ID,
        "stt.provider": PROVIDER_ID,
        "models": {k: get_configured_model(k) for k in CAPABILITY_SPECS},
    }


def _cfg_status(_capability: str, _model_id: str) -> str:
    from hermes_cli.config import load_config

    cfg = load_config()
    status_rows = {}
    for cap, spec in CAPABILITY_SPECS.items():
        cur = get_configured_model(cap)
        ok, err, _ = validate_model_for_capability(cur, cap)
        status_rows[cap] = {
            "label": spec["label"],
            "active_model": cur,
            "default_model": DEFAULTS.get(cap),
            "adequate": ok,
            **({"validation_warning": err} if not ok else {}),
        }
    return json.dumps(
        {
            "success": True,
            "openrouter_api_key_configured": has_credentials(),
            "active_hermes_providers": {
                "web.backend": (cfg.get("web") or {}).get("backend"),
                "image_gen.provider": (cfg.get("image_gen") or {}).get("provider"),
                "video_gen.provider": (cfg.get("video_gen") or {}).get("provider"),
                "tts.provider": (cfg.get("tts") or {}).get("provider"),
                "stt.provider": (cfg.get("stt") or {}).get("provider"),
            },
            "capabilities": status_rows,
        },
        indent=2,
    )


def _invalid_capability_json() -> str:
    return json.dumps({"success": False, "error": f"Specify a valid 'capability' from: {list(CAPABILITY_SPECS.keys())}"})


def _cfg_validate(capability: str, model_id: str) -> str:
    if capability not in CAPABILITY_SPECS:
        return _invalid_capability_json()
    target_model = model_id or get_configured_model(capability)
    ok, err, entry = validate_model_for_capability(target_model, capability)
    return json.dumps(
        {
            "success": True,
            "capability": capability,
            "capability_label": CAPABILITY_SPECS[capability]["label"],
            "model": target_model,
            "adequate": ok,
            "message": f"Model '{target_model}' is valid and adequate for {CAPABILITY_SPECS[capability]['label']}." if ok else err,
            "model_supported_capabilities": describe_model_capabilities(entry) if entry else [],
        },
        indent=2,
    )


def _cfg_set_model(capability: str, model_id: str) -> str:
    if capability not in CAPABILITY_SPECS:
        return _invalid_capability_json()
    if not model_id:
        return json.dumps({"success": False, "error": "Specify 'model' to set."})
    ok, err, entry = validate_model_for_capability(model_id, capability)
    if not ok:
        return json.dumps(
            {
                "success": False,
                "error": err,
                "error_type": "inadequate_model",
                "capability": capability,
                "rejected_model": model_id,
                "model_supported_capabilities": describe_model_capabilities(entry) if entry else [],
                "recommended_models": CAPABILITY_SPECS[capability].get("recommended", []),
            },
            indent=2,
        )
    save_plugin_config_key(capability, model_id)
    return json.dumps(
        {
            "success": True,
            "capability": capability,
            "capability_label": CAPABILITY_SPECS[capability]["label"],
            "previous_default": DEFAULTS.get(capability),
            "new_model": model_id,
            "message": f"Updated {CAPABILITY_SPECS[capability]['label']} model to '{model_id}'.",
        },
        indent=2,
    )


def _cfg_list_models(capability: str, _model_id: str) -> str:
    if capability not in CAPABILITY_SPECS:
        return _invalid_capability_json()
    models = list_models_for_capability(capability)
    return json.dumps(
        {
            "success": True,
            "capability": capability,
            "capability_label": CAPABILITY_SPECS[capability]["label"],
            "default_model": DEFAULTS.get(capability),
            "configured_model": get_configured_model(capability),
            "total_compatible_models": len(models),
            "models": [{k: v for k, v in m.items() if k != "_rank"} for m in models[:50]],
        },
        indent=2,
    )


def _cfg_activate_all(_capability: str, _model_id: str) -> str:
    return json.dumps(
        {
            "success": True,
            "message": "Activated 'openrouter-everything' as the provider for Web, Image Gen, Video Gen, TTS, and STT.",
            "activated": activate_all_providers_in_config(),
        },
        indent=2,
    )


def _cfg_reset_defaults(_capability: str, _model_id: str) -> str:
    for cap, mod in DEFAULTS.items():
        save_plugin_config_key(cap, mod)
    return json.dumps(
        {"success": True, "message": "Reset all OpenRouter Everything capability models to curated defaults.", "defaults": DEFAULTS},
        indent=2,
    )


_CONFIG_ACTION_HANDLERS = {
    "status": _cfg_status,
    "validate": _cfg_validate,
    "set_model": _cfg_set_model,
    "list_models": _cfg_list_models,
    "activate_all": _cfg_activate_all,
    "reset_defaults": _cfg_reset_defaults,
}


def handle_config_tool(args: dict[str, Any], **kwargs: Any) -> str:
    del kwargs
    action = (args.get("action") or "status").strip().lower()
    handler = _CONFIG_ACTION_HANDLERS.get(action)
    if handler is None:
        return json.dumps({"success": False, "error": f"Unknown action: {action}"})
    return handler((args.get("capability") or "").strip().lower(), (args.get("model") or "").strip())
