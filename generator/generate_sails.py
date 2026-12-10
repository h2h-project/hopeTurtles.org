#!/usr/bin/env python3
"""Generate the standalone Hope Turtle sail apparatus as OpenSCAD.

Upstream: ../turtle_body/lib/sail_frame.scad + lib/params.scad. Since
turtle_body v8.0.0 (Turtle v1.2) the frame has no rotating cage: the crossbar
connector sits on a flange coupling that grips the axle above the master cap,
the two crossbar halves hang beside the cap disk under it, the two sail battens
carry both crossbar layers at the top and the bottom rails near their foot,
the bottom rails run in to the printed Hugger ring, two 45 deg braces stiffen
the batten/rail corners, and screw eyes + a cord tie the tips. All joints are
M3. The batten height is derived (no longer an input): its foot is level with
the Hugger, which hangs 3 mm above the Ecojoiner.

The SCAD is turtle_body's own Turtle_Sail_Apparatus.scad bundle (vendored by
sync_from_turtle_body.py) with the builder's bottle and board dimensions
written into its p_*() functions -- see turtle_body_bundle.py.

Wrapped for the web pipeline by generator/objects/sails.py.

    python3 generator/generate_sails.py --output /tmp/sails.scad
"""
import argparse
import math
from pathlib import Path

import turtle_body_bundle as tbb

BUNDLE = "Turtle_Sail_Apparatus.scad"
PARTS = ("assembly", "top_bar_half", "top_bar_connector", "sail_batten",
         "bottom_bars", "braces", "sails")


def build_scad(wood_thickness=12, part="assembly",
               show_hardware=True, enable_color_coding=True,
               bottle_diameter=84, bottle_height=305, cap_diameter=31,
               cap_height=17, collar_diameter=34, top_dome_height=62,
               bottom_dome_height=25):
    """Return self-contained SCAD. Detailed geometry asserts (screw clashes,
    brace screw reach, flange hub in the connector) run in OpenSCAD; the
    Python-side checks are in objects/sails.py::validate_inputs()."""
    values = {}
    for name, value in (("wood_thickness", wood_thickness),
                        ("bottle_diameter", bottle_diameter),
                        ("bottle_height", bottle_height),
                        ("cap_diameter", cap_diameter),
                        ("cap_height", cap_height),
                        ("collar_diameter", collar_diameter),
                        ("top_dome_height", top_dome_height),
                        ("bottom_dome_height", bottom_dome_height)):
        value = float(value)
        if not math.isfinite(value) or value <= 0:
            raise ValueError(name + " must be finite and positive")
        values[name] = value
    if part not in PARTS:
        raise ValueError("Unknown part: " + str(part))
    if values["bottle_height"] <= values["cap_height"]:
        raise ValueError("Bottle height must exceed cap height")
    if values["top_dome_height"] + values["bottom_dome_height"] >= values["bottle_height"]:
        raise ValueError("Dome heights must leave a positive straight body section")
    if not isinstance(show_hardware, bool) or not isinstance(enable_color_coding, bool):
        raise ValueError("Display flags must be boolean")

    text = tbb.load_bundle(BUNDLE)
    text = tbb.override_params(text, {
        "p_wood_t": values["wood_thickness"],
        "p_bottle_d": values["bottle_diameter"],
        "p_bottle_h": values["bottle_height"],
        "p_bottle_cap_d": values["cap_diameter"],
        "p_bottle_cap_h": values["cap_height"],
        "p_collar_d": values["collar_diameter"],
        "p_top_dome_h": values["top_dome_height"],
        "p_bottom_dome_h": values["bottom_dome_height"],
    })
    text = tbb.override_customizer(text, {
        "part": part,
        "show_hardware": show_hardware,
        "enable_color_coding": enable_color_coding,
    })
    return tbb.stamp(text, "Hope Turtle sail apparatus", values)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--wood-thickness", type=float, default=12)
    parser.add_argument("--bottle-diameter", type=float, default=84)
    parser.add_argument("--bottle-height", type=float, default=305)
    parser.add_argument("--cap-diameter", type=float, default=31)
    parser.add_argument("--cap-height", type=float, default=17)
    parser.add_argument("--collar-diameter", type=float, default=34)
    parser.add_argument("--top-dome-height", type=float, default=62)
    parser.add_argument("--bottom-dome-height", type=float, default=25)
    parser.add_argument("--part", choices=PARTS, default="assembly")
    parser.add_argument("--hide-hardware", action="store_true")
    parser.add_argument("--plain-wood", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("Turtle_Sail_Apparatus.scad"))
    parser.add_argument("--force", action="store_true", help="Replace an existing output")
    args = parser.parse_args()
    try:
        result = build_scad(args.wood_thickness, args.part,
                            not args.hide_hardware, not args.plain_wood,
                            args.bottle_diameter, args.bottle_height,
                            args.cap_diameter, args.cap_height,
                            args.collar_diameter, args.top_dome_height,
                            args.bottom_dome_height)
        with args.output.open("w" if args.force else "x", encoding="utf-8") as stream:
            stream.write(result)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print("Generated " + str(args.output))


if __name__ == "__main__":
    main()
