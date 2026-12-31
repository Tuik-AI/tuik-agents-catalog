"""Tool handlers for Celeste's astro-tools Hermes plugin."""

from __future__ import annotations

import json
import logging
from typing import Any

from astro_constants import normalize_sign
import astro_ephem as ephem
import astro_scraper as scraper
import astro_store as store
import astro_wheel as wheel

logger = logging.getLogger(__name__)


def _ok(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def _err(message: str) -> str:
    return json.dumps({"error": message}, ensure_ascii=False)


def _chart_from_saved_profile(prof: dict[str, Any], house_system: str = "") -> dict[str, Any]:
    b_city = prof.get("birth_city") or "London"
    b_country = prof.get("birth_country") or "United Kingdom"
    lat = prof.get("birth_lat")
    lon = prof.get("birth_lon")
    tz = prof.get("birth_tz") or "UTC"
    if lat is None or lon is None:
        loc = ephem.resolve_location(b_city, b_country)
        lat, lon, tz = loc["lat"], loc["lon"], loc["tz"]
    return ephem.compute_chart(
        name=prof["name"],
        birth_date=prof["birth_date"],
        birth_time=prof.get("birth_time") or "",
        time_known=bool(prof.get("birth_time_known")),
        lat=float(lat),
        lon=float(lon),
        tz_name=tz,
        city=b_city,
        country=b_country,
        house_system=str(house_system or prof.get("house_system") or "P"),
    )


def _chart_from_profile_or_args(
    args: dict[str, Any],
    *,
    person_key: str = "person",
    date_key: str = "birth_date",
    time_key: str = "birth_time",
    city_key: str = "birth_city",
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str | None]:
    person_ref = str(args.get(person_key) or "").strip()
    prof = store.get_profile(person_ref) if person_ref else None
    if prof and prof.get("birth_date"):
        return _chart_from_saved_profile(prof, str(args.get("house_system") or "")), prof, None

    bdate = str(args.get(date_key) or "").strip()
    if not bdate:
        if prof:
            return None, prof, (
                f"{prof['name']}'s profile only has a sun sign ({prof.get('sun_sign_hint') or 'unset'}) "
                "and no birth date yet. Ask for their birth date (YYYY-MM-DD) to calculate the chart."
            )
        return None, None, "Please provide a saved profile name with a birth date, or a birth date (YYYY-MM-DD)."

    btime = str(args.get(time_key) or "").strip()
    time_known = bool(args["birth_time_known"]) if args.get("birth_time_known") is not None else bool(btime)
    loc = ephem.resolve_location(str(args.get(city_key) or "London").strip(), str(args.get("birth_country") or "").strip())
    chart = ephem.compute_chart(
        name=str(args.get("name") or person_ref or "Reading").strip(),
        birth_date=bdate,
        birth_time=btime,
        time_known=time_known,
        lat=loc["lat"],
        lon=loc["lon"],
        tz_name=loc["tz"],
        city=loc["city"],
        country=loc["country"],
        house_system=str(args.get("house_system") or "P"),
    )
    return chart, prof, None


def _populate_profile_locations(data: dict[str, Any]) -> None:
    if data.get("birth_city"):
        loc = ephem.resolve_location(str(data["birth_city"]), str(data.get("birth_country") or ""))
        for dst, src in (("birth_city", "city"), ("birth_country", "country"), ("birth_lat", "lat"), ("birth_lon", "lon"), ("birth_tz", "tz")):
            data[dst] = loc[src]
    if data.get("current_city"):
        cur = ephem.resolve_location(str(data["current_city"]), str(data.get("current_country") or ""))
        for dst, src in (("current_city", "city"), ("current_country", "country"), ("current_lat", "lat"), ("current_lon", "lon"), ("current_tz", "tz")):
            data[dst] = cur[src]
    elif data.get("birth_lat") is not None:
        existing_prof = store.get_profile(str(data["name"]))
        if not existing_prof or not existing_prof.get("current_city"):
            for key in ("city", "country", "lat", "lon", "tz"):
                data[f"current_{key}"] = data[f"birth_{key}"]


def _save_profile_action(args: dict[str, Any]) -> str:
    data = dict(args)
    data.pop("action", None)
    if not data.get("name"):
        existing = store.get_profile("me") if data.get("is_owner") else None
        if not existing:
            return _err("Provide the person's name to save this profile.")
        data["name"] = existing["name"]
    if data.get("sun_sign_hint"):
        norm = normalize_sign(str(data["sun_sign_hint"]))
        if norm:
            data["sun_sign_hint"] = norm["en"]
    _populate_profile_locations(data)
    saved = store.upsert_profile(data)
    if saved.get("birth_date"):
        try:
            ch, _, _ = _chart_from_profile_or_args({"person": saved["name"]})
            if ch:
                sun_sign = next((p["sign"] for p in ch["planets"] if p["name"] == "Sun"), "")
                if sun_sign and sun_sign != saved.get("sun_sign_hint"):
                    saved = store.upsert_profile({"name": saved["name"], "sun_sign_hint": sun_sign})
                return _ok({"saved": True, "profile": saved, "big_three": ch["big_three"]})
        except Exception as exc:
            logger.debug("Could not auto-derive sun_sign_hint for %r: %s", saved.get("name"), exc)
    return _ok({"saved": True, "profile": saved})


def _delete_profile_action(args: dict[str, Any]) -> str:
    if args.get("confirmed") is not True:
        return _err("Ask the user to explicitly confirm first, then call delete again with confirmed=true.")
    target = str(args.get("name") or "").strip()
    if not target:
        return _err("Provide the profile name to delete.")
    return _ok({"deleted": store.delete_profile(target), "name": target})


def handle_manage_profile(args: dict[str, Any], **_kwargs: Any) -> str:
    action = str(args.get("action") or "list").strip().lower()
    if action == "list":
        profs = store.list_profiles()
        return _ok({"count": len(profs), "profiles": profs})
    if action == "get":
        prof = store.get_profile(str(args.get("name") or "me"))
        return _ok({"found": True, "profile": prof}) if prof else _ok({"found": False, "message": "Profile not found in directory."})
    if action == "delete":
        return _delete_profile_action(args)
    if action == "save":
        return _save_profile_action(args)
    return _err(f"Invalid action: {action}")


def handle_natal_chart(args: dict[str, Any], **_kwargs: Any) -> str:
    chart, _prof, err = _chart_from_profile_or_args(args)
    if err or chart is None:
        return _err(err or "Could not calculate the natal chart.")
    return _ok(chart)


def handle_sky_and_transits(args: dict[str, Any], **_kwargs: Any) -> str:
    person = str(args.get("person") or "").strip()
    target_date = str(args.get("target_date") or "").strip()
    days_ahead = int(args.get("days_ahead") or 7)
    owner = store.get_profile("me")
    tz_name = str(args.get("tz_name") or (owner or {}).get("current_tz") or "UTC")

    if not person:
        return _ok(ephem.compute_sky_now(date_str=target_date, tz_name=tz_name))

    chart, prof, err = _chart_from_profile_or_args(args)
    if err or chart is None:
        sky = ephem.compute_sky_now(date_str=target_date, tz_name=tz_name)
        return _ok({"sky": sky, "note": err, "profile_sign": (prof or {}).get("sun_sign_hint", "")})

    use_tz = (prof or {}).get("current_tz") or tz_name
    return _ok(ephem.compute_transits(chart, target_date=target_date, days_ahead=days_ahead, tz_name=use_tz))


def _resolve_relocation(args: dict[str, Any], prof: dict[str, Any] | None, fallback_tz: str) -> tuple[str, str, float | None, float | None, str]:
    override_city = bool(args.get("relocation_city"))
    rel_city = str(args.get("relocation_city") or (prof or {}).get("current_city") or "").strip()
    rel_country = str(args.get("relocation_country") or (prof or {}).get("current_country") or "").strip()
    rel_lat = None if override_city else (prof or {}).get("current_lat")
    rel_lon = None if override_city else (prof or {}).get("current_lon")
    rel_tz = "" if override_city else str((prof or {}).get("current_tz") or "")
    if rel_city and (rel_lat is None or rel_lon is None):
        loc = ephem.resolve_location(rel_city, rel_country)
        return loc["city"], loc["country"], float(loc["lat"]), float(loc["lon"]), loc["tz"]
    return (
        rel_city,
        rel_country,
        float(rel_lat) if rel_lat is not None else None,
        float(rel_lon) if rel_lon is not None else None,
        rel_tz or fallback_tz,
    )


def handle_yearly_forecast(args: dict[str, Any], **_kwargs: Any) -> str:
    raw_year = args.get("target_year")
    target_year = int(raw_year) if raw_year else ephem.default_forecast_year()
    chart, prof, err = _chart_from_profile_or_args(args)
    if err or chart is None:
        return _err(err or "Birth data is needed to calculate the yearly forecast.")

    rel_city, rel_country, rel_lat, rel_lon, rel_tz = _resolve_relocation(args, prof, chart["tz"])
    res = ephem.compute_yearly_forecast(
        chart,
        target_year=target_year,
        relocation_city=rel_city,
        relocation_country=rel_country,
        relocation_lat=rel_lat,
        relocation_lon=rel_lon,
        relocation_tz=rel_tz,
    )
    res_out = dict(res)
    sr = res_out.pop("solar_return_chart", {})
    res_out["solar_return_planets"] = [
        {"name": p["name"], "formatted": p["formatted"], "house": p.get("house"), "retrograde": p.get("retrograde")}
        for p in sr.get("planets", [])
    ]
    return _ok(res_out)


def handle_synastry(args: dict[str, Any], **_kwargs: Any) -> str:
    chart_a, _, err_a = _chart_from_profile_or_args(args, person_key="person_a")
    if err_a or chart_a is None:
        return _err(f"Person A: {err_a}")
    chart_b, _, err_b = _chart_from_profile_or_args(
        args,
        person_key="person_b",
        date_key="b_birth_date",
        time_key="b_birth_time",
        city_key="b_birth_city",
    )
    if err_b or chart_b is None:
        return _err(f"Person B: {err_b}")
    return _ok(ephem.compute_synastry(chart_a, chart_b))


def handle_lunar_calendar(args: dict[str, Any], **_kwargs: Any) -> str:
    person = str(args.get("person") or "").strip()
    chart = None
    owner = store.get_profile("me")
    tz_name = (owner or {}).get("current_tz") or "UTC"
    if person:
        chart, prof, _ = _chart_from_profile_or_args(args)
        if prof and prof.get("current_tz"):
            tz_name = prof["current_tz"]
    return _ok(
        ephem.compute_lunar_calendar(
            start_date=str(args.get("start_date") or "").strip(),
            days=int(args.get("days") or 45),
            natal_chart=chart,
            tz_name=tz_name,
            eclipses_only=bool(args.get("eclipses_only", False)),
        )
    )


def handle_electional_windows(args: dict[str, Any], **_kwargs: Any) -> str:
    person = str(args.get("person") or "").strip()
    chart = None
    owner = store.get_profile("me")
    tz_name = (owner or {}).get("current_tz") or "UTC"
    if person:
        chart, prof, _ = _chart_from_profile_or_args(args)
        if prof and prof.get("current_tz"):
            tz_name = prof["current_tz"]
    return _ok(
        ephem.scan_electional_windows(
            topic=str(args.get("topic") or "important decision"),
            start_date=str(args.get("start_date") or "").strip(),
            days=int(args.get("days") or 30),
            natal_chart=chart,
            tz_name=tz_name,
        )
    )


def handle_live_sources(args: dict[str, Any], **_kwargs: Any) -> str:
    mode = str(args.get("mode") or "cosmic_news").strip().lower()
    force = bool(args.get("force_refresh", False))
    if mode == "cosmic_news":
        return _ok(
            scraper.fetch_cosmic_news(
                topic=str(args.get("topic") or ""),
                max_items=int(args.get("max_items") or 10),
                force_refresh=force,
            )
        )
    if mode == "sign_horoscope":
        sign = str(args.get("sign") or "").strip()
        if not sign:
            return _err("Specify which of the 12 zodiac signs you want to check.")
        tf = str(args.get("timeframe") or "daily").strip()
        res = scraper.fetch_sign_horoscope(sign, timeframe=tf, force_refresh=force)
        owner = store.get_profile("me")
        tz_name = (owner or {}).get("current_tz") or "UTC"
        try:
            sky = ephem.compute_sky_now(tz_name=tz_name)
            res["sky_today"] = {"sun_season": sky["sun_season"], "moon": sky["moon"], "retrogrades": sky["retrogrades"]}
        except Exception as exc:
            logger.debug("Skipping sky_today attachment: %s", exc)
        return _ok(res)
    if mode == "source_snapshot":
        key = str(args.get("source_key") or "").strip()
        return _ok(scraper.fetch_source_snapshot(key))
    return _err(f"Invalid mode: {mode}")


def _render_solar_return_wheel(args: dict[str, Any], chart_a: dict[str, Any], prof_a: dict[str, Any] | None) -> str:
    raw_year = args.get("target_year")
    yr = int(raw_year) if raw_year else ephem.default_forecast_year()
    rel_city = (prof_a or {}).get("current_city") or chart_a["city"]
    rel_country = (prof_a or {}).get("current_country") or chart_a["country"]
    rel_lat = float((prof_a or {}).get("current_lat") or chart_a["lat"])
    rel_lon = float((prof_a or {}).get("current_lon") or chart_a["lon"])
    rel_tz = (prof_a or {}).get("current_tz") or chart_a["tz"]
    yr_data = ephem.compute_yearly_forecast(
        chart_a,
        target_year=yr,
        relocation_city=rel_city,
        relocation_country=rel_country,
        relocation_lat=rel_lat,
        relocation_lon=rel_lon,
        relocation_tz=rel_tz,
    )
    sr_clean_dt = str(yr_data["solar_return_local_moment"]).split(" (", 1)[0].replace(" ", "  ·  ")
    path = wheel.render_chart_wheel(
        yr_data["solar_return_chart"],
        title=f"Solar Return {yr} · {chart_a['name']}",
        subtitle=f"{sr_clean_dt}  ·  {rel_city}",
    )
    return _ok({"image_path": path, "media_line": f"MEDIA:{path}", "chart_type": "solar_return", "year": yr})


def _render_transit_wheel(args: dict[str, Any], chart_a: dict[str, Any], prof_a: dict[str, Any] | None) -> str:
    sky = ephem.compute_sky_now(
        date_str=str(args.get("target_date") or "").strip(),
        tz_name=(prof_a or {}).get("current_tz") or chart_a["tz"],
    )
    sky_clean_dt = str(sky["local_datetime"]).split(" (", 1)[0]
    path = wheel.render_chart_wheel(
        chart_a,
        chart_outer={"name": "Transits", "planets": sky["planets"]},
        title=f"Transits · {chart_a['name']}",
        subtitle=f"Inner: Natal Chart  ·  Outer (blue): Sky on {sky_clean_dt}",
    )
    return _ok({"image_path": path, "media_line": f"MEDIA:{path}", "chart_type": "transit"})


def _render_synastry_wheel(args: dict[str, Any], chart_a: dict[str, Any]) -> str:
    chart_b, _, err_b = _chart_from_profile_or_args(args, person_key="person_b")
    if err_b or chart_b is None:
        return _err(f"Second person: {err_b}")
    path = wheel.render_chart_wheel(
        chart_a,
        chart_outer=chart_b,
        title=f"Synastry · {chart_a['name']} & {chart_b['name']}",
        subtitle=f"Inner: {chart_a['name']}  ·  Outer (blue): {chart_b['name']}",
    )
    return _ok({"image_path": path, "media_line": f"MEDIA:{path}", "chart_type": "synastry"})


def handle_render_wheel(args: dict[str, Any], **_kwargs: Any) -> str:
    ctype = str(args.get("chart_type") or "natal").strip().lower()
    chart_a, prof_a, err_a = _chart_from_profile_or_args(args)
    if err_a or chart_a is None:
        return _err(err_a or "Insufficient data to draw the astrology chart wheel.")
    if ctype == "natal":
        path = wheel.render_chart_wheel(chart_a, title=f"Natal Chart · {chart_a['name']}")
        return _ok({"image_path": path, "media_line": f"MEDIA:{path}", "chart_type": "natal"})
    if ctype == "solar_return":
        return _render_solar_return_wheel(args, chart_a, prof_a)
    if ctype == "transit":
        return _render_transit_wheel(args, chart_a, prof_a)
    if ctype == "synastry":
        return _render_synastry_wheel(args, chart_a)
    return _err(f"Unknown chart type: {ctype}")
