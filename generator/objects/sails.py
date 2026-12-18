"""Sail apparatus object -- the cage-less sail frame of Turtle v1.2.

turtle_body v8.0.0 (Turtle v1.2, synced 2026-12-10) retired the rotating
control cage. The wooden frame now rides on the axle:

  * a crossbar CONNECTOR on top, screwed to a bought flange coupling that
    grips the 100 mm axle just above the master control cap;
  * two crossbar HALVES under it, beside the cap disk (the layers are swapped
    from v1.1), running out to the tips;
  * two SAIL BATTENS, half-lapped with both crossbar layers at the top and
    with the bottom rail near their foot;
  * two BOTTOM RAILS from the printed Hugger ring out to the tips (the Hugger
    hangs under them and keeps the frame centred on the PVC pipe);
  * two 45 degree BRACES from the rail top to the batten's outer face;
  * screw eyes in the rail and half end faces, tied with a cord.

The non-sail battens, C end pieces and joint strengtheners of v1.1 are gone,
and so are the batten height and cage-hole inputs: the batten is as tall as
the frame needs, which follows the bottle (its foot is level with the Hugger,
3 mm above the Ecojoiner). Every joint is M3.

The .scad output comes from generator/generate_sails.py (build_scad()), which
writes turtle_body's own vendored bundle with the builder's dimensions. This
module adds the JSON-manifest/job-folder contract plus the SVG/DXF/PDF
carpenter files for the 5 wooden part shapes. The sail membrane is soft goods
(objects/sail_cutout.py draws it); it is not on these sheets.

Upstream contract: every constant below mirrors a ``p_*()`` function in
turtle_body/lib/params.scad (named in the comments), and derive_dimensions()
mirrors lib/sail_frame.scad + lib/hugger.scad. check_params_sync.py compares
the default derived values with the vendored params.json. Do not change a value
here without checking upstream first -- see CLAUDE.md "Turtle Generator".
"""
from __future__ import annotations

import json
import math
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
    _dxf_polygon,
    _dxf_circle,
    _dxf_label,
    _register_fonts,
    _draw_dimension_line,
    _rounded_rect_text,
    _rot_point,
    _rect_open,
    _draw_edges,
    _draw_open_path,
    colors,
    landscape,
    letter,
    canvas,
    ezdxf,
)
from pdf_i18n import pdf_lang, title_font_for, translator
_EN = lambda s, **k: s.format(**k) if k else s  # English, for non-PDF callers
import generate_sails as _sails

OBJECT_TYPE = "sails"

SUPPORTED_FORMATS: Tuple[str, ...] = ("scad", "svg", "dxf", "pdf")

# Counted from lib/sail_frame.scad's native_group(). Keep equal to
# PART_QUANTITIES_BY_TYPE['sails'] in utils/ecojoinerGenerator.js.
PART_QUANTITIES = {
    "Top Sail Bar Half": 2,
    "Sail Crossbar Connector": 1,
    "Sail Batten": 2,
    "Bottom Sail Bar": 2,
    "Brace": 2,
}

# Form-driven inputs.                       upstream (turtle_body/lib/params.scad)
DEFAULTS = {
    "wood_thickness": 12.0,               # p_wood_t()
    "bottle_diameter": 84.0,              # p_bottle_d()
    "bottle_height": 305.0,               # p_bottle_h()
    "cap_diameter": 31.0,                 # p_bottle_cap_d()
    "cap_height": 17.0,                   # p_bottle_cap_h()
    "collar_diameter": 34.0,              # p_collar_d()
    "top_dome_height": 62.0,              # p_top_dome_h() (form's "top tapper")
    "bottom_dome_height": 25.0,           # p_bottom_dome_h() (form's "bottom tapper")
}

# ---------------------------------------------------------------------------
# Fixed constants mirrored from lib/params.scad. None are form inputs.
# ---------------------------------------------------------------------------
TOP_BAR_WIDTH = 22.0                  # p_top_crossbar_w() -- halves, connector and rails
BATTEN_WIDTH = 20.0                   # p_side_batten_w()
SAIL_M3_PILOT_D = 2.8                 # p_sail_m3_pilot_d()
SAIL_M3_CLEAR_D = 3.2                 # p_sail_m3_clear_d()
CONNECTOR_AXLE_HOLE_D = 6.0           # p_sail_connector_axle_hole_d()
CONNECTOR_OVERHANG = 15.0             # p_sail_connector_overhang()
BOTTOM_RAIL_BOTTLE_CLEARANCE = 1.0    # p_bottom_rail_bottle_clearance()
BATTEN_TOP_MARGIN = 15.0              # p_sail_batten_top_margin()
HALF_DISK_CLEAR = 2.0                 # p_sail_half_disk_clear()
HALF_TAB = 20.0                       # p_sail_half_tab()
# control tower (the frame's height follows it)
PIPE_OD = 85.0                        # p_ctrl_pipe_od()
PIPE_LEN = 254.0                      # p_ctrl_pipe_len()
CAP_MASTER_LIP = 4.0                  # p_cap_master_lip()
CAP_MASTER_ROOF_T = 6.5               # p_cap_master_roof_t()
PLUG_DISK_T = 6.5                     # p_plug_disk_t() (v8.5.0; was p_cap_roof_t() 5)
PLUG_NECK_H = 7.0                     # p_plug_neck_h() (v8.4.0; was p_bottle_neck_h() 5)
BOTTLE_COLLAR_H = 1.0                 # p_bottle_collar_h()
# axle hardware under the connector
PTFE_WASHER_T = 1.0                   # p_ptfe_washer_t()
FLANGE_T = 3.0                        # p_flange_t()
FLANGE_HUB_D = 10.0                   # p_flange_hub_d()
FLANGE_HUB_H = 9.0                    # p_flange_hub_h()
FLANGE_HUB_BORE_CLEAR = 0.25          # p_flange_hub_bore_clear()
FLANGE_HUB_SCREW_Z = 4.5              # p_flange_hub_screw_z()
FLANGE_HOLE_PCD = 16.0                # p_flange_hole_pcd()
FLANGE_HUB_KEY_HOLE_D = 4.0           # p_flange_hub_key_hole_d()
# Hugger
HUGGER_ID = 90.0                      # p_hugger_id()
HUGGER_WALL = 4.0                     # p_hugger_wall()
HUGGER_H = 20.0                       # p_hugger_h()
HUGGER_LUG_GAP = 1.0                  # p_hugger_lug_gap()
HUGGER_ECO_CLEARANCE = 3.0            # p_hugger_eco_clearance()
HUGGER_BOLT_LEN = 25.0                # p_hugger_bolt_len()  M3 x 25 wood screw (v8.1.0)
# braces, eyes, joint screws
BRACE_LEG = 30.0                      # p_sail_brace_leg()
BRACE_W = 22.0                        # p_sail_brace_w()
BRACE_SCREW_LEN = 20.0                # p_sail_brace_screw_len()
BRACE_CB_D = 6.5                      # p_sail_brace_cb_d()
BRACE_CB_FLOOR = 4.0                  # p_sail_brace_cb_floor()
EYE_SHANK = 15.0                      # p_sail_eye_shank()
EYE_PILOT_D = 2.0                     # p_sail_eye_pilot_d()
RB_SCREW_LEN = 20.0                   # p_sail_rb_screw_len()  rail -> batten
BL_SCREW_LEN = 25.0                   # p_sail_bl_screw_len()  batten -> Hugger lug
BL_SCREW_Y = 6.0                      # p_sail_bl_screw_y()
HC_SCREW_LEN = 20.0                   # p_sail_hc_screw_len()  connector <-> half, two per side (v8.2.0)
MIN_BITE = 6.0                        # p_hugger_min_bite()    least thread in the second part

# The fixed M3 screw lengths are sized for 12 mm boards. These are the board
# thicknesses lib/sail_frame.scad's asserts accept with them (the flange hub
# pocket needs t >= 11.5; the M3 x 20 connector <-> half screws need 6 mm in
# the second bar, t <= 14).
WOOD_T_MIN = FLANGE_HUB_H + 0.5 + 2.0                 # 11.5
WOOD_T_MAX = HC_SCREW_LEN - MIN_BITE                  # 14


@dataclass(frozen=True)
class SailsInputs:
    wood_thickness: float = DEFAULTS["wood_thickness"]
    bottle_diameter: float = DEFAULTS["bottle_diameter"]
    bottle_height: float = DEFAULTS["bottle_height"]
    cap_diameter: float = DEFAULTS["cap_diameter"]
    cap_height: float = DEFAULTS["cap_height"]
    collar_diameter: float = DEFAULTS["collar_diameter"]
    top_dome_height: float = DEFAULTS["top_dome_height"]
    bottom_dome_height: float = DEFAULTS["bottom_dome_height"]
    # The form's "Max board width". None = not given, no fit check.
    board_max_width: Optional[float] = None

    bottle_brand: str = "generic"
    formats: Tuple[str, ...] = ("pdf", "scad", "svg")
    job_id: str = ""
    lang: str = "en"


@dataclass(frozen=True)
class SailsDerived:
    # frame datums (lib/sail_frame.scad, Z = 0 on the master cap face)
    cap_above_eco: float           # p_ctrl_cap_face_above_eco()
    batten_r: float                # p_sail_batten_r()
    half_inner_r: float            # p_sail_half_inner_r()
    half_tip_r: float              # p_sail_half_tip_r()
    rail_inner_r: float            # p_sail_rail_inner_r()
    rail_tip_r: float              # p_sail_rail_tip_r()
    hugger_bolt_r: float           # hug_bolt_r()
    m3_pilot_d: float
    m3_clear_d: float
    # top crossbar
    top_bar_width: float
    top_bar_slot_width: float      # = board thickness
    top_bar_slot_depth: float
    half_length: float
    half_slot_u0: float            # from the half's inner end
    half_hc_u: float               # outboard M3 clearance (screw up into the connector), from the inner end
    half_hci_u: float              # inboard M3 blind pilot from the top face, from the inner end
    half_hci_depth: float
    connector_length: float
    connector_axle_hole_d: float
    connector_hub_bore_d: float    # blind, from the underside
    connector_hub_bore_depth: float
    connector_flange_pcd: float
    connector_hc_offset: float     # each half-joint pilot, from the centre
    connector_key_hole_d: float
    connector_key_hole_z: float    # above the underside, from the +Y edge to the centre
    # sail battens
    batten_width: float
    batten_thickness: float
    batten_height: float
    batten_lower_notch_z: float    # from the foot
    batten_lower_notch_h: float
    batten_upper_notch_z: float
    batten_upper_notch_h: float
    batten_notch_depth: float
    batten_bl_z: float             # batten -> lug M3 clearance, from the foot
    batten_bl_v: float             #   ... from the edge without the notches
    batten_brace_pilot_z: float    # blind brace pilot from the outer face, from the foot
    batten_brace_pilot_depth: float
    batten_rb_pilot_depth: float   # into the lower notch floor
    # bottom rails
    bottom_bar_length: float
    bottom_bar_width: float
    bottom_bar_slot_u0: float      # from the inner (Hugger) end
    bottom_bar_slot_depth: float
    bottom_bar_hugger_u: float     # Hugger M3 clearance, from the inner end
    bottom_bar_brace_u: float      # blind brace pilot from the top, from the inner end
    eye_pilot_d: float
    eye_pilot_depth: float
    # braces
    brace_leg: float
    brace_reach: float             # corner -> outer edge, along rail / batten
    brace_width: float
    brace_long_edge: float
    brace_short_edge: float
    brace_cb_d: float
    brace_cb_depth: float          # counterbore depth from the outer face
    # sail membrane (objects/sail_cutout.py)
    sail_inner_radius: float
    sail_top_outer_radius: float
    sail_bottom_outer_radius: float
    sail_height: float
    sail_brace_cut: float          # corner triangle cut for the brace
    # Hugger (printed, for the derived box)
    hugger_gap_to_eco: float


def parse_inputs_from_dict(data: Dict[str, object]) -> SailsInputs:
    """Parse the JSON payload Node sends (snake_case keys, see
    utils/ecojoinerGenerator.js::mapSailsFields). Old v1.1 keys
    (side_batten_height, cage_mount_hole_diameter) are ignored."""

    def get(name, default=None):
        return data[name] if name in data else default

    raw_formats = get("formats", ("pdf", "scad", "svg"))
    if isinstance(raw_formats, str):
        formats = tuple(x.strip().lower() for x in raw_formats.split(",") if x.strip())
    elif isinstance(raw_formats, (list, tuple)):
        formats = tuple(str(x).strip().lower() for x in raw_formats if str(x).strip())
    else:
        formats = ("pdf", "scad", "svg")

    kwargs = {key: _to_float(get(key), default) for key, default in DEFAULTS.items()}
    return SailsInputs(
        **kwargs,
        board_max_width=_to_float(get("board_max_width"), None),
        bottle_brand=str(get("bottle_brand", "generic") or "generic"),
        formats=formats,
        job_id=str(get("job_id", "") or ""),
        lang=str(get("lang", "en") or "en").lower(),
    )


def derive_dimensions(inputs: SailsInputs) -> SailsDerived:
    t = inputs.wood_thickness
    bd = inputs.bottle_diameter

    # ---- the control tower sets the frame's height -------------------------
    # p_ctrl_cap_face_above_eco() = plug disk + pipe + cap roof + (neck + ring
    # + cap) - cap h - p_port_height(); the plug's mouth sits where a bottle's
    # would, and p_port_height() = p_bottle_d().
    cap_above_eco = PLUG_DISK_T + PIPE_LEN + CAP_MASTER_ROOF_T + PLUG_NECK_H + BOTTLE_COLLAR_H - bd

    # ---- radii (lib/params.scad sail-frame block) --------------------------
    cap_disk_d = PIPE_OD + 2 * CAP_MASTER_LIP                                  # p_cap_master_disk_d()
    half_inner_r = cap_disk_d / 2 + HALF_DISK_CLEAR                            # 48.5
    batten_r = half_inner_r + HALF_TAB + t / 2                                 # 74.5
    v11_batten_r = (bd - 1 - 2 + 21 + 2 + 2 * 6.5) / 2 - 3.7 + t / 2            # p_sail_v11_batten_r()
    tip_shift = batten_r - v11_batten_r                                        # p_sail_tip_shift()
    half_tip_r = 6 * bd / 2 + tip_shift                                        # p_sail_half_tip_r()
    rail_tip_r = bd / 2 + BOTTOM_RAIL_BOTTLE_CLEARANCE + (3 * bd + t) + tip_shift   # p_sail_rail_tip_r()
    hugger_r_out = HUGGER_ID / 2 + HUGGER_WALL                                 # 49
    rail_inner_r = hugger_r_out                                                # p_sail_rail_inner_r()
    sail_inner = batten_r + t / 2                                              # sf_sail_inner()
    conn_half_l = sail_inner + CONNECTOR_OVERHANG                              # sf_conn_half_l()
    hc_x = sail_inner + CONNECTOR_OVERHANG / 2                                 # sf_hc_x()
    lug_r_out = batten_r - t / 2 - HUGGER_LUG_GAP                              # hug_lug_r_out()
    hug_bolt_r = (rail_inner_r + lug_r_out) / 2                                # hug_bolt_r()

    # ---- heights (lib/sail_frame.scad datums) ------------------------------
    conn_z0 = PTFE_WASHER_T + FLANGE_T                                         # 4
    half_z0 = conn_z0 - t                                                      # -8
    batten_top = half_z0 + 2 * t + BATTEN_TOP_MARGIN                           # 31
    rail_z0 = -cap_above_eco + HUGGER_ECO_CLEARANCE + HUGGER_H                 # -168
    batten_z0 = rail_z0 - HUGGER_H                                             # -188
    batten_h = batten_top - batten_z0                                          # 219
    hug_bl_z = -HUGGER_H / 2                                                   # hug_bl_z(): mid-band (v8.1.0)

    # ---- braces ------------------------------------------------------------
    brace_reach = BRACE_LEG + BRACE_W * math.sqrt(2)                           # sf_brace_reach()
    brace_mid = (BRACE_LEG + brace_reach) / 2
    brace_face_h = BRACE_W * math.sqrt(2) / 2
    brace_into = BRACE_SCREW_LEN - (brace_face_h - BRACE_CB_FLOOR)             # sf_brace_into()

    hci_x = half_inner_r + HALF_TAB / 2                                        # sf_hci_x()

    return SailsDerived(
        cap_above_eco=cap_above_eco,
        batten_r=batten_r,
        half_inner_r=half_inner_r,
        half_tip_r=half_tip_r,
        rail_inner_r=rail_inner_r,
        rail_tip_r=rail_tip_r,
        hugger_bolt_r=hug_bolt_r,
        m3_pilot_d=SAIL_M3_PILOT_D,
        m3_clear_d=SAIL_M3_CLEAR_D,
        top_bar_width=TOP_BAR_WIDTH,
        top_bar_slot_width=t,
        top_bar_slot_depth=TOP_BAR_WIDTH / 2,
        half_length=half_tip_r - half_inner_r,
        half_slot_u0=batten_r - t / 2 - half_inner_r,
        half_hc_u=hc_x - half_inner_r,
        half_hci_u=hci_x - half_inner_r,
        half_hci_depth=HC_SCREW_LEN - t + 0.5,
        connector_length=2 * conn_half_l,
        connector_axle_hole_d=CONNECTOR_AXLE_HOLE_D,
        connector_hub_bore_d=FLANGE_HUB_D + 2 * FLANGE_HUB_BORE_CLEAR,
        connector_hub_bore_depth=FLANGE_HUB_H + 0.5,
        connector_flange_pcd=FLANGE_HOLE_PCD,
        connector_hc_offset=hc_x,
        connector_key_hole_d=FLANGE_HUB_KEY_HOLE_D,
        connector_key_hole_z=FLANGE_HUB_SCREW_Z,
        batten_width=BATTEN_WIDTH,
        batten_thickness=t,
        batten_height=batten_h,
        batten_lower_notch_z=rail_z0 - batten_z0,
        batten_lower_notch_h=t,
        batten_upper_notch_z=batten_h - BATTEN_TOP_MARGIN - 2 * t,
        batten_upper_notch_h=2 * t,
        batten_notch_depth=BATTEN_WIDTH / 2,
        batten_bl_z=rail_z0 + hug_bl_z - batten_z0,
        batten_bl_v=BATTEN_WIDTH / 2 - BL_SCREW_Y,
        batten_brace_pilot_z=rail_z0 + t + brace_mid - batten_z0,
        batten_brace_pilot_depth=brace_into,
        batten_rb_pilot_depth=RB_SCREW_LEN - TOP_BAR_WIDTH / 2,
        bottom_bar_length=rail_tip_r - rail_inner_r,
        bottom_bar_width=TOP_BAR_WIDTH,
        bottom_bar_slot_u0=batten_r - t / 2 - rail_inner_r,
        bottom_bar_slot_depth=TOP_BAR_WIDTH / 2,
        bottom_bar_hugger_u=hug_bolt_r - rail_inner_r,
        bottom_bar_brace_u=sail_inner + brace_mid - rail_inner_r,
        eye_pilot_d=EYE_PILOT_D,
        eye_pilot_depth=EYE_SHANK,
        brace_leg=BRACE_LEG,
        brace_reach=brace_reach,
        brace_width=BRACE_W,
        brace_long_edge=brace_reach * math.sqrt(2),
        brace_short_edge=BRACE_LEG * math.sqrt(2),
        brace_cb_d=BRACE_CB_D,
        brace_cb_depth=BRACE_CB_FLOOR,
        sail_inner_radius=sail_inner,
        sail_top_outer_radius=half_tip_r,
        sail_bottom_outer_radius=rail_tip_r,
        sail_height=half_z0 - (rail_z0 + t),
        sail_brace_cut=brace_reach,
        hugger_gap_to_eco=HUGGER_ECO_CLEARANCE,
    )


def validate_inputs(inputs: SailsInputs) -> List[str]:
    errors: List[str] = []
    for value, label in (
        (inputs.wood_thickness, "Wood thickness"),
        (inputs.bottle_diameter, "Bottle diameter"),
        (inputs.bottle_height, "Bottle height"),
        (inputs.cap_diameter, "Cap diameter"),
        (inputs.cap_height, "Cap height"),
        (inputs.collar_diameter, "Collar diameter"),
        (inputs.top_dome_height, "Top dome height"),
        (inputs.bottom_dome_height, "Bottom dome height"),
    ):
        if value is None or value <= 0:
            errors.append(f"{label} must be greater than 0.")
    if errors:
        return errors

    try:
        _sails.build_scad(
            inputs.wood_thickness,
            "assembly",
            bottle_diameter=inputs.bottle_diameter,
            bottle_height=inputs.bottle_height,
            cap_diameter=inputs.cap_diameter,
            cap_height=inputs.cap_height,
            collar_diameter=inputs.collar_diameter,
            top_dome_height=inputs.top_dome_height,
            bottom_dome_height=inputs.bottom_dome_height,
        )
    except ValueError as exc:
        errors.append(str(exc))
        return errors

    t = inputs.wood_thickness
    if not WOOD_T_MIN <= t <= WOOD_T_MAX:
        errors.append(
            f"The sail frame's M3 screws and flange coupling are sized for 12mm boards: "
            f"use a board between {_ceil_mm(WOOD_T_MIN)} and {_ceil_mm(WOOD_T_MAX)}mm thick."
        )
        return errors

    d = derive_dimensions(inputs)
    checks = [
        (d.rail_inner_r > PIPE_OD / 2 + 1, "The bottom rails would reach the control tower pipe."),
        (d.batten_lower_notch_z + d.batten_lower_notch_h + d.brace_reach < d.batten_upper_notch_z,
         "The bottle is too large: the braces would run into the crossbar halves."),
        (d.sail_height > d.brace_reach, "The bottle is too large: no room is left for the sails."),
        (d.half_tip_r > d.batten_r + 2 * d.top_bar_slot_width,
         "The bottle is too small: the crossbar halves would end at the battens."),
        (EYE_SHANK + 2 < d.rail_tip_r - d.sail_inner_radius, "The bottom rails are too short for the screw eyes."),
    ]
    for ok, message in checks:
        if not ok:
            errors.append(message)
    # Wooden parts only -- the sail membrane is fabric, not cut from the board.
    errors += board_width_errors(inputs.board_max_width, [
        ("top sail bar half", d.half_length, d.top_bar_width),
        ("sail crossbar connector", d.connector_length, d.top_bar_width),
        ("batten", d.batten_width, d.batten_height),
        ("bottom sail bar", d.bottom_bar_length, d.bottom_bar_width),
        ("brace", d.brace_long_edge, d.brace_width),
    ])
    return errors


def notices(inputs: SailsInputs) -> List[str]:
    return [
        "Turtle v1.2 sail frame: it mounts on the axle's flange coupling and the printed Hugger, "
        "not on the old control cage. Print the Hugger from the control tower generator.",
    ]


def make_job_slug(inputs: SailsInputs, derived: SailsDerived) -> str:
    brand = _slugify(inputs.bottle_brand)
    job_id = _slugify(inputs.job_id or uuid.uuid4().hex[:8], fallback=uuid.uuid4().hex[:8])
    span = 2 * derived.rail_tip_r
    return f"sails_{brand}_{round(span):g}x{round(derived.batten_height):g}_{job_id}"


def write_scad(path: Path, inputs: SailsInputs, d: SailsDerived) -> None:
    path.write_text(
        _sails.build_scad(
            inputs.wood_thickness,
            "assembly",
            bottle_diameter=inputs.bottle_diameter,
            bottle_height=inputs.bottle_height,
            cap_diameter=inputs.cap_diameter,
            cap_height=inputs.cap_height,
            collar_diameter=inputs.collar_diameter,
            top_dome_height=inputs.top_dome_height,
            bottom_dome_height=inputs.bottom_dome_height,
        ),
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# Shared 2D part geometry (SVG, DXF and PDF). Each part is drawn on its broad
# face, the board thickness being the axis into the page. Notches are
# (x, y, w, h) rectangles open to a board edge; holes are (cx, cy, d, through).
# A blind hole (through = False) is a dashed MARK, not a cut.
# Both halves and both rails are the same part turned end for end; the two
# battens are a mirror pair (the second is the first turned over).
# ---------------------------------------------------------------------------

def _half_notches(d: SailsDerived):
    """Top Sail Bar Half, inner (cap) end at x = 0, the batten slot from the
    top edge."""
    return ((d.half_slot_u0, d.top_bar_width - d.top_bar_slot_depth, d.top_bar_slot_width, d.top_bar_slot_depth),)


def _half_holes(d: SailsDerived):
    return (
        (d.half_hc_u, d.top_bar_width / 2, d.m3_clear_d, True),
        (d.half_hci_u, d.top_bar_width / 2, d.m3_pilot_d, False),
    )


def _connector_notches(d: SailsDerived):
    cx = d.connector_length / 2
    return (
        (cx - d.batten_r - d.top_bar_slot_width / 2, 0, d.top_bar_slot_width, d.top_bar_slot_depth),
        (cx + d.batten_r - d.top_bar_slot_width / 2, d.top_bar_width - d.top_bar_slot_depth,
         d.top_bar_slot_width, d.top_bar_slot_depth),
    )


def _connector_holes(d: SailsDerived):
    cx, cy = d.connector_length / 2, d.top_bar_width / 2
    f = d.connector_flange_pcd / 2 / math.sqrt(2)
    holes = [
        (cx, cy, d.connector_axle_hole_d, True),
        (cx, cy, d.connector_hub_bore_d, False),          # hub pocket, from the underside
        (cx - d.connector_hc_offset, cy, d.m3_pilot_d, True),
        (cx + d.connector_hc_offset, cy, d.m3_pilot_d, True),
        (cx + d.half_inner_r + d.half_hci_u, cy, d.m3_clear_d, True),
        (cx - d.half_inner_r - d.half_hci_u, cy, d.m3_clear_d, True),
    ]
    holes += [(cx + sx * f, cy + sy * f, d.m3_clear_d, True) for sx in (-1, 1) for sy in (-1, 1)]
    return holes


def _batten_notches(d: SailsDerived):
    """Sail Batten, foot at y = 0, notches from the right edge."""
    x0 = d.batten_width - d.batten_notch_depth
    return (
        (x0, d.batten_lower_notch_z, d.batten_notch_depth, d.batten_lower_notch_h),
        (x0, d.batten_upper_notch_z, d.batten_notch_depth, d.batten_upper_notch_h),
    )


def _batten_holes(d: SailsDerived):
    return (
        (d.batten_bl_v, d.batten_bl_z, d.m3_clear_d, True),
        (d.batten_width / 2, d.batten_brace_pilot_z, d.m3_pilot_d, False),
    )


def _bottom_bar_notches(d: SailsDerived):
    """Bottom Sail Bar, inner (Hugger) end at x = 0, the batten slot from the
    top edge."""
    return ((d.bottom_bar_slot_u0, d.bottom_bar_width - d.bottom_bar_slot_depth,
             d.top_bar_slot_width, d.bottom_bar_slot_depth),)


def _bottom_bar_holes(d: SailsDerived):
    return (
        (d.bottom_bar_hugger_u, d.bottom_bar_width / 2, d.m3_clear_d, True),
        (d.bottom_bar_brace_u, d.bottom_bar_width / 2, d.m3_pilot_d, False),
    )


def _brace_outline(d: SailsDerived):
    """Brace laid along its long (outer) edge: a symmetric trapezoid, 45 deg
    ends. The ends sit on the rail and on the batten."""
    L, w = d.brace_long_edge, d.brace_width
    return ((0.0, 0.0), (L, 0.0), (L - w, w), (w, w))


def _brace_screw_lines(d: SailsDerived):
    """Each end's M3: from the long edge, square to the 45 deg end, to the
    middle of the end face (counterbored from the long edge)."""
    L, w = d.brace_long_edge, d.brace_width
    return (((w, 0.0), (w / 2, w / 2)), ((L - w, 0.0), (L - w / 2, w / 2)))


def _rows(d: SailsDerived, full_set: bool, half, connector, bottom_bar, batten, brace):
    """(row height, draw(y)) rows shared by the SVG and DXF writers, longest
    part first."""
    if full_set:
        return [
            (d.bottom_bar_width, lambda y: bottom_bar(y, "Bottom Sail Bar 1")),
            (d.bottom_bar_width, lambda y: bottom_bar(y, "Bottom Sail Bar 2")),
            (d.top_bar_width, lambda y: half(y, "Top Sail Bar Half 1")),
            (d.top_bar_width, lambda y: half(y, "Top Sail Bar Half 2")),
            (d.top_bar_width, lambda y: connector(y, "Sail Crossbar Connector")),
            (d.batten_height, lambda y: batten(y, "Sail Batten 1")),
            (d.batten_height, lambda y: batten(y, "Sail Batten 2 (turn over: mirror of 1)")),
            (d.brace_width, lambda y: brace(y, "Brace 1")),
            (d.brace_width, lambda y: brace(y, "Brace 2")),
        ]
    return [
        (d.bottom_bar_width, lambda y: bottom_bar(y, "Bottom Sail Bar x2")),
        (d.top_bar_width, lambda y: half(y, "Top Sail Bar Half x2")),
        (d.top_bar_width, lambda y: connector(y, "Sail Crossbar Connector x1")),
        (d.batten_height, lambda y: batten(y, "Sail Batten x2 (mirror pair)")),
        (d.brace_width, lambda y: brace(y, "Brace x2")),
    ]


# ---------------------------------------------------------------------------
# SVG
# ---------------------------------------------------------------------------

def write_svg(path: Path, inputs: SailsInputs, d: SailsDerived, *, full_set: bool = True) -> None:
    """1:1 SVG cutting file. Through holes and outlines are `cut`; blind
    pilots, the connector's hub pocket and the brace screw lines are dashed
    `mark` lines."""
    margin = 10.0
    gap = 14.0
    widest = max(d.half_length, d.connector_length, d.bottom_bar_length, d.batten_width, d.brace_long_edge)
    width = margin * 2 + widest

    def group(y, name, body):
        gid = "".join(ch if ch.isalnum() else "_" for ch in name.lower())
        return (f'  <g id="{gid}" transform="translate({margin:.3f} {y:.3f})">\n'
                + body + _label(0, -3, name) + "  </g>\n")

    def board(length, width_, notches, holes):
        body = _rect(0, 0, length, width_)
        for nx, ny, nw, nh in notches:
            body += _rect(nx, ny, nw, nh)
        for cx, cy, dia, through in holes:
            body += _circle(cx, cy, dia, "cut" if through else "mark")
        return body

    def half_group(y, name):
        return group(y, name, board(d.half_length, d.top_bar_width, _half_notches(d), _half_holes(d)))

    def connector_group(y, name):
        return group(y, name, board(d.connector_length, d.top_bar_width, _connector_notches(d), _connector_holes(d)))

    def bottom_bar_group(y, name):
        return group(y, name, board(d.bottom_bar_length, d.bottom_bar_width, _bottom_bar_notches(d), _bottom_bar_holes(d)))

    def batten_group(y, name):
        return group(y, name, board(d.batten_width, d.batten_height, _batten_notches(d), _batten_holes(d)))

    def brace_group(y, name):
        body = _polygon(_brace_outline(d))
        for a, b in _brace_screw_lines(d):
            body += f'  <line class="mark" x1="{a[0]:.3f}" y1="{a[1]:.3f}" x2="{b[0]:.3f}" y2="{b[1]:.3f}"/>\n'
        return group(y, name, body)

    rows = _rows(d, full_set, half_group, connector_group, bottom_bar_group, batten_group, brace_group)
    height = margin + sum(h + gap for h, _ in rows)
    out = _svg_header(width, height, desc=f"Flatpack Sail Apparatus (Turtle v1.2) v{DESIGN_VERSION}, 1:1 millimetre geometry")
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

def write_dxf(path: Path, inputs: SailsInputs, d: SailsDerived, *, full_set: bool = True) -> None:
    """DXF equivalent of write_svg(): CUT layer for outlines and through
    holes, MARK layer for blind pilots, the hub pocket and the brace screws."""
    if ezdxf is None:
        raise RuntimeError("ezdxf is not installed. Install with: pip install ezdxf")

    doc = ezdxf.new(dxfversion="R2010")
    doc.units = ezdxf.units.MM
    _dxf_setup(doc)
    msp = doc.modelspace()
    margin = 10.0
    gap = 14.0

    def board(y, name, length, width_, notches, holes):
        _dxf_rect(msp, 0, y, length, width_, DXF_CUT_LAYER)
        for nx, ny, nw, nh in notches:
            _dxf_rect(msp, nx, y + ny, nw, nh, DXF_CUT_LAYER)
        for cx, cy, dia, through in holes:
            _dxf_circle(msp, cx, y + cy, dia, DXF_CUT_LAYER if through else DXF_MARK_LAYER)
        _dxf_label(msp, 0, y - 3, name)

    def half_group(y, name):
        board(y, name, d.half_length, d.top_bar_width, _half_notches(d), _half_holes(d))

    def connector_group(y, name):
        board(y, name, d.connector_length, d.top_bar_width, _connector_notches(d), _connector_holes(d))

    def bottom_bar_group(y, name):
        board(y, name, d.bottom_bar_length, d.bottom_bar_width, _bottom_bar_notches(d), _bottom_bar_holes(d))

    def batten_group(y, name):
        board(y, name, d.batten_width, d.batten_height, _batten_notches(d), _batten_holes(d))

    def brace_group(y, name):
        _dxf_polygon(msp, [(x, y + v) for x, v in _brace_outline(d)], DXF_CUT_LAYER)
        for a, b in _brace_screw_lines(d):
            msp.add_line((a[0], y + a[1]), (b[0], y + b[1]), dxfattribs={"layer": DXF_MARK_LAYER})
        _dxf_label(msp, 0, y - 3, name)

    rows = _rows(d, full_set, half_group, connector_group, bottom_bar_group, batten_group, brace_group)
    y = margin
    for row_h, draw in rows:
        draw(y)
        y += row_h + gap
    doc.saveas(str(path))


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------

SAILS_ILLUSTRATION = Path(__file__).resolve().parents[2] / "public" / "images" / "ecojoiners" / "sail-frame-high.webp"


def _load_illustration():
    """The assembly illustration as (ImageReader, (px_w, px_h)), or None.
    Greyscale, cropped to the drawing and downscaled."""
    try:
        from PIL import Image
        from reportlab.lib.utils import ImageReader

        img = Image.open(SAILS_ILLUSTRATION).convert("L").point(lambda v: 255 if v > 225 else v)
        bbox = img.point(lambda v: 255 - v).getbbox()
        if bbox:
            pad = 8
            img = img.crop((max(bbox[0] - pad, 0), max(bbox[1] - pad, 0),
                            min(bbox[2] + pad, img.width), min(bbox[3] + pad, img.height)))
        img.thumbnail((1000, 1000))
        return ImageReader(img), img.size
    except Exception:
        return None


def write_pdf(path: Path, inputs: SailsInputs, d: SailsDerived, *, font_dir: Optional[Path] = None) -> None:
    """One-page Letter landscape carpenter reference for the 5 wooden part
    shapes, all at one shared scale: the bottom rail, the half and the
    connector, then the batten (drawn lying down) with the brace beside it.
    The derived-dimensions box lists the drilling the face views cannot show
    (edge and end holes)."""
    if canvas is None:
        raise RuntimeError("ReportLab is not installed. Install with: pip install reportlab")

    from reportlab.lib.utils import simpleSplit

    title_font, body_font, _mono_font = _register_fonts(font_dir)
    lang = pdf_lang(inputs)
    _tx = translator(inputs)
    title_font = title_font_for(lang, title_font, body_font)
    m = _ceil_mm

    page_w, page_h = landscape(letter)
    c = canvas.Canvas(str(path), pagesize=landscape(letter))
    c.setTitle(_tx("Flatpack Sail Apparatus v{version}", version=DESIGN_VERSION))

    margin = 24
    draw_left = margin
    draw_right = page_w - margin
    draw_bottom = margin + 6

    band_top = page_h - margin
    left_pad = 34
    box_title_size = 8 * 1.2
    derived_lines = [
        _tx("Wood thickness {t}mm   Bottle Ø {d}mm", t=m(inputs.wood_thickness), d=m(inputs.bottle_diameter)),
        _tx("All joints M3: Ø{c} clearance, Ø{p} pilot", c=f"{d.m3_clear_d:g}", p=f"{d.m3_pilot_d:g}"),
        _tx("Sail batten {h} x {w} x {t}mm; notches {r} (rail) and {c} (crossbar)",
            h=m(d.batten_height), w=m(d.batten_width), t=m(d.batten_thickness),
            r=m(d.batten_lower_notch_h), c=m(d.batten_upper_notch_h)),
        _tx("Batten: Ø{p} pilot {a}mm into the lower notch floor; no screw at the top",
            p=f"{d.m3_pilot_d:g}", a=m(d.batten_rb_pilot_depth)),
        _tx("Half: Ø{p} pilot {d}mm deep from the top, inboard of the slot (connector screw)",
            p=f"{d.m3_pilot_d:g}", d=f"{d.half_hci_depth:g}"),
        _tx("Screws: M3 x 20 everywhere, M3 x 25 into the Hugger"),
        _tx("Crossbar halves {l} x {w}mm; connector {c}mm", l=m(d.half_length), w=m(d.top_bar_width), c=m(d.connector_length)),
        _tx("Connector: Ø{h} x {hd}mm hub pocket from below; Ø{k} key hole in the edge, {kz}mm up",
            h=f"{d.connector_hub_bore_d:g}", hd=f"{d.connector_hub_bore_depth:g}",
            k=m(d.connector_key_hole_d), kz=m(d.connector_key_hole_z)),
        _tx("Bottom sail bar {l} x {w}mm; M3 through its plain edge at the slot", l=m(d.bottom_bar_length),
            w=m(d.bottom_bar_width)),
        _tx("Rail and half outer ends: Ø{p} x {s}mm screw-eye pilot", p=f"{d.eye_pilot_d:g}", s=m(d.eye_pilot_depth)),
        _tx("Brace {l} x {w}mm, 45° ends; M3 x 20, Ø{cb} counterbore {cd}mm deep",
            l=m(d.brace_long_edge), w=m(d.brace_width), cb=m(d.brace_cb_d), cd=m(d.brace_cb_depth)),
    ]
    box_w = 290.0
    box_body_size, box_leading = 5.8, 8.0
    box_h = 5 + box_title_size + 11 + box_leading * (len(derived_lines) - 1) + 9
    box_bottom = band_top - box_h
    _rounded_rect_text(c, draw_right - box_w, box_bottom, box_w, box_h, _tx("Derived dimensions"),
                       derived_lines, title_font, body_font, title_size=box_title_size,
                       body_size=box_body_size, leading=box_leading)

    intro = _tx(
        "Reference only - the SVG/DXF exports are the 1:1 cut files. One shared scale; pairs are drawn "
        "once. Positions are in mm from the nearest end of the part. Every part is cut from your {t}mm "
        "board. Turtle v1.2: no cage; the frame sits on the axle's flange coupling and the printed Hugger.",
        t=m(inputs.wood_thickness),
    )
    title_size = 16
    text_x = draw_left + left_pad
    text_w = draw_right - box_w - 16 - text_x
    size = 9.5
    lines = simpleSplit(intro, body_font, size, text_w)
    while len(lines) > 5 and size > 5:
        size -= 0.25
        lines = simpleSplit(intro, body_font, size, text_w)
    leading = size * 1.45
    head_bottom = band_top - (title_size + 8 + size + (len(lines) - 1) * leading + 3)

    title_y = band_top - title_size + 3
    c.setFont(title_font, title_size)
    c.setFillColor(colors.HexColor("#111111"))
    c.drawString(text_x, title_y, _tx("Flatpack Sail Apparatus v{version}", version=DESIGN_VERSION))
    c.setFont(body_font, size)
    c.setFillColor(colors.HexColor("#555555"))
    for n, text in enumerate(lines):
        c.drawString(text_x, title_y - 8 - size - leading * n, text)
    body_top = head_bottom - 16

    # ---- parts ---------------------------------------------------------------
    def board_part(name, w_mm, h_mm, notches, holes, open_side, rotate):
        p0, p1, p2, p3 = (0, 0), (w_mm, 0), (w_mm, h_mm), (0, h_mm)
        gaps = {"bottom": [], "right": [], "top": [], "left": []}
        walls = []
        for n in notches:
            side = open_side(n)
            wall, g = _rect_open(*n, side)
            walls.append(wall)
            gaps[side].append(g)
        edges = [(p0, p1, gaps["bottom"]), (p1, p2, gaps["right"]), (p2, p3, gaps["top"]), (p3, p0, gaps["left"])]
        return {"name": name, "w_mm": w_mm, "h_mm": h_mm, "rotate": rotate, "edges": edges,
                "notches": walls, "circles": list(holes), "lines": []}

    def bottom_or_top(n):
        return "bottom" if n[1] <= 1e-6 else "top"

    half = board_part(_tx("Top Sail Bar Half (x2)"), d.half_length, d.top_bar_width,
                      _half_notches(d), _half_holes(d), bottom_or_top, False)
    connector = board_part(_tx("Sail Crossbar Connector (x1)"), d.connector_length, d.top_bar_width,
                           _connector_notches(d), _connector_holes(d), bottom_or_top, False)
    # the flange coupling's four holes share one label
    connector["hole_group"] = ((d.connector_length / 2, d.top_bar_width / 2), d.connector_flange_pcd / 2)
    bottom_bar = board_part(_tx("Bottom Sail Bar (x2)"), d.bottom_bar_length, d.bottom_bar_width,
                            _bottom_bar_notches(d), _bottom_bar_holes(d), bottom_or_top, False)
    batten = board_part(_tx("Sail Batten (x2, mirror pair)"), d.batten_width, d.batten_height,
                        _batten_notches(d), _batten_holes(d), lambda n: "right", True)
    outline = _brace_outline(d)
    brace = {"name": _tx("Brace (x2)"), "w_mm": d.brace_long_edge, "h_mm": d.brace_width, "rotate": False,
             "edges": [(outline[i], outline[(i + 1) % 4], []) for i in range(4)],
             "notches": [], "circles": [], "lines": list(_brace_screw_lines(d))}

    def prepare(part):
        h_mm = part["h_mm"]
        rotate = part["rotate"]

        def r(p):
            return _rot_point(p[0], p[1], h_mm) if rotate else p

        return {
            **part,
            "eff_w": h_mm if rotate else part["w_mm"],
            "eff_h": part["w_mm"] if rotate else h_mm,
            "edges": [(r(p1), r(p2), [(r(g1), r(g2)) for g1, g2 in gaps]) for p1, p2, gaps in part["edges"]],
            "notches": [[r(p) for p in wall] for wall in part["notches"]],
            "circles": [(*r((cx, cy)), dia, through) for cx, cy, dia, through in part["circles"]],
            "lines": [(r(a), r(b)) for a, b in part["lines"]],
        }

    bars = [prepare(bottom_bar), prepare(half), prepare(connector)]
    lower = [prepare(batten)]
    brace_p = prepare(brace)          # drawn under the Derived box, not in a row
    rows = [[bars[0]], [bars[1], bars[2]], lower]

    part_title_size = 6.5 * 1.2
    label_h = 13
    dim_h = 15
    tier_h = 12
    row_gap = 14
    row_gap_max = 34
    side_gap = 44

    # Lateral dimensions: every slot and hole measured from the NEARER end.
    for part in (*bars, lower[0]):
        w = part["eff_w"]
        features = []
        for wall in part["notches"]:
            xs = [p[0] for p in wall]
            features.append(("slot", min(xs), max(xs), min(p[1] for p in wall)))
        seen = set()
        for cx, cy, dia, _through in part["circles"]:
            key = round(cx, 3)
            if key in seen:       # holes in line across the bar: one dimension
                continue
            seen.add(key)
            features.append(("hole", cx, cx, cy - dia / 2))
        left = sorted((f for f in features if (f[1] + f[2]) / 2 <= w / 2 + 1e-6), key=lambda f: f[1])
        right = sorted((f for f in features if (f[1] + f[2]) / 2 > w / 2 + 1e-6), key=lambda f: -f[2])
        dims = []
        for tier, (kind, x0, x1, fy) in enumerate(left):
            dims.append((tier, 0.0, x0, m(x0), 0.0, fy))
            if kind == "slot":
                dims.append((tier, x0, x1, m(x1 - x0), None, fy))
        for tier, (kind, x0, x1, fy) in enumerate(right):
            dims.append((tier, x1, w, m(w - x1), fy, 0.0))
            if kind == "slot":
                dims.append((tier, x0, x1, m(x1 - x0), fy, None))
        part["lateral"] = dims
        part["tiers"] = max(len(left), len(right))
        part["dim_h"] = dim_h + (tier_h + 3) * part["tiers"]
    brace_p["dim_h"] = dim_h

    # The brace sits under the Derived box with its dashed-line note beside it.
    brace_note = _tx("Dashed = blind pilot for M3 screws")
    brace_note_size = 6
    brace_note_gap = 12
    brace_note_w = c.stringWidth(brace_note, body_font, brace_note_size)
    brace_x = draw_right - box_w + 8

    def brace_oy(s):
        return box_bottom - 12 - label_h - brace_p["eff_h"] * s

    def right_col_bottom(s):
        return brace_oy(s) - brace_p["dim_h"]

    ox = draw_left + left_pad
    col_bottom = draw_bottom + 22

    def row_above(row, s):
        return max(label_h + p["eff_h"] * s for p in row)

    def row_below(row):
        return max(p["dim_h"] for p in row)

    def column_bottom(s, g):
        y = body_top - row_above(rows[0], s) - row_below(rows[0]) - g
        y = min(y, right_col_bottom(s) - row_gap)
        for row in rows[1:]:
            y -= row_above(row, s) + row_below(row) + g
        return y + g

    def fits(s):
        if ox + bars[0]["eff_w"] * s > draw_right - box_w - 12:
            return False
        if brace_x + brace_p["eff_w"] * s + brace_note_gap + brace_note_w > draw_right - 4:
            return False
        for row in rows[1:]:
            if ox + sum(p["eff_w"] for p in row) * s + side_gap * (len(row) - 1) > draw_right:
                return False
        return column_bottom(s, row_gap) >= col_bottom

    scale = (draw_right - draw_left - left_pad - 6) / max(bars[0]["eff_w"], bars[1]["eff_w"] + bars[2]["eff_w"])
    while not fits(scale) and scale > 0.2:
        scale *= 0.97

    def hole_label(dia, through):
        if abs(dia - d.m3_clear_d) < 0.01:
            return _tx("Ø{v} thru", v=f"{dia:g}")
        if abs(dia - d.m3_pilot_d) < 0.01:
            return _tx("Ø{v} pilot", v=f"{dia:g}")    # dashed = blind, see the note beside the brace
        if abs(dia - d.connector_axle_hole_d) < 0.01:
            return _tx("Ø{v} shaft", v=m(dia))
        if abs(dia - d.connector_hub_bore_d) < 0.01:
            return ""     # named in the Derived box; its label would cover the shaft hole's
        return f"Ø{m(dia)}mm"

    label_lead = 5.5      # pt between the lines of a stacked label

    def label_spot(part, cx, cy, r, text):
        """Where (part mm) and as which lines to put a hole's label: the first
        spot that stays inside the part and crosses no slot, other hole or
        dimension extension line -- right, below, above, the same on the left,
        then centred above / below -- as one line, then stacked on two lines
        ("Ø3.2" over "thru").
        Failing that, just past the nearer end of the part, at the hole's
        height. Returns (x, y of the first baseline, lines)."""
        gap = 1.5 / scale
        blocks = []
        for wall in part["notches"]:
            xs = [p[0] for p in wall]; ys = [p[1] for p in wall]
            blocks.append((min(xs), min(ys), max(xs), max(ys)))
        for hx, hy, hd, _t in part["circles"]:
            if (hx, hy) != (cx, cy):
                blocks.append((hx - hd / 2, hy - hd / 2, hx + hd / 2, hy + hd / 2))
        for _tier, x1, x2, _txt, ey1, ey2 in part.get("lateral", ()):   # extension lines rise from y = 0
            for x, ey in ((x1, ey1), (x2, ey2)):
                if ey is not None and ey > 0:
                    blocks.append((x - 0.2, 0.0, x + 0.2, ey))

        def fits(x, y, lines):
            tw = max(c.stringWidth(t, body_font, 5) for t in lines) / scale
            bx = (x, y - (len(lines) - 1) * label_lead / scale - 0.3 / scale, x + tw, y + 4.0 / scale)
            inside = bx[0] >= 0 and bx[1] >= 0 and bx[2] <= part["eff_w"] and bx[3] <= part["eff_h"]
            clear = all(bx[2] <= b[0] or bx[0] >= b[2] or bx[3] <= b[1] or bx[1] >= b[3] for b in blocks)
            return inside and clear

        variants = [[text]]
        if " " in text:
            head, tail = text.rsplit(" ", 1)
            variants.append([head, tail])
        for lines in variants:
            tw = max(c.stringWidth(t, body_font, 5) for t in lines) / scale
            stack = (len(lines) - 1) * label_lead / scale
            mid = cy - 1.8 / scale + stack / 2                      # centred on the hole
            lo = cy - r - gap / 2 - 3.7 / scale
            hi = cy + r + gap / 2 + stack
            for x, y in ((cx + r + gap, mid), (cx + r * 0.7 + gap / 2, lo), (cx + r * 0.7 + gap / 2, hi),
                         (cx - r - gap - tw, mid), (cx - r * 0.7 - gap / 2 - tw, lo), (cx - r * 0.7 - gap / 2 - tw, hi),
                         (cx - tw / 2, hi), (cx - tw / 2, lo)):       # centred above / below
                if fits(x, y, lines):
                    return x, y, lines
        tw = c.stringWidth(text, body_font, 5) / scale
        x = part["eff_w"] + gap if cx > part["eff_w"] / 2 else -gap - tw
        return x, cy - 1.8 / scale, [text]

    def draw_part(part, ox, oy):
        c.setFont(title_font, part_title_size)
        c.setFillColor(colors.HexColor("#222222"))
        c.drawString(ox, oy + part["eff_h"] * scale + 5, part["name"])
        _draw_edges(c, part["edges"], ox, oy, scale, stroke_color=colors.HexColor("#333333"), line_width=0.7)
        for wall in part["notches"]:
            _draw_open_path(c, wall, ox, oy, scale, stroke_color=colors.HexColor("#999999"), line_width=0.5)
        for cx, cy, dia, through in part["circles"]:
            c.setStrokeColor(colors.HexColor("#999999"))
            c.setLineWidth(0.5)
            if through:
                c.setDash()
            else:
                c.setDash(1.5, 1.5)
            c.circle(ox + cx * scale, oy + cy * scale, (dia / 2) * scale, stroke=1, fill=0)
            c.setDash()
            text = hole_label(dia, through)
            group = part.get("hole_group")
            if group and abs(math.hypot(cx - group[0][0], cy - group[0][1]) - group[1]) < 0.05:
                # one label for the group, at its top-right hole
                if cx < group[0][0] or cy < group[0][1]:
                    continue
                text = _tx("{n}x {label}", n=4, label=text)
            if text:
                lx, ly, lines = label_spot(part, cx, cy, dia / 2, text)
                c.setFont(body_font, 5)
                c.setFillColor(colors.HexColor("#333333"))
                for k, line in enumerate(lines):
                    c.drawString(ox + lx * scale, oy + ly * scale - k * label_lead, line)
        for a, b in part["lines"]:
            c.setStrokeColor(colors.HexColor("#999999"))
            c.setLineWidth(0.5)
            c.setDash(1.5, 1.5)
            c.line(ox + a[0] * scale, oy + a[1] * scale, ox + b[0] * scale, oy + b[1] * scale)
            c.setDash()
        for tier, x1, x2, text, ey1, ey2 in part.get("lateral", ()):
            ly = oy - tier_h * (tier + 1)
            _draw_dimension_line(
                c, ox + x1 * scale, ly, ox + x2 * scale, ly, text, font=body_font, size=5,
                ext1=None if ey1 is None else (ox + x1 * scale, oy + ey1 * scale),
                ext2=None if ey2 is None else (ox + x2 * scale, oy + ey2 * scale),
            )
        overall_y = oy - 11 - (tier_h + 3) * part.get("tiers", 0)
        _draw_dimension_line(c, ox, overall_y, ox + part["eff_w"] * scale, overall_y,
                             f"{m(part['eff_w'])}mm", font=body_font, size=5)
        _draw_dimension_line(c, ox - 8, oy, ox - 8, oy + part["eff_h"] * scale,
                             f"{m(part['eff_h'])}mm", font=body_font, size=5, label_side="left", rotate_label=True)

    gap = row_gap_max
    while gap > row_gap and column_bottom(scale, gap) < col_bottom:
        gap -= 1
    y = body_top
    last_top, last_right = body_top, ox
    for n, row in enumerate(rows):
        if n == 1:
            y = min(y, right_col_bottom(scale) - row_gap)
        oy = y - row_above(row, scale)
        px = ox
        for part in row:
            draw_part(part, px, oy)
            px += part["eff_w"] * scale + side_gap
        last_top, last_right = oy + row_above(row, scale), px - side_gap
        y = oy - row_below(row) - gap

    b_oy = brace_oy(scale)
    draw_part(brace_p, brace_x, b_oy)
    c.setFont(body_font, brace_note_size)
    c.setFillColor(colors.HexColor("#555555"))
    c.drawString(brace_x + brace_p["eff_w"] * scale + brace_note_gap,
                 b_oy + brace_p["eff_h"] * scale / 2 - brace_note_size / 3, brace_note)

    # Assembly illustration, sized to and centred in the space right of the
    # last (batten) row, down to the page margin.
    illustration = _load_illustration()
    if illustration is not None:
        img_reader, (px_w, px_h) = illustration
        left = last_right + 24
        region_w = draw_right - left
        region_h = last_top - draw_bottom
        img_h = min(region_h, region_w * px_h / px_w)
        if img_h > 20:
            img_w = img_h * px_w / px_h
            c.drawImage(img_reader, left + (region_w - img_w) / 2,
                        draw_bottom + (region_h - img_h) / 2, img_w, img_h)

    c.setFont(body_font, 6)
    c.setFillColor(colors.HexColor("#555555"))
    c.drawString(draw_left, draw_bottom + 4, _tx("CERN-OHL-S-2.0. Design version {version}. https://hopeturtles.org/turtles/generate", version=DESIGN_VERSION))
    c.showPage()
    c.save()


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------

def generate(
    inputs: SailsInputs,
    output_root: Path,
    public_url_prefix: str = "/ecojoiner_exports",
    font_dir: Optional[Path] = None,
    dry_run: bool = False,
) -> Dict[str, object]:
    """Validate and write the requested files. Same manifest contract as
    back_fin.generate()/ballast.generate()."""

    errors = validate_inputs(inputs)
    if errors:
        return {"ok": False, "errors": errors}

    d = derive_dimensions(inputs)
    slug = make_job_slug(inputs, d)
    common = {
        "ok": True,
        "object_type": OBJECT_TYPE,
        "design_version": DESIGN_VERSION,
        "license": LICENSE_ID,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "job_slug": slug,
        "inputs": asdict(inputs),
        "derived": asdict(d),
        "part_quantities": PART_QUANTITIES,
        "notices": notices(inputs),
    }

    if dry_run:
        return {**common, "dry_run": True, "files": []}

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

    manifest = {**common, "files": [asdict(f) for f in files]}
    manifest_path = job_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path)
    manifest["manifest_url"] = f"{public_url_prefix}/{slug}/manifest.json"
    return manifest
