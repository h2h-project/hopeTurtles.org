#!/usr/bin/env python3
"""
Turtle generator - CLI dispatcher
=================================

This is the single entry point Node's utils/ecojoinerGenerator.js invokes
(config.ecojoiner.script). It contains no geometry itself - each wooden
component of the turtle (the six-panel "6FC" Ecojoiner core in
objects/ecojoiner_6fc.py, the back fin attachment, the bottom ballast
attachment, the sail frame) lives in its own module under generator/objects/,
sharing common drawing/font/manifest helpers from generator/common.py.

Upstream contract: every default and formula in generator/ is downstream of
../turtle_body/lib/params.scad (see CLAUDE.md "Turtle Generator" and
generator/SYNC_PLAN.md). Do not change a dimension here without checking it
against that file first.

Object selection: the JSON payload passed via --json may include an
"object_type" key ("6fc", "fin", "ballast", "sails", "sail_cutout" or
"head_fin"); it defaults to
"6fc" for back-compat with any caller that omits it (including this
script's own manual CLI flags below, which only ever build 6FC inputs).

Expected backend usage:
  1. Receive POST fields from /ecojoiners/generate.
  2. Node maps them into the object-specific input shape (see
     utils/ecojoinerGenerator.js::mapFormFields) and writes them to a temp
     JSON file.
  3. Pass that file via --json. Files are saved under
     public/ecojoiner_exports/<job-slug>/.
  4. Return download URLs to the frontend from the printed JSON manifest.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Optional, Sequence

from objects import ecojoiner_6fc, back_fin, ballast, sails, sail_cutout, head_fin, control_tower

OBJECT_MODULES = {
    "6fc": ecojoiner_6fc,
    "fin": back_fin,
    "back_fin": back_fin,
    "ballast": ballast,
    "sails": sails,
    "sail": sails,
    "sail_cutout": sail_cutout,
    "head_fin": head_fin,
    "control_tower": control_tower,
}


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Generate Ecojoiner flatpack exports (PDF, SCAD, SVG, DXF).")
    # Manual/CLI-only flags below build 6FC inputs directly, for ad-hoc use
    # without a --json payload. The web app always supplies --json.
    p.add_argument("--slat-thickness", type=float, default=12.0, help="Wood thickness in mm.")
    p.add_argument("--cap-diameter", type=float, default=31.0, help="Bottle cap diameter in mm (turtle_body p_bottle_cap_d()).")
    p.add_argument("--collar-diameter", type=float, default=34.0, help="Bottle collar diameter in mm (turtle_body p_collar_d()).")
    p.add_argument("--taper-height", type=float, default=62.0, help="Bottle taper height in mm (turtle_body p_top_dome_h()). Used with port allowance.")
    p.add_argument("--port-length", type=float, default=None, help="Optional direct port length in mm. Overrides taper height.")
    p.add_argument("--port-allowance", type=float, default=20.0, help="Extra seating allowance added to taper height.")
    p.add_argument("--port-height", type=float, default=84.0, help="Bottle diameter / port height in mm (turtle_body p_bottle_d()).")
    p.add_argument("--port-fit-mm", type=float, default=0.0, help="Connection fit offset in mm, added to port height (negative = tighter).")
    p.add_argument("--bottle-volume-l", type=float, default=1.5, help="Bottle volume in litres, used for naming/stats.")
    p.add_argument("--bottle-brand", type=str, default="generic", help="Bottle brand, used for naming/stats.")
    p.add_argument("--screw-diameter", type=float, default=5.2, help="M5 bite-hole diameter in mm (turtle_body p_m5_hole_d()).")
    p.add_argument("--fit-clearance", type=float, default=0.20, help="Slot clearance in mm.")
    p.add_argument("--formats", type=str, default="pdf,scad,svg", help="Comma-separated formats: pdf,scad,svg,dxf.")
    p.add_argument("--job-id", type=str, default="", help="Optional job id for stable file naming.")
    p.add_argument("--output-dir", type=Path, default=Path("public/ecojoiner_exports"), help="Output directory root.")
    p.add_argument("--public-url-prefix", type=str, default="/ecojoiner_exports", help="URL prefix matching Express static routing.")
    p.add_argument("--font-dir", type=Path, default=None, help="Optional directory containing Arvo/Mulish fonts.")
    p.add_argument("--json", type=Path, default=None, help="JSON file containing input fields from the frontend. The web app always supplies this.")
    p.add_argument("--dry-run", action="store_true", help="Validate and derive dimensions without writing any files.")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)

    if args.json:
        data = json.loads(args.json.read_text(encoding="utf-8"))
        object_type = str(data.get("object_type") or "6fc")
        module = OBJECT_MODULES.get(object_type, ecojoiner_6fc)
        inputs = module.parse_inputs_from_dict(data)
    else:
        module = ecojoiner_6fc
        inputs = ecojoiner_6fc.EcojoinerInputs(
            slat_thickness=args.slat_thickness,
            cap_diameter=args.cap_diameter,
            collar_diameter=args.collar_diameter,
            taper_height=args.taper_height,
            port_length=args.port_length,
            port_allowance=args.port_allowance,
            port_height=args.port_height + args.port_fit_mm,
            port_fit_mm=args.port_fit_mm,
            bottle_volume_l=args.bottle_volume_l,
            bottle_brand=args.bottle_brand,
            screw_diameter=args.screw_diameter,
            fit_clearance=args.fit_clearance,
            formats=tuple(x.strip().lower() for x in args.formats.split(",") if x.strip()),
            job_id=args.job_id,
        )

    result = module.generate(
        inputs,
        output_root=args.output_dir,
        public_url_prefix=args.public_url_prefix.rstrip("/"),
        font_dir=args.font_dir,
        dry_run=args.dry_run,
    )

    print(json.dumps(result, indent=2))
    return 0 if result.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
