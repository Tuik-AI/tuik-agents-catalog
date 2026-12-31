"""Storybook watercolor and hand-inked astrological chart wheel renderer.

Design contract:
- Pure solid white (#FFFFFF) canvas edge-to-edge ALWAYS, zero cream or beige background wash.
- Visual cohesion with Celeste's Anthony Browne storybook illustrations:
  * Real hand-painted watercolor textures (Fire terracotta, Earth sage, Air dusty sky, Water
    twilight lavender) masked cleanly inside each zodiac wedge and summary card with soft
    wet-edge watercolor pigment pooling.
  * Organic hand-inked warm sepia-charcoal double-rim circles, radial house cusps,
    watercolor-pencil aspect lines, parchment-tinted hand-sketched planet pills, and
    delicate celestial/botanical corner vignettes.
  * Warm storybook typography (Courgette, Lora, Patrick Hand).
- 100% mathematical accuracy driven directly by Swiss Ephemeris.
- Phone-first Telegram readability: compact 1080x1380 portrait canvas (2x supersampled),
  large upright sign names, big zero-overlap planet pills, bold Big Three watercolor cards.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import math
import os
from pathlib import Path
import tempfile
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from astro_constants import SIGNS
import astro_store as store

logger = logging.getLogger(__name__)

ASSETS_ROOT = Path(__file__).resolve().parents[2] / "assets"
CHART_ASSETS_DIR = ASSETS_ROOT / "chart"
FONTS_DIR = ASSETS_ROOT / "fonts"

BG_WHITE = (255, 255, 255)
INK_SEPIA = (48, 38, 32)
INK_SEPIA_SOFT = (96, 80, 66)
INK_PENCIL = (156, 140, 124)
INK_FAINT = (188, 174, 158)
RIM_PARCHMENT = (244, 238, 224)
PILL_PARCHMENT = (253, 250, 242)
PILL_OUTER_TINT = (238, 245, 250)
OUTER_INK_BLUE = (44, 78, 112)
BADGE_WAX = (46, 39, 34)
BADGE_CREAM = (253, 249, 240)

ELEMENT_FALLBACK = {
    "Fire": (244, 212, 192),
    "Earth": (218, 228, 200),
    "Air": (212, 230, 240),
    "Water": (218, 220, 239),
}

ELEMENT_WASH_FILE = {
    "Fire": "wash_fogo.png",
    "Earth": "wash_terra.png",
    "Air": "wash_ar.png",
    "Water": "wash_agua.png",
}

ELEMENT_ACCENT = {
    "Fire": (152, 74, 52),
    "Earth": (82, 110, 64),
    "Air": (60, 102, 134),
    "Water": (84, 86, 138),
}

ELEMENT_BLOOM = {
    "Fire": (204, 142, 112),
    "Earth": (152, 168, 124),
    "Air": (140, 174, 196),
    "Water": (150, 152, 192),
}

ASPECT_COLORS = {
    "Conjunction": (194, 142, 42),
    "Trine": (58, 106, 152),
    "Sextile": (76, 128, 84),
    "Square": (184, 78, 58),
    "Opposition": (156, 62, 78),
}

PLANET_SHORT = {
    "Sun": "Sun",
    "Moon": "Moon",
    "Mercury": "Mer",
    "Venus": "Ven",
    "Mars": "Mar",
    "Jupiter": "Jup",
    "Saturn": "Sat",
    "Uranus": "Ura",
    "Neptune": "Nep",
    "Pluto": "Plu",
    "North Node": "NN",
    "South Node": "SN",
}

SIGN_ELEMENT_MAP = {s["en"]: s["element"] for s in SIGNS}
SIGN_ELEMENT_MAP.update({s["pt"]: s["element"] for s in SIGNS})

_ASSET_CACHE: dict[str, Image.Image] = {}


def _load_asset(filename: str, mode: str = "RGBA") -> Image.Image | None:
    key = f"{filename}:{mode}"
    if key in _ASSET_CACHE:
        return _ASSET_CACHE[key]
    p = CHART_ASSETS_DIR / filename
    if not p.is_file():
        return None
    try:
        im = Image.open(p).convert(mode)
        _ASSET_CACHE[key] = im
        return im
    except Exception:
        return None


def _load_font(
    size: int,
    *,
    role: str = "body",
    weight: int | None = None,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load storybook fonts with graceful fallback."""
    role_map: dict[str, list[Path]] = {
        "title": [
            FONTS_DIR / "Courgette-Regular.ttf",
            FONTS_DIR / "Lora-Italic-Var.ttf",
            Path("/usr/share/fonts/opentype/urw-base35/Z003-MediumItalic.otf"),
        ],
        "italic": [
            FONTS_DIR / "Lora-Italic-Var.ttf",
            FONTS_DIR / "EBGaramond-Italic-Var.ttf",
            Path("/usr/share/fonts/opentype/urw-base35/P052-Italic.otf"),
        ],
        "sign": [
            FONTS_DIR / "PatrickHand-Regular.ttf",
            FONTS_DIR / "Lora-Var.ttf",
            Path("/usr/share/fonts/opentype/urw-base35/P052-Bold.otf"),
        ],
        "card_val": [
            FONTS_DIR / "Courgette-Regular.ttf",
            FONTS_DIR / "Lora-Italic-Var.ttf",
            Path("/usr/share/fonts/opentype/urw-base35/P052-BoldItalic.otf"),
        ],
        "serif": [
            FONTS_DIR / "Lora-Var.ttf",
            FONTS_DIR / "EBGaramond-Var.ttf",
            Path("/usr/share/fonts/opentype/urw-base35/P052-Bold.otf"),
        ],
        "body": [
            FONTS_DIR / "Lora-Var.ttf",
            Path("/usr/share/fonts/opentype/tlwg/Loma-Bold.otf"),
        ],
    }
    candidates = role_map.get(role, role_map["body"])
    for path in candidates:
        if path.is_file():
            try:
                f = ImageFont.truetype(str(path), size)
                if weight is not None:
                    with contextlib.suppress(Exception):
                        f.set_variation_by_axes([weight])
                return f
            except Exception as exc:
                logger.debug("Failed loading font %s: %s", path, exc)
                continue
    return ImageFont.load_default()


def _astro_angle_rad(lon_deg: float, asc_deg: float) -> float:
    screen_deg = (180.0 - (lon_deg - asc_deg)) % 360.0
    return math.radians(screen_deg)


def _polar(cx: float, cy: float, r: float, angle_rad: float) -> tuple[float, float]:
    return (cx + r * math.cos(angle_rad), cy + r * math.sin(angle_rad))


def _text_size(draw: ImageDraw.ImageDraw, text: str, font: Any) -> tuple[float, float]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return float(bbox[2] - bbox[0]), float(bbox[3] - bbox[1])


def _draw_centered_text(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    text: str,
    font: Any,
    fill: tuple[int, ...],
) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    cx_off = (bbox[0] + bbox[2]) / 2.0
    cy_off = (bbox[1] + bbox[3]) / 2.0
    draw.text((x - cx_off, y - cy_off), text, font=font, fill=fill)


def _wobble_r(theta: float, seed: float, amp: float) -> float:
    """Deterministic low-frequency multi-harmonic radial jitter simulating dip-pen ink."""
    return amp * (
        0.48 * math.sin(3.0 * theta + seed * 1.7)
        + 0.30 * math.cos(7.0 * theta - seed * 2.3)
        + 0.22 * math.sin(13.0 * theta + seed * 0.9)
    )


def _sketch_arc_pts(
    cx: float,
    cy: float,
    r: float,
    a0_rad: float,
    a1_rad: float,
    *,
    seed: float = 1.0,
    amp: float = 2.0,
    steps: int = 24,
) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for k in range(steps + 1):
        t = k / float(steps)
        th = a0_rad + (a1_rad - a0_rad) * t
        rr = r + _wobble_r(th, seed, amp)
        pts.append((cx + rr * math.cos(th), cy + rr * math.sin(th)))
    return pts


def _draw_sketch_circle(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    r: float,
    *,
    color: tuple[int, ...] = INK_SEPIA,
    width: int = 5,
    seed: float = 1.0,
    amp: float = 2.1,
    double_nib: bool = True,
) -> None:
    """Draw an organic hand-inked circle with optional whisper-thin secondary dip-pen pass."""
    steps = 220
    pts = _sketch_arc_pts(cx, cy, r, 0.0, 2.0 * math.pi, seed=seed, amp=amp, steps=steps)
    pts[-1] = pts[0]
    draw.line(pts, fill=color, width=width, joint="curve")
    if double_nib:
        pts2 = _sketch_arc_pts(
            cx + 1.2,
            cy - 0.9,
            r + 0.6,
            0.0,
            2.0 * math.pi,
            seed=seed + 4.3,
            amp=amp * 1.15,
            steps=steps,
        )
        pts2[-1] = pts2[0]
        soft = (color[0], color[1], color[2], 125) if len(color) == 4 else color
        draw.line(pts2, fill=soft, width=max(2, width // 2), joint="curve")


def _draw_sketch_line(
    draw: ImageDraw.ImageDraw,
    p1: tuple[float, float],
    p2: tuple[float, float],
    *,
    color: tuple[int, ...] = INK_SEPIA,
    width: int = 4,
    seed: float = 1.0,
    amp: float = 1.8,
    steps: int = 16,
) -> None:
    """Draw a subtly hand-drawn dip-pen line segment."""
    x1, y1 = p1
    x2, y2 = p2
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if length < 1.0:
        return
    nx, ny = -dy / length, dx / length
    pts: list[tuple[float, float]] = []
    for k in range(steps + 1):
        t = k / float(steps)
        env = math.sin(math.pi * t)
        off = amp * env * (
            0.65 * math.sin(2.5 * math.pi * t + seed * 1.9)
            + 0.35 * math.cos(5.0 * math.pi * t - seed * 3.1)
        )
        pts.append((x1 + dx * t + nx * off, y1 + dy * t + ny * off))
    draw.line(pts, fill=color, width=width, joint="curve")


def _draw_watercolor_aspect(
    overlay: Image.Image,
    p1: tuple[float, float],
    p2: tuple[float, float],
    color: tuple[int, int, int],
    *,
    strong: bool = True,
    seed: float = 1.0,
) -> None:
    """Paint a layered watercolor-pencil aspect line onto an RGBA overlay."""
    odraw = ImageDraw.Draw(overlay)
    halo_w = 11 if strong else 8
    _draw_sketch_line(
        odraw,
        p1,
        p2,
        color=(color[0], color[1], color[2], 95),
        width=halo_w,
        seed=seed + 0.4,
        amp=2.4,
        steps=20,
    )
    core_w = 6 if strong else 4
    _draw_sketch_line(
        odraw,
        p1,
        p2,
        color=(color[0], color[1], color[2], 235),
        width=core_w,
        seed=seed,
        amp=1.9,
        steps=20,
    )


def _rounded_rect_sketch_pts(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    radius: float,
    *,
    seed: float = 1.0,
    amp: float = 1.8,
) -> list[tuple[float, float]]:
    """Build a closed subtly hand-sketched rounded-rectangle polygon."""
    r = min(radius, (x1 - x0) / 2.0, (y1 - y0) / 2.0)
    pts: list[tuple[float, float]] = []

    def _add_edge(ax: float, ay: float, bx: float, by: float, segs: int, s: float) -> None:
        dx, dy = bx - ax, by - ay
        ln = math.hypot(dx, dy)
        if ln < 1.0:
            return
        nx, ny = -dy / ln, dx / ln
        for k in range(segs):
            t = k / float(segs)
            env = math.sin(math.pi * t)
            off = amp * env * (0.65 * math.sin(3.0 * math.pi * t + s) + 0.35 * math.cos(5.0 * math.pi * t - s))
            pts.append((ax + dx * t + nx * off, ay + dy * t + ny * off))

    def _add_corner(ccx: float, ccy: float, a0: float, a1: float, s: float) -> None:
        for k in range(10):
            t = k / 10.0
            th = a0 + (a1 - a0) * t
            rr = r + 0.45 * amp * math.sin(4.0 * th + s)
            pts.append((ccx + rr * math.cos(th), ccy + rr * math.sin(th)))

    _add_edge(x0 + r, y0, x1 - r, y0, 18, seed + 0.1)
    _add_corner(x1 - r, y0 + r, -math.pi / 2.0, 0.0, seed + 1.1)
    _add_edge(x1, y0 + r, x1, y1 - r, 10, seed + 2.1)
    _add_corner(x1 - r, y1 - r, 0.0, math.pi / 2.0, seed + 3.1)
    _add_edge(x1 - r, y1, x0 + r, y1, 18, seed + 4.1)
    _add_corner(x0 + r, y1 - r, math.pi / 2.0, math.pi, seed + 5.1)
    _add_edge(x0, y1 - r, x0, y0 + r, 10, seed + 6.1)
    _add_corner(x0 + r, y0 + r, math.pi, 1.5 * math.pi, seed + 7.1)
    pts.append(pts[0])
    return pts


def _sample_watercolor_patch(element: str, w: int, h: int, variant_idx: int) -> Image.Image:
    """Return a unique rotated/cropped real watercolor pigment patch of size (w, h)."""
    wash = _load_asset(ELEMENT_WASH_FILE.get(element, ""), mode="RGB")
    if wash is None:
        return Image.new("RGB", (w, h), ELEMENT_FALLBACK.get(element, (242, 238, 230)))
    rot_deg = (variant_idx * 90) % 360
    src = wash.rotate(rot_deg) if rot_deg else wash
    sw, sh = src.size
    if sw < w or sh < h:
        scale = max(w / sw, h / sh) * 1.12
        src = src.resize((int(sw * scale) + 2, int(sh * scale) + 2), Image.Resampling.BILINEAR)
        sw, sh = src.size
    max_ox = max(1, sw - w)
    max_oy = max(1, sh - h)
    ox = (variant_idx * 173) % max_ox
    oy = (variant_idx * 251) % max_oy
    return src.crop((ox, oy, ox + w, oy + h))


def _composite_watercolor_region(
    canvas: Image.Image,
    poly: list[tuple[float, float]],
    element: str,
    variant_idx: int,
    *,
    bloom_strength: float = 0.28,
) -> None:
    """Fill a polygon with watercolor texture plus soft wet-edge pigment bloom."""
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    pad = 16
    x0 = max(0, int(math.floor(min(xs))) - pad)
    y0 = max(0, int(math.floor(min(ys))) - pad)
    x1 = min(canvas.width, int(math.ceil(max(xs))) + pad)
    y1 = min(canvas.height, int(math.ceil(max(ys))) + pad)
    bw, bh = x1 - x0, y1 - y0
    if bw <= 2 or bh <= 2:
        return

    local_poly = [(px - x0, py - y0) for px, py in poly]
    mask = Image.new("L", (bw, bh), 0)
    ImageDraw.Draw(mask).polygon(local_poly, fill=255)
    soft_mask = mask.filter(ImageFilter.GaussianBlur(radius=1.0))

    patch = _sample_watercolor_patch(element, bw, bh, variant_idx)

    if bloom_strength > 0:
        blurred = mask.filter(ImageFilter.GaussianBlur(radius=10.0))
        edge_ring = ImageChops.subtract(mask, blurred)
        edge_alpha = edge_ring.point(lambda v: min(255, int(v * bloom_strength * 2.1)))
        bloom_layer = Image.new("RGB", (bw, bh), ELEMENT_BLOOM.get(element, (160, 150, 140)))
        patch = Image.composite(bloom_layer, patch, edge_alpha)

    canvas.paste(patch, (x0, y0), soft_mask)


def _draw_sketch_pill(
    canvas: Image.Image,
    cx: float,
    cy: float,
    text: str,
    font: Any,
    *,
    bg: tuple[int, int, int] = PILL_PARCHMENT,
    fg: tuple[int, int, int] = INK_SEPIA,
    outline: tuple[int, int, int] = INK_SEPIA,
    pad_x: float = 24.0,
    pad_y: float = 15.0,
    border_w: int = 4,
    seed: float = 1.0,
) -> None:
    """Draw a hand-inked organic pill badge with warm storybook fill."""
    draw = ImageDraw.Draw(canvas)
    tw, th = _text_size(draw, text, font)
    x0 = cx - tw / 2.0 - pad_x
    y0 = cy - th / 2.0 - pad_y
    x1 = cx + tw / 2.0 + pad_x
    y1 = cy + th / 2.0 + pad_y
    rad = (y1 - y0) / 2.0
    pts = _rounded_rect_sketch_pts(x0, y0, x1, y1, rad, seed=seed, amp=1.35)
    draw.polygon(pts, fill=bg)
    draw.line(pts, fill=outline, width=border_w, joint="curve")
    _draw_centered_text(draw, cx, cy, text, font, fg)


def _paste_ornament(
    canvas: Image.Image,
    filename: str,
    center_x: float,
    center_y: float,
    target_w: int,
    *,
    rotate_deg: float = 0.0,
) -> None:
    """Composite a pre-trimmed transparent celestial or botanical ornament."""
    orn = _load_asset(filename, mode="RGBA")
    if orn is None:
        return
    if rotate_deg:
        orn = orn.rotate(rotate_deg, resample=Image.Resampling.BICUBIC, expand=True)
    ow, oh = orn.size
    if ow <= 0 or oh <= 0:
        return
    scale = target_w / float(ow)
    nw = max(1, int(round(ow * scale)))
    nh = max(1, int(round(oh * scale)))
    resized = orn.resize((nw, nh), Image.Resampling.LANCZOS)
    px = int(round(center_x - nw / 2.0))
    py = int(round(center_y - nh / 2.0))
    canvas.paste(resized, (px, py), resized)


def _draw_rotated_ring_label(
    base_img: Image.Image,
    cx: float,
    cy: float,
    radius: float,
    mid_lon: float,
    asc_deg: float,
    text: str,
    font: Any,
    fill: tuple[int, int, int],
) -> None:
    """Draw large upright sign names tangent to the watercolor zodiac ring."""
    rad = _astro_angle_rad(mid_lon, asc_deg)
    tx, ty = _polar(cx, cy, radius, rad)
    screen_deg = math.degrees(rad) % 360.0

    rot = 270.0 - screen_deg if 180.0 <= screen_deg < 360.0 else 90.0 - screen_deg

    tmp_w, tmp_h = 680, 190
    txt_img = Image.new("RGBA", (tmp_w, tmp_h), (255, 255, 255, 0))
    tdraw = ImageDraw.Draw(txt_img)
    _draw_centered_text(tdraw, tmp_w / 2.0, tmp_h / 2.0, text, font, (*fill, 255))
    rotated = txt_img.rotate(rot, resample=Image.Resampling.BICUBIC, expand=True)
    rw, rh = rotated.size
    base_img.paste(rotated, (int(tx - rw / 2.0), int(ty - rh / 2.0)), rotated)


def _place_planet_pills(
    planets: list[dict[str, Any]],
    cx: float,
    cy: float,
    r_label: float,
    asc_deg: float,
    pill_w: float = 218.0,
    pill_h: float = 84.0,
) -> list[tuple[dict[str, Any], float, float]]:
    """Compute guaranteed non-overlapping (planet, x, y) pill centers."""
    items = sorted(planets, key=lambda p: float(p["longitude"]))
    angles = [float(p["longitude"]) for p in items]
    radii = [r_label for _ in items]

    n = len(items)
    min_deg = 21.0
    for _ in range(45):
        changed = False
        for i in range(n):
            for j in range(i + 1, n):
                diff = (angles[j] - angles[i]) % 360.0
                if diff > 180.0:
                    diff = 360.0 - diff
                    sgn = -1.0
                else:
                    sgn = 1.0
                if diff < min_deg:
                    push = (min_deg - diff) / 2.0 + 0.35
                    angles[i] = (angles[i] - sgn * push) % 360.0
                    angles[j] = (angles[j] + sgn * push) % 360.0
                    changed = True
        if not changed:
            break

    pad = 14.0
    for _ in range(38):
        overlapped = False
        coords = [_polar(cx, cy, radii[i], _astro_angle_rad(angles[i], asc_deg)) for i in range(n)]
        for i in range(n):
            for j in range(i + 1, n):
                dx = abs(coords[i][0] - coords[j][0])
                dy = abs(coords[i][1] - coords[j][1])
                if dx < (pill_w + pad) and dy < (pill_h + pad):
                    overlapped = True
                    diff = (angles[j] - angles[i]) % 360.0
                    sgn = 1.0 if diff <= 180.0 else -1.0
                    angles[i] = (angles[i] - sgn * 3.5) % 360.0
                    angles[j] = (angles[j] + sgn * 3.5) % 360.0
        if not overlapped:
            break

    return [
        (items[i], *_polar(cx, cy, radii[i], _astro_angle_rad(angles[i], asc_deg)))
        for i in range(n)
    ]


def _short_pos(formatted: str) -> str:
    if not formatted or "Unknown" in formatted or "Desconhecido" in formatted:
        return "No time"
    parts = formatted.split(" ", 1)
    if len(parts) == 2 and "°" in parts[0]:
        deg = parts[0].split("°", 1)[0]
        return f"{deg}° {parts[1]}"
    return formatted


def _fit_font_to_width(draw: Any, text: str, start_sz: int, min_sz: int, step: int, max_w: float, **font_kw: Any) -> Any:
    sz = start_sz
    font = _load_font(sz, **font_kw)
    while _text_size(draw, text, font)[0] > max_w and sz > min_sz:
        sz -= step
        font = _load_font(sz, **font_kw)
    return font


def _draw_zodiac_ring(img: Any, cx: float, cy: float, r_outer_rim2: float, r_outer_ring: float, r_zodiac_inner: float, asc_deg: float, font_sign: Any) -> Any:
    draw = ImageDraw.Draw(img)
    outer_bezel_pts = _sketch_arc_pts(cx, cy, r_outer_rim2, 0.0, 2.0 * math.pi, seed=1.1, amp=2.0, steps=220)
    draw.polygon(outer_bezel_pts, fill=RIM_PARCHMENT)

    for idx, s in enumerate(SIGNS):
        rad_end = _astro_angle_rad((idx + 1) * 30.0, asc_deg)
        rad_start = _astro_angle_rad(idx * 30.0, asc_deg)
        delta = (rad_start - rad_end) % (2.0 * math.pi)
        if delta > math.pi:
            delta -= 2.0 * math.pi
        a0, a1 = rad_end, rad_end + delta
        outer_arc = _sketch_arc_pts(cx, cy, r_outer_ring, a0, a1, seed=2.2, amp=1.9, steps=26)
        inner_arc = _sketch_arc_pts(cx, cy, r_zodiac_inner, a1, a0, seed=3.3, amp=1.7, steps=26)
        _composite_watercolor_region(img, outer_arc + inner_arc, s["element"], variant_idx=idx + 1, bloom_strength=0.26)

    draw = ImageDraw.Draw(img)
    inner_clear_pts = _sketch_arc_pts(cx, cy, r_zodiac_inner, 0.0, 2.0 * math.pi, seed=3.3, amp=1.7, steps=220)
    draw.polygon(inner_clear_pts, fill=BG_WHITE)

    for idx in range(12):
        rad = _astro_angle_rad(idx * 30.0, asc_deg)
        p_in = _polar(cx, cy, r_zodiac_inner + _wobble_r(rad, 3.3, 1.7), rad)
        p_out = _polar(cx, cy, r_outer_ring + _wobble_r(rad, 2.2, 1.9), rad)
        _draw_sketch_line(draw, p_in, p_out, color=INK_SEPIA, width=4, seed=10.0 + idx, amp=1.4, steps=10)

    for deg in range(0, 360, 10):
        if deg % 30 == 0:
            continue
        rad = _astro_angle_rad(float(deg), asc_deg)
        _draw_sketch_line(
            draw,
            _polar(cx, cy, r_zodiac_inner, rad),
            _polar(cx, cy, r_zodiac_inner + 14.0, rad),
            color=INK_SEPIA_SOFT,
            width=3,
            seed=50.0 + deg,
            amp=0.6,
            steps=4,
        )

    _draw_sketch_circle(draw, cx, cy, r_outer_rim2, color=INK_SEPIA_SOFT, width=4, seed=1.1, amp=2.0, double_nib=False)
    _draw_sketch_circle(draw, cx, cy, r_outer_ring, color=INK_SEPIA, width=6, seed=2.2, amp=1.9, double_nib=True)
    _draw_sketch_circle(draw, cx, cy, r_zodiac_inner, color=INK_SEPIA, width=6, seed=3.3, amp=1.7, double_nib=True)

    r_sign_mid = (r_outer_ring + r_zodiac_inner) / 2.0 + 3.0
    for idx, s in enumerate(SIGNS):
        _draw_rotated_ring_label(img, cx, cy, r_sign_mid, idx * 30.0 + 15.0, asc_deg, s["en"], font_sign, INK_SEPIA)
    return ImageDraw.Draw(img)


def _draw_houses_and_aspects(
    img: Any,
    draw: Any,
    chart_inner: dict[str, Any],
    chart_outer: dict[str, Any] | None,
    *,
    cx: float,
    cy: float,
    r_zodiac_inner: float,
    r_house_inner: float,
    asc_deg: float,
    font_house: Any,
) -> tuple[Any, list[dict[str, Any]]]:
    _draw_sketch_circle(draw, cx, cy, r_house_inner, color=INK_SEPIA, width=5, seed=4.4, amp=1.6, double_nib=True)
    houses = chart_inner.get("houses") or []
    for i, h in enumerate(houses):
        cusp_lon = float(h["longitude"])
        rad = _astro_angle_rad(cusp_lon, asc_deg)
        is_angle = i in (0, 3, 6, 9)
        _draw_sketch_line(
            draw,
            _polar(cx, cy, r_house_inner, rad),
            _polar(cx, cy, r_zodiac_inner, rad),
            color=INK_SEPIA if is_angle else INK_PENCIL,
            width=6 if is_angle else 3,
            seed=100.0 + i,
            amp=1.6 if is_angle else 1.2,
            steps=14,
        )
        next_lon = float(houses[(i + 1) % 12]["longitude"])
        span = (next_lon - cusp_lon) % 360.0
        mid_rad = _astro_angle_rad((cusp_lon + span / 2.0) % 360.0, asc_deg)
        hx, hy = _polar(cx, cy, r_house_inner + (32.0 if chart_outer else 46.0), mid_rad)
        _draw_centered_text(draw, hx, hy, str(h["house"]), font_house, INK_SEPIA_SOFT)

    aspect_overlay = Image.new("RGBA", img.size, (255, 255, 255, 0))
    inner_planets = [p for p in chart_inner.get("planets", []) if p["name"] not in ("North Node", "South Node")]
    if chart_outer is None:
        by_a = {p["name"]: p for p in inner_planets}
        by_b = by_a
        aspects_src = chart_inner.get("aspects", [])[:9]
        seed_offset = 200.0
    else:
        outer_planets = [p for p in chart_outer.get("planets", []) if p["name"] not in ("North Node", "South Node")]
        from astro_ephem import _find_aspects

        aspects_src = _find_aspects(inner_planets, outer_planets, mode="synastry")[:9]
        by_a = {p["name"]: p for p in inner_planets}
        by_b = {p["name"]: p for p in outer_planets}
        seed_offset = 250.0

    for idx, asp in enumerate(aspects_src):
        pa = by_a.get(asp["planet_a"])
        pb = by_b.get(asp["planet_b"])
        if not pa or not pb:
            continue
        p1 = _polar(cx, cy, r_house_inner - 16.0, _astro_angle_rad(float(pa["longitude"]), asc_deg))
        p2 = _polar(cx, cy, r_house_inner - 16.0, _astro_angle_rad(float(pb["longitude"]), asc_deg))
        col = ASPECT_COLORS.get(asp["aspect"], INK_PENCIL)
        strong = True if chart_outer is not None else float(asp.get("orb", 5.0)) <= 2.5
        _draw_watercolor_aspect(aspect_overlay, p1, p2, col, strong=strong, seed=seed_offset + idx * 1.7)

    return Image.alpha_composite(img.convert("RGBA"), aspect_overlay).convert("RGB"), inner_planets


def _draw_synastry_bottom_cards(
    img: Any,
    chart_inner: dict[str, Any],
    chart_outer: dict[str, Any],
    *,
    width: int,
    y_top: float,
    card_h: float,
    margin_x: float,
    font_card_kicker: Any,
) -> None:
    gap = 38.0
    card_w = (width - 2 * margin_x - gap) / 2.0
    pairs = (
        (f"{chart_inner.get('name', 'Person A')} (inner)", chart_inner.get("big_three", {}), "Earth", INK_SEPIA, INK_SEPIA_SOFT),
        (f"{chart_outer.get('name', 'Person B')} (outer)", chart_outer.get("big_three", {}), "Air", OUTER_INK_BLUE, (84, 118, 152)),
    )
    font_syn_val = _load_font(44, role="serif", weight=650)
    for idx, (who, bdata, elem_wash, fg_c, out_c) in enumerate(pairs):
        x0 = margin_x + idx * (card_w + gap)
        x1 = x0 + card_w
        poly = _rounded_rect_sketch_pts(x0, y_top, x1, y_top + card_h, 36.0, seed=600.0 + idx, amp=2.0)
        _composite_watercolor_region(img, poly, elem_wash, variant_idx=20 + idx, bloom_strength=0.22)
        draw = ImageDraw.Draw(img)
        draw.line(poly, fill=out_c, width=4, joint="curve")
        _draw_centered_text(draw, (x0 + x1) / 2.0, y_top + 56, who, font_card_kicker, fg_c)
        sun_v = str(bdata.get("sun") or bdata.get("sol") or "")
        moon_v = str(bdata.get("moon") or bdata.get("lua") or "")
        asc_v = str(bdata.get("ascendant") or bdata.get("ascendente") or "")
        _draw_centered_text(draw, (x0 + x1) / 2.0, y_top + 124, f"Sun {_short_pos(sun_v)}  ·  Moon {_short_pos(moon_v)}", font_syn_val, INK_SEPIA)
        _draw_centered_text(draw, (x0 + x1) / 2.0, y_top + 178, f"Rising: {_short_pos(asc_v)}", font_syn_val, INK_SEPIA_SOFT)


def _draw_single_bottom_cards(
    img: Any,
    b3: dict[str, Any],
    *,
    width: int,
    y_top: float,
    card_h: float,
    margin_x: float,
    font_card_kicker: Any,
    font_card_val: Any,
) -> None:
    gap = 32.0
    card_w = (width - 2 * margin_x - 2 * gap) / 3.0
    pillars = (
        ("SUN", _short_pos(str(b3.get("sun") or b3.get("sol") or ""))),
        ("MOON", _short_pos(str(b3.get("moon") or b3.get("lua") or ""))),
        ("RISING", _short_pos(str(b3.get("ascendant") or b3.get("ascendente") or ""))),
    )
    for idx, (kicker, val) in enumerate(pillars):
        x0 = margin_x + idx * (card_w + gap)
        x1 = x0 + card_w
        sign_part = val.split(" ", 1)[1] if " " in val else ""
        elem = SIGN_ELEMENT_MAP.get(sign_part, "Earth")
        accent = ELEMENT_ACCENT.get(elem, INK_SEPIA_SOFT)
        poly = _rounded_rect_sketch_pts(x0, y_top, x1, y_top + card_h, 36.0, seed=620.0 + idx * 2.0, amp=2.0)
        _composite_watercolor_region(img, poly, elem, variant_idx=30 + idx, bloom_strength=0.26)
        draw = ImageDraw.Draw(img)
        draw.line(poly, fill=INK_SEPIA_SOFT, width=4, joint="curve")
        _draw_centered_text(draw, (x0 + x1) / 2.0, y_top + 64, kicker, font_card_kicker, accent)
        f_val = _fit_font_to_width(draw, val, 58, 42, 4, card_w - 48, role="card_val") if _text_size(draw, val, font_card_val)[0] > (card_w - 48) else font_card_val
        _draw_centered_text(draw, (x0 + x1) / 2.0, y_top + 148, val, f_val, INK_SEPIA)


def _draw_aspect_legend(img: Any, cx: float, font_legend: Any) -> None:
    draw = ImageDraw.Draw(img)
    y_leg = 2678.0
    leg_items = (
        ("Trine", ASPECT_COLORS["Trine"]),
        ("Sextile", ASPECT_COLORS["Sextile"]),
        ("Square / Opposition", ASPECT_COLORS["Square"]),
        ("Conjunction", ASPECT_COLORS["Conjunction"]),
    )
    dot_r = 15.0
    item_gap = 64.0
    total_w = sum(_text_size(draw, lbl, font_legend)[0] + dot_r * 2 + 18 for lbl, _ in leg_items) + item_gap * (len(leg_items) - 1)
    cur_x = cx - total_w / 2.0
    for idx, (lbl, col) in enumerate(leg_items):
        dot_pts = _sketch_arc_pts(cur_x + dot_r, y_leg, dot_r, 0.0, 2.0 * math.pi, seed=700.0 + idx, amp=1.3, steps=24)
        draw.polygon(dot_pts, fill=col)
        draw.line(dot_pts, fill=INK_SEPIA_SOFT, width=2, joint="curve")
        tw, _ = _text_size(draw, lbl, font_legend)
        _draw_centered_text(draw, cur_x + dot_r * 2 + 18 + tw / 2.0, y_leg, lbl, font_legend, INK_SEPIA)
        cur_x += dot_r * 2 + 18 + tw + item_gap


def _draw_bottom_cards_and_legend(
    img: Any,
    chart_inner: dict[str, Any],
    chart_outer: dict[str, Any] | None,
    *,
    width: int,
    cx: float,
    font_card_kicker: Any,
    font_card_val: Any,
    font_legend: Any,
) -> None:
    y_cards_top, card_h, margin_x = 2378.0, 224.0, 66.0
    outer_b3 = chart_outer.get("big_three") if isinstance(chart_outer, dict) else None
    if outer_b3 and chart_outer is not None:
        _draw_synastry_bottom_cards(img, chart_inner, chart_outer, width=width, y_top=y_cards_top, card_h=card_h, margin_x=margin_x, font_card_kicker=font_card_kicker)
    else:
        _draw_single_bottom_cards(img, chart_inner.get("big_three", {}), width=width, y_top=y_cards_top, card_h=card_h, margin_x=margin_x, font_card_kicker=font_card_kicker, font_card_val=font_card_val)
    _draw_aspect_legend(img, cx, font_legend)


def render_chart_wheel(
    chart_inner: dict[str, Any],
    *,
    chart_outer: dict[str, Any] | None = None,
    title: str = "",
    subtitle: str = "",
) -> str:
    """Render a watercolor and hand-inked 1080x1380 PNG chart on PURE WHITE (#FFFFFF)."""
    W, H = 2160, 2760
    img = Image.new("RGB", (W, H), BG_WHITE)

    cx, cy = W / 2.0, 1320.0
    r_outer_rim2 = 954.0
    r_outer_ring = 938.0
    r_zodiac_inner = 768.0
    r_outer_planet = 690.0 if chart_outer else 618.0
    r_inner_planet = 510.0 if chart_outer else 618.0
    r_house_inner = 328.0 if chart_outer else 422.0

    main_title = title or f"Natal Chart · {chart_inner.get('name', '')}"
    if not subtitle:
        subtitle = f"{chart_inner.get('birth_date', '')}  ·  {chart_inner.get('birth_time', '')}  ·  {chart_inner.get('city', '')}"

    tmp_draw = ImageDraw.Draw(img)
    font_title = _fit_font_to_width(tmp_draw, main_title, 112, 68, 6, 1280, role="title")
    font_sub = _fit_font_to_width(tmp_draw, subtitle, 48, 32, 3, 1240, role="italic", weight=550)
    font_sign = _load_font(68, role="sign")
    font_house = _load_font(36 if chart_outer else 44, role="serif", weight=600)
    font_planet = _load_font(46 if not chart_outer else 38, role="serif", weight=650)
    font_axis = _load_font(40, role="serif", weight=700)
    font_card_kicker = _load_font(38, role="serif", weight=700)
    font_card_val = _load_font(58, role="card_val")
    font_legend = _load_font(42, role="italic", weight=600)

    _paste_ornament(img, "ornament_tl.png", 252, 332, 418, rotate_deg=-4.0)
    _paste_ornament(img, "ornament_tr.png", 1894, 342, 456, rotate_deg=3.0)
    _paste_ornament(img, "ornament_bl.png", 195, 2065, 196, rotate_deg=-6.0)
    _paste_ornament(img, "ornament_br.png", 1950, 2050, 215, rotate_deg=4.0)

    draw = ImageDraw.Draw(img)
    _draw_centered_text(draw, cx, 110, main_title, font_title, INK_SEPIA)
    _draw_centered_text(draw, cx, 214, subtitle, font_sub, INK_SEPIA_SOFT)

    asc_deg = float((chart_inner.get("ascendant") or {}).get("longitude", 0.0))
    draw = _draw_zodiac_ring(img, cx, cy, r_outer_rim2, r_outer_ring, r_zodiac_inner, asc_deg, font_sign)
    img, inner_planets = _draw_houses_and_aspects(
        img, draw, chart_inner, chart_outer,
        cx=cx, cy=cy, r_zodiac_inner=r_zodiac_inner, r_house_inner=r_house_inner,
        asc_deg=asc_deg, font_house=font_house,
    )
    draw = ImageDraw.Draw(img)

    def _draw_planet_ring(
        plist: list[dict[str, Any]],
        r_label: float,
        r_tick: float,
        fg_color: tuple[int, int, int],
        pill_bg: tuple[int, int, int],
        pill_outline: tuple[int, int, int],
        seed_base: float,
    ) -> None:
        placed = _place_planet_pills(
            plist, cx, cy, r_label, asc_deg,
            pill_w=220.0 if not chart_outer else 188.0,
            pill_h=86.0 if not chart_outer else 72.0,
        )
        for idx, (p, lx, ly) in enumerate(placed):
            true_rad = _astro_angle_rad(float(p["longitude"]), asc_deg)
            dot = _polar(cx, cy, r_tick, true_rad)
            _draw_sketch_line(draw, dot, (lx, ly), color=INK_PENCIL, width=3, seed=seed_base + idx, amp=1.0, steps=8)
            draw.ellipse([dot[0] - 11, dot[1] - 11, dot[0] + 11, dot[1] + 11], fill=fg_color)
            abbr = PLANET_SHORT.get(p["name"], p["name"][:3])
            rx = "R" if p.get("retrograde") else ""
            label = f"{abbr}{rx} {int(float(p.get('degree', 0)))}°"
            _draw_sketch_pill(
                img, lx, ly, label, font_planet, bg=pill_bg, fg=fg_color, outline=pill_outline,
                pad_x=22 if not chart_outer else 16, pad_y=15 if not chart_outer else 12,
                border_w=4, seed=seed_base + idx * 2.1,
            )

    _draw_planet_ring(
        inner_planets, r_inner_planet,
        r_zodiac_inner - 18.0 if not chart_outer else r_house_inner + 18.0,
        INK_SEPIA, PILL_PARCHMENT, INK_SEPIA_SOFT, seed_base=300.0,
    )
    if chart_outer is not None:
        _draw_sketch_circle(draw, cx, cy, 602.0, color=INK_FAINT, width=3, seed=5.5, amp=1.4, double_nib=False)
        outer_planets = [p for p in chart_outer.get("planets", []) if p["name"] not in ("North Node", "South Node")]
        _draw_planet_ring(outer_planets, r_outer_planet, r_zodiac_inner - 18.0, OUTER_INK_BLUE, PILL_OUTER_TINT, (84, 118, 152), seed_base=400.0)

    if chart_inner.get("houses"):
        asc_pt = _polar(cx, cy, r_outer_rim2 + 54.0, _astro_angle_rad(asc_deg, asc_deg))
        _draw_sketch_pill(img, asc_pt[0], asc_pt[1], "ASC", font_axis, bg=BADGE_WAX, fg=BADGE_CREAM, outline=INK_SEPIA, pad_x=22, pad_y=12, border_w=4, seed=501.0)
        if chart_inner.get("mc"):
            mc_pt = _polar(cx, cy, r_outer_rim2 + 52.0, _astro_angle_rad(float(chart_inner["mc"]["longitude"]), asc_deg))
            _draw_sketch_pill(img, mc_pt[0], mc_pt[1], "MC", font_axis, bg=BADGE_WAX, fg=BADGE_CREAM, outline=INK_SEPIA, pad_x=22, pad_y=12, border_w=4, seed=502.0)

    _draw_bottom_cards_and_legend(
        img, chart_inner, chart_outer, width=W, cx=cx,
        font_card_kicker=font_card_kicker, font_card_val=font_card_val, font_legend=font_legend,
    )

    final = img.resize((1080, 1380), Image.Resampling.LANCZOS)
    store.IMAGE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(
        f"browne_v6|{main_title}|{subtitle}|{chart_inner.get('julian_day')}|{bool(chart_outer)}".encode()
    ).hexdigest()[:12]
    out_path = store.IMAGE_CACHE_DIR / f"astro-chart-{digest}.png"
    fd, tmp_name = tempfile.mkstemp(prefix=".astro-chart-", suffix=".png", dir=str(store.IMAGE_CACHE_DIR))
    os.close(fd)
    try:
        final.save(tmp_name, format="PNG", optimize=True)
        os.replace(tmp_name, out_path)
    except Exception:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise
    return str(out_path.resolve())
