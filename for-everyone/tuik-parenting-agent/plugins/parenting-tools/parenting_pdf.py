"""Zero-dependency pure-Python PDF 1.4 generator for fridge-ready parenting checklists & sheets.

Produces clean, searchable, multi-page A4/Letter vector PDFs saved atomically under
``<profile>/workspace/exports/`` so Telegram delivers them natively via ``MEDIA:<path>``.
"""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime
import os
from pathlib import Path
import re
import tempfile
import textwrap
from typing import Any

PROFILE_DIR = Path(__file__).resolve().parents[2]
EXPORTS_DIR = PROFILE_DIR / "workspace" / "exports"

_PAGE_W = 595.0  # A4 width (pt)
_PAGE_H = 842.0  # A4 height (pt)
_MARGIN_X = 44.0
_MARGIN_BOTTOM = 48.0
_CONTENT_W = _PAGE_W - 2 * _MARGIN_X

# Map common Unicode punctuation/symbols to clean WinAnsi equivalents so PDF text never breaks.
_CHAR_MAP = str.maketrans({
    "—": "-",
    "–": "-",
    "“": '"',
    "”": '"',
    "‘": "'",
    "’": "'",
    "…": "...",
    "•": "*",
    "·": "-",
    "×": "x",
    "≤": "<=",
    "≥": ">=",
    "→": "->",
    "☐": "[ ]",
    "☑": "[x]",
    "✓": "[x]",
    "⚠": "(!)",
})


def _pdf_text(text: str) -> str:
    cleaned = (text or "").translate(_CHAR_MAP)
    cleaned = re.sub(r"[\x00-\x08\x0b-\x1f]", " ", cleaned)
    encoded = cleaned.encode("cp1252", errors="replace").decode("cp1252")
    return encoded.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap(text: str, width_chars: int) -> list[str]:
    out: list[str] = []
    for para in (text or "").splitlines() or [""]:
        if not para.strip():
            out.append("")
            continue
        out.extend(textwrap.wrap(para.strip(), width=max(20, width_chars)) or [""])
    return out


class _PdfDoc:
    """Minimal multi-page vector PDF 1.4 canvas with Helvetica + Helvetica-Bold."""

    def __init__(self, title: str, subtitle: str = "", accent_rgb: tuple[float, float, float] = (0.76, 0.34, 0.28)) -> None:
        self.title = title
        self.subtitle = subtitle
        self.accent_rgb = accent_rgb
        self.pages: list[list[str]] = []
        self.y = _PAGE_H
        self._start_page(first=True)

    def _start_page(self, *, first: bool = False) -> None:
        ops: list[str] = []
        r, g, b = self.accent_rgb
        if first:
            # Warm header banner
            ops.append(f"{r:.3f} {g:.3f} {b:.3f} rg 0 {_PAGE_H - 76:.1f} {_PAGE_W:.1f} 76 re f")
            ops.append(f"1 1 1 rg BT /F2 17 Tf {_MARGIN_X:.1f} {_PAGE_H - 36:.1f} Td ({_pdf_text(self.title)}) Tj ET")
            if self.subtitle:
                ops.append(
                    f"0.96 0.96 0.96 rg BT /F1 9.5 Tf {_MARGIN_X:.1f} {_PAGE_H - 56:.1f} Td ({_pdf_text(self.subtitle)}) Tj ET"
                )
            self.y = _PAGE_H - 102.0
        else:
            ops.append(f"{r:.3f} {g:.3f} {b:.3f} rg 0 {_PAGE_H - 22:.1f} {_PAGE_W:.1f} 22 re f")
            ops.append(f"1 1 1 rg BT /F2 9 Tf {_MARGIN_X:.1f} {_PAGE_H - 15:.1f} Td ({_pdf_text(self.title)}) Tj ET")
            self.y = _PAGE_H - 46.0
        self.pages.append(ops)

    def _ensure(self, height: float) -> None:
        if self.y - height < _MARGIN_BOTTOM:
            self._start_page(first=False)

    def spacer(self, pts: float = 8.0) -> None:
        self.y -= pts

    def section(self, heading: str) -> None:
        self._ensure(28.0)
        r, g, b = self.accent_rgb
        ops = self.pages[-1]
        ops.append(f"{r:.3f} {g:.3f} {b:.3f} rg BT /F2 11.5 Tf {_MARGIN_X:.1f} {self.y:.1f} Td ({_pdf_text(heading)}) Tj ET")
        self.y -= 5.0
        ops.append(f"0.85 0.85 0.85 RG 0.6 w {_MARGIN_X:.1f} {self.y:.1f} m {_PAGE_W - _MARGIN_X:.1f} {self.y:.1f} l S")
        self.y -= 13.0

    def paragraph(self, text: str, *, bold: bool = False, size: float = 9.5, indent: float = 0.0, gray: float = 0.16) -> None:
        font = "/F2" if bold else "/F1"
        max_chars = int((_CONTENT_W - indent) / (size * 0.52))
        lines = _wrap(text, max_chars)
        leading = size + 4.0
        for line in lines:
            self._ensure(leading)
            if line:
                self.pages[-1].append(
                    f"{gray:.2f} {gray:.2f} {gray:.2f} rg BT {font} {size:.1f} Tf "
                    f"{_MARGIN_X + indent:.1f} {self.y:.1f} Td ({_pdf_text(line)}) Tj ET"
                )
            self.y -= leading

    def checklist_row(self, left_bold: str, body: str, badge: str = "") -> None:
        combined = f"{left_bold}: {body}" if body else left_bold
        if badge:
            combined = f"{combined}  [{badge}]"
        lines = _wrap(combined, 78)
        leading = 13.5
        self._ensure(leading * len(lines) + 4.0)
        ops = self.pages[-1]
        # Draw crisp checkbox square
        box_y = self.y - 1.0
        ops.append(f"0.35 0.35 0.35 RG 0.7 w {_MARGIN_X:.1f} {box_y:.1f} 8 8 re S")
        for idx, line in enumerate(lines):
            font = "/F2" if idx == 0 and not body else "/F1"
            ops.append(
                f"0.14 0.14 0.14 rg BT {font} 9.3 Tf {_MARGIN_X + 14:.1f} {self.y:.1f} Td ({_pdf_text(line)}) Tj ET"
            )
            self.y -= leading
        self.y -= 2.0

    def notice_box(self, label: str, text: str) -> None:
        lines = _wrap(f"{label}: {text}", 82)
        box_h = len(lines) * 12.5 + 14.0
        self._ensure(box_h + 6.0)
        ops = self.pages[-1]
        top_y = self.y + 4.0
        bot_y = top_y - box_h
        ops.append(f"0.98 0.95 0.92 rg {_MARGIN_X:.1f} {bot_y:.1f} {_CONTENT_W:.1f} {box_h:.1f} re f")
        r, g, b = self.accent_rgb
        ops.append(f"{r:.3f} {g:.3f} {b:.3f} rg {_MARGIN_X:.1f} {bot_y:.1f} 3.0 {box_h:.1f} re f")
        cur_y = top_y - 13.0
        for line in lines:
            ops.append(
                f"0.20 0.18 0.18 rg BT /F1 8.8 Tf {_MARGIN_X + 10:.1f} {cur_y:.1f} Td ({_pdf_text(line)}) Tj ET"
            )
            cur_y -= 12.5
        self.y = bot_y - 10.0

    def to_bytes(self) -> bytes:
        total = len(self.pages)
        for idx, ops in enumerate(self.pages, start=1):
            footer = f"Parenting Guide  -  Page {idx} of {total}"
            ops.append(f"0.55 0.55 0.55 rg BT /F1 8 Tf {_MARGIN_X:.1f} 22 Td ({_pdf_text(footer)}) Tj ET")

        objects: list[bytes] = []
        # 1: Catalog, 2: Pages, 3: Font F1 (Helvetica), 4: Font F2 (Helvetica-Bold)
        objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
        page_obj_nums: list[int] = []
        content_objs: list[bytes] = []
        page_objs: list[bytes] = []

        next_id = 5
        for ops in self.pages:
            stream_data = "\n".join(ops).encode("cp1252", errors="replace")
            content_id = next_id
            page_id = next_id + 1
            next_id += 2
            content_objs.append(
                b"<< /Length " + str(len(stream_data)).encode("ascii") + b" >>\nstream\n" + stream_data + b"\nendstream"
            )
            page_objs.append(
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_PAGE_W:.0f} {_PAGE_H:.0f}] "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {content_id} 0 R >>".encode("ascii")
            )
            page_obj_nums.append(page_id)

        kids = " ".join(f"{pid} 0 R" for pid in page_obj_nums)
        objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(page_obj_nums)} >>".encode("ascii"))
        objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
        for c_obj, p_obj in zip(content_objs, page_objs, strict=True):
            objects.append(c_obj)
            objects.append(p_obj)

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets: list[int] = [0]
        for obj_num, body in enumerate(objects, start=1):
            offsets.append(len(out))
            out.extend(f"{obj_num} 0 obj\n".encode("ascii"))
            out.extend(body)
            out.extend(b"\nendobj\n")

        xref_pos = len(out)
        out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
        out.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
        out.extend(
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
        )
        return bytes(out)


def _save_pdf(doc: _PdfDoc, prefix: str, out_dir: Path | None = None) -> Path:
    target_dir = (out_dir or EXPORTS_DIR).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    safe_prefix = re.sub(r"[^a-z0-9_-]+", "-", (prefix or "sheet").lower()).strip("-") or "sheet"
    out_path = (target_dir / f"{safe_prefix}-{stamp}.pdf").resolve()
    if not out_path.is_relative_to(target_dir):
        raise ValueError("Resolved PDF output path escapes target export directory.")
    pdf_bytes = doc.to_bytes()
    fd, tmp_name = tempfile.mkstemp(prefix=".pdf_", suffix=".tmp", dir=str(target_dir))
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(pdf_bytes)
        os.replace(tmp_path, out_path)
    except Exception:
        with contextlib.suppress(OSError):
            tmp_path.unlink(missing_ok=True)
        raise
    return out_path


def render_blw_checklist_pdf(plan_payload: dict[str, Any], *, out_dir: Path | None = None) -> Path:
    baby = str(plan_payload.get("babyName") or "Baby")
    start_date = str(plan_payload.get("startDate") or "")
    doc = _PdfDoc(
        title=f"30-Day BLW Checklist - {baby}",
        subtitle=f"Starting {start_date}  |  WHO & AAP Readiness-Gated First Foods Plan",
        accent_rgb=(0.24, 0.50, 0.36),
    )
    legend = plan_payload.get("legend") or {}
    if plan_payload.get("earlyDisclaimer"):
        doc.notice_box("Pediatrician Note", str(plan_payload["earlyDisclaimer"]))
    doc.notice_box("Allergen Watch", str(legend.get("allergenDayNote") or "") + " " + str(legend.get("allergyWarning") or ""))

    doc.section("Daily Food Introduction Plan")
    for item in plan_payload.get("plan") or []:
        day = item.get("day", "")
        dt = item.get("date", "")
        food = item.get("food", "")
        prep = item.get("preparation", "")
        cat = str(item.get("category") or "Standard")
        badge = f"{cat} - 2h watch" if "Allergen" in cat else ""
        doc.checklist_row(f"Day {day} ({dt}) - {food}", prep, badge=badge)

    doc.spacer(6)
    doc.paragraph(str(legend.get("disclaimer") or ""), size=8.3, gray=0.42)
    return _save_pdf(doc, f"blw-checklist-{baby}", out_dir=out_dir)


def render_milk_schedule_pdf(
    fifo_payload: dict[str, Any],
    audit_payload: dict[str, Any] | None = None,
    *,
    out_dir: Path | None = None,
) -> Path:
    target_oz = fifo_payload.get("dailyTargetOz", 0)
    doc = _PdfDoc(
        title="MilkDrop 7-Day Use-Oldest-First Feeding Plan",
        subtitle=f"Daily target: {target_oz} oz  |  CDC & AAP Storage Safety Guidelines",
        accent_rgb=(0.24, 0.42, 0.62),
    )

    if audit_payload and audit_payload.get("success"):
        summ = audit_payload.get("summary") or {}
        doc.section("Stash Safety Overview")
        doc.paragraph(
            f"Safe: {summ.get('safe', 0)}  |  Use soon (<72h): {summ.get('soon', 0)}  |  "
            f"Expiring (<24h): {summ.get('expiring', 0)}  |  Expired (discard): {summ.get('expired', 0)}  |  "
            f"Total usable: {audit_payload.get('totalSafeOz', 0)} oz",
            bold=True,
        )
        expired_bags = [b for b in (audit_payload.get("bags") or []) if b.get("urgency") == "expired"]
        if expired_bags:
            ids = ", ".join(str(b.get("id")) for b in expired_bags)
            doc.notice_box("Discard Expired Bags", f"Past CDC/AAP storage window: {ids}. When in doubt, throw it out.")

    doc.section("7-Day Use-Oldest-First Milk Plan")
    for day in fifo_payload.get("days") or []:
        servings = day.get("servings") or []
        parts = [f"{s['bagId']} ({s['ouncesUsed']} oz, {s.get('location', '')})" for s in servings]
        line = ", ".join(parts) if parts else "No usable bags left for this day"
        shortfall = float(day.get("shortfallOz") or 0)
        badge = f"Shortfall {shortfall} oz" if shortfall > 0 else f"{day.get('totalOz', 0)} oz"
        doc.checklist_row(f"Day {day.get('day')} ({day.get('date')})", line, badge=badge)

    doc.spacer(6)
    doc.section("Safe Handling Reminders")
    for tip in (
        "Thaw frozen bags overnight in the fridge or in a bowl of warm water; never microwave.",
        "Use thawed milk within 24 hours and never refreeze.",
        "Swirl gently to mix separated fat rather than shaking vigorously.",
        "Discard leftover milk remaining in the bottle after a feeding.",
    ):
        doc.paragraph(f"* {tip}", indent=6.0)

    doc.spacer(4)
    doc.paragraph(str(fifo_payload.get("disclaimer") or ""), size=8.3, gray=0.42)
    return _save_pdf(doc, "milkdrop-7day-plan", out_dir=out_dir)


_HANDOFF_CHILD_FIELDS: tuple[tuple[str, str], ...] = (
    ("feeding_type", "Feeding"),
    ("sleep_notes", "Sleep routine"),
    ("soothe_notes", "What soothes them"),
    ("routines", "Routines"),
)


def _render_handoff_child(doc: _PdfDoc, child: dict[str, Any]) -> None:
    name = child.get("name") or "Child"
    age = f" ({child['age']})" if child.get("age") else ""
    doc.paragraph(f"{name}{age}", bold=True, size=10.5)
    if child.get("allergies"):
        doc.paragraph("ALLERGIES: " + ", ".join(child["allergies"]), bold=True, indent=8.0)
    for key, label in _HANDOFF_CHILD_FIELDS:
        if child.get(key):
            doc.paragraph(f"{label}: {child[key]}", indent=8.0)
    doc.spacer(4)


def _render_log_entries(doc: _PdfDoc, recent_logs: list[dict[str, Any]], *, limit: int, empty_msg: str) -> None:
    if not recent_logs:
        doc.paragraph(empty_msg)
        return
    for entry in recent_logs[:limit]:
        cat = str(entry.get("category") or "note").replace("_", " ").capitalize()
        when = str(entry.get("happened_at") or "")[:16].replace("T", " ")
        child = f" ({entry['child_name']})" if entry.get("child_name") else ""
        doc.paragraph(f"* [{when}] {cat}{child}: {entry.get('summary', '')}", indent=4.0)


def render_handoff_pdf(
    family_state: dict[str, Any],
    recent_logs: list[dict[str, Any]],
    *,
    extra_notes: str = "",
    out_dir: Path | None = None,
) -> Path:
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    doc = _PdfDoc(
        title="Caregiver & Sitter Handoff Sheet",
        subtitle=f"Prepared {today}  |  Routines, allergies, and recent care log",
        accent_rgb=(0.68, 0.36, 0.30),
    )
    parent = family_state.get("parent") or {}
    children = family_state.get("children") or []

    doc.section("Kids & Essential Details")
    if children:
        for child in children:
            _render_handoff_child(doc, child)
    else:
        doc.paragraph("No child details saved yet. Share names, ages, allergies, and bedtime notes in chat to include them here.")

    if parent.get("household") or extra_notes:
        doc.section("House Rules & Notes")
        if parent.get("household"):
            doc.paragraph(f"Home: {parent['household']}")
        if extra_notes:
            doc.paragraph(extra_notes)

    doc.section("Recent Care Log")
    _render_log_entries(doc, recent_logs, limit=12, empty_msg="No recent log entries recorded yet.")
    return _save_pdf(doc, "caregiver-handoff", out_dir=out_dir)


def render_visit_prep_pdf(
    family_state: dict[str, Any],
    recent_logs: list[dict[str, Any]],
    *,
    questions: list[str] | None = None,
    out_dir: Path | None = None,
) -> Path:
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    doc = _PdfDoc(
        title="Pediatric Visit Prep Summary",
        subtitle=f"Prepared {today}  |  Family snapshot, recent patterns, and questions",
        accent_rgb=(0.30, 0.46, 0.56),
    )
    children = family_state.get("children") or []
    doc.section("Child Snapshot")
    if children:
        for child in children:
            age = f" ({child['age']})" if child.get("age") else ""
            allergies = ", ".join(child.get("allergies") or []) or "None recorded"
            doc.paragraph(f"{child.get('name', 'Child')}{age}  -  Allergies: {allergies}", bold=True)
            if child.get("notes"):
                doc.paragraph(str(child["notes"]), indent=8.0)
    else:
        doc.paragraph("No child profile saved yet.")

    doc.section("Questions for the Doctor")
    q_list = [q for q in (questions or []) if str(q).strip()]
    if q_list:
        for q in q_list:
            doc.checklist_row(str(q).strip(), "")
    else:
        for placeholder in (
            "Growth, feeding, and sleep rhythm check",
            "Upcoming vaccines or developmental milestones",
            "Any recent symptoms or reactions to review",
        ):
            doc.checklist_row(placeholder, "")

    doc.section("Recent Logged Observations")
    _render_log_entries(doc, recent_logs, limit=18, empty_msg="No recent observations logged yet.")

    doc.spacer(6)
    doc.paragraph("Personal family tracking summary only. Not a medical record or diagnosis.", size=8.3, gray=0.42)
    return _save_pdf(doc, "pediatric-visit-prep", out_dir=out_dir)
