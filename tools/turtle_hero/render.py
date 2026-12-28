#!/usr/bin/env python3
"""Render the hero pictures of the full turtle, with a transparent background.

    python3 tools/turtle_hero/render.py [picture.webp ...]

Reads turtle_sim's Full_Turtle_v1.2.scad (Turtle v1.2, cage-less) ($TURTLE_SIM_DIR, else
~/Repositories/PycharmProjects/turtle_sim) and writes to public/images/:

  turtle-banner-cutout.webp    /turtles/generate: colour-coded parts
  turtle-natural-cutout.webp   /turtles/build: real-life colours, other viewpoint

The real-life colours are patched into a temporary copy of the SCAD.
OpenSCAD can't export transparency, so the same view is rendered on black and on
white and the alpha is solved from the difference. Needs openscad, numpy, Pillow.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
from turtle_view import CAMERA_AZIMUTH, CAMERA_TILT, SAIL_TURN  # noqa: E402

TURTLE_SIM = Path(os.environ.get("TURTLE_SIM_DIR") or Path.home() / "Repositories" / "PycharmProjects" / "turtle_sim")
SCAD = TURTLE_SIM / "Full_Turtle_v1.2.scad"
OUT_DIR = REPO / "public" / "images"
RENDER_PX = 4800          # supersampled: the OpenSCAD preview isn't antialiased
OUT_HEIGHT = 1400

# One wood colour. The viewpoint matters too: from some sides OpenSCAD's fixed
# lights leave half the boards nearly black, which looks like a second wood.
WOOD = "[0.82, 0.62, 0.40]"
# (text in Full_Turtle, replacement). Each must be there, so an upstream change
# fails loudly instead of quietly bringing an old colour back.
NATURAL = [
    ("\nsail_rotation_angle = 0;", "\nsail_rotation_angle = 70;"),   # turn the sails to the light
    ("enable_color_coding = true;", "enable_color_coding = false;"),
    *[(f"function p_wood_shade_{part}", f"function p_wood_shade_{part}() = {WOOD}; //")
      for part in ("sail", "rear_fin", "eco", "ballast", "fin")],
    ("function ct_color_spacer()", f"function ct_color_spacer() = {WOOD}; //"),
    ("function ct_color_board()", "function ct_color_board() = [0.05, 0.42, 0.22]; //"),   # circuit board
    ("function ct_color_plug()", "function ct_color_plug() = [0.16, 0.18, 0.20]; //"),     # black print
    ("color([0.95, 0.55, 0.10]) hugger();", "color([0.95, 0.42, 0.10]) hugger();"),        # Hugger: orange print
    ("function ct_color_cap()", "function ct_color_cap() = [0.94, 0.94, 0.92]; //"),       # cap: white print
    ("color([1.0, 0.25, 0.65])", "color([0.80, 0.10, 0.10])"),                             # buttons
    ("color([1, 1, 1]) sails_native();", "color([1.0, 0.98, 0.90]) sails_native();"),      # canvas sails
    ('color("cyan", 0.40)', "color([0.80, 0.93, 0.98, 0.38])"),                            # clear PET
    ("color([0, 1, 1, 0.90])", "color([0.85, 0.95, 1.0, 0.90])"),
    # Ballast box: grey print. render() avoids a striped preview artefact.
    ("color(enable_color_coding ? [0.86, 0.74, 0.48] : [0.80, 0.80, 0.78])",
     "color([0.45, 0.48, 0.52]) render()"),
    # Solar panel: dark blue, with a grid of cells.
    ("color([0.20, 0.22, 0.24])", """color([0.72, 0.78, 0.84]) rf_panel_frame()
        translate([-solar_panel_height / 2, rear_panel_y0, solar_panel_thickness]) {
            for (i = [1 : 5]) translate([i * solar_panel_height / 6 - 0.6, 4, 0])
                cube([1.2, solar_panel_width - 8, 0.3]);
            for (i = [1 : 3]) translate([4, i * solar_panel_width / 4 - 0.6, 0])
                cube([solar_panel_height - 8, 1.2, 0.3]);
        }
    color([0.08, 0.14, 0.34])"""),
]

# OpenSCAD's light comes from one side of the camera and leaves the banner's near
# faces almost black. So the banner is rendered as a mirror image of a mirrored
# turtle: same picture, lit from the other side.
BANNER = [
    ("\nsail_rotation_angle = 0;", f"\nsail_rotation_angle = {SAIL_TURN};"),
    ('\nif (assembly_view == "full_turtle") {', '\nmirror([1, 0, 0]) if (assembly_view == "full_turtle") {'),
]

# output name -> (camera, SCAD patches, flip the finished picture left-right)
PICTURES = {
    "turtle-banner-cutout.webp": (f"0,0,0,{CAMERA_TILT},0,{-CAMERA_AZIMUTH},2000", BANNER, True),
    "turtle-natural-cutout.webp": ("0,0,0,62,0,215,2000", NATURAL, False),
}


def patched(patches: list) -> str:
    text = SCAD.read_text(encoding="utf-8")
    for old, new in patches:
        if old not in text:
            raise SystemExit(f"Full_Turtle changed; no longer contains: {old}")
        text = text.replace(old, new)
    return text


def shoot(scad: Path, camera: str, scheme: str, tmp: str) -> np.ndarray:
    png = Path(tmp) / f"{scheme}.png"
    subprocess.run(
        ["openscad", "-o", str(png), f"--colorscheme={scheme}", f"--imgsize={RENDER_PX},{RENDER_PX}",
         "--projection=o", "--viewall", "--autocenter", f"--camera={camera}",
         "-D", "show_water=false", str(scad)],
        check=True, capture_output=True,
    )
    return np.asarray(Image.open(png).convert("RGB")).astype(np.float32)


def render(name: str, camera: str, patches: list, flip: bool) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        scad = Path(tmp) / "turtle.scad"
        scad.write_text(patched(patches), encoding="utf-8")
        black, white = (shoot(scad, camera, scheme, tmp) for scheme in ("Starnight", "Nature"))
    bg_black, bg_white = black[0, 0], white[0, 0]
    alpha = np.clip(1 - ((white - black) / (bg_white - bg_black)).mean(2), 0, 1)
    premultiplied = np.clip(black - bg_black * (1 - alpha[..., None]), 0, 255)

    ys, xs = np.where(alpha > 0.02)
    box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    size = (round(OUT_HEIGHT * (box[2] - box[0]) / (box[3] - box[1])), OUT_HEIGHT)

    # Shrink premultiplied, so no background colour bleeds into the edges.
    def shrink(channel):
        return np.asarray(Image.fromarray(channel.astype(np.float32)).resize(size, Image.BOX, box=box))

    a = shrink(alpha)
    rgb = np.dstack([shrink(premultiplied[..., i]) for i in range(3)]) / np.maximum(a, 1e-3)[..., None]
    out = np.dstack([rgb, a * 255]).round().clip(0, 255).astype(np.uint8)
    if flip:
        out = out[:, ::-1].copy()
    Image.fromarray(out, "RGBA").save(OUT_DIR / name, quality=88, method=6)
    print(f"wrote public/images/{name} {size[0]}x{size[1]}")


if __name__ == "__main__":
    wanted = sys.argv[1:] or list(PICTURES)    # e.g. turtle-banner-cutout.webp
    for picture in wanted:
        view, patches, flip = PICTURES[picture]
        render(picture, view, patches, flip)
