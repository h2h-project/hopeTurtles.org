"""Back Fin (rear-fin + bottle-holder shafts + solar-panel holders) object.

Geometry and validation are ported from the standalone reference script
generator/back_fin_generator.py, which remains the source of truth for the
.scad output (write_scad() below calls its build_scad() directly). This
module adds the JSON-manifest/job-folder contract the rest of the pipeline
expects (see generator/objects/ecojoiner_6fc.py for the pattern) plus new SVG/DXF/
PDF carpenter-file writers for the fin's four flat parts, since the
reference script only ever produced a 3D .scad file.
"""
from __future__ import annotations

import json
import fin_rulers
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from common import (
    DESIGN_VERSION,
    LICENSE_ID,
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
    DXF_MARK_LAYER,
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
    _draw_edge_with_gaps,
    _draw_edges,
    _draw_open_path,
    _rect_edges_with_gaps,
    colors,
    letter,
    canvas,
    ezdxf,
)
from pdf_i18n import pdf_lang, title_font_for, translator
_EN = lambda s, **k: s.format(**k) if k else s  # English, for non-PDF callers
from objects.ecojoiner_6fc import _fit_connection_label  # same Panel 5 step names as the 6FC sheet
from back_fin_generator import (
    DEFAULTS as _BF_DEFAULTS,
    TUNING as _BF_TUNING,
    build_scad as _bf_build_scad,
    default_shaft_hole_from_front as _bf_default_shaft_hole_from_front,
    default_shaft_width as _bf_default_shaft_width,
    lock_from_clamp as _bf_lock_from_clamp,
    dimensions as _bf_dimensions,
    SOLAR_M3_PILOT_D, SOLAR_PANEL_TILT, SOLAR_PANEL_SLOPE, SOLAR_PANEL_HOLE_INSET,
)
import math


PART_QUANTITIES = {
    "Rear Fin": 1,
    "Bottle Holder Shaft": 2,
    "Solar Panel Holder": 1,
}


@dataclass(frozen=True)
class BackFinInputs:
    """Raw values for the back fin, after parsing.

    The first 9 fields come straight from the bottle/board/solar-panel form
    fields (Panels 2-4 of /ecojoiners/generate). The remaining 6 are fixed
    joinery tuning constants from back_fin_generator.TUNING - not exposed in
    the form, same tier as the 6FC object's hidden screw_diameter/
    fit_clearance overrides.
    """

    cap_diameter: float = _BF_DEFAULTS["cap_diameter"]
    wood_thickness: float = _BF_DEFAULTS["wood_thickness"]
    bottle_height: float = _BF_DEFAULTS["bottle_height"]
    cap_height: float = _BF_DEFAULTS["cap_height"]
    bottle_diameter: float = _BF_DEFAULTS["bottle_diameter"]
    solar_panel_width: float = _BF_DEFAULTS["solar_panel_width"]
    solar_panel_height: float = _BF_DEFAULTS["solar_panel_height"]
    solar_panel_thickness: float = _BF_DEFAULTS["solar_panel_thickness"]
    fin_board_width: float = _BF_DEFAULTS["fin_board_width"]

    half_lap_clearance: float = _BF_TUNING["half_lap_clearance"]
    solar_slot_clearance: float = _BF_TUNING["solar_slot_clearance"]
    # None (the TUNING default) = derive: the Ecojoiner John height, so the
    # shaft is as wide as the John it bolts flush against. Resolved to a
    # number in __post_init__ so every caller sees a real width.
    shaft_width: Optional[float] = _BF_TUNING["shaft_width"]
    shaft_hole_diameter: float = _BF_TUNING["shaft_hole_diameter"]
    # None (the TUNING default) means "derive via TB-07" -- see
    # BackFinDerived.shaft_hole_from_front / default_shaft_hole_from_front()
    # in back_fin_generator.py. Not exposed on the form; only an advanced
    # override, same tier as the rest of TUNING.
    shaft_hole_from_front: Optional[float] = _BF_TUNING["shaft_hole_from_front"]
    # "Adjust connection" offset from the form (Panel 5), mm; see
    # back_fin_generator.TUNING["port_fit_mm"].
    port_fit_mm: float = _BF_TUNING["port_fit_mm"]
    # Bottle top-dome height ("top tapper"); sets the collar-lock hole
    # position via the Ecojoiner port length -- back_fin_generator.TUNING.
    taper_height: float = _BF_TUNING["taper_height"]

    bottle_brand: str = "generic"
    formats: Tuple[str, ...] = ("pdf", "scad", "svg")
    job_id: str = ""
    lang: str = "en"

    def __post_init__(self):
        if self.shaft_width is None:
            object.__setattr__(self, "shaft_width", _bf_default_shaft_width({
                "bottle_diameter": self.bottle_diameter,
                "port_fit_mm": self.port_fit_mm,
                "wood_thickness": self.wood_thickness,
            }))


@dataclass(frozen=True)
class BackFinDerived:
    fin_width: float
    fin_height: float
    fin_diagonal_rise: float
    fin_diagonal_run: float
    shaft_length: float
    shaft_rear_x: float
    shaft_front_x: float
    joint_slot_depth: float
    joint_meet_x: float
    joint_slot_opening: float
    upper_shaft_z0: float
    lower_shaft_z0: float
    solar_holder_length: float
    solar_holder_height: float
    solar_slot_depth: float
    solar_meet_z: float
    fin_solar_notch_x0: float
    solar_slot_width: float
    shaft_notch_u0: float
    shaft_notch_width: float
    shaft_notch_v0: float
    shaft_notch_height: float
    shaft_hole_from_front: float
    # turtle_body v7.0.0: centred collar-lock hole, nearer the shaft front.
    shaft_lock_hole_from_front: float
    # turtle_body v7.8.0-v7.10.3: the panel sits on ONE red crossbar (a T),
    # centred on it and tilted (rear edge low since v7.13.0); the fin top
    # follows the panel plane.
    # The v7.3.0 front solar holder is gone.
    panel_pivot_z: float           # panel plane height over the crossbar centre
    fin_top_front: float           # fin top at its front (X = 0) edge
    fin_top_rear: float            # fin top at its rear edge
    band_h: float                  # T band under the panel
    stem_half: float               # T stem half-width, around the fin slot
    end_cut: float                 # 45-degree cut off each band end's bottom corner
    corner_r: float                # stem/band inside-corner radius
    bevel_rise: float              # top-edge bevel: rise across the board (t * |tan(tilt)|)
    panel_hole_y: float            # +- panel centre-hole screws from the crossbar centre
    panel_screw_len: float         # M3 length
    panel_pilot_depth: float       # along the (tilted) screw axis
    panel_pilot_drift: float       # horizontal lean of the pilot across the board (signed, + = aft)


def _shaft_holes(inputs, d) -> Tuple[Tuple[float, float], Tuple[float, float]]:
    """The two centred M5 hole centres (shaft-local u from the front, v):
    the clamp hole and the collar-lock hole (turtle_body v7.0.0)."""
    c = inputs.shaft_width / 2
    return ((d.shaft_hole_from_front, c), (d.shaft_lock_hole_from_front, c))


def parse_inputs_from_dict(data: Dict[str, object]) -> BackFinInputs:
    """Parse the JSON payload Node sends. Node already sends ready-to-use
    snake_case keys (see utils/ecojoinerGenerator.js::mapBackFinFields), so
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
    for key, default in _BF_DEFAULTS.items():
        kwargs[key] = _to_float(get(key), default)
    for key, default in _BF_TUNING.items():
        kwargs[key] = _to_float(get(key), default)

    return BackFinInputs(
        **kwargs,
        bottle_brand=str(get("bottle_brand", "generic") or "generic"),
        formats=formats,
        job_id=str(get("job_id", "") or ""),
        lang=str(get("lang", "en") or "en").lower(),
    )


def derive_dimensions(inputs: BackFinInputs) -> BackFinDerived:
    t = inputs.wood_thickness
    # The rules live in back_fin_generator.dimensions() (= turtle_body
    # lib/rear_fin.scad rf_*()); this adds the drawing-only values.
    bf = _bf_dimensions({
        "wood_thickness": t, "fin_board_width": inputs.fin_board_width,
        "bottle_height": inputs.bottle_height, "cap_height": inputs.cap_height,
        "bottle_diameter": inputs.bottle_diameter, "port_fit_mm": inputs.port_fit_mm,
        "solar_panel_width": inputs.solar_panel_width,
        "solar_panel_thickness": inputs.solar_panel_thickness,
        "solar_slot_clearance": inputs.solar_slot_clearance,
        "taper_height": inputs.taper_height,
        "shaft_hole_from_front": inputs.shaft_hole_from_front,
    })
    # One board wide (turtle_body v5.7.0 rf_fin_width() = p_fin_board_w()).
    fin_width = inputs.fin_board_width
    fin_diagonal_rise = fin_diagonal_run = 2 * inputs.bottle_diameter / 3
    shaft_length = bf["shaft_length"]
    solar_holder_length = inputs.solar_panel_width
    solar_holder_height = bf["solar_holder_height"]
    solar_slot_depth = bf["solar_slot_depth"]
    fin_solar_notch_x0 = bf["solar_notch_x0"]   # rf_solar_notch_x0(): 2t of fin behind it (v8.6.0)
    shaft_rear_x = bf["shaft_rear_x"]           # p_rear_shaft_rear_x(), no longer the slot's front
    shaft_front_x = shaft_rear_x - shaft_length
    joint_slot_depth = joint_meet_x = shaft_rear_x / 2
    joint_slot_opening = t + inputs.half_lap_clearance
    upper_shaft_z0 = bf["upper_shaft_z0"]
    # The shafts clamp the bottle at the Ecojoiner's PORT height (bottle
    # diameter + the form's "Adjust connection" offset), matching the Little
    # Johns they sit against -- see back_fin_generator.TUNING["port_fit_mm"].
    lower_shaft_z0 = upper_shaft_z0 - (inputs.bottle_diameter + inputs.port_fit_mm) - t
    solar_meet_z = bf["solar_holder_z0"] + solar_slot_depth   # rf_solar_meet_z()
    solar_slot_width = t + inputs.solar_slot_clearance

    # Rear-edge notch on the bottle holder shaft, in shaft-local coordinates
    # (u=0 at the shaft's front edge, v=0 at its bottom edge).
    shaft_notch_width = joint_slot_depth + inputs.half_lap_clearance / 2
    shaft_notch_u0 = shaft_length - shaft_notch_width
    shaft_notch_height = joint_slot_opening
    shaft_notch_v0 = inputs.shaft_width / 2 - joint_slot_opening / 2

    shaft_hole_from_front = bf["shaft_hole_from_front"]

    return BackFinDerived(
        fin_width=fin_width,
        fin_height=bf["fin_height"],
        fin_diagonal_rise=fin_diagonal_rise,
        fin_diagonal_run=fin_diagonal_run,
        shaft_length=shaft_length,
        shaft_rear_x=shaft_rear_x,
        shaft_front_x=shaft_front_x,
        joint_slot_depth=joint_slot_depth,
        joint_meet_x=joint_meet_x,
        joint_slot_opening=joint_slot_opening,
        upper_shaft_z0=upper_shaft_z0,
        lower_shaft_z0=lower_shaft_z0,
        solar_holder_length=solar_holder_length,
        solar_holder_height=solar_holder_height,
        solar_slot_depth=solar_slot_depth,
        solar_meet_z=solar_meet_z,
        fin_solar_notch_x0=fin_solar_notch_x0,
        solar_slot_width=solar_slot_width,
        shaft_notch_u0=shaft_notch_u0,
        shaft_notch_width=shaft_notch_width,
        shaft_notch_v0=shaft_notch_v0,
        shaft_notch_height=shaft_notch_height,
        shaft_hole_from_front=shaft_hole_from_front,
        shaft_lock_hole_from_front=bf["shaft_lock_hole_from_front"],
        panel_pivot_z=bf["panel_pivot_z"],
        fin_top_front=bf["fin_top_front"],
        fin_top_rear=bf["fin_top_rear"],
        band_h=bf["band_h"],
        stem_half=bf["stem_half"],
        end_cut=bf["end_cut"],
        corner_r=bf["corner_r"],
        bevel_rise=t * abs(math.tan(math.radians(SOLAR_PANEL_SLOPE))),
        panel_hole_y=bf["panel_hole_y"],
        panel_screw_len=bf["panel_screw_len"],
        panel_pilot_depth=bf["panel_pilot_depth"],
        panel_pilot_drift=bf["panel_pilot_drift"],
    )


def validate_inputs(inputs: BackFinInputs) -> List[str]:
    """Real-world/geometric sanity checks. Ported from the reference script's
    validate() (back_fin_generator.py:232-260), which raised on the first
    failure - here every failing check is collected, matching ecojoiner_6fc's
    validate_inputs() contract."""

    errors: List[str] = []

    positive_fields = [
        ("wood_thickness", inputs.wood_thickness, "Wood thickness"),
        ("cap_diameter", inputs.cap_diameter, "Cap diameter"),
        ("bottle_diameter", inputs.bottle_diameter, "Bottle diameter"),
        ("bottle_height", inputs.bottle_height, "Bottle height"),
        ("cap_height", inputs.cap_height, "Cap height"),
        ("fin_board_width", inputs.fin_board_width, "Board width"),
        ("solar_panel_width", inputs.solar_panel_width, "Solar panel width"),
        ("solar_panel_height", inputs.solar_panel_height, "Solar panel height"),
        ("solar_panel_thickness", inputs.solar_panel_thickness, "Solar panel thickness"),
        ("shaft_width", inputs.shaft_width, "Shaft width"),
        ("shaft_hole_diameter", inputs.shaft_hole_diameter, "Shaft hole diameter"),
    ]
    for _, value, label in positive_fields:
        if value is None or value <= 0:
            errors.append(f"{label} must be greater than 0.")
    if inputs.half_lap_clearance < 0:
        errors.append("Joinery clearance must be zero or greater.")
    if inputs.solar_slot_clearance < 0:
        errors.append("Solar slot clearance must be zero or greater.")
    if not -10 <= inputs.port_fit_mm <= 10:
        errors.append("Connection fit offset must be between -10 and 10 mm.")
    if inputs.shaft_hole_from_front is not None and inputs.shaft_hole_from_front <= 0:
        errors.append("Shaft hole position must be greater than 0.")

    if errors:
        # Downstream geometry (derive_dimensions) assumes every field above
        # is a usable positive number, so stop here rather than risk a
        # ZeroDivisionError or nonsense derived value.
        return errors

    t = inputs.wood_thickness
    c = inputs.half_lap_clearance
    s = inputs.solar_slot_clearance
    d = derive_dimensions(inputs)

    checks = [
        (inputs.bottle_height > inputs.cap_height, "Bottle height must be greater than cap height."),
        (inputs.fin_board_width > 2 * t, "Board width must be greater than twice the wood thickness."),
        (d.shaft_front_x < 0 and d.joint_slot_depth > c / 2, "These measurements don't leave enough joint overlap between the fin and its shafts."),
        (inputs.shaft_width > t + c, "Shaft width must be greater than the wood thickness plus clearance."),
        (c < min(t, inputs.bottle_diameter), "Joinery clearance is too large for this wood thickness."),
        (d.lower_shaft_z0 - c / 2 >= d.fin_diagonal_rise, "The lower shaft joint would land on the fin's diagonal edge - try a larger bottle diameter or board width."),
        (d.fin_width > d.fin_diagonal_run, "Board width is too small for the fin's diagonal edge."),
        (s < t and d.fin_solar_notch_x0 > s / 2 and d.solar_slot_depth > 0, "Solar slot clearance leaves too little fin material."),
        (d.solar_holder_height - d.band_h > d.solar_slot_depth and 2 * d.stem_half < d.solar_holder_length,
         "Board width is too small for the solar panel holder's T shape."),
        (d.end_cut + d.corner_r < d.solar_holder_length / 2 - d.stem_half,
         "Solar panel width is too narrow for the holder's band and end cuts."),
        (d.panel_pilot_depth * math.cos(math.radians(SOLAR_PANEL_TILT))
         <= d.band_h - d.end_cut + (SOLAR_PANEL_HOLE_INSET - SOLAR_M3_PILOT_D / 2) - 2,
         "The panel screws would come too close to the holder's end cuts."),
        (abs(d.panel_pilot_drift) / 2 + SOLAR_M3_PILOT_D / 2 <= t / 2 - 2,
         "The board is too thin for the tilted panel screws."),
        (inputs.shaft_hole_diameter < inputs.shaft_width,
         "The shaft's M5 holes are wider than the shaft."),
        (
            d.shaft_lock_hole_from_front > inputs.shaft_hole_diameter / 2
            and d.shaft_front_x + d.shaft_hole_from_front + inputs.shaft_hole_diameter / 2 < 0,
            "The shaft hole must sit inside the forward, unjointed part of the shaft.",
        ),
    ]
    for ok, message in checks:
        if not ok:
            errors.append(message)
    errors += board_width_errors(inputs.fin_board_width, [
        ("rear fin", d.fin_width, d.fin_height),
        ("bottle holder shaft", inputs.shaft_width, d.shaft_length),
        ("solar panel holder", d.solar_holder_length, d.solar_holder_height + d.bevel_rise / 2),
    ])
    if not errors and not _ruler(inputs, d)["zero_tick_present"]:
        errors.append("The requested stock leaves no room for the fin ruler zero; adjust board width or thickness.")
    return errors


def make_job_slug(inputs: BackFinInputs, derived: BackFinDerived) -> str:
    brand = _slugify(inputs.bottle_brand)
    job_id = _slugify(inputs.job_id or uuid.uuid4().hex[:8], fallback=uuid.uuid4().hex[:8])
    return f"backfin_{brand}_{round(derived.fin_width):g}x{round(derived.fin_height):g}_{job_id}"


# ---------------------------------------------------------------------------
# SCAD - delegates straight to the validated reference generator
# ---------------------------------------------------------------------------


def _ruler(inputs, d):
    return fin_rulers.ruler_geometry("rear", inputs, d)[1]


def write_scad(path: Path, inputs: BackFinInputs, d: BackFinDerived) -> None:
    overrides = {key: getattr(inputs, key) for key in _BF_DEFAULTS}
    overrides.update({key: getattr(inputs, key) for key in _BF_TUNING})
    # Always pass the RESOLVED value (never None) so back_fin_generator's own
    # TB-07 derivation isn't re-run redundantly and can't disagree with d.
    overrides["shaft_hole_from_front"] = d.shaft_hole_from_front
    path.write_text(_bf_build_scad(overrides), encoding="utf-8")


# ---------------------------------------------------------------------------
# SVG
# ---------------------------------------------------------------------------

def _fin_top(d: BackFinDerived, x: float) -> float:
    """Fin top edge height at fin-local x: it follows the tilted panel plane
    (turtle_body v7.10.0 rf_fin_top_front() -> rf_fin_top_rear())."""
    return d.fin_top_front + (d.fin_top_rear - d.fin_top_front) * x / d.fin_width


def _fin_solar_slot(inputs: BackFinInputs, d: BackFinDerived):
    """The red-crossbar slot, cut down from the sloped top edge: (x0, x1, z0)."""
    x0 = d.fin_solar_notch_x0 - inputs.solar_slot_clearance / 2
    return x0, x0 + d.solar_slot_width, d.solar_meet_z - inputs.solar_slot_clearance / 2


def _fin_notches(inputs: BackFinInputs, d: BackFinDerived):
    """Shaft slots, then the solar slot as a rect up to its taller wall."""
    x0, x1, z0 = _fin_solar_slot(inputs, d)
    return [
        (0.0, d.upper_shaft_z0 - inputs.half_lap_clearance / 2, d.joint_meet_x + inputs.half_lap_clearance / 2, d.joint_slot_opening),
        (0.0, d.lower_shaft_z0 - inputs.half_lap_clearance / 2, d.joint_meet_x + inputs.half_lap_clearance / 2, d.joint_slot_opening),
        (x0, z0, x1 - x0, max(_fin_top(d, x0), _fin_top(d, x1)) - z0),
    ]


def _fin_solar_slot_poly(inputs, d):
    """Closed solar slot whose top follows the sloped fin edge exactly."""
    x0, x1, z0 = _fin_solar_slot(inputs, d)
    return [(x0, z0), (x1, z0), (x1, _fin_top(d, x1)), (x0, _fin_top(d, x0))]


def _fin_outline(d: BackFinDerived):
    return [(0, d.fin_diagonal_rise), (d.fin_diagonal_run, 0), (d.fin_width, 0),
            (d.fin_width, d.fin_top_rear), (0, d.fin_top_front)]


def _solar_cut_h(d: BackFinDerived) -> float:
    """Board height to saw: the top edge is then bevelled to the panel tilt,
    from this height on the high face down to H - rise on the low face
    (the front face before v7.13.0, the rear face since)."""
    return d.solar_holder_height + d.bevel_rise / 2


def _arc(cx, cy, r, a0, a1, n=8):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def _solar_outline(d: BackFinDerived):
    """The red crossbar's T face (turtle_body v7.10.2/v7.10.3 solar_panel_holder()):
    band 2t under the panel, stem 2t beside each slot wall, 45-degree band-end
    cuts, r = t/2 inside corners. y = 0 at the stem bottom."""
    L, f, r, c = d.solar_holder_length, d.stem_half, d.corner_r, d.end_cut
    zt, Ht = d.solar_holder_height - d.band_h, _solar_cut_h(d)
    m = L / 2
    pts = [(m - f, 0.0), (m + f, 0.0)]
    pts += _arc(m + f + r, zt - r, r, 180, 90)          # +X inside corner
    pts += [(L - c, zt), (L, zt + c), (L, Ht), (0.0, Ht), (0.0, zt + c), (c, zt)]
    pts += _arc(m - f - r, zt - r, r, 90, 0)            # -X inside corner
    return pts


def _solar_slot(inputs, d):
    w = d.solar_slot_width
    return ((d.solar_holder_length - w) / 2, 0.0, w, d.solar_slot_depth + inputs.solar_slot_clearance / 2)


def _solar_pilots(d: BackFinDerived):
    """Panel screw pilots as (x, y_bottom, y_top) marks: drilled DOWN from the
    top edge, square to the 15-degree bevel, 5 mm from each end."""
    m, Ht = d.solar_holder_length / 2, _solar_cut_h(d)
    depth = d.panel_pilot_depth * math.cos(math.radians(SOLAR_PANEL_TILT))
    return [(m + s * d.panel_hole_y, Ht - d.bevel_rise / 2 - depth, Ht) for s in (-1, 1)]


def _solar_notes(d: BackFinDerived, _tx=_EN):
    return [
        (_tx("Bevel the top edge {a} deg: {v}mm lower on the rear face.",
             a=f"{SOLAR_PANEL_TILT:g}", v=f"{d.bevel_rise:.1f}") if SOLAR_PANEL_SLOPE < 0 else
         _tx("Bevel the top edge {a} deg: {v}mm lower on the front face.",
             a=f"{SOLAR_PANEL_TILT:g}", v=f"{d.bevel_rise:.1f}")),
        _tx("Inside corners: drill {d} tangent to both edges, then saw.", d=f"⌀{2 * d.corner_r:g}"),
        _tx("2x {d} pilot DOWN from the top, {v}mm deep,", d=f"⌀{SOLAR_M3_PILOT_D:g}", v=f"{d.panel_pilot_depth:g}"),
        _tx("square to the bevel, {v}mm from each end.", v=f"{SOLAR_PANEL_HOLE_INSET:g}"),
        _tx("Panel: 2x M3 x {v} through its centre holes.", v=f"{d.panel_screw_len:g}"),
    ]


def write_svg(path: Path, inputs: BackFinInputs, d: BackFinDerived, *, full_set: bool = True) -> None:
    """Write a 1:1 SVG cutting file for the fin's 5 parts.

    full_set=True draws all physical quantities (Rear Fin x1, Bottle Holder
    Shaft x2, Solar Panel Holder x1 -- the T crossbar, turtle_body v7.10.3). full_set=False draws one of each,
    the shaft labeled "x2" - same convention as ecojoiner_6fc.write_svg().
    """
    margin = 10.0
    gap = 14.0
    width = margin * 2 + max(d.fin_width, d.shaft_length, d.solar_holder_length)

    def fin_group(y, name):
        out = f'  <g id="{name.lower().replace(" ", "_")}" transform="translate({margin:.3f} {y:.3f})">\n'
        out += f'<g transform="translate(0 {d.fin_height:.6f}) scale(1 -1)">\n'
        out += _polygon(_fin_outline(d))
        for nx, ny, nw, nh in _fin_notches(inputs, d)[:2]:
            out += _rect(nx, ny, nw, nh)
        out += _polygon(_fin_solar_slot_poly(inputs, d))
        out += fin_rulers.svg_paths("rear", inputs, d) + '</g>\n'
        out += _label(0, -3, name)
        out += "  </g>\n"
        return out

    def shaft_group(y, name):
        out = f'  <g id="{name.lower().replace(" ", "_")}" transform="translate({margin:.3f} {y:.3f})">\n'
        out += _rect(0, 0, d.shaft_length, inputs.shaft_width)
        for hu, hv in _shaft_holes(inputs, d):
            out += _circle(hu, hv, inputs.shaft_hole_diameter)
        out += _rect(d.shaft_notch_u0, d.shaft_notch_v0, d.shaft_notch_width, d.shaft_notch_height)
        out += _label(0, -3, name)
        out += "  </g>\n"
        return out

    def solar_group(y, name):
        out = f'  <g id="{name.lower().replace(" ", "_")}" transform="translate({margin:.3f} {y:.3f})">\n'
        # Drawn bottom-up (stem at the bottom, panel band on top).
        out += f'<g transform="translate(0 {_solar_cut_h(d):.6f}) scale(1 -1)">\n'
        out += _polygon(_solar_outline(d))
        out += _rect(*_solar_slot(inputs, d))
        for hx, y0, y1 in _solar_pilots(d):
            out += _rect(hx - SOLAR_M3_PILOT_D / 2, y0, SOLAR_M3_PILOT_D, y1 - y0, "mark")
        out += '</g>\n'
        out += _label(0, -3, name)
        out += _label(0, _solar_cut_h(d) + 6, " ".join(_solar_notes(d)[:3]))
        out += "  </g>\n"
        return out

    rows = []
    if full_set:
        rows.append((d.fin_height, lambda y: fin_group(y, "Rear Fin")))
        rows.append((inputs.shaft_width, lambda y: shaft_group(y, "Bottle Holder Shaft 1")))
        rows.append((inputs.shaft_width, lambda y: shaft_group(y, "Bottle Holder Shaft 2")))
        rows.append((_solar_cut_h(d) + 6, lambda y: solar_group(y, "Solar Panel Holder")))
    else:
        rows.append((d.fin_height, lambda y: fin_group(y, "Rear Fin")))
        rows.append((inputs.shaft_width, lambda y: shaft_group(y, "Bottle Holder Shaft x2")))
        rows.append((_solar_cut_h(d) + 6, lambda y: solar_group(y, "Solar Panel Holder")))

    height = margin + sum(h + gap for h, _ in rows)

    out = _svg_header(width, height, desc=f"Flatpack Ecojoiner Back Fin v{DESIGN_VERSION}, 1:1 millimetre geometry")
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

def write_dxf(path: Path, inputs: BackFinInputs, d: BackFinDerived, *, full_set: bool = True) -> None:
    """DXF equivalent of write_svg() - same row layout, DXF entities instead
    of SVG element strings. See ecojoiner_6fc.write_dxf() for the same pattern."""
    if ezdxf is None:
        raise RuntimeError("ezdxf is not installed. Install with: pip install ezdxf")

    doc = ezdxf.new(dxfversion="R2010")
    doc.units = ezdxf.units.MM
    _dxf_setup(doc)
    msp = doc.modelspace()

    margin = 10.0
    gap = 14.0

    def fin_group(y, name):
        out_points = [(x, y0 + y) for x, y0 in _fin_outline(d)]
        _dxf_polygon(msp, out_points, DXF_CUT_LAYER)
        for nx, ny, nw, nh in _fin_notches(inputs, d)[:2]:
            _dxf_rect(msp, nx, y + ny, nw, nh, DXF_CUT_LAYER)
        _dxf_polygon(msp, [(x, y + v) for x, v in _fin_solar_slot_poly(inputs, d)], DXF_CUT_LAYER)
        fin_rulers.draw_dxf(msp, "rear", inputs, d, offset_y=y)
        _dxf_label(msp, 0, y - 3, name)

    def shaft_group(y, name):
        _dxf_rect(msp, 0, y, d.shaft_length, inputs.shaft_width, DXF_CUT_LAYER)
        for hu, hv in _shaft_holes(inputs, d):
            _dxf_circle(msp, hu, y + hv, inputs.shaft_hole_diameter, DXF_CUT_LAYER)
        _dxf_rect(msp, d.shaft_notch_u0, y + d.shaft_notch_v0, d.shaft_notch_width, d.shaft_notch_height, DXF_CUT_LAYER)
        _dxf_label(msp, 0, y - 3, name)

    def solar_group(y, name):
        _dxf_polygon(msp, [(x, y + v) for x, v in _solar_outline(d)], DXF_CUT_LAYER)
        sx, sy, sw, sh = _solar_slot(inputs, d)
        _dxf_rect(msp, sx, y + sy, sw, sh, DXF_CUT_LAYER)
        for hx, y0, y1 in _solar_pilots(d):
            _dxf_rect(msp, hx - SOLAR_M3_PILOT_D / 2, y + y0, SOLAR_M3_PILOT_D, y1 - y0, DXF_MARK_LAYER)
        _dxf_label(msp, 0, y - 3, name)
        _dxf_label(msp, 0, y + _solar_cut_h(d) + 3, " ".join(_solar_notes(d)[:3]))

    rows = []
    if full_set:
        rows.append((d.fin_height, lambda y: fin_group(y, "Rear Fin")))
        rows.append((inputs.shaft_width, lambda y: shaft_group(y, "Bottle Holder Shaft 1")))
        rows.append((inputs.shaft_width, lambda y: shaft_group(y, "Bottle Holder Shaft 2")))
        rows.append((_solar_cut_h(d) + 6, lambda y: solar_group(y, "Solar Panel Holder")))
    else:
        rows.append((d.fin_height, lambda y: fin_group(y, "Rear Fin")))
        rows.append((inputs.shaft_width, lambda y: shaft_group(y, "Bottle Holder Shaft x2")))
        rows.append((_solar_cut_h(d) + 6, lambda y: solar_group(y, "Solar Panel Holder")))

    y = margin
    for row_h, draw in rows:
        draw(y)
        y += row_h + gap

    doc.saveas(str(path))


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------

def _fin_edges_with_gaps(inputs: BackFinInputs, d: BackFinDerived):
    notches = list(_fin_notches(inputs, d))
    left_gaps = [_rect_open(*notches[i], "left")[1] for i in (0, 1)]
    x0, x1, _ = _fin_solar_slot(inputs, d)
    top_gaps = [((x1, _fin_top(d, x1)), (x0, _fin_top(d, x0)))]
    p0, p1, p2, p3, p4 = _fin_outline(d)
    return [(p0, p1, []), (p1, p2, []), (p2, p3, []), (p3, p4, top_gaps), (p4, p0, left_gaps)]


def _fin_solar_walls(inputs, d):
    x0, x1, z0 = _fin_solar_slot(inputs, d)
    return [(x0, _fin_top(d, x0)), (x0, z0), (x1, z0), (x1, _fin_top(d, x1))]


def _solar_edges_with_gaps(inputs: BackFinInputs, d: BackFinDerived):
    """The T outline as edges; the slot breaks through the stem's bottom edge."""
    pts = _solar_outline(d)
    gap = _rect_open(*_solar_slot(inputs, d), "bottom")[1]
    return [(pts[i], pts[(i + 1) % len(pts)], [gap] if i == 0 else []) for i in range(len(pts))]


# ---------------------------------------------------------------------------
# PDF dimension callouts for slots, cuts and hole positions
#
# The width/height dimension lines already drawn for each part only cover
# the part's own outer footprint - a carpenter still needs the slot depths,
# the hole's diameter and its position, and the chamfer size to actually cut
# the joints. Each function below returns (dims, labels) in the part's own
# local (pre-rotation) coordinates: `dims` are (p1, p2, text, kwargs) fed to
# _draw_dimension_line() (kwargs may include ext1/ext2 witness points,
# rotate_label, label_side), `labels` are (point, text) pairs drawn as plain
# centered text (e.g. a hole's diameter, written on the hole itself).
# ---------------------------------------------------------------------------

def _shaft_annotations(inputs: BackFinInputs, d: BackFinDerived, _tx=_EN):
    hole_x = d.shaft_hole_from_front
    lock_x = d.shaft_lock_hole_from_front
    hole_y = inputs.shaft_width / 2
    n_u0 = d.shaft_notch_u0
    n_w = d.shaft_notch_width
    n_h = d.shaft_notch_height
    n_v0 = d.shaft_notch_v0
    dims = [
        # Clamp + collar-lock hole positions, measured from the shaft's front edge.
        (
            (0, inputs.shaft_width + 14), (hole_x, inputs.shaft_width + 14),
            f"{_ceil_mm(hole_x)}mm",
            {"ext1": (0, inputs.shaft_width), "ext2": (hole_x, inputs.shaft_width), "rotate_label": True},
        ),
        (
            (0, inputs.shaft_width + 6), (lock_x, inputs.shaft_width + 6),
            f"{_ceil_mm(lock_x)}mm",
            {"ext1": (0, inputs.shaft_width), "ext2": (lock_x, inputs.shaft_width), "rotate_label": True},
        ),
        # How far the rear half-lap notch reaches in from the back edge.
        (
            (n_u0, -6), (d.shaft_length, -6),
            _tx("{v}mm deep", v=_ceil_mm(n_w)), {"ext1": (n_u0, 0), "ext2": (d.shaft_length, 0)},
        ),
        # Both holes are centred across the shaft's width.
        (
            (hole_x + 10, 0), (hole_x + 10, hole_y),
            f"{_ceil_mm(hole_y)}mm",
            {"ext1": (hole_x, 0), "ext2": (hole_x, hole_y)},
        ),
    ]
    # Hole size written BESIDE each hole (not on it), with the ⌀ symbol
    # (drawn in the symbol font; the body font has no ⌀ glyph).
    side = inputs.shaft_hole_diameter / 2 + 12
    hole_text = f"⌀{_ceil_mm(inputs.shaft_hole_diameter)}"
    labels = [
        ((hole_x, hole_y - side), _tx("clamp {d}", d=hole_text)),
        ((lock_x, hole_y - side), _tx("lock {d}", d=hole_text)),
        ((n_u0 + n_w / 2, n_v0 + n_h / 2), _tx("{v}mm wide", v=_ceil_mm(n_h))),
    ]
    return dims, labels


def _fin_annotations(inputs: BackFinInputs, d: BackFinDerived, _tx=_EN):
    upper, lower, solar = _fin_notches(inputs, d)
    dims = []
    labels = []

    # --- The two shaft slots, cut in from the fin's front (left) edge ---
    # Existing callout: how deep each slot reaches into the fin.
    for nx, ny, nw, nh in (upper, lower):
        dims.append((
            (nx, ny - 6), (nx + nw, ny - 6),
            _tx("{v}mm deep", v=_ceil_mm(nw)), {"ext1": (nx, ny), "ext2": (nx + nw, ny)},
        ))
        # The slot's opening (the "slot space") written on the slot itself.
        labels.append(((nx + nw / 2, ny + nh / 2), _tx("{v}mm wide", v=_ceil_mm(nh))))

    # --- Bottom corner diagonal cut ---
    # Where the diagonal meets the bottom edge, measured on to the fin's
    # rear (right) edge - the flat run a carpenter cuts after the angled
    # cut, not the angled cut's own length.
    dims.append((
        (d.fin_diagonal_run, -8), (d.fin_width, -8),
        f"{_ceil_mm(d.fin_width - d.fin_diagonal_run)}mm",
        {"ext1": (d.fin_diagonal_run, 0), "ext2": (d.fin_width, 0)},
    ))

    # Where those slots sit down the front edge: both measured from the
    # fin's top edge (a clean reference edge, unlike the diagonal-cut bottom
    # corner) down to the *top* of each slot (not its centreline - the top
    # edge is the reference a carpenter actually marks from). Two parallel
    # dimensions off the same datum rather than a chain, so no arrowheads
    # collide. Drawn just inboard of the slot ends so the witness lines
    # clear the overall-height dimension on the far left of the part.
    slot_end = max(upper[0] + upper[2], lower[0] + lower[2])
    lower_top = lower[1] + lower[3]
    upper_top = upper[1] + upper[3]
    # The top edge slopes (panel tilt), so slot heights are measured down
    # from the FRONT top corner, the edge the slots are cut in from.
    top0 = d.fin_top_front
    dims.append((
        (-14, upper_top), (-14, top0),
        f"{_ceil_mm(top0 - upper_top)}mm",
        {"ext1": (0, upper_top), "ext2": (0, top0), "rotate_label": True, "label_side": "left"},
    ))
    # x offset kept clear of the solar slot's own "mm deep" dimension line
    # (anchored at solar_dim_x below) - both are long vertical lines running
    # up to fin_height, and if they land within a label-width of each other
    # the solar slot's rotated label gets struck through by this line.
    solar_dim_x = d.fin_width + 36  # third external dimension, clear of ruler labels
    lower_dim_x = d.fin_width + 22  # outside the engraving column
    dims.append((
        (-24, lower_top), (-24, top0),
        f"{_ceil_mm(top0 - lower_top)}mm",
        {"ext1": (0, lower_top), "ext2": (0, top0), "rotate_label": True, "label_side": "left"},
    ))
    # Fin top: front and rear heights (the cut follows the tilted panel).
    dims.append((
        (d.fin_width + 8, 0), (d.fin_width + 8, d.fin_top_rear),
        f"{_ceil_mm(d.fin_top_rear)}mm",
        {"ext1": (d.fin_width, 0), "ext2": (d.fin_width, d.fin_top_rear), "rotate_label": True},
    ))
    if d.fin_top_front > d.fin_top_rear:
        # the front is the taller edge (rear-low panel, v7.13.0): give its
        # height too, outside the two slot dimensions on the left
        dims.append((
            (-34, 0), (-34, d.fin_top_front),
            f"{_ceil_mm(d.fin_top_front)}mm",
            {"ext1": (0, 0), "ext2": (0, d.fin_top_front), "rotate_label": True, "label_side": "left"},
        ))
    labels.append(((d.fin_width / 2, _fin_top(d, d.fin_width / 2) - 8),
                   _tx("top slopes {a} deg", a=f"{SOLAR_PANEL_TILT:g}")))

    # --- Solar-panel-holder slot, cut in from the fin's top edge ---
    nx, ny, nw, nh = solar
    # How far down into the fin it reaches - dimensioned on the slot's left,
    # into solid material, to keep clear of the crowded rear corner.
    dims.append((
        (solar_dim_x, ny), (solar_dim_x, ny + nh),
        _tx("{v}mm deep", v=_ceil_mm(nh)),
        {"ext1": (nx, ny), "ext2": (nx, ny + nh), "rotate_label": True},
    ))
    # Where it sits along the top edge: distance in from the fin's rear
    # (right) edge.
    dims.append((
        (nx, ny - 10), (d.fin_width, ny - 10),
        _tx("{v}mm from rear", v=_ceil_mm(d.fin_width - nx)),
        {"ext1": (nx, ny), "ext2": (d.fin_width, ny)},
    ))
    # The slot's own width, on the slot itself.
    labels.append(((nx + nw / 2, ny + nh / 2), f"{_ceil_mm(nw)}mm"))

    return dims, labels


def _solar_annotations(inputs: BackFinInputs, d: BackFinDerived, _tx=_EN):
    nx, _, nw, nh = _solar_slot(inputs, d)
    L, f = d.solar_holder_length, d.stem_half
    zt, Ht = d.solar_holder_height - d.band_h, _solar_cut_h(d)
    m = L / 2
    dims = [
        # Slot depth, up from the stem's bottom edge.
        ((nx + nw + 4, 0), (nx + nw + 4, nh), _tx("{v}mm deep", v=_ceil_mm(nh)),
         {"ext1": (nx + nw, 0), "ext2": (nx + nw, nh), "rotate_label": True}),
        # Stem width (centred).
        ((m - f, -7), (m + f, -7), f"{_ceil_mm(2 * f)}mm", {"ext1": (m - f, 0), "ext2": (m + f, 0)}),
        # Band depth under the panel, down from the top.
        ((m + f + 14, zt), (m + f + 14, Ht), f"{_ceil_mm(Ht - zt)}mm", {"rotate_label": True}),
        # 45-degree band-end cut, along the band underside.
        ((L - d.end_cut, zt - 6), (L, zt - 6), f"{_ceil_mm(d.end_cut)}mm",
         {"ext1": (L - d.end_cut, zt), "ext2": (L, zt)}),
    ]
    labels = [((nx + nw / 2, min(nh, 14) / 2), _tx("{v}mm wide", v=_ceil_mm(nw)))]
    hidden = [((hx, y0), (hx, y1)) for hx, y0, y1 in _solar_pilots(d)]
    return dims, labels, hidden, _solar_notes(d, _tx)


def _draw_solar_side_view(c, inputs: BackFinInputs, d: BackFinDerived, x0: float, col_w: float,
                          top_y: float, bottom_y: float, title_font: str, body_font: str, _tx=_EN) -> None:
    """End-on (side) view of the red T crossbar: the board thickness t across,
    its height up, and the top surface cut at the panel tilt (turtle_body
    p_solar_panel_tilt(), 15 deg) -- t * tan(tilt) lower on the low face: the
    rear face since v7.13.0 (p_solar_panel_tilt_dir()), the front before. The panel is drawn as a short stub resting on the cut, and one M3
    pilot dashed, square to the cut and crossing the board centre at
    mid-depth (rf_panel_pilot_drift()). Drawn at its own, larger scale than
    the parts above so the bevel reads; it is a detail, not a cut shape."""
    t, H, Ht, rise = inputs.wood_thickness, d.solar_holder_height, _solar_cut_h(d), d.bevel_rise
    th = math.radians(SOLAR_PANEL_SLOPE)            # signed: + rises toward the rear
    rear_low = SOLAR_PANEL_SLOPE < 0
    pt = inputs.solar_panel_thickness
    stub = 1.5 * t                                   # panel stub, each side of the centre, along the cut
    lift = 4.0                                       # panel drawn lifted off the cut (exploded) so the cut shows

    def on_plane(u, v=0.0):                          # u along the cut (rear +), v up its normal
        return (u * math.cos(th) - v * math.sin(th), H + u * math.sin(th) + v * math.cos(th))

    xs = [on_plane(u, v)[0] for u in (-stub, stub) for v in (lift, lift + pt)] + [-t / 2, t / 2]
    ys = [on_plane(u, v)[1] for u in (-stub, stub) for v in (lift, lift + pt)] + [0.0]
    w_mm, h_mm = max(xs) - min(xs), max(ys) - min(ys)

    title_h, below_h = 22, 52                        # title above; dims + caption below
    s = min((col_w - 90) / w_mm, (top_y - bottom_y - title_h - below_h) / h_mm, 3.0)
    ox = x0 + col_w / 2 - (min(xs) + w_mm / 2) * s   # x = 0 is the board centre
    oy = top_y - title_h - max(ys) * s

    def P(p):
        return ox + p[0] * s, oy + p[1] * s

    c.setFont(title_font, 9)
    c.setFillColor(colors.HexColor("#222222"))
    c.drawString(x0 + 4, top_y - 10, _tx("Solar Panel Holder - side view"))

    # The board, end on.
    hf, hr = H - t / 2 * math.tan(th), H + t / 2 * math.tan(th)   # front / rear face tops
    profile = [(-t / 2, 0.0), (t / 2, 0.0), (t / 2, hr), (-t / 2, hf)]
    c.setStrokeColor(colors.HexColor("#333333"))
    c.setLineWidth(0.8)
    path = c.beginPath()
    path.moveTo(*P(profile[0]))
    for q in profile[1:]:
        path.lineTo(*P(q))
    path.close()
    c.drawPath(path, stroke=1, fill=0)

    # Panel stub, lifted off the cut (grey; dashed ends = it continues).
    c.setStrokeColor(colors.HexColor("#999999"))
    c.setLineWidth(0.5)
    for v in (lift, lift + pt):
        c.line(*P(on_plane(-stub, v)), *P(on_plane(stub, v)))
    c.setDash(1.5, 1.5)
    for u in (-stub, stub):
        c.line(*P(on_plane(u, lift)), *P(on_plane(u, lift + pt)))
    c.setDash()

    # One M3 pilot, square to the cut, crossing the centre at mid-depth.
    a = (-d.panel_pilot_drift / 2, H - d.panel_pilot_drift / 2 * math.tan(th))
    b = (a[0] + d.panel_pilot_depth * math.sin(th), a[1] - d.panel_pilot_depth * math.cos(th))
    c.setStrokeColor(colors.HexColor("#777777"))
    c.setDash(2, 1.5)
    c.line(*P(a), *P(b))
    c.setDash()

    # Tilt angle: horizontal reference off the LOW top corner + arc, opening
    # toward the board (rightward from the front corner, leftward from the rear).
    lx = t / 2 if rear_low else -t / 2
    fx, fy = P((lx, Ht - rise))
    r = t * s * 0.8
    sgn = -1 if rear_low else 1
    c.setStrokeColor(colors.HexColor("#bbbbbb"))
    c.setLineWidth(0.3)
    c.line(fx, fy, fx + sgn * t * s, fy)
    c.setStrokeColor(colors.HexColor("#777777"))
    c.setLineWidth(0.5)
    if rear_low:
        c.arc(fx - r, fy - r, fx + r, fy + r, 180 - SOLAR_PANEL_TILT, SOLAR_PANEL_TILT)
    else:
        c.arc(fx - r, fy - r, fx + r, fy + r, 0, SOLAR_PANEL_TILT)
    c.setFont(body_font, 6.5)
    c.setFillColor(colors.HexColor("#333333"))
    if rear_low:
        c.drawString(fx + 14, fy - 10, f"{SOLAR_PANEL_TILT:g}°")
    else:
        c.drawRightString(fx - 14, fy - 10, f"{SOLAR_PANEL_TILT:g}°")

    # Heights: front face on the left, rear face on the right; the rise,
    # dimensioned on the high face's side.
    x_l, x_r = P((-t / 2, 0))[0], P((t / 2, 0))[0]
    y0 = P((0, 0))[1]
    yl, yr = P((-t / 2, hf))[1], P((t / 2, hr))[1]
    _draw_dimension_line(c, x_l - 10, y0, x_l - 10, yl, f"{_ceil_mm(hf)}mm", font=body_font, size=5.5,
                         label_side="left", ext1=(x_l, y0), ext2=(x_l, yl))
    _draw_dimension_line(c, x_r + 10, y0, x_r + 10, yr, f"{_ceil_mm(hr)}mm", font=body_font, size=5.5,
                         ext1=(x_r, y0), ext2=(x_r, yr))
    y_lo, y_hi = min(yl, yr), max(yl, yr)
    if rear_low:
        _draw_dimension_line(c, x_l - 30, y_lo, x_l - 30, y_hi, f"{rise:.1f}mm", font=body_font, size=5.5,
                             label_side="left", ext1=(x_r, y_lo), ext2=(x_l, y_hi))
    else:
        _draw_dimension_line(c, x_r + 30, y_lo, x_r + 30, y_hi, f"{rise:.1f}mm", font=body_font, size=5.5,
                             ext1=(x_l, y_lo), ext2=(x_r, y_hi))
    # Board thickness.
    _draw_dimension_line(c, x_l, y0 - 10, x_r, y0 - 10, f"{_ceil_mm(t)}mm", font=body_font, size=5.5, offset=-12,
                         ext1=(x_l, y0), ext2=(x_r, y0))
    c.setFont(body_font, 5.5)
    c.setFillColor(colors.HexColor("#555555"))
    c.drawRightString(x_l - 14, y0 + 3, _tx("front"))
    c.drawString(x_r + 14, y0 + 3, _tx("rear"))
    pr = P(on_plane(stub, lift + pt))
    c.drawString(pr[0] + 3, pr[1] - 2, _tx("panel {v}mm", v=f"{pt:g}"))

    cy = y0 - 34
    for line in (_tx("Top surface cut at {a} deg so the panel sits flat on it,", a=f"{SOLAR_PANEL_TILT:g}"),
                 (_tx("low on the rear face, away from the body. Pilots run square to it.") if rear_low
                  else _tx("low on the front (body) face. Pilots run square to it."))):
        c.drawString(x0 + 4, cy, line)
        cy -= 6.5


def write_pdf(path: Path, inputs: BackFinInputs, d: BackFinDerived, *, font_dir: Optional[Path] = None) -> None:
    """One-page Letter portrait carpenter reference for the fin's 5 parts.

    The Bottle Holder Shaft and Solar Panel Holder are long, thin parts, so
    they're rotated 90 degrees for this reference drawing (their SVG/DXF
    exports are unrotated) to make use of the page's full vertical space.
    All three parts share one scale so they stay size-comparable to each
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
    c.setTitle(_tx("Flatpack Back Fin v{version}", version=DESIGN_VERSION))

    margin = 28
    title_y = page_h - 34
    c.setFont(title_font, 20)
    c.setFillColor(colors.HexColor("#111111"))
    c.drawString(margin, title_y, _tx("Flatpack Back Fin v{version}", version=DESIGN_VERSION))
    c.setFont(body_font, 9)
    c.setFillColor(colors.HexColor("#555555"))
    c.drawString(margin, title_y - 16, _tx("Reference sheet only - the SVG/DXF exports are the 1:1 cut files."))

    # Drawing area: 3 columns sharing the page's full width, each part
    # scaled identically (see the shared `scale` computed below) so the
    # parts stay size-comparable to each other. Diagrams hang from a
    # shared top line rather than a shared baseline, since the smallest
    # part (the solar panel holder, rightmost) then leaves open space at
    # the bottom of its own column for the input/derived-dimension boxes.
    # No ruler on the reference sheet (the engraving stays in the SVG/DXF/SCAD
    # exports); it only cluttered the fin drawing.

    draw_left = margin
    draw_right = page_w - margin
    draw_top = title_y - 44
    draw_bottom = 40
    diagram_top = draw_top - 20
    dim_line_reserve = 26  # room below each shape for its width dimension line
    avail_h = diagram_top - draw_bottom - dim_line_reserve

    # Column padding: fixed space reserved to the left of each drawing (for
    # its vertical dimension line + label) and a small gap to the right,
    # before the next column starts.
    col_left_pad = 40
    col_right_pad = 34  # room for fin dimensions outside the ruler column
    col_gap = 16

    shaft_dims, shaft_labels = _shaft_annotations(inputs, d, _tx)
    fin_dims, fin_labels = _fin_annotations(inputs, d, _tx)
    solar_dims, solar_labels, solar_hidden, solar_notes = _solar_annotations(inputs, d, _tx)

    parts_raw = [
        {
            "name": _tx("Bottle Holder Shaft (x2)"),
            "w_mm": d.shaft_length,
            "h_mm": inputs.shaft_width,
            "rotate": True,
            "edges": _rect_edges_with_gaps(
                0, 0, d.shaft_length, inputs.shaft_width,
                {"right": [(d.shaft_notch_u0, d.shaft_notch_v0, d.shaft_notch_width, d.shaft_notch_height)]},
            ),
            "notches": [
                _rect_open(d.shaft_notch_u0, d.shaft_notch_v0, d.shaft_notch_width, d.shaft_notch_height, "right")[0],
            ],
            "circles": [(hu, hv, inputs.shaft_hole_diameter) for hu, hv in _shaft_holes(inputs, d)],
            "dims": shaft_dims,
            "labels": shaft_labels,
        },
        {
            "name": _tx("Rear Fin"),
            "w_mm": d.fin_width,
            "h_mm": d.fin_height,
            "rotate": False,
            "edges": _fin_edges_with_gaps(inputs, d),
            "notches": [
                _rect_open(nx, ny, nw, nh, "left")[0]
                for nx, ny, nw, nh in _fin_notches(inputs, d)[:2]
            ] + [_fin_solar_walls(inputs, d)],
            "circles": [],
            "dims": fin_dims,
            "labels": fin_labels,
        },
        {
            "name": _tx("Solar Panel Holder"),
            "w_mm": d.solar_holder_length,
            "h_mm": _solar_cut_h(d),
            "rotate": True,
            "edges": _solar_edges_with_gaps(inputs, d),
            "notches": [_rect_open(*_solar_slot(inputs, d), "bottom")[0]],
            "circles": [],
            "hidden": solar_hidden,
            "notes": solar_notes,
            "dims": solar_dims,
            "labels": solar_labels,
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
            "hidden": [(r(p1), r(p2)) for p1, p2 in part.get("hidden", [])],
            "dims": [r_dim(p1, p2, text, kwargs) for p1, p2, text, kwargs in part["dims"]],
            "labels": [(r(p), text) for p, text in part["labels"]],
        }

    parts = [prepare(p) for p in parts_raw]

    # Columns: a part flagged "stack" shares the previous part's column and
    # hangs below it (the two solar holders, v7.3.0). The input/derived boxes
    # sit in the fin's column, under the fin, which leaves room for both.
    columns: List[List[dict]] = []
    for part in parts:
        if part.get("stack") and columns:
            columns[-1].append(part)
        else:
            columns.append([part])
    stack_gap = 34          # below one part's width dimension, above the next title
    notes_h = 7 * 6.5       # room for a stacked part's notes lines

    def col_h_needed(col, sc):
        h = sum(p["eff_h"] for p in col) * sc
        h += (len(col) - 1) * (stack_gap + dim_line_reserve + 20)
        h += sum(len(p.get("notes", [])) for p in col) * 6.5
        return h

    # Scale: the tallest column fills the available height (the shaft, in
    # practice); a proportional-shrink fallback guards page width.
    scale = min(
        (avail_h - (col_h_needed(col, 0))) / sum(p["eff_h"] for p in col)
        for col in columns
    )
    n_cols = len(columns)
    fixed_overhead = n_cols * (col_left_pad + col_right_pad) + (n_cols - 1) * col_gap
    avail_total_w = draw_right - draw_left
    if sum(max(p["eff_w"] for p in col) for col in columns) * scale + fixed_overhead > avail_total_w:
        scale = (avail_total_w - fixed_overhead) / sum(max(p["eff_w"] for p in col) for col in columns)

    fin_col = None
    solar_col = None
    cursor = draw_left
    for col in columns:
        cx0 = cursor
        ox = cx0 + col_left_pad
        col_w = max(p["eff_w"] for p in col) * scale + col_left_pad + col_right_pad
        top = draw_top
        for part in col:
            oy = top - 20 - part["eff_h"] * scale

            c.setFont(title_font, 9)
            c.setFillColor(colors.HexColor("#222222"))
            c.drawString(ox, top - 10, part["name"])

            _draw_edges(c, part["edges"], ox, oy, scale, stroke_color=colors.HexColor("#333333"), line_width=0.8)

            for wall in part["notches"]:
                _draw_open_path(c, wall, ox, oy, scale, stroke_color=colors.HexColor("#999999"), line_width=0.5)
            for cx, cy, dia in part["circles"]:
                r = (dia / 2) * scale
                c.setStrokeColor(colors.HexColor("#999999"))
                c.setLineWidth(0.5)
                c.circle(ox + cx * scale, oy + cy * scale, r, stroke=1, fill=0)
            # Hidden (edge-drilled) holes: dashed.
            if part.get("hidden"):
                c.setStrokeColor(colors.HexColor("#777777"))
                c.setLineWidth(0.5)
                c.setDash(2, 1.5)
                for (x1, y1), (x2, y2) in part["hidden"]:
                    c.line(ox + x1 * scale, oy + y1 * scale, ox + x2 * scale, oy + y2 * scale)
                c.setDash()

            # Overall width: label BELOW its line (offset), so it can't collide
            # with a part's own bottom-edge callout just above (e.g. the fin's
            # flat-run dimension).
            _draw_dimension_line(
                c, ox, oy - 16, ox + part["eff_w"] * scale, oy - 16,
                f"{_ceil_mm(part['eff_w'])}mm", font=body_font, size=6.5, offset=-15,
            )
            _draw_dimension_line(
                c, ox - 10, oy, ox - 10, oy + part["eff_h"] * scale,
                f"{_ceil_mm(part['eff_h'])}mm", font=body_font, size=6.5, label_side="left",
            )

            # Slot/cut/hole callouts - see the _*_annotations() helpers.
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

            ny = oy - dim_line_reserve - 14
            for line in part.get("notes", []):
                c.setFont(symbol_font if "⌀" in line else body_font, 5.5)
                c.setFillColor(colors.HexColor("#333333"))
                c.drawString(cx0 + 4, ny, line)
                ny -= 6.5

            if part["name"] == _tx("Rear Fin"):
                fin_col = (cx0, col_w, oy)
            if part["name"] == _tx("Solar Panel Holder"):
                solar_col = (cx0, col_w, ny)
            top = (ny if part.get("notes") else oy - dim_line_reserve) - stack_gap + 20

        cursor += col_w + col_gap

    # Side view of the solar panel holder (its 15-degree top cut), in the
    # free space under its face view and notes.
    if solar_col is not None:
        sx0, scol_w, s_top = solar_col
        _draw_solar_side_view(c, inputs, d, sx0, scol_w, s_top - 14, draw_bottom, title_font, body_font, _tx)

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
        _tx("Fin: {w} x {h}mm", w=_ceil_mm(d.fin_width), h=_ceil_mm(d.fin_height)),
        _tx("Shaft length: {v}mm", v=_ceil_mm(d.shaft_length)),
        _tx("Joint slot opening: {v}mm", v=_ceil_mm(d.joint_slot_opening)),
        _tx("Solar slot width: {v}mm", v=_ceil_mm(d.solar_slot_width)),
        f"Panel: {_ceil_mm(inputs.solar_panel_width)} x {_ceil_mm(inputs.solar_panel_height)} x {_ceil_mm(inputs.solar_panel_thickness)}mm",
        _tx("Clamp hole from front: {v}mm", v=_ceil_mm(d.shaft_hole_from_front)),
        _tx("Collar lock from front: {v}mm", v=_ceil_mm(d.shaft_lock_hole_from_front)),
        _tx("Fin top: {a} -> {b}mm (panel tilt {t} deg)", a=_ceil_mm(d.fin_top_front), b=_ceil_mm(d.fin_top_rear), t=f"{SOLAR_PANEL_TILT:g}"),
    ]
    # Boxes under the rear fin, in its column; stacked if there is height,
    # otherwise side by side.
    box_gap = 8
    fx0, fcol_w, fin_oy = fin_col
    room = fin_oy - 40 - draw_bottom
    box_w = fcol_w - 8
    box_h = min(92, (room - box_gap) / 2)
    box_x = fx0 + 4
    derived_box_y = draw_bottom
    input_box_y = derived_box_y + box_h + box_gap
    _rounded_rect_text(c, box_x, input_box_y, box_w, box_h, _tx("Input variables"), input_lines, title_font, body_font)
    _rounded_rect_text(c, box_x, derived_box_y, box_w, box_h, _tx("Derived dimensions"), derived_lines, title_font, body_font)

    c.setFont(body_font, 6)
    c.setFillColor(colors.HexColor("#555555"))
    c.drawString(margin, 16, _tx("CERN-OHL-S-2.0. Design version {version}. https://hopeturtles.org/turtles/generate", version=DESIGN_VERSION))

    c.showPage()
    c.save()


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------

def generate(
    inputs: BackFinInputs,
    output_root: Path,
    public_url_prefix: str = "/ecojoiner_exports",
    font_dir: Optional[Path] = None,
    dry_run: bool = False,
) -> Dict[str, object]:
    """Validate inputs and write requested export files. Mirrors
    ecojoiner_6fc.generate()'s contract exactly (same manifest shape, same
    dry-run/file-writing/job-folder behavior)."""

    errors = validate_inputs(inputs)
    if errors:
        return {"ok": False, "errors": errors}

    d = derive_dimensions(inputs)
    slug = make_job_slug(inputs, d)

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "object_type": "fin",
            "design_version": DESIGN_VERSION,
            "license": LICENSE_ID,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "job_slug": slug,
            "inputs": asdict(inputs),
            "derived": {**asdict(d), "ruler": _ruler(inputs, d)},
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

    if "dxf" in inputs.formats:
        p = job_dir / f"{slug}_fin_face_b_engrave_1to1.dxf"
        fin_rulers.write_opposite_dxf(p, "rear", inputs, d)
        files.append(GeneratedFile("dxf", "Fin face B engraving only: flip about X=0, do not auto-centre", str(p), f"{public_url_prefix}/{slug}/{p.name}"))

    if "pdf" in inputs.formats:
        pdf_path = job_dir / f"{slug}_carpenter_sheet.pdf"
        write_pdf(pdf_path, inputs, d, font_dir=font_dir)
        files.append(GeneratedFile("pdf", "Letter PDF carpenter sheet", str(pdf_path), f"{public_url_prefix}/{slug}/{pdf_path.name}"))

    manifest = {
        "ok": True,
        "object_type": "fin",
        "design_version": DESIGN_VERSION,
        "license": LICENSE_ID,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "job_slug": slug,
        "inputs": asdict(inputs),
        "derived": {**asdict(d), "ruler": _ruler(inputs, d)},
        "files": [asdict(f) for f in files],
    }

    manifest_path = job_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path)
    manifest["manifest_url"] = f"{public_url_prefix}/{slug}/manifest.json"

    return manifest
