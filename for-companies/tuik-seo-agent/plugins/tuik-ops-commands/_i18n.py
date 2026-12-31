"""29-locale lazy-loaded i18n helper for tuik-ops-commands."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from functools import lru_cache
import json
import os
from pathlib import Path
from typing import Any

SUPPORTED_LOCALES: tuple[str, ...] = (
    "en-US",
    "en-GB",
    "es-ES",
    "es-MX",
    "pt-PT",
    "pt-BR",
    "fr-FR",
    "de-DE",
    "it-IT",
    "nl-NL",
    "sv-SE",
    "nb-NO",
    "da-DK",
    "pl-PL",
    "cs-CZ",
    "ro-RO",
    "uk-UA",
    "ru-RU",
    "tr-TR",
    "zh-CN",
    "zh-TW",
    "ja-JP",
    "ko-KR",
    "hi-IN",
    "id-ID",
    "vi-VN",
    "th-TH",
    "ar-SA",
    "he-IL",
)
SUPPORTED_LANGS: tuple[str, ...] = SUPPORTED_LOCALES
DEFAULT_LOCALE = "en-US"
DEFAULT_LANG = "en-US"

_LOCALE_ALIASES: dict[str, str] = {
    # English
    "en": "en-US",
    "en-us": "en-US",
    "us": "en-US",
    "english": "en-US",
    "american": "en-US",
    "american english": "en-US",
    "us english": "en-US",
    "english (us)": "en-US",
    "english (united states)": "en-US",
    "en-gb": "en-GB",
    "en-uk": "en-GB",
    "en-au": "en-GB",
    "en-nz": "en-GB",
    "en-ie": "en-GB",
    "en-za": "en-GB",
    "gb": "en-GB",
    "british": "en-GB",
    "british english": "en-GB",
    "uk english": "en-GB",
    "english (uk)": "en-GB",
    "english (united kingdom)": "en-GB",
    # Spanish
    "es": "es-ES",
    "es-es": "es-ES",
    "spanish": "es-ES",
    "espanol": "es-ES",
    "español": "es-ES",
    "castilian": "es-ES",
    "castellano": "es-ES",
    "spain spanish": "es-ES",
    "spanish (spain)": "es-ES",
    "es-mx": "es-MX",
    "es-419": "es-MX",
    "es-ar": "es-MX",
    "es-co": "es-MX",
    "es-cl": "es-MX",
    "es-pe": "es-MX",
    "es-ve": "es-MX",
    "es-ec": "es-MX",
    "es-uy": "es-MX",
    "es-py": "es-MX",
    "es-bo": "es-MX",
    "es-gt": "es-MX",
    "es-cr": "es-MX",
    "es-pa": "es-MX",
    "es-do": "es-MX",
    "es-sv": "es-MX",
    "es-hn": "es-MX",
    "es-ni": "es-MX",
    "es-cu": "es-MX",
    "es-pr": "es-MX",
    "es-us": "es-MX",
    "mx": "es-MX",
    "latam": "es-MX",
    "mexican spanish": "es-MX",
    "latin american spanish": "es-MX",
    "spanish (mexico)": "es-MX",
    "spanish (mexico / latam)": "es-MX",
    "spanish (latam)": "es-MX",
    "espanol (mexico)": "es-MX",
    "español (méxico)": "es-MX",
    # Portuguese
    "pt": "pt-PT",
    "pt-pt": "pt-PT",
    "portuguese": "pt-PT",
    "portugues": "pt-PT",
    "português": "pt-PT",
    "european portuguese": "pt-PT",
    "portugal portuguese": "pt-PT",
    "portuguese (portugal)": "pt-PT",
    "portugues (portugal)": "pt-PT",
    "português (portugal)": "pt-PT",
    "pt-br": "pt-BR",
    "br": "pt-BR",
    "brazilian": "pt-BR",
    "brazilian portuguese": "pt-BR",
    "portuguese (brazil)": "pt-BR",
    "portugues (brasil)": "pt-BR",
    "português (brasil)": "pt-BR",
    "portugues do brasil": "pt-BR",
    "português do brasil": "pt-BR",
    # French
    "fr": "fr-FR",
    "fr-fr": "fr-FR",
    "fr-ca": "fr-FR",
    "fr-be": "fr-FR",
    "fr-ch": "fr-FR",
    "french": "fr-FR",
    "francais": "fr-FR",
    "français": "fr-FR",
    # German
    "de": "de-DE",
    "de-de": "de-DE",
    "de-at": "de-DE",
    "de-ch": "de-DE",
    "german": "de-DE",
    "deutsch": "de-DE",
    # Italian
    "it": "it-IT",
    "it-it": "it-IT",
    "it-ch": "it-IT",
    "italian": "it-IT",
    "italiano": "it-IT",
    # Dutch
    "nl": "nl-NL",
    "nl-nl": "nl-NL",
    "nl-be": "nl-NL",
    "dutch": "nl-NL",
    "nederlands": "nl-NL",
    "flemish": "nl-NL",
    # Nordic
    "sv": "sv-SE",
    "sv-se": "sv-SE",
    "swedish": "sv-SE",
    "svenska": "sv-SE",
    "nb": "nb-NO",
    "no": "nb-NO",
    "nn": "nb-NO",
    "nb-no": "nb-NO",
    "no-no": "nb-NO",
    "nn-no": "nb-NO",
    "norwegian": "nb-NO",
    "norsk": "nb-NO",
    "bokmal": "nb-NO",
    "bokmål": "nb-NO",
    "da": "da-DK",
    "da-dk": "da-DK",
    "danish": "da-DK",
    "dansk": "da-DK",
    # Central / Eastern Europe
    "pl": "pl-PL",
    "pl-pl": "pl-PL",
    "polish": "pl-PL",
    "polski": "pl-PL",
    "cs": "cs-CZ",
    "cz": "cs-CZ",
    "cs-cz": "cs-CZ",
    "czech": "cs-CZ",
    "cestina": "cs-CZ",
    "čeština": "cs-CZ",
    "ro": "ro-RO",
    "ro-ro": "ro-RO",
    "romanian": "ro-RO",
    "romana": "ro-RO",
    "română": "ro-RO",
    "uk": "uk-UA",
    "ua": "uk-UA",
    "uk-ua": "uk-UA",
    "ukrainian": "uk-UA",
    "українська": "uk-UA",
    "ru": "ru-RU",
    "ru-ru": "ru-RU",
    "russian": "ru-RU",
    "русский": "ru-RU",
    # Turkish
    "tr": "tr-TR",
    "tr-tr": "tr-TR",
    "turkish": "tr-TR",
    "turkce": "tr-TR",
    "türkçe": "tr-TR",
    # East / South / Southeast Asia
    "zh": "zh-CN",
    "zh-cn": "zh-CN",
    "zh-hans": "zh-CN",
    "zh-sg": "zh-CN",
    "cn": "zh-CN",
    "chinese": "zh-CN",
    "mandarin": "zh-CN",
    "simplified chinese": "zh-CN",
    "chinese (simplified)": "zh-CN",
    "中文": "zh-CN",
    "简体中文": "zh-CN",
    "zh-tw": "zh-TW",
    "zh-hant": "zh-TW",
    "zh-hk": "zh-TW",
    "zh-mo": "zh-TW",
    "tw": "zh-TW",
    "traditional chinese": "zh-TW",
    "chinese (traditional)": "zh-TW",
    "繁體中文": "zh-TW",
    "台灣中文": "zh-TW",
    "ja": "ja-JP",
    "jp": "ja-JP",
    "ja-jp": "ja-JP",
    "japanese": "ja-JP",
    "nihongo": "ja-JP",
    "日本語": "ja-JP",
    "ko": "ko-KR",
    "kr": "ko-KR",
    "ko-kr": "ko-KR",
    "korean": "ko-KR",
    "hangul": "ko-KR",
    "한국어": "ko-KR",
    "hi": "hi-IN",
    "hi-in": "hi-IN",
    "hindi": "hi-IN",
    "हिन्दी": "hi-IN",
    "हिंदी": "hi-IN",
    "id": "id-ID",
    "in": "id-ID",
    "id-id": "id-ID",
    "indonesian": "id-ID",
    "bahasa": "id-ID",
    "bahasa indonesia": "id-ID",
    "vi": "vi-VN",
    "vn": "vi-VN",
    "vi-vn": "vi-VN",
    "vietnamese": "vi-VN",
    "tieng viet": "vi-VN",
    "tiếng việt": "vi-VN",
    "th": "th-TH",
    "th-th": "th-TH",
    "thai": "th-TH",
    "ไทย": "th-TH",
    # Middle East (RTL)
    "ar": "ar-SA",
    "ar-sa": "ar-SA",
    "ar-ae": "ar-SA",
    "ar-eg": "ar-SA",
    "ar-ma": "ar-SA",
    "arabic": "ar-SA",
    "العربية": "ar-SA",
    "he": "he-IL",
    "iw": "he-IL",
    "he-il": "he-IL",
    "hebrew": "he-IL",
    "עברית": "he-IL",
}


def _match_locale_alias(raw: str | None) -> str:
    if not raw:
        return ""
    cleaned = " ".join(str(raw).strip().split(".", 1)[0].split("@", 1)[0].replace("_", "-").lower().split())
    if not cleaned:
        return ""
    if cleaned in _LOCALE_ALIASES:
        return _LOCALE_ALIASES[cleaned]
    parts = cleaned.split("-")
    if len(parts) >= 2:
        two = f"{parts[0]}-{parts[1]}"
        if two in _LOCALE_ALIASES:
            return _LOCALE_ALIASES[two]
    return _LOCALE_ALIASES.get(parts[0], "")

_PROFILE_HOME = Path(__file__).resolve().parents[2]
_ENV_FILE = _PROFILE_HOME / ".env"

_LOCALES_DIR = Path(__file__).resolve().parent / "locales"


@lru_cache(maxsize=64)
def _load_locale(lang: str) -> dict[str, Any]:
    path = _LOCALES_DIR / f"{lang}.json"
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, ValueError):
            pass
    if lang != DEFAULT_LOCALE:
        return _load_locale(DEFAULT_LOCALE)
    return {}


def _available_locales() -> tuple[str, ...]:
    found: list[str] = []
    for loc in SUPPORTED_LOCALES:
        if (_LOCALES_DIR / f"{loc}.json").is_file():
            found.append(loc)
    return tuple(found) if found else (DEFAULT_LOCALE,)


class _LazyStringsProxy(Mapping[str, dict[str, Any]]):
    """Backwards-compatible lazy Mapping view for STRINGS[locale]."""

    def __init__(self, *, exclude_private: bool = False) -> None:
        self._exclude_private = exclude_private

    def _bucket(self, key: str) -> dict[str, Any]:
        raw = _load_locale(key)
        if not self._exclude_private:
            return raw
        return {k: v for k, v in raw.items() if not k.startswith("_")}

    def __getitem__(self, key: str) -> dict[str, Any]:
        loc = _match_locale_alias(key) or key
        if loc in SUPPORTED_LOCALES:
            return self._bucket(loc)
        raise KeyError(key)

    def __iter__(self) -> Iterator[str]:
        return iter(_available_locales())

    def __len__(self) -> int:
        return len(_available_locales())

    def __contains__(self, key: object) -> bool:
        if not isinstance(key, str):
            return False
        loc = _match_locale_alias(key) or key
        return loc in SUPPORTED_LOCALES


def normalize_locale(raw: str | None) -> str:
    """Normalize a locale string to one of the 29 canonical locales, or DEFAULT_LOCALE."""
    return _match_locale_alias(raw) or DEFAULT_LOCALE


def _read_dotenv_lang(env_file: Path) -> str:
    if not env_file.is_file():
        return ""
    try:
        for raw in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == "TUIK_AGENT_LANG":
                val = v.strip().strip('"').strip("'")
                if val:
                    return val
    except OSError:
        pass
    return ""


def get_agent_locale(
    profile_home: Path | None = None,
    *,
    explicit: str | None = None,
    fallback: str | None = None,
) -> str:
    """Resolve the active locale from explicit arg, secret scope, env var, profile .env, or fallback."""
    if explicit and str(explicit).strip():
        return normalize_locale(explicit)
    multiplex = False
    try:
        from agent.secret_scope import current_secret_scope, is_multiplex_active

        scope = current_secret_scope()
        scoped = str((scope or {}).get("TUIK_AGENT_LANG") or "").strip()
        if scoped:
            return normalize_locale(scoped)
        multiplex = bool(is_multiplex_active())
    except Exception:
        multiplex = False
    if not multiplex:
        env_val = os.environ.get("TUIK_AGENT_LANG", "").strip()
        if env_val:
            return normalize_locale(env_val)
    env_path = (profile_home / ".env") if profile_home is not None else _ENV_FILE
    file_val = _read_dotenv_lang(env_path)
    if file_val:
        return normalize_locale(file_val)
    if fallback and str(fallback).strip():
        return normalize_locale(fallback)
    return DEFAULT_LOCALE


class _LazyProviderDescriptionsProxy(Mapping[str, dict[str, dict[str, str]]]):
    """Backwards-compatible Mapping view for AGENT_PROVIDER_DESCRIPTIONS[agent][provider][locale]."""

    def _agents(self) -> dict[str, Any]:
        base = _load_locale(DEFAULT_LOCALE).get("_agent_provider_descriptions")
        return base if isinstance(base, dict) else {}

    def __getitem__(self, agent_slug: str) -> dict[str, dict[str, str]]:
        base_provs = self._agents().get(agent_slug)
        if not isinstance(base_provs, dict):
            raise KeyError(agent_slug)
        out: dict[str, dict[str, str]] = {prov: {} for prov in base_provs}
        for loc in _available_locales():
            desc_map = (_load_locale(loc).get("_agent_provider_descriptions") or {}).get(agent_slug) or {}
            for prov in base_provs:
                val = desc_map.get(prov)
                if isinstance(val, str):
                    out[prov][loc] = val
        return out

    def __iter__(self) -> Iterator[str]:
        return iter(self._agents())

    def __len__(self) -> int:
        return len(self._agents())


STRINGS: Mapping[str, dict[str, Any]] = _LazyStringsProxy(exclude_private=True)
AGENT_PROVIDER_DESCRIPTIONS: Mapping[str, dict[str, dict[str, str]]] = _LazyProviderDescriptionsProxy()


def t(key: str, lang: str | None = None, *, fallback_lang: str | None = None, **kwargs: Any) -> str:
    """Translate a key in the active (or explicit) locale."""
    locale = get_agent_locale(explicit=lang, fallback=fallback_lang)
    table = _load_locale(locale)
    template = table.get(key) or _load_locale(DEFAULT_LOCALE).get(key) or key
    return template.format(**kwargs) if kwargs else template


def provider_description(
    agent_slug: str,
    provider_key: str,
    lang: str | None = None,
    *,
    fallback_lang: str | None = None,
) -> str:
    """Return an accurate localized provider description tailored to `agent_slug`."""
    locale = get_agent_locale(explicit=lang, fallback=fallback_lang)
    loc_desc = (_load_locale(locale).get("_agent_provider_descriptions") or {}).get(agent_slug) or {}
    if provider_key in loc_desc and isinstance(loc_desc[provider_key], str):
        return loc_desc[provider_key]
    base_desc = (_load_locale(DEFAULT_LOCALE).get("_agent_provider_descriptions") or {}).get(agent_slug) or {}
    if provider_key in base_desc and isinstance(base_desc[provider_key], str):
        return base_desc[provider_key]
    return t(f"desc_{provider_key}", lang=locale)


@lru_cache(maxsize=256)
def all_variants(key: str) -> tuple[str, ...]:
    """Return every localized string for `key` across all available locales."""
    out: list[str] = []
    for loc in _available_locales():
        val = _load_locale(loc).get(key)
        if isinstance(val, str) and val and val not in out:
            out.append(val)
    return tuple(out)
