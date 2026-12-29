"""openrouter-everything — chat/model provider identity for the openrouter-everything plugin.

The capability plugin (web search/fetch, image, video, TTS, STT) lives at
$HERMES_HOME/plugins/openrouter-everything/. This profile gives the same
OpenRouter account a *provider name* so the main chat model can run under it:
``hermes config set model.provider openrouter-everything``.

Wire behaviour is inherited from Hermes' own OpenRouter profile (reasoning
clamping, sticky session_id routing, endpoint pins, Grok cache header) — nothing
is re-implemented here, so `hermes update` improvements reach this provider too.
Only identity + the default model differ: the default comes from the plugin's
own `openrouter_everything.text` setting in config.yaml.
"""

from __future__ import annotations

import importlib.util
import logging
import os
from pathlib import Path
from typing import Any

from providers import register_provider
from providers.base import ProviderProfile

logger = logging.getLogger(__name__)

_PROVIDER_NAME = "openrouter-everything"
_BASE_URL_DEFAULT = "https://openrouter.ai/api/v1"
_TEXT_FALLBACK = "deepseek/deepseek-v4.1-flash-1214"


def _install_root() -> Path | None:
    """Locate the Hermes install root from providers.base's location."""
    try:
        import providers.base as _base

        return Path(_base.__file__).resolve().parents[1]
    except Exception:  # pragma: no cover - defensive
        return None


def _bundled_openrouter_class() -> type[ProviderProfile] | None:
    """Import the bundled OpenRouter profile class without re-registering it.

    Importing the module runs its own ``register_provider(openrouter)`` side
    effect, which is harmless (same profile the loader would register anyway).
    """
    root = _install_root()
    if root is None:
        return None
    path = root / "plugins" / "model-providers" / "openrouter" / "__init__.py"
    if not path.is_file():
        logger.warning("openrouter-everything: bundled openrouter profile not found at %s", path)
        return None
    try:
        spec = importlib.util.spec_from_file_location("_oe_bundled_openrouter_profile", path)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return getattr(module, "OpenRouterProfile", None)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("openrouter-everything: could not load bundled OpenRouter profile (%s)", exc)
        return None


def _capability_plugin_catalog():
    """Import the capability plugin's catalog module (single source of truth for models).

    Its ``get_configured_model('text')`` already resolves env → config.yaml →
    DEFAULTS, so this profile never invents a second settings path.
    """
    home = None
    for parent in Path(__file__).resolve().parents:
        if (parent / "plugins" / "openrouter-everything" / "catalog.py").is_file():
            home = parent
            break
        if parent.name in {".hermes", "profiles"} and parent.is_dir():
            home = parent if parent.name == ".hermes" else parent.parent
    if home is None:
        return None
    path = home / "plugins" / "openrouter-everything" / "catalog.py"
    if not path.is_file():
        return None
    try:
        spec = importlib.util.spec_from_file_location("_oe_plugin_catalog", path)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("openrouter-everything: plugin catalog import failed (%s)", exc)
        return None


def _plugin_text_model() -> str:
    """The plugin's configured text model — same resolver the capability plugin uses."""
    catalog = _capability_plugin_catalog()
    if catalog is not None:
        try:
            model = str(catalog.get_configured_model("text") or "").strip()
            if model:
                return model
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("openrouter-everything: get_configured_model('text') failed (%s)", exc)
    env = (os.environ.get("OPENROUTER_TEXT_MODEL") or "").strip()
    return env or _TEXT_FALLBACK


def _base_url() -> str:
    return (os.environ.get("OPENROUTER_BASE_URL") or _BASE_URL_DEFAULT).rstrip("/")


def _build_profile() -> ProviderProfile:
    text_model = _plugin_text_model()
    bundled = _bundled_openrouter_class()
    base_cls = bundled if bundled is not None else ProviderProfile

    class OpenRouterEverythingProfile(base_cls):  # type: ignore[misc, valid-type]
        """OpenRouter wire behaviour, separate provider identity."""

        def build_extra_body(self, **context: Any) -> dict[str, Any]:
            try:
                return super().build_extra_body(**context)
            except Exception:  # pragma: no cover - never break a request on decoration
                return {}

    return OpenRouterEverythingProfile(
        name=_PROVIDER_NAME,
        aliases=(),
        display_name="OpenRouter (everything plugin)",
        description="OpenRouter via the openrouter-everything plugin — one key for chat, web, media",
        signup_url="https://openrouter.ai/keys",
        env_vars=("OPENROUTER_API_KEY", "OPENROUTER_BASE_URL", "OPENROUTER_TEXT_MODEL"),
        base_url=_base_url(),
        models_url=f"{_base_url()}/models",
        fallback_models=tuple(dict.fromkeys((
            text_model,
            "anthropic/claude-haiku-5.5",
            "anthropic/claude-sonnet-4.6",
            "openai/gpt-5.4",
            "deepseek/deepseek-chat",
            "google/gemini-3.8-flash",
            "qwen/qwen3-plus",
        ))),
        default_aux_model=text_model,
    )


register_provider(_build_profile())