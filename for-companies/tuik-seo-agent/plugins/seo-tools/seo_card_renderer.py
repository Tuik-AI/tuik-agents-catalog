"""Pure-Pillow dark-mode PNG visual scorecard renderer for Tuik SEO Agent.

Generates crisp, high-contrast mobile-friendly PNGs under
``<profile>/cache/generated/images/`` for native Telegram delivery via ``MEDIA:<path>``.

Three cards:
1. ``render_growth_scorecard`` (1200x760)
2. ``render_ai_visibility_card`` (1200x680)
3. ``render_growth_trend_card`` (1200x640)

Defaults to Plain-English Simple Mode (zero unsolicited acronyms); switches to
technical overlays only when ``ux_mode == "pro"``.
"""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime
from pathlib import Path
import re
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from seo_constants import AI_ENGINES, GENERATED_IMAGES_DIR, GROWTH_PILLAR_META

# Dark-mode Slate palette
BG_COLOR = (15, 23, 42)         # #0F172A
CARD_BG = (30, 41, 59)          # #1E293B
CARD_INNER = (22, 33, 52)       # #162134
BORDER_COLOR = (51, 65, 85)     # #334155
GRID_COLOR = (39, 52, 73)       # #273449

TEXT_PRIMARY = (248, 250, 252)  # #F8FAFC
TEXT_SECONDARY = (148, 163, 184)# #94A3B8
TEXT_MUTED = (100, 116, 139)    # #64748B

EMERALD = (16, 185, 129)        # #10B981
EMERALD_DARK = (19, 78, 74)     # #134E4A
SKY = (56, 189, 248)            # #38BDF8
VIOLET = (167, 139, 250)        # #A78BFA
AMBER = (245, 158, 11)          # #F59E0B
AMBER_BG = (45, 36, 22)         # dark amber tint
ROSE = (244, 63, 94)            # #F43F5E
TRACK_BG = (15, 23, 42)         # #0F172A
BAR_TRACK = (51, 65, 85)        # #334155


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
            "/usr/share/fonts/truetype/ubuntu/Ubuntu-B.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
            "/usr/share/fonts/truetype/ubuntu/Ubuntu-R.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            with contextlib.suppress(Exception):
                return ImageFont.truetype(path, size=size)
    # Pillow 10+ supports size= on load_default
    with contextlib.suppress(Exception):
        return ImageFont.load_default(size=size)
    return ImageFont.load_default()


def _text_size(draw: ImageDraw.ImageDraw, text: str, font: Any) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return int(bbox[2] - bbox[0]), int(bbox[3] - bbox[1])


def _truncate_text(draw: ImageDraw.ImageDraw, text: str, font: Any, max_width: int) -> str:
    clean = (text or "").strip()
    if not clean:
        return ""
    w, _ = _text_size(draw, clean, font)
    if w <= max_width:
        return clean
    while len(clean) > 4:
        clean = clean[:-1].rstrip()
        w, _ = _text_size(draw, clean + "...", font)
        if w <= max_width:
            return clean + "..."
    return clean


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: Any, max_width: int, max_lines: int = 3) -> list[str]:
    words = (text or "").split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for word in words[1:]:
        candidate = f"{cur} {word}"
        w, _ = _text_size(draw, candidate, font)
        if w <= max_width:
            cur = candidate
        else:
            lines.append(cur)
            cur = word
            if len(lines) >= max_lines - 1:
                break
    # Collect remaining words into last line if truncated early
    consumed = sum(len(ln.split()) for ln in lines)
    rest = " ".join(words[consumed:]) if consumed < len(words) else ""
    if rest:
        lines.append(_truncate_text(draw, rest, font, max_width))
    return lines[:max_lines]


def _status_color(ratio: float) -> tuple[int, int, int]:
    if ratio >= 0.72:
        return EMERALD
    if ratio >= 0.45:
        return AMBER
    return ROSE


def _safe_slug(val: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", (val or "site").lower()).strip("_")
    return cleaned[:32] or "site"


def _make_out_path(prefix: str, project: dict[str, Any], output_dir: Path | str | None = None) -> Path:
    target_dir = Path(output_dir) if output_dir is not None else GENERATED_IMAGES_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    slug = _safe_slug(str(project.get("slug") or project.get("domain") or "site"))
    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S_%f")
    return target_dir / f"{prefix}_{slug}_{stamp}.png"


def _draw_rounded_card(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    *,
    fill: tuple[int, int, int] = CARD_BG,
    outline: tuple[int, int, int] = BORDER_COLOR,
    radius: int = 18,
    width: int = 2,
) -> None:
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def _draw_pill(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    text: str,
    font: Any,
    *,
    bg: tuple[int, int, int],
    fg: tuple[int, int, int],
    outline: tuple[int, int, int] | None = None,
    pad_x: int = 14,
    pad_y: int = 6,
) -> int:
    tw, th = _text_size(draw, text, font)
    box = (x, y, x + tw + pad_x * 2, y + th + pad_y * 2)
    draw.rounded_rectangle(box, radius=(th + pad_y * 2) // 2, fill=bg, outline=outline, width=1 if outline else 0)
    draw.text((x + pad_x, y + pad_y - 1), text, font=font, fill=fg)
    return box[2]


def _draw_score_ring(
    draw: ImageDraw.ImageDraw,
    cx: int,
    cy: int,
    radius: int,
    score: int,
    *,
    thickness: int = 16,
) -> None:
    clamped = max(0, min(100, int(score)))
    ring_color = _status_color(clamped / 100.0)
    bbox = (cx - radius, cy - radius, cx + radius, cy + radius)
    # Full background track
    draw.arc(bbox, start=0, end=360, fill=BAR_TRACK, width=thickness)
    # Progress arc from 12 o'clock (-90 deg) clockwise
    if clamped > 0:
        sweep = max(4.0, (clamped / 100.0) * 360.0)
        draw.arc(bbox, start=-90, end=-90 + sweep, fill=ring_color, width=thickness)
    # Inner score text
    f_big = _load_font(44, bold=True)
    f_sub = _load_font(16, bold=False)
    s_txt = str(clamped)
    sw, sh = _text_size(draw, s_txt, f_big)
    draw.text((cx - sw // 2, cy - sh // 2 - 10), s_txt, font=f_big, fill=TEXT_PRIMARY)
    sub_txt = "/ 100"
    bw, _ = _text_size(draw, sub_txt, f_sub)
    draw.text((cx - bw // 2, cy + 16), sub_txt, font=f_sub, fill=TEXT_SECONDARY)


def _draw_dot(draw: ImageDraw.ImageDraw, cx: int, cy: int, radius: int, color: tuple[int, int, int]) -> None:
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=color)


def _draw_scorecard_footer(
    draw: Any,
    width: int,
    project: dict[str, Any],
    spend_7d: dict[str, Any] | float | None,
    is_pro: bool,
    f_small: Any,
) -> None:
    _draw_rounded_card(draw, (36, 690, width - 36, 738), fill=CARD_INNER, outline=BORDER_COLOR, radius=12, width=1)
    if isinstance(spend_7d, dict):
        usd_7d = float(spend_7d.get("last_7d_usd") or 0.0)
        calls_7d = int(spend_7d.get("calls_7d") or 0)
        cap = spend_7d.get("daily_budget_usd")
    else:
        usd_7d = float(spend_7d or 0.0)
        calls_7d = 0
        cap = project.get("daily_budget_usd")

    google_connected = bool(project.get("gsc_site_url") or project.get("ga4_property_id"))
    google_note = (
        "Free Google search report connected"
        if google_connected
        else "Tip: Connect your free Google search report anytime"
    )
    if is_pro:
        footer_left = f"7-day live data usage: ${usd_7d:.3f} ({calls_7d} checks)"
        if cap is not None:
            footer_left += f"  |  User cap: ${float(cap):.2f}/day"
    else:
        footer_left = f"7-day live data usage: ${usd_7d:.2f}"
        if cap is not None:
            footer_left += f"  |  Your daily limit: ${float(cap):.2f}"
    draw.text((58, 704), footer_left, font=f_small, fill=TEXT_SECONDARY)
    gw, _ = _text_size(draw, google_note, f_small)
    draw.text((width - 58 - gw, 704), google_note, font=f_small, fill=EMERALD if google_connected else TEXT_MUTED)


def _draw_scorecard_vault_panel(
    draw: Any,
    width: int,
    vault_stats: dict[str, Any],
    is_pro: bool,
    f_h2: Any,
    f_stat: Any,
    f_small: Any,
    f_pill: Any,
) -> None:
    right_box = (728, 226, width - 36, 672)
    _draw_rounded_card(draw, right_box, fill=CARD_BG, outline=BORDER_COLOR, radius=20)
    vault_title = "Shipped Asset Vault" if is_pro else "Completed Work Vault"
    draw.text((756, 250), vault_title, font=f_h2, fill=TEXT_PRIMARY)

    stat_items = [
        (str(int(vault_stats.get("wins_shipped") or 0)), "Wins Shipped", EMERALD),
        (str(int(vault_stats.get("verified_live") or 0)), "Verified Live", SKY),
        (str(int(vault_stats.get("ai_recommendations_won") or 0)), "AI Picks Won", VIOLET),
        (str(int(vault_stats.get("buyer_threads_answered") or 0)), "Buyer Threads", AMBER),
    ]
    tile_w, tile_h = 186, 104
    positions = [
        (756, 298),
        (756 + tile_w + 16, 298),
        (756, 298 + tile_h + 16),
        (756 + tile_w + 16, 298 + tile_h + 16),
    ]
    for (val_txt, cap_txt, accent), (tx, ty) in zip(stat_items, positions, strict=True):
        _draw_rounded_card(draw, (tx, ty, tx + tile_w, ty + tile_h), fill=CARD_INNER, outline=BORDER_COLOR, radius=14, width=1)
        draw.text((tx + 18, ty + 16), val_txt, font=f_stat, fill=accent)
        draw.text((tx + 18, ty + 62), cap_txt, font=f_small, fill=TEXT_SECONDARY)

    cb_box = (756, 536, width - 64, 648)
    _draw_rounded_card(draw, cb_box, fill=CARD_INNER, outline=EMERALD, radius=14, width=1)
    cb_heading = "Latest Verified Win" if not is_pro else "Verified Ship Checkback"
    draw.text((774, 550), cb_heading, font=f_pill, fill=EMERALD)
    cb_note = str(vault_stats.get("latest_checkback") or "").strip() or (
        "Complete your first weekly task and verify it live to track compounding results."
    )
    for idx, ln in enumerate(_wrap_text(draw, cb_note, f_small, (width - 64) - 792, max_lines=3)):
        draw.text((774, 576 + idx * 21), ln, font=f_small, fill=TEXT_PRIMARY)


def _draw_ai_vis_callout(
    draw: Any,
    width: int,
    brand_name: str,
    avg_mention: float,
    avg_cited: float,
    avg_unlinked: float,
    avg_ghost: float,
    is_pro: bool,
    f_body: Any,
    f_small: Any,
) -> None:
    note_box = (36, 540, width - 36, 654)
    _draw_rounded_card(draw, note_box, fill=AMBER_BG, outline=AMBER, radius=16, width=2)
    if is_pro:
        note_title = "Unlinked AI Mentions & Ghost Citation Diagnostics"
        note_body = (
            f"Avg Mention Share: {avg_mention:.1f}% | Cited URL Share: {avg_cited:.1f}% | "
            f"Unlinked Brand Mentions: {avg_unlinked:.1f}% | Ghost Citations (URL in refs only): {avg_ghost:.1f}%. "
            "Prioritize Q&A H2s, comparison tables, Organization sameAs + disambiguatingDescription, and Page-1 Reddit/YouTube threads."
        )
    else:
        note_title = "What This Means for Your Traffic (Unlinked AI Mentions)"
        if avg_mention <= 0.1 and avg_cited <= 0.1:
            note_body = (
                "AI assistants aren't recommending your site for these buyer questions yet. "
                "Start by publishing clear answers, comparison pages, and helpful replies in Google Page-1 community threads."
            )
        elif avg_unlinked > 5.0 or avg_ghost > 5.0:
            note_body = (
                f"AI named you in about {avg_mention:.0f}% of answers, but only linked your site {avg_cited:.0f}% of the time "
                f"(about {avg_unlinked:.0f}% unlinked mentions). Add clear pricing/comparison tables and trusted web mentions so buyers can click straight through."
            )
        else:
            note_body = (
                f"Strong link match: when AI assistants recommend {brand_name} ({avg_mention:.0f}% of answers), "
                f"they link straight to your website ({avg_cited:.0f}%). Keep answering real buyer questions to widen your lead."
            )
    draw.text((64, 558), note_title, font=f_body, fill=AMBER)
    for idx, ln in enumerate(_wrap_text(draw, note_body, f_small, width - 128, max_lines=3)):
        draw.text((64, 586 + idx * 21), ln, font=f_small, fill=TEXT_PRIMARY)


def _draw_ai_vis_rivals(
    draw: Any,
    width: int,
    brand_name: str,
    domain: str,
    avg_mention: float,
    competitors: list[dict[str, Any]],
    f_h2: Any,
    f_pill: Any,
) -> None:
    right_box = (764, 154, width - 36, 520)
    _draw_rounded_card(draw, right_box, fill=CARD_BG, outline=BORDER_COLOR, radius=18)
    draw.text((790, 176), "You vs. Top Rivals", font=f_h2, fill=TEXT_PRIMARY)

    dom_clean = domain.strip().lower().removeprefix("www.")
    self_keys = {brand_name.strip().lower(), domain.strip().lower(), dom_clean, dom_clean.split(".", 1)[0]}
    self_keys.discard("")

    race_rows: list[tuple[str, float, bool]] = [(f"{brand_name} (You)", avg_mention, True)]
    seen_rivals: set[str] = set()
    for comp in competitors or []:
        if not isinstance(comp, dict) or comp.get("is_self"):
            continue
        cname = str(comp.get("name") or comp.get("domain") or "").strip()
        cdom = str(comp.get("domain") or "").strip().lower().removeprefix("www.")
        cname_low = cname.lower()
        if not cname or cname_low in self_keys or (cdom and cdom in self_keys) or cname_low in seen_rivals:
            continue
        seen_rivals.add(cname_low)
        cpct = max(0.0, min(100.0, float(comp.get("mention_pct") or 0.0)))
        race_rows.append((cname, cpct, False))
        if len(race_rows) >= 5:
            break

    race_rows.sort(key=lambda item: item[1], reverse=True)
    ry, r_bar_w = 228, 342
    for name_lbl, pct_val, is_self in race_rows[:5]:
        col = EMERALD if is_self else VIOLET
        draw.text((790, ry), _truncate_text(draw, name_lbl, f_pill, 270), font=f_pill, fill=TEXT_PRIMARY if is_self else TEXT_SECONDARY)
        p_txt = f"{pct_val:.0f}%"
        pw, _ = _text_size(draw, p_txt, f_pill)
        draw.text((790 + r_bar_w - pw, ry), p_txt, font=f_pill, fill=col)
        draw.rounded_rectangle((790, ry + 24, 790 + r_bar_w, ry + 40), radius=7, fill=BAR_TRACK)
        rw = max(8 if pct_val > 0 else 0, int(r_bar_w * (pct_val / 100.0)))
        if rw > 0:
            draw.rounded_rectangle((790, ry + 24, 790 + rw, ry + 40), radius=7, fill=col)
        ry += 56


# ----------------------------------------------------------------------
# Card 1: Weekly Growth Score Card (1200 x 760)
# ----------------------------------------------------------------------
def render_growth_scorecard(
    project: dict[str, Any],
    momentum: dict[str, Any],
    vault_stats: dict[str, Any],
    spend_7d: dict[str, Any] | float | None,
    ux_mode: str = "simple",
    *,
    output_dir: Path | str | None = None,
) -> str:
    """Render the 1200x760 Weekly Growth Score Card dark-mode PNG and return its absolute path."""
    width, height = 1200, 760
    is_pro = (ux_mode or "simple").strip().lower() == "pro"
    img = Image.new("RGB", (width, height), BG_COLOR)
    draw = ImageDraw.Draw(img)

    # Fonts
    f_title = _load_font(34, bold=True)
    f_sub = _load_font(18, bold=False)
    f_h2 = _load_font(22, bold=True)
    f_body = _load_font(18, bold=True)
    f_small = _load_font(15, bold=False)
    f_stat = _load_font(30, bold=True)
    f_pill = _load_font(15, bold=True)

    domain = str(project.get("domain") or project.get("name") or "your-site.com")
    week_iso = str(momentum.get("week_iso") or datetime.now(UTC).strftime("%G-W%V"))
    total_score = int(round(float(momentum.get("total_score") or 0)))
    delta = int(momentum.get("delta_score") or 0)
    streak = int(project.get("streak_weeks") or 0)

    # --- Header Banner ---
    _draw_rounded_card(draw, (36, 28, width - 36, 204), fill=CARD_BG, outline=BORDER_COLOR, radius=20)

    card_title = "Weekly SEO Momentum Scorecard" if is_pro else "Weekly Growth Score Card"
    draw.text((68, 52), card_title, font=f_title, fill=TEXT_PRIMARY)
    sub_line = f"{domain}  |  Week {week_iso}"
    draw.text((68, 98), _truncate_text(draw, sub_line, f_sub, 660), font=f_sub, fill=TEXT_SECONDARY)

    # Pills: Streak + Weekly Delta
    px = 68
    streak_txt = f"{streak}-Week Shipping Streak" if streak > 0 else "Ready to Start Your Streak"
    streak_bg = EMERALD_DARK if streak > 0 else CARD_INNER
    streak_fg = EMERALD if streak > 0 else TEXT_SECONDARY
    px = _draw_pill(draw, px, 138, streak_txt, f_pill, bg=streak_bg, fg=streak_fg, outline=streak_fg) + 14

    if delta > 0:
        delta_txt = f"+{delta} pts this week"
        d_bg, d_fg = EMERALD_DARK, EMERALD
    elif delta < 0:
        delta_txt = f"{delta} pts this week"
        d_bg, d_fg = (60, 22, 34), ROSE
    else:
        delta_txt = "Baseline captured"
        d_bg, d_fg = CARD_INNER, SKY
    _draw_pill(draw, px, 138, delta_txt, f_pill, bg=d_bg, fg=d_fg, outline=d_fg)

    # Growth Score Ring on Header Right
    _draw_score_ring(draw, cx=width - 146, cy=116, radius=68, score=total_score, thickness=14)
    lbl_ring = "Momentum" if is_pro else "Growth Score"
    rw, _ = _text_size(draw, lbl_ring, f_pill)
    draw.text((width - 280 - rw, 106), lbl_ring, font=f_pill, fill=TEXT_SECONDARY)

    # --- Left Column: 4 Pillar Bars ---
    left_box = (36, 226, 706, 672)
    _draw_rounded_card(draw, left_box, fill=CARD_BG, outline=BORDER_COLOR, radius=20)
    sec_left_title = "4-Pillar Momentum Breakdown" if is_pro else "Your 4 Growth Pillars"
    draw.text((66, 250), sec_left_title, font=f_h2, fill=TEXT_PRIMARY)

    pillars = [
        ("site_health", float(momentum.get("tech_health_25") or 0.0)),
        ("work_shipped", float(momentum.get("ship_velocity_25") or 0.0)),
        ("ai_web_mentions", float(momentum.get("offsite_aeo_25") or 0.0)),
        ("search_growth", float(momentum.get("search_traction_25") or 0.0)),
    ]

    bar_x = 92
    bar_w = 574
    bar_h = 20
    row_y = 304
    for key, val in pillars:
        meta = GROWTH_PILLAR_META[key]
        clamped_v = max(0.0, min(25.0, val))
        ratio = clamped_v / 25.0
        col = _status_color(ratio)
        label = meta["pro_label"] if is_pro else meta["simple_label"]

        # Colored status dot (crisp vector circle representing green/yellow/red status)
        _draw_dot(draw, 74, row_y + 11, 8, col)
        draw.text((bar_x, row_y), label, font=f_body, fill=TEXT_PRIMARY)

        score_str = f"{clamped_v:.1f} / 25" if clamped_v % 1 else f"{int(clamped_v)} / 25"
        sw, _ = _text_size(draw, score_str, f_body)
        draw.text((bar_x + bar_w - sw, row_y), score_str, font=f_body, fill=col)

        # Progress bar track & fill
        track_y = row_y + 30
        draw.rounded_rectangle((bar_x, track_y, bar_x + bar_w, track_y + bar_h), radius=10, fill=BAR_TRACK)
        fill_w = max(14 if clamped_v > 0 else 0, int(bar_w * ratio))
        if fill_w > 0:
            draw.rounded_rectangle((bar_x, track_y, bar_x + fill_w, track_y + bar_h), radius=10, fill=col)

        hint = _truncate_text(draw, meta["simple_hint"], f_small, bar_w)
        draw.text((bar_x, track_y + 26), hint, font=f_small, fill=TEXT_MUTED)
        row_y += 90

    # --- Right Column: Shipped Work Vault + Past-Win Checkback ---
    _draw_scorecard_vault_panel(draw, width, vault_stats, is_pro, f_h2, f_stat, f_small, f_pill)

    # --- Transparent Usage Footer (NO default cap language!) ---
    _draw_scorecard_footer(draw, width, project, spend_7d, is_pro, f_small)

    out_path = _make_out_path("growth_scorecard", project, output_dir=output_dir)
    img.save(out_path, format="PNG", optimize=True)
    return str(out_path)


# ----------------------------------------------------------------------
# Card 2: How ChatGPT & Google AI See You (1200 x 680)
# ----------------------------------------------------------------------
def render_ai_visibility_card(
    project: dict[str, Any],
    engine_rows: list[dict[str, Any]],
    competitors: list[dict[str, Any]],
    ux_mode: str = "simple",
    *,
    output_dir: Path | str | None = None,
) -> str:
    """Render the 1200x680 AI Search Visibility grouped bar PNG and return its absolute path."""
    width, height = 1200, 680
    is_pro = (ux_mode or "simple").strip().lower() == "pro"
    img = Image.new("RGB", (width, height), BG_COLOR)
    draw = ImageDraw.Draw(img)

    f_title = _load_font(32, bold=True)
    f_sub = _load_font(17, bold=False)
    f_h2 = _load_font(20, bold=True)
    f_body = _load_font(17, bold=True)
    f_small = _load_font(15, bold=False)
    f_pill = _load_font(14, bold=True)

    domain = str(project.get("domain") or project.get("name") or "your-site.com")
    brand_name = str(project.get("name") or domain)

    # --- Header ---
    _draw_rounded_card(draw, (36, 26, width - 36, 134), fill=CARD_BG, outline=BORDER_COLOR, radius=18)
    title_txt = (
        "Multi-Engine AI Visibility (AEO / GEO Share-of-Voice)"
        if is_pro
        else "How ChatGPT & Google AI See You"
    )
    sub_txt = (
        f"{domain}  |  Brand Mention Share % vs. Cited URL Share %"
        if is_pro
        else f"{domain}  |  How often AI names you vs. links your website"
    )
    draw.text((64, 44), title_txt, font=f_title, fill=TEXT_PRIMARY)
    draw.text((64, 88), _truncate_text(draw, sub_txt, f_sub, 680), font=f_sub, fill=TEXT_SECONDARY)

    # Legend swatches on header right
    leg_x = width - 390
    _draw_dot(draw, leg_x, 60, 7, EMERALD)
    draw.text((leg_x + 16, 50), "Brand Mentioned %" if not is_pro else "Mention Share %", font=f_pill, fill=TEXT_PRIMARY)
    _draw_dot(draw, leg_x, 92, 7, SKY)
    draw.text((leg_x + 16, 82), "Website Linked %" if not is_pro else "Cited URL Share %", font=f_pill, fill=TEXT_PRIMARY)

    # --- Left Panel: Grouped Bars Across AI Engines ---
    left_box = (36, 154, 742, 520)
    _draw_rounded_card(draw, left_box, fill=CARD_BG, outline=BORDER_COLOR, radius=18)
    draw.text((62, 176), "By AI Search Engine" if is_pro else "By AI Assistant", font=f_h2, fill=TEXT_PRIMARY)

    # Ensure 4 clean engine rows even on empty initial state
    rows_to_draw: list[dict[str, Any]] = list(engine_rows or [])
    if not rows_to_draw:
        rows_to_draw = [
            {"engine": "chatgpt", "mention_pct": 0.0, "cited_pct": 0.0, "unlinked_mention_pct": 0.0, "ghost_citation_pct": 0.0},
            {"engine": "google_ai_mode", "mention_pct": 0.0, "cited_pct": 0.0, "unlinked_mention_pct": 0.0, "ghost_citation_pct": 0.0},
            {"engine": "gemini", "mention_pct": 0.0, "cited_pct": 0.0, "unlinked_mention_pct": 0.0, "ghost_citation_pct": 0.0},
            {"engine": "perplexity", "mention_pct": 0.0, "cited_pct": 0.0, "unlinked_mention_pct": 0.0, "ghost_citation_pct": 0.0},
        ]
    rows_to_draw = rows_to_draw[:4]

    bar_left = 228
    bar_max_w = 432
    y_cursor = 226
    total_unlinked = 0.0
    total_ghost = 0.0
    avg_mention = 0.0
    avg_cited = 0.0

    _engine_aliases = {
        "chatgpt": "chatgpt",
        "chat_gpt": "chatgpt",
        "chatgpt_search": "chatgpt",
        "google_ai": "google_ai_mode",
        "google_ai_mode": "google_ai_mode",
        "google_aio": "google_aio",
        "google_ai_overview": "google_aio",
        "google_ai_summary": "google_aio",
        "gemini": "gemini",
        "google_gemini": "gemini",
        "perplexity": "perplexity",
        "perplexity_ai": "perplexity",
        "claude": "claude",
        "anthropic_claude": "claude",
        "bing_ai": "bing_ai_mode",
        "bing_ai_mode": "bing_ai_mode",
        "bing_copilot": "bing_ai_mode",
    }

    def _format_engine_label(raw_eng: str) -> str:
        norm = re.sub(r"[^a-z0-9]+", "_", (raw_eng or "chatgpt").strip().lower()).strip("_")
        canonical = _engine_aliases.get(norm, norm)
        meta = AI_ENGINES.get(canonical, {})
        if meta:
            return str(meta.get("pro_name") if is_pro else meta.get("simple_name"))
        # Fallback preserving AI / GPT casing cleanly
        pretty = " ".join(w.upper() if w in ("ai", "gpt") else ("ChatGPT" if w == "chatgpt" else w.capitalize()) for w in norm.split("_"))
        return pretty or "AI Assistant"

    for row in rows_to_draw:
        eng_key = str(row.get("engine") or "chatgpt")
        eng_label = _format_engine_label(eng_key)
        m_pct = max(0.0, min(100.0, float(row.get("mention_pct") or 0.0)))
        c_pct = max(0.0, min(100.0, float(row.get("cited_pct") or 0.0)))
        total_unlinked += max(0.0, float(row.get("unlinked_mention_pct") or max(0.0, m_pct - c_pct)))
        total_ghost += max(0.0, float(row.get("ghost_citation_pct") or 0.0))
        avg_mention += m_pct
        avg_cited += c_pct

        draw.text((62, y_cursor + 12), _truncate_text(draw, eng_label, f_body, 154), font=f_body, fill=TEXT_PRIMARY)

        # Bar 1: Brand Mentioned %
        draw.rounded_rectangle((bar_left, y_cursor + 4, bar_left + bar_max_w, y_cursor + 22), radius=8, fill=BAR_TRACK)
        mw = max(8 if m_pct > 0 else 0, int(bar_max_w * (m_pct / 100.0)))
        if mw > 0:
            draw.rounded_rectangle((bar_left, y_cursor + 4, bar_left + mw, y_cursor + 22), radius=8, fill=EMERALD)
        draw.text((bar_left + bar_max_w + 12, y_cursor + 3), f"{m_pct:.0f}%", font=f_pill, fill=EMERALD)

        # Bar 2: Website Linked %
        draw.rounded_rectangle((bar_left, y_cursor + 30, bar_left + bar_max_w, y_cursor + 48), radius=8, fill=BAR_TRACK)
        cw = max(8 if c_pct > 0 else 0, int(bar_max_w * (c_pct / 100.0)))
        if cw > 0:
            draw.rounded_rectangle((bar_left, y_cursor + 30, bar_left + cw, y_cursor + 48), radius=8, fill=SKY)
        draw.text((bar_left + bar_max_w + 12, y_cursor + 29), f"{c_pct:.0f}%", font=f_pill, fill=SKY)

        y_cursor += 72

    n_eng = max(1, len(rows_to_draw))
    avg_mention /= n_eng
    avg_cited /= n_eng
    avg_unlinked = total_unlinked / n_eng
    avg_ghost = total_ghost / n_eng

    # --- Right Panel: You vs. Top Rivals ---
    _draw_ai_vis_rivals(draw, width, brand_name, domain, avg_mention, competitors, f_h2, f_pill)

    # --- Bottom Callout: Plain-English Unlinked AI Mentions & Ghost Citations Note ---
    _draw_ai_vis_callout(draw, width, brand_name, avg_mention, avg_cited, avg_unlinked, avg_ghost, is_pro, f_body, f_small)

    out_path = _make_out_path("ai_visibility", project, output_dir=output_dir)
    img.save(out_path, format="PNG", optimize=True)
    return str(out_path)


# ----------------------------------------------------------------------
# Card 3: Your Growth Over 12 Weeks (1200 x 640)
# ----------------------------------------------------------------------
def render_growth_trend_card(
    project: dict[str, Any],
    weekly_rows: list[dict[str, Any]],
    ux_mode: str = "simple",
    *,
    output_dir: Path | str | None = None,
) -> str:
    """Render the 1200x640 12-Week Growth Trend combo chart PNG and return its absolute path."""
    width, height = 1200, 640
    is_pro = (ux_mode or "simple").strip().lower() == "pro"
    img = Image.new("RGB", (width, height), BG_COLOR)
    draw = ImageDraw.Draw(img)

    f_title = _load_font(32, bold=True)
    f_sub = _load_font(17, bold=False)
    f_pill = _load_font(14, bold=True)
    f_small = _load_font(14, bold=False)
    f_stat = _load_font(22, bold=True)

    domain = str(project.get("domain") or project.get("name") or "your-site.com")

    # --- Header ---
    _draw_rounded_card(draw, (36, 24, width - 36, 124), fill=CARD_BG, outline=BORDER_COLOR, radius=18)
    title_txt = "12-Week Momentum & Search Traction" if is_pro else "Your Growth Over 12 Weeks"
    sub_txt = (
        f"{domain}  |  Cumulative verified assets vs. Momentum, AI Mention % & Top-20 Keywords"
        if is_pro
        else f"{domain}  |  Weekly fixes shipped alongside your Growth Score, AI Mentions & Top-20 Searches"
    )
    draw.text((62, 40), title_txt, font=f_title, fill=TEXT_PRIMARY)
    draw.text((62, 82), _truncate_text(draw, sub_txt, f_sub, width - 140), font=f_sub, fill=TEXT_SECONDARY)

    # --- Main Chart Card ---
    chart_card = (36, 142, width - 36, 536)
    _draw_rounded_card(draw, chart_card, fill=CARD_BG, outline=BORDER_COLOR, radius=18)

    # Legend strip at top of chart
    lx = 64
    ly = 162
    legend_items = [
        (EMERALD_DARK, EMERALD, "Verified Fixes Shipped (bars)"),
        (EMERALD, EMERALD, "Growth Score (0-100)" if not is_pro else "Momentum Score"),
        (VIOLET, VIOLET, "AI Mentions %"),
        (SKY, SKY, "Top-20 Searches" if not is_pro else "Top-20 Keywords"),
    ]
    for fill_c, border_c, label in legend_items:
        draw.rounded_rectangle((lx, ly + 3, lx + 16, ly + 17), radius=4, fill=fill_c, outline=border_c, width=2)
        draw.text((lx + 24, ly + 1), label, font=f_pill, fill=TEXT_SECONDARY)
        tw, _ = _text_size(draw, label, f_pill)
        lx += tw + 52

    rows = list(weekly_rows or [])[-12:]
    if not rows:
        rows = [
            {
                "week_iso": datetime.now(UTC).strftime("%G-W%V"),
                "total_score": 0,
                "assets_verified": 0,
                "ai_mention_share": 0.0,
                "top20_keywords": 0,
            }
        ]

    # Plot rectangle
    px0, py0, px1, py1 = 96, 206, width - 86, 480
    plot_w = px1 - px0
    plot_h = py1 - py0

    # Horizontal gridlines (0, 25, 50, 75, 100)
    for pct in (0, 25, 50, 75, 100):
        gy = int(py1 - (pct / 100.0) * plot_h)
        draw.line((px0, gy, px1, gy), fill=GRID_COLOR, width=1)
        lbl = str(pct)
        lw, _ = _text_size(draw, lbl, f_small)
        draw.text((px0 - 14 - lw, gy - 8), lbl, font=f_small, fill=TEXT_MUTED)

    n = len(rows)
    max_assets = max(4, max(int(r.get("assets_verified") or 0) for r in rows))
    max_kw = max(10, max(int(r.get("top20_keywords") or 0) for r in rows))

    def _x_at(idx: int) -> int:
        if n == 1:
            return px0 + plot_w // 2
        pad = 36
        usable = max(1, plot_w - 2 * pad)
        return int(px0 + pad + (idx / (n - 1)) * usable)

    def _y_pct(val_0_100: float) -> int:
        clamped = max(0.0, min(100.0, float(val_0_100)))
        return int(py1 - (clamped / 100.0) * plot_h)

    # 1. Bars: Cumulative Verified Fixes Shipped
    bar_half = min(24, max(10, plot_w // (max(n, 3) * 4)))
    for idx, r in enumerate(rows):
        cx = _x_at(idx)
        assets = max(0, int(r.get("assets_verified") or 0))
        bar_h = int((assets / max_assets) * (plot_h * 0.65))
        if bar_h > 0:
            by0 = py1 - bar_h
            draw.rounded_rectangle((cx - bar_half, by0, cx + bar_half, py1), radius=6, fill=EMERALD_DARK, outline=EMERALD, width=1)
        # X-axis week label
        wk = str(r.get("week_iso") or f"W{idx + 1}")
        short_wk = wk.split("-")[-1] if "-" in wk else wk[-4:]
        ww, _ = _text_size(draw, short_wk, f_small)
        draw.text((cx - ww // 2, py1 + 12), short_wk, font=f_small, fill=TEXT_MUTED)

    # 2. Trend Lines
    pts_score = [(_x_at(i), _y_pct(float(r.get("total_score") or 0))) for i, r in enumerate(rows)]
    pts_ai = [(_x_at(i), _y_pct(float(r.get("ai_mention_share") or 0))) for i, r in enumerate(rows)]
    pts_kw = [
        (_x_at(i), _y_pct(min(100.0, 100.0 * float(r.get("top20_keywords") or 0) / max_kw)))
        for i, r in enumerate(rows)
    ]

    for pts, color, line_w in (
        (pts_kw, SKY, 3),
        (pts_ai, VIOLET, 3),
        (pts_score, EMERALD, 4),
    ):
        if len(pts) >= 2:
            draw.line(pts, fill=color, width=line_w, joint="curve")
        for x, y in pts:
            _draw_dot(draw, x, y, 5, color)
            _draw_dot(draw, x, y, 2, BG_COLOR)

    # --- Footer KPI Summary Ribbon ---
    latest = rows[-1]
    summary_box = (36, 554, width - 36, 616)
    _draw_rounded_card(draw, summary_box, fill=CARD_INNER, outline=BORDER_COLOR, radius=14, width=1)
    kpis = [
        ("Latest Score", f"{int(latest.get('total_score') or 0)} / 100", EMERALD),
        ("Verified Fixes", str(int(latest.get("assets_verified") or 0)), EMERALD),
        ("AI Mentions", f"{float(latest.get('ai_mention_share') or 0.0):.0f}%", VIOLET),
        ("Top-20 Searches" if not is_pro else "Top-20 Keywords", str(int(latest.get("top20_keywords") or 0)), SKY),
    ]
    col_w = (width - 72) // 4
    for idx, (k_lbl, k_val, k_col) in enumerate(kpis):
        kx = 64 + idx * col_w
        draw.text((kx, 566), k_lbl, font=f_small, fill=TEXT_MUTED)
        draw.text((kx, 584), k_val, font=f_stat, fill=k_col)

    out_path = _make_out_path("growth_trend", project, output_dir=output_dir)
    img.save(out_path, format="PNG", optimize=True)
    return str(out_path)
