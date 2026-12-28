"""Deterministic WHO & AAP BLW readiness, 30-day planner, choking-hazard prep, and persistent food/rejection tracker.

Pure-Python port of Karenina's BLW Solids Tracker (zero external servers).
"""

from __future__ import annotations

from datetime import date, timedelta
import json
from pathlib import Path
import random
import secrets
from typing import Any

import parenting_store as store

_HERE = Path(__file__).resolve().parent
_FOOD_FILE = _HERE / "blw_food_dataset.json"
_GUIDELINES_FILE = _HERE / "blw_guidelines.json"
BLW_TRACKER_FILE = store.WORKSPACE_DIR / "blw_tracker.json"

_FOODS_CACHE: list[dict[str, Any]] | None = None
_GUIDELINES_CACHE: dict[str, Any] | None = None

VALID_OUTCOMES = frozenset({"loved", "accepted", "rejected", "reaction"})

FORMULA_5M_DISCLAIMER = (
    "A note before we continue: both the WHO and the AAP recommend 6 months as the standard age to begin solid foods. "
    "The WHO (2023 Guideline for Complementary Feeding) states that introducing complementary foods before 6 months "
    "in healthy term infants presents no nutritional advantage. The AAP advises that introducing solids before 6 months "
    "should only happen after a consultation with your pediatrician or pediatric nutritionist, typically discussed at "
    "the 4-month well-child visit. If you have not already done so, please have that conversation before starting."
)
AGE_TOO_YOUNG_NOTE = (
    "Based on current guidelines from the WHO and the AAP, the minimum recommended age to start solid foods is 6 months. "
    "At this stage, milk (breast or formula) provides everything your baby needs for healthy development. "
    "Waiting gives your baby's digestive system and swallowing coordination time to mature safely."
)
EXCLUSIVE_BREASTFEEDING_NOTE = (
    "Exclusive breastfeeding provides complete nutrition for babies under 6 months and is strongly recommended by both "
    "the WHO and the AAP as the sole source of nutrition during this period. Waiting until around the 6-month mark "
    "protects milk supply and lets your baby's digestive system mature safely."
)
FOOD_INTEREST_NOTE = (
    "Not all babies show obvious food interest before solids are introduced, and that is completely normal. "
    "The three physical markers (head control, sitting with minimal support, and reaching/grabbing) are the core "
    "safety signals, and your baby meets all of them."
)
ALLERGY_WARNING = (
    "Stop feeding immediately and contact emergency services if your baby shows any of these within 2 hours of exposure: "
    "hives, swelling of lips or tongue, vomiting, wheezing, or limpness."
)
DISCLAIMER = (
    "This checklist is an educational planning guide for family tracking only. It does not replace individualized "
    "clinical evaluation or feeding advice from an accredited pediatrician."
)
MONITORING_INSTRUCTIONS = "Offer in the morning or midday only, and monitor for 2 hours after exposure."

MILESTONE_MESSAGES: dict[str, str] = {
    "headControl": "hasn't developed full head control yet",
    "canSitWithMinimalSupport": "isn't sitting upright with minimal support yet",
    "reachAndGrab": "hasn't started reaching and grabbing yet",
    "showsInterestInFood": "hasn't shown obvious interest in food yet",
}

DIET_LEVEL = {"standard": 0, "vegetarian": 1, "vegan": 2}
MEAT_START_DAY = 14


def _load_foods() -> list[dict[str, Any]]:
    global _FOODS_CACHE
    if _FOODS_CACHE is None:
        _FOODS_CACHE = json.loads(_FOOD_FILE.read_text(encoding="utf-8"))
    return _FOODS_CACHE


def _load_guidelines() -> dict[str, Any]:
    global _GUIDELINES_CACHE
    if _GUIDELINES_CACHE is None:
        _GUIDELINES_CACHE = json.loads(_GUIDELINES_FILE.read_text(encoding="utf-8"))
    return _GUIDELINES_CACHE


def _match_dataset_food(name: str) -> dict[str, Any] | None:
    needle = (name or "").strip().lower()
    if not needle:
        return None
    for food in _load_foods():
        if food["id"].lower() == needle or food["name"].lower() == needle:
            return food
    for food in _load_foods():
        if needle in food["name"].lower() or needle in food["id"].lower():
            return food
    return None


def _normalize_milestones(raw: dict[str, Any] | None) -> dict[str, bool]:
    m = raw if isinstance(raw, dict) else {}
    return {
        "headControl": bool(m.get("headControl", m.get("head_control", False))),
        "canSitWithMinimalSupport": bool(
            m.get("canSitWithMinimalSupport", m.get("can_sit_with_minimal_support", False))
        ),
        "reachAndGrab": bool(m.get("reachAndGrab", m.get("reach_and_grab", False))),
        "showsInterestInFood": bool(m.get("showsInterestInFood", m.get("shows_interest_in_food", False))),
    }


def _prep_for_age(prep_by_age: dict[str, str], age_months: float) -> str:
    for rng, instruction in prep_by_age.items():
        parts = rng.split("-")
        if len(parts) == 2:
            try:
                lo, hi = float(parts[0]), float(parts[1])
                if lo <= age_months < hi:
                    return instruction
            except ValueError:
                continue
    vals = list(prep_by_age.values())
    return vals[-1] if vals else ""


# ── Persistent Food, Allergen & Rejection Tracker ─────────────────────────────

def load_blw_tracker(path: Path | None = None) -> dict[str, Any]:
    target = path or BLW_TRACKER_FILE
    if not target.exists():
        return {"children": {}}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return {"children": {}}
    if not isinstance(data, dict) or not isinstance(data.get("children"), dict):
        return {"children": {}}
    return data


def save_blw_tracker(data: dict[str, Any], path: Path | None = None) -> None:
    store.atomic_write_json(path or BLW_TRACKER_FILE, data)


def _child_key(child_name: str = "") -> str:
    clean = (child_name or "").strip()
    if clean:
        return clean
    fam = store.load_family_state()
    kids = fam.get("children") or []
    if kids and kids[0].get("name"):
        return str(kids[0]["name"]).strip()
    return "Baby"


def log_food_outcome(
    *,
    food_name: str,
    outcome: str,
    child_name: str = "",
    notes: str = "",
    prep_used: str = "",
    offered_date: str = "",
    path: Path | None = None,
) -> dict[str, Any]:
    clean_food = (food_name or "").strip()
    if not clean_food:
        return {"success": False, "error": "Provide food_name to log."}
    norm_outcome = (outcome or "").strip().lower()
    if norm_outcome not in VALID_OUTCOMES:
        return {"success": False, "error": "outcome must be one of: loved, accepted, rejected, reaction."}

    matched = _match_dataset_food(clean_food)
    canonical_name = matched["name"] if matched else clean_food.title()
    food_id = matched["id"] if matched else canonical_name.lower().replace(" ", "-")
    category = matched["category"] if matched else "Standard"

    data = load_blw_tracker(path)
    ckey = _child_key(child_name)
    child_bucket = data["children"].setdefault(ckey, {"foods": {}})
    foods_map: dict[str, Any] = child_bucket.setdefault("foods", {})

    existing = foods_map.get(food_id) or {
        "id": food_id,
        "name": canonical_name,
        "category": category,
        "attempts": 0,
        "rejections": 0,
        "outcome": norm_outcome,
        "lastOffered": "",
        "prepHistory": [],
        "notes": "",
    }
    existing["attempts"] = int(existing.get("attempts", 0)) + 1
    if norm_outcome == "rejected":
        existing["rejections"] = int(existing.get("rejections", 0)) + 1
    existing["outcome"] = norm_outcome
    existing["lastOffered"] = (offered_date or "").strip()[:10] or date.today().isoformat()
    if prep_used:
        hist = list(existing.get("prepHistory") or [])
        hist.append(prep_used.strip()[:120])
        existing["prepHistory"] = hist[-5:]
    if notes:
        existing["notes"] = notes.strip()[:240]

    foods_map[food_id] = existing
    save_blw_tracker(data, path)

    resp: dict[str, Any] = {
        "success": True,
        "childName": ckey,
        "entry": existing,
    }
    if norm_outcome == "reaction":
        resp["allergyWarning"] = ALLERGY_WARNING
    if norm_outcome == "rejected":
        resp["retryTip"] = (
            "Babies often need 8-15 low-pressure exposures before accepting a new flavor. "
            "Try pairing it with a familiar favorite or changing texture/temperature next week."
        )
    return resp


def get_blw_progress(child_name: str = "", *, path: Path | None = None) -> dict[str, Any]:
    data = load_blw_tracker(path)
    all_foods = _load_foods()
    total_allergens = sum(1 for f in all_foods if f.get("category") == "Allergen")
    ckey = _child_key(child_name)
    child_bucket = data.get("children", {}).get(ckey)
    if child_bucket is None and data.get("children"):
        first_key = next(iter(data["children"]))
        ckey = first_key
        child_bucket = data["children"][first_key]
    foods_map = (child_bucket or {}).get("foods") or {}

    entries = list(foods_map.values())
    loved = [e["name"] for e in entries if e.get("outcome") == "loved"]
    accepted = [e["name"] for e in entries if e.get("outcome") == "accepted"]
    rejected = [
        {"name": e["name"], "attempts": e.get("attempts", 1), "rejections": e.get("rejections", 1), "notes": e.get("notes", "")}
        for e in entries
        if e.get("outcome") == "rejected"
    ]
    reactions = [
        {"name": e["name"], "notes": e.get("notes", ""), "lastOffered": e.get("lastOffered", "")}
        for e in entries
        if e.get("outcome") == "reaction"
    ]
    allergens_cleared = [
        e["name"]
        for e in entries
        if e.get("category") == "Allergen" and e.get("outcome") in {"loved", "accepted"}
    ]
    return {
        "success": True,
        "childName": ckey,
        "foodsTriedCount": len(entries),
        "totalDatasetFoods": len(all_foods),
        "allergensClearedCount": len(allergens_cleared),
        "totalDatasetAllergens": total_allergens,
        "allergensCleared": sorted(allergens_cleared),
        "loved": sorted(loved),
        "accepted": sorted(accepted),
        "rejectionLog": rejected,
        "reactions": reactions,
    }


def reset_blw_tracker(child_name: str = "", *, confirmed: bool = False, path: Path | None = None) -> dict[str, Any]:
    if not confirmed:
        return {
            "success": False,
            "error": "Clearing the saved BLW food tracker requires explicit confirmation (confirmed=true).",
        }
    data = load_blw_tracker(path)
    if child_name:
        data.get("children", {}).pop(child_name.strip(), None)
    else:
        data = {"children": {}}
    save_blw_tracker(data, path)
    return {"success": True}


# ── Deterministic Readiness, 30-Day Plan & Choking Hazards ────────────────────

def _validate_age_window(
    age: float,
    rules: dict[str, Any],
    feeding_type: str | None,
) -> tuple[bool, dict[str, Any] | None]:
    is_early = int(age) in rules["earlyWindowMonths"] and age < rules["standardMinimumMonths"]
    if is_early and feeding_type is None:
        return False, {
            "success": False,
            "safetyStatus": "REQUIRES_FEEDING_TYPE",
            "message": "Baby is 5 months old. Please confirm whether feeding_type is 'formula' or 'exclusive_breastfeeding'.",
        }
    early_approved = is_early and feeding_type in rules["earlyWindowApprovedFeedingTypes"]
    if age < rules["standardMinimumMonths"] and not early_approved:
        is_eb = is_early and feeding_type == "exclusive_breastfeeding"
        return False, {
            "success": False,
            "safetyStatus": "BLOCKED_NOT_READY",
            "ageOk": False,
            "note": EXCLUSIVE_BREASTFEEDING_NOTE if is_eb else AGE_TOO_YOUNG_NOTE,
        }
    return early_approved, None


def _check_missing_milestones(
    milestones: dict[str, Any] | None,
    required_keys: list[str],
) -> tuple[dict[str, bool], list[str], dict[str, Any] | None]:
    norm_m = _normalize_milestones(milestones)
    missing = [key for key in required_keys if not norm_m.get(key)]
    if milestones is None or not missing:
        return norm_m, missing, None
    bullet_list = "\n".join(f"- Baby {MILESTONE_MESSAGES[k]}" for k in missing)
    return norm_m, missing, {
        "success": False,
        "safetyStatus": "BLOCKED_NOT_READY",
        "ageOk": True,
        "milestonesOk": False,
        "missingMilestones": missing,
        "note": (
            "Based on what you shared, your baby needs a little more time before starting solids. "
            "Every baby gets there on their own timeline:\n"
            f"{bullet_list}"
        ),
    }


def validate_readiness(
    *,
    age_months: float,
    milestones: dict[str, Any] | None = None,
    feeding_type: str | None = None,
) -> dict[str, Any]:
    try:
        age = float(age_months)
    except (TypeError, ValueError):
        return {"success": False, "error": "age_months must be a number between 0 and 24."}
    if age < 0 or age > 24:
        return {"success": False, "error": "age_months must be between 0 and 24."}

    g = _load_guidelines()
    rules = g["ageRules"]
    ft = (feeding_type or "").strip().lower() or None
    early_approved, age_err = _validate_age_window(age, rules, ft)
    if age_err is not None:
        return age_err

    norm_m, missing, ms_err = _check_missing_milestones(milestones, g["developmentalMilestones"]["required"])
    if ms_err is not None:
        return ms_err

    return {
        "success": True,
        "safetyStatus": "APPROVED",
        "ageOk": True,
        "milestonesOk": not missing if milestones is not None else None,
        "effectiveAgeMonths": rules["earlyWindowEffectiveAgeMonths"] if early_approved else age,
        "note": FORMULA_5M_DISCLAIMER if early_approved else None,
        "foodInterestNote": (
            FOOD_INTEREST_NOTE if (milestones is not None and not norm_m.get("showsInterestInFood")) else None
        ),
        "disclaimer": DISCLAIMER,
    }


def _filter_safe_foods(
    effective_age: float,
    diet_type: str = "standard",
    allergic_foods: list[str] | None = None,
) -> list[dict[str, Any]]:
    diet = (diet_type or "standard").strip().lower()
    if diet not in DIET_LEVEL:
        diet = "standard"
    allergy_set = {str(a).strip().lower() for a in (allergic_foods or []) if str(a).strip()}
    safe: list[dict[str, Any]] = []
    for food in _load_foods():
        if effective_age < float(food.get("minAgeMonths", 6)):
            continue
        if food["id"].lower() in allergy_set or food["name"].lower() in allergy_set:
            continue
        f_diet = str(food.get("dietaryType") or "vegan").lower()
        if DIET_LEVEL.get(f_diet, 2) < DIET_LEVEL[diet]:
            continue
        safe.append(food)
    return safe


def get_safe_foods(
    *,
    baby_name: str = "Baby",
    age_months: float,
    milestones: dict[str, Any],
    diet_type: str = "standard",
    allergic_foods: list[str] | None = None,
    feeding_type: str | None = None,
) -> dict[str, Any]:
    check = validate_readiness(age_months=age_months, milestones=milestones, feeding_type=feeding_type)
    if not check.get("success"):
        return check

    eff_age = float(check["effectiveAgeMonths"])
    foods = _filter_safe_foods(eff_age, diet_type=diet_type, allergic_foods=allergic_foods)
    formatted = [
        {
            "id": f["id"],
            "name": f["name"],
            "category": f["category"],
            "preparation": _prep_for_age(f.get("preparationByAge", {}), eff_age),
            "chokingHazardWarning": f.get("chokingHazardWarning"),
        }
        for f in foods
    ]
    return {
        "success": True,
        "safetyStatus": "APPROVED",
        "babyName": baby_name,
        "totalAvailableSafeFoods": len(formatted),
        "earlyDisclaimer": check.get("note"),
        "foodInterestNote": check.get("foodInterestNote"),
        "foods": formatted,
        "legend": {
            "allergenDayNote": MONITORING_INSTRUCTIONS,
            "allergyWarning": ALLERGY_WARNING,
            "disclaimer": DISCLAIMER,
        },
    }


def _is_meat(food: dict[str, Any]) -> bool:
    return food.get("category") == "Standard" and food.get("dietaryType") == "standard"


def _partition_shuffled_pools(
    foods: list[dict[str, Any]],
    rng: Any,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    allergens = [f for f in foods if f.get("category") == "Allergen"]
    non_meat_mild = [
        f for f in foods if f.get("category") == "Standard" and not _is_meat(f) and not f.get("chokingHazardWarning")
    ]
    non_meat_other = [
        f for f in foods if f.get("category") == "Standard" and not _is_meat(f) and bool(f.get("chokingHazardWarning"))
    ]
    meats = [f for f in foods if _is_meat(f)]
    for bucket in (allergens, non_meat_mild, non_meat_other, meats):
        rng.shuffle(bucket)
    return allergens, non_meat_mild + non_meat_other, meats


def _interleave_later_pool(
    non_meat_pool: list[dict[str, Any]],
    meats: list[dict[str, Any]],
    pre_pool: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not meats:
        return list(pre_pool)
    later: list[dict[str, Any]] = []
    ni = mi = 0
    while ni < len(non_meat_pool) or mi < len(meats):
        for _ in range(2):
            if ni < len(non_meat_pool):
                later.append(non_meat_pool[ni])
                ni += 1
        if mi < len(meats):
            later.append(meats[mi])
            mi += 1
    return later or list(pre_pool)


def _assemble_30_day_schedule(
    allergens: list[dict[str, Any]],
    pre_pool: list[dict[str, Any]],
    safe_later: list[dict[str, Any]],
    *,
    has_meats: bool,
) -> list[tuple[dict[str, Any], int | None]]:
    pre_idx = 0
    later_idx = 0
    schedule: list[tuple[dict[str, Any], int | None]] = []

    def _next_std() -> dict[str, Any]:
        nonlocal pre_idx, later_idx
        if len(schedule) < MEAT_START_DAY or not has_meats:
            food = pre_pool[pre_idx % len(pre_pool)]
            pre_idx += 1
            return food
        food = safe_later[later_idx % len(safe_later)]
        later_idx += 1
        return food

    def _append_std(count: int) -> None:
        for _ in range(count):
            if len(schedule) < 30:
                schedule.append((_next_std(), None))

    _append_std(2)
    for allergen in allergens:
        if len(schedule) >= 30:
            break
        for trial_day in (1, 2, 3):
            if len(schedule) < 30:
                schedule.append((allergen, trial_day))
        _append_std(3)
    _append_std(30 - len(schedule))
    return schedule


def build_30_day_plan(
    *,
    baby_name: str = "Baby",
    age_months: float,
    milestones: dict[str, Any],
    start_date: str = "",
    diet_type: str = "standard",
    allergic_foods: list[str] | None = None,
    feeding_type: str | None = None,
    seed: int | None = None,
) -> dict[str, Any]:
    check = validate_readiness(age_months=age_months, milestones=milestones, feeding_type=feeding_type)
    if not check.get("success"):
        return check

    eff_age = float(check["effectiveAgeMonths"])
    foods = _filter_safe_foods(eff_age, diet_type=diet_type, allergic_foods=allergic_foods)
    if not foods:
        return {"success": False, "error": "No safe foods matched the provided filters."}

    try:
        base_date = date.fromisoformat(start_date[:10]) if start_date else date.today()
    except ValueError:
        base_date = date.today()

    # Deterministic meal-plan shuffling when seeded; CSPRNG otherwise (non-cryptographic ordering).
    rng: Any = random.Random(seed) if seed is not None else secrets.SystemRandom()  # noqa: S311  # nosec B311
    allergens, non_meat_pool, meats = _partition_shuffled_pools(foods, rng)
    pre_pool = non_meat_pool or foods
    safe_later = _interleave_later_pool(non_meat_pool, meats, pre_pool)
    schedule = _assemble_30_day_schedule(allergens, pre_pool, safe_later, has_meats=bool(meats))

    plan = [
        {
            "day": idx + 1,
            "date": (base_date + timedelta(days=idx)).isoformat(),
            "food": food["name"],
            "preparation": _prep_for_age(food.get("preparationByAge", {}), eff_age),
            "category": f"Allergen ({trial_day}/3)" if trial_day else "Standard",
            "isAllergenFirstDay": trial_day == 1,
        }
        for idx, (food, trial_day) in enumerate(schedule)
    ]
    return {
        "success": True,
        "safetyStatus": "APPROVED",
        "babyName": baby_name,
        "startDate": base_date.isoformat(),
        "earlyDisclaimer": check.get("note"),
        "foodInterestNote": check.get("foodInterestNote"),
        "plan": plan,
        "legend": {
            "allergenDayNote": MONITORING_INSTRUCTIONS,
            "allergyWarning": ALLERGY_WARNING,
            "disclaimer": DISCLAIMER,
        },
    }


def get_choking_hazards(
    *,
    age_months: float,
    feeding_type: str | None = None,
    food_query: str = "",
) -> dict[str, Any]:
    check = validate_readiness(age_months=age_months, milestones=None, feeding_type=feeding_type)
    if not check.get("success"):
        return check

    eff_age = float(check["effectiveAgeMonths"])
    needle = (food_query or "").strip().lower()
    items = _load_foods()
    if needle:
        matches = [f for f in items if needle in f["name"].lower() or needle in f["id"].lower()]
    else:
        matches = [f for f in items if f.get("chokingHazardWarning")]

    rules = [
        {
            "id": f["id"],
            "name": f["name"],
            "chokingHazardWarning": f.get("chokingHazardWarning") or "Always serve soft enough to squish between two fingers.",
            "safePreparation": _prep_for_age(f.get("preparationByAge", {}), eff_age),
        }
        for f in matches
    ]
    return {
        "success": True,
        "safetyStatus": "APPROVED",
        "ageMonths": eff_age,
        "preparationRules": rules,
        "disclaimer": DISCLAIMER,
    }
