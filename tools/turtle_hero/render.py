#!/usr/bin/env python3
"""Render the /turtles/generate hero picture: the full turtle, transparent background.

    python3 tools/turtle_hero/render.py

Reads turtle_body's Full_Turtle_v1.1.scad ($TURTLE_BODY_DIR, else
~/PycharmProjects/turtle_body) and writes public/images/turtle-banner-cutout.webp.
OpenSCAD can't export transparency, so the same view is rendered on black and on
white and the alpha is solved from the difference. Needs openscad, numpy, Pillow.
"""
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
TURTLE_BODY = Path(os.environ.get("TURTLE_BODY_DIR") or Path.home() / "PycharmProjects" / "turtle_body")
SCAD = TURTLE_BODY / "Full_Turtle_v1.1.scad"
OUT = REPO / "public" / "images" / "turtle-banner-cutout.webp"
RENDER_PX = 4800          # supersampled: the OpenSCAD preview isn't antialiased
OUT_HEIGHT = 1400
CAMERA = "0,0,0,62,0,35,2000"


def shoot(scheme: str, tmp: str) -> np.ndarray:
    png = Path(tmp) / f"{scheme}.png"
    subprocess.run(
        ["openscad", "-o", str(png), f"--colorscheme={scheme}", f"--imgsize={RENDER_PX},{RENDER_PX}",
         "--projection=o", "--viewall", "--autocenter", f"--camera={CAMERA}",
         "-D", "show_water=false", str(SCAD)],
        check=True, capture_output=True,
    )
    return np.asarray(Image.open(png).convert("RGB")).astype(np.float32)


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        black, white = shoot("Starnight", tmp), shoot("Nature", tmp)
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
    Image.fromarray(out, "RGBA").save(OUT, quality=88, method=6)
    print(f"wrote {OUT.relative_to(REPO)} {size[0]}x{size[1]}")


if __name__ == "__main__":
    main()
