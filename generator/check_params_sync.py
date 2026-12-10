#!/usr/bin/env python3
"""Fail if a generator's shared-input default has drifted from turtle_body.

Every generator here keeps its own copy of the handful of dimensions it shares
with turtle_body's `lib/params.scad` -- bottle diameter, wood thickness, cap /
collar diameters, the M6 mounting-hole geometry, and so on. Those copies are
what drifted between turtle_body v1.6 and v1.7 (SYNC_PLAN.md, items S-1..S-4:
"cap 32 vs 31", "screw 4.5 vs 6.4", ...). This script is the alarm: it loads the
vendored `turtle_body/params.json` snapshot and asserts each generator's default
still equals the upstream `p_*()` value it mirrors.

It does NOT check derived geometry -- the formulas in each `derive_dimensions()`
still need a human eye against the matching `lib/*.scad` module after an upstream
release (SYNC_PLAN.md "Verification for any sync item"). It checks the input
layer, which is the layer that silently drifts.

    generator/check_params_sync.py            # exit nonzero on any mismatch
    generator/check_params_sync.py -q         # only print on failure

Run `generator/sync_from_turtle_body.py` first to refresh the snapshot.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PARAMS_JSON = HERE / "turtle_body" / "params.json"

TOL = 1e-6


def _load_params() -> dict:
    if not PARAMS_JSON.is_file():
        raise SystemExit(
            f"check_params_sync: {PARAMS_JSON.relative_to(HERE.parent)} is missing. "
            "Run: python3 generator/sync_from_turtle_body.py"
        )
    return json.loads(PARAMS_JSON.read_text(encoding="utf-8"))


def _checks(p: dict) -> list[tuple[str, str, float, float]]:
    """(param, where, upstream, generator) rows. Import generators lazily so an
    import error is reported as a failed row, not a crash."""
    sys.path.insert(0, str(HERE))
    import common
    import back_fin_generator as bf_ref
    import bottom_ballast_fin_generator as bal_ref
    from objects import ecojoiner_6fc as eco, sails
    from objects import ballast as bal_obj
    import head_fin_generator as hf_ref

    eco_in = eco.EcojoinerInputs()
    eco_derived = eco.derive_dimensions(eco.EcojoinerInputs())
    sail_in = sails.SailsInputs()
    bf = bf_ref.DEFAULTS
    bft = bf_ref.TUNING
    bal = bal_ref.DEFAULTS
    sail_d = sails.derive_dimensions(sail_in)
    hf = hf_ref.DEFAULTS
    hf_d = hf_ref.dimensions({**hf_ref.DEFAULTS, **hf_ref.TUNING})

    # (json param, where it lives here, generator-side value)
    rows = [
        # shared board / slat thickness  -- p_wood_t()
        ("p_wood_t", "6fc EcojoinerInputs.slat_thickness", eco_in.slat_thickness),
        ("p_wood_t", "fin DEFAULTS['wood_thickness']", bf["wood_thickness"]),
        ("p_wood_t", "ballast DEFAULTS['wood_thickness']", bal["wood_thickness"]),
        ("p_wood_t", "sails SailsInputs.wood_thickness", sail_in.wood_thickness),
        # bottle body diameter / Ecojoiner port height  -- p_bottle_d() / p_port_height()
        ("p_port_height", "6fc EcojoinerInputs.port_height", eco_in.port_height),
        ("p_bottle_d", "fin DEFAULTS['bottle_diameter']", bf["bottle_diameter"]),
        ("p_bottle_d", "ballast DEFAULTS['bottle_diameter']", bal["bottle_diameter"]),
        ("p_bottle_d", "sails SailsInputs.bottle_diameter", sail_in.bottle_diameter),
        # ordinary screw-cap diameter  -- p_bottle_cap_d()
        ("p_bottle_cap_d", "6fc EcojoinerInputs.cap_diameter", eco_in.cap_diameter),
        ("p_bottle_cap_d", "fin DEFAULTS['cap_diameter']", bf["cap_diameter"]),
        ("p_bottle_cap_d", "ballast DEFAULTS['cap_diameter']", bal["cap_diameter"]),
        ("p_bottle_cap_d", "sails SailsInputs.cap_diameter", sail_in.cap_diameter),
        # bottle collar diameter  -- p_collar_d()
        ("p_collar_d", "6fc EcojoinerInputs.collar_diameter", eco_in.collar_diameter),
        ("p_collar_d", "sails SailsInputs.collar_diameter", sail_in.collar_diameter),
        # total bottle height  -- p_bottle_h()
        ("p_bottle_h", "fin DEFAULTS['bottle_height']", bf["bottle_height"]),
        ("p_bottle_h", "ballast DEFAULTS['bottle_height']", bal["bottle_height"]),
        ("p_bottle_h", "sails SailsInputs.bottle_height", sail_in.bottle_height),
        # ordinary screw-cap height  -- p_bottle_cap_h()
        ("p_bottle_cap_h", "fin DEFAULTS['cap_height']", bf["cap_height"]),
        ("p_bottle_cap_h", "ballast DEFAULTS['cap_height']", bal["cap_height"]),
        ("p_bottle_cap_h", "sails SailsInputs.cap_height", sail_in.cap_height),
        # shared fin-system stock width  -- p_fin_board_w()
        ("p_fin_board_w", "fin DEFAULTS['fin_board_width']", bf["fin_board_width"]),
        ("p_fin_board_w", "ballast DEFAULTS['fin_board_width']", bal["fin_board_width"]),
        # solar panel  -- p_solar_panel_w/h/t()
        ("p_solar_panel_w", "fin DEFAULTS['solar_panel_width']", bf["solar_panel_width"]),
        ("p_solar_panel_h", "fin DEFAULTS['solar_panel_height']", bf["solar_panel_height"]),
        ("p_solar_panel_t", "fin DEFAULTS['solar_panel_thickness']", bf["solar_panel_thickness"]),
        # M5 bite hole  -- p_m5_hole_d() (p_m5_clearance_d() in v5.0.0, p_m6_clearance_d() before)
        ("p_m5_hole_d", "6fc EcojoinerInputs.screw_diameter", eco_in.screw_diameter),
        ("p_m5_hole_d", "fin TUNING['shaft_hole_diameter']", bft["shaft_hole_diameter"]),
        ("p_m5_hole_d", "ballast MOUNT_HOLE_DIAMETER", bal_ref.MOUNT_HOLE_DIAMETER),
        # rear-fin shaft length  -- p_rear_shaft_len() (418 since v5.3.0)
        ("p_rear_shaft_len", "fin dimensions(DEFAULTS+TUNING)['shaft_length']",
         bf_ref.dimensions({**bf, **bft})["shaft_length"]),
        ("p_rear_shaft_hole_from_front", "fin dimensions(DEFAULTS+TUNING)['shaft_hole_from_front']",
         bf_ref.dimensions({**bf, **bft})["shaft_hole_from_front"]),
        # rear-fin shaft width == John height  -- p_rear_shaft_width() (60 since v5.4.0)
        ("p_rear_shaft_width", "fin default_shaft_width(DEFAULTS)", bf_ref.default_shaft_width({**bf, **bft})),
        # solar crossbar T + tilted panel (turtle_body v7.8.0-v7.10.3)
        ("p_solar_m3_pilot_d", "fin SOLAR_M3_PILOT_D", bf_ref.SOLAR_M3_PILOT_D),
        ("p_solar_panel_tilt", "fin SOLAR_PANEL_TILT", bf_ref.SOLAR_PANEL_TILT),
        ("p_solar_panel_tilt_dir", "fin SOLAR_PANEL_TILT_DIR", bf_ref.SOLAR_PANEL_TILT_DIR),
        ("p_solar_panel_hole_inset", "fin SOLAR_PANEL_HOLE_INSET", bf_ref.SOLAR_PANEL_HOLE_INSET),
        ("p_solar_holder_h", "fin solar_holder_height(DEFAULTS)", bf_ref.solar_holder_height(bf)),
        ("p_solar_panel_screw_len", "fin panel_screw_len(DEFAULTS)", bf_ref.panel_screw_len(bf)),
        ("p_solar_holder_band_h", "fin BAND_H_T * t", bf_ref.BAND_H_T * bf["wood_thickness"]),
        ("p_solar_holder_stem_margin", "fin STEM_MARGIN_T * t", bf_ref.STEM_MARGIN_T * bf["wood_thickness"]),
        ("p_solar_holder_end_cut", "fin END_CUT_T * t", bf_ref.END_CUT_T * bf["wood_thickness"]),
        ("p_solar_holder_corner_r", "fin CORNER_R_T * t", bf_ref.CORNER_R_T * bf["wood_thickness"]),
        # ballast core slats follow the John  -- p_ballast_core_w() / p_ballast_slat_spacing()
        ("p_ballast_core_w", "ballast derive_dimensions().slat_width", bal_obj.derive_dimensions(bal_obj.BallastInputs()).slat_width),
        ("p_ballast_slat_spacing", "ballast derive_dimensions() slot centre spacing",
         (lambda dd: dd.right_slot_center - dd.left_slot_center)(bal_obj.derive_dimensions(bal_obj.BallastInputs()))),
        # M5 clamp hardware drawn on the 6FC PDF  -- p_m5_*()
        ("p_m5_bolt_d", "6fc HW_BOLT_D", eco.HW_BOLT_D),
        ("p_m5_bolt_len", "6fc HW_BOLT_LEN", eco.HW_BOLT_LEN),
        ("p_m5_bolt_len", "6fc derive_dimensions().clamp_bolt_len", eco_derived.clamp_bolt_len),
        ("p_m5_head_d", "6fc HW_HEAD_D", eco.HW_HEAD_D),
        ("p_m5_head_h", "6fc HW_HEAD_H", eco.HW_HEAD_H),
        ("p_m5_acorn_af", "6fc HW_ACORN_AF", eco.HW_ACORN_AF),
        ("p_m5_acorn_h", "6fc HW_ACORN_H", eco.HW_ACORN_H),
        ("p_m5_acorn_h", "common.M5_ACORN_H_MM", common.M5_ACORN_H_MM),
        ("p_m5_acorn_thread_depth", "common.M5_ACORN_THREAD_MM", common.M5_ACORN_THREAD_MM),
        # Collar lock (turtle_body v7.0.0)  -- p_eco_lock_*(); replaces the
        # p_eco_screw_pair_offset() rows (that value now feeds only the pressor).
        ("p_eco_lock_bolt_len", "6fc HW_LOCK_BOLT_LEN", eco.HW_LOCK_BOLT_LEN),
        ("p_eco_lock_bolt_len", "6fc derive_dimensions().lock_bolt_len", eco_derived.lock_bolt_len),
        ("p_eco_lock_tip_gap", "common.LOCK_TIP_GAP_MM", common.LOCK_TIP_GAP_MM),
        ("p_bottle_collar_h", "common.BOTTLE_COLLAR_H_MM", common.BOTTLE_COLLAR_H_MM),
        ("p_bottle_neck_h", "common.BOTTLE_NECK_H_MM", common.BOTTLE_NECK_H_MM),
        ("p_eco_lock_collar_allow", "common.LOCK_COLLAR_ALLOW_MM", common.LOCK_COLLAR_ALLOW_MM),
        ("p_m5_hole_d", "common.M5_BITE_HOLE_D_MM", common.M5_BITE_HOLE_D_MM),
        ("p_eco_lock_slot_clear", "6fc derive_dimensions().lock_slot_clear", eco_derived.lock_slot_clear),
        ("p_eco_lock_x", "6fc derive_dimensions().lock_x", eco_derived.lock_x),
        ("p_eco_lock_from_clamp", "fin clamp - lock hole from front",
         (lambda dd: dd["shaft_hole_from_front"] - dd["shaft_lock_hole_from_front"])(bf_ref.dimensions({**bf, **bft}))),
        ("p_eco_lock_from_clamp", "head_fin clamp - lock hole from front",
         hf_d["slat_hole_from_front"] - hf_d["slat_lock_hole_from_front"]),
        ("p_eco_lock_from_clamp", "ballast clamp - lock hole from top",
         (lambda dd: dd.mount_hole_from_top - dd.lock_hole_from_top)(bal_obj.derive_dimensions(bal_obj.BallastInputs()))),
        # John mounting-hole inset  -- p_screw_side_offset()
        ("p_screw_side_offset", "6fc derive_dimensions().screw_side_offset", eco_derived.screw_side_offset),
        ("p_screw_side_offset", "fin SCREW_SIDE_OFFSET", bf_ref.SCREW_SIDE_OFFSET),
        ("p_screw_side_offset", "common.SCREW_SIDE_OFFSET_MM", common.SCREW_SIDE_OFFSET_MM),
        ("p_screw_side_offset", "ballast MOUNT_HOLE_SCREW_SIDE_OFFSET", bal_ref.MOUNT_HOLE_SCREW_SIDE_OFFSET),
        # port seating allowance  -- p_port_allowance()
        ("p_port_allowance", "6fc common.DEFAULT_PORT_ALLOWANCE_MM", common.DEFAULT_PORT_ALLOWANCE_MM),
        ("p_port_allowance", "6fc EcojoinerInputs.port_allowance", eco_in.port_allowance),
        # wood-joint fit clearance  -- p_fit_clearance()
        ("p_fit_clearance", "6fc EcojoinerInputs.fit_clearance", eco_in.fit_clearance),
        # bottle top / bottom dome heights  -- p_top_dome_h() / p_bottom_dome_h()
        ("p_top_dome_h", "6fc EcojoinerInputs.taper_height", eco_in.taper_height),
        ("p_top_dome_h", "common.DEFAULT_TAPER_HEIGHT_MM", common.DEFAULT_TAPER_HEIGHT_MM),
        ("p_top_dome_h", "sails SailsInputs.top_dome_height", sail_in.top_dome_height),
        ("p_bottom_dome_h", "sails SailsInputs.bottom_dome_height", sail_in.bottom_dome_height),
        # sail frame, turtle_body v8.0.0 (Turtle v1.2, cage-less)  -- p_sail_*(), p_hugger_*(), p_flange_*()
        ("p_side_batten_radial_t", "sails derive_dimensions().batten_thickness", sail_d.batten_thickness),
        ("p_top_crossbar_w", "sails TOP_BAR_WIDTH", sails.TOP_BAR_WIDTH),
        ("p_side_batten_w", "sails BATTEN_WIDTH", sails.BATTEN_WIDTH),
        ("p_sail_m3_pilot_d", "sails SAIL_M3_PILOT_D", sails.SAIL_M3_PILOT_D),
        ("p_sail_m3_clear_d", "sails SAIL_M3_CLEAR_D", sails.SAIL_M3_CLEAR_D),
        ("p_sail_connector_axle_hole_d", "sails CONNECTOR_AXLE_HOLE_D", sails.CONNECTOR_AXLE_HOLE_D),
        ("p_sail_connector_overhang", "sails CONNECTOR_OVERHANG", sails.CONNECTOR_OVERHANG),
        ("p_bottom_rail_bottle_clearance", "sails BOTTOM_RAIL_BOTTLE_CLEARANCE", sails.BOTTOM_RAIL_BOTTLE_CLEARANCE),
        ("p_sail_batten_top_margin", "sails BATTEN_TOP_MARGIN", sails.BATTEN_TOP_MARGIN),
        ("p_sail_half_disk_clear", "sails HALF_DISK_CLEAR", sails.HALF_DISK_CLEAR),
        ("p_sail_half_tab", "sails HALF_TAB", sails.HALF_TAB),
        ("p_ctrl_pipe_od", "sails PIPE_OD", sails.PIPE_OD),
        ("p_ctrl_pipe_len", "sails PIPE_LEN", sails.PIPE_LEN),
        ("p_cap_master_lip", "sails CAP_MASTER_LIP", sails.CAP_MASTER_LIP),
        ("p_cap_master_roof_t", "sails CAP_MASTER_ROOF_T", sails.CAP_MASTER_ROOF_T),
        ("p_cap_roof_t", "sails PLUG_ROOF_T", sails.PLUG_ROOF_T),
        ("p_bottle_neck_h", "sails BOTTLE_NECK_H", sails.BOTTLE_NECK_H),
        ("p_bottle_collar_h", "sails BOTTLE_COLLAR_H", sails.BOTTLE_COLLAR_H),
        ("p_ptfe_washer_t", "sails PTFE_WASHER_T", sails.PTFE_WASHER_T),
        ("p_flange_t", "sails FLANGE_T", sails.FLANGE_T),
        ("p_flange_hub_d", "sails FLANGE_HUB_D", sails.FLANGE_HUB_D),
        ("p_flange_hub_h", "sails FLANGE_HUB_H", sails.FLANGE_HUB_H),
        ("p_flange_hub_bore_clear", "sails FLANGE_HUB_BORE_CLEAR", sails.FLANGE_HUB_BORE_CLEAR),
        ("p_flange_hub_screw_z", "sails FLANGE_HUB_SCREW_Z", sails.FLANGE_HUB_SCREW_Z),
        ("p_flange_hole_pcd", "sails FLANGE_HOLE_PCD", sails.FLANGE_HOLE_PCD),
        ("p_flange_hub_key_hole_d", "sails FLANGE_HUB_KEY_HOLE_D", sails.FLANGE_HUB_KEY_HOLE_D),
        ("p_hugger_id", "sails HUGGER_ID", sails.HUGGER_ID),
        ("p_hugger_wall", "sails HUGGER_WALL", sails.HUGGER_WALL),
        ("p_hugger_h", "sails HUGGER_H", sails.HUGGER_H),
        ("p_hugger_lug_gap", "sails HUGGER_LUG_GAP", sails.HUGGER_LUG_GAP),
        ("p_hugger_eco_clearance", "sails HUGGER_ECO_CLEARANCE", sails.HUGGER_ECO_CLEARANCE),
        ("p_hugger_bolt_len", "sails HUGGER_BOLT_LEN", sails.HUGGER_BOLT_LEN),
        ("p_hugger_bolt_washer", "sails HUGGER_BOLT_WASHER", sails.HUGGER_BOLT_WASHER),
        ("p_hugger_nut_t", "sails HUGGER_NUT_T", sails.HUGGER_NUT_T),
        ("p_sail_brace_leg", "sails BRACE_LEG", sails.BRACE_LEG),
        ("p_sail_brace_w", "sails BRACE_W", sails.BRACE_W),
        ("p_sail_brace_screw_len", "sails BRACE_SCREW_LEN", sails.BRACE_SCREW_LEN),
        ("p_sail_brace_cb_d", "sails BRACE_CB_D", sails.BRACE_CB_D),
        ("p_sail_brace_cb_floor", "sails BRACE_CB_FLOOR", sails.BRACE_CB_FLOOR),
        ("p_sail_eye_shank", "sails EYE_SHANK", sails.EYE_SHANK),
        ("p_sail_eye_pilot_d", "sails EYE_PILOT_D", sails.EYE_PILOT_D),
        ("p_sail_rb_screw_len", "sails RB_SCREW_LEN", sails.RB_SCREW_LEN),
        ("p_sail_bl_screw_len", "sails BL_SCREW_LEN", sails.BL_SCREW_LEN),
        ("p_sail_bl_screw_y", "sails BL_SCREW_Y", sails.BL_SCREW_Y),
        ("p_sail_hc_screw_len", "sails HC_SCREW_LEN", sails.HC_SCREW_LEN),
        ("p_sail_tb_screw_len", "sails TB_SCREW_LEN", sails.TB_SCREW_LEN),
        ("p_sail_tb_screw_y", "sails TB_SCREW_Y", sails.TB_SCREW_Y),
        ("p_ctrl_cap_face_above_eco", "sails derive_dimensions().cap_above_eco", sail_d.cap_above_eco),
        ("p_sail_batten_r", "sails derive_dimensions().batten_r", sail_d.batten_r),
        ("p_sail_half_inner_r", "sails derive_dimensions().half_inner_r", sail_d.half_inner_r),
        ("p_sail_half_tip_r", "sails derive_dimensions().half_tip_r", sail_d.half_tip_r),
        ("p_sail_rail_inner_r", "sails derive_dimensions().rail_inner_r", sail_d.rail_inner_r),
        ("p_sail_rail_tip_r", "sails derive_dimensions().rail_tip_r", sail_d.rail_tip_r),
        # head fin (v5.8.0+, experimental)  -- p_head_*() / shared inputs
        ("p_wood_t", "head_fin DEFAULTS['wood_thickness']", hf["wood_thickness"]),
        ("p_bottle_d", "head_fin DEFAULTS['bottle_diameter']", hf["bottle_diameter"]),
        ("p_bottle_h", "head_fin DEFAULTS['bottle_height']", hf["bottle_height"]),
        ("p_bottle_cap_h", "head_fin DEFAULTS['cap_height']", hf["cap_height"]),
        ("p_fin_board_w", "head_fin DEFAULTS['fin_board_width']", hf["fin_board_width"]),
        ("p_m5_hole_d", "head_fin TUNING['slat_hole_diameter']", hf_ref.TUNING["slat_hole_diameter"]),
        ("p_fit_clearance", "head_fin TUNING['half_lap_clearance']", hf_ref.TUNING["half_lap_clearance"]),
        ("p_head_fin_w", "head_fin dimensions()['fin_width']", hf_d["fin_width"]),
        ("p_head_fin_h", "head_fin dimensions()['fin_height']", hf_d["fin_height"]),
        ("p_head_fin_heel_x", "head_fin dimensions()['heel_x']", hf_d["heel_x"]),
        ("p_head_fin_toe_h", "head_fin dimensions()['toe_h']", hf_d["toe_h"]),
        ("p_head_fin_drop", "head_fin dimensions()['drop']", hf_d["drop"]),
        ("p_head_fin_forefoot_setback", "head_fin dimensions()['setback']", hf_d["setback"]),
        ("p_head_slat_overlap", "head_fin dimensions()['overlap']", hf_d["overlap"]),
        ("p_head_half_lap_engagement", "head_fin dimensions()['joint_meet_x']", hf_d["joint_meet_x"]),
        ("p_head_slat_len", "head_fin dimensions()['slat_length']", hf_d["slat_length"]),
        ("p_head_slat_width", "head_fin dimensions()['slat_width']", hf_d["slat_width"]),
        ("p_head_slat_hole_from_front", "head_fin dimensions()['slat_hole_from_front']", hf_d["slat_hole_from_front"]),
    ]

    out = []
    for param, where, value in rows:
        if param not in p:
            out.append((param, where, float("nan"), float(value)))
            continue
        out.append((param, where, float(p[param]), float(value)))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("-q", "--quiet", action="store_true", help="print only on failure")
    args = ap.parse_args(argv)

    p = _load_params()
    try:
        rows = _checks(p)
    except Exception as exc:  # noqa: BLE001 -- surface any import/eval failure as a hard fail
        print(f"check_params_sync: could not evaluate generator defaults: {exc}")
        return 2

    # params.json carries OpenSCAD's echo, 6 significant digits, so a
    # repeating fraction (406.333... at the 95 mm board) is compared at that
    # precision, not absolutely.
    def _tol(up):
        return max(TOL, abs(up) * 5e-6) if up == up else TOL
    mismatches = [r for r in rows if not abs(r[2] - r[3]) <= _tol(r[2]) or r[2] != r[2]]
    width = max(len(r[0]) for r in rows)

    if not args.quiet or mismatches:
        print(f"turtle_body {p.get('version', '?')}  --  {len(rows)} shared-input checks\n")
        for param, where, up, gen in rows:
            ok = abs(up - gen) <= _tol(up) and up == up
            mark = "ok  " if ok else "DRIFT"
            note = "" if ok else f"   upstream={up:g}  generator={gen:g}"
            print(f"  {mark} {param:<{width}}  {where}{note}")

    if mismatches:
        print(
            f"\n{len(mismatches)} value(s) drifted from turtle_body {p.get('version', '?')}. "
            "Update the generator default (cite the p_*() name) or, if the generator's "
            "rule is the one lib should adopt, lift it upstream -- see SYNC_PLAN.md."
        )
        return 1
    if not args.quiet:
        print(f"\nall {len(rows)} shared inputs match turtle_body {p.get('version', '?')}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
