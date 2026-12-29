"""29-locale lazy-loaded Telegram UX localization for Upwork Agent (plus Tier-2 custom fallback)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from functools import lru_cache
import json
import os
from pathlib import Path
import re
from typing import Any

PROFILE_DIR = Path(__file__).resolve().parents[2]
_ENV_FILE = PROFILE_DIR / ".env"
_LOCALES_DIR = Path(__file__).resolve().parent / "locales"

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

_LANG_HINTS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("pt-PT", re.compile(r"\b(?:olá|proposta|propostas|perfil|clientes|lembretes|obrigado|obrigada|relatório)\b", re.IGNORECASE)),
    ("es-ES", re.compile(r"\b(?:hola|propuesta|propuestas|perfil|clientes|recordatorios|gracias|informe|reporte)\b", re.IGNORECASE)),
    ("fr-FR", re.compile(r"\b(?:bonjour|salut|proposition|propositions|profil|clients|rappels|merci|rapport)\b", re.IGNORECASE)),
    ("de-DE", re.compile(r"\b(?:hallo|angebot|angebote|profil|kunden|erinnerungen|danke|bericht)\b", re.IGNORECASE)),
    ("ko-KR", re.compile(r"[\uac00-\ud7af]")),
    ("ja-JP", re.compile(r"[\u3040-\u30ff]")),
    ("hi-IN", re.compile(r"[\u0900-\u097f]")),
    ("th-TH", re.compile(r"[\u0e00-\u0e7f]")),
    ("ar-SA", re.compile(r"[\u0600-\u06ff]")),
    ("he-IL", re.compile(r"[\u0590-\u05ff]")),
)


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


def _clean_tier2_custom(raw: str | None) -> str:
    """Validate a Tier-2 custom language name (e.g. Greek, Finnish, Catalan)."""
    if not raw:
        return ""
    cleaned = " ".join(str(raw).strip().split())
    if not cleaned or len(cleaned) > 60:
        return ""
    if cleaned.isdigit() or any(ch in cleaned for ch in ("\n", "\r", "=", '"', "'", "\x00")):
        return ""
    if not any(ch.isalpha() for ch in cleaned):
        return ""
    return cleaned


def is_tier1_locale(raw: str | None) -> bool:
    return bool(_match_locale_alias(raw))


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
    """Normalize any locale code or alias to one of the 29 canonical locales, or en-US for Tier-2."""
    return _match_locale_alias(raw) or DEFAULT_LOCALE


def normalize_lang(raw: str | None) -> str:
    """Return matched canonical locale or empty string if unrecognized (used for chat hints)."""
    return _match_locale_alias(raw)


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


def get_raw_configured_lang(profile_home: Path | None = None) -> str:
    """Return raw TUIK_AGENT_LANG (may be a Tier-1 locale or Tier-2 custom language name)."""
    multiplex = False
    try:
        from agent.secret_scope import current_secret_scope, is_multiplex_active

        scope = current_secret_scope()
        scoped = str((scope or {}).get("TUIK_AGENT_LANG") or "").strip()
        if scoped:
            return scoped
        multiplex = bool(is_multiplex_active())
    except Exception:
        multiplex = False
    if not multiplex:
        env_val = os.environ.get("TUIK_AGENT_LANG", "").strip()
        if env_val:
            return env_val
    env_path = (profile_home / ".env") if profile_home is not None else _ENV_FILE
    return _read_dotenv_lang(env_path)


def get_tier2_custom_lang(profile_home: Path | None = None) -> str:
    """Return cleaned custom language name if configured to a Tier-2 language (not in 29 locales)."""
    raw = get_raw_configured_lang(profile_home)
    if not raw or is_tier1_locale(raw):
        return ""
    return _clean_tier2_custom(raw)


def get_agent_locale(
    profile_home: Path | None = None,
    *,
    explicit: str | None = None,
    fallback: str | None = None,
) -> str:
    """Resolve active UI locale (explicit -> configured TUIK_AGENT_LANG -> fallback -> en-US).

    Tier-2 custom languages (e.g. 'Greek') safely fall back to en-US for static UI strings while
    the assistant converses fluently in the Tier-2 language.
    """
    if explicit and str(explicit).strip():
        matched = _match_locale_alias(explicit)
        if matched:
            return matched
    configured = get_raw_configured_lang(profile_home)
    if configured:
        return _match_locale_alias(configured) or DEFAULT_LOCALE
    if fallback and str(fallback).strip():
        matched_fb = _match_locale_alias(fallback)
        if matched_fb:
            return matched_fb
    return DEFAULT_LOCALE


def resolve_lang(override: str = "") -> str:
    return get_agent_locale(explicit=override)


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


def detect_chat_lang(text: str) -> str:
    sample = (text or "").strip()
    if not sample or sample.startswith("/"):
        return ""
    env_loc = normalize_lang(get_raw_configured_lang())
    for locale, pattern in _LANG_HINTS:
        if pattern.search(sample):
            if env_loc and env_loc.split("-", 1)[0] == locale.split("-", 1)[0]:
                return env_loc
            return locale
    return ""


STRINGS: Mapping[str, dict[str, Any]] = _LazyStringsProxy(exclude_private=True)


def t(key: str, lang: str | None = None, *, fallback_lang: str | None = None, **kwargs: Any) -> str:
    """Translate a key in the active (or explicit) locale."""
    locale = get_agent_locale(explicit=lang, fallback=fallback_lang)
    table = _load_locale(locale)
    template = table.get(key)
    if not isinstance(template, str) or not template:
        template = _load_locale(DEFAULT_LOCALE).get(key)
    if not isinstance(template, str) or not template:
        return key
    return template.format(**kwargs) if kwargs else template


def status_steps(lang: str | None = None) -> tuple[str, ...]:
    locale = get_agent_locale(explicit=lang)
    steps = _load_locale(locale).get("_status_steps") or _load_locale(DEFAULT_LOCALE).get("_status_steps") or ()
    return tuple(str(s) for s in steps)


def _canonical_tool_for_label(tool_name: str) -> str:
    name = (tool_name or "").strip()
    for prefix in ("mcp__upwork__upwork__", "mcp_upwork_upwork__", "mcp__upwork__"):
        if name.startswith(prefix) and not name.endswith(("_resources", "_resource")):
            return "upwork__" + name[len(prefix):]
    return name


def tool_phase_label(tool_name: str, lang: str | None = None) -> str:
    """Return localized emoji phase label for a tool name, or empty string if unmapped."""
    canon = _canonical_tool_for_label(tool_name)
    locale = get_agent_locale(explicit=lang)
    bucket = _load_locale(locale).get("_tool_labels") or {}
    if canon in bucket:
        return str(bucket[canon])
    if tool_name in bucket:
        return str(bucket[tool_name])
    fallback = _load_locale(DEFAULT_LOCALE).get("_tool_labels") or {}
    if canon in fallback:
        return str(fallback[canon])
    return str(fallback.get(tool_name, ""))


@lru_cache(maxsize=256)
def all_prefixes(key: str) -> tuple[str, ...]:
    out: list[str] = []
    for loc in _available_locales():
        val = _load_locale(loc).get(key)
        if isinstance(val, str) and val.strip():
            first = val.strip().splitlines()[0].strip()
            if first and first not in out:
                out.append(first)
    return tuple(out)


@lru_cache(maxsize=256)
def all_variants(key: str) -> tuple[str, ...]:
    out: list[str] = []
    for loc in _available_locales():
        val = _load_locale(loc).get(key)
        if isinstance(val, str) and val and val not in out:
            out.append(val)
    return tuple(out)
