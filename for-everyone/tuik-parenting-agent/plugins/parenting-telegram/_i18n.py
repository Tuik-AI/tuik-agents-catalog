"""29-locale lazy-loaded Telegram UI copy for Parenting Agent."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from functools import lru_cache
import json
from pathlib import Path
from typing import Any

from . import _constants  # noqa: F401

import parenting_store as store

BLW_WEB_URL = "https://blw.kareninatech.com/"
MILKDROP_WEB_URL = "https://drop.kareninatech.com/"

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

_SUPPORTED = set(SUPPORTED_LOCALES) | {"en", "es", "pt", "fr", "de", "it", "nl"}
_CORE_LOCALE_MAP = {loc: loc for loc in SUPPORTED_LOCALES}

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


def normalize_lang(raw: str | None) -> str:
    """Normalize a locale/language string to a canonical 29-locale tag, or '' if unrecognized.

    Preserves legacy parenting family_state.json convention where bare 'pt' meant Brazilian
    Portuguese (pt-BR), while explicit 'pt-PT' maps to European Portuguese.
    """
    if not raw:
        return ""
    cleaned = " ".join(str(raw).strip().split(".", 1)[0].split("@", 1)[0].replace("_", "-").lower().split())
    if not cleaned:
        return ""
    if cleaned == "pt":
        return "pt-BR"
    return _match_locale_alias(cleaned)


def default_env_lang() -> str:
    """Read TUIK_AGENT_LANG from env/.env, returning canonical locale or ''."""
    raw = store.get_env_var("TUIK_AGENT_LANG")
    if not raw:
        return ""
    low = raw.strip().replace("_", "-").lower()
    if low in {"pt", "pt-pt"}:
        return "pt-PT"
    return _match_locale_alias(raw)


def resolve_lang(hint: str = "") -> str:
    saved = normalize_lang((store.load_family_state().get("parent") or {}).get("language"))
    if saved:
        return saved
    env_lang = default_env_lang()
    if env_lang and env_lang != DEFAULT_LOCALE:
        return env_lang
    guessed = normalize_lang(hint)
    if guessed:
        return guessed
    return env_lang or DEFAULT_LOCALE


def locale_tag(lang: str = "") -> str:
    resolved = normalize_lang(lang) or resolve_lang()
    return resolved if resolved in SUPPORTED_LOCALES else DEFAULT_LOCALE


def extract_telegram_lang(event: Any) -> str:
    if event is None:
        return ""
    raw_msg = getattr(event, "raw_message", None)
    user = getattr(raw_msg, "from_user", None)
    code = getattr(user, "language_code", None)
    if code:
        return normalize_lang(str(code))
    source = getattr(event, "source", None)
    src_lang = getattr(source, "language_code", None)
    return normalize_lang(str(src_lang or ""))


class _LazySubtableProxy(Mapping[str, Any]):
    def __init__(self, field: str, *, as_tuple: bool = False) -> None:
        self._field = field
        self._as_tuple = as_tuple

    def __getitem__(self, key: str) -> Any:
        loc = normalize_lang(key) or _match_locale_alias(key) or key
        if loc not in SUPPORTED_LOCALES:
            raise KeyError(key)
        val = _load_locale(loc).get(self._field) or _load_locale(DEFAULT_LOCALE).get(self._field)
        if self._as_tuple and isinstance(val, list):
            return tuple(val)
        return val

    def __iter__(self) -> Iterator[str]:
        return iter(_available_locales())

    def __len__(self) -> int:
        return len(_available_locales())


class _ParentingStringsProxy(_LazyStringsProxy):
    def __getitem__(self, key: str) -> dict[str, Any]:
        loc = normalize_lang(key) or _match_locale_alias(key) or key
        if loc in SUPPORTED_LOCALES:
            return self._bucket(loc)
        raise KeyError(key)


STRINGS: Mapping[str, dict[str, Any]] = _ParentingStringsProxy(exclude_private=True)
STATUS_STEPS_BY_LANG: Mapping[str, tuple[str, ...]] = _LazySubtableProxy("_status_steps", as_tuple=True)
TOOL_LABELS_BY_LANG: Mapping[str, dict[str, str]] = _LazySubtableProxy("_tool_labels")


def status_steps(lang: str = "") -> tuple[str, ...]:
    loc = normalize_lang(lang) or resolve_lang()
    steps = _load_locale(loc).get("_status_steps") or _load_locale(DEFAULT_LOCALE).get("_status_steps") or ()
    return tuple(steps)


def tool_phase_label(tool_name: str, lang: str = "") -> str:
    loc = normalize_lang(lang) or resolve_lang()
    bucket = _load_locale(loc).get("_tool_labels") or {}
    if tool_name in bucket:
        return str(bucket[tool_name])
    fallback = _load_locale(DEFAULT_LOCALE).get("_tool_labels") or {}
    return str(fallback.get(tool_name, ""))


def t(key: str, lang: str = "") -> str:
    loc = normalize_lang(lang) or resolve_lang()
    bucket = _load_locale(loc)
    val = bucket.get(key)
    if isinstance(val, str) and val:
        return val
    base = _load_locale(DEFAULT_LOCALE).get(key, "")
    return str(base) if base else ""


@lru_cache(maxsize=256)
def all_markers_for(key: str) -> tuple[str, ...]:
    vals: list[str] = []
    for loc in _available_locales():
        raw = _load_locale(loc).get(key, "")
        if not isinstance(raw, str):
            continue
        v = raw.strip().lower()
        if v:
            first_line = v.splitlines()[0].strip()
            if first_line and first_line not in vals:
                vals.append(first_line)
    return tuple(vals)
