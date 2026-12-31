"""Deterministic Swiss Ephemeris calculation engine for Celeste."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
import json
import logging
import math
from typing import Any
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

try:
    import swisseph as swe  # type: ignore[import-not-found]
except ImportError:
    swe = None  # type: ignore[assignment]

from astro_constants import (
    ASPECTS_DEF,
    HOUSE_THEMES,
    OFFLINE_CITIES,
    PLANET_GLYPHS,
    SIGNS,
    TRADITIONAL_RULER,
    lon_to_sign_info,
    strip_accents,
)
import astro_store as store

OUTER_BODIES = ("Jupiter", "Saturn", "Uranus", "Neptune", "Pluto")


def _require_swe() -> Any:
    if swe is None:
        raise RuntimeError(
            "Astrology calculation library (pyswisseph) is not available in this Python environment."
        )
    return swe


def default_forecast_year() -> int:
    now = datetime.now(UTC)
    return now.year + 1 if now.month >= 11 else now.year


def _core_bodies() -> tuple[tuple[str, int], ...]:
    s = _require_swe()
    return (
        ("Sun", s.SUN),
        ("Moon", s.MOON),
        ("Mercury", s.MERCURY),
        ("Venus", s.VENUS),
        ("Mars", s.MARS),
        ("Jupiter", s.JUPITER),
        ("Saturn", s.SATURN),
        ("Uranus", s.URANUS),
        ("Neptune", s.NEPTUNE),
        ("Pluto", s.PLUTO),
        ("North Node", s.TRUE_NODE),
    )


def _swe_flags() -> int:
    s = _require_swe()
    return int(s.FLG_MOSEPH | s.FLG_SPEED)


def _pick_geocoder_result(results: list[dict[str, Any]], country_hint: str) -> dict[str, Any] | None:
    if not results:
        return None
    if country_hint:
        hint_norm = strip_accents(country_hint)
        for item in results:
            if hint_norm in strip_accents(item.get("country") or "") or hint_norm == (item.get("country_code") or "").lower():
                return item
    return results[0]


def _query_open_meteo_geocoder(city_query: str, country_hint: str, cache_key: str) -> dict[str, Any] | None:
    q = urllib.parse.quote(city_query.split(",")[0].strip())
    url = f"https://geocoding-api.open-meteo.com/v1/search?name={q}&count=5&language=en&format=json"
    try:
        if urllib.parse.urlparse(url).scheme != "https":
            return None
        req = urllib.request.Request(url, headers={"User-Agent": "CelesteAstro/1.0"})  # noqa: S310  # nosec B310
        with urllib.request.urlopen(req, timeout=6.0) as resp:  # noqa: S310  # nosec B310
            data = json.loads(resp.read(128_000).decode("utf-8", errors="replace"))
        chosen = _pick_geocoder_result(data.get("results") or [], country_hint)
        if not chosen:
            return None
        city = str(chosen.get("name") or city_query).strip()
        country = str(chosen.get("country") or country_hint or "").strip()
        lat, lon = float(chosen["latitude"]), float(chosen["longitude"])
        tz = str(chosen.get("timezone") or "UTC").strip()
        store.set_geocode_cache(cache_key, city, country, lat, lon, tz)
        return {"city": city, "country": country, "lat": lat, "lon": lon, "tz": tz, "source": "geocoder"}
    except Exception as exc:
        logger.debug("Geocoder lookup failed for %r: %s", city_query, exc)
        return None


def resolve_location(city_query: str, country_hint: str = "") -> dict[str, Any]:
    """Resolve city -> (city, country, lat, lon, tz) using offline table, cache, then Open-Meteo."""
    raw = f"{city_query or ''} {country_hint or ''}".strip()
    if not raw:
        return {"city": "London", "country": "United Kingdom", "lat": 51.5072, "lon": -0.1276, "tz": "Europe/London", "source": "default"}

    city_norm = strip_accents(city_query).split(",")[0].strip()
    if city_norm in OFFLINE_CITIES:
        c, co, lat, lon, tz = OFFLINE_CITIES[city_norm]
        return {"city": c, "country": co, "lat": lat, "lon": lon, "tz": tz, "source": "offline"}

    cache_key = strip_accents(raw)
    cached = store.get_geocode_cache(cache_key)
    if cached:
        return {
            "city": cached["city"],
            "country": cached["country"],
            "lat": float(cached["lat"]),
            "lon": float(cached["lon"]),
            "tz": cached["tz"],
            "source": "cache",
        }
    geocoded = _query_open_meteo_geocoder(city_query, country_hint, cache_key)
    if geocoded is not None:
        return geocoded
    return {"city": city_query.strip(), "country": country_hint.strip() or "Unknown", "lat": 51.5072, "lon": -0.1276, "tz": "UTC", "source": "fallback"}


def _parse_local_to_jd(date_str: str, time_str: str, tz_name: str) -> tuple[float, datetime, datetime]:
    s = _require_swe()
    parts = [int(p) for p in date_str.strip().split("-")]
    year, month, day = parts[0], parts[1], parts[2]
    hh, mm = 12, 0
    if time_str and ":" in time_str:
        tparts = time_str.strip().split(":")
        hh = int(tparts[0])
        mm = int(tparts[1])
    try:
        tz = ZoneInfo(tz_name or "UTC")
    except Exception:
        tz = ZoneInfo("UTC")
    local_dt = datetime(year, month, day, hh, mm, tzinfo=tz)
    utc_dt = local_dt.astimezone(UTC)
    ut_hours = utc_dt.hour + utc_dt.minute / 60.0 + utc_dt.second / 3600.0
    jd = s.julday(utc_dt.year, utc_dt.month, utc_dt.day, ut_hours)
    return jd, local_dt, utc_dt


def _jd_to_local(jd: float, tz_name: str) -> datetime:
    s = _require_swe()
    year, month, day, ut_hour = s.revjul(jd)
    hh = int(ut_hour)
    rem = (ut_hour - hh) * 60.0
    mm = int(rem)
    ss = int(round((rem - mm) * 60.0))
    if ss >= 60:
        ss = 0
        mm += 1
    if mm >= 60:
        mm = 0
        hh += 1
    utc_dt = datetime(year, month, day, 0, 0, tzinfo=UTC) + timedelta(hours=hh, minutes=mm, seconds=ss)
    try:
        return utc_dt.astimezone(ZoneInfo(tz_name or "UTC"))
    except Exception:
        return utc_dt


def _house_for_longitude(lon: float, cusps: list[float]) -> int:
    norm = lon % 360.0
    for i in range(12):
        start = cusps[i] % 360.0
        end = cusps[(i + 1) % 12] % 360.0
        if start < end:
            if start <= norm < end:
                return i + 1
        else:
            if norm >= start or norm < end:
                return i + 1
    return 1


def _angle_diff(lon1: float, lon2: float) -> float:
    d = abs((lon1 - lon2) % 360.0)
    return min(d, 360.0 - d)


def _find_aspects(
    planets_a: list[dict[str, Any]],
    planets_b: list[dict[str, Any]] | None = None,
    *,
    mode: str = "natal",
) -> list[dict[str, Any]]:
    orb_key = {"natal": "orb_natal", "transit": "orb_transit", "synastry": "orb_synastry"}.get(mode, "orb_natal")
    same = planets_b is None
    list_b = planets_a if same else planets_b
    results: list[dict[str, Any]] = []
    for i, pa in enumerate(planets_a):
        start_j = i + 1 if same else 0
        for j in range(start_j, len(list_b)):
            pb = list_b[j]
            if same and pa["name"] == pb["name"]:
                continue
            if {pa["name"], pb["name"]} == {"North Node", "South Node"}:
                continue
            diff = _angle_diff(pa["longitude"], pb["longitude"])
            for asp in ASPECTS_DEF:
                max_orb = float(asp[orb_key])  # type: ignore[arg-type]
                if mode == "natal" and ("Sun" in (pa["name"], pb["name"]) or "Moon" in (pa["name"], pb["name"])):
                    max_orb += 1.0
                delta = abs(diff - float(asp["angle"]))  # type: ignore[arg-type]
                if delta <= max_orb:
                    results.append(
                        {
                            "planet_a": pa["name"],
                            "planet_b": pb["name"],
                            "aspect": str(asp["name"]),
                            "symbol": str(asp["symbol"]),
                            "nature": str(asp["nature"]),
                            "orb": round(delta, 2),
                            "exact_angle": round(diff, 2),
                        }
                    )
                    break
    results.sort(key=lambda item: item["orb"])
    return results


def _calc_bodies(jd: float) -> list[dict[str, Any]]:
    s = _require_swe()
    flags = _swe_flags()
    bodies: list[dict[str, Any]] = []
    for name_en, body_id in _core_bodies():
        pos, _ = s.calc_ut(jd, body_id, flags)
        lon = float(pos[0]) % 360.0
        speed = float(pos[3])
        info = lon_to_sign_info(lon)
        bodies.append(
            {
                "name": name_en,
                "glyph": PLANET_GLYPHS.get(name_en, ""),
                "longitude": round(lon, 4),
                "speed": round(speed, 4),
                "retrograde": (speed < 0.0) if name_en not in ("Sun", "Moon", "North Node") else False,
                "sign": info["sign"],
                "sign_index": info["sign_index"],
                "sign_glyph": info["glyph"],
                "element": info["element"],
                "modality": info["modality"],
                "degree": info["degree"],
                "degree_dms": info["degree_dms"],
                "formatted": info["formatted"],
            }
        )
    # Derive South Node opposite North Node
    nn = next((b for b in bodies if b["name"] == "North Node"), None)
    if nn:
        sn_lon = (float(nn["longitude"]) + 180.0) % 360.0
        sn_info = lon_to_sign_info(sn_lon)
        bodies.append(
            {
                "name": "South Node",
                "glyph": "☋",
                "longitude": round(sn_lon, 4),
                "speed": nn["speed"],
                "retrograde": False,
                "sign": sn_info["sign"],
                "sign_index": sn_info["sign_index"],
                "sign_glyph": sn_info["glyph"],
                "element": sn_info["element"],
                "modality": sn_info["modality"],
                "degree": sn_info["degree"],
                "degree_dms": sn_info["degree_dms"],
                "formatted": sn_info["formatted"],
            }
        )
    return bodies


def _tally_elements_and_modalities(
    primary: list[dict[str, Any]],
    asc_info: dict[str, Any] | None,
) -> tuple[dict[str, int], dict[str, int]]:
    elem_counts = {"Fire": 0, "Earth": 0, "Air": 0, "Water": 0}
    mod_counts = {"Cardinal": 0, "Fixed": 0, "Mutable": 0}
    for b in primary:
        elem_counts[str(b["element"])] = elem_counts.get(str(b["element"]), 0) + 1
        mod_counts[str(b["modality"])] = mod_counts.get(str(b["modality"]), 0) + 1
    if asc_info:
        elem_counts[str(asc_info["element"])] += 1
        mod_counts[str(asc_info["modality"])] += 1
    return elem_counts, mod_counts


def _build_houses_and_angles(
    jd: float,
    lat: float,
    lon: float,
    hsys: bytes,
) -> tuple[list[float], list[dict[str, Any]], float, float]:
    s = _require_swe()
    cusps_raw, ascmc = s.houses_ex(jd, float(lat), float(lon), hsys)
    asc_lon = float(ascmc[0]) % 360.0
    mc_lon = float(ascmc[1]) % 360.0
    if hsys == b"W":
        asc_sign_start = (int(asc_lon // 30) * 30.0) % 360.0
        cusps = [(asc_sign_start + i * 30.0) % 360.0 for i in range(12)]
    else:
        cusps = [float(c) % 360.0 for c in cusps_raw[:12]]
    houses = [
        {
            "house": idx,
            "longitude": round(cusp_lon, 4),
            "sign": (sinfo := lon_to_sign_info(cusp_lon))["sign"],
            "degree_dms": sinfo["degree_dms"],
            "formatted": sinfo["formatted"],
            "theme": HOUSE_THEMES[idx],
        }
        for idx, cusp_lon in enumerate(cusps, 1)
    ]
    return cusps, houses, asc_lon, mc_lon


def compute_chart(
    *,
    name: str,
    birth_date: str,
    birth_time: str = "",
    time_known: bool = True,
    lat: float = 51.5072,
    lon: float = -0.1276,
    tz_name: str = "UTC",
    city: str = "London",
    country: str = "United Kingdom",
    house_system: str = "P",
) -> dict[str, Any]:
    """Compute a complete natal or event chart via Swiss Ephemeris."""
    effective_time = birth_time if (time_known and birth_time) else "12:00"
    jd, local_dt, utc_dt = _parse_local_to_jd(birth_date, effective_time, tz_name)
    bodies = _calc_bodies(jd)

    hsys = b"W" if str(house_system or "P").upper().startswith("W") else b"P"
    cusps, houses, asc_lon, mc_lon = _build_houses_and_angles(jd, lat, lon, hsys)
    for b in bodies:
        b["house"] = _house_for_longitude(b["longitude"], cusps) if time_known else None

    asc_info = lon_to_sign_info(asc_lon) if time_known else None
    mc_info = lon_to_sign_info(mc_lon) if time_known else None
    primary = [b for b in bodies if b["name"] not in ("North Node", "South Node")]
    elem_counts, mod_counts = _tally_elements_and_modalities(primary, asc_info)
    aspects = _find_aspects(primary, mode="natal")
    sun = next(b for b in bodies if b["name"] == "Sun")
    moon = next(b for b in bodies if b["name"] == "Moon")

    return {
        "name": name,
        "birth_date": birth_date,
        "birth_time": birth_time if time_known else "unknown (12:00 solar chart)",
        "time_known": time_known,
        "city": city,
        "country": country,
        "lat": round(float(lat), 4),
        "lon": round(float(lon), 4),
        "tz": tz_name,
        "utc_iso": utc_dt.isoformat(),
        "local_iso": local_dt.isoformat(),
        "julian_day": round(jd, 6),
        "house_system": "Whole Sign" if hsys == b"W" else "Placidus",
        "big_three": {
            "sun": sun["formatted"],
            "moon": moon["formatted"],
            "ascendant": asc_info["formatted"] if asc_info else "Unknown (birth time needed)",
            "midheaven": mc_info["formatted"] if mc_info else "Unknown",
        },
        "ascendant": asc_info,
        "mc": mc_info,
        "planets": bodies,
        "houses": houses if time_known else [],
        "aspects": aspects[:24],
        "elements": elem_counts,
        "modalities": mod_counts,
        "dominant_element": max(elem_counts, key=elem_counts.get),  # type: ignore[arg-type]
        "dominant_modality": max(mod_counts, key=mod_counts.get),  # type: ignore[arg-type]
    }


def _moon_phase_info(sun_lon: float, moon_lon: float) -> dict[str, Any]:
    diff = (moon_lon - sun_lon) % 360.0
    illum = round((1.0 - math.cos(math.radians(diff))) / 2.0 * 100.0, 1)
    if diff < 22.5 or diff >= 337.5:
        phase = "New Moon"
    elif diff < 67.5:
        phase = "Waxing Crescent"
    elif diff < 112.5:
        phase = "First Quarter"
    elif diff < 157.5:
        phase = "Waxing Gibbous"
    elif diff < 202.5:
        phase = "Full Moon"
    elif diff < 247.5:
        phase = "Waning Gibbous"
    elif diff < 292.5:
        phase = "Last Quarter"
    else:
        phase = "Waning Crescent"
    return {"phase": phase, "angle": round(diff, 2), "illumination_pct": illum}


def compute_sky_now(date_str: str = "", time_str: str = "", tz_name: str = "UTC") -> dict[str, Any]:
    """Compute exact planetary sky positions, active retrogrades, and Moon phase."""
    try:
        tz = ZoneInfo(tz_name or "UTC")
    except Exception:
        tz = ZoneInfo("UTC")
    now_local = datetime.now(tz)
    d_str = date_str.strip() or now_local.strftime("%Y-%m-%d")
    t_str = time_str.strip() or now_local.strftime("%H:%M")
    jd, local_dt, utc_dt = _parse_local_to_jd(d_str, t_str, tz_name)
    bodies = _calc_bodies(jd)
    sun = next(b for b in bodies if b["name"] == "Sun")
    moon = next(b for b in bodies if b["name"] == "Moon")
    retrogrades = [f"{b['name']} in {b['sign']} ({b['degree_dms']})" for b in bodies if b.get("retrograde")]
    sky_aspects = _find_aspects([b for b in bodies if b["name"] not in ("North Node", "South Node")], mode="transit")
    return {
        "local_datetime": local_dt.strftime("%Y-%m-%d %H:%M"),
        "tz": tz_name,
        "utc_iso": utc_dt.isoformat(),
        "sun_season": sun["sign"],
        "moon": {
            "position": moon["formatted"],
            "sign": moon["sign"],
            **_moon_phase_info(sun["longitude"], moon["longitude"]),
        },
        "retrogrades": retrogrades,
        "planets": bodies,
        "active_sky_aspects": sky_aspects[:12],
    }


def compute_transits(
    natal_chart: dict[str, Any],
    *,
    target_date: str = "",
    days_ahead: int = 7,
    tz_name: str = "UTC",
) -> dict[str, Any]:
    """Compute live transits over a natal chart plus key upcoming transit highlights."""
    sky = compute_sky_now(date_str=target_date, time_str="12:00", tz_name=tz_name)
    natal_planets = [p for p in natal_chart["planets"] if p["name"] not in ("North Node", "South Node")]
    transit_planets = [p for p in sky["planets"] if p["name"] not in ("North Node", "South Node")]
    aspects_today = _find_aspects(transit_planets, natal_planets, mode="transit")

    house_activations: list[dict[str, Any]] = []
    if natal_chart.get("time_known") and natal_chart.get("houses"):
        cusps = [float(h["longitude"]) for h in natal_chart["houses"]]
        for tp in transit_planets:
            hnum = _house_for_longitude(tp["longitude"], cusps)
            house_activations.append(
                {
                    "planet": tp["name"],
                    "position": tp["formatted"],
                    "retrograde": tp["retrograde"],
                    "natal_house": hnum,
                    "house_theme": HOUSE_THEMES[hnum],
                }
            )

    upcoming_hits: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    base_date = date.fromisoformat(target_date or sky["local_datetime"][:10])
    step_days = max(1, min(30, int(days_ahead)))
    for offset in range(1, step_days + 1):
        d = base_date + timedelta(days=offset)
        jd, _, _ = _parse_local_to_jd(d.isoformat(), "12:00", tz_name)
        t_bodies = [b for b in _calc_bodies(jd) if b["name"] not in ("Moon", "North Node", "South Node")]
        hits = _find_aspects(t_bodies, natal_planets, mode="transit")
        for h in hits:
            if h["orb"] <= 1.0:
                key = (h["planet_a"], h["aspect"], h["planet_b"])
                if key not in seen:
                    seen.add(key)
                    upcoming_hits.append({"date": d.isoformat(), **h})

    return {
        "target_date": base_date.isoformat(),
        "person": natal_chart["name"],
        "sky_summary": {
            "sun_season": sky["sun_season"],
            "moon": sky["moon"],
            "retrogrades": sky["retrogrades"],
        },
        "transit_aspects_today": aspects_today[:16],
        "natal_house_activations": house_activations,
        "upcoming_exact_hits": upcoming_hits[:15],
    }


def _find_solar_return_jd(natal_sun_lon: float, target_year: int, birth_month: int, birth_day: int) -> float:
    """Binary-search exact UTC Julian Day when Sun returns to natal_sun_lon in target_year."""
    s = _require_swe()
    flags = _swe_flags()
    day_safe = min(birth_day, 28) if birth_month == 2 else birth_day
    guess_jd = s.julday(target_year, birth_month, day_safe, 12.0)

    def _signed_diff(jd_val: float) -> float:
        pos, _ = s.calc_ut(jd_val, s.SUN, flags)
        return (float(pos[0]) - natal_sun_lon + 180.0) % 360.0 - 180.0

    cur = guess_jd
    for _ in range(12):
        d = _signed_diff(cur)
        if abs(d) < 1e-6:
            return cur
        cur -= d / 0.985647
    lo = cur - 0.5
    hi = cur + 0.5
    for _ in range(36):
        mid = (lo + hi) / 2.0
        if _signed_diff(mid) < 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def _compute_annual_profection(natal_chart: dict[str, Any], natal_sun: dict[str, Any], age_turning: int) -> dict[str, Any]:
    profected_house = (age_turning % 12) + 1
    if natal_chart.get("time_known") and natal_chart.get("houses"):
        base_idx = int(natal_chart["ascendant"]["sign_index"])
    else:
        base_idx = int(natal_sun["sign_index"])
    profected_sign = SIGNS[(base_idx + (age_turning % 12)) % 12]["en"]
    return {
        "house": profected_house,
        "sign": profected_sign,
        "lord_of_year": TRADITIONAL_RULER[profected_sign],
        "theme": HOUSE_THEMES[profected_house],
        "note": "" if natal_chart.get("time_known") else "Calculated from solar sign (birth time unknown).",
    }


def _compute_quarterly_outer_transits(natal_chart: dict[str, Any], target_year: int, tz_name: str) -> list[dict[str, Any]]:
    natal_primary = [p for p in natal_chart["planets"] if p["name"] not in ("North Node", "South Node")]
    cusps = [float(h["longitude"]) for h in natal_chart["houses"]] if natal_chart.get("houses") else []
    q_dates = (
        ("Q1 (Jan - Mar)", f"{target_year}-02-10"),
        ("Q2 (Apr - Jun)", f"{target_year}-05-15"),
        ("Q3 (Jul - Sep)", f"{target_year}-08-15"),
        ("Q4 (Oct - Dec)", f"{target_year}-11-15"),
    )
    quarters: list[dict[str, Any]] = []
    for q_label, q_mid in q_dates:
        jd_q, _, _ = _parse_local_to_jd(q_mid, "12:00", tz_name)
        outer_now = [b for b in _calc_bodies(jd_q) if b["name"] in OUTER_BODIES]
        q_hits = _find_aspects(outer_now, natal_primary, mode="transit")[:6]
        outer_summary = [
            {
                "planet": ob["name"],
                "position": ob["formatted"],
                "retrograde": ob["retrograde"],
                **({"natal_house": _house_for_longitude(ob["longitude"], cusps)} if cusps else {}),
            }
            for ob in outer_now
        ]
        quarters.append({"quarter": q_label, "outer_planets": outer_summary, "key_transits": q_hits})
    return quarters


def _scan_mercury_retrogrades(target_year: int, tz_name: str) -> list[dict[str, str]]:
    s = _require_swe()
    flags = _swe_flags()
    windows: list[dict[str, str]] = []
    in_rx = False
    rx_start = ""
    rx_start_sign = ""
    cur_d, end_d = date(target_year, 1, 1), date(target_year, 12, 31)
    while cur_d <= end_d:
        jd_d, _, _ = _parse_local_to_jd(cur_d.isoformat(), "12:00", tz_name)
        pos, _ = s.calc_ut(jd_d, s.MERCURY, flags)
        is_rx = float(pos[3]) < 0
        if is_rx and not in_rx:
            in_rx = True
            rx_start = cur_d.isoformat()
            rx_start_sign = str(lon_to_sign_info(float(pos[0]))["sign"])
        elif not is_rx and in_rx:
            in_rx = False
            rx_end_sign = str(lon_to_sign_info(float(pos[0]))["sign"])
            windows.append({"start": rx_start, "end": (cur_d - timedelta(days=1)).isoformat(), "signs": f"{rx_start_sign} -> {rx_end_sign}"})
        cur_d += timedelta(days=1)
    if in_rx:
        windows.append({"start": rx_start, "end": end_d.isoformat(), "signs": rx_start_sign})
    return windows


def compute_yearly_forecast(
    natal_chart: dict[str, Any],
    *,
    target_year: int | None = None,
    relocation_city: str = "",
    relocation_country: str = "",
    relocation_lat: float | None = None,
    relocation_lon: float | None = None,
    relocation_tz: str = "",
) -> dict[str, Any]:
    """Compute full yearly forecast: Solar Return (at current city), Annual Profection, outer transits, and eclipses."""
    target_year = int(target_year) if target_year else default_forecast_year()
    bparts = [int(p) for p in natal_chart["birth_date"].split("-")]
    age_turning = target_year - bparts[0]
    natal_sun = next(p for p in natal_chart["planets"] if p["name"] == "Sun")
    sr_jd = _find_solar_return_jd(float(natal_sun["longitude"]), target_year, bparts[1], bparts[2])

    lat = relocation_lat if relocation_lat is not None else float(natal_chart["lat"])
    lon = relocation_lon if relocation_lon is not None else float(natal_chart["lon"])
    tz_name = relocation_tz or natal_chart["tz"] or "UTC"
    city = relocation_city or natal_chart["city"]
    country = relocation_country or natal_chart["country"]

    sr_local = _jd_to_local(sr_jd, tz_name)
    sr_chart = compute_chart(
        name=f"Solar Return {target_year} - {natal_chart['name']}",
        birth_date=sr_local.strftime("%Y-%m-%d"),
        birth_time=sr_local.strftime("%H:%M"),
        time_known=natal_chart.get("time_known", True),
        lat=lat,
        lon=lon,
        tz_name=tz_name,
        city=city,
        country=country,
        house_system="W" if natal_chart.get("house_system") == "Whole Sign" else "P",
    )
    eclipses = compute_lunar_calendar(
        start_date=f"{target_year}-01-01",
        days=365,
        natal_chart=natal_chart,
        tz_name=tz_name,
        eclipses_only=True,
    )["events"]

    return {
        "person": natal_chart["name"],
        "target_year": target_year,
        "age_turning": age_turning,
        "relocation_city": f"{city}, {country}",
        "solar_return_local_moment": sr_local.strftime("%Y-%m-%d %H:%M") + f" ({tz_name})",
        "solar_return_summary": {
            "ascendant": sr_chart["big_three"]["ascendant"],
            "moon": sr_chart["big_three"]["moon"],
            "midheaven": sr_chart["big_three"]["midheaven"],
            "sun_house_sr": next((p["house"] for p in sr_chart["planets"] if p["name"] == "Sun"), None),
            "moon_house_sr": next((p["house"] for p in sr_chart["planets"] if p["name"] == "Moon"), None),
            "dominant_element": sr_chart["dominant_element"],
            "top_aspects": sr_chart["aspects"][:10],
        },
        "solar_return_chart": sr_chart,
        "annual_profection": _compute_annual_profection(natal_chart, natal_sun, age_turning),
        "quarters": _compute_quarterly_outer_transits(natal_chart, target_year, tz_name),
        "eclipses_in_year": eclipses,
        "mercury_retrogrades": _scan_mercury_retrogrades(target_year, tz_name),
    }


def compute_synastry(chart_a: dict[str, Any], chart_b: dict[str, Any]) -> dict[str, Any]:
    """Compare two natal charts: cross-aspects, thematic highlights, and house overlays."""
    pa = [p for p in chart_a["planets"] if p["name"] != "South Node"]
    pb = [p for p in chart_b["planets"] if p["name"] != "South Node"]
    cross = _find_aspects(pa, pb, mode="synastry")

    overlays_b_in_a: list[dict[str, Any]] = []
    if chart_a.get("time_known") and chart_a.get("houses"):
        cusps_a = [float(h["longitude"]) for h in chart_a["houses"]]
        for p in pb[:7]:
            hnum = _house_for_longitude(p["longitude"], cusps_a)
            overlays_b_in_a.append({"planet": p["name"], "sign": p["sign"], "in_partner_house": hnum, "theme": HOUSE_THEMES[hnum]})

    overlays_a_in_b: list[dict[str, Any]] = []
    if chart_b.get("time_known") and chart_b.get("houses"):
        cusps_b = [float(h["longitude"]) for h in chart_b["houses"]]
        for p in pa[:7]:
            hnum = _house_for_longitude(p["longitude"], cusps_b)
            overlays_a_in_b.append({"planet": p["name"], "sign": p["sign"], "in_partner_house": hnum, "theme": HOUSE_THEMES[hnum]})

    harmonic = sum(1 for a in cross if a["nature"] == "harmonic")
    challenging = sum(1 for a in cross if a["nature"] in ("challenging", "polarized"))
    intense = sum(1 for a in cross if a["nature"] == "intense")

    return {
        "person_a": {"name": chart_a["name"], "big_three": chart_a["big_three"]},
        "person_b": {"name": chart_b["name"], "big_three": chart_b["big_three"]},
        "balance": {"harmonic": harmonic, "intense": intense, "challenging": challenging},
        "top_cross_aspects": cross[:20],
        "overlays_b_in_a": overlays_b_in_a,
        "overlays_a_in_b": overlays_a_in_b,
    }


def compute_lunar_calendar(
    *,
    start_date: str = "",
    days: int = 45,
    natal_chart: dict[str, Any] | None = None,
    tz_name: str = "UTC",
    eclipses_only: bool = False,
) -> dict[str, Any]:
    """Compute exact upcoming New Moons, Full Moons, and Eclipses plus natal house mapping."""
    s = _require_swe()
    flags = _swe_flags()
    try:
        tz = ZoneInfo(tz_name or "UTC")
    except Exception:
        tz = ZoneInfo("UTC")
    base = date.fromisoformat(start_date) if start_date else datetime.now(tz).date()
    cusps = [float(h["longitude"]) for h in natal_chart["houses"]] if (natal_chart and natal_chart.get("houses")) else []

    def _elong(jd_val: float) -> float:
        sun_l = float(s.calc_ut(jd_val, s.SUN, flags)[0][0])
        moon_l = float(s.calc_ut(jd_val, s.MOON, flags)[0][0])
        return (moon_l - sun_l) % 360.0

    def _refine_phase(jd_lo: float, jd_hi: float, target_deg: float) -> float:
        def _err(j: float) -> float:
            return (_elong(j) - target_deg + 180.0) % 360.0 - 180.0

        for _ in range(28):
            mid = (jd_lo + jd_hi) / 2.0
            if _err(mid) < 0:
                jd_lo = mid
            else:
                jd_hi = mid
        return (jd_lo + jd_hi) / 2.0

    events: list[dict[str, Any]] = []
    jd_start = s.julday(base.year, base.month, base.day, 0.0)
    total_steps = max(1, int(days))
    prev_el = _elong(jd_start)
    for step in range(1, total_steps + 1):
        jd_cur = jd_start + step
        el = _elong(jd_cur)
        if prev_el > 300.0 and el < 60.0:
            exact_jd = _refine_phase(jd_cur - 1.0, jd_cur, 0.0)
            m_lon = float(s.calc_ut(exact_jd, s.MOON, flags)[0][0]) % 360.0
            nn_lon = float(s.calc_ut(exact_jd, s.TRUE_NODE, flags)[0][0]) % 360.0
            node_dist = min(_angle_diff(m_lon, nn_lon), _angle_diff(m_lon, (nn_lon + 180.0) % 360.0))
            is_eclipse = node_dist <= 17.5
            if not eclipses_only or is_eclipse:
                sinfo = lon_to_sign_info(m_lon)
                ev: dict[str, Any] = {
                    "type": "Solar Eclipse (New Moon)" if is_eclipse else "New Moon",
                    "is_eclipse": is_eclipse,
                    "local_datetime": _jd_to_local(exact_jd, tz_name).strftime("%Y-%m-%d %H:%M"),
                    "tz": tz_name,
                    "position": sinfo["formatted"],
                    "sign": sinfo["sign"],
                }
                if cusps:
                    hnum = _house_for_longitude(m_lon, cusps)
                    ev["natal_house"] = hnum
                    ev["natal_house_theme"] = HOUSE_THEMES[hnum]
                events.append(ev)
        elif prev_el < 180.0 <= el:
            exact_jd = _refine_phase(jd_cur - 1.0, jd_cur, 180.0)
            m_lon = float(s.calc_ut(exact_jd, s.MOON, flags)[0][0]) % 360.0
            nn_lon = float(s.calc_ut(exact_jd, s.TRUE_NODE, flags)[0][0]) % 360.0
            node_dist = min(_angle_diff(m_lon, nn_lon), _angle_diff(m_lon, (nn_lon + 180.0) % 360.0))
            is_eclipse = node_dist <= 12.0
            if not eclipses_only or is_eclipse:
                sinfo = lon_to_sign_info(m_lon)
                ev = {
                    "type": "Lunar Eclipse (Full Moon)" if is_eclipse else "Full Moon",
                    "is_eclipse": is_eclipse,
                    "local_datetime": _jd_to_local(exact_jd, tz_name).strftime("%Y-%m-%d %H:%M"),
                    "tz": tz_name,
                    "position": sinfo["formatted"],
                    "sign": sinfo["sign"],
                }
                if cusps:
                    hnum = _house_for_longitude(m_lon, cusps)
                    ev["natal_house"] = hnum
                    ev["natal_house_theme"] = HOUSE_THEMES[hnum]
                events.append(ev)
        prev_el = el

    now_sky = compute_sky_now(tz_name=tz_name)
    return {
        "current_moon": now_sky["moon"],
        "window_start": base.isoformat(),
        "window_days": total_steps,
        "events": events,
    }


def _score_electional_day(
    day: date,
    tz_name: str,
    natal_primary: list[dict[str, Any]],
) -> dict[str, Any]:
    jd, _, _ = _parse_local_to_jd(day.isoformat(), "12:00", tz_name)
    bodies = _calc_bodies(jd)
    by_name = {b["name"]: b for b in bodies}
    moon, sun = by_name["Moon"], by_name["Sun"]
    merc_rx = bool(by_name["Mercury"]["retrograde"])
    venus_rx = bool(by_name["Venus"]["retrograde"])
    phase = _moon_phase_info(sun["longitude"], moon["longitude"])

    score = 50
    reasons: list[str] = []
    if phase["phase"] in ("Waxing Crescent", "First Quarter", "Waxing Gibbous"):
        score += 12
        reasons.append(f"{phase['phase']} (supportive for starting and growing)")
    elif phase["phase"] == "Waning Crescent":
        score -= 8
        reasons.append("Waning Crescent (better for closing out than launching)")
    if merc_rx:
        score -= 18
        reasons.append("Mercury retrograde (double-check contracts and communications)")
    if venus_rx:
        score -= 10
        reasons.append("Venus retrograde (review period for agreements and relationships)")
    if moon["sign"] in ("Taurus", "Cancer", "Leo", "Libra", "Sagittarius", "Pisces"):
        score += 8
        reasons.append(f"Moon in {moon['sign']} (supportive flow)")
    elif moon["sign"] in ("Scorpio", "Capricorn"):
        score -= 6

    for a in _find_aspects([moon, by_name["Venus"], by_name["Jupiter"]], bodies[:7], mode="transit"):
        if a["orb"] <= 2.0:
            if a["nature"] == "harmonic":
                score += 6
                reasons.append(f"{a['planet_a']} {a['aspect']} {a['planet_b']}")
            elif a["nature"] == "challenging" and a["planet_b"] in ("Saturn", "Mars", "Pluto"):
                score -= 7
    if natal_primary:
        for pa in _find_aspects([by_name["Jupiter"], by_name["Venus"], by_name["Sun"], moon], natal_primary, mode="transit")[:4]:
            if pa["nature"] == "harmonic":
                score += 7
                reasons.append(f"Personal transit: {pa['planet_a']} {pa['aspect']} natal {pa['planet_b']}")
            elif pa["nature"] == "challenging":
                score -= 5

    return {
        "date": day.isoformat(),
        "score": max(0, min(100, score)),
        "moon": f"{moon['formatted']} ({phase['phase']})",
        "mercury_retrograde": merc_rx,
        "venus_retrograde": venus_rx,
        "highlights": reasons[:4],
    }


def scan_electional_windows(
    *,
    topic: str = "launch",
    start_date: str = "",
    days: int = 30,
    natal_chart: dict[str, Any] | None = None,
    tz_name: str = "UTC",
) -> dict[str, Any]:
    """Score upcoming days for favorable timing (Moon condition, retrogrades, benefic aspects)."""
    try:
        tz = ZoneInfo(tz_name or "UTC")
    except Exception:
        tz = ZoneInfo("UTC")
    base = date.fromisoformat(start_date) if start_date else datetime.now(tz).date()
    span = max(7, min(90, int(days)))
    natal_primary = [p for p in natal_chart["planets"] if p["name"] not in ("North Node", "South Node")] if natal_chart else []
    scored = [_score_electional_day(base + timedelta(days=offset), tz_name, natal_primary) for offset in range(1, span + 1)]
    return {
        "topic": topic,
        "person": natal_chart["name"] if natal_chart else "General",
        "window": f"{base.isoformat()} (+{span} days)",
        "best_windows": sorted(scored, key=lambda x: x["score"], reverse=True)[:5],
        "days_to_avoid": sorted(scored, key=lambda x: x["score"])[:3],
    }
