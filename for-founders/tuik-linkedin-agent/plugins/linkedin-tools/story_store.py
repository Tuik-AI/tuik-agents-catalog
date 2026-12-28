"""Story bank of real receipts, numbers, scars, and defended stances."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from store_paths import MAX_STORY_ENTRIES, _now_iso, _read_json, _story_path, _write_json

_STORY_CATEGORIES = {"story", "receipt", "scar", "position", "milestone", "client_result", "personal"}


def get_story_bank() -> dict[str, Any]:
    data = _read_json(_story_path(), {"updated_at": "", "entries": []})
    entries = data.get("entries") or []
    return {"count": len(entries), "updated_at": data.get("updated_at", ""), "entries": entries}


def save_story_entry(
    *,
    category: str,
    summary: str,
    numbers_or_receipts: str = "",
    people_or_entities: str = "",
    lesson_or_stance: str = "",
) -> dict[str, Any]:
    clean_sum = (summary or "").strip()
    if not clean_sum:
        return {"ok": False, "error": "Story summary cannot be empty."}
    clean_cat = (category or "story").strip().lower()
    if clean_cat not in _STORY_CATEGORIES:
        clean_cat = "story"
    data = _read_json(_story_path(), {"updated_at": "", "entries": []})
    entries: list[dict[str, Any]] = list(data.get("entries") or [])
    entry = {
        "id": f"st_{len(entries) + 1:03d}_{int(datetime.now(UTC).timestamp()) % 10000}",
        "category": clean_cat,
        "summary": clean_sum[:1500],
        "numbers_or_receipts": (numbers_or_receipts or "").strip()[:500],
        "people_or_entities": (people_or_entities or "").strip()[:300],
        "lesson_or_stance": (lesson_or_stance or "").strip()[:500],
        "saved_at": _now_iso(),
    }
    entries.append(entry)
    data["entries"] = entries[-MAX_STORY_ENTRIES:]
    data["updated_at"] = _now_iso()
    _write_json(_story_path(), data)
    return {"ok": True, "count": len(data["entries"]), "entry": entry}
