"""Bottom Ballast object (core slat + ballast-bottom board + lock feet +
bottom ballast fin).

Geometry and validation are ported from the standalone reference script
generator/bottom_ballast_fin_generator.py, which remains the source of truth
for the .scad output (write_scad() below calls its build_scad() directly).
This module adds the JSON-manifest/job-folder contract the rest of the
pipeline expects (see generator/objects/ecojoiner_6fc.py for the pattern) plus new
SVG/DXF/PDF carpenter-file writers for the assembly's four flat part shapes,
since the reference script only ever produced a 3D .scad file.

Note: the reference script's `port_length` (how far down from the top of the
core slat the neck/shoulder begins) is not a raw board/bottle measurement -
it's derived the same way the 6FC ecojoiner derives its own port_length (see
ecojoiner_6fc.EcojoinerInputs), from `taper_height + port_allowance` or a direct
override.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from common import (
    DESIGN_VERSION,
    LICENSE_ID,
    DEFAULT_PORT_ALLOWANCE_MM,
    GeneratedFile,
    _to_float,
    _slugify,
    _ceil_mm,
    board_width_errors,
    _svg_header,
    _rect,
    _circle,
    _polygon,
    _label,
    DXF_CUT_LAYER,
    _dxf_setup,
    _dxf_rect,
    _dxf_circle,
    _dxf_polygon,
    _dxf_label,
    _register_fonts,
    _draw_dimension_line,
    _rounded_rect_text,
    _rot_point,
    _rect_open,
    _draw_edges,
    _draw_open_path,
    colors,
    letter,
    canvas,
    ezdxf,
)
from pdf_i18n import pdf_lang, title_font_for, translator
_EN = lambda s, **k: s.format(**k) if k else s  # English, for non-PDF callers
from common import collar_lock_from_clamp
from objects.ecojoiner_6fc import _fit_connection_label  # same Panel 5 step names as the 6FC sheet
from bottom_ballast_fin_generator import (
    DEFAULTS as _BALLAST_DEFAULTS,
    build_scad as _ballast_build_scad,
    MOUNT_HOLE_SCREW_SIDE_OFFSET as _BALLAST_SCREW_SIDE_OFFSET,
    MOUNT_HOLE_DIAMETER as _BALLAST_MOUNT_HOLE_DIAMETER,
    BOARD_FRONT_CHAMFER as _BALLAST_BOARD_FRONT_CHAMFER,
)


PART_QUANTITIES = {
    "Ballast Bottom Board": 1,
    "Core Slat": 2,
    "Ballast Lock Foot": 2,
    "Bottom Ballast Fin": 1,
}


@dataclass(frozen=True)
class BallastInputs:
    """Raw values for the bottom ballast assembly, after parsing.

    The 6 foundation fields come straight from the bottle/board form fields
    (Panels 2-3 of /ecojoiners/generate, the same fields "fin" reuses).
    `taper_height` (Panel 2's top-tapper field) and `port_allowance` (an
    unexposed default, same tier as 6FC's own) derive `port_length` unless a
    direct override is supplied - see derive_dimensions().
    """

    wood_thickness: float = _BALLAST_DEFAULTS["wood_thickness"]
    bottle_height: float = _BALLAST_DEFAULTS["bottle_height"]
    bottle_diameter: float = _BALLAST_DEFAULTS["bottle_diameter"]
    cap_height: float = _BALLAST_DEFAULTS["cap_height"]
    cap_diameter: float = _BALLAST_DEFAULTS["cap_diameter"]
    fin_board_width: float = _BALLAST_DEFAULTS["fin_board_width"]

    taper_height: Optional[float] = 62.0  # turtle_body p_top_dome_h() (was 60, drift)
    port_length: Optional[float] = None
    port_allowance: float = DEFAULT_PORT_ALLOWANCE_MM
    # "Adjust connection" (generator form Panel 5), mm added to the bottle
    # diameter to give the Ecojoiner PORT height (negative = tighter). The
    # green slats bolt flush against the Little Johns cut to that height.
    port_fit_mm: float = 0.0

    bottle_brand: str = "generic"
    formats: Tuple[str, ...] = ("pdf", "scad", "svg")
    job_id: str = ""
    lang: str = "en"


@dataclass(frozen=True)
class BallastDerived:
    port_length: float

    # Green core slat
    slat_width: float
    slat_height: float
    lower_lobe_height: float
    upper_lobe_height: float
    slot_height: float
    slot_depth: float
    neck_width: float
    shoulder_step: float
    upper_neck_start_z: float
    upper_diagonal_start_z: float
    slot_z0: float
    slot_z1: float
    lower_full_width_return_z: float
    lower_neck_start_z: float
    mount_hole_diameter: float
    mount_hole_x: float
    mount_hole_y: float
    mount_hole_from_top: float
    # turtle_body v7.0.0: centred collar-lock hole, nearer the slat top.
    lock_hole_from_top: float
    lock_hole_y: float

    @property
    def mount_holes(self) -> Tuple[Tuple[float, float], Tuple[float, float]]:
        """Centred clamp + collar-lock hole centres on the core slat."""
        return ((self.mount_hole_x, self.mount_hole_y),
                (self.mount_hole_x, self.lock_hole_y))

    # Orange ballast-bottom board
    ballast_bottom_length: float
    ballast_bottom_width: float
    ballast_slot_width: float
    ballast_slot_depth: float
    center_ballast_slot_depth: float
    center_slot_center: float
    left_slot_center: float
    right_slot_center: float
    end_slot_edge_offset: float
    left_end_slot_x0: float
    right_end_slot_x0: float
    board_front_chamfer: float

    # Red ballast lock piece
    red_piece_width: float
    red_piece_height: float
    red_piece_thickness: float
    red_slot_depth: float
    red_slot_height: float
    red_chamfer: float

    # Yellow bottom ballast fin
    ballast_fin_length: float
    ballast_fin_height: float
    ballast_fin_thickness: float
    ballast_fin_lower_protrusion: float
    ballast_fin_slot_height: float
    ballast_fin_slot_depth: float
    ballast_fin_upper_cut_depth: float
    ballast_fin_upper_cut_z0: float
    ballast_fin_front_chamfer: float


def parse_inputs_from_dict(data: Dict[str, object]) -> BallastInputs:
    """Parse the JSON payload Node sends. Node already sends ready-to-use
    snake_case keys (see utils/ecojoinerGenerator.js::mapBallastFields), so
    unlike ecojoiner_6fc.parse_inputs_from_dict() no camelCase fallback is needed.
    """

    def get(name, default=None):
        return data[name] if name in data else default

    raw_formats = get("formats", ("pdf", "scad", "svg"))
    if isinstance(raw_formats, str):
        formats = tuple(x.strip().lower() for x in raw_formats.split(",") if x.strip())
    elif isinstance(raw_formats, (list, tuple)):
        formats = tuple(str(x).strip().lower() for x in raw_formats if str(x).strip())
    else:
        formats = ("pdf", "scad", "svg")

    kwargs = {}
    for key, default in _BALLAST_DEFAULTS.items():
        kwargs[key] = _to_float(get(key), default)

    return BallastInputs(
        **kwargs,
        taper_height=_to_float(get("taper_height"), 62.0),
        port_fit_mm=_to_float(get("port_fit_mm"), 0.0),
        port_length=_to_float(get("port_length"), None),
        port_allowance=_to_float(get("port_allowance"), DEFAULT_PORT_ALLOWANCE_MM),
        bottle_brand=str(get("bottle_brand", "generic") or "generic"),
        formats=formats,
        job_id=str(get("job_id", "") or ""),
        lang=str(get("lang", "en") or "en").lower(),
    )


def derive_dimensions(inputs: BallastInputs) -> BallastDerived:
    t = inputs.wood_thickness
    bd = inputs.bottle_diameter
    bh = inputs.bottle_height
    ch = inputs.cap_height
    fw = inputs.fin_board_width

    port_length = inputs.port_length
    if port_length is None:
        port_length = (inputs.taper_height or 0.0) + inputs.port_allowance

    # Slats follow the fit-adjusted PORT height (same as the 6FC Johns they
    # bolt against): width == John height, inner-face gap == port height.
    # Bottle-clearance cuts and overall proportions stay on the measured bd.
    ph = bd + inputs.port_fit_mm
    slat_width = ph - 2 * t
    slat_height = bh - ch + 6.0 * t
    lower_lobe_height = 2 * t
    upper_lobe_height = 2 * t
    slot_height = t
    slot_depth = slat_width / 2
    neck_width = ph - 3 * t
    shoulder_step = slat_width - neck_width
    # The shoulder cut begins at or below the outer John's port end
    # (port_length + t below the seated slat top) and at least one board
    # width below the old one-port-height start -- turtle_body v5.6.0
    # bl_upper_diag_from_top() = max(port_height, port_length) + t.
    upper_diagonal_start_z = slat_height - (max(ph, port_length) + t)
    upper_neck_start_z = upper_diagonal_start_z - shoulder_step
    slot_z0 = lower_lobe_height
    slot_z1 = slot_z0 + slot_height
    lower_full_width_return_z = slot_z1 + upper_lobe_height
    lower_neck_start_z = lower_full_width_return_z + shoulder_step

    # Centred M5 clamp + collar-lock holes bolting this slat to the
    # Ecojoiner Little John (turtle_body lib/ballast_fin.scad
    # bl_mount_hole_*() / bl_lock_hole_*(), v7.0.0).
    mount_hole_diameter = _BALLAST_MOUNT_HOLE_DIAMETER
    mount_hole_from_top = port_length + t - _BALLAST_SCREW_SIDE_OFFSET
    mount_hole_x = slat_width / 2
    mount_hole_y = slat_height - mount_hole_from_top
    lock_hole_from_top = mount_hole_from_top - collar_lock_from_clamp(port_length, t)
    lock_hole_y = slat_height - lock_hole_from_top

    # +2t (turtle_body v5.5.0, p_ballast_board_len()): keeps every slot where
    # it was relative to centre while the ends past the foot slots grow 2t -> 3t.
    ballast_bottom_length = 3.5 * bd + 2 * t
    ballast_bottom_width = fw
    ballast_slot_width = t
    ballast_slot_depth = fw / 3
    center_ballast_slot_depth = bd / 2
    center_slot_center = ballast_bottom_length / 2
    # Slat slots: centres one port height + one stock apart, so the slats'
    # inner faces are one port height apart (turtle_body bl_slat_spacing()).
    # Was +-bd/2 (84 mm apart), leaving 72 mm between the slats.
    left_slot_center = center_slot_center - (ph + t) / 2
    right_slot_center = center_slot_center + (ph + t) / 2
    end_slot_edge_offset = 3 * t   # bl_end_slot_offset() -- 3t since v5.5.0 (was 2t)
    left_end_slot_x0 = end_slot_edge_offset
    right_end_slot_x0 = ballast_bottom_length - end_slot_edge_offset - ballast_slot_width
    # 45-degree chamfers on both corners of the foot-slot (front) edge, legs
    # this long (bl_board_front_chamfer(), v5.5.0).
    board_front_chamfer = _BALLAST_BOARD_FRONT_CHAMFER

    red_piece_width = 5 * t
    red_piece_height = 5 * t
    red_piece_thickness = t
    red_slot_depth = red_piece_width / 2
    red_slot_height = t
    red_chamfer = 1.5 * t

    ballast_fin_length = 3 * bd
    ballast_fin_height = fw
    ballast_fin_thickness = t
    ballast_fin_lower_protrusion = 2 * t
    ballast_fin_slot_height = t
    ballast_fin_slot_depth = bd / 2
    # +1 stock thickness beyond the bare bottle diameter so the bottle
    # actually clears the cut (see turtle_body CLAUDE.md s12).
    ballast_fin_upper_cut_depth = bd + t
    ballast_fin_upper_cut_z0 = ballast_fin_lower_protrusion + ballast_fin_slot_height + 1.5 * t
    # One full board thickness of solid material between the chamfer and the
    # slot above it (was 1.5*t, leaving only 0.5*t there -- turtle_body
    # lib/ballast_fin.scad bl_fin_front_chamfer(), the source of this rule).
    ballast_fin_front_chamfer = ballast_fin_lower_protrusion - t

    return BallastDerived(
        port_length=port_length,
        slat_width=slat_width,
        slat_height=slat_height,
        lower_lobe_height=lower_lobe_height,
        upper_lobe_height=upper_lobe_height,
        slot_height=slot_height,
        slot_depth=slot_depth,
        neck_width=neck_width,
        shoulder_step=shoulder_step,
        upper_neck_start_z=upper_neck_start_z,
        upper_diagonal_start_z=upper_diagonal_start_z,
        slot_z0=slot_z0,
        slot_z1=slot_z1,
        lower_full_width_return_z=lower_full_width_return_z,
        lower_neck_start_z=lower_neck_start_z,
        mount_hole_diameter=mount_hole_diameter,
        mount_hole_x=mount_hole_x,
        mount_hole_y=mount_hole_y,
        mount_hole_from_top=mount_hole_from_top,
        lock_hole_from_top=lock_hole_from_top,
        lock_hole_y=lock_hole_y,
        ballast_bottom_length=ballast_bottom_length,
        ballast_bottom_width=ballast_bottom_width,
        ballast_slot_width=ballast_slot_width,
        ballast_slot_depth=ballast_slot_depth,
        center_ballast_slot_depth=center_ballast_slot_depth,
        center_slot_center=center_slot_center,
        left_slot_center=left_slot_center,
        right_slot_center=right_slot_center,
        end_slot_edge_offset=end_slot_edge_offset,
        left_end_slot_x0=left_end_slot_x0,
        right_end_slot_x0=right_end_slot_x0,
        board_front_chamfer=board_front_chamfer,
        red_piece_width=red_piece_width,
        red_piece_height=red_piece_height,
        red_piece_thickness=red_piece_thickness,
        red_slot_depth=red_slot_depth,
        red_slot_height=red_slot_height,
        red_chamfer=red_chamfer,
        ballast_fin_length=ballast_fin_length,
        ballast_fin_height=ballast_fin_height,
        ballast_fin_thickness=ballast_fin_thickness,
        ballast_fin_lower_protrusion=ballast_fin_lower_protrusion,
        ballast_fin_slot_height=ballast_fin_slot_height,
        ballast_fin_slot_depth=ballast_fin_slot_depth,
        ballast_fin_upper_cut_depth=ballast_fin_upper_cut_depth,
        ballast_fin_upper_cut_z0=ballast_fin_upper_cut_z0,
        ballast_fin_front_chamfer=ballast_fin_front_chamfer,
    )


def validate_inputs(inputs: BallastInputs) -> List[str]:
    """Real-world/geometric sanity checks. Ported from the reference
    script's validate() (bottom_ballast_fin_generator.py), collecting every
    failing check rather than raising on the first, matching ecojoiner_6fc's/
    back_fin's validate_inputs() contract."""

    errors: List[str] = []

    positive_fields = [
        (inputs.wood_thickness, "Wood thickness"),
        (inputs.bottle_diameter, "Bottle diameter"),
        (inputs.bottle_height, "Bottle height"),
        (inputs.cap_diameter, "Cap diameter"),
        (inputs.cap_height, "Cap height"),
        (inputs.fin_board_width, "Board width"),
    ]
    for value, label in positive_fields:
        if value is None or value <= 0:
            errors.append(f"{label} must be greater than 0.")

    if inputs.port_length is None and inputs.taper_height is None:
        errors.append("Provide either a port length or a top tapper height.")
    if inputs.port_allowance < 0:
        errors.append("Port allowance must be zero or greater.")
    if not -10 <= inputs.port_fit_mm <= 10:
        errors.append("Connection fit offset must be between -10 and 10 mm.")

    if errors:
        # Downstream geometry (derive_dimensions) assumes every field above
        # is a usable positive number, so stop here rather than risk a
        # ZeroDivisionError or nonsense derived value.
        return errors

    t = inputs.wood_thickness
    d = derive_dimensions(inputs)

    checks = [
        (
            inputs.bottle_diameter + inputs.port_fit_mm > 3 * t,
            "Bottle diameter must be greater than 3x the wood thickness, so the core slat's neck width stays positive.",
        ),
        (
            d.port_length > t,
            "The top tapper height (plus allowance) must be greater than the wood thickness, so the core slat's shoulder has somewhere to sit.",
        ),
        (
            inputs.fin_board_width > 4.5 * t,
            "Board width is too small for the bottom ballast fin's lower slot and upper relief cut.",
        ),
        (
            d.ballast_bottom_length > inputs.bottle_diameter + t,
            "Bottle diameter is too large for the ballast-bottom board's end slots to clear the board ends.",
        ),
        (
            d.board_front_chamfer < min(d.end_slot_edge_offset, d.ballast_slot_depth),
            "The ballast-bottom board's front corner chamfers would cut into a red lock-foot slot.",
        ),
        (
            d.mount_hole_diameter / 2 < d.mount_hole_from_top < d.slat_height - d.mount_hole_diameter / 2,
            "The port length leaves the M5 mount holes outside the core slat - try a different top tapper height or port length.",
        ),
        (
            d.mount_hole_diameter < d.slat_width
            and d.lock_hole_from_top > d.mount_hole_diameter / 2,
            "The bottle diameter leaves no room for the core slat's two M5 mount holes.",
        ),
    ]
    for ok, message in checks:
        if not ok:
            errors.append(message)
    errors += board_width_errors(inputs.fin_board_width, [
        ("ballast core slat", d.slat_width, d.slat_height),
        ("ballast bottom board", d.ballast_bottom_length, d.ballast_bottom_width),
        ("red lock foot", d.red_piece_width, d.red_piece_height),
        ("bottom ballast fin", d.ballast_fin_length, d.ballast_fin_height),
    ])
    return errors


def make_job_slug(inputs: BallastInputs, derived: BallastDerived) -> str:
    brand = _slugify(inputs.bottle_brand)
    job_id = _slugify(inputs.job_id or uuid.uuid4().hex[:8], fallback=uuid.uuid4().hex[:8])
    return f"ballast_{brand}_{round(derived.ballast_bottom_length):g}x{round(derived.ballast_bottom_width):g}_{job_id}"


# ---------------------------------------------------------------------------
# SCAD - delegates straight to the validated reference generator
# ---------------------------------------------------------------------------

def write_scad(path: Path, inputs: BallastInputs, d: BallastDerived) -> None:
    overrides = {key: getattr(inputs, key) for key in _BALLAST_DEFAULTS}
    path.write_text(_ballast_build_scad(overrides, d.port_length, inputs.port_fit_mm), encoding="utf-8")


# ---------------------------------------------------------------------------
# Shared profile geometry (used by SVG, DXF and PDF writers alike)
# ---------------------------------------------------------------------------

def _slat_outline(d: BallastDerived):
    """Green core slat outline - the lower slot is already part of this one
    polygon's path (it walks in and back out), not a separate cut."""
    return [
        (0, 0),
        (d.slat_width, 0),
        (d.slat_width, d.slat_height),
        (0, d.slat_height),
        (0, d.upper_diagonal_start_z),
        (d.shoulder_step, d.upper_neck_start_z),
        (d.shoulder_step, d.lower_neck_start_z),
        (0, d.lower_full_width_return_z),
        (0, d.slot_z1),
        (d.slot_depth, d.slot_z1),
        (d.slot_depth, d.slot_z0),
        (0, d.slot_z0),
    ]


def _board_outline(d: BallastDerived):
    """Orange board outline with the two 45-degree front-corner chamfers
    (front = the top edge here, where the red lock-foot slots open)."""
    L, W, ch = d.ballast_bottom_length, d.ballast_bottom_width, d.board_front_chamfer
    return [(0, 0), (L, 0), (L, W - ch), (L - ch, W), (ch, W), (0, W - ch)]


def _board_edges(d: BallastDerived):
    """_board_outline() as _draw_edges() triples, with the three bottom
    notches gapped into the bottom edge and the two foot slots into the top."""
    notches = _board_notches(d)
    gaps = {0: [_rect_open(*n, "bottom")[1] for n in notches[:3]],
            3: [_rect_open(*n, "top")[1] for n in notches[3:]]}
    pts = _board_outline(d)
    return [(pts[i], pts[(i + 1) % len(pts)], gaps.get(i, [])) for i in range(len(pts))]


def _board_notches(d: BallastDerived):
    return [
        (d.left_slot_center - d.ballast_slot_width / 2, 0, d.ballast_slot_width, d.ballast_slot_depth),
        (d.center_slot_center - d.ballast_slot_width / 2, 0, d.ballast_slot_width, d.center_ballast_slot_depth),
        (d.right_slot_center - d.ballast_slot_width / 2, 0, d.ballast_slot_width, d.ballast_slot_depth),
        (d.left_end_slot_x0, d.ballast_bottom_width - d.ballast_slot_depth, d.ballast_slot_width, d.ballast_slot_depth),
        (d.right_end_slot_x0, d.ballast_bottom_width - d.ballast_slot_depth, d.ballast_slot_width, d.ballast_slot_depth),
    ]


def _lock_outline(d: BallastDerived):
    """Red ballast lock piece outline - both 45-degree chamfers and the
    slot notch are already part of this one polygon's path."""
    slot_y0 = (d.red_piece_height - d.red_slot_height) / 2
    slot_y1 = slot_y0 + d.red_slot_height
    return [
        (0, 0),
        (d.red_piece_width - d.red_chamfer, 0),
        (d.red_piece_width, d.red_chamfer),
        (d.red_piece_width, d.red_piece_height - d.red_chamfer),
        (d.red_piece_width - d.red_chamfer, d.red_piece_height),
        (0, d.red_piece_height),
        (0, slot_y1),
        (d.red_slot_depth, slot_y1),
        (d.red_slot_depth, slot_y0),
        (0, slot_y0),
    ]


def _yellow_fin_outline(d: BallastDerived):
    return [
        (d.ballast_fin_front_chamfer, 0),
        (d.ballast_fin_length, 0),
        (d.ballast_fin_length, d.ballast_fin_height),
        (0, d.ballast_fin_height),
        (0, d.ballast_fin_front_chamfer),
    ]


def _yellow_fin_notches(d: BallastDerived):
    lower_slot = (0.0, d.ballast_fin_lower_protrusion, d.ballast_fin_slot_depth, d.ballast_fin_slot_height)
    upper_relief = (
        0.0, d.ballast_fin_upper_cut_z0,
        d.ballast_fin_upper_cut_depth, d.ballast_fin_height - d.ballast_fin_upper_cut_z0,
    )
    return lower_slot, upper_relief


# ---------------------------------------------------------------------------
# SVG
# ---------------------------------------------------------------------------

def write_svg(path: Path, inputs: BallastInputs, d: BallastDerived, *, full_set: bool = True) -> None:
    """Write a 1:1 SVG cutting file for the assembly's 4 part shapes.

    full_set=True draws all physical quantities (Core Slat x2, Ballast-Bottom
    Board x1, Ballast Lock Foot x2, Bottom Ballast Fin x1). full_set=False
    draws one of each, the slat and lock foot labeled "x2" - same convention
    as ecojoiner_6fc.write_svg()/back_fin.write_svg().
    """
    margin = 10.0
    gap = 14.0
    width = margin * 2 + max(d.slat_width, d.ballast_bottom_length, d.red_piece_width, d.ballast_fin_length)

    def group(y, name, body):
        out = f'  <g id="{name.lower().replace(" ", "_")}" transform="translate({margin:.3f} {y:.3f})">\n'
        out += body
        out += _label(0, -3, name)
        out += "  </g>\n"
        return out

    def slat_group(y, name):
        body = _polygon(_slat_outline(d))
        for hx, hy in d.mount_holes:
            body += _circle(hx, hy, d.mount_hole_diameter)
        return group(y, name, body)

    def board_group(y, name):
        body = _polygon(_board_outline(d))
        for nx, ny, nw, nh in _board_notches(d):
            body += _rect(nx, ny, nw, nh)
        return group(y, name, body)

    def lock_group(y, name):
        return group(y, name, _polygon(_lock_outline(d)))

    def fin_group(y, name):
        body = _polygon(_yellow_fin_outline(d))
        for nx, ny, nw, nh in _yellow_fin_notches(d):
            body += _rect(nx, ny, nw, nh)
        return group(y, name, body)

    rows = []
    if full_set:
        rows.append((d.slat_height, lambda y: slat_group(y, "Core Slat 1")))
        rows.append((d.slat_height, lambda y: slat_group(y, "Core Slat 2")))
        rows.append((d.ballast_bottom_width, lambda y: board_group(y, "Ballast Bottom Board")))
        rows.append((d.red_piece_height, lambda y: lock_group(y, "Ballast Lock Foot 1")))
        rows.append((d.red_piece_height, lambda y: lock_group(y, "Ballast Lock Foot 2")))
        rows.append((d.ballast_fin_height, lambda y: fin_group(y, "Bottom Ballast Fin")))
    else:
        rows.append((d.slat_height, lambda y: slat_group(y, "Core Slat x2")))
        rows.append((d.ballast_bottom_width, lambda y: board_group(y, "Ballast Bottom Board")))
        rows.append((d.red_piece_height, lambda y: lock_group(y, "Ballast Lock Foot x2")))
        rows.append((d.ballast_fin_height, lambda y: fin_group(y, "Bottom Ballast Fin")))

    height = margin + sum(h + gap for h, _ in rows)

    out = _svg_header(width, height, desc=f"Flatpack Ecojoiner Bottom Ballast v{DESIGN_VERSION}, 1:1 millimetre geometry")
    out += f'  <metadata>{json.dumps({"version": DESIGN_VERSION, "license": LICENSE_ID})}</metadata>\n'
    y = margin
    for row_h, draw in rows:
        out += draw(y)
        y += row_h + gap
    out += "</svg>\n"
    path.write_text(out, encoding="utf-8")


# ---------------------------------------------------------------------------
# DXF
# ---------------------------------------------------------------------------

def write_dxf(path: Path, inputs: BallastInputs, d: BallastDerived, *, full_set: bool = True) -> None:
    """DXF equivalent of write_svg() - same row layout, DXF entities instead
    of SVG element strings. See ecojoiner_6fc.write_dxf()/back_fin.write_dxf() for
    the same pattern."""
    if ezdxf is None:
        raise RuntimeError("ezdxf is not installed. Install with: pip install ezdxf")

    doc = ezdxf.new(dxfversion="R2010")
    doc.units = ezdxf.units.MM
    _dxf_setup(doc)
    msp = doc.modelspace()

    margin = 10.0
    gap = 14.0

    def slat_group(y, name):
        _dxf_polygon(msp, [(x, y0 + y) for x, y0 in _slat_outline(d)], DXF_CUT_LAYER)
        for hx, hy in d.mount_holes:
            _dxf_circle(msp, hx, y + hy, d.mount_hole_diameter, DXF_CUT_LAYER)
        _dxf_label(msp, 0, y - 3, name)

    def board_group(y, name):
        _dxf_polygon(msp, [(x, y0 + y) for x, y0 in _board_outline(d)], DXF_CUT_LAYER)
        for nx, ny, nw, nh in _board_notches(d):
            _dxf_rect(msp, nx, y + ny, nw, nh, DXF_CUT_LAYER)
        _dxf_label(msp, 0, y - 3, name)

    def lock_group(y, name):
        _dxf_polygon(msp, [(x, y0 + y) for x, y0 in _lock_outline(d)], DXF_CUT_LAYER)
        _dxf_label(msp, 0, y - 3, name)

    def fin_group(y, name):
        _dxf_polygon(msp, [(x, y0 + y) for x, y0 in _yellow_fin_outline(d)], DXF_CUT_LAYER)
        for nx, ny, nw, nh in _yellow_fin_notches(d):
            _dxf_rect(msp, nx, y + ny, nw, nh, DXF_CUT_LAYER)
        _dxf_label(msp, 0, y - 3, name)

    rows = []
    if full_set:
        rows.append((d.slat_height, lambda y: slat_group(y, "Core Slat 1")))
        rows.append((d.slat_height, lambda y: slat_group(y, "Core Slat 2")))
        rows.append((d.ballast_bottom_width, lambda y: board_group(y, "Ballast Bottom Board")))
        rows.append((d.red_piece_height, lambda y: lock_group(y, "Ballast Lock Foot 1")))
        rows.append((d.red_piece_height, lambda y: lock_group(y, "Ballast Lock Foot 2")))
        rows.append((d.ballast_fin_height, lambda y: fin_group(y, "Bottom Ballast Fin")))
    else:
        rows.append((d.slat_height, lambda y: slat_group(y, "Core Slat x2")))
        rows.append((d.ballast_bottom_width, lambda y: board_group(y, "Ballast Bottom Board")))
        rows.append((d.red_piece_height, lambda y: lock_group(y, "Ballast Lock Foot x2")))
        rows.append((d.ballast_fin_height, lambda y: fin_group(y, "Bottom Ballast Fin")))

    y = margin
    for row_h, draw in rows:
        draw(y)
        y += row_h + gap

    doc.saveas(str(path))


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------

def _closed_edges(points):
    """A single self-contained polygon (no boolean-subtracted notch, the cut
    is already part of the path) as (p1, p2, []) edge triples for
    _draw_edges() - every edge is a real wall, so none carry a gap."""
    n = len(points)
    return [(points[i], points[(i + 1) % n], []) for i in range(n)]


def _yellow_fin_edges_and_notches(d: BallastDerived):
    """The bottom ballast fin's outline (pentagon with one 45-degree chamfer
    baked in, like back_fin's rear fin) plus its two notches. The lower slot
    is open on one side (left) like an ordinary notch. The large upper
    relief is open on TWO adjacent sides at once (left AND top - a corner
    bite, not a single-side notch), so its wall path and gaps are built by
    hand here instead of through _rect_open()."""
    lower_slot, upper_relief = _yellow_fin_notches(d)
    lower_wall, lower_gap = _rect_open(*lower_slot, "left")

    ux0, uy0, uw, uh = upper_relief
    bl, br, tr, tl = (ux0, uy0), (ux0 + uw, uy0), (ux0 + uw, uy0 + uh), (ux0, uy0 + uh)
    upper_wall = [bl, br, tr]
    upper_top_gap = (tr, tl)
    upper_left_gap = (tl, bl)

    p0, p1, p2, p3, p4 = _yellow_fin_outline(d)
    edges = [
        (p0, p1, []),
        (p1, p2, []),
        (p2, p3, [upper_top_gap]),
        (p3, p4, [lower_gap, upper_left_gap]),
        (p4, p0, []),
    ]
    return edges, [lower_wall, upper_wall]


# ---------------------------------------------------------------------------
# PDF dimension callouts for slot depths, widths, and positions
#
# The width/height dimension lines already drawn for each part only cover
# the part's own outer footprint - a carpenter still needs each slot's own
# depth/width to actually cut the joints. Each function below returns
# (dims, labels) in the part's own local (pre-rotation) coordinates: `dims`
# are (p1, p2, text, kwargs) fed to _draw_dimension_line() (kwargs may
# include ext1/ext2 witness points, rotate_label), `labels` are (point,
# text) pairs drawn as plain centered text inside a cut-away void (e.g. a
# slot's width, written inside the slot itself). See
# back_fin.py's _shaft_annotations()/_fin_annotations()/_solar_annotations()
# for the same pattern.
# ---------------------------------------------------------------------------

def _slat_annotations(d: BallastDerived, _tx=_EN):
    dims = [
        (
            (0, d.slot_z0 - 10), (d.slot_depth, d.slot_z0 - 10),
            f"{_ceil_mm(d.slot_depth)} x {_ceil_mm(d.slot_height)}mm",
            {"ext1": (0, d.slot_z0), "ext2": (d.slot_depth, d.slot_z0)},
        ),
        # The slot's own width x height (above) doesn't say where along the
        # slat it falls - this pins its vertical position, measured from the
        # bottom edge like the slot geometry itself is defined. Drawn just
        # inside the right edge (solid material for this whole z-range) so
        # it isn't cut off by the shape's own outline or crowded out by
        # whatever sits to the right of the part on the page.
        (
            (d.slat_width - 6, 0), (d.slat_width - 6, d.slot_z0),
            f"{_ceil_mm(d.slot_z0)}mm",
            {"ext1": (d.slat_width, 0), "ext2": (d.slat_width, d.slot_z0), "rotate_label": True},
        ),
        # First (topmost) 45-degree shoulder cut: how far it bites in
        # horizontally (the depth carpenters need to know to cut it), then
        # where it starts, measured from the top edge (the reference a
        # carpenter marks from) and drawn outside the shape. The depth
        # callout sits just below the cut, in the neck's own cut-away space,
        # rather than above it where it would crowd the nearby M5 mount
        # hole. The cut's own angle is marked directly beside it so the
        # bottom-edge-referenced end point (formerly a separate "265mm"
        # dimension to the lower cut) is no longer needed.
        (
            (0, d.upper_neck_start_z - 6), (d.shoulder_step, d.upper_neck_start_z - 6),
            f"{_ceil_mm(d.shoulder_step)}mm",
            {"ext1": (0, d.upper_diagonal_start_z), "ext2": (d.shoulder_step, d.upper_neck_start_z)},
        ),
        (
            (d.slat_width + 16, d.upper_diagonal_start_z), (d.slat_width + 16, d.slat_height),
            f"{_ceil_mm(d.slat_height - d.upper_diagonal_start_z)}mm",
            {"ext1": (0, d.upper_diagonal_start_z), "ext2": (0, d.slat_height), "rotate_label": True},
        ),
        # Bottommost 45-degree cut (the neck's other end, returning to full
        # width): same shoulder-bite depth as the first cut, mirrored into
        # the same neck cut-away void, just above where this cut starts
        # rather than below where it ends.
        (
            (0, d.lower_neck_start_z + 6), (d.shoulder_step, d.lower_neck_start_z + 6),
            f"{_ceil_mm(d.shoulder_step)}mm",
            {"ext1": (0, d.lower_full_width_return_z), "ext2": (d.shoulder_step, d.lower_neck_start_z)},
        ),
        # Bottom edge up to where that bottommost 45-degree cut STARTS (the
        # first cut a carpenter reaches working up from the bottom edge) --
        # drawn outside the shape on the left, mirroring the topmost cut's
        # own outside dimension on the right.
        (
            (-16, 0), (-16, d.lower_full_width_return_z),
            f"{_ceil_mm(d.lower_full_width_return_z)}mm",
            {"ext1": (0, 0), "ext2": (0, d.lower_full_width_return_z), "rotate_label": True},
        ),
        # Top-to-hole-center distance, drawn inside the slat (like the slot
        # position dimension above) rather than outside, where it used to
        # crowd the page margin.
        (
            (d.slat_width - 6, d.mount_hole_y), (d.slat_width - 6, d.slat_height),
            f"{_ceil_mm(d.mount_hole_from_top)}mm",
            {"ext1": (d.slat_width, d.mount_hole_y), "ext2": (d.slat_width, d.slat_height), "rotate_label": True},
        ),
        # Top-to-collar-lock-hole distance, beside the clamp one.
        (
            (d.slat_width - 14, d.lock_hole_y), (d.slat_width - 14, d.slat_height),
            f"{_ceil_mm(d.lock_hole_from_top)}mm",
            {"ext1": (d.mount_hole_x, d.lock_hole_y), "ext2": (d.slat_width, d.slat_height), "rotate_label": True},
        ),
        # Both holes are centred across the slat width. Drawn ABOVE the clamp
        # hole: the top 45-degree shoulder cut starts only a few mm below it.
        (
            (0, d.mount_hole_y + 8), (d.mount_hole_x, d.mount_hole_y + 8),
            f"{_ceil_mm(d.mount_hole_x)}mm",
            {"ext1": (0, d.mount_hole_y), "ext2": (d.mount_hole_x, d.mount_hole_y)},
        ),
    ]
    # Hole size written BESIDE each hole (not on it), with the ⌀ symbol
    # (drawn in the symbol font; the body font has no ⌀ glyph).
    side = d.mount_hole_diameter / 2 + 12
    hole_text = f"⌀{_ceil_mm(d.mount_hole_diameter)}"
    labels = [
        ((d.mount_hole_x - side, d.mount_hole_y), _tx("clamp {d}", d=hole_text)),
        ((d.mount_hole_x - side, d.lock_hole_y), _tx("lock {d}", d=hole_text)),
        (
            (d.shoulder_step + 8, (d.upper_diagonal_start_z + d.upper_neck_start_z) / 2),
            "45°",
        ),
        (
            (d.shoulder_step + 8, (d.lower_neck_start_z + d.lower_full_width_return_z) / 2),
            "45°",
        ),
    ]
    return dims, labels


def _board_annotations(d: BallastDerived, _tx=_EN):
    # Each notch's depth dimension runs down the middle of the notch's own
    # open band (rather than beside it), so the arrow and its label sit
    # inside the slot like every other inside-the-shape callout on this
    # sheet. Insetting both ends a few mm off the board's own edge and the
    # notch's own inner end, with witness lines bridging back out to the
    # true edge points, keeps the arrow off those two lines.
    inset = 4
    notches = _board_notches(d)
    sides = ["bottom", "bottom", "bottom", "top", "top"]
    dims = []
    for (nx, ny, nw, nh), side in zip(notches, sides):
        mid = nx + nw / 2
        if side == "bottom":
            dims.append((
                (mid, inset), (mid, nh - inset),
                f"{_ceil_mm(nh)}mm", {"ext1": (mid, 0), "ext2": (mid, nh)},
            ))
        else:
            top = d.ballast_bottom_width
            dims.append((
                (mid, top - inset), (mid, top - nh + inset),
                f"{_ceil_mm(nh)}mm", {"ext1": (mid, top), "ext2": (mid, top - nh)},
            ))
    _, center_ny, center_nw, center_nh = notches[1]
    labels = [
        # Offset off the depth-dimension line's own centerline (which now
        # runs straight through the middle of this same notch) rather than
        # sharing it, so the two labels don't collide.
        (
            (d.center_slot_center - d.ballast_slot_width / 2 + 2, center_ny + center_nh / 2),
            _tx("{v}mm wide", v=_ceil_mm(d.ballast_slot_width)),
        ),
    ]

    # Position chain along the board's length: the depth dims above only say
    # how deep each notch is cut, not where along the 287mm-ish board it
    # falls - a carpenter can't mark the slots from those alone. This adds a
    # running chain from the board's own start edge, through each slot's
    # near/far edges in order, out to the board's end edge, so every gap
    # between consecutive features has its own measured distance. Drawn at
    # local y < 0 (just outside the board's own footprint) rather than
    # inside a notch, so it doesn't compete with the depth/width callouts
    # already sitting there; rotate_label mirrors _slat_annotations' outside
    # dims since this part is rotated for the sheet the same way.
    pos_offset = -14
    ordered_edges = sorted(
        ((nx, nx + nw) for nx, _ny, nw, _nh in notches), key=lambda pair: pair[0]
    )
    prev_end = 0.0
    for x0, x1 in ordered_edges:
        if x0 > prev_end:
            dims.append((
                (prev_end, pos_offset), (x0, pos_offset),
                f"{_ceil_mm(x0 - prev_end)}mm",
                {"ext1": (prev_end, 0), "ext2": (x0, 0), "rotate_label": True},
            ))
        prev_end = max(prev_end, x1)
    if d.ballast_bottom_length > prev_end:
        dims.append((
            (prev_end, pos_offset), (d.ballast_bottom_length, pos_offset),
            f"{_ceil_mm(d.ballast_bottom_length - prev_end)}mm",
            {"ext1": (prev_end, 0), "ext2": (d.ballast_bottom_length, 0), "rotate_label": True},
        ))

    return dims, labels


def _yellow_fin_annotations(d: BallastDerived, _tx=_EN):
    lower_slot, upper_relief = _yellow_fin_notches(d)
    lx, ly, lw, lh = lower_slot
    ux, uy, uw, uh = upper_relief
    dims = [
        # These end up as vertical lines once rotated into the page (fin
        # rotates for this reference sheet), with the label pushed to the
        # "right" side so it lands in open space to the right of the slot.
        (
            (lx, ly - 4), (lx + lw, ly - 4),
            f"{_ceil_mm(lw)} x {_ceil_mm(lh)}mm",
            {"ext1": (lx, ly), "ext2": (lx + lw, ly), "label_side": "right"},
        ),
        (
            (ux, uy - 14), (ux + uw, uy - 14),
            f"{_ceil_mm(uw)}mm",
            {"ext1": (ux, uy), "ext2": (ux + uw, uy), "label_side": "right"},
        ),
    ]
    labels = [
        (
            (d.ballast_fin_front_chamfer / 3, d.ballast_fin_front_chamfer / 3),
            "45°",
        ),
    ]
    return dims, labels


def _lock_annotations(d: BallastDerived, _tx=_EN):
    slot_y0 = (d.red_piece_height - d.red_slot_height) / 2
    # The pointed end's flat vertical edge (between the two 45-degree
    # chamfers) is always 2x the board thickness by construction
    # (red_piece_height - 2*red_chamfer == 5t - 3t == 2t) - called out here
    # so a carpenter can verify the cut rather than just trusting the
    # outline. Drawn outside the shape on the right, alongside the point,
    # since that's the only open space next to this edge.
    flat_y0 = d.red_chamfer
    flat_y1 = d.red_piece_height - d.red_chamfer
    dims = [
        (
            (0, slot_y0 - 10), (d.red_slot_depth, slot_y0 - 10),
            f"{_ceil_mm(d.red_slot_depth)} x {_ceil_mm(d.red_slot_height)}mm",
            {"ext1": (0, slot_y0), "ext2": (d.red_slot_depth, slot_y0)},
        ),
        (
            (d.red_piece_width + 10, flat_y0), (d.red_piece_width + 10, flat_y1),
            f"{_ceil_mm(flat_y1 - flat_y0)}mm",
            {"ext1": (d.red_piece_width, flat_y0), "ext2": (d.red_piece_width, flat_y1), "rotate_label": True},
        ),
    ]
    labels = []
    return dims, labels


def write_pdf(path: Path, inputs: BallastInputs, d: BallastDerived, *, font_dir: Optional[Path] = None) -> None:
    """One-page Letter portrait carpenter reference for the assembly's 4
    part shapes, laid out in 3 columns: core slat, ballast-bottom board
    stacked over the bottom ballast fin, and the ballast lock foot.

    The Ballast-Bottom Board and Bottom Ballast Fin are long, thin parts, so
    they're rotated 90 degrees for this reference drawing (their SVG/DXF
    exports are unrotated) to make use of the page's full vertical space.
    All four parts share one scale so they stay size-comparable to each
    other. Text is localised through generator/pdf_i18n.py (en/id/tr).
    """
    if canvas is None:
        raise RuntimeError("ReportLab is not installed. Install with: pip install reportlab")

    title_font, body_font, symbol_font = _register_fonts(font_dir)
    lang = pdf_lang(inputs)
    _tx = translator(inputs)
    title_font = title_font_for(lang, title_font, body_font)

    page_w, page_h = letter
    c = canvas.Canvas(str(path), pagesize=letter)
    c.setTitle(_tx("Flatpack Bottom Ballast Fin v{version}", version=DESIGN_VERSION))

    margin = 28
    title_y = page_h - 34
    c.setFont(title_font, 20)
    c.setFillColor(colors.HexColor("#111111"))
    c.drawString(margin, title_y, _tx("Flatpack Bottom Ballast Fin v{version}", version=DESIGN_VERSION))
    c.setFont(body_font, 9)
    c.setFillColor(colors.HexColor("#555555"))
    c.drawString(margin, title_y - 16, _tx("Reference sheet only - the SVG/DXF exports are the 1:1 cut files."))

    # Drawing area: 3 columns sharing the page's full width - core slat,
    # then the ballast-bottom board stacked over the bottom ballast fin,
    # then the ballast lock foot - each part scaled identically (see the
    # shared `scale` computed below) so they stay size-comparable to each
    # other. Columns 1 and 2 hang their top diagram from a shared line below
    # the title; column 3 (the lock foot, the smallest of the 4 shapes) has
    # no diagram sharing its column, so it doesn't need that headroom
    # cleared and instead runs the full page length, leaving room at its own
    # bottom for the derived-dimensions box. The input-variables box lives
    # at the bottom of column 2, below the stacked board/fin diagrams.
    draw_left = margin
    draw_right = page_w - margin
    draw_top = title_y - 30
    draw_bottom = 40
    diagram_top = draw_top - 20
    full_diagram_top = page_h - margin - 20
    bottom_dim_reserve = 26  # room below a diagram for its width dimension line
    row_gap = 46  # between stacked column-2 diagrams: one's bottom dim line + the next's top label
    avail_h = diagram_top - draw_bottom
    full_avail_h = full_diagram_top - draw_bottom

    # Column padding: the height dimension label is drawn rotated, running
    # along its own line rather than written left-to-right beside it, so it
    # needs only a little clearance rather than room for a whole sideways
    # string - freeing up horizontal space for a bigger shared scale.
    col_left_pad = 20
    col_right_pad = 10
    col_gap = 10
    box_gap = 10
    box_h = 92

    yellow_edges, yellow_notches = _yellow_fin_edges_and_notches(d)
    slat_dims, slat_labels = _slat_annotations(d, _tx)
    board_dims, board_labels = _board_annotations(d, _tx)
    fin_dims, fin_labels = _yellow_fin_annotations(d, _tx)
    lock_dims, lock_labels = _lock_annotations(d, _tx)

    parts_raw = [
        {
            "name": _tx("Core Slat (x2)"),
            "w_mm": d.slat_width,
            "h_mm": d.slat_height,
            "rotate": False,
            "edges": _closed_edges(_slat_outline(d)),
            "notches": [],
            "circles": [(hx, hy, d.mount_hole_diameter) for hx, hy in d.mount_holes],
            "dims": slat_dims,
            "labels": slat_labels,
        },
        {
            "name": _tx("Ballast Bottom Board"),
            "w_mm": d.ballast_bottom_length,
            "h_mm": d.ballast_bottom_width,
            "rotate": True,
            "edges": _board_edges(d),
            "notches": [
                _rect_open(*notch, side)[0]
                for notch, side in zip(_board_notches(d), ["bottom", "bottom", "bottom", "top", "top"])
            ],
            "circles": [],
            "dims": board_dims,
            "labels": board_labels,
        },
        {
            "name": _tx("Bottom Ballast Fin"),
            "w_mm": d.ballast_fin_length,
            "h_mm": d.ballast_fin_height,
            "rotate": True,
            "edges": yellow_edges,
            "notches": yellow_notches,
            "circles": [],
            "dims": fin_dims,
            "labels": fin_labels,
        },
        {
            "name": _tx("Ballast Lock Foot (x2)"),
            "w_mm": d.red_piece_width,
            "h_mm": d.red_piece_height,
            "rotate": False,
            "edges": _closed_edges(_lock_outline(d)),
            "notches": [],
            "circles": [],
            "dims": lock_dims,
            "labels": lock_labels,
        },
    ]

    def prepare(part):
        w_mm, h_mm = part["w_mm"], part["h_mm"]
        rotate = part["rotate"]

        def r(p):
            return _rot_point(p[0], p[1], h_mm) if rotate else p

        def r_dim(p1, p2, text, kwargs):
            kwargs = {**kwargs}
            if "ext1" in kwargs:
                kwargs["ext1"] = r(kwargs["ext1"])
            if "ext2" in kwargs:
                kwargs["ext2"] = r(kwargs["ext2"])
            return (r(p1), r(p2), text, kwargs)

        return {
            **part,
            "eff_w": h_mm if rotate else w_mm,
            "eff_h": w_mm if rotate else h_mm,
            "edges": [(r(p1), r(p2), [(r(g1), r(g2)) for g1, g2 in gaps]) for p1, p2, gaps in part["edges"]],
            "notches": [[r(p) for p in wall] for wall in part["notches"]],
            "circles": [(*r((cx, cy)), dia) for cx, cy, dia in part["circles"]],
            "dims": [r_dim(p1, p2, text, kwargs) for p1, p2, text, kwargs in part["dims"]],
            "labels": [(r(p), text) for p, text in part["labels"]],
        }

    slat, board, fin, lock = (prepare(p) for p in parts_raw)

    # Shared scale: every column's content (its diagram(s), the label above
    # each, a width-dimension line below each, and any bottom info box) has
    # to fit within that column's own height budget. Column 1 (slat alone)
    # and column 2 (board alone, with the input-variables box below it) are
    # simple; column 3 stacks the lock foot and fin diagrams - full page
    # length, no title headroom to clear - with the derived-dimensions box
    # below both. Taking the smallest resulting scale keeps all 4 shapes at
    # one true, size-comparable scale across the whole page.
    col1_scale_cap = (avail_h - bottom_dim_reserve) / slat["eff_h"]
    col2_scale_cap = (avail_h - bottom_dim_reserve - box_gap - box_h) / board["eff_h"]
    col3_scale_cap = (full_avail_h - row_gap - bottom_dim_reserve - box_gap - box_h) / (lock["eff_h"] + fin["eff_h"])
    scale = min(col1_scale_cap, col2_scale_cap, col3_scale_cap)

    col3_eff_w = max(lock["eff_w"], fin["eff_w"])
    total_eff_w = slat["eff_w"] + board["eff_w"] + col3_eff_w
    total_w = total_eff_w * scale + 3 * (col_left_pad + col_right_pad) + 2 * col_gap
    avail_total_w = draw_right - draw_left
    if total_w > avail_total_w:
        fixed_overhead = 3 * (col_left_pad + col_right_pad) + 2 * col_gap
        scale = (avail_total_w - fixed_overhead) / total_eff_w

    def draw_part(part, ox, oy):
        c.setFont(title_font, 9)
        c.setFillColor(colors.HexColor("#222222"))
        c.drawString(ox, oy + part["eff_h"] * scale + 10, part["name"])

        _draw_edges(c, part["edges"], ox, oy, scale, stroke_color=colors.HexColor("#333333"), line_width=0.8)

        for wall in part["notches"]:
            _draw_open_path(c, wall, ox, oy, scale, stroke_color=colors.HexColor("#999999"), line_width=0.5)
        for cx, cy, dia in part["circles"]:
            r = (dia / 2) * scale
            c.setStrokeColor(colors.HexColor("#999999"))
            c.setLineWidth(0.5)
            c.circle(ox + cx * scale, oy + cy * scale, r, stroke=1, fill=0)

        _draw_dimension_line(
            c, ox, oy - 16, ox + part["eff_w"] * scale, oy - 16,
            f"{_ceil_mm(part['eff_w'])}mm", font=body_font, size=6.5,
        )
        _draw_dimension_line(
            c, ox - 10, oy, ox - 10, oy + part["eff_h"] * scale,
            f"{_ceil_mm(part['eff_h'])}mm", font=body_font, size=6.5, rotate_label=True,
        )

        # Slot depth/width/position callouts - see _slat_annotations()/
        # _board_annotations()/_yellow_fin_annotations()/_lock_annotations().
        for p1, p2, text, kwargs in part["dims"]:
            line_kwargs = {**kwargs}
            if "ext1" in line_kwargs:
                ex, ey = line_kwargs["ext1"]
                line_kwargs["ext1"] = (ox + ex * scale, oy + ey * scale)
            if "ext2" in line_kwargs:
                ex, ey = line_kwargs["ext2"]
                line_kwargs["ext2"] = (ox + ex * scale, oy + ey * scale)
            _draw_dimension_line(
                c, ox + p1[0] * scale, oy + p1[1] * scale, ox + p2[0] * scale, oy + p2[1] * scale,
                text, font=body_font, size=5.5, **line_kwargs,
            )
        for p, text in part["labels"]:
            c.setFont(symbol_font if "⌀" in text else body_font, 5.5)
            c.setFillColor(colors.HexColor("#333333"))
            c.drawCentredString(ox + p[0] * scale, oy + p[1] * scale - 2, text)

    # A column has to be at least as wide as its own part name label, not
    # just its scaled diagram - the ballast lock foot in particular is tiny
    # (a 5x wood-thickness square) next to how long "Ballast Lock Foot (x2)"
    # renders at the label's font size, so its column would otherwise run
    # the label off the page.
    def label_w(part):
        return c.stringWidth(part["name"], title_font, 9)

    col1_w = max(slat["eff_w"] * scale, label_w(slat)) + col_left_pad + col_right_pad
    col2_w = max(board["eff_w"] * scale, label_w(board)) + col_left_pad + col_right_pad
    col3_w = max(col3_eff_w * scale, label_w(lock), label_w(fin)) + col_left_pad + col_right_pad

    # Stacking column 3 usually caps `scale` well below what columns 1 and 2
    # alone would allow, so the 3 columns rarely fill the page's width on
    # their own - any leftover is spread evenly between them instead of left
    # as a dead gap on the right.
    leftover = avail_total_w - (col1_w + col2_w + col3_w + 2 * col_gap)
    gap = col_gap + max(leftover, 0) / 2

    # Column 1 - core slat.
    col1_x = draw_left
    ox1 = col1_x + col_left_pad
    oy1 = diagram_top - slat["eff_h"] * scale
    draw_part(slat, ox1, oy1)

    # Column 2 - ballast-bottom board, with the input-variables box below it.
    col2_x = col1_x + col1_w + gap
    ox2 = col2_x + col_left_pad
    oy_board = diagram_top - board["eff_h"] * scale
    draw_part(board, ox2, oy_board)

    # Column 3 - ballast lock foot stacked over the bottom ballast fin, full
    # page length (no title headroom to clear), with the derived-dimensions
    # box below both.
    col3_x = col2_x + col2_w + gap
    ox3 = col3_x + col_left_pad
    oy_lock = full_diagram_top - lock["eff_h"] * scale
    draw_part(lock, ox3, oy_lock)
    oy_fin = oy_lock - row_gap - fin["eff_h"] * scale
    draw_part(fin, ox3, oy_fin)

    input_lines = [
        _tx("Wood thickness: {v}mm", v=_ceil_mm(inputs.wood_thickness)),
        _tx("Bottle diameter: {v}mm", v=_ceil_mm(inputs.bottle_diameter)),
        _tx("Bottle height: {v}mm", v=_ceil_mm(inputs.bottle_height)),
        _tx("Cap diameter: {v}mm", v=_ceil_mm(inputs.cap_diameter)),
        _tx("Cap height: {v}mm", v=_ceil_mm(inputs.cap_height)),
        _tx("Board width: {v}mm", v=_ceil_mm(inputs.fin_board_width)),
        _tx("Fit connection: {v}", v=_fit_connection_label(lang, inputs.port_fit_mm)),
    ]
    derived_lines = [
        _tx("Port length: {v}mm", v=_ceil_mm(d.port_length)),
        _tx("Core slat: {w} x {h}mm", w=_ceil_mm(d.slat_width), h=_ceil_mm(d.slat_height)),
        _tx("Board: {w} x {h}mm", w=_ceil_mm(d.ballast_bottom_length), h=_ceil_mm(d.ballast_bottom_width)),
        _tx("Lock foot: {w} x {h}mm", w=_ceil_mm(d.red_piece_width), h=_ceil_mm(d.red_piece_height)),
        _tx("Fin: {w} x {h}mm", w=_ceil_mm(d.ballast_fin_length), h=_ceil_mm(d.ballast_fin_height)),
        _tx("Slat clamp hole from top: {v}mm", v=_ceil_mm(d.mount_hole_from_top)),
        _tx("Slat collar lock from top: {v}mm", v=_ceil_mm(d.lock_hole_from_top)),
    ]
    # Spans column 2's full width, flush with the board diagram's own left
    # edge (ox2) and right edge (col_right_pad in from col2's right side) --
    # same right edge as the old text-fitted box, just no longer leaving a
    # dead gap on the left.
    input_box_w = col2_w - col_left_pad - col_right_pad
    input_box_x = col2_x + col_left_pad
    input_box_y = draw_bottom
    _rounded_rect_text(c, input_box_x, input_box_y, input_box_w, box_h, _tx("Input variables"), input_lines, title_font, body_font)

    # The derived-dimensions box, unlike the input box, spans column 3's
    # full width - that column has nothing to its left for a wide box to run
    # into.
    derived_box_w = col3_w - col_right_pad
    derived_box_x = draw_right - derived_box_w
    derived_box_y = draw_bottom
    _rounded_rect_text(c, derived_box_x, derived_box_y, derived_box_w, box_h, _tx("Derived dimensions"), derived_lines, title_font, body_font)

    c.setFont(body_font, 6)
    c.setFillColor(colors.HexColor("#555555"))
    c.drawString(margin, 16, _tx("CERN-OHL-S-2.0. Design version {version}. https://hopeturtles.org/turtles/generate", version=DESIGN_VERSION))

    c.showPage()
    c.save()


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------

def generate(
    inputs: BallastInputs,
    output_root: Path,
    public_url_prefix: str = "/ecojoiner_exports",
    font_dir: Optional[Path] = None,
    dry_run: bool = False,
) -> Dict[str, object]:
    """Validate inputs and write requested export files. Mirrors
    ecojoiner_6fc.generate()'s/back_fin.generate()'s contract exactly (same
    manifest shape, same dry-run/file-writing/job-folder behavior)."""

    errors = validate_inputs(inputs)
    if errors:
        return {"ok": False, "errors": errors}

    d = derive_dimensions(inputs)
    slug = make_job_slug(inputs, d)

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "object_type": "ballast",
            "design_version": DESIGN_VERSION,
            "license": LICENSE_ID,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "job_slug": slug,
            "inputs": asdict(inputs),
            "derived": asdict(d),
            "files": [],
        }

    job_dir = output_root / slug
    job_dir.mkdir(parents=True, exist_ok=True)

    files: List[GeneratedFile] = []

    if "scad" in inputs.formats:
        scad_path = job_dir / f"{slug}.scad"
        write_scad(scad_path, inputs, d)
        files.append(GeneratedFile("scad", "OpenSCAD source", str(scad_path), f"{public_url_prefix}/{slug}/{scad_path.name}"))

    if "svg" in inputs.formats:
        svg_path = job_dir / f"{slug}_full_set_1to1.svg"
        write_svg(svg_path, inputs, d, full_set=True)
        files.append(GeneratedFile("svg", "1:1 SVG full-set cutting file", str(svg_path), f"{public_url_prefix}/{slug}/{svg_path.name}"))

        preview_svg_path = job_dir / f"{slug}_one_each_1to1.svg"
        write_svg(preview_svg_path, inputs, d, full_set=False)
        files.append(GeneratedFile("svg", "1:1 SVG one-each layout", str(preview_svg_path), f"{public_url_prefix}/{slug}/{preview_svg_path.name}"))

    if "dxf" in inputs.formats:
        dxf_path = job_dir / f"{slug}_full_set_1to1.dxf"
        write_dxf(dxf_path, inputs, d, full_set=True)
        files.append(GeneratedFile("dxf", "1:1 DXF full-set cutting file", str(dxf_path), f"{public_url_prefix}/{slug}/{dxf_path.name}"))

        preview_dxf_path = job_dir / f"{slug}_one_each_1to1.dxf"
        write_dxf(preview_dxf_path, inputs, d, full_set=False)
        files.append(GeneratedFile("dxf", "1:1 DXF one-each layout", str(preview_dxf_path), f"{public_url_prefix}/{slug}/{preview_dxf_path.name}"))

    if "pdf" in inputs.formats:
        pdf_path = job_dir / f"{slug}_carpenter_sheet.pdf"
        write_pdf(pdf_path, inputs, d, font_dir=font_dir)
        files.append(GeneratedFile("pdf", "Letter PDF carpenter sheet", str(pdf_path), f"{public_url_prefix}/{slug}/{pdf_path.name}"))

    manifest = {
        "ok": True,
        "object_type": "ballast",
        "design_version": DESIGN_VERSION,
        "license": LICENSE_ID,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "job_slug": slug,
        "inputs": asdict(inputs),
        "derived": asdict(d),
        "files": [asdict(f) for f in files],
    }

    manifest_path = job_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path)
    manifest["manifest_url"] = f"{public_url_prefix}/{slug}/manifest.json"

    return manifest
