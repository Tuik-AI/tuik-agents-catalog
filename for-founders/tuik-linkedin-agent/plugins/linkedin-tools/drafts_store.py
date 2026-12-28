"""Local draft scratchpad before Zernio publishing."""

from __future__ import annotations

from datetime import UTC, datetime
import secrets
from typing import Any

from store_paths import (
    MAX_DRAFTS,
    _drafts_path,
    _norm_draft_text,
    _now_iso,
    _read_json,
    _strip_telegram_quote_block,
    _write_json,
)

_LOCAL_STATUSES = {"draft", "ready", "scheduled", "published"}
_UNSET: Any = object()


def _clean_optional_str(value: Any) -> str:
    if value is _UNSET or value is None:
        return ""
    return str(value).strip()


def _coerce_status(status: str) -> str:
    clean = (status or "draft").strip().lower() or "draft"
    if clean not in _LOCAL_STATUSES:
        return "draft"
    # Local draft saves must never fake a publish; only a Zernio result may mark it published.
    return "draft" if clean == "published" else clean


def _new_draft_record(
    *,
    clean: str,
    title: str,
    status: str,
    now_iso: str,
    first_comment: str = "",
    formula: str = "",
    audit_score: int | None = None,
    zernio_post_id: str = "",
    post_url: str = "",
    image_path: str = "",
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": f"dr_{int(datetime.now(UTC).timestamp()) % 1000000}_{secrets.token_hex(2)}",
        "title": title,
        "content": clean,
        "first_comment": first_comment.strip(),
        "formula": formula.strip(),
        "audit_score": audit_score,
        "status": status,
        "published": status == "published",
        "zernio_post_id": zernio_post_id.strip(),
        "image_path": image_path.strip(),
        "char_count": len(clean),
        "word_count": len(clean.split()),
        "saved_at": now_iso,
    }
    if post_url:
        item["post_url"] = post_url.strip()
    return item


def _find_matching_draft_index(
    drafts: list[dict[str, Any]],
    clean_title: str,
    target_norm: str,
) -> int:
    target_head = target_norm[:100]
    for idx, existing in enumerate(drafts):
        if not isinstance(existing, dict):
            continue
        if str(existing.get("status") or "draft").lower() != "draft":
            continue
        ex_norm = _norm_draft_text(str(existing.get("content") or ""))
        same_content = ex_norm == target_norm or (len(target_head) >= 40 and ex_norm.startswith(target_head))
        same_title_head = (
            bool(clean_title)
            and str(existing.get("title") or "").strip().lower() == clean_title.lower()
            and ex_norm[:40] == target_norm[:40]
        )
        if same_content or same_title_head:
            return idx
    return -1


def _update_existing_draft(
    existing: dict[str, Any],
    *,
    clean: str,
    clean_title: str,
    clean_status: str,
    now_iso: str,
    first_comment: Any,
    formula: Any,
    audit_score: int | None,
    zernio_post_id: Any,
    image_path: Any,
) -> None:
    existing.update(
        {
            "title": clean_title,
            "content": clean,
            "status": clean_status,
            "published": clean_status == "published",
            "char_count": len(clean),
            "word_count": len(clean.split()),
            "updated_at": now_iso,
        }
    )
    for field, value in (
        ("first_comment", first_comment),
        ("formula", formula),
        ("zernio_post_id", zernio_post_id),
        ("image_path", image_path),
    ):
        if value is _UNSET:
            continue
        existing[field] = "" if value is None else str(value).strip()
    if audit_score is not None:
        existing["audit_score"] = audit_score


def save_draft(
    *,
    content: str,
    title: str = "",
    formula: str | None = _UNSET,
    first_comment: str | None = _UNSET,
    audit_score: int | None = None,
    status: str = "draft",
    zernio_post_id: str | None = _UNSET,
    image_path: str | None = _UNSET,
) -> dict[str, Any]:
    clean = _strip_telegram_quote_block(content)
    if not clean:
        return {"ok": False, "error": "Draft content cannot be empty."}
    data = _read_json(_drafts_path(), {"drafts": []})
    drafts: list[dict[str, Any]] = list(data.get("drafts") or [])
    clean_status = _coerce_status(status)
    clean_title = (title or clean.splitlines()[0][:70]).strip()
    now_iso = _now_iso()

    match_idx = _find_matching_draft_index(drafts, clean_title, _norm_draft_text(clean))
    if match_idx >= 0:
        existing = drafts.pop(match_idx)
        _update_existing_draft(
            existing,
            clean=clean,
            clean_title=clean_title,
            clean_status=clean_status,
            now_iso=now_iso,
            first_comment=first_comment,
            formula=formula,
            audit_score=audit_score,
            zernio_post_id=zernio_post_id,
            image_path=image_path,
        )
        drafts.insert(0, existing)
        data["drafts"] = drafts[:MAX_DRAFTS]
        _write_json(_drafts_path(), data)
        return {"ok": True, "updated": True, "draft": existing}

    item = _new_draft_record(
        clean=clean,
        title=clean_title,
        status=clean_status,
        now_iso=now_iso,
        first_comment=_clean_optional_str(first_comment),
        formula=_clean_optional_str(formula),
        audit_score=audit_score,
        zernio_post_id=_clean_optional_str(zernio_post_id),
        image_path=_clean_optional_str(image_path),
    )
    drafts.insert(0, item)
    data["drafts"] = drafts[:MAX_DRAFTS]
    _write_json(_drafts_path(), data)
    return {"ok": True, "draft": item}


def list_drafts(limit: int = 8) -> dict[str, Any]:
    data = _read_json(_drafts_path(), {"drafts": []})
    normalized: list[dict[str, Any]] = []
    for draft in list(data.get("drafts") or []):
        if not isinstance(draft, dict):
            continue
        item = dict(draft)
        item["published"] = bool(item.get("published")) or str(item.get("status") or "").lower() == "published"
        normalized.append(item)
    n = max(1, min(int(limit or 8), 20))
    return {"total": len(normalized), "drafts": normalized[:n]}


def _match_delete_indices(drafts: list[dict[str, Any]], query: str) -> list[int]:
    q_low = query.lower()
    exact = [i for i, d in enumerate(drafts) if str(d.get("title") or "").strip().lower() == q_low]
    if exact:
        return exact
    return [
        i
        for i, d in enumerate(drafts)
        if q_low in str(d.get("title") or "").lower() or q_low in str(d.get("content") or "").lower()
    ]


def _resolve_delete_target(
    drafts: list[dict[str, Any]],
    did: str,
    query: str,
) -> tuple[int, dict[str, Any] | None]:
    if did:
        idx = next((i for i, d in enumerate(drafts) if str(d.get("id") or "") == did), -1)
        if idx >= 0:
            return idx, None
    if query:
        matches = _match_delete_indices(drafts, query)
        if len(matches) == 1:
            return matches[0], None
        if len(matches) > 1:
            titles = [str(drafts[i].get("title") or "Untitled") for i in matches[:5]]
            return -1, {
                "ok": False,
                "ambiguous": True,
                "matches": titles,
                "error": f"Multiple drafts match '{query}': {', '.join(titles)}. Ask which exact one to delete.",
            }
    return -1, {"ok": False, "error": f"No saved draft matched '{did or query}'."}


def delete_draft(*, draft_id: str = "", title_or_query: str = "") -> dict[str, Any]:
    did = (draft_id or "").strip()
    query = (title_or_query or "").strip()
    if not did and not query:
        return {"ok": False, "error": "Provide a draft title or phrase to identify which draft to delete."}

    data = _read_json(_drafts_path(), {"drafts": []})
    drafts = [d for d in (data.get("drafts") or []) if isinstance(d, dict)]
    if not drafts:
        return {"ok": False, "error": "There are no saved drafts to delete."}

    target_idx, err = _resolve_delete_target(drafts, did, query)
    if err is not None or target_idx < 0:
        return err or {"ok": False, "error": "Draft not found."}

    removed = drafts.pop(target_idx)
    data["drafts"] = drafts
    _write_json(_drafts_path(), data)
    return {
        "ok": True,
        "deleted_title": str(removed.get("title") or "Untitled"),
        "remaining": len(drafts),
    }


def _apply_published_fields(
    item: dict[str, Any],
    *,
    new_status: str,
    is_pub: bool,
    now_iso: str,
    zernio_post_id: str,
    post_url: str,
    scheduled_for: str,
    image_path: str,
) -> None:
    item["status"] = new_status
    item["published"] = is_pub
    if zernio_post_id:
        item["zernio_post_id"] = str(zernio_post_id).strip()
    if post_url:
        item["post_url"] = str(post_url).strip()
    if image_path and not item.get("image_path"):
        item["image_path"] = str(image_path).strip()
    if is_pub:
        item["published_at"] = now_iso
    elif scheduled_for:
        item["scheduled_for"] = str(scheduled_for).strip()
    item["updated_at"] = now_iso


def _matching_draft_items(drafts: list[dict[str, Any]], clean: str) -> list[dict[str, Any]]:
    target_norm = _norm_draft_text(clean)
    target_head = target_norm[:100]
    return [
        d
        for d in drafts
        if isinstance(d, dict)
        and (
            _norm_draft_text(str(d.get("content") or "")) == target_norm
            or (len(target_head) >= 40 and _norm_draft_text(str(d.get("content") or "")).startswith(target_head))
        )
    ]


def mark_draft_published(
    *,
    content: str,
    mode: str = "now",
    zernio_post_id: str = "",
    post_url: str = "",
    scheduled_for: str = "",
    image_path: str = "",
) -> dict[str, Any]:
    clean = _strip_telegram_quote_block(content)
    if not clean:
        return {"ok": False, "updated": False}
    new_status = "scheduled" if mode == "schedule" else "published"
    is_pub = new_status == "published"
    now_iso = _now_iso()
    data = _read_json(_drafts_path(), {"drafts": []})
    drafts: list[dict[str, Any]] = list(data.get("drafts") or [])
    matched_items = _matching_draft_items(drafts, clean)

    if matched_items:
        primary = matched_items[0]
        for item in matched_items:
            if item is not primary and str(item.get("status") or "").lower() != "draft":
                continue
            _apply_published_fields(
                item,
                new_status=new_status,
                is_pub=is_pub,
                now_iso=now_iso,
                zernio_post_id=zernio_post_id,
                post_url=post_url,
                scheduled_for=scheduled_for,
                image_path=image_path,
            )
        if len(matched_items) > 1:
            drop_ids = {id(x) for x in matched_items[1:] if str(x.get("id") or "") != str(primary.get("id") or "")}
            drafts = [d for d in drafts if id(d) not in drop_ids]
        matched = primary
    else:
        matched = _new_draft_record(
            clean=clean,
            title=clean.splitlines()[0][:70].strip(),
            status=new_status,
            now_iso=now_iso,
            zernio_post_id=zernio_post_id,
            post_url=post_url,
            image_path=image_path,
        )
        if is_pub:
            matched["published_at"] = now_iso
        elif scheduled_for:
            matched["scheduled_for"] = str(scheduled_for).strip()
        drafts.insert(0, matched)

    data["drafts"] = drafts[:MAX_DRAFTS]
    _write_json(_drafts_path(), data)
    return {"ok": True, "updated": True, "draft_id": matched.get("id"), "status": new_status, "published": is_pub}
