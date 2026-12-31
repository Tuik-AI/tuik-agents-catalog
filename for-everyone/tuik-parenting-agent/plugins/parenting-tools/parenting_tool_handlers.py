"""Tool handlers for parenting-tools plugin (JSON string output, never raises raw tracebacks)."""

from __future__ import annotations

import json
from typing import Any

import parenting_blw as blw
import parenting_milk as milk
import parenting_pdf as pdf_gen
import parenting_store as store


def _ok_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def _family_get(_args: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True, "family": store.load_family_state()}


def _family_remove_child(args: dict[str, Any]) -> dict[str, Any]:
    return store.remove_child(
        str(args.get("child_name") or args.get("name") or ""),
        confirmed=args.get("confirmed") is True,
    )


def _family_add_note(args: dict[str, Any]) -> dict[str, Any]:
    return store.add_family_note(
        str(args.get("notes") or args.get("text") or args.get("query") or ""),
        topic=str(args.get("topic") or "general"),
    )


def _family_forget_note(args: dict[str, Any]) -> dict[str, Any]:
    return store.forget_family_note(str(args.get("query") or args.get("notes") or ""))


def _family_reset(args: dict[str, Any]) -> dict[str, Any]:
    return store.reset_family(confirmed=args.get("confirmed") is True)


_FAMILY_ACTIONS = {
    "get": _family_get,
    "update_parent": store.update_parent_info,
    "upsert_child": store.upsert_child,
    "remove_child": _family_remove_child,
    "add_note": _family_add_note,
    "forget_note": _family_forget_note,
    "reset_family": _family_reset,
}


def handle_family_profile(args: dict[str, Any], **_kwargs: Any) -> str:
    payload = args or {}
    action = str(payload.get("action") or "get").strip().lower()
    fn = _FAMILY_ACTIONS.get(action)
    if fn is None:
        return _ok_json({"ok": False, "message": f"Unsupported action '{action}'."})
    return _ok_json(fn(payload))


def _daily_add(args: dict[str, Any]) -> dict[str, Any]:
    return store.add_log_entry(
        category=str(args.get("category") or "note"),
        summary=str(args.get("summary") or ""),
        child_name=str(args.get("child_name") or ""),
        happened_at=str(args.get("happened_at") or ""),
        details=str(args.get("details") or ""),
    )


def _daily_list(args: dict[str, Any]) -> dict[str, Any]:
    entries = store.query_daily_logs(
        child_name=str(args.get("child_name") or ""),
        category=str(args.get("category") or ""),
        limit=int(args.get("limit") or 20),
    )
    return {"ok": True, "count": len(entries), "entries": entries}


def _daily_delete(args: dict[str, Any]) -> dict[str, Any]:
    return store.delete_log_entry(str(args.get("entry_id") or ""))


def _daily_export_handoff_pdf(args: dict[str, Any]) -> dict[str, Any]:
    fam = store.load_family_state()
    logs = store.query_daily_logs(child_name=str(args.get("child_name") or ""), limit=15)
    out = pdf_gen.render_handoff_pdf(fam, logs, extra_notes=str(args.get("extra_notes") or ""))
    return {"ok": True, "pdf_path": str(out), "media_directive": f"MEDIA:{out}"}


def _daily_export_visit_prep_pdf(args: dict[str, Any]) -> dict[str, Any]:
    fam = store.load_family_state()
    logs = store.query_daily_logs(child_name=str(args.get("child_name") or ""), limit=25)
    qs = args.get("questions") if isinstance(args.get("questions"), list) else []
    out = pdf_gen.render_visit_prep_pdf(fam, logs, questions=[str(q) for q in qs])
    return {"ok": True, "pdf_path": str(out), "media_directive": f"MEDIA:{out}"}


_DAILY_LOG_ACTIONS = {
    "add": _daily_add,
    "list": _daily_list,
    "delete": _daily_delete,
    "export_handoff_pdf": _daily_export_handoff_pdf,
    "export_visit_prep_pdf": _daily_export_visit_prep_pdf,
}


def handle_daily_log(args: dict[str, Any], **_kwargs: Any) -> str:
    payload = args or {}
    action = str(payload.get("action") or "list").strip().lower()
    fn = _DAILY_LOG_ACTIONS.get(action)
    if fn is None:
        return _ok_json({"ok": False, "message": f"Unsupported action '{action}'."})
    return _ok_json(fn(payload))


def _milk_check_bag(args: dict[str, Any]) -> dict[str, Any]:
    return milk.check_bag_safety(
        pump_date=str(args.get("pump_date") or args.get("pumpDate") or ""),
        location=str(args.get("location") or ""),
        volume_oz=float(args.get("volume_oz") or args.get("volumeInOz") or 0.0),
        volume_ml=args.get("volume_ml"),
    )


def _milk_add_bag(args: dict[str, Any]) -> dict[str, Any]:
    return milk.add_bag_to_stash(
        pump_date=str(args.get("pump_date") or args.get("pumpDate") or ""),
        location=str(args.get("location") or ""),
        volume_oz=args.get("volume_oz"),
        volume_ml=args.get("volume_ml"),
        bag_id=str(args.get("bag_id") or ""),
        notes=str(args.get("notes") or ""),
    )


def _milk_use_bag(args: dict[str, Any]) -> dict[str, Any]:
    return milk.use_bag_from_stash(
        bag_id=str(args.get("bag_id") or ""),
        volume_oz=args.get("volume_oz"),
        volume_ml=args.get("volume_ml"),
    )


def _milk_import_csv(args: dict[str, Any]) -> dict[str, Any]:
    return milk.import_stash_csv(str(args.get("csv_text") or ""))


def _milk_audit_stash(args: dict[str, Any]) -> dict[str, Any]:
    return milk.audit_stash(args.get("stash"))


def _milk_fifo_schedule(args: dict[str, Any]) -> dict[str, Any]:
    target = float(args.get("daily_target_oz") or args.get("dailyTargetOz") or 24.0)
    return milk.calculate_fifo_schedule(args.get("stash"), daily_target_oz=target)


def _milk_export_pdf(args: dict[str, Any]) -> dict[str, Any]:
    target = float(args.get("daily_target_oz") or args.get("dailyTargetOz") or 24.0)
    stash = args.get("stash")
    fifo = milk.calculate_fifo_schedule(stash, daily_target_oz=target)
    if not fifo.get("success"):
        return fifo
    audit = milk.audit_stash(stash)
    out = pdf_gen.render_milk_schedule_pdf(fifo, audit)
    return {
        "success": True,
        "pdf_path": str(out),
        "media_directive": f"MEDIA:{out}",
        "summary": audit.get("summary"),
    }


def _milk_clear_stash(args: dict[str, Any]) -> dict[str, Any]:
    return milk.clear_saved_stash(confirmed=args.get("confirmed") is True)


_MILK_ACTIONS = {
    "check_bag": _milk_check_bag,
    "add_bag": _milk_add_bag,
    "use_bag": _milk_use_bag,
    "import_csv": _milk_import_csv,
    "audit_stash": _milk_audit_stash,
    "fifo_schedule": _milk_fifo_schedule,
    "export_pdf": _milk_export_pdf,
    "clear_stash": _milk_clear_stash,
}


def handle_milk_planner(args: dict[str, Any], **_kwargs: Any) -> str:
    payload = args or {}
    action = str(payload.get("action") or "").strip().lower()
    fn = _MILK_ACTIONS.get(action)
    if fn is None:
        return _ok_json({"success": False, "error": f"Unsupported action '{action}'."})
    return _ok_json(fn(payload))


def _blw_log_food(args: dict[str, Any]) -> dict[str, Any]:
    return blw.log_food_outcome(
        food_name=str(args.get("food_name") or ""),
        outcome=str(args.get("outcome") or ""),
        child_name=str(args.get("child_name") or args.get("baby_name") or ""),
        notes=str(args.get("notes") or ""),
        prep_used=str(args.get("prep_used") or ""),
        offered_date=str(args.get("offered_date") or ""),
    )


def _blw_progress(args: dict[str, Any]) -> dict[str, Any]:
    return blw.get_blw_progress(str(args.get("child_name") or args.get("baby_name") or ""))


def _blw_reset_tracker(args: dict[str, Any]) -> dict[str, Any]:
    return blw.reset_blw_tracker(
        str(args.get("child_name") or args.get("baby_name") or ""),
        confirmed=args.get("confirmed") is True,
    )


def _blw_validate_readiness(args: dict[str, Any], age: Any, feeding_type: Any, milestones: Any) -> dict[str, Any]:
    _ = args
    return blw.validate_readiness(age_months=age, milestones=milestones, feeding_type=feeding_type)


def _blw_safe_foods(args: dict[str, Any], age: Any, feeding_type: Any, milestones: Any) -> dict[str, Any]:
    if not isinstance(milestones, dict):
        return {"success": False, "error": "milestones object is required for safe_foods."}
    return blw.get_safe_foods(
        baby_name=str(args.get("baby_name") or args.get("child_name") or "Baby"),
        age_months=age,
        milestones=milestones,
        diet_type=str(args.get("diet_type") or "standard"),
        allergic_foods=args.get("allergic_foods") or [],
        feeding_type=feeding_type,
    )


def _blw_plan_or_pdf(
    args: dict[str, Any],
    age: Any,
    feeding_type: Any,
    milestones: Any,
    *,
    export_pdf: bool,
) -> dict[str, Any]:
    if not isinstance(milestones, dict):
        return {"success": False, "error": "milestones object is required for 30-day plans."}
    plan = blw.build_30_day_plan(
        baby_name=str(args.get("baby_name") or args.get("child_name") or "Baby"),
        age_months=age,
        milestones=milestones,
        start_date=str(args.get("start_date") or ""),
        diet_type=str(args.get("diet_type") or "standard"),
        allergic_foods=args.get("allergic_foods") or [],
        feeding_type=feeding_type,
    )
    if not export_pdf or not plan.get("success"):
        return plan
    out = pdf_gen.render_blw_checklist_pdf(plan)
    return {
        "success": True,
        "safetyStatus": plan["safetyStatus"],
        "babyName": plan["babyName"],
        "pdf_path": str(out),
        "media_directive": f"MEDIA:{out}",
        "firstWeekPreview": plan["plan"][:7],
        "legend": plan["legend"],
    }


def _blw_choking_hazards(args: dict[str, Any], age: Any, feeding_type: Any, milestones: Any) -> dict[str, Any]:
    _ = milestones
    return blw.get_choking_hazards(
        age_months=age,
        feeding_type=feeding_type,
        food_query=str(args.get("food_query") or ""),
    )


_BLW_DIRECT_ACTIONS = {
    "log_food": _blw_log_food,
    "progress": _blw_progress,
    "reset_tracker": _blw_reset_tracker,
}
_BLW_AGE_ACTIONS = {
    "validate_readiness": _blw_validate_readiness,
    "safe_foods": _blw_safe_foods,
    "plan_30_days": lambda a, age, ft, ms: _blw_plan_or_pdf(a, age, ft, ms, export_pdf=False),
    "export_pdf": lambda a, age, ft, ms: _blw_plan_or_pdf(a, age, ft, ms, export_pdf=True),
    "choking_hazards": _blw_choking_hazards,
}


def handle_blw_planner(args: dict[str, Any], **_kwargs: Any) -> str:
    payload = args or {}
    action = str(payload.get("action") or "").strip().lower()
    direct_fn = _BLW_DIRECT_ACTIONS.get(action)
    if direct_fn is not None:
        return _ok_json(direct_fn(payload))

    age_fn = _BLW_AGE_ACTIONS.get(action)
    if age_fn is None:
        return _ok_json({"success": False, "error": f"Unsupported action '{action}'."})

    age = payload.get("age_months") if payload.get("age_months") is not None else payload.get("ageMonths")
    if age is None:
        return _ok_json({"success": False, "error": "age_months is required for this action."})
    feeding_type = payload.get("feeding_type") or payload.get("feedingType")
    milestones = payload.get("milestones") or payload.get("developmentalMilestones")
    return _ok_json(age_fn(payload, age, feeding_type, milestones))
