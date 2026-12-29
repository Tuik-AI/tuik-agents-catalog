"""JSON schemas for the four sandboxed parenting-agent tools (including living stash, BLW tracker & PDFs)."""

from __future__ import annotations

FAMILY_PROFILE_SCHEMA = {
    "name": "parenting_family_profile",
    "description": (
        "Read or update durable family memory for this parent (name, parent role mom/dad, preferred language, "
        "timezone, household setup, current goal, children's names/ages/allergies/routines, and family notes). "
        "Removing a child or resetting family data requires confirmed=true after explicit confirmation."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": [
                    "get",
                    "update_parent",
                    "upsert_child",
                    "remove_child",
                    "add_note",
                    "forget_note",
                    "reset_family",
                ],
                "description": "Operation to perform on the family profile.",
            },
            "parent_name": {"type": "string"},
            "parent_role": {"type": "string", "enum": ["mom", "dad", "parent", ""]},
            "language": {
                "type": "string",
                "description": "Preferred language code or name (e.g. en-US, pt-BR, es-MX, de-DE, ja-JP, ko-KR, or any language).",
            },
            "timezone": {"type": "string", "description": "IANA timezone such as Europe/Madrid, America/New_York."},
            "expecting": {"type": "boolean"},
            "due_date": {"type": "string"},
            "household": {"type": "string"},
            "goal": {"type": "string"},
            "child_name": {"type": "string"},
            "age": {"type": "string", "description": "Readable age such as '4 months' or '2.5 years'."},
            "birth_date": {"type": "string", "description": "YYYY-MM-DD if known."},
            "feeding_type": {"type": "string"},
            "allergies": {"type": "array", "items": {"type": "string"}},
            "sleep_notes": {"type": "string"},
            "soothe_notes": {"type": "string"},
            "routines": {"type": "string"},
            "notes": {"type": "string"},
            "topic": {"type": "string"},
            "query": {"type": "string", "description": "Note ID or matching phrase for forget_note."},
            "confirmed": {
                "type": "boolean",
                "description": "Must be true ONLY after the parent explicitly confirms remove_child or reset_family.",
            },
        },
        "required": ["action"],
    },
}

DAILY_LOG_SCHEMA = {
    "name": "parenting_daily_log",
    "description": (
        "Record or view daily baby & family diary entries (feeds, sleep, diapers, solids, symptoms, milestones, "
        "caregiver handoffs, visit prep) or export printable Caregiver Handoff / Pediatric Visit Prep PDFs."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["add", "list", "delete", "export_handoff_pdf", "export_visit_prep_pdf"],
                "description": "Log or PDF export action.",
            },
            "category": {
                "type": "string",
                "enum": [
                    "feed",
                    "sleep",
                    "diaper",
                    "solids",
                    "symptom",
                    "milestone",
                    "handoff",
                    "visit_prep",
                    "note",
                ],
            },
            "child_name": {"type": "string"},
            "summary": {"type": "string", "description": "Short human-readable summary of what happened."},
            "details": {"type": "string"},
            "happened_at": {"type": "string", "description": "Optional ISO timestamp or local time label."},
            "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            "entry_id": {"type": "string"},
            "extra_notes": {"type": "string", "description": "Optional house rules or sitter notes for handoff PDF."},
            "questions": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Questions for the doctor when exporting a pediatric visit prep PDF.",
            },
        },
        "required": ["action"],
    },
}

MILK_PLANNER_SCHEMA = {
    "name": "parenting_milk_planner",
    "description": (
        "Deterministic CDC & AAP pumped breastmilk helper with living stash persistence: check one bag, add/use "
        "saved bags (oz or mL), bulk import CSV, audit stash expiry/urgency, build a 7-day FIFO feeding schedule, "
        "or export a printable fridge-door 7-day FIFO PDF."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": [
                    "check_bag",
                    "add_bag",
                    "use_bag",
                    "import_csv",
                    "audit_stash",
                    "fifo_schedule",
                    "export_pdf",
                    "clear_stash",
                ],
            },
            "bag_id": {"type": "string", "description": "Optional bag label such as bag-1 or fridge-morning."},
            "pump_date": {"type": "string", "description": "YYYY-MM-DD or ISO datetime."},
            "location": {
                "type": "string",
                "enum": ["ambient", "fridge", "freezer", "ultra-freezer"],
            },
            "volume_oz": {"type": "number"},
            "volume_ml": {"type": "number", "description": "Optional volume in mL (auto-converted to oz)."},
            "notes": {"type": "string"},
            "csv_text": {"type": "string", "description": "CSV rows (id,pump_date,volume_oz,location) for import_csv."},
            "stash": {
                "type": "array",
                "description": "Optional explicit stash list; omit to use the parent's living saved stash.",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "pump_date": {"type": "string"},
                        "volume_oz": {"type": "number"},
                        "volume_ml": {"type": "number"},
                        "location": {"type": "string"},
                    },
                    "required": ["pump_date", "location"],
                },
            },
            "daily_target_oz": {"type": "number", "description": "Daily feeding target in oz (default 24)."},
            "confirmed": {
                "type": "boolean",
                "description": "Must be true ONLY after explicit confirmation for clear_stash.",
            },
        },
        "required": ["action"],
    },
}

BLW_PLANNER_SCHEMA = {
    "name": "parenting_blw_planner",
    "description": (
        "Deterministic WHO & AAP baby-led weaning & first-solids helper with persistent food & rejection tracking: "
        "validate readiness, list safe foods, build a 30-day plan, check choking-hazard cuts, log tried/rejected/"
        "reaction foods, inspect progress, or export a printable 30-day BLW fridge checklist PDF."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": [
                    "validate_readiness",
                    "safe_foods",
                    "plan_30_days",
                    "choking_hazards",
                    "log_food",
                    "progress",
                    "export_pdf",
                    "reset_tracker",
                ],
            },
            "baby_name": {"type": "string"},
            "child_name": {"type": "string"},
            "age_months": {"type": "number"},
            "feeding_type": {"type": "string", "enum": ["formula", "exclusive_breastfeeding"]},
            "diet_type": {"type": "string", "enum": ["standard", "vegetarian", "vegan"]},
            "allergic_foods": {"type": "array", "items": {"type": "string"}},
            "start_date": {"type": "string", "description": "YYYY-MM-DD start date for plan_30_days / export_pdf."},
            "food_query": {"type": "string", "description": "Optional food name filter for choking_hazards."},
            "food_name": {"type": "string", "description": "Food name for log_food."},
            "outcome": {
                "type": "string",
                "enum": ["loved", "accepted", "rejected", "reaction"],
                "description": "Baby's response for log_food.",
            },
            "prep_used": {"type": "string"},
            "notes": {"type": "string"},
            "offered_date": {"type": "string"},
            "confirmed": {
                "type": "boolean",
                "description": "Must be true ONLY after explicit confirmation for reset_tracker.",
            },
            "milestones": {
                "type": "object",
                "properties": {
                    "headControl": {"type": "boolean"},
                    "canSitWithMinimalSupport": {"type": "boolean"},
                    "reachAndGrab": {"type": "boolean"},
                    "showsInterestInFood": {"type": "boolean"},
                },
            },
        },
        "required": ["action"],
    },
}
