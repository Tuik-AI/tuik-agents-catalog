"""All 5 native Hermes capability providers (Web Search/Extract, Image Gen, Video Gen, TTS, STT)
backed by OpenRouter Everything under a single OPENROUTER_API_KEY, with model-adequacy validation."""

from __future__ import annotations

import base64
import logging
import mimetypes
import os
import re
import stat
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from agent.image_gen_provider import (
    DEFAULT_ASPECT_RATIO,
    ImageGenProvider,
    error_response as img_error_response,
    resolve_aspect_ratio,
    save_b64_image,
    save_url_image,
    success_response as img_success_response,
)
from agent.transcription_provider import TranscriptionProvider
from agent.tts_provider import TTSProvider
from agent.video_gen_provider import (
    VideoGenProvider,
    error_response as vid_error_response,
    save_url_video,
    success_response as vid_success_response,
)
from agent.web_search_provider import WebSearchProvider
from hermes_constants import (
    get_default_hermes_root,
    get_hermes_home,
    get_real_home,
    get_subprocess_home,
)

from .catalog import (
    DEFAULTS,
    DISPLAY_NAME,
    PROVIDER_ID,
    build_headers,
    fetch_full_catalog,
    fetch_image_catalog,
    fetch_video_catalog,
    get_configured_model,
    has_credentials,
    load_plugin_config,
    resolve_credentials,
    validate_model_for_capability,
)

logger = logging.getLogger(__name__)

_SETUP_SCHEMA_ENV = [
    {
        "key": "OPENROUTER_API_KEY",
        "prompt": "OpenRouter API key (shared across all OpenRouter Everything capabilities)",
        "url": "https://openrouter.ai/settings/keys",
    }
]


# ---------------------------------------------------------------------------
# 1. Web Search & Extract Provider
# ---------------------------------------------------------------------------
_VALID_SEARCH_ENGINES = frozenset({"auto", "native", "exa", "parallel", "firecrawl", "perplexity"})
_VALID_FETCH_ENGINES = frozenset({"auto", "native", "openrouter", "exa", "parallel", "firecrawl"})


def _build_search_payload(
    query: str,
    *,
    model_id: str,
    limit: int,
    search_engine: str,
    engine: str | None,
    plugin_cfg: dict[str, Any],
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": model_id,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Use the web_search tool to search the web and provide a clear, factual synthesis "
                    "with citations. Focus on accuracy, dates, and primary sources."
                ),
            },
            {"role": "user", "content": query},
        ],
        "max_tokens": 1024,
    }
    if not model_id.startswith("perplexity/") or engine is not None:
        tool_params: dict[str, Any] = {
            "engine": search_engine,
            "max_results": max(1, min(int(limit), 25)),
        }
        search_mode = plugin_cfg.get("web_search_mode")
        if isinstance(search_mode, str) and search_mode.strip():
            tool_params["mode"] = search_mode.strip()
        payload["tools"] = [{"type": "openrouter:web_search", "parameters": tool_params}]
    return payload


def _annotation_to_item(ann: Any, seen_urls: set[str], answer_text: str, position: int) -> dict[str, Any] | None:
    if not isinstance(ann, dict):
        return None
    cit = ann.get("url_citation") if ann.get("type") == "url_citation" else ann
    url = str(cit.get("url") or "").strip() if isinstance(cit, dict) else ""
    if not url or url in seen_urls:
        return None
    seen_urls.add(url)
    title = str(cit.get("title") or "").strip() or (urlparse(url).netloc or url)
    snippet = str(cit.get("content") or cit.get("snippet") or "").strip()
    return {"title": title, "url": url, "description": snippet or answer_text[:400], "position": position}


def _extract_web_items(data: dict[str, Any], model_id: str) -> list[dict[str, Any]]:
    choices = data.get("choices") or []
    msg = (choices[0].get("message") or {}) if choices else {}
    answer_text = (msg.get("content") or "").strip()
    web_items: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for ann in msg.get("annotations") or []:
        item = _annotation_to_item(ann, seen_urls, answer_text, len(web_items) + 1)
        if item is not None:
            web_items.append(item)

    for url in data.get("citations") or []:
        u = url.strip() if isinstance(url, str) else ""
        if u and u not in seen_urls:
            seen_urls.add(u)
            web_items.append({"title": urlparse(u).netloc or u, "url": u, "description": answer_text[:400], "position": len(web_items) + 1})

    if answer_text:
        if web_items:
            web_items[0]["description"] = f"{answer_text}\n\nSource: {web_items[0]['title']}"
        else:
            web_items.append({"title": f"OpenRouter Web Search ({model_id})", "url": "https://openrouter.ai", "description": answer_text, "position": 1})
    return web_items


def _extract_single_url(url: str, *, base_url: str, api_key: str, model_id: str, fetch_engine: str) -> dict[str, Any]:
    import requests

    payload = {
        "model": model_id,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Use the web_fetch tool to fetch the requested URL and return its full "
                    "clean Markdown content verbatim without summarizing or omitting sections."
                ),
            },
            {"role": "user", "content": f"Fetch and return the full markdown content of: {url}"},
        ],
        "tools": [{"type": "openrouter:web_fetch", "parameters": {"engine": fetch_engine}}],
        "max_tokens": 8192,
    }
    try:
        resp = requests.post(f"{base_url}/chat/completions", headers=build_headers(api_key), json=payload, timeout=60.0)
        if resp.status_code >= 400:
            return {"url": url, "title": "", "content": "", "error": f"OpenRouter web_fetch HTTP {resp.status_code}: {resp.text[:200]}"}
        choices = resp.json().get("choices") or []
        content = ((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""
        if not content:
            return {"url": url, "title": "", "content": "", "error": "OpenRouter web_fetch returned empty content"}
        return {"url": url, "title": urlparse(url).netloc or url, "content": content, "error": None}
    except Exception as exc:
        return {"url": url, "title": "", "content": "", "error": str(exc)}


class OpenRouterEverythingWebProvider(WebSearchProvider):
    """Web Search via ``openrouter:web_search`` server tool + Web Extract via ``openrouter:web_fetch`` server tool."""

    name = PROVIDER_ID
    display_name = f"{DISPLAY_NAME} (openrouter:web_search + openrouter:web_fetch)"

    def is_available(self) -> bool:
        return has_credentials()

    def supports_search(self) -> bool:
        return True

    def supports_extract(self) -> bool:
        return True

    def get_config_schema(self) -> list[dict[str, Any]]:
        return list(_SETUP_SCHEMA_ENV)

    def get_setup_schema(self) -> dict[str, Any]:
        return {
            "name": self.display_name,
            "badge": "1-key everything",
            "tag": (
                f"Default search: openrouter:web_search ({DEFAULTS['web_search']}); "
                f"extract: openrouter:web_fetch ({DEFAULTS['web_fetch']}); uses OPENROUTER_API_KEY"
            ),
            "env_vars": list(_SETUP_SCHEMA_ENV),
        }

    def search(self, query: str, limit: int = 5, *, model: str | None = None, engine: str | None = None) -> dict[str, Any]:
        query = (query or "").strip()
        if not query:
            return {"success": False, "error": "Search query is required"}

        api_key, base_url = resolve_credentials()
        if not api_key:
            return {"success": False, "error": "OPENROUTER_API_KEY is not set. Run `hermes openrouter-everything setup` or set OPENROUTER_API_KEY."}

        raw_model = "" if (model or "").strip() in ("openrouter:web_search", "web_search") else (model or "").strip()
        model_id = get_configured_model("web_search", explicit=raw_model or None)
        if model_id in ("openrouter:web_search", "web_search"):
            model_id = DEFAULTS["text"]

        valid, err_msg, _ = validate_model_for_capability(model_id, "web_search")
        if not valid:
            return {"success": False, "error": err_msg, "error_type": "inadequate_model", "model": model_id}

        plugin_cfg = load_plugin_config()
        search_engine = (engine or plugin_cfg.get("web_search_engine") or DEFAULTS["web_search_engine"]).strip().lower()
        if search_engine not in _VALID_SEARCH_ENGINES:
            search_engine = "auto"

        import requests

        payload = _build_search_payload(query, model_id=model_id, limit=limit, search_engine=search_engine, engine=engine, plugin_cfg=plugin_cfg)
        try:
            resp = requests.post(f"{base_url}/chat/completions", headers=build_headers(api_key), json=payload, timeout=45.0)
            if resp.status_code >= 400:
                return {"success": False, "error": f"OpenRouter web search failed (HTTP {resp.status_code}): {resp.text[:300]}"}
            data = resp.json()
        except Exception as exc:
            return {"success": False, "error": f"OpenRouter web search request error: {exc}"}

        return {
            "success": True,
            "data": {"web": _extract_web_items(data, model_id)[: max(1, int(limit))]},
            "model": model_id,
            "tool": "openrouter:web_search",
            "engine": search_engine,
            "provider": self.name,
        }

    def extract(self, urls: list[str], format: str | None = None, *, engine: str | None = None) -> list[dict[str, Any]]:
        """Extract clean markdown from URLs using OpenRouter's ``openrouter:web_fetch`` server tool."""
        del format
        api_key, base_url = resolve_credentials()
        if not api_key:
            return [{"url": u, "title": "", "content": "", "error": "OPENROUTER_API_KEY is not set"} for u in urls]

        model_id = get_configured_model("web_fetch")
        if model_id in ("openrouter:web_fetch", "openrouter:webfetch", "web_fetch"):
            model_id = DEFAULTS["text"]

        valid, err_msg, _ = validate_model_for_capability(model_id, "web_fetch")
        if not valid:
            return [{"url": u, "title": "", "content": "", "error": err_msg} for u in urls]

        fetch_engine = (engine or load_plugin_config().get("web_fetch_engine") or DEFAULTS["web_fetch_engine"]).strip().lower()
        if fetch_engine not in _VALID_FETCH_ENGINES:
            fetch_engine = "openrouter"
        return [_extract_single_url(url, base_url=base_url, api_key=api_key, model_id=model_id, fetch_engine=fetch_engine) for url in urls]


# ---------------------------------------------------------------------------
# 2. Image Generation Provider & Local Media Path Policy
# ---------------------------------------------------------------------------
_ASPECT_MAP = {"square": "1:1", "landscape": "16:9", "portrait": "9:16"}
_MAX_INPUT_IMAGE_BYTES = 25 * 1024 * 1024
_BLOCKED_ENV_BASENAMES = frozenset({
    ".env", ".env.local", ".env.development", ".env.production",
    ".env.test", ".env.staging", ".envrc",
})
_HOME_CREDENTIAL_DIRS = (
    ".ssh", ".aws", ".gnupg", ".kube", ".docker", ".azure",
    ".config/gh", ".config/gcloud",
)
_HOME_CREDENTIAL_FILES = (".netrc", ".pgpass", ".npmrc", ".pypirc", ".git-credentials")
_HERMES_CREDENTIAL_FILES = (
    "auth.json", "auth.lock", ".anthropic_oauth.json", ".env",
    "webhook_subscriptions.json", "auth/google_oauth.json",
    "cache/bws_cache.json", "cache/bws_cache.enc.json",
)
_HERMES_CREDENTIAL_DIRS = (
    "mcp-tokens", "browser-profile", "vault", "pairing", "skills/.hub", *_HOME_CREDENTIAL_DIRS,
)

_CHAT_IMAGE_REFERENCE_LIMIT = 3
_IMAGE_API_REFERENCE_LIMIT = 16
_CHAT_MODEL_REFERENCE_LIMITS = {"google/gemini-nano-banana-2.1": 14}
_IMAGE_API_MODEL_REFERENCE_LIMITS = {
    "black-forest-labs/flux-3-1-image": 10,
    "google/gemini-3.1-flash-lite-image": 14,
    "google/gemini-3.1-flash-image": 14,
    "openai/gpt-image-2": 16,
    "openai/gpt-image-1-mini": 16,
    "microsoft/mai-image-2.5": 1,
    "microsoft/mai-image-2.5-pro": 1,
    "x-ai/grok-imagine-image-quality": 3,
    "krea/krea-2-medium": 1,
    "krea/krea-2-medium-turbo": 1,
    "qwen/qwen-image-3-pro": 4,
}


def _is_under(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def _collect_protected_roots(path: Path) -> tuple[set[Path], set[Path]]:
    active_home = get_hermes_home().expanduser().resolve()
    root = get_default_hermes_root().expanduser().resolve()
    hermes_homes = {active_home, root}
    profiles = root / "profiles"
    if _is_under(path, profiles):
        relative = path.relative_to(profiles)
        if relative.parts:
            hermes_homes.add(profiles / relative.parts[0])

    homes = {
        Path(cand).expanduser().resolve()
        for cand in (Path.home(), Path(get_real_home()), get_subprocess_home())
        if cand
    }
    homes.update(h / "home" for h in hermes_homes)
    return homes, hermes_homes


def _matches_any_protected(path: Path, roots: set[Path], files: tuple[str, ...], dirs: tuple[str, ...]) -> bool:
    return any(
        any(path == (base / name).resolve() for name in files)
        or any(_is_under(path, (base / directory).resolve()) for directory in dirs)
        for base in roots
    )


def _protected_local_path(path: Path) -> bool:
    """Apply Hermes' credential-read policy to an already-resolved local path."""
    if path.name.lower() in _BLOCKED_ENV_BASENAMES:
        return True
    homes, hermes_homes = _collect_protected_roots(path)
    return _matches_any_protected(path, homes, _HOME_CREDENTIAL_FILES, _HOME_CREDENTIAL_DIRS) or _matches_any_protected(
        path, hermes_homes, _HERMES_CREDENTIAL_FILES, _HERMES_CREDENTIAL_DIRS
    )


def _resolve_local_path(value: str, label: str) -> Path:
    """Resolve and policy-check a local media path without silently dropping it."""
    if not value:
        raise ValueError(f"{label} is blank")
    nt_form = value.replace("/", "\\")
    if nt_form.startswith(("\\??\\", "\\\\.\\")) or (
        nt_form.startswith("\\\\?\\") and nt_form[4:].upper().startswith(("UNC\\", "GLOBALROOT\\"))
    ):
        raise ValueError(f"{label} uses a blocked Windows device/NT namespace path")
    try:
        path = Path(value).expanduser().resolve()
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"{label} path could not be resolved") from exc
    if _protected_local_path(path):
        raise ValueError(f"{label} is a protected credential or internal Hermes path")
    return path


def _opened_file_stat(handle: Any, label: str) -> os.stat_result:
    """Validate the opened object, not a potentially replaced directory entry."""
    metadata = os.fstat(handle.fileno())
    if not stat.S_ISREG(metadata.st_mode):
        raise ValueError(f"{label} does not exist or is not a regular file")
    if metadata.st_nlink > 1:
        raise ValueError(f"{label} has multiple hard links and is not accepted")
    return metadata


def _declared_image_reference_limit(entry: dict[str, Any]) -> int | None:
    for key in ("max_reference_images", "max_refs"):
        value = entry.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value
    return None


def _image_reference_limit(model_id: str, entry: dict[str, Any]) -> int:
    declared = _declared_image_reference_limit(entry)
    if declared is not None:
        return declared
    raw_endpoints = entry.get("endpoints")
    endpoints = set(raw_endpoints) if isinstance(raw_endpoints, (list, tuple, set, frozenset)) else set()
    if "/api/v1/chat/completions" in endpoints or not endpoints:
        return _CHAT_MODEL_REFERENCE_LIMITS.get(model_id, _CHAT_IMAGE_REFERENCE_LIMIT)
    if "/api/v1/images" in endpoints:
        return _IMAGE_API_MODEL_REFERENCE_LIMITS.get(model_id, _IMAGE_API_REFERENCE_LIMIT)
    return _CHAT_IMAGE_REFERENCE_LIMIT


def _sniff_image_mime(raw: bytes) -> str | None:
    """Return a provider-safe raster MIME from magic bytes, never the filename."""
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(raw) >= 12 and raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


def _encode_image_bytes(raw: bytes) -> str:
    if not raw:
        raise ValueError("image reference is empty")
    if len(raw) > _MAX_INPUT_IMAGE_BYTES:
        raise ValueError("image reference exceeds the 25 MiB limit")
    mime = _sniff_image_mime(raw)
    if mime is None:
        raise ValueError("image reference is not a supported PNG, JPEG, GIF, or WebP image")
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def _load_data_url_image(value: str) -> str:
    header, separator, encoded = value.partition(",")
    header_parts = header.lower().split(";")
    if not separator or not header_parts[0].startswith("data:image/") or "base64" not in header_parts[1:]:
        raise ValueError("only base64-encoded data:image/ URLs are supported")
    if len(encoded) > ((_MAX_INPUT_IMAGE_BYTES + 2) // 3) * 4 + 4:
        raise ValueError("image data URL exceeds the 25 MiB limit")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError) as exc:
        raise ValueError("image data URL contains invalid base64") from exc
    return _encode_image_bytes(raw)


def _load_local_image(value: str) -> str:
    path = _resolve_local_path(value, "image reference")
    try:
        if not path.is_file():
            raise ValueError(f"image reference does not exist or is not a file: {value}")
        with path.open("rb") as handle:
            metadata = _opened_file_stat(handle, "image reference")
            if metadata.st_size > _MAX_INPUT_IMAGE_BYTES:
                raise ValueError("image reference exceeds the 25 MiB limit")
            raw = handle.read(_MAX_INPUT_IMAGE_BYTES + 1)
    except ValueError:
        raise
    except OSError as exc:
        raise ValueError(f"could not read image reference: {value}") from exc
    return _encode_image_bytes(raw)


def _load_image_reference(ref: str) -> str:
    """Validate and convert one remote URL, data URL, or local image path."""
    value = str(ref or "").strip()
    if not value:
        raise ValueError("image reference is blank")
    lowered = value.lower()
    if lowered.startswith(("http://", "https://")):
        if not urlparse(value).netloc:
            raise ValueError("image URL has no host")
        return value
    if lowered.startswith("data:"):
        return _load_data_url_image(value)
    parsed = urlparse(value)
    if parsed.scheme and (len(parsed.scheme) > 1 or "://" in value):
        raise ValueError(f"unsupported image reference scheme '{parsed.scheme}'; use HTTP(S), data:image/, or a local path")
    return _load_local_image(value)


def _collect_validated_image_refs(
    model_id: str,
    entry: dict[str, Any] | None,
    *,
    image_url: str | None,
    reference_image_urls: list[str] | None,
    extra_refs: Any,
) -> tuple[list[str], str | None, str]:
    refs: list[str] = []
    if image_url:
        refs.append(str(image_url))
    if reference_image_urls:
        refs.extend(reference_image_urls)
    if extra_refs:
        refs.extend(extra_refs)

    if refs and entry:
        arch = entry.get("architecture") if isinstance(entry.get("architecture"), dict) else {}
        input_modalities = arch.get("input_modalities")
        if not isinstance(input_modalities, list) or "image" not in input_modalities:
            return (
                [],
                f"Model '{model_id}' does not accept image inputs (input_modalities={input_modalities}); choose an image-editing model.",
                "inadequate_model",
            )
    max_refs = _image_reference_limit(model_id, entry or {})
    if len(refs) > max_refs:
        return [], f"Model '{model_id}' accepts at most {max_refs} image references; received {len(refs)}. Remove extra references; none were dropped.", "invalid_request"

    usable: list[str] = []
    for idx, ref in enumerate(refs):
        try:
            usable.append(_load_image_reference(ref))
        except (OSError, ValueError) as exc:
            return [], f"Invalid image reference {idx + 1}: {exc}", "invalid_request"
    return usable, None, ""


class OpenRouterEverythingImageProvider(ImageGenProvider):
    """Image generation via OpenRouter (defaults to ``google/gemini-nano-banana-2.1``)."""

    name = PROVIDER_ID
    display_name = f"{DISPLAY_NAME} (Nano Banana 2.1 & 60+ models)"

    def is_available(self) -> bool:
        return has_credentials()

    def default_model(self) -> str | None:
        return DEFAULTS["image_gen"]

    def capabilities(self) -> dict[str, Any]:
        model_id = get_configured_model("image_gen")
        entry = fetch_full_catalog().get(model_id) or {}
        arch = entry.get("architecture") if isinstance(entry.get("architecture"), dict) else {}
        input_modalities = arch.get("input_modalities")
        if not isinstance(input_modalities, list) or "image" not in input_modalities:
            return {"modalities": ["text"], "max_reference_images": 0}
        return {"modalities": ["text", "image"], "max_reference_images": _image_reference_limit(model_id, entry)}

    def get_setup_schema(self) -> dict[str, Any]:
        return {
            "name": self.display_name,
            "badge": "1-key everything",
            "tag": f"Default: {DEFAULTS['image_gen']} — text-to-image & editing (up to 14 refs); uses OPENROUTER_API_KEY",
            "env_vars": list(_SETUP_SCHEMA_ENV),
        }

    def list_models(self) -> list[dict[str, Any]]:
        default_id = DEFAULTS["image_gen"]
        rows: list[dict[str, Any]] = []
        for entry in fetch_image_catalog():
            mid = entry.get("id")
            if not mid:
                continue
            arch = entry.get("architecture") if isinstance(entry.get("architecture"), dict) else {}
            raw_in = arch.get("input_modalities")
            in_mods = raw_in if isinstance(raw_in, list) else []
            strengths = (
                "Image generation (input modalities unavailable)"
                if not in_mods
                else ("Text + Image editing" if "image" in in_mods else "Text-to-image")
            )
            if mid == default_id:
                strengths = f"★ Default · {strengths}"
            rows.append({"id": mid, "display": entry.get("name") or mid, "strengths": strengths, "input_modalities": in_mods})
        rows.sort(key=lambda r: (0 if r["id"] == default_id else 1, r["id"]))
        return rows or [{"id": default_id, "display": "Google: Nano Banana 2.1", "strengths": "★ Default · Fast image generation & editing (up to 14 reference images)"}]

    def _generate_via_image_api(
        self,
        *,
        base_url: str,
        headers: dict[str, str],
        model_id: str,
        prompt: str,
        exact_ratio: str,
        semantic_aspect: str,
        usable_refs: list[str],
        fail: Any,
    ) -> dict[str, Any]:
        import requests

        payload: dict[str, Any] = {"model": model_id, "prompt": prompt, "aspect_ratio": exact_ratio}
        if usable_refs:
            payload["input_references"] = [{"type": "image_url", "image_url": {"url": u}} for u in usable_refs]
        try:
            resp = requests.post(f"{base_url}/images/generations", headers=headers, json=payload, timeout=180.0)
            if resp.status_code >= 400:
                return fail(f"OpenRouter Image API error (HTTP {resp.status_code}): {resp.text[:300]}")
            items = resp.json().get("data") or []
            if not items:
                return fail(f"OpenRouter Image API returned no image for '{model_id}'.", "empty_response")
            first = items[0]
            if first.get("b64_json"):
                saved = save_b64_image(first["b64_json"], prefix="openrouter_everything")
            elif first.get("url"):
                saved = save_url_image(first["url"], prefix="openrouter_everything")
            else:
                return fail("OpenRouter Image API entry had neither b64_json nor url.", "empty_response")
            return img_success_response(
                image=str(saved), model=model_id, prompt=prompt, aspect_ratio=semantic_aspect,
                provider=self.name, modality="image" if usable_refs else "text",
            )
        except Exception as exc:
            return fail(f"OpenRouter Image API request failed: {exc}")

    def _generate_via_chat_api(
        self,
        *,
        base_url: str,
        headers: dict[str, str],
        model_id: str,
        prompt: str,
        exact_ratio: str,
        semantic_aspect: str,
        usable_refs: list[str],
        fail: Any,
    ) -> dict[str, Any]:
        import requests

        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}] + [
            {"type": "image_url", "image_url": {"url": u}} for u in usable_refs
        ]
        chat_payload: dict[str, Any] = {
            "model": model_id,
            "modalities": ["image", "text"],
            "messages": [{"role": "user", "content": content}],
            "image_config": {"aspect_ratio": exact_ratio},
        }
        try:
            resp = requests.post(f"{base_url}/chat/completions", headers=headers, json=chat_payload, timeout=180.0)
            if resp.status_code >= 400:
                return fail(f"OpenRouter image generation error (HTTP {resp.status_code}): {resp.text[:300]}")
            choices = resp.json().get("choices") or []
            images = ((choices[0].get("message") or {}).get("images") or []) if choices else []
            if not images:
                return fail(f"OpenRouter model '{model_id}' returned no image.", "empty_response")
            img_url = ((images[0].get("image_url") or {}).get("url") or "").strip()
            if not img_url:
                return fail("OpenRouter response image entry was empty.", "empty_response")
            saved = (
                save_b64_image(img_url.split(",", 1)[1] if "," in img_url else "", prefix="openrouter_everything")
                if img_url.startswith("data:")
                else save_url_image(img_url, prefix="openrouter_everything")
            )
            return img_success_response(
                image=str(saved), model=model_id, prompt=prompt, aspect_ratio=semantic_aspect,
                provider=self.name, modality="image" if usable_refs else "text",
            )
        except Exception as exc:
            return fail(f"OpenRouter image generation failed: {exc}")

    def generate(
        self,
        prompt: str,
        aspect_ratio: str = DEFAULT_ASPECT_RATIO,
        *,
        model: str | None = None,
        image_url: str | None = None,
        reference_image_urls: list[str] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        prompt = (prompt or "").strip()
        semantic_aspect = resolve_aspect_ratio(aspect_ratio)
        model_id = get_configured_model("image_gen", explicit=model)

        def fail(msg: str, err_type: str = "api_error") -> dict[str, Any]:
            return img_error_response(error=msg, error_type=err_type, provider=self.name, model=model_id, prompt=prompt, aspect_ratio=semantic_aspect)

        if not prompt:
            return fail("prompt is required", "invalid_request")
        api_key, base_url = resolve_credentials()
        if not api_key:
            return fail("OPENROUTER_API_KEY is not set.", "missing_api_key")

        valid, err_msg, entry = validate_model_for_capability(model_id, "image_gen")
        if not valid:
            return fail(err_msg or f"Model '{model_id}' does not support image generation.", "inadequate_model")

        usable_refs, ref_err, ref_err_type = _collect_validated_image_refs(
            model_id, entry, image_url=image_url, reference_image_urls=reference_image_urls, extra_refs=kwargs.get("reference_images")
        )
        if ref_err:
            return fail(ref_err, ref_err_type)

        endpoints = set((entry or {}).get("endpoints") or [])
        use_chat = "/api/v1/chat/completions" in endpoints or not endpoints
        runner = self._generate_via_chat_api if (use_chat or "/api/v1/images" not in endpoints) else self._generate_via_image_api
        return runner(
            base_url=base_url, headers=build_headers(api_key), model_id=model_id, prompt=prompt,
            exact_ratio=_ASPECT_MAP.get(semantic_aspect, "1:1"), semantic_aspect=semantic_aspect,
            usable_refs=usable_refs, fail=fail,
        )


# ---------------------------------------------------------------------------
# 3. Video Generation Provider
# ---------------------------------------------------------------------------
_TERMINAL_VIDEO_STATUSES = frozenset({"completed", "failed", "cancelled", "canceled", "expired"})
_RES_HEIGHT = {"480p": 480, "540p": 540, "720p": 720, "768p": 768, "1080p": 1080, "1K": 1024, "2K": 1440, "4K": 2160}


def _clamp_nearest(val: Any, supported: list[Any], height_map: dict[str, int] | None = None) -> Any:
    if not supported or val in supported:
        return val
    if height_map is not None:
        target = height_map.get(str(val))
        if target is None:
            return supported[0]
        scored = [(abs(height_map[str(s)] - target), i, s) for i, s in enumerate(supported) if str(s) in height_map]
        return min(scored)[2] if scored else supported[0]
    try:
        return min(supported, key=lambda s: (abs(int(s) - int(val)), s))
    except (TypeError, ValueError):
        return supported[0]


def _build_video_payload(
    *,
    model_id: str,
    prompt: str,
    entry: dict[str, Any],
    aspect_ratio: str,
    resolution: str,
    duration: int | None,
    image_url: str | None,
    reference_image_urls: list[str] | None,
    audio: bool | None,
    seed: int | None,
) -> tuple[dict[str, Any] | None, str | None]:
    payload: dict[str, Any] = {"model": model_id, "prompt": prompt}
    if aspect_ratio:
        sup_ar = list(entry.get("supported_aspect_ratios") or [])
        payload["aspect_ratio"] = aspect_ratio if not sup_ar or aspect_ratio in sup_ar else sup_ar[0]
    if resolution:
        payload["resolution"] = _clamp_nearest(resolution, list(entry.get("supported_resolutions") or []), _RES_HEIGHT)
    if duration:
        payload["duration"] = int(_clamp_nearest(int(duration), list(entry.get("supported_durations") or [])))
    if image_url:
        try:
            payload["frame_images"] = [{"type": "image_url", "image_url": {"url": _load_image_reference(image_url)}, "frame_type": "first_frame"}]
        except (OSError, ValueError) as exc:
            return None, f"Invalid image_url: {exc}"
    if reference_image_urls:
        if len(reference_image_urls) > 3:
            return None, f"Model '{model_id}' accepts at most 3 reference images; received {len(reference_image_urls)}. Remove extra references; none were dropped."
        ref_parts: list[str] = []
        for idx, ref in enumerate(reference_image_urls):
            try:
                ref_parts.append(_load_image_reference(ref))
            except (OSError, ValueError) as exc:
                return None, f"Invalid reference_image_urls[{idx}]: {exc}"
        payload["input_references"] = [{"type": "image_url", "image_url": {"url": u}} for u in ref_parts]
    if audio is not None and entry.get("generate_audio", True):
        payload["generate_audio"] = bool(audio)
    if seed is not None and entry.get("seed", True):
        payload["seed"] = int(seed)
    return payload, None


class OpenRouterEverythingVideoProvider(VideoGenProvider):
    """Video generation via OpenRouter ``/api/v1/videos`` (defaults to ``alibaba/wan-3.0-prime``)."""

    name = PROVIDER_ID
    display_name = f"{DISPLAY_NAME} (Wan 3.0 Prime & 30+ models)"
    _poll_interval_s = 8.0
    _poll_deadline_s = 900.0

    def is_available(self) -> bool:
        return has_credentials()

    def default_model(self) -> str | None:
        return DEFAULTS["video_gen"]

    def get_setup_schema(self) -> dict[str, Any]:
        return {
            "name": self.display_name,
            "badge": "1-key everything",
            "tag": f"Default: {DEFAULTS['video_gen']} (2-30s, 480p/720p/1080p, audio, i2v); uses OPENROUTER_API_KEY",
            "env_vars": list(_SETUP_SCHEMA_ENV),
        }

    def _entry(self, model_id: str) -> dict[str, Any]:
        for e in fetch_video_catalog():
            if e.get("id") == model_id:
                return e
        if model_id == "alibaba/wan-3.0-prime":
            return {
                "id": "alibaba/wan-3.0-prime",
                "name": "Alibaba: Wan 3.0 Prime",
                "supported_resolutions": ["480p", "720p", "1080p"],
                "supported_aspect_ratios": ["16:9", "4:3", "1:1", "3:4", "9:16"],
                "supported_durations": list(range(2, 31)),
                "supported_frame_images": ["first_frame", "last_frame"],
                "generate_audio": True,
                "seed": True,
            }
        return {}

    def capabilities(self) -> dict[str, Any]:
        entry = self._entry(get_configured_model("video_gen"))
        durations = [int(d) for d in (entry.get("supported_durations") or range(2, 31))]
        return {
            "modalities": ["text", "image"],
            "aspect_ratios": list(entry.get("supported_aspect_ratios") or ["16:9", "4:3", "1:1", "3:4", "9:16"]),
            "resolutions": list(entry.get("supported_resolutions") or ["480p", "720p", "1080p"]),
            "min_duration": min(durations) if durations else 2,
            "max_duration": max(durations) if durations else 30,
            "supports_audio": bool(entry.get("generate_audio", True)),
            "supports_seed": bool(entry.get("seed", True)),
            "supports_negative_prompt": False,
            "supports_upscale": False,
            "max_reference_images": 3,
        }

    def list_models(self) -> list[dict[str, Any]]:
        default_id = DEFAULTS["video_gen"]
        rows: list[dict[str, Any]] = []
        for entry in fetch_video_catalog():
            mid = entry.get("id")
            durations = entry.get("supported_durations") or []
            if not mid or not durations:
                continue
            strengths = f"{min(durations)}-{max(durations)}s, {'/'.join(entry.get('supported_resolutions') or ['720p'])}"
            if entry.get("generate_audio"):
                strengths += ", audio"
            if mid == default_id:
                strengths = f"★ Default · {strengths}"
            rows.append({
                "id": mid,
                "display": entry.get("name") or mid,
                "strengths": strengths,
                "modalities": ["text", "image"] if entry.get("supported_frame_images") else ["text"],
                "min_duration": min(durations),
                "max_duration": max(durations),
            })
        rows.sort(key=lambda r: (0 if r["id"] == default_id else 1, r["id"]))
        return rows

    def _poll_video_job(self, session: Any, base_url: str, headers: dict[str, str], job_id: str) -> tuple[str, dict[str, Any]]:
        deadline = time.monotonic() + self._poll_deadline_s
        last_status = "pending"
        job_data: dict[str, Any] = {}
        while True:
            rem = deadline - time.monotonic()
            if rem <= 0:
                return f"timeout:{last_status}", job_data
            r = session.get(f"{base_url}/videos/{job_id}", headers=headers, timeout=min(30.0, rem))
            r.raise_for_status()
            job_data = r.json()
            last_status = str(job_data.get("status") or "").lower()
            if last_status in _TERMINAL_VIDEO_STATUSES:
                return last_status, job_data
            time.sleep(min(self._poll_interval_s, max(0.1, deadline - time.monotonic())))

    def _submit_and_download_video(
        self,
        *,
        base_url: str,
        api_key: str,
        model_id: str,
        prompt: str,
        payload: dict[str, Any],
        image_url: str | None,
        aspect_ratio: str,
        duration: int | None,
        fail: Any,
    ) -> dict[str, Any]:
        import requests

        headers = build_headers(api_key)
        session = requests.Session()
        try:
            sub = session.post(f"{base_url}/videos", headers=headers, json=payload, timeout=60.0)
            if sub.status_code >= 400:
                return fail(f"OpenRouter video submit rejected (HTTP {sub.status_code}): {sub.text[:300]}")
            job_id = str(sub.json().get("id") or "").strip()
            if not job_id:
                return fail("OpenRouter video response did not contain a job id")

            status, job_data = self._poll_video_job(session, base_url, headers, job_id)
            if status.startswith("timeout:"):
                return fail(f"Video job {job_id} timed out after {int(self._poll_deadline_s)}s (status={status.split(':', 1)[1]})", "timeout")
            if status != "completed":
                return fail(f"Video job {job_id} ended with status '{status}': {job_data.get('error')}", "job_failed")

            video_path = str(save_url_video(
                f"{base_url}/videos/{job_id}/content", prefix="openrouter_everything",
                headers=headers, require_video_content_type=True, trusted_origin=True,
            ))
            usage = job_data.get("usage") if isinstance(job_data.get("usage"), dict) else {}
            extra: dict[str, Any] = {"job_id": job_id, **({"cost": usage["cost"]} if usage.get("cost") is not None else {})}
            return vid_success_response(
                video=video_path, model=model_id, prompt=prompt, modality="image" if image_url else "text",
                aspect_ratio=str(payload.get("aspect_ratio") or aspect_ratio),
                duration=int(payload.get("duration") or duration or 5), provider=self.name, extra=extra,
            )
        except Exception as exc:
            return fail(f"OpenRouter video generation failed: {exc}")
        finally:
            session.close()

    def generate(
        self,
        prompt: str,
        *,
        model: str | None = None,
        image_url: str | None = None,
        reference_image_urls: list[str] | None = None,
        duration: int | None = None,
        aspect_ratio: str = "16:9",
        resolution: str = "720p",
        negative_prompt: str | None = None,
        audio: bool | None = None,
        seed: int | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        del negative_prompt, kwargs
        prompt = (prompt or "").strip()
        model_id = get_configured_model("video_gen", explicit=model)

        def fail(msg: str, err_type: str = "api_error") -> dict[str, Any]:
            return vid_error_response(error=msg, error_type=err_type, provider=self.name, model=model_id, prompt=prompt, aspect_ratio=aspect_ratio)

        if not prompt:
            return fail("prompt is required", "invalid_request")
        api_key, base_url = resolve_credentials()
        if not api_key:
            return fail("OPENROUTER_API_KEY is not set.", "missing_credentials")

        valid, err_msg, _ = validate_model_for_capability(model_id, "video_gen")
        if not valid:
            return fail(err_msg or f"Model '{model_id}' cannot be used for video generation.", "inadequate_model")

        payload, payload_err = _build_video_payload(
            model_id=model_id, prompt=prompt, entry=self._entry(model_id), aspect_ratio=aspect_ratio,
            resolution=resolution, duration=duration, image_url=image_url,
            reference_image_urls=reference_image_urls, audio=audio, seed=seed,
        )
        if payload_err or payload is None:
            return fail(payload_err or "Invalid video request.", "invalid_request")

        return self._submit_and_download_video(
            base_url=base_url, api_key=api_key, model_id=model_id, prompt=prompt,
            payload=payload, image_url=image_url, aspect_ratio=aspect_ratio, duration=duration, fail=fail,
        )


# ---------------------------------------------------------------------------
# 4. Text-to-Speech (TTS) Provider
# ---------------------------------------------------------------------------
def _build_tts_payload(
    *,
    model_id: str,
    text: str,
    output_path: str,
    fmt: str,
    voice: str | None,
    speed: float | None,
    entry: dict[str, Any] | None,
) -> dict[str, Any]:
    ext = Path(output_path).suffix.lstrip(".").lower()
    resp_fmt = ext if ext in ("mp3", "wav", "ogg", "opus", "flac", "pcm", "aac") else (fmt or "mp3")
    if resp_fmt == "ogg":
        resp_fmt = "opus"

    payload: dict[str, Any] = {
        "model": model_id,
        "input": text,
        "response_format": resp_fmt if resp_fmt in ("mp3", "wav", "pcm", "opus", "flac") else "mp3",
    }
    resolved_voice = (voice or load_plugin_config().get("tts_voice") or "").strip()
    if resolved_voice == "alloy" and not model_id.startswith("openai/"):
        resolved_voice = ""
    if resolved_voice:
        payload["voice"] = resolved_voice
    elif model_id.startswith("openai/"):
        payload["voice"] = "alloy"
    if speed is not None and speed != 1.0 and "speed" in ((entry or {}).get("supported_parameters") or []):
        payload["speed"] = max(0.25, min(4.0, float(speed)))
    return payload


class OpenRouterEverythingTTSProvider(TTSProvider):
    """Text-to-speech via OpenRouter ``POST /api/v1/audio/speech`` (defaults to ``fish-audio/drama-3``)."""

    name = PROVIDER_ID
    display_name = f"{DISPLAY_NAME} (Fish Audio Drama-3 & 20+ TTS models)"
    voice_compatible = True

    def is_available(self) -> bool:
        return has_credentials()

    def get_setup_schema(self) -> dict[str, Any]:
        return {
            "name": self.display_name,
            "badge": "1-key everything",
            "tag": f"Default: {DEFAULTS['tts']} (expressive inline [emotion] tags, multi-speaker); uses OPENROUTER_API_KEY",
            "env_vars": list(_SETUP_SCHEMA_ENV),
        }

    def list_voices(self) -> list[dict[str, Any]]:
        return [
            {"id": "", "name": "Model Default (Expressive / Auto)", "language": "multilingual"},
            {"id": "alloy", "name": "Alloy (OpenAI TTS)", "language": "multilingual"},
            {"id": "nova", "name": "Nova (OpenAI TTS)", "language": "multilingual"},
        ]

    def synthesize(
        self,
        text: str,
        output_path: str,
        *,
        voice: str | None = None,
        model: str | None = None,
        speed: float | None = None,
        format: str = "mp3",
    ) -> str:
        api_key, base_url = resolve_credentials()
        if not api_key:
            raise ValueError("OPENROUTER_API_KEY is not set. Run `hermes openrouter-everything setup` or set OPENROUTER_API_KEY.")

        model_id = get_configured_model("tts", explicit=model)
        valid, err_msg, entry = validate_model_for_capability(model_id, "tts")
        if not valid:
            raise ValueError(err_msg or f"Model '{model_id}' does not support Text-to-Speech.")

        import requests

        payload = _build_tts_payload(model_id=model_id, text=text, output_path=output_path, fmt=format, voice=voice, speed=speed, entry=entry)
        resp = requests.post(f"{base_url}/audio/speech", headers=build_headers(api_key), json=payload, timeout=90.0)
        if resp.status_code >= 400:
            raise RuntimeError(f"OpenRouter TTS error on '{model_id}' (HTTP {resp.status_code}): {resp.text[:300]}")

        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(resp.content)
        return str(out)


# ---------------------------------------------------------------------------
# 5. Speech-to-Text (STT / Transcription) Provider
# ---------------------------------------------------------------------------
class OpenRouterEverythingSTTProvider(TranscriptionProvider):
    """Speech-to-text via OpenRouter ``POST /api/v1/audio/transcriptions``
    (defaults to ``openai/whisper-large-v3-turbo``)."""

    name = PROVIDER_ID
    display_name = f"{DISPLAY_NAME} (Whisper Large v3 Turbo, Voxtral, Parakeet & 17 STT models)"

    def is_available(self) -> bool:
        return has_credentials()

    def get_config_schema(self) -> dict[str, Any]:
        return {
            "model": {
                "type": "str",
                "default": DEFAULTS["stt"],
                "description": "OpenRouter STT model slug (e.g. openai/whisper-large-v3-turbo, mistralai/voxtral-mini-transcribe-3-0)",
            },
            "language": {
                "type": "str",
                "default": "",
                "description": "Optional ISO-639-1 language code hint",
            },
        }

    def _stt_error(self, error: str, *, error_type: str | None = None) -> dict[str, Any]:
        out: dict[str, Any] = {"success": False, "transcript": "", "error": error, "provider": self.name}
        if error_type:
            out["error_type"] = error_type
        return out

    def _resolve_audio_file(self, file_path: str) -> tuple[Path | None, dict[str, Any] | None]:
        try:
            p = _resolve_local_path(str(file_path or "").strip(), "audio file")
        except (OSError, ValueError) as exc:
            return None, self._stt_error(f"Invalid audio file: {exc}", error_type="invalid_request")
        if not p.is_file():
            return None, self._stt_error(f"Audio file not found: {file_path}", error_type="invalid_request")
        return p, None

    def _upload_transcription(self, p: Path, *, base_url: str, api_key: str, model_id: str, form_data: dict[str, Any]) -> dict[str, Any]:
        import httpx

        try:
            with p.open("rb") as f:
                try:
                    _opened_file_stat(f, "audio file")
                except (OSError, ValueError) as exc:
                    return self._stt_error(f"Invalid audio file: {exc}", error_type="invalid_request")
                resp = httpx.post(
                    f"{base_url}/audio/transcriptions",
                    headers={"Authorization": f"Bearer {api_key}", "HTTP-Referer": "https://tuik.ai", "X-Title": "Tuik Agents"},
                    data=form_data,
                    files={"file": (p.name, f, mimetypes.guess_type(p.name)[0] or "audio/mpeg")},
                    timeout=120.0,
                )
            if resp.status_code >= 400:
                return self._stt_error(f"OpenRouter STT failed on '{model_id}' (HTTP {resp.status_code}): {resp.text[:300]}")
            body = resp.json()
            transcript = re.sub(r"<\|speaker:\d+\|>\s*", "", str(body.get("text") or body.get("transcript") or "")).strip()
            return {"success": True, "transcript": transcript, "model": body.get("model") or model_id, "usage": body.get("usage"), "provider": self.name}
        except Exception as exc:
            return self._stt_error(f"OpenRouter STT request failed: {exc}")

    def transcribe(
        self,
        file_path: str,
        *,
        model: str | None = None,
        language: str | None = None,
        prompt: str | None = None,
    ) -> dict[str, Any]:
        api_key, base_url = resolve_credentials()
        if not api_key:
            return self._stt_error("OPENROUTER_API_KEY is not set.")

        model_id = get_configured_model("stt", explicit=model)
        valid, err_msg, entry = validate_model_for_capability(model_id, "stt")
        if not valid:
            return self._stt_error(err_msg or f"Model '{model_id}' does not support Speech-to-Text transcription.", error_type="inadequate_model")

        p, file_err = self._resolve_audio_file(file_path)
        if file_err is not None or p is None:
            return file_err or self._stt_error("Invalid audio file.", error_type="invalid_request")

        sup_params = set((entry or {}).get("supported_parameters") or [])
        form_data: dict[str, Any] = {"model": model_id}
        if language and ("language" in sup_params or not sup_params):
            form_data["language"] = language
        if prompt and ("prompt" in sup_params or not sup_params):
            form_data["prompt"] = prompt
        return self._upload_transcription(p, base_url=base_url, api_key=api_key, model_id=model_id, form_data=form_data)
