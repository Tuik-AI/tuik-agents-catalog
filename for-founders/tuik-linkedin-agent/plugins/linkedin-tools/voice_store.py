"""Voice profile, style examples, and negative examples (max 4 + 2)."""

from __future__ import annotations

from typing import Any

from store_paths import (
    MAX_NEGATIVE_EXAMPLES,
    MAX_STYLE_EXAMPLES,
    _now_iso,
    _read_json,
    _voice_path,
    _write_json,
)

_VOICE_KINDS = {"post", "article", "comment", "newsletter"}


def _default_voice_state() -> dict[str, Any]:
    return {
        "updated_at": "",
        "examples": [],
        "negative_examples": [],
        "profile": {
            "filled": False,
            "author_name": "",
            "brand_or_personal": "personal",
            "role_headline": "",
            "target_audience": "",
            "language": "English",
            "tone_summary": "",
            "hook_preferences": "",
            "sentence_rhythm": "",
            "signature_phrases": [],
            "never_say": [],
            "emoji_policy": "none_or_minimal",
            "hashtag_policy": "0_to_2",
            "cta_policy": "none_or_specific_question",
            "follower_tier": "under_5k",
            "content_pillars": [],
        },
    }


def _pick_slot(existing: list[dict[str, Any]], max_slots: int, slot: int | None) -> tuple[int | None, dict[str, Any] | None]:
    if slot is not None:
        try:
            slot_num = int(slot)
        except (TypeError, ValueError):
            return None, {"ok": False, "error": f"Slot must be between 1 and {max_slots}."}
        if not 1 <= slot_num <= max_slots:
            return None, {"ok": False, "error": f"Slot must be between 1 and {max_slots}."}
        return slot_num, None
    used = {int(e.get("slot", 0)) for e in existing}
    free = [s for s in range(1, max_slots + 1) if s not in used]
    if not free:
        return None, {
            "ok": False,
            "error": f"All {max_slots} slots are full. Pass slot=1..{max_slots} to replace one, or reset first.",
        }
    return free[0], None


def _slot_error(err: dict[str, Any] | None, count_key: str, count: int, max_slots: int) -> dict[str, Any]:
    out: dict[str, Any] = dict(err or {"ok": False, "error": "Slot unavailable."})
    out[count_key] = count
    out["max_examples" if count_key == "example_count" else "max_negative_examples"] = max_slots
    return out


def get_voice_state() -> dict[str, Any]:
    state = _read_json(_voice_path(), None)
    if not isinstance(state, dict):
        state = _default_voice_state()
    examples = state.get("examples") or []
    neg_examples = state.get("negative_examples") or []
    profile = state.get("profile") or {}
    return {
        "example_count": len(examples),
        "max_examples": MAX_STYLE_EXAMPLES,
        "negative_example_count": len(neg_examples),
        "max_negative_examples": MAX_NEGATIVE_EXAMPLES,
        "ready_for_writing": len(examples) >= 1 or bool(profile.get("filled")),
        "profile_filled": bool(profile.get("filled")),
        "updated_at": state.get("updated_at", ""),
        "profile": profile,
        "examples": examples,
        "negative_examples": neg_examples,
    }


def _build_example(
    text: str,
    *,
    title: str,
    kind: str,
    slot: int,
    source_url: str,
) -> dict[str, Any]:
    clean_kind = (kind or "post").strip().lower()
    if clean_kind not in _VOICE_KINDS:
        clean_kind = "post"
    return {
        "slot": slot,
        "title": (title or text.splitlines()[0][:70]).strip(),
        "kind": clean_kind,
        "text": text,
        "source_url": (source_url or "").strip(),
        "word_count": len(text.split()),
        "saved_at": _now_iso(),
    }


def save_style_example(
    text: str,
    *,
    title: str = "",
    kind: str = "post",
    slot: int | None = None,
    source_url: str = "",
) -> dict[str, Any]:
    clean = (text or "").strip()
    if len(clean) < 40:
        return {
            "ok": False,
            "error": "Please share a fuller example (at least a few sentences) so I can accurately learn your writing style.",
        }
    clean = clean[:12000]
    state = _read_json(_voice_path(), _default_voice_state())
    examples: list[dict[str, Any]] = list(state.get("examples") or [])

    target_slot, slot_err = _pick_slot(examples, MAX_STYLE_EXAMPLES, slot)
    if target_slot is None:
        return _slot_error(slot_err, "example_count", len(examples), MAX_STYLE_EXAMPLES)

    entry = _build_example(clean, title=title, kind=kind, slot=target_slot, source_url=source_url)
    examples = [e for e in examples if int(e.get("slot", 0)) != target_slot]
    examples.append(entry)
    examples.sort(key=lambda e: int(e.get("slot", 0)))

    state["examples"] = examples[:MAX_STYLE_EXAMPLES]
    state["updated_at"] = _now_iso()
    _write_json(_voice_path(), state)
    return {
        "ok": True,
        "saved_slot": target_slot,
        "example_count": len(state["examples"]),
        "max_examples": MAX_STYLE_EXAMPLES,
        "remaining_slots": MAX_STYLE_EXAMPLES - len(state["examples"]),
        "entry": {k: v for k, v in entry.items() if k != "text"},
    }


def save_voice_profile(profile_updates: dict[str, Any]) -> dict[str, Any]:
    state = _read_json(_voice_path(), _default_voice_state())
    profile = dict(state.get("profile") or _default_voice_state()["profile"])
    allowed_keys = set(_default_voice_state()["profile"].keys())
    for key, value in (profile_updates or {}).items():
        if key in allowed_keys and value is not None:
            profile[key] = value
    profile["filled"] = True
    state["profile"] = profile
    state["updated_at"] = _now_iso()
    _write_json(_voice_path(), state)
    return {
        "ok": True,
        "profile_filled": True,
        "example_count": len(state.get("examples") or []),
        "profile": profile,
    }


def save_negative_example(
    text: str,
    *,
    reason: str = "",
    title: str = "",
    slot: int | None = None,
) -> dict[str, Any]:
    clean = (text or "").strip()
    if len(clean) < 25:
        return {
            "ok": False,
            "error": "Please share at least a couple of sentences of the style/post you dislike so I know what to avoid.",
        }
    clean = clean[:6000]
    state = _read_json(_voice_path(), _default_voice_state())
    neg_examples: list[dict[str, Any]] = list(state.get("negative_examples") or [])

    target_slot, slot_err = _pick_slot(neg_examples, MAX_NEGATIVE_EXAMPLES, slot)
    if target_slot is None:
        return _slot_error(slot_err, "negative_example_count", len(neg_examples), MAX_NEGATIVE_EXAMPLES)

    entry = {
        "slot": target_slot,
        "title": (title or clean.splitlines()[0][:70]).strip(),
        "reason": (reason or "").strip()[:400],
        "text": clean,
        "saved_at": _now_iso(),
    }
    neg_examples = [e for e in neg_examples if int(e.get("slot", 0)) != target_slot]
    neg_examples.append(entry)
    neg_examples.sort(key=lambda e: int(e.get("slot", 0)))

    state["negative_examples"] = neg_examples[:MAX_NEGATIVE_EXAMPLES]
    state["updated_at"] = _now_iso()
    _write_json(_voice_path(), state)
    return {
        "ok": True,
        "saved_slot": target_slot,
        "negative_example_count": len(state["negative_examples"]),
        "max_negative_examples": MAX_NEGATIVE_EXAMPLES,
        "remaining_slots": MAX_NEGATIVE_EXAMPLES - len(state["negative_examples"]),
        "entry": {k: v for k, v in entry.items() if k != "text"},
    }


def reset_voice_state(
    *,
    clear_examples: bool = True,
    clear_profile: bool = False,
    clear_negative_examples: bool = False,
) -> dict[str, Any]:
    state = _read_json(_voice_path(), _default_voice_state())
    if clear_examples:
        state["examples"] = []
    if clear_negative_examples:
        state["negative_examples"] = []
    if clear_profile:
        state["profile"] = _default_voice_state()["profile"]
    state["updated_at"] = _now_iso()
    _write_json(_voice_path(), state)
    return {
        "ok": True,
        "example_count": len(state.get("examples") or []),
        "negative_example_count": len(state.get("negative_examples") or []),
        "profile_filled": bool((state.get("profile") or {}).get("filled")),
    }
