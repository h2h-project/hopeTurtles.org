#!/usr/bin/env python3
"""Generate the Hope Turtle rear-fin SCAD, with validated complementary joints.

All dimensions are mm. Defaults follow turtle_body's lib/params.scad (the
sibling ../turtle_body repository's shared dimension contract) -- see
generator/SYNC_PLAN.md item S-1.
Run with --defaults to generate without prompting, e.g.:
  python3 back_fin_generator.py --defaults --output turtle_rear_fin.scad
Individual --solar-panel-width/height/thickness options override those defaults.
Without --defaults, omitted foundation dimensions are requested interactively.
The blue panel and bottle are F5-only reference objects, excluded from exports.

shaft_hole_diameter and shaft_hole_from_front are the M5 bolt holes that tie
each green bottle-holder shaft to its Ecojoiner Little John (see turtle_body
CLAUDE.md TB-07). turtle_body v7.0.0: two CENTRED holes on the shaft
centreline -- the clamp hole at shaft_hole_from_front, and the collar-lock
hole common.collar_lock_from_clamp() (60mm at defaults) nearer the shaft
front (the core), which follows the port length = taper_height + 20.
They replaced the v5.0.0-v6.x pair at +-18mm. shaft_hole_diameter must equal
the Ecojoiner's own M5 bite hole (p_m5_hole_d(), 5.2mm -- the cap screw
threads into the wood, no nut, since v5.1.0) and
shaft_hole_from_front is not a free tuning knob -- it is DERIVED from the
same TB-07 formula turtle_body uses (p_rear_shaft_hole_from_front()), so
that the shaft's hole lands exactly where the John's hole is. Leave
--shaft-hole-from-front unset to get the derived value; only pass it to
deliberately test a non-standard offset.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path
from typing import Optional

from common import (DESIGN_VERSION, DEFAULT_PORT_ALLOWANCE_MM, DEFAULT_TAPER_HEIGHT_MM,
                    SCREW_SIDE_OFFSET_MM, collar_lock_from_clamp, port_length_mm)
import turtle_body_bundle as tbb

DEFAULTS = {
    "cap_diameter": 31.0,
    "wood_thickness": 12.0,
    "bottle_height": 305.0,
    "cap_height": 17.0,
    "bottle_diameter": 84.0,
    "solar_panel_width": 148.0,
    "solar_panel_height": 220.0,   # p_solar_panel_h() (223 before turtle_body v7.12.0)
    "solar_panel_thickness": 2.0,  # p_solar_panel_t() (2.5 before turtle_body v7.12.0)
    "fin_board_width": 95.0,       # p_fin_board_w() = the form's "Max board width" (93 before turtle_body v7.8.0)
}
TUNING = {
    "half_lap_clearance": 0.2,
    "solar_slot_clearance": 0.2,
    # None = derive (turtle_body v5.4.0 p_rear_shaft_width()): the green
    # shaft is as wide as the Ecojoiner John it bolts flush against, i.e.
    # port height - 2 x wood thickness (60 at defaults; 57 at "Very Tight").
    # Was a fixed 59. Pass a number only to deliberately override.
    "shaft_width": None,
    "shaft_hole_diameter": 5.2,  # turtle_body lib/params.scad p_m5_hole_d() (5.5 in v5.0.0, 6.4 M6 before)
    "shaft_hole_from_front": None,  # None = derive via TB-07; see SCREW_SIDE_OFFSET below
    # "Adjust connection" (generator form Panel 5), mm added to the bottle
    # diameter to give the Ecojoiner PORT height (negative = tighter). The
    # 6FC cuts its Johns to that port height, so the green shafts -- which
    # sit flush against those Little Johns and clamp the same bottle -- must
    # use it too: their gap, width and hole position.
    # The fin's own size stays tied to the measured bottle_diameter.
    "port_fit_mm": 0.0,
    # Bottle top-dome height (the form's "top tapper", turtle_body
    # p_top_dome_h()). Sets the Ecojoiner port length (+ 20 allowance) and so
    # where the collar-lock hole sits relative to the clamp hole (v7.0.0).
    "taper_height": DEFAULT_TAPER_HEIGHT_MM,
}

# Mirrors turtle_body lib/params.scad p_screw_side_offset() -- the mounting-
# hole inset from a John's outer end, shared by the Ecojoiner, ballast and
# rear-fin interfaces. Not a TUNING/CLI knob: it is the fixed geometry of the
# Ecojoiner frame this fin bolts to, not a rear-fin-specific choice.
SCREW_SIDE_OFFSET = SCREW_SIDE_OFFSET_MM  # 17; was 25 until turtle_body v4.2.0

# Solar panel support (turtle_body v7.8.0-v7.10.3). ONE red crossbar, a T,
# carries the panel through the panel's own two centre holes; the v7.3.0 front
# solar holder is gone. The panel is centred on the crossbar and tilted so
# rain runs off; since v7.13.0 its REAR edge is lowest, so it faces away from
# the sails that shaded it. All from turtle_body lib/params.scad:
SOLAR_HOLDER_DROP = 10.0        # p_solar_holder_h() = p_fin_board_w() - 10 - t (v8.6.0: stands on the upper shaft)
SLOT_REAR_WOOD_T = 2.0          # p_solar_slot_rear_wood() = 2t of fin behind the solar slot (t before v8.6.0)
SOLAR_PANEL_TILT = 15.0         # p_solar_panel_tilt(), degrees from horizontal
SOLAR_PANEL_TILT_DIR = -1       # p_solar_panel_tilt_dir(): -1 rear edge lowest (v7.13.0), +1 front edge lowest
# Signed slope angle, positive rising toward the rear (+X): turtle_body rf_panel_tilt().
SOLAR_PANEL_SLOPE = SOLAR_PANEL_TILT_DIR * SOLAR_PANEL_TILT
SOLAR_PANEL_HOLE_INSET = 5.0    # p_solar_panel_hole_inset(): hole centre in from the long edge
SOLAR_M3_PILOT_D = 2.8          # p_solar_m3_pilot_d(): pilots in the crossbar's top edge
BAND_H_T = 2.0                  # p_solar_holder_band_h() = 2t: the band under the panel
STEM_MARGIN_T = 2.0             # p_solar_holder_stem_margin() = 2t beside each slot wall
END_CUT_T = 1.0                 # p_solar_holder_end_cut() = t: 45-degree band-end cuts
CORNER_R_T = 0.5                # p_solar_holder_corner_r() = t/2: inside-corner radius


def solar_holder_height(p: dict[str, float]) -> float:
    """turtle_body p_solar_holder_h(): one board less 10 mm less t (73 at defaults)."""
    return p["fin_board_width"] - SOLAR_HOLDER_DROP - p["wood_thickness"]


def panel_screw_len(p: dict[str, float]) -> float:
    """turtle_body p_solar_panel_screw_len(): panel + 3/4 t, up to 4 mm (12 at t 12)."""
    return math.ceil((p["solar_panel_thickness"] + 0.75 * p["wood_thickness"]) / 4) * 4


def port_height(p: dict[str, float]) -> float:
    """Ecojoiner port height = bottle diameter + the form's fit offset."""
    return p["bottle_diameter"] + p.get("port_fit_mm", 0.0)


def default_shaft_width(p: dict[str, float]) -> float:
    """turtle_body p_rear_shaft_width(): the Ecojoiner John height."""
    return port_height(p) - 2 * p["wood_thickness"]


def lock_from_clamp(p: dict[str, float]) -> float:
    """turtle_body p_eco_lock_from_clamp(): the collar-lock hole sits this far
    nearer the shaft front than the clamp hole (60 at defaults). Follows
    the port LENGTH (taper height + allowance), not the port height."""
    return collar_lock_from_clamp(port_length_mm(p.get("taper_height"), DEFAULT_PORT_ALLOWANCE_MM), p["wood_thickness"])


def eco_slat_depth(p: dict[str, float]) -> float:
    """turtle_body p_eco_slat_depth(): how far shafts / head slats run in from
    the John's outer end, port length + t (94 at defaults)."""
    return port_length_mm(p.get("taper_height"), DEFAULT_PORT_ALLOWANCE_MM) + p["wood_thickness"]


def shaft_reach(p: dict[str, float]) -> float:
    """turtle_body p_rear_shaft_reach(): bottle base -> front end (298 at defaults)."""
    return p["bottle_height"] - p["cap_height"] - port_height(p) + eco_slat_depth(p)


def default_shaft_hole_from_front(p: dict[str, float]) -> float:
    """turtle_body p_rear_shaft_hole_from_front(): the shaft ends
    p_eco_slat_depth() inside the port and the John's clamp hole is
    SCREW_SIDE_OFFSET in from its end, so this is the difference (77 at
    defaults). It follows the port LENGTH; v8.8.0, the old rule did not and
    ran the shafts into the Ecojoiner's crossing boards."""
    return eco_slat_depth(p) - SCREW_SIDE_OFFSET


def finite_number(value: str) -> float:
    try:
        result = float(value)
    except (ValueError, TypeError) as exc:
        raise argparse.ArgumentTypeError("enter a number") from exc
    if not math.isfinite(result):
        raise argparse.ArgumentTypeError("number must be finite")
    return result


def positive_number(value: str) -> float:
    number = finite_number(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("value must be greater than zero")
    return number


def nonnegative_number(value: str) -> float:
    number = finite_number(value)
    if number < 0:
        raise argparse.ArgumentTypeError("value must be zero or greater")
    return number


def ask(label: str, default: float) -> float:
    while True:
        raw = input(f"{label} [{default:g} mm]: ").strip()
        if not raw:
            return default
        try:
            return positive_number(raw)
        except argparse.ArgumentTypeError as exc:
            print(f"Invalid value: {exc}")


def dimensions(p: dict[str, float]) -> dict[str, float]:
    """Mirrors turtle_body lib/rear_fin.scad rf_*() at the builder's values."""
    t = p["wood_thickness"]
    width = p["fin_board_width"]  # one board wide (turtle_body v5.7.0)
    rear = width-2*t
    length = shaft_reach(p) + rear                # p_rear_shaft_len() (v8.8.0)
    upper = 3*p["bottle_diameter"]-3*t            # rf_upper_shaft_z0(), unchanged by v7.8.0
    holder_h = solar_holder_height(p)
    holder_z0 = upper + t                         # rf_solar_holder_z0(): on the upper shaft's top face (v8.6.0)
    pivot = holder_z0 + holder_h                  # rf_fin_height(): panel plane over the crossbar centre
    notch_x0 = width - SLOT_REAR_WOOD_T*t - t     # rf_solar_notch_x0(), independent of the shafts' rear end
    cx = notch_x0 + t/2                           # rf_panel_cx()
    slope = math.tan(math.radians(SOLAR_PANEL_SLOPE))
    clear = p.get("solar_slot_clearance", 0.2)
    pilot = panel_screw_len(p) - p["solar_panel_thickness"] + 2   # rf_panel_pilot_depth()
    drift = pilot * math.sin(math.radians(SOLAR_PANEL_SLOPE))     # rf_panel_pilot_drift(), signed
    hole_from_front = p.get("shaft_hole_from_front")
    if hole_from_front is None:
        hole_from_front = default_shaft_hole_from_front(p)
    return dict(fin_width=width, shaft_rear_x=rear, shaft_length=length,
                shaft_front_x=rear-length, joint_slot_depth=rear/2,
                upper_shaft_z0=upper, lower_shaft_z0=upper-port_height(p)-t,
                panel_pivot_z=pivot,
                fin_top_front=pivot + (0 - cx)*slope,        # rf_fin_top_front()
                fin_top_rear=pivot + (width - cx)*slope,     # rf_fin_top_rear()
                fin_height=pivot + max((0 - cx)*slope, (width - cx)*slope),  # overall: the taller edge
                solar_holder_height=holder_h,
                solar_holder_z0=holder_z0,
                solar_notch_x0=notch_x0,
                # rf_solar_slot_depth(): half the holder, ending >= t/2 below the band
                solar_slot_depth=min(holder_h/2, holder_h - BAND_H_T*t - t/2),
                band_h=BAND_H_T*t,
                stem_half=(t+clear)/2 + STEM_MARGIN_T*t,     # rf_solar_stem_half()
                end_cut=END_CUT_T*t,
                corner_r=CORNER_R_T*t,
                panel_hole_y=p["solar_panel_width"]/2 - SOLAR_PANEL_HOLE_INSET,
                panel_screw_len=panel_screw_len(p),
                panel_pilot_depth=pilot,
                panel_pilot_drift=drift,
                shaft_hole_from_front=hole_from_front,
                shaft_lock_hole_from_front=hole_from_front - lock_from_clamp(p))


def validate(p: dict[str, float]) -> None:
    for key, value in p.items():
        if not math.isfinite(value):
            raise ValueError(f"{key} must be finite")
        if key == "port_fit_mm":
            if not -10 <= value <= 10:
                raise ValueError("port_fit_mm must be between -10 and 10 mm")
            continue
        if key in ("half_lap_clearance", "solar_slot_clearance", "exploded"):
            if value < 0:
                raise ValueError(f"{key} must be nonnegative")
        elif value <= 0:
            raise ValueError(f"{key} must be positive")
    t, c, s = p["wood_thickness"], p["half_lap_clearance"], p["solar_slot_clearance"]
    d = dimensions(p)
    checks = [
        (p["bottle_height"]>p["cap_height"], "Bottle height must include and exceed cap height"),
        (p["fin_board_width"]>2*t, "Fin board width must exceed twice wood thickness"),
        (d["shaft_front_x"]<0 and d["joint_slot_depth"]>c/2, "Invalid green/yellow overlap"),
        (p["shaft_width"]>t+c, "Green board needs material beside its slot"),
        (c<min(t,p["bottle_diameter"]), "Half-lap clearance is too large"),
        (d["lower_shaft_z0"]-c/2>=2*p["bottle_diameter"]/3, "Lower joint hits diagonal fin edge"),
        (d["fin_width"]>2*p["bottle_diameter"]/3, "Fin diagonal consumes bottom edge"),
        (s<t and d["solar_notch_x0"]>s/2 and d["solar_slot_depth"]>0, "Solar clearance consumes fin material"),
        (d["solar_holder_height"]-d["band_h"]>d["solar_slot_depth"]
         and 2*d["stem_half"]<p["solar_panel_width"], "Solar crossbar T: slot must end below the band"),
        (d["end_cut"]+d["corner_r"]<p["solar_panel_width"]/2-d["stem_half"], "Band arm too short for its end cut and radius"),
        (d["panel_pilot_depth"]*math.cos(math.radians(SOLAR_PANEL_TILT))
         <= d["band_h"]-d["end_cut"]+(SOLAR_PANEL_HOLE_INSET-SOLAR_M3_PILOT_D/2)-2,
         "Panel screw pilot too close to the band-end cut"),
        (abs(d["panel_pilot_drift"])/2+SOLAR_M3_PILOT_D/2<=t/2-2, "Tilted panel pilot breaks out of the crossbar"),
        (p["shaft_hole_diameter"]<p["shaft_width"], "M5 hole wider than the shaft"),
        (d["shaft_lock_hole_from_front"]>p["shaft_hole_diameter"]/2 and
         d["shaft_front_x"]+p["shaft_hole_from_front"]+p["shaft_hole_diameter"]/2<0,
         "Shaft hole must lie inside the forward, unjointed shaft"),
    ]
    for ok, message in checks:
        if not ok:
            raise ValueError(message)


BUNDLE = "Turtle_Rear_Fin.scad"
PARTS = ("assembly", "fin", "solar_holder", "shaft")


def build_scad(overrides: dict[str, float] | None = None, part: str = "assembly") -> str:
    """turtle_body's own Turtle_Rear_Fin.scad bundle (vendored by
    sync_from_turtle_body.py) with the builder's base dimensions written into
    its p_*() functions -- see turtle_body_bundle.py. Replaced the hand-copied
    SCAD template on 2026-12-02 (turtle_body v7.11.0, Turtle v1.1)."""
    p = {**DEFAULTS, **TUNING, "exploded": 0.0}
    if overrides:
        unknown = set(overrides)-set(p)
        if unknown:
            raise ValueError(f"Unknown parameters: {sorted(unknown)}")
        p.update(overrides)
    if part not in PARTS:
        raise ValueError(f"Unknown part: {part}")
    derived_hole = p.get("shaft_hole_from_front") is None
    derived_width = p.get("shaft_width") is None
    p["shaft_hole_from_front"] = dimensions(p)["shaft_hole_from_front"]
    if derived_width:
        p["shaft_width"] = default_shaft_width(p)
    validate(p)
    params = {
        "p_wood_t": p["wood_thickness"],
        "p_bottle_d": p["bottle_diameter"],
        "p_bottle_h": p["bottle_height"],
        "p_bottle_cap_h": p["cap_height"],
        "p_bottle_cap_d": p["cap_diameter"],
        "p_fin_board_w": p["fin_board_width"],
        "p_port_height": port_height(p),
        "p_m5_hole_d": p["shaft_hole_diameter"],
        "p_fit_clearance": p["half_lap_clearance"],
        "p_top_dome_h": p["taper_height"],
        "p_solar_panel_w": p["solar_panel_width"],
        "p_solar_panel_h": p["solar_panel_height"],
        "p_solar_panel_t": p["solar_panel_thickness"],
    }
    # Only an explicit (non-derived) shaft width / hole position overrides
    # the bundle's own derivation; otherwise it derives them itself.
    if not derived_width:
        params["p_rear_shaft_width"] = p["shaft_width"]
    if not derived_hole:
        params["p_rear_shaft_hole_from_front"] = p["shaft_hole_from_front"]
    text = tbb.load_bundle(BUNDLE)
    text = tbb.override_params(text, params)
    text = tbb.override_customizer(text, {
        "half_lap_clearance": p["half_lap_clearance"],
        "solar_slot_clearance": p["solar_slot_clearance"],
        "exploded": p["exploded"],
        "part": part,
    })
    return tbb.stamp(text, f"Hope Turtle rear fin, turtle_body v{DESIGN_VERSION}", {
        k: p[k] for k in (*DEFAULTS, "half_lap_clearance", "solar_slot_clearance", "port_fit_mm", "taper_height")})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    for key in DEFAULTS:
        parser.add_argument("--"+key.replace("_", "-"), type=positive_number)
    for key, default in TUNING.items():
        parser.add_argument("--"+key.replace("_", "-"),
                            type=(finite_number if key == "port_fit_mm"
                                  else nonnegative_number if "clearance" in key else positive_number),
                            default=default)
    parser.add_argument("--exploded", type=nonnegative_number, default=0)
    parser.add_argument("--part", choices=PARTS, default="assembly")
    parser.add_argument("--defaults", action="store_true", help="Use defaults for omitted dimensions")
    parser.add_argument("--output", default="turtle_rear_fin_v2.scad")
    parser.add_argument("--force", action="store_true", help="Replace an existing output file")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    p = {}
    try:
        for key, default in DEFAULTS.items():
            supplied = getattr(args, key)
            p[key] = supplied if supplied is not None else (
                default if args.defaults else ask(key.replace("_", " ").capitalize(), default))
        p.update({key: getattr(args, key) for key in TUNING})
        p["exploded"] = args.exploded
        scad = build_scad(p, args.part)
        output = Path(args.output).expanduser()
        # UTF-8 is explicit, and accidental overwrites are prevented by default.
        with output.open("w" if args.force else "x", encoding="utf-8") as handle:
            handle.write(scad)
    except EOFError:
        parser.error("No interactive input available; supply dimensions or use --defaults")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    d = dimensions(p)
    print(f"Wrote: {output.resolve()}")
    print(f"Shaft length: {d['shaft_length']:g} mm")
    print(f"Complementary joint slot depth: {d['joint_slot_depth']:g} mm")
    print(f"Shaft M5 holes from front (centred): clamp {d['shaft_hole_from_front']:g} mm (TB-07), "
          f"collar lock {d['shaft_lock_hole_from_front']:g} mm")
    print(f"Solar slot width: {p['wood_thickness']+p['solar_slot_clearance']:g} mm")
    print(f"Solar crossbar (T): {p['solar_panel_width']:g} x {d['solar_holder_height']:g} mm; "
          f"fin top {d['fin_top_front']:.1f} -> {d['fin_top_rear']:.1f} mm (panel tilt {SOLAR_PANEL_TILT:g} deg)")
    print(f"Panel W x H x T: {p['solar_panel_width']:g} x {p['solar_panel_height']:g} x {p['solar_panel_thickness']:g} mm")


if __name__ == "__main__":
    main()
