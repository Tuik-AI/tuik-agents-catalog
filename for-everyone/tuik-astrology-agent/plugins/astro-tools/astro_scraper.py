"""Fast parallel cached scraper across 16 verified global astrology sources."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from html import unescape
import logging
import re
from typing import Any
from urllib.parse import urlparse
import urllib.request
import xml.etree.ElementTree as ET

logger = logging.getLogger(__name__)

try:
    from bs4 import BeautifulSoup  # type: ignore[import-not-found]
except ImportError:
    BeautifulSoup = None  # type: ignore[assignment]

from astro_constants import normalize_sign, strip_accents
import astro_store as store

USER_AGENT = "Mozilla/5.0 (compatible; CelesteAstroBot/1.0; +https://tuik.ai)"
DEFAULT_TIMEOUT_S = 6.0
DEFAULT_TTL_S = 7200.0  # 2-hour cache for fast repeat queries

RSS_SOURCES: dict[str, dict[str, str]] = {
    "astrostyle": {"name": "Astrostyle (The Astro Twins)", "url": "https://astrostyle.com/feed/", "lang": "en", "focus": "horoscopes, transits, trends"},
    "astrology_king": {"name": "Astrology King", "url": "https://astrologyking.com/feed/", "lang": "en", "focus": "exact transits, eclipses, lunar cycles"},
    "cafe_astrology": {"name": "Cafe Astrology", "url": "https://cafeastrology.com/feed", "lang": "en", "focus": "daily horoscopes, aspects, interpretations"},
    "astro_butterfly": {"name": "Astro Butterfly", "url": "https://astrobutterfly.com/feed/", "lang": "en", "focus": "deep transits and yearly forecasts"},
    "darkstar": {"name": "Darkstar Astrology", "url": "https://darkstarastrology.com/feed/", "lang": "en", "focus": "fixed stars, lunations, forecasts"},
    "forever_conscious": {"name": "Forever Conscious", "url": "https://foreverconscious.com/feed", "lang": "en", "focus": "lunar cycles, eclipses, monthly energy"},
    "astrology_podcast": {"name": "The Astrology Podcast", "url": "https://theastrologypodcast.com/feed/", "lang": "en", "focus": "monthly and yearly forecasts, Hellenistic astrology"},
    "elsaelsa": {"name": "ElsaElsa", "url": "https://www.elsaelsa.com/feed/", "lang": "en", "focus": "astrology news and current transits"},
}

HTML_SOURCES: dict[str, dict[str, str]] = {
    "astro_com": {"name": "Astrodienst (Astro.com)", "url": "https://www.astro.com/horoscope", "lang": "en/pt", "focus": "ephemeris and chart reference"},
    "astro_seek_transits": {"name": "Astro-Seek Current Transits", "url": "https://horoscopes.astro-seek.com/current-planets-astrology-transits-planetary-positions", "lang": "en", "focus": "current planetary positions and transits"},
    "astrologyzone": {"name": "AstrologyZone (Susan Miller)", "url": "https://www.astrologyzone.com/", "lang": "en", "focus": "monthly forecasts and astrology notes"},
    "astrology_com": {"name": "Astrology.com", "url": "https://www.astrology.com/us/horoscope/index-daily.aspx", "lang": "en", "focus": "daily horoscopes across all 12 signs"},
    "sapo_astral": {"name": "SAPO Lifestyle Astral", "url": "https://lifestyle.sapo.pt/astral", "lang": "pt-PT", "focus": "Portuguese horoscopes and astrology articles"},
    "astro_seek_pt": {"name": "Astro-Seek Portuguese", "url": "https://pt.astro-seek.com/", "lang": "pt", "focus": "ephemeris tools in Portuguese"},
    "astrologia_pt": {"name": "Astrologia-PT", "url": "https://www.astrologia-pt.com/", "lang": "pt-PT", "focus": "signs, charts, and symbolism in Portuguese"},
    "meu_mapa_astral": {"name": "Meu Mapa Astral", "url": "https://meumapaastral.pt/", "lang": "pt-PT", "focus": "Portuguese astrology articles"},
}

_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_STYLE_RE = re.compile(r"(?is)<(?:script|style|nav|footer|header|aside|form|noscript)\b[^>]*>.*?</(?:script|style|nav|footer|header|aside|form|noscript)>")
_WS_RE = re.compile(r"\s+")

_TIMEFRAME_MAP = {
    "daily": "daily",
    "diario": "daily",
    "weekly": "weekly",
    "semanal": "weekly",
    "monthly": "monthly",
    "mensal": "monthly",
    "yearly": "yearly",
    "annual": "yearly",
    "anual": "yearly",
}


def _clean_html(raw: str, max_len: int = 320) -> str:
    txt = unescape(_TAG_RE.sub(" ", raw or ""))
    txt = _WS_RE.sub(" ", txt).strip()
    return txt[:max_len]


def _http_get(url: str, timeout: float = DEFAULT_TIMEOUT_S, max_bytes: int = 180_000) -> str:
    if urlparse(url).scheme not in {"http", "https"}:
        raise ValueError(f"Unsupported URL scheme: {url}")
    req = urllib.request.Request(  # noqa: S310
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9,pt;q=0.7",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310  # nosec B310
        return resp.read(max_bytes).decode("utf-8", errors="replace")


def _parse_rss(xml_text: str, source_name: str, source_key: str, limit: int = 5) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    if re.search(r"<!(?:DOCTYPE|ENTITY)\b", xml_text or "", re.IGNORECASE):
        logger.debug("Skipping XML feed %s containing DOCTYPE/ENTITY declaration", source_key)
        return items
    try:
        root = ET.fromstring(xml_text.encode(errors="ignore"))  # noqa: S314  # nosec B314
    except Exception:
        return items

    nodes = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
    for node in nodes[:limit]:
        title = ""
        link = ""
        pub = ""
        desc = ""
        for child in node:
            tag = child.tag.rsplit("}", 1)[-1].lower()
            text_val = (child.text or "").strip()
            if tag == "title" and not title:
                title = _clean_html(text_val, 140)
            elif tag == "link" and not link:
                link = text_val or str(child.attrib.get("href") or "").strip()
            elif tag in ("pubdate", "published", "updated") and not pub:
                pub = text_val[:32]
            elif tag in ("description", "summary", "encoded") and not desc:
                desc = _clean_html(text_val, 280)
        if title:
            items.append(
                {
                    "source": source_name,
                    "source_key": source_key,
                    "title": title,
                    "date": pub,
                    "summary": desc,
                    "url": link,
                }
            )
    return items


def _fetch_sapo_headlines(limit: int = 6) -> list[dict[str, str]]:
    if BeautifulSoup is None:
        return []
    items: list[dict[str, str]] = []
    try:
        html = _http_get(HTML_SOURCES["sapo_astral"]["url"], timeout=6.0)
        soup = BeautifulSoup(html, "html.parser")
        seen_urls: set[str] = set()
        for a in soup.find_all("a", href=True):
            href = str(a["href"]).strip()
            if "/artigo/" not in href and "/astral/" not in href and "/signos/" not in href:
                continue
            full_url = href if href.startswith("http") else f"https://sapo.pt{href}"
            if full_url in seen_urls:
                continue
            title = _WS_RE.sub(" ", a.get_text(" ", strip=True)).strip()
            if len(title) < 20 or len(title) > 150:
                continue
            seen_urls.add(full_url)
            items.append(
                {
                    "source": "SAPO Lifestyle Astral",
                    "source_key": "sapo_astral",
                    "title": title,
                    "date": "current",
                    "summary": "",
                    "url": full_url,
                }
            )
            if len(items) >= limit:
                break
    except Exception as exc:
        logger.debug("SAPO Astral scrape failed: %s", exc)
    return items


def fetch_cosmic_news(
    *,
    topic: str = "",
    max_items: int = 12,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Fetch fresh cosmic news and transit articles in parallel across verified RSS sources."""
    cache_key = "cosmic_news_all_v2"
    all_items: list[dict[str, str]] | None = None
    cache_hit = False

    if not force_refresh:
        cached = store.get_source_cache(cache_key, ttl_seconds=DEFAULT_TTL_S)
        if isinstance(cached, list) and cached:
            all_items = cached
            cache_hit = True

    if all_items is None:
        all_items = []
        failed: list[str] = []

        def _worker(key: str, meta: dict[str, str]) -> list[dict[str, str]]:
            xml_txt = _http_get(meta["url"], timeout=DEFAULT_TIMEOUT_S)
            return _parse_rss(xml_txt, meta["name"], key, limit=4)

        with ThreadPoolExecutor(max_workers=9) as pool:
            futs = {pool.submit(_worker, k, m): k for k, m in RSS_SOURCES.items()}
            sapo_fut = pool.submit(_fetch_sapo_headlines, 6)
            for fut in as_completed(futs):
                key = futs[fut]
                try:
                    all_items.extend(fut.result())
                except Exception:
                    failed.append(key)
            try:
                all_items.extend(sapo_fut.result())
            except Exception:
                failed.append("sapo_astral")

        if all_items:
            store.set_source_cache(cache_key, all_items)

    filtered = list(all_items)
    if topic.strip():
        q_tokens = [t for t in strip_accents(topic).split() if len(t) >= 3]
        if q_tokens:
            def _score(item: dict[str, str]) -> int:
                blob = strip_accents(f"{item.get('title', '')} {item.get('summary', '')} {item.get('source', '')}")
                return sum(2 if tok in blob else 0 for tok in q_tokens)

            scored = [(item, _score(item)) for item in filtered]
            matched = [item for item, sc in sorted(scored, key=lambda x: x[1], reverse=True) if sc > 0]
            if matched:
                filtered = matched

    return {
        "cache_hit": cache_hit,
        "topic": topic or "general",
        "total_cached_items": len(all_items),
        "sources_consulted": len(RSS_SOURCES) + 1,
        "items": filtered[: max(1, min(20, int(max_items)))],
    }


def _extract_main_text(html: str, max_chars: int = 1200) -> str:
    if BeautifulSoup is None:
        stripped = _SCRIPT_STYLE_RE.sub(" ", html or "")
        return _clean_html(stripped, max_len=max_chars)
    soup = BeautifulSoup(html, "html.parser")
    for bad in soup(["script", "style", "nav", "footer", "header", "aside", "form", "noscript"]):
        bad.decompose()
    paragraphs = [
        _WS_RE.sub(" ", p.get_text(" ", strip=True)).strip()
        for p in soup.find_all("p")
    ]
    good = [p for p in paragraphs if len(p) >= 45 and "cookie" not in p.lower() and "subscribe" not in p.lower()]
    joined = "\n".join(good[:6])
    if len(joined) < 120:
        joined = _WS_RE.sub(" ", soup.get_text(" ", strip=True)).strip()
    return joined[:max_chars]


def fetch_sign_horoscope(sign_raw: str, *, timeframe: str = "daily", force_refresh: bool = False) -> dict[str, Any]:
    """Fetch fresh horoscope notes for ANY of the 12 signs from multiple fast sources in parallel."""
    sign = normalize_sign(sign_raw)
    if not sign:
        return {"error": f"Zodiac sign '{sign_raw}' not recognized. Use any of the 12 signs (e.g., Aries, Taurus, Gemini, Libra)."}

    tf = _TIMEFRAME_MAP.get(strip_accents(timeframe or "daily"), "daily")
    cache_key = f"sign_horo_{sign['slug_en']}_{tf}_v2"
    if not force_refresh:
        cached = store.get_source_cache(cache_key, ttl_seconds=DEFAULT_TTL_S)
        if isinstance(cached, dict) and cached.get("extracts"):
            cached["cache_hit"] = True
            return cached

    slug_en = sign["slug_en"]
    slug_sapo = sign["slug_sapo"]

    targets: list[tuple[str, str]] = [
        ("Astrology.com", f"https://www.astrology.com/horoscope/daily/{slug_en}.html" if tf == "daily" else f"https://www.astrology.com/horoscope/weekly-overview/{slug_en}.html"),
        ("Astrostyle (The Astro Twins)", f"https://astrostyle.com/horoscopes/{'daily' if tf == 'daily' else 'weekly' if tf == 'weekly' else 'monthly'}/{slug_en}/"),
        ("Cafe Astrology", f"https://cafeastrology.com/{slug_en}dailyhoroscope.html"),
        ("SAPO Astral", f"https://sapo.pt/cultura-lifestyle/signos/paulo-cardoso/{slug_sapo}"),
    ]
    if tf in {"monthly", "yearly"}:
        targets.append(("AstrologyZone (Susan Miller)", f"https://www.astrologyzone.com/forecasts/{slug_en}-horoscope/"))

    extracts: list[dict[str, str]] = []

    def _pull(label: str, url: str) -> dict[str, str] | None:
        try:
            html = _http_get(url, timeout=DEFAULT_TIMEOUT_S)
            txt = _extract_main_text(html, max_chars=950)
            if len(txt) >= 80:
                return {"source": label, "url": url, "excerpt": txt}
        except Exception:
            return None
        return None

    with ThreadPoolExecutor(max_workers=len(targets)) as pool:
        futs = [pool.submit(_pull, lbl, u) for lbl, u in targets]
        for fut in as_completed(futs):
            res = fut.result()
            if res:
                extracts.append(res)

    payload = {
        "cache_hit": False,
        "sign": sign["en"],
        "sign_pt": sign["pt"],
        "glyph": sign["glyph"],
        "element": sign["element"],
        "modality": sign["modality"],
        "ruler": sign["ruler"],
        "dates": sign["dates"],
        "timeframe": tf,
        "extracts": extracts,
    }
    if extracts:
        store.set_source_cache(cache_key, payload)
    return payload


def fetch_source_snapshot(source_key: str) -> dict[str, Any]:
    """Fetch a clean text snapshot from any vetted source key in RSS_SOURCES or HTML_SOURCES."""
    key = strip_accents(source_key).replace("-", "_").replace(" ", "_")
    if key in RSS_SOURCES:
        meta = RSS_SOURCES[key]
        cache_key = f"src_rss_{key}_v2"
        cached = store.get_source_cache(cache_key, ttl_seconds=DEFAULT_TTL_S)
        if cached:
            return {"cache_hit": True, "source": meta["name"], "url": meta["url"], "items": cached}
        xml_txt = _http_get(meta["url"], timeout=DEFAULT_TIMEOUT_S)
        items = _parse_rss(xml_txt, meta["name"], key, limit=8)
        if items:
            store.set_source_cache(cache_key, items)
        return {"cache_hit": False, "source": meta["name"], "url": meta["url"], "items": items}

    if key in HTML_SOURCES:
        meta = HTML_SOURCES[key]
        cache_key = f"src_html_{key}_v2"
        cached = store.get_source_cache(cache_key, ttl_seconds=DEFAULT_TTL_S)
        if cached:
            return {"cache_hit": True, "source": meta["name"], "url": meta["url"], "excerpt": cached}
        html = _http_get(meta["url"], timeout=DEFAULT_TIMEOUT_S)
        txt = _extract_main_text(html, max_chars=1800)
        if txt:
            store.set_source_cache(cache_key, txt)
        return {"cache_hit": False, "source": meta["name"], "url": meta["url"], "excerpt": txt}

    return {
        "error": f"Source '{source_key}' not found.",
        "available_sources": sorted(list(RSS_SOURCES.keys()) + list(HTML_SOURCES.keys())),
    }
