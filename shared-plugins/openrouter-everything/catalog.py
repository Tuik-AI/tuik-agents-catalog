"""Configuration, credentials, live OpenRouter catalog, and model-task adequacy validator."""

from __future__ import annotations

import logging
import os
import time
from typing import Any

logger = logging.getLogger(__name__)

PROVIDER_ID = "openrouter-everything"
DISPLAY_NAME = "OpenRouter Everything"
DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"

# Curated defaults per capability
DEFAULTS: dict[str, str] = {
    "text": "deepseek/deepseek-v4.1-flash-1214",
    "web_search": "deepseek/deepseek-v4.1-flash-1214",  # Drives openrouter:web_search server tool by default
    "web_search_engine": "auto",  # "auto" | "parallel" | "exa" | "perplexity" | "firecrawl" | "native"
    "web_fetch": "deepseek/deepseek-v4.1-flash-1214",  # Drives openrouter:web_fetch server tool by default
    "web_fetch_engine": "openrouter",  # "openrouter" (free) | "exa" | "parallel" | "firecrawl" | "auto" | "native"
    "image_gen": "google/gemini-nano-banana-2.1",
    "video_gen": "alibaba/wan-3.0-prime",
    "tts": "fish-audio/drama-3",
    "tts_voice": "",  # Optional voice id (drama-3 uses default expressive voice or inline [emotion] tags)
    "stt": "openai/whisper-large-v3-turbo",
    "decision": "~google/gemini-decision-latest",
    "extraction": "cloudflare/clairic",
    "rerank": "cohere/rerank-v3.5",
    "embeddings": "google/gemini-embedding-2",
}

# Human-readable capability descriptions and required OpenRouter metadata
CAPABILITY_SPECS: dict[str, dict[str, Any]] = {
    "text": {
        "label": "Text / Chat / Fast Aux",
        "required_endpoints": ("/api/v1/chat/completions",),
        "required_output_modalities": ("text",),
        "recommended": [
            "deepseek/deepseek-v4.1-flash-1214",
            "meta/muse-ember-1.1",
            "anthropic/claude-haiku-5.5",
            "google/gemini-3-flash-preview",
            "anthropic/claude-sonnet-4.6",
            "openai/gpt-5.4-mini",
        ],
    },
    "web_search": {
        "label": "Web Search (openrouter:web_search Server Tool)",
        "required_endpoints": ("/api/v1/chat/completions",),
        "required_output_modalities": ("text",),
        "disallow_pure_modalities": ("image", "video", "speech", "embeddings"),
        "recommended": [
            "deepseek/deepseek-v4.1-flash-1214",
            "meta/muse-ember-1.1",
            "google/gemini-3-flash-preview",
            "perplexity/sonar",
            "perplexity/sonar-pro",
            "openai/gpt-5.4-mini",
        ],
    },
    "web_fetch": {
        "label": "Web Extract / Fetch (openrouter:web_fetch Server Tool)",
        "required_endpoints": ("/api/v1/chat/completions",),
        "required_output_modalities": ("text",),
        "recommended": [
            "deepseek/deepseek-v4.1-flash-1214",
            "meta/muse-ember-1.1",
            "google/gemini-3-flash-preview",
            "openai/gpt-5.4-mini",
        ],
    },
    "image_gen": {
        "label": "Image Generation",
        "required_endpoints": ("/api/v1/images", "/api/v1/images/generations"),
        "required_output_modalities": ("image",),
        "recommended": [
            "google/gemini-nano-banana-2.1",
            "black-forest-labs/flux-3-1-image",
            "google/gemini-3.1-flash-image",
            "openai/gpt-image-2",
            "openai/gpt-5.4-image-2",
            "bytedance-seed/seedream-5.0-lite",
            "black-forest-labs/flux.2-max",
            "qwen/qwen-image-3-pro",
        ],
    },
    "video_gen": {
        "label": "Video Generation",
        "required_endpoints": ("/api/v1/videos",),
        "required_output_modalities": ("video",),
        "recommended": [
            "alibaba/wan-3.0-prime",
            "alibaba/wan-3.0",
            "minimax/hailuo-3-max",
            "minimax/hailuo-3",
            "google/veo-3.1-lite",
            "klingai/kling-v3-pro",
            "bytedance/seedance-2.0-fast",
            "openai/sora-2",
        ],
    },
    "tts": {
        "label": "Text-to-Speech (TTS)",
        "required_endpoints": ("/api/v1/audio/speech",),
        "required_output_modalities": ("speech",),
        "recommended": [
            "fish-audio/drama-3",
            "fish-audio/s2-pro",
            "openai/gpt-4o-mini-tts",
            "elevenlabs/eleven-v3",
            "elevenlabs/eleven-flash-v2.5",
            "minimax/speech-2.8-hd",
            "cartesia/sonic-3",
            "mistralai/voxtral-mini-tts-2603",
        ],
    },
    "stt": {
        "label": "Speech-to-Text (STT)",
        "required_endpoints": ("/api/v1/audio/transcriptions",),
        "required_input_modalities": ("audio",),
        "recommended": [
            "openai/whisper-large-v3-turbo",
            "mistralai/voxtral-mini-transcribe-3-0",
            "moondream/parakeet-ultra",
            "openai/gpt-4o-mini-transcribe",
            "elevenlabs/scribe-v2",
            "deepgram/nova-3",
            "assemblyai/universal-3-pro",
        ],
    },
    "decision": {
        "label": "Decision / Probabilistic Routing",
        "required_endpoints": ("/api/v1/decisions", "/api/alpha/decisions"),
        "recommended": [
            "~google/gemini-decision-latest",
            "typesafe/jev-1.14",
            "typesafe/jev-1.13",
            "scaledown/scale-decide-v1",
        ],
    },
    "extraction": {
        "label": "Structured Field Extraction",
        "required_endpoints": ("/api/alpha/extractions",),
        "recommended": [
            "cloudflare/clairic",
            "scaledown/scale-extract-v1",
        ],
    },
    "rerank": {
        "label": "Document Reranking",
        "required_endpoints": ("/api/v1/rerank",),
        "recommended": [
            "cohere/rerank-v3.5",
            "cohere/rerank-5-fast",
            "cohere/rerank-5-pro",
            "jina/jina-reranker-v3",
            "zeroentropy/zerank-2",
        ],
    },
    "embeddings": {
        "label": "Vector Embeddings",
        "required_endpoints": ("/api/v1/embeddings",),
        "required_output_modalities": ("embeddings",),
        "recommended": [
            "google/gemini-embedding-2",
            "openai/text-embedding-3-small",
            "qwen/qwen3-embedding-8b",
            "baai/bge-m3",
        ],
    },
}

_FOREIGN_DEFAULTS = frozenset({
    "whisper-1", "base", "gpt-4o-mini-tts", "edge", "fal-ai/flux-2/klein/4b",
})

_CAPABILITY_DETECTORS: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("video_gen (Video Generation)", ("/api/v1/videos",), ("video",)),
    ("image_gen (Image Generation)", ("/api/v1/images", "/api/v1/images/generations"), ("image",)),
    ("tts (Text-to-Speech)", ("/api/v1/audio/speech",), ("speech",)),
    ("stt (Speech-to-Text)", ("/api/v1/audio/transcriptions",), ()),
    ("decision (Probabilistic Decision Routing)", ("/api/v1/decisions", "/api/alpha/decisions"), ()),
    ("extraction (Structured Field Extraction)", ("/api/alpha/extractions",), ()),
    ("rerank (Document Reranking)", ("/api/v1/rerank",), ()),
    ("embeddings (Vector Embeddings)", ("/api/v1/embeddings",), ("embeddings",)),
)

_CATALOG_TTL_S = 600.0
_CATALOG_CACHE: tuple[float, dict[str, dict[str, Any]]] | None = None
_VIDEO_CATALOG_CACHE: tuple[float, list[dict[str, Any]]] | None = None
_IMAGE_CATALOG_CACHE: tuple[float, list[dict[str, Any]]] | None = None


def _read_profile_dotenv_key(name: str) -> str:
    """Read *name* strictly from the active Hermes profile's own .env file (never sibling profiles)."""
    from pathlib import Path

    candidate_homes: list[Path] = []
    try:
        from hermes_constants import get_hermes_home
        candidate_homes.append(Path(get_hermes_home()))
    except Exception:
        pass
    # Plugin directory layout: <profile>/plugins/openrouter-everything/catalog.py
    plugin_home = Path(__file__).resolve().parents[2]
    if plugin_home not in candidate_homes and (plugin_home / "config.yaml").is_file():
        candidate_homes.append(plugin_home)

    for home in candidate_homes:
        env_path = home / ".env"
        if not env_path.is_file():
            continue
        try:
            from hermes_cli.profile_env import load_env_file
            val = str(load_env_file(env_path).get(name) or "").strip()
            if val:
                return val
        except Exception:
            try:
                for raw in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                    line = raw.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    if k.strip() == name:
                        cleaned = v.strip().strip('"').strip("'")
                        if cleaned:
                            return cleaned
            except OSError:
                pass
    return ""


def _resolve_secret_safe(name: str) -> str:
    """Resolve *name* via Hermes' profile-scoped secret routes, safely handling unscoped registry probes."""
    import agent.secret_scope as secret_scope

    get_secret_fn = secret_scope.get_secret
    is_real_fn = getattr(get_secret_fn, "__module__", "") == "agent.secret_scope"
    try:
        val = str(get_secret_fn(name) or "").strip()
        if val:
            return val
    except Exception:
        # UnscopedSecretError during multiplexed gateway tool-registry probing (before a turn binds scope)
        try:
            override_val = str(secret_scope.override_home_secret(name) or "").strip()
            if override_val:
                return override_val
        except Exception:
            pass
        if is_real_fn:
            return _read_profile_dotenv_key(name)
        return ""
    if is_real_fn:
        return _read_profile_dotenv_key(name)
    return ""


def resolve_credentials() -> tuple[str, str]:
    """Return ``(api_key, base_url)`` for OpenRouter using Hermes' profile-scoped secret routes."""
    api_key = _resolve_secret_safe("OPENROUTER_API_KEY")
    base_url = _resolve_secret_safe("OPENROUTER_BASE_URL").rstrip("/") or DEFAULT_BASE_URL
    return api_key, base_url


def has_credentials() -> bool:
    api_key, _ = resolve_credentials()
    return bool(api_key)


def is_v1_decision_model(model_id: str) -> bool:
    """Return True for OpenRouter v1 Decisions API `~`-prefixed models (e.g. `~google/gemini-decision-latest`)."""
    cleaned = (model_id or "").strip()
    if not cleaned.startswith("~") or any(ch.isspace() for ch in cleaned):
        return False
    body = cleaned[1:]
    if "/" not in body:
        return False
    vendor, slug = body.split("/", 1)
    return bool(vendor.strip() and slug.strip())


def build_headers(api_key: str | None = None) -> dict[str, str]:
    if api_key is None:
        api_key, _ = resolve_credentials()
    headers = {
        "Content-Type": "application/json",
        "HTTP-Referer": "https://tuik.ai",
        "X-Title": "Tuik Agents",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def load_plugin_config() -> dict[str, Any]:
    """Read ``openrouter_everything`` block from config.yaml alongside category overrides."""
    try:
        from hermes_cli.config import load_config
        cfg = load_config()
    except Exception:
        cfg = {}
    if not isinstance(cfg, dict):
        return {}
    section = cfg.get("openrouter_everything")
    return dict(section) if isinstance(section, dict) else {}


def _sync_native_category_model(cfg: dict[str, Any], key: str, value: Any) -> None:
    if key in ("image_gen", "video_gen"):
        sec = cfg.setdefault(key, {})
        if isinstance(sec, dict) and sec.get("provider") in (PROVIDER_ID, "openrouter", None):
            sec["model"] = value
        return
    if key == "tts":
        tts_cfg = cfg.get("tts")
        if isinstance(tts_cfg, dict) and tts_cfg.get("provider") == PROVIDER_ID:
            tts_cfg["model"] = value
            or_tts = tts_cfg.setdefault(PROVIDER_ID, {})
            if isinstance(or_tts, dict):
                or_tts["model"] = value
        return
    if key == "stt":
        stt_cfg = cfg.setdefault("stt", {})
        if isinstance(stt_cfg, dict):
            or_stt = stt_cfg.setdefault(PROVIDER_ID, {})
            if isinstance(or_stt, dict):
                or_stt["model"] = value


def save_plugin_config_key(key: str, value: Any) -> None:
    """Persist ``openrouter_everything.<key> = value`` into config.yaml (and sync category key if active)."""
    from hermes_cli.config import load_config, save_config

    cfg = load_config()
    section = cfg.setdefault("openrouter_everything", {})
    if not isinstance(section, dict):
        section = {}
        cfg["openrouter_everything"] = section
    section[key] = value
    _sync_native_category_model(cfg, key, value)
    save_config(cfg)


def _read_env_model_override(capability: str) -> str:
    env_key = f"OPENROUTER_{capability.upper()}_MODEL"
    return _resolve_secret_safe(env_key)


def _native_section_model(capability: str) -> str:
    if capability not in ("image_gen", "video_gen", "tts", "stt"):
        return ""
    try:
        from hermes_cli.config import load_config
        full_cfg = load_config()
    except Exception as exc:
        logger.debug("OpenRouter Everything native config lookup failed: %s", exc)
        return ""
    sec = full_cfg.get(capability) or {}
    if not isinstance(sec, dict):
        return ""
    if capability in ("image_gen", "video_gen"):
        v = sec.get("model")
        return v.strip() if isinstance(v, str) and v.strip() and "/" in v and not v.startswith("fal-ai/") else ""
    v = (sec.get(PROVIDER_ID) or {}).get("model") or sec.get("model")
    return v.strip() if isinstance(v, str) and v.strip() and "/" in v else ""


def get_configured_model(capability: str, explicit: str | None = None) -> str:
    """Resolve the active model for *capability*:
    1. Explicit per-call parameter (if valid and not another provider's default like 'whisper-1')
    2. Environment variable ``OPENROUTER_<CAPABILITY>_MODEL``
    3. ``openrouter_everything.<capability>`` in config.yaml
    4. Native Hermes section override (e.g. ``image_gen.model``, ``video_gen.model``, ``tts.model``)
    5. ``DEFAULTS[capability]``
    """
    if isinstance(explicit, str) and explicit.strip() and explicit.strip() not in _FOREIGN_DEFAULTS:
        return explicit.strip()
    if env_val := _read_env_model_override(capability):
        return env_val
    cfg_val = load_plugin_config().get(capability)
    if isinstance(cfg_val, str) and cfg_val.strip():
        return cfg_val.strip()
    return _native_section_model(capability) or DEFAULTS.get(capability, "")


def _fetch_catalog_list(endpoint_path: str, timeout: float) -> list[dict[str, Any]]:
    import requests

    _, base_url = resolve_credentials()
    resp = requests.get(f"{base_url}{endpoint_path}", headers=build_headers(), timeout=timeout)
    resp.raise_for_status()
    return [e for e in (resp.json().get("data") or []) if isinstance(e, dict) and isinstance(e.get("id"), str) and e["id"].strip()]


def fetch_full_catalog(force: bool = False) -> dict[str, dict[str, Any]]:
    """Fetch ``GET /api/v1/models?output_modalities=all`` from OpenRouter. Cached for 10 minutes."""
    global _CATALOG_CACHE
    now = time.monotonic()
    if not force and _CATALOG_CACHE is not None and (now - _CATALOG_CACHE[0]) < _CATALOG_TTL_S:
        return _CATALOG_CACHE[1]
    try:
        entries = _fetch_catalog_list("/models?output_modalities=all", timeout=15.0)
        catalog = {entry["id"].strip(): entry for entry in entries}
        if catalog:
            _CATALOG_CACHE = (now, catalog)
            return catalog
    except Exception as exc:
        logger.debug("OpenRouter Everything catalog fetch failed: %s", exc)
    return _CATALOG_CACHE[1] if _CATALOG_CACHE is not None else {}


def fetch_video_catalog(force: bool = False) -> list[dict[str, Any]]:
    """Fetch ``GET /api/v1/videos/models`` with per-model durations, resolutions, aspect ratios."""
    global _VIDEO_CATALOG_CACHE
    now = time.monotonic()
    if not force and _VIDEO_CATALOG_CACHE is not None and (now - _VIDEO_CATALOG_CACHE[0]) < _CATALOG_TTL_S:
        return _VIDEO_CATALOG_CACHE[1]
    try:
        data = _fetch_catalog_list("/videos/models", timeout=12.0)
        if data:
            _VIDEO_CATALOG_CACHE = (now, data)
            return data
    except Exception as exc:
        logger.debug("OpenRouter video catalog fetch failed: %s", exc)
    return _VIDEO_CATALOG_CACHE[1] if _VIDEO_CATALOG_CACHE is not None else []


def fetch_image_catalog(force: bool = False) -> list[dict[str, Any]]:
    """Fetch ``GET /api/v1/images/models`` with per-model supported_parameters."""
    global _IMAGE_CATALOG_CACHE
    now = time.monotonic()
    if not force and _IMAGE_CATALOG_CACHE is not None and (now - _IMAGE_CATALOG_CACHE[0]) < _CATALOG_TTL_S:
        return _IMAGE_CATALOG_CACHE[1]
    try:
        data = _fetch_catalog_list("/images/models", timeout=12.0)
        if data:
            _IMAGE_CATALOG_CACHE = (now, data)
            return data
    except Exception as exc:
        logger.debug("OpenRouter image catalog fetch failed: %s", exc)
    return _IMAGE_CATALOG_CACHE[1] if _IMAGE_CATALOG_CACHE is not None else []


def describe_model_capabilities(entry: dict[str, Any]) -> list[str]:
    """Return the capability keys that a catalog model entry actually supports."""
    endpoints = set(entry.get("endpoints") or [])
    arch = entry.get("architecture") or {}
    out_mods = set(arch.get("output_modalities") or [])

    supported = [
        label
        for label, req_eps, req_mods in _CAPABILITY_DETECTORS
        if any(ep in endpoints for ep in req_eps) or any(mod in out_mods for mod in req_mods)
    ]
    if "/api/v1/chat/completions" in endpoints and "text" in out_mods:
        supported.append("text / web_search / web_fetch")
    return supported or [f"endpoints={sorted(endpoints)}, modality={arch.get('modality', 'unknown')}"]


def _missing_model_error(model_id: str, capability: str, spec: dict[str, Any], catalog: dict[str, dict[str, Any]]) -> str:
    lower = model_id.lower()
    suggestions = [mid for mid in catalog if lower in mid.lower() or mid.split("/")[-1] in lower][:5]
    hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""
    rec = ", ".join(spec.get("recommended", [])[:4])
    return (
        f"Model '{model_id}' was not found in the OpenRouter catalog for {spec['label']}.{hint} "
        f"Recommended models for {capability}: {rec} (default: '{DEFAULTS.get(capability)}')."
    )


def _entry_satisfies_spec(capability: str, spec: dict[str, Any], endpoints: set[str], out_mods: set[str], in_mods: set[str]) -> bool:
    req_eps = spec.get("required_endpoints") or ()
    req_out = spec.get("required_output_modalities") or ()
    req_in = spec.get("required_input_modalities") or ()
    ep_ok = not req_eps or bool(endpoints.intersection(req_eps))
    out_ok = not req_out or bool(out_mods.intersection(req_out))
    in_ok = not req_in or bool(in_mods.intersection(req_in))
    if capability in ("web_search", "web_fetch", "text") and "text" not in out_mods and "/api/v1/chat/completions" not in endpoints:
        out_ok = False
    return ep_ok and out_ok and in_ok


def _check_entry_adequacy(model_id: str, capability: str, spec: dict[str, Any], entry: dict[str, Any]) -> str | None:
    endpoints = set(entry.get("endpoints") or [])
    arch = entry.get("architecture") or {}
    out_mods = set(arch.get("output_modalities") or [])
    in_mods = set(arch.get("input_modalities") or [])
    modality_str = arch.get("modality") or f"{'+'.join(in_mods)}->{'+'.join(out_mods)}"
    rec = ", ".join(spec.get("recommended", [])[:4])

    if "/api/v1/images" in endpoints and capability in ("web_search", "web_fetch"):
        actual_caps = ", ".join(describe_model_capabilities(entry))
        return (
            f"Inadequate model for {spec['label']}: '{model_id}' ({entry.get('name', model_id)}) is an "
            f"Image Generation model (modality: {modality_str}; suited for: {actual_caps}) and should not "
            f"be used for {spec['label']}. Recommended models for {capability}: {rec} "
            f"(default: '{DEFAULTS.get(capability)}')."
        )

    if _entry_satisfies_spec(capability, spec, endpoints, out_mods, in_mods):
        return None
    actual_caps = ", ".join(describe_model_capabilities(entry))
    return (
        f"Inadequate model for {spec['label']}: '{model_id}' ({entry.get('name', model_id)}) has "
        f"modality '{modality_str}' and endpoints {sorted(endpoints)}, which is suited for "
        f"[{actual_caps}] — NOT {spec['label']}. "
        f"You cannot use this model for {capability}. "
        f"Recommended models for {capability}: {rec} (default: '{DEFAULTS.get(capability)}')."
    )


def validate_model_for_capability(
    model_id: str,
    capability: str,
    *,
    catalog: dict[str, dict[str, Any]] | None = None,
) -> tuple[bool, str | None, dict[str, Any] | None]:
    """Validate whether *model_id* is adequate for *capability*."""
    model_id = (model_id or "").strip()
    spec = CAPABILITY_SPECS.get(capability)
    if not spec:
        return True, None, None
    if not model_id:
        return False, f"No model specified for {spec['label']}. Default is '{DEFAULTS.get(capability)}'.", None

    if capability == "decision" and model_id.startswith("~"):
        if is_v1_decision_model(model_id):
            return True, None, catalog.get(model_id) if isinstance(catalog, dict) else None
        rec = ", ".join(spec.get("recommended", [])[:4])
        return (
            False,
            f"Invalid v1 decision model slug '{model_id}'. Expected '~<provider>/<model>' "
            f"(for example '{DEFAULTS['decision']}'). Recommended models for decision: {rec}.",
            None,
        )

    catalog = fetch_full_catalog() if catalog is None else catalog
    if not catalog:
        return True, None, None

    entry = catalog.get(model_id)
    if entry is None:
        return False, _missing_model_error(model_id, capability, spec, catalog), None

    err = _check_entry_adequacy(model_id, capability, spec, entry)
    return (False, err, entry) if err else (True, None, entry)


def list_models_for_capability(capability: str) -> list[dict[str, Any]]:
    """Return all valid models in the OpenRouter catalog for *capability*, with recommended ones first."""
    catalog = fetch_full_catalog()
    recommended = CAPABILITY_SPECS.get(capability, {}).get("recommended") or []
    rec_rank = {m: i for i, m in enumerate(recommended)}

    rows: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for mid, entry in catalog.items():
        if not validate_model_for_capability(mid, capability, catalog=catalog)[0]:
            continue
        arch = entry.get("architecture") or {}
        seen_ids.add(mid)
        rows.append({
            "id": mid,
            "display": entry.get("name") or mid,
            "modality": arch.get("modality") or "",
            "endpoints": entry.get("endpoints") or [],
            "recommended": mid in rec_rank,
            "_rank": rec_rank.get(mid, 999),
        })
    if capability == "decision":
        for rec_id in recommended:
            if is_v1_decision_model(rec_id) and rec_id not in seen_ids:
                seen_ids.add(rec_id)
                rows.append({
                    "id": rec_id,
                    "display": f"{rec_id} (v1 Decisions)",
                    "modality": "text->decision",
                    "endpoints": ["/api/v1/decisions"],
                    "recommended": True,
                    "_rank": rec_rank.get(rec_id, 0),
                })
    rows.sort(key=lambda r: (r["_rank"], r["id"]))
    return rows
