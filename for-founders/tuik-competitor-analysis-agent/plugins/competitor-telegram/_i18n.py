"""29-locale lazy-loaded i18n helper for competitor-telegram."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from functools import lru_cache
import json
import os
from pathlib import Path
from typing import Any

PROFILE_DIR = Path(__file__).resolve().parents[2]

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

def _profile_env_path() -> Path:
    return PROFILE_DIR / ".env"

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


def normalize_lang(raw: str | None, *, default: str = DEFAULT_LANG) -> str:
    """Normalize any locale code or language name into one of the 29 canonical locales."""
    return _match_locale_alias(raw) or default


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
        return ""
    return ""


def get_agent_lang() -> str:
    """Resolve active language from scoped env, process env, or profile .env."""
    try:
        from agent.secret_scope import current_secret_scope, is_multiplex_active

        scope = current_secret_scope()
        scoped = str((scope or {}).get("TUIK_AGENT_LANG") or "").strip()
        if scoped:
            return normalize_lang(scoped)
        multiplex = bool(is_multiplex_active())
    except Exception:
        multiplex = False

    if not multiplex:
        env_val = os.environ.get("TUIK_AGENT_LANG", "").strip()
        if env_val:
            return normalize_lang(env_val)

    file_val = _read_dotenv_lang(_profile_env_path())
    if file_val:
        return normalize_lang(file_val)

    env_val = os.environ.get("TUIK_AGENT_LANG", "").strip()
    return normalize_lang(env_val) if env_val else DEFAULT_LANG


STRINGS: Mapping[str, dict[str, Any]] = _LazyStringsProxy()


def t(key: str, lang: str | None = None, **kwargs: Any) -> str:
    resolved = normalize_lang(lang) if lang else get_agent_lang()
    bucket = _load_locale(resolved)
    val = bucket.get(key)
    if val is None:
        val = _load_locale(DEFAULT_LANG).get(key, "")
    if not isinstance(val, str):
        return str(val)
    return val.format(**kwargs) if kwargs else val


def get_fallback_steps(lang: str | None = None) -> tuple[str, ...]:
    resolved = normalize_lang(lang) if lang else get_agent_lang()
    bucket = _load_locale(resolved)
    steps = bucket.get("fallback_steps") or _load_locale(DEFAULT_LANG)["fallback_steps"]
    return tuple(steps)


def get_tool_phase_label(tool_name: str, lang: str | None = None) -> str | None:
    resolved = normalize_lang(lang) if lang else get_agent_lang()
    bucket = _load_locale(resolved)
    labels = bucket.get("tool_phases") or {}
    if tool_name in labels:
        return str(labels[tool_name])
    fallback = _load_locale(DEFAULT_LANG).get("tool_phases") or {}
    return str(fallback[tool_name]) if tool_name in fallback else None

def get_action_prompt(key: str, lang: str | None = None) -> str:
    resolved = normalize_lang(lang) if lang else get_agent_lang()
    bucket = _load_locale(resolved)
    prompts = bucket.get("action_prompts") or {}
    if key in prompts:
        return str(prompts[key])
    fallback = _load_locale(DEFAULT_LANG).get("action_prompts") or {}
    return str(fallback.get(key, ""))


def get_reply_keyboard_rows(lang: str | None = None) -> list[list[str]]:
    resolved = normalize_lang(lang) if lang else get_agent_lang()
    bucket = _load_locale(resolved)
    rows = bucket.get("reply_keyboard_rows") or _load_locale(DEFAULT_LANG)["reply_keyboard_rows"]
    return [list(row) for row in rows]


@lru_cache(maxsize=1)
def all_reply_kb_map() -> dict[str, str]:
    merged: dict[str, str] = {}
    for loc in _available_locales():
        mapping = _load_locale(loc).get("reply_kb_map")
        if isinstance(mapping, dict):
            for k, v in mapping.items():
                merged[str(k)] = str(v)
    return merged


@lru_cache(maxsize=256)
def all_values(key: str) -> tuple[str, ...]:
    out: list[str] = []
    for loc in _available_locales():
        val = _load_locale(loc).get(key)
        if isinstance(val, str) and val.strip():
            first = val.strip().splitlines()[0].strip()
            if first not in out:
                out.append(first)
    return tuple(out)


def all_markers(key: str) -> tuple[str, ...]:
    return tuple(v.lower() for v in all_values(key))
