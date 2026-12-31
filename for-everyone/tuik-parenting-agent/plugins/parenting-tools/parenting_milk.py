"""Deterministic CDC & AAP breastmilk bag expiry, persistent living stash, CSV intake, and 7-day FIFO planner.

Pure-Python port of Karenina's MilkDrop Planner (zero external servers).
"""

from __future__ import annotations

import csv
from datetime import UTC, datetime, timedelta
import io
from pathlib import Path
from typing import Any

import parenting_store as store

MILK_STASH_FILE = store.WORKSPACE_DIR / "milk_stash.json"
ML_PER_OZ = 29.5735

CDC_AAP_MAX_HOURS: dict[str, int] = {
    "ambient": 4,                   # 4 hours (room temp <= 77 F / 25 C)
    "fridge": 4 * 24,               # 96 hours (4 days, <= 40 F / 4 C)
    "freezer": 6 * 30 * 24,         # ~4320 hours (6 months, 0 F / -18 C)
    "ultra-freezer": 12 * 30 * 24,  # ~8640 hours (12 months, <= -4 F / -20 C)
}

LOCATION_ALIASES: dict[str, str] = {
    "ambient": "ambient",
    "counter": "ambient",
    "countertop": "ambient",
    "room": "ambient",
    "room_temp": "ambient",
    "room temp": "ambient",
    "room temperature": "ambient",
    "fridge": "fridge",
    "refrigerator": "fridge",
    "freezer": "freezer",
    "ultra-freezer": "ultra-freezer",
    "ultra_freezer": "ultra-freezer",
    "deep freezer": "ultra-freezer",
    "deep_freezer": "ultra-freezer",
    "chest freezer": "ultra-freezer",
    "deep freeze": "ultra-freezer",
}

HANDLING_INSTRUCTIONS: dict[str, list[str]] = {
    "ambient": [
        "Use within 4 hours of pumping. Do not leave at room temperature longer.",
        "Keep away from direct sunlight and heat sources; room must be at or below 77 F (25 C).",
        "Warm by placing the sealed bag in a bowl of warm water if needed.",
        "Never microwave breast milk. It creates hot spots and destroys nutrients.",
        "Swirl gently to mix separated fat; do not shake vigorously.",
        "Discard any milk left in the bottle after a feeding.",
    ],
    "fridge": [
        "Use directly with no thawing needed.",
        "Warm by placing the sealed bag in a bowl of warm water for a few minutes.",
        "Never microwave breast milk. It creates hot spots and destroys nutrients.",
        "Swirl gently to mix separated fat; do not shake vigorously.",
        "Discard any milk left in the bottle after a feeding.",
    ],
    "freezer": [
        "Thaw overnight in the refrigerator, or place the sealed bag in warm water.",
        "Once fully thawed, use within 24 hours and do not refreeze.",
        "Warm the thawed milk by placing the bag in a bowl of warm water.",
        "Never microwave frozen breast milk. It creates hot spots and destroys nutrients.",
        "Swirl gently to remix separated fat after thawing; do not shake.",
    ],
    "ultra-freezer": [
        "Thaw overnight in the refrigerator and avoid counter-thawing to preserve quality.",
        "Once fully thawed, use within 24 hours and do not refreeze.",
        "Warm the thawed milk by placing the bag in a bowl of warm water.",
        "Never microwave frozen breast milk. It creates hot spots and destroys nutrients.",
        "Swirl gently to remix separated fat after thawing; do not shake.",
        "Label bags clearly with pump date and use oldest bags first (FIFO).",
    ],
}

DISCLAIMER = (
    "Calculations and handling guidance follow CDC and AAP guidelines. "
    "Always trust your senses and your lactation consultant over any app."
)
EXPIRED_BAG_NOTE = (
    "This bag is past its safe storage window based on CDC and AAP guidelines. "
    "It should be discarded. When in doubt, throw it out."
)
STASH_ALL_EXPIRED_NOTE = (
    "All bags in this stash have expired based on CDC and AAP guidelines. "
    "None are safe to use. Please discard them."
)


def normalize_location(raw: str) -> str | None:
    return LOCATION_ALIASES.get((raw or "").strip().lower())


def parse_pump_datetime(raw: str) -> datetime | None:
    s = (raw or "").strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        try:
            dt = datetime.strptime(s[:10], "%Y-%m-%d")
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _expires_at(pump_dt: datetime, location: str) -> datetime:
    return pump_dt + timedelta(hours=CDC_AAP_MAX_HOURS[location])


def _resolve_volume_oz(volume_oz: Any = None, volume_ml: Any = None) -> float:
    if volume_oz not in (None, "", 0, 0.0):
        return round(float(volume_oz), 2)
    if volume_ml not in (None, "", 0, 0.0):
        return round(float(volume_ml) / ML_PER_OZ, 2)
    return 0.0


# ── Living Stash Persistence ──────────────────────────────────────────────────

def load_saved_stash(path: Path | None = None) -> list[dict[str, Any]]:
    target = path or MILK_STASH_FILE
    if not target.exists():
        return []
    try:
        data = store.json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return []
    bags = data.get("bags", []) if isinstance(data, dict) else []
    return [b for b in bags if isinstance(b, dict)]


def save_stash(bags: list[dict[str, Any]], path: Path | None = None) -> None:
    store.atomic_write_json(path or MILK_STASH_FILE, {"bags": bags[-300:]})


def add_bag_to_stash(
    *,
    pump_date: str,
    location: str,
    volume_oz: float | None = None,
    volume_ml: float | None = None,
    bag_id: str = "",
    notes: str = "",
    now: datetime | None = None,
    path: Path | None = None,
) -> dict[str, Any]:
    ref_now = (now or datetime.now(UTC)).astimezone(UTC)
    norm_loc = normalize_location(location)
    if norm_loc is None:
        return {"success": False, "error": "location must be ambient, fridge, freezer, or ultra-freezer."}
    pdt = parse_pump_datetime(pump_date)
    if pdt is None:
        return {"success": False, "error": "pump_date must be YYYY-MM-DD or ISO-8601."}
    if pdt > ref_now + timedelta(minutes=5):
        return {"success": False, "error": "pump_date cannot be in the future."}
    vol = _resolve_volume_oz(volume_oz, volume_ml)
    if vol <= 0:
        return {"success": False, "error": "Provide a positive volume_oz or volume_ml."}

    bags = load_saved_stash(path)
    existing_ids = {str(b.get("id", "")).lower() for b in bags}
    clean_id = (bag_id or "").strip()
    if not clean_id:
        idx = len(bags) + 1
        while f"bag-{idx}" in existing_ids:
            idx += 1
        clean_id = f"bag-{idx}"

    safety = check_bag_safety(pump_date, norm_loc, vol, now=ref_now)
    record = {
        "id": clean_id,
        "pump_date": pump_date,
        "volume_oz": vol,
        "volume_ml": round(vol * ML_PER_OZ, 1),
        "location": norm_loc,
        "notes": (notes or "").strip()[:160],
    }
    bags = [b for b in bags if str(b.get("id", "")).lower() != clean_id.lower()]
    bags.append(record)
    save_stash(bags, path)
    return {
        "success": True,
        "bag": record,
        "safety": safety,
        "totalBagsInStash": len(bags),
    }


def use_bag_from_stash(
    bag_id: str,
    *,
    volume_oz: float | None = None,
    volume_ml: float | None = None,
    path: Path | None = None,
) -> dict[str, Any]:
    target = (bag_id or "").strip().lower()
    if not target:
        return {"success": False, "error": "Provide bag_id to mark as used."}
    bags = load_saved_stash(path)
    used_oz = _resolve_volume_oz(volume_oz, volume_ml)
    new_bags: list[dict[str, Any]] = []
    matched: dict[str, Any] | None = None
    removed = False

    for bag in bags:
        if str(bag.get("id", "")).lower() == target:
            matched = dict(bag)
            cur_oz = float(bag.get("volume_oz") or 0.0)
            if used_oz <= 0 or used_oz >= cur_oz - 1e-6:
                removed = True
                continue
            rem = round(cur_oz - used_oz, 2)
            bag["volume_oz"] = rem
            bag["volume_ml"] = round(rem * ML_PER_OZ, 1)
            matched["remaining_oz"] = rem
        new_bags.append(bag)

    if matched is None:
        return {"success": False, "error": f"No saved milk bag named '{bag_id}'."}
    save_stash(new_bags, path)
    return {
        "success": True,
        "bagId": matched["id"],
        "removed": removed,
        "remainingOz": 0.0 if removed else matched.get("remaining_oz", 0.0),
        "totalBagsInStash": len(new_bags),
    }


def _parse_csv_bag_row(row_idx: int, cells: list[str]) -> tuple[tuple[str, str, float, str] | None, str | None]:
    if len(cells) < 3:
        return None, f"Row {row_idx}: expected at least pump_date, volume_oz, location."
    if row_idx == 1 and cells[0].lower() in {"id", "bag_id", "bag", "pump_date", "pumpdate", "date"}:
        return None, None
    bid, pdate, raw_vol, loc = (cells[0], cells[1], cells[2], cells[3]) if len(cells) >= 4 else ("", cells[0], cells[1], cells[2])
    try:
        vol = float(raw_vol)
    except ValueError:
        return None, f"Row {row_idx}: invalid volume '{raw_vol}'."
    return (bid, pdate, vol, loc), None


def import_stash_csv(csv_text: str, *, now: datetime | None = None, path: Path | None = None) -> dict[str, Any]:
    ref_now = (now or datetime.now(UTC)).astimezone(UTC)
    lines = [ln for ln in (csv_text or "").splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if not lines:
        return {"success": False, "error": "CSV text is empty."}

    added: list[dict[str, Any]] = []
    errors: list[str] = []
    for row_idx, row in enumerate(csv.reader(io.StringIO("\n".join(lines))), start=1):
        parsed, err = _parse_csv_bag_row(row_idx, [c.strip() for c in row])
        if err:
            errors.append(err)
            continue
        if parsed is None:
            continue
        bid, pdate, vol, loc = parsed
        res = add_bag_to_stash(pump_date=pdate, location=loc, volume_oz=vol, bag_id=bid, now=ref_now, path=path)
        if res.get("success"):
            added.append(res["bag"])
        else:
            errors.append(f"Row {row_idx}: {res.get('error')}")

    return {
        "success": bool(added) and not errors,
        "importedCount": len(added),
        "errors": errors,
        "totalBagsInStash": len(load_saved_stash(path)),
    }


def clear_saved_stash(*, confirmed: bool = False, path: Path | None = None) -> dict[str, Any]:
    if not confirmed:
        return {
            "success": False,
            "error": "Clearing the entire saved milk stash requires explicit confirmation (confirmed=true).",
        }
    save_stash([], path)
    return {"success": True, "totalBagsInStash": 0}


# ── Deterministic Calculators ─────────────────────────────────────────────────

def check_bag_safety(
    pump_date: str,
    location: str,
    volume_oz: float = 0.0,
    *,
    volume_ml: float | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    ref_now = (now or datetime.now(UTC)).astimezone(UTC)
    norm_loc = normalize_location(location)
    if norm_loc is None:
        return {"success": False, "error": "location must be ambient, fridge, freezer, or ultra-freezer."}
    pump_dt = parse_pump_datetime(pump_date)
    if pump_dt is None:
        return {"success": False, "error": "pump_date must be YYYY-MM-DD or ISO-8601."}
    if pump_dt > ref_now + timedelta(minutes=5):
        return {"success": False, "error": "pump_date cannot be in the future."}

    vol = _resolve_volume_oz(volume_oz, volume_ml)
    expiry = _expires_at(pump_dt, norm_loc)
    hours_left = (expiry - ref_now).total_seconds() / 3600.0
    is_expired = hours_left <= 0
    result: dict[str, Any] = {
        "success": True,
        "location": norm_loc,
        "pumpDate": pump_date,
        "volumeOz": vol,
        "volumeMl": round(vol * ML_PER_OZ, 1),
        "expiresAt": expiry.isoformat(timespec="seconds"),
        "isExpired": is_expired,
        "status": "expired" if is_expired else "safe",
        "daysRemaining": None if is_expired else int(hours_left // 24),
        "hoursRemaining": 0.0 if is_expired else round(hours_left, 1),
        "handlingInstructions": HANDLING_INSTRUCTIONS[norm_loc],
        "disclaimer": DISCLAIMER,
    }
    if is_expired:
        result["expiredNote"] = EXPIRED_BAG_NOTE
    return result


def _parse_stash_bags(
    stash: list[dict[str, Any]],
    ref_now: datetime,
) -> tuple[list[dict[str, Any]], str | None]:
    if not isinstance(stash, list) or not stash:
        return [], "No bags in stash yet. Add a bag or provide a stash list."
    parsed: list[dict[str, Any]] = []
    for idx, raw in enumerate(stash, start=1):
        if not isinstance(raw, dict):
            return [], f"Bag #{idx} must be an object."
        bag_id = str(raw.get("id") or f"bag-{idx}").strip()
        pdate = str(raw.get("pump_date") or raw.get("pumpDate") or "").strip()
        loc = normalize_location(str(raw.get("location") or ""))
        if loc is None:
            return [], f"Bag '{bag_id}' has invalid location (use ambient, fridge, freezer, or ultra-freezer)."
        pdt = parse_pump_datetime(pdate)
        if pdt is None:
            return [], f"Bag '{bag_id}' has invalid pump_date (use YYYY-MM-DD)."
        if pdt > ref_now + timedelta(minutes=5):
            return [], f"Bag '{bag_id}' has a future pump_date ({pdate})."
        try:
            vol = _resolve_volume_oz(
                raw.get("volume_oz") if raw.get("volume_oz") is not None else raw.get("volumeInOz"),
                raw.get("volume_ml"),
            )
        except (TypeError, ValueError):
            return [], f"Bag '{bag_id}' has invalid volume."
        if vol <= 0:
            return [], f"Bag '{bag_id}' volume must be greater than 0."
        parsed.append({
            "id": bag_id,
            "pumpDate": pdate,
            "pumpDt": pdt,
            "volumeOz": vol,
            "location": loc,
        })
    return parsed, None


def audit_stash(
    stash: list[dict[str, Any]] | None = None,
    *,
    now: datetime | None = None,
    path: Path | None = None,
) -> dict[str, Any]:
    ref_now = (now or datetime.now(UTC)).astimezone(UTC)
    source_bags = stash if stash else load_saved_stash(path)
    if not source_bags:
        return {
            "success": True,
            "summary": {"expired": 0, "expiring": 0, "soon": 0, "safe": 0},
            "totalSafeOz": 0.0,
            "bags": [],
            "expiringSoonAlert": "",
            "disclaimer": DISCLAIMER,
        }
    bags, err = _parse_stash_bags(source_bags, ref_now)
    if err:
        return {"success": False, "error": err}

    audited: list[dict[str, Any]] = []
    counts = {"expired": 0, "expiring": 0, "soon": 0, "safe": 0}
    total_safe_oz = 0.0
    expiring_ids: list[str] = []
    for bag in bags:
        expiry = _expires_at(bag["pumpDt"], bag["location"])
        hours_left = (expiry - ref_now).total_seconds() / 3600.0
        is_expired = hours_left <= 0
        if is_expired:
            urgency = "expired"
        elif hours_left < 24:
            urgency = "expiring"
            expiring_ids.append(bag["id"])
        elif hours_left < 72:
            urgency = "soon"
        else:
            urgency = "safe"
        counts[urgency] += 1
        if not is_expired:
            total_safe_oz += bag["volumeOz"]
        audited.append({
            "id": bag["id"],
            "pumpDate": bag["pumpDate"],
            "volumeOz": bag["volumeOz"],
            "volumeMl": round(bag["volumeOz"] * ML_PER_OZ, 1),
            "location": bag["location"],
            "expiresAt": expiry.isoformat(timespec="seconds"),
            "urgency": urgency,
            "daysRemaining": None if is_expired else int(hours_left // 24),
            "hoursRemaining": 0.0 if is_expired else round(hours_left, 1),
        })

    alert = ""
    if expiring_ids:
        alert = f"{len(expiring_ids)} bag(s) expiring within 24h: {', '.join(expiring_ids)}"

    result: dict[str, Any] = {
        "success": True,
        "summary": counts,
        "totalSafeOz": round(total_safe_oz, 2),
        "totalSafeMl": round(total_safe_oz * ML_PER_OZ, 1),
        "bags": audited,
        "expiringSoonAlert": alert,
        "disclaimer": DISCLAIMER,
    }
    if counts["expired"] == len(audited):
        result["allExpiredNote"] = STASH_ALL_EXPIRED_NOTE
    return result


def _allocate_fifo_day(
    usable: list[dict[str, Any]],
    remaining: dict[str, float],
    target: float,
    day_idx: int,
    ref_now: datetime,
) -> dict[str, Any]:
    needed = target
    servings: list[dict[str, Any]] = []
    for bag in usable:
        if needed <= 1e-6:
            break
        avail = remaining.get(bag["id"], 0.0)
        if avail <= 1e-6:
            continue
        used = round(min(avail, needed), 2)
        servings.append({"bagId": bag["id"], "ouncesUsed": used, "location": bag["location"]})
        remaining[bag["id"]] = round(avail - used, 2)
        needed = round(needed - used, 2)
    return {
        "day": day_idx + 1,
        "date": (ref_now + timedelta(days=day_idx)).date().isoformat(),
        "servings": servings,
        "totalOz": round(target - max(0.0, needed), 2),
        "shortfallOz": round(max(0.0, needed), 2),
    }


def calculate_fifo_schedule(
    stash: list[dict[str, Any]] | None = None,
    daily_target_oz: float = 24.0,
    *,
    now: datetime | None = None,
    path: Path | None = None,
) -> dict[str, Any]:
    ref_now = (now or datetime.now(UTC)).astimezone(UTC)
    try:
        target = float(daily_target_oz)
    except (TypeError, ValueError):
        return {"success": False, "error": "daily_target_oz must be a positive number."}
    if target <= 0:
        return {"success": False, "error": "daily_target_oz must be greater than 0."}

    bags, err = _parse_stash_bags(stash if stash else load_saved_stash(path), ref_now)
    if err:
        return {"success": False, "error": err}

    usable = sorted(
        (bag for bag in bags if ref_now < _expires_at(bag["pumpDt"], bag["location"])),
        key=lambda b: b["pumpDt"],
    )
    if not usable:
        return {
            "success": True,
            "dailyTargetOz": round(target, 2),
            "days": [],
            "unallocatedBagIds": [],
            "allExpiredNote": STASH_ALL_EXPIRED_NOTE,
            "disclaimer": DISCLAIMER,
        }

    remaining = {b["id"]: float(b["volumeOz"]) for b in usable}
    days = [_allocate_fifo_day(usable, remaining, target, day_idx, ref_now) for day_idx in range(7)]
    unallocated = [b["id"] for b in usable if remaining.get(b["id"], 0.0) > 1e-6]
    return {
        "success": True,
        "dailyTargetOz": round(target, 2),
        "days": days,
        "unallocatedBagIds": unallocated,
        "disclaimer": DISCLAIMER,
    }
