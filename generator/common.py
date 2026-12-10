"""Shared helpers for every Ecojoiner flatpack object generator.

Extracted from the original monolithic generate_exports.py so new object
types (see generator/objects/) don't have to reimplement font handling, the
SVG/DXF/PDF drawing primitives, slugifying, or the manifest file-record
shape. Object-specific logic (dataclasses, validation, geometry, part lists,
per-object write_* functions) lives in generator/objects/<name>.py instead.
"""
from __future__ import annotations

import html
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

# ReportLab is used only for PDF generation. SVG and SCAD generation use only
# Python's standard library.
try:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import landscape, letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Paragraph
except Exception:  # pragma: no cover - useful in backend deployments
    colors = None
    landscape = None
    letter = None
    mm = None
    canvas = None
    Paragraph = None
    ParagraphStyle = None
    getSampleStyleSheet = None
    pdfmetrics = None
    TTFont = None

# ezdxf is used only for DXF generation. SVG and SCAD generation use only
# Python's standard library.
try:
    import ezdxf
except Exception:  # pragma: no cover - useful in backend deployments
    ezdxf = None


def _turtle_body_version() -> str:
    """The turtle_body release the vendored snapshot was synced from
    (generator/turtle_body/params.json, written by sync_from_turtle_body.py).
    Every export -- PDF, SVG, DXF, SCAD and the JSON manifest -- is stamped
    with it, so a sheet's version always names the master SCAD it was drawn
    from. No separate generator-side design versions."""
    try:
        params = Path(__file__).resolve().parent / "turtle_body" / "params.json"
        return str(json.loads(params.read_text(encoding="utf-8"))["version"])
    except Exception:  # pragma: no cover - a missing snapshot must not break generation
        return "unknown"


DESIGN_VERSION = _turtle_body_version()
LICENSE_ID = "CERN-OHL-S-2.0"
DEFAULT_PORT_ALLOWANCE_MM = 20.0
DEFAULT_TAPER_HEIGHT_MM = 62.0     # turtle_body p_top_dome_h()

# ---------------------------------------------------------------------------
# Ecojoiner bottle clamp + collar lock (turtle_body v7.0.0, lib/params.scad).
# Every Little/Master John port end -- and every board bolted through it (rear
# shafts, ballast core slats, head slats) -- carries two CENTRED M5 bite holes:
#   clamp: SCREW_SIDE_OFFSET from the John's outer end; M5 cap screw + acorn
#          nut bearing on the bottle (flush, no acorn, through a fin/ballast slat);
#   lock:  on the bottle's NECK, between the top dome and the support ring.
#          Its bare shank stands in front of the ring, so the bottle cannot be
#          pulled back out.
# The ring rests on the crossing Little John's outer face, exactly one port
# length in from the John end, so the lock position follows the PORT LENGTH
# (taper height + allowance) -- not the port height or the fit offset.
# turtle_body v7.12.0: the lock is set from the Little John's top slot --
# lock centre -> near slot edge = t + 2 (collar, rounded up) + 2.6 (half the
# M5 bite hole), and that total rounded UP to a whole mm (16.6 -> 17) as a
# rule. Every step is rounded UP on purpose: the screw may sit
# slightly higher than the neck (toward the cap); the bottle's natural slope
# guides it into position as it is turned in. It must never land on the ring.
# ---------------------------------------------------------------------------
SCREW_SIDE_OFFSET_MM = 17.0     # p_screw_side_offset()
BOTTLE_COLLAR_H_MM = 1.0        # p_bottle_collar_h()  (support-ring thickness)
BOTTLE_NECK_H_MM = 5.0          # p_bottle_neck_h()    (dome -> ring gap)
NECK_UNDER_CAP_MM = 3.0         # p_bottle_neck_d() = cap diameter - 3
LOCK_TIP_GAP_MM = 0.5           # p_eco_lock_tip_gap(): lock tip stops short of the neck
LOCK_COLLAR_ALLOW_MM = 2.0      # p_eco_lock_collar_allow(): p_bottle_collar_h() (1) rounded up
M5_BITE_HOLE_D_MM = 5.2         # p_m5_hole_d()
M5_ACORN_H_MM = 10.0            # p_m5_acorn_h()
M5_ACORN_THREAD_MM = 7.0        # p_m5_acorn_thread_depth()
# Stock ISO 4762 M5 lengths used to round a required shank length up.
M5_STOCK_LENGTHS_MM = (16, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 90, 100)


def port_length_mm(taper_height: Optional[float] = None,
                   port_allowance: float = DEFAULT_PORT_ALLOWANCE_MM) -> float:
    """turtle_body p_port_length() = p_top_dome_h() + p_port_allowance() (82)."""
    th = DEFAULT_TAPER_HEIGHT_MM if taper_height is None else taper_height
    return th + port_allowance


def collar_lock_slot_clear(wood_t: float) -> float:
    """p_eco_lock_slot_clear(): lock centre -> near edge of the Little John's
    top slot = ceil(one board + collar (rounded up to 2) + half the M5 hole
    (2.6)). 16.6 -> 17 at t = 12. Rounded up to a whole mm as a rule -- see
    the block comment above."""
    return float(math.ceil(round(wood_t + LOCK_COLLAR_ALLOW_MM + M5_BITE_HOLE_D_MM / 2, 6)))


def collar_lock_x(port_length: float, wood_t: float) -> float:
    """p_eco_lock_x() = port length + t - p_eco_lock_slot_clear(): lock axis
    from a John's outer end (77 at defaults)."""
    return port_length + wood_t - collar_lock_slot_clear(wood_t)


def collar_lock_from_clamp(port_length: float, wood_t: float) -> float:
    """p_eco_lock_from_clamp(): lock hole this far nearer the core than the
    clamp hole, on every board bolted through a John (60 at defaults)."""
    return collar_lock_x(port_length, wood_t) - SCREW_SIDE_OFFSET_MM


def m5_stock_length(min_len: float) -> float:
    """Shortest stock M5 length >= min_len (min_len itself if past the table)."""
    for length in M5_STOCK_LENGTHS_MM:
        if length >= min_len - 1e-9:
            return float(length)
    return float(math.ceil(min_len))


def clamp_bolt_length(wood_t: float, port_gap: float) -> float:
    """Clamp screw: the acorn (run fully on) touches the bottle across the
    port gap, and through a fin/ballast slat the bare tip must reach the slat
    face (2t). turtle_body p_m5_bolt_len() = 25 at the defaults."""
    acorn_tip = port_gap - M5_ACORN_H_MM + M5_ACORN_THREAD_MM
    return m5_stock_length(max(wood_t + acorn_tip, 2 * wood_t))


def collar_lock_bolt_length(wood_t: float, port_gap: float,
                            bottle_d: float, cap_d: float) -> float:
    """Collar lock: through the John and across the gap to the neck, tip
    stopped LOCK_TIP_GAP_MM short. turtle_body p_eco_lock_bolt_len() = 55
    at the defaults (lib keeps that as a constant + assert; this is the rule)."""
    neck_d = cap_d - NECK_UNDER_CAP_MM
    reach = port_gap + (bottle_d - neck_d) / 2
    return m5_stock_length(wood_t + reach - LOCK_TIP_GAP_MM)


@dataclass(frozen=True)
class GeneratedFile:
    format: str
    label: str
    path: str
    url: str


def _to_float(value, default: Optional[float] = None) -> Optional[float]:
    """Convert form values to float while tolerating empty strings."""
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ValueError(f"Expected a number, got {value!r}")


def _slugify(text: str, fallback: str = "generic") -> str:
    """Create a safe filename slug from user-provided brand text."""
    text = (text or "").strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = text.strip("-")
    return text or fallback


def _ceil_mm(value: float) -> str:
    """Format a millimetre dimension for the PDF, rounded to the nearest 0.5 mm.

    The PDF is a scaled carpenter reference (the SVG/DXF carry the exact 1:1
    geometry), so every printed measurement is rounded up or down to a .0 or
    .5 a builder can mark with a ruler (56.2 -> "56", 56.3 -> "56.5",
    56.75 -> "57"). Halves round up rather than to even. `round(value, 6)`
    first absorbs float noise (e.g. 12.000000001). Whole-number values drop
    the trailing ".0" (56.0 -> "56").
    """
    halves = math.floor(round(value, 6) * 2 + 0.5) / 2
    text = f"{halves:.1f}"
    return text[:-2] if text.endswith(".0") else text


def board_width_errors(max_width: Optional[float], parts) -> List[str]:
    """Check every sawn part fits within the builder's max board width.

    `parts` is an iterable of (label, a, b): the part's two flat 2D outline
    extents. A part can lie either way along the board, so only its NARROWER
    extent has to fit. `max_width` None / <= 0 means "not given" -> no check.
    """
    if max_width is None or max_width <= 0:
        return []
    errors = []
    for label, a, b in parts:
        need = min(a, b)
        if need > max_width + 1e-6:
            errors.append(
                f"The {label} needs a board at least {_ceil_mm(need)}mm wide, "
                f"but the max board width is {_ceil_mm(max_width)}mm."
            )
    return errors


# ---------------------------------------------------------------------------
# SVG primitives
# ---------------------------------------------------------------------------

def _svg_header(width_mm: float, height_mm: float, desc: str = "") -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{width_mm:.3f}mm" height="{height_mm:.3f}mm" '
        f'viewBox="0 0 {width_mm:.3f} {height_mm:.3f}">\n'
        f'  <desc>{html.escape(desc or f"Flatpack Ecojoiner v{DESIGN_VERSION}, 1:1 millimetre geometry")}</desc>\n'
        f'  <style>\n'
        f'    .cut {{ fill: none; stroke: #000000; stroke-width: 0.10; }}\n'
        f'    .mark {{ fill: none; stroke: #555555; stroke-width: 0.10; stroke-dasharray: 1 1; }}\n'
        f'    .label {{ font-family: sans-serif; font-size: 5px; fill: #333333; }}\n'
        f'  </style>\n'
    )


def _rect(x: float, y: float, w: float, h: float, klass: str = "cut") -> str:
    return f'  <rect class="{klass}" x="{x:.3f}" y="{y:.3f}" width="{w:.3f}" height="{h:.3f}"/>\n'


def _circle(cx: float, cy: float, d: float, klass: str = "cut") -> str:
    r = d / 2
    return f'  <circle class="{klass}" cx="{cx:.3f}" cy="{cy:.3f}" r="{r:.3f}"/>\n'


def _polygon(points: Sequence[Tuple[float, float]], klass: str = "cut") -> str:
    coords = " ".join(f"{x:.3f},{y:.3f}" for x, y in points)
    return f'  <polygon class="{klass}" points="{coords}"/>\n'


def _label(x: float, y: float, text: str) -> str:
    return f'  <text class="label" x="{x:.3f}" y="{y:.3f}">{html.escape(text)}</text>\n'


# ---------------------------------------------------------------------------
# DXF primitives
# ---------------------------------------------------------------------------

DXF_CUT_LAYER = "CUT"
DXF_MARK_LAYER = "MARK"
DXF_LABEL_LAYER = "LABEL"


def _dxf_setup(doc) -> None:
    """Create the CUT/MARK/LABEL layers (and DASHED linetype) write_dxf() uses,
    and stamp the turtle_body version + licence as DXF custom properties.

    Mirrors the SVG output's `.cut` (solid, real cut geometry) and `.mark`
    (dashed, non-cutting reference such as a nut recess) CSS classes.
    """
    if "DASHED" not in doc.linetypes:
        doc.linetypes.add("DASHED", pattern=[3.0, 2.0, -1.0])
    if DXF_CUT_LAYER not in doc.layers:
        doc.layers.add(DXF_CUT_LAYER, color=7)
    if DXF_MARK_LAYER not in doc.layers:
        doc.layers.add(DXF_MARK_LAYER, color=8, linetype="DASHED")
    if DXF_LABEL_LAYER not in doc.layers:
        doc.layers.add(DXF_LABEL_LAYER, color=3)
    # Same version stamp as the PDF/SVG/SCAD: the turtle_body release drawn.
    if not doc.header.custom_vars.has_tag("TURTLE_BODY_VERSION"):
        doc.header.custom_vars.append("TURTLE_BODY_VERSION", DESIGN_VERSION)
        doc.header.custom_vars.append("LICENSE", LICENSE_ID)


def _dxf_rect(msp, x: float, y: float, w: float, h: float, layer: str = DXF_CUT_LAYER) -> None:
    pline = msp.add_lwpolyline(
        [(x, y), (x + w, y), (x + w, y + h), (x, y + h)],
        dxfattribs={"layer": layer},
    )
    pline.closed = True


def _dxf_polygon(msp, points: Sequence[Tuple[float, float]], layer: str = DXF_CUT_LAYER) -> None:
    pline = msp.add_lwpolyline(list(points), dxfattribs={"layer": layer})
    pline.closed = True


def _dxf_circle(msp, cx: float, cy: float, diameter: float, layer: str = DXF_CUT_LAYER) -> None:
    msp.add_circle(center=(cx, cy), radius=diameter / 2, dxfattribs={"layer": layer})


def _dxf_label(msp, x: float, y: float, text: str) -> None:
    msp.add_text(text, dxfattribs={"layer": DXF_LABEL_LAYER, "height": 2.5, "insert": (x, y)})


# ---------------------------------------------------------------------------
# PDF primitives
# ---------------------------------------------------------------------------

def _register_fonts(font_dir: Optional[Path] = None) -> Tuple[str, str, str]:
    """Register preferred fonts, falling back to DejaVu/Helvetica.

    Place fonts here if you want exact site typography:
      generator/fonts/Arvo-Regular.ttf
      generator/fonts/Mulish-Light.ttf
      generator/fonts/Mulish-Regular.ttf

    The fallback DejaVuSans is useful because it supports the diameter symbol.
    """
    if pdfmetrics is None:
        raise RuntimeError("ReportLab is not installed. Install with: pip install reportlab")

    search_dirs = []
    if font_dir:
        search_dirs.append(font_dir)
    search_dirs.extend([
        Path.cwd() / "generator" / "fonts",
        Path.cwd() / "fonts",
        Path("/usr/share/fonts/truetype/dejavu"),
    ])

    def try_font(font_name: str, filenames: Sequence[str]) -> Optional[str]:
        for directory in search_dirs:
            for filename in filenames:
                p = directory / filename
                if p.exists():
                    pdfmetrics.registerFont(TTFont(font_name, str(p)))
                    return font_name
        return None

    title_font = try_font("ArvoRegular", ["Arvo-Regular.ttf", "Arvo.ttf"])
    body_font = try_font("MulishLight", ["Mulish-Light.ttf", "Mulish-Regular.ttf"])
    mono_font = try_font("DejaVuSans", ["DejaVuSans.ttf"])

    # If preferred fonts are missing, use DejaVuSans so symbols like diameter render.
    fallback = mono_font or "Helvetica"
    return title_font or fallback, body_font or fallback, fallback


def _draw_dimension_line(c, x1, y1, x2, y2, text, font="Helvetica", size=7, offset=0, label_side="right", ext1=None, ext2=None, rotate_label=False):
    """Draw a simple dimension line with arrowheads and a label.

    The label's clearance from the line is computed from the label's own
    rendered width (for vertical lines) so it never visually crosses the
    line it's describing, regardless of how long the text is. `label_side`
    ("right" or "left") picks which side of a vertical line the label sits
    on, since the shape being dimensioned can be on either side of the line.

    `ext1`/`ext2`, when given as (x, y) points, are the actual feature edges
    the dimension line is measuring (the dimension line itself is often
    offset away from the geometry for legibility). A light witness/extension
    line is drawn from each feature edge out to the dimension line's
    endpoint so it is unambiguous what the arrow is pointing to.

    `rotate_label`, for vertical lines only, draws the label rotated 90
    degrees and centered directly on the line instead of offset to one
    side. Use this when the line runs through a narrow feature (like a
    slot) with no clear space beside it for a horizontal label.
    """
    if ext1 is not None or ext2 is not None:
        c.setStrokeColor(colors.HexColor("#cccccc"))
        c.setLineWidth(0.3)
        if ext1 is not None:
            c.line(ext1[0], ext1[1], x1, y1)
        if ext2 is not None:
            c.line(ext2[0], ext2[1], x2, y2)

    c.setStrokeColor(colors.HexColor("#777777"))
    c.setFillColor(colors.HexColor("#333333"))
    c.setLineWidth(0.5)
    c.line(x1, y1, x2, y2)

    # crude arrowheads; good enough for carpenter reference PDF. Scaled down
    # on very short lines (e.g. a small true-scale dimension like the
    # presser's nut-recess depth) so the two arrowheads don't cross over
    # each other and collide with the label text.
    line_len = math.hypot(x2 - x1, y2 - y1)
    ah = min(5, line_len / 3)
    c.setFont(font, size)
    text_w = c.stringWidth(text, font, size)
    if abs(x2 - x1) >= abs(y2 - y1):
        c.line(x1, y1, x1 + ah, y1 + ah / 2)
        c.line(x1, y1, x1 + ah, y1 - ah / 2)
        c.line(x2, y2, x2 - ah, y2 + ah / 2)
        c.line(x2, y2, x2 - ah, y2 - ah / 2)
        tx, ty = (x1 + x2) / 2, y1 + 5 + offset
    elif rotate_label:
        c.line(x1, y1, x1 + ah / 2, y1 + ah)
        c.line(x1, y1, x1 - ah / 2, y1 + ah)
        c.line(x2, y2, x2 + ah / 2, y2 - ah)
        c.line(x2, y2, x2 - ah / 2, y2 - ah)
        # Offset off the line itself rather than centering on it - drawn
        # dead-center, the line ran straight through the middle of the text.
        gap = size * 0.75 + 5 + offset
        c.saveState()
        c.translate((x1 + x2) / 2, (y1 + y2) / 2)
        c.rotate(90)
        c.drawCentredString(0, gap, text)
        c.restoreState()
        return
    else:
        c.line(x1, y1, x1 + ah / 2, y1 + ah)
        c.line(x1, y1, x1 - ah / 2, y1 + ah)
        c.line(x2, y2, x2 + ah / 2, y2 - ah)
        c.line(x2, y2, x2 - ah / 2, y2 - ah)
        gap = text_w / 2 + 6 + offset
        tx = x1 - gap if label_side == "left" else x1 + gap
        ty = (y1 + y2) / 2 - size * 0.32

    c.drawCentredString(tx, ty, text)


def _draw_top_edge_with_gaps(c, x0, y_top, x1, gaps):
    """Draw a horizontal top edge as a set of segments, skipping over `gaps`.

    Each gap is an (start_x, end_x) pair in point coordinates where the slot
    notch is cut into the top edge, so that stretch of the edge is open
    material rather than a closed line.
    """
    segments_start = x0
    for gap_start, gap_end in sorted(gaps):
        if gap_start > segments_start:
            c.line(segments_start, y_top, gap_start, y_top)
        segments_start = max(segments_start, gap_end)
    if segments_start < x1:
        c.line(segments_start, y_top, x1, y_top)


def _rounded_rect_text(c, x, y, w, h, title, lines, title_font, body_font, title_size=8,
                       body_size=6.5, leading=9):
    c.setStrokeColor(colors.HexColor("#aaaaaa"))
    c.setFillColor(colors.HexColor("#f8f8f8"))
    c.roundRect(x, y, w, h, 5, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#222222"))
    c.setFont(title_font, title_size)
    title_y = y + h - 5 - title_size
    c.drawString(x + 8, title_y, title)
    c.setFont(body_font, body_size)
    yy = title_y - 11
    for line in lines:
        c.drawString(x + 8, yy, line)
        yy -= leading


# ---------------------------------------------------------------------------
# PDF "open slot" geometry helpers
#
# A slot cut into a carpenter-reference part is open where it breaks through
# the part's own edge - drawing a full closed rectangle there would show a
# wall where there's actually no material. These helpers build outlines and
# notches with the entrance edge omitted, shared by every object module's
# write_pdf() (see generator/objects/back_fin.py for the original use case).
# ---------------------------------------------------------------------------

def _rot_point(x: float, y: float, h_mm: float) -> Tuple[float, float]:
    """Rotate a point 90 degrees CW within a h_mm-tall bounding box."""
    return h_mm - y, x


def _rect_open(nx: float, ny: float, nw: float, nh: float, open_side: str):
    """A slot cut into a board isn't a closed pocket - one side of it is
    open to the board's own edge, with no material (and so no line) there.

    Returns (wall_path, gap_endpoints): wall_path is the 3-sided polyline
    of the slot's actual walls (skipping open_side), and gap_endpoints are
    the two corners of the open side, used to punch a matching gap in the
    board's outline at the point the slot breaks through it.
    """
    bl, br, tr, tl = (nx, ny), (nx + nw, ny), (nx + nw, ny + nh), (nx, ny + nh)
    cycle = [bl, br, tr, tl]
    edge_index = {"bottom": 0, "right": 1, "top": 2, "left": 3}[open_side]
    gap = (cycle[edge_index], cycle[(edge_index + 1) % 4])
    start = (edge_index + 1) % 4
    wall = [cycle[(start + i) % 4] for i in range(4)]
    return wall, gap


def _draw_edge_with_gaps(c, p1, p2, gaps):
    """Draw a straight line from p1 to p2, skipping over `gaps` - each a
    (point, point) pair lying on the segment - so a slot that breaks through
    this edge reads as open board material, not a closed line across it."""
    x1, y1 = p1
    x2, y2 = p2
    dx, dy = x2 - x1, y2 - y1
    length_sq = dx * dx + dy * dy
    if length_sq == 0:
        return

    def t_of(p):
        return ((p[0] - x1) * dx + (p[1] - y1) * dy) / length_sq

    intervals = sorted((min(t_of(a), t_of(b)), max(t_of(a), t_of(b))) for a, b in gaps)
    cursor = 0.0
    for t0, t1 in intervals:
        if t0 > cursor:
            c.line(x1 + dx * cursor, y1 + dy * cursor, x1 + dx * t0, y1 + dy * t0)
        cursor = max(cursor, t1)
    if cursor < 1.0:
        c.line(x1 + dx * cursor, y1 + dy * cursor, x1 + dx * 1.0, y1 + dy * 1.0)


def _draw_edges(c, edges, ox, oy, scale, *, stroke_color, line_width):
    c.setStrokeColor(stroke_color)
    c.setLineWidth(line_width)
    for p1, p2, gaps in edges:
        a = (ox + p1[0] * scale, oy + p1[1] * scale)
        b = (ox + p2[0] * scale, oy + p2[1] * scale)
        gap_pts = [
            ((ox + g1[0] * scale, oy + g1[1] * scale), (ox + g2[0] * scale, oy + g2[1] * scale))
            for g1, g2 in gaps
        ]
        _draw_edge_with_gaps(c, a, b, gap_pts)


def _draw_open_path(c, points, ox, oy, scale, *, stroke_color, line_width):
    c.setStrokeColor(stroke_color)
    c.setLineWidth(line_width)
    path_obj = c.beginPath()
    path_obj.moveTo(ox + points[0][0] * scale, oy + points[0][1] * scale)
    for px, py in points[1:]:
        path_obj.lineTo(ox + px * scale, oy + py * scale)
    c.drawPath(path_obj, stroke=1, fill=0)


def _rect_edges_with_gaps(x: float, y: float, w: float, h: float, gaps_by_side: Optional[dict] = None):
    """The 4 edges of an axis-aligned rectangle, as (p1, p2, gaps) triples
    for _draw_edges(), with a gap punched into whichever side each notch in
    `gaps_by_side` (side -> list of (nx,ny,nw,nh) notch rects) opens onto."""
    gaps_by_side = gaps_by_side or {}
    bl, br, tr, tl = (x, y), (x + w, y), (x + w, y + h), (x, y + h)
    sides = [("bottom", bl, br), ("right", br, tr), ("top", tr, tl), ("left", tl, bl)]
    return [
        (p1, p2, [_rect_open(nx, ny, nw, nh, side)[1] for nx, ny, nw, nh in gaps_by_side.get(side, [])])
        for side, p1, p2 in sides
    ]
