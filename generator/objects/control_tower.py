"""Control tower (3D-printed parts) object.

Upstream: turtle_body lib/control_tower.scad, control_cap.scad, hugger.scad,
control_board.scad, control_board_spacer.scad and sand_ballast.scad
(turtle_body v7.1.0+; the PVC-pipe tower replaced the cut control bottle).
turtle_body v8.0.0 (Turtle v1.2) retired the rotating control cage: the sail
frame rides on the axle's flange coupling, and the printed Hugger ring under
its bottom rails keeps it centred on the pipe. The "hugger" component
replaces "cage". The .scad files written here are turtle_body's own vendored
bundles (generator/turtle_body/scad/), with the builder's bottle written into
the base `p_*()` literals -- the head fin's approach (turtle_body_bundle.py),
so no geometry is copied by hand.

Which parts the bottle actually reaches (turtle_body v7.13.0):

  * plug     -- its bottle-shaped mouth: p_bottle_cap_d() (and the neck,
                p_bottle_neck_d() = cap - 3), p_collar_d(), p_bottle_cap_h().
  * ballast  -- sand tray + lid: p_bottle_d() / p_port_height(),
                p_top_dome_h() -> p_port_length(), and through the ballast
                fin frame p_bottle_h(), p_bottle_cap_h().
  * hugger, cap, boards, spacer -- sized to the PVC pipe (p_ctrl_pipe_*()), not
                the bottle. They are shipped as upstream's bundle, stamped.

The form's print-clearance choice is recorded in the manifest only: no single
upstream parameter is "print clearance" yet (the fits are separate
p_*_clearance() values per joint), so nothing is overridden from it. Wood
thickness (the board spacer, the ballast frame) stays at p_wood_t().

STL: the parts in PREBUILT_STLS don't depend on the bottle, so they are rendered
once at sync time (sync_from_turtle_body.py --render-stls) and copied into the
job. No OpenSCAD runs on the server. A part with no up-to-date STL is delivered
as SCAD instead when only STL was asked for (docs/stl_generation_plan.md).
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from common import DESIGN_VERSION, LICENSE_ID, GeneratedFile, _to_float, _slugify
import turtle_body_bundle as tbb

OBJECT_TYPE = "control_tower"
SUPPORTED_FORMATS = ("scad", "stl")

# turtle_body reference bottle (generator/turtle_body/params.json).
DEFAULTS = {
    "bottle_diameter": 84.0,   # p_bottle_d()
    "bottle_height": 305.0,    # p_bottle_h()
    "cap_diameter": 31.0,      # p_bottle_cap_d()
    "collar_diameter": 34.0,   # p_collar_d()
    "cap_height": 17.0,        # p_bottle_cap_h()
    "taper_height": 62.0,      # p_top_dome_h()
}
NECK_UNDER_CAP_MM = 3.0        # p_bottle_neck_d() = p_bottle_cap_d() - 3

# component key -> [(bundle, customizer overrides, file stem, label, bottle-sized?)]
COMPONENT_FILES = {
    "hugger": [("Hugger.scad", {"part": "print"}, "hugger", "Hugger", False)],
    "cap": [("Control_Tower_Cap.scad", {}, "control_cap", "Control cap", False)],
    "plug": [("control_tower.scad", {"part": "plug"}, "bottom_plug", "Bottom plug", True)],
    "ballast": [
        ("Sand_Ballast_Container_Bottom.scad", {"part": "print"}, "ballast_tray", "Ballast container tray", True),
        ("Sand_Ballast_Container_Lid.scad", {"part": "print"}, "ballast_lid", "Ballast container lid", True),
    ],
    # The board sandwich is wood (the PCB is mounted on it later); builders
    # without a workshop can 3D-print it instead, so each piece is its own
    # file. The two boards differ: +X has its long edges curved to the bore.
    "boards": [
        ("Control_Board.scad", {"part": "print_pos_x"}, "board_a_curved", "Board A (curved edges)", False),
        ("Control_Board.scad", {"part": "print_neg_x"}, "board_b", "Board B", False),
        ("Control_Board_Spacer.scad", {"part": "print"}, "board_spacer", "Board spacer", False),
    ],
}
# File stems shipped as ready-made STLs. Pipe-sized parts only: a bottle-sized
# part has no single STL.
PREBUILT_STLS = ("hugger", "control_cap", "board_a_curved", "board_b", "board_spacer")
STL_DIR = Path(__file__).resolve().parent.parent / "turtle_body" / "stl"
STL_INDEX = STL_DIR / "index.json"     # stem -> sha256 of the SCAD it was rendered from

COMPONENT_ORDER = ("hugger", "cap", "plug", "ballast", "boards")

PART_QUANTITIES = {
    "Hugger": 1,
    "Control Cap": 1,
    "Bottom Plug": 1,
    "Ballast Container Tray": 1,
    "Ballast Container Lid": 1,
    "Board A (curved edges)": 1,
    "Board B": 1,
    "Board Spacer": 1,
}


@dataclass(frozen=True)
class ControlTowerInputs:
    bottle_diameter: float = DEFAULTS["bottle_diameter"]
    bottle_height: float = DEFAULTS["bottle_height"]
    cap_diameter: float = DEFAULTS["cap_diameter"]
    collar_diameter: float = DEFAULTS["collar_diameter"]
    cap_height: float = DEFAULTS["cap_height"]
    taper_height: float = DEFAULTS["taper_height"]
    print_clearance: float = 0.25          # recorded only, see module docstring
    components: Tuple[str, ...] = ("hugger",)
    bottle_brand: str = "generic"
    formats: Tuple[str, ...] = ("scad",)
    job_id: str = ""
    lang: str = "en"


@dataclass(frozen=True)
class ControlTowerDerived:
    neck_diameter: float        # p_bottle_neck_d()
    port_length: float          # p_port_length() = p_top_dome_h() + 20
    components: Tuple[str, ...]


def _str_tuple(raw, default: Tuple[str, ...]) -> Tuple[str, ...]:
    if isinstance(raw, str):
        return tuple(x.strip().lower() for x in raw.split(",") if x.strip())
    if isinstance(raw, (list, tuple)):
        return tuple(str(x).strip().lower() for x in raw if str(x).strip())
    return default


def parse_inputs_from_dict(data: Dict[str, object]) -> ControlTowerInputs:
    """Parse the JSON payload Node sends (utils/ecojoinerGenerator.js::mapControlTowerFields)."""
    kwargs = {k: _to_float(data.get(k), v) for k, v in DEFAULTS.items()}
    return ControlTowerInputs(
        **kwargs,
        print_clearance=_to_float(data.get("print_clearance"), 0.25),
        components=_str_tuple(data.get("components"), ("hugger",)),
        bottle_brand=str(data.get("bottle_brand") or "generic"),
        formats=_str_tuple(data.get("formats"), ("scad",)),
        job_id=str(data.get("job_id") or ""),
        lang=str(data.get("lang") or "en").lower(),
    )


def _plug_errors(inputs: ControlTowerInputs) -> List[str]:
    """Bottle sizes the printed plug cannot be made for. Mirrors the asserts in
    turtle_body lib/bottom_plug.scad control_plug() (v8.5.10), so the builder
    gets a message here instead of a .scad that refuses to render. Values come
    from the vendored params.json; only the board stack is repeated."""
    p = json.loads((STL_DIR.parent / "params.json").read_text(encoding="utf-8"))
    p = p.get("params", p)
    neck_r = (inputs.cap_diameter - NECK_UNDER_CAP_MM) / 2
    plug_cap_d = inputs.cap_diameter - 2 * p["p_plug_port_clearance"]
    disk_r = min(p["p_ctrl_pipe_od"], inputs.bottle_diameter - 2 * p["p_plug_port_clearance"]) / 2
    pocket_r = p["p_insert_shaft_d"] / 2 - p["p_plug_pocket_wall"]
    errors: List[str] = []
    off = "or switch the bottom plug off."
    floor = (p["p_plug_floor_t"] - (pocket_r - neck_r) * p["p_plug_slope_rise"] / (disk_r - neck_r)
             if disk_r > neck_r else 0.0)
    if floor < 2.9:
        errors.append("The printed bottom plug does not fit this bottle: the bottle (about 83mm or wider) "
                      f"or its cap (about 27mm or wider) is too small. Use a larger bottle {off}")
    # USB-C nut recess, in the middle of the hollow outside the -X board:
    # ct_board_x() - gap/2 - ct_board_t() (5) - ct_cheek_clearance() (0.5) - wall
    block_x = p["p_cap_tab_side_offset"] - p["p_cap_tab_width"] / 2 - 5.0 - 0.5 - p["p_plug_pocket_wall"]
    if (pocket_r - block_x) / 2 - p["p_plug_usbc_nut_d"] / 2 < neck_r:
        errors.append(f"The printed bottom plug needs a bottle cap of 31mm or less: use another bottle {off}")
    if inputs.collar_diameter <= plug_cap_d:
        errors.append(f"The printed bottom plug needs a collar wider than the cap: check the collar {off}")
    if inputs.cap_height - p["p_plug_mouth_floor"] <= 2 * p["p_plug_mouth_wall"] + (plug_cap_d / 2 - neck_r):
        errors.append(f"The printed bottom plug needs a cap at least 9mm tall: use another bottle {off}")
    return errors


def validate_inputs(inputs: ControlTowerInputs) -> List[str]:
    errors: List[str] = []

    def in_range(label: str, value: float, low: float, high: float) -> None:
        if value is None or not (low <= value <= high):
            errors.append(f"{label} must be between {low:g} and {high:g} mm.")

    in_range("Bottle diameter", inputs.bottle_diameter, 30, 200)
    in_range("Bottle height", inputs.bottle_height, 100, 600)
    in_range("Cap diameter", inputs.cap_diameter, 10, 80)
    in_range("Collar diameter", inputs.collar_diameter, 10, 90)
    in_range("Cap height", inputs.cap_height, 3, 60)
    in_range("Top taper", inputs.taper_height, 5, 200)
    if not 0 <= inputs.print_clearance <= 1:
        errors.append("Print clearance must be between 0 and 1 mm.")
    if errors:
        return errors

    if inputs.collar_diameter <= inputs.cap_diameter - NECK_UNDER_CAP_MM:
        errors.append("Collar diameter must be larger than the neck (cap diameter - 3mm).")
    if inputs.bottle_height <= inputs.cap_height:
        errors.append("Bottle height must be greater than cap height.")

    unknown = [c for c in inputs.components if c not in COMPONENT_FILES]
    if unknown:
        errors.append(f"Unknown component(s): {', '.join(unknown)}.")
    if not inputs.components:
        errors.append("Choose at least one component.")
    bad_formats = [f for f in inputs.formats if f not in SUPPORTED_FORMATS]
    if bad_formats:
        errors.append(f"Unsupported format(s) for the control tower: {', '.join(bad_formats)}.")
    if not inputs.formats:
        errors.append("Choose at least one file format.")
    if "plug" in inputs.components:
        errors += _plug_errors(inputs)
    return errors


def derive_dimensions(inputs: ControlTowerInputs) -> ControlTowerDerived:
    chosen = tuple(c for c in COMPONENT_ORDER if c in inputs.components)
    return ControlTowerDerived(
        neck_diameter=inputs.cap_diameter - NECK_UNDER_CAP_MM,
        port_length=inputs.taper_height + 20.0,   # p_port_allowance() = 20
        components=chosen,
    )


def make_job_slug(inputs: ControlTowerInputs, derived: ControlTowerDerived) -> str:
    brand = _slugify(inputs.bottle_brand)
    job_id = _slugify(inputs.job_id or uuid.uuid4().hex[:8], fallback=uuid.uuid4().hex[:8])
    return f"ctower_{brand}_{round(inputs.bottle_diameter):g}_{job_id}"


def bottle_overrides(inputs: ControlTowerInputs) -> Dict[str, float]:
    """Base p_*() literals the bottle sets. Everything derived from them
    (neck, port height/length, ballast frame) re-derives inside the bundle."""
    return {
        "p_bottle_d": inputs.bottle_diameter,
        "p_bottle_h": inputs.bottle_height,
        "p_bottle_cap_d": inputs.cap_diameter,
        "p_collar_d": inputs.collar_diameter,
        "p_bottle_cap_h": inputs.cap_height,
        "p_top_dome_h": inputs.taper_height,
    }


def build_scad(inputs: ControlTowerInputs, bundle: str, customizer: Dict[str, object],
               title: str, bottle_sized: bool) -> str:
    text = tbb.load_bundle(bundle)
    stamped: Dict[str, float] = {}
    if bottle_sized:
        overrides = bottle_overrides(inputs)
        text = tbb.override_params(text, overrides)
        stamped = overrides
    if customizer:
        text = tbb.override_customizer(text, customizer)
    if not bottle_sized:
        title += " (sized to the PVC pipe; the same for every bottle)"
    return tbb.stamp(text, f"Hope Turtle control tower: {title}", stamped)


def prebuilt_source(stem: str) -> str:
    """The exact SCAD a prebuilt STL is rendered from."""
    for entries in COMPONENT_FILES.values():
        for bundle, customizer, file_stem, _label, bottle_sized in entries:
            if file_stem == stem:
                if bottle_sized:
                    raise ValueError(f"{stem} follows the bottle and cannot be prebuilt")
                return tbb.override_customizer(tbb.load_bundle(bundle), customizer)
    raise ValueError(f"Unknown control tower part: {stem}")


def source_hash(source: str) -> str:
    # Without the version banner, so a release that leaves a part alone doesn't
    # force a re-render (OpenSCAD's output isn't byte-stable between runs).
    source = re.sub(r"^//\s+Turtle Body version .*\n", "", source, count=1, flags=re.M)
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def prebuilt_stl(stem: str) -> Optional[Path]:
    """The vendored STL, or None if there is none or it predates its SCAD."""
    path = STL_DIR / f"{stem}.stl"
    if stem not in PREBUILT_STLS or not path.is_file() or not STL_INDEX.is_file():
        return None
    index = json.loads(STL_INDEX.read_text(encoding="utf-8"))
    return path if index.get(stem) == source_hash(prebuilt_source(stem)) else None


def stamped_stl(path: Path, stem: str) -> bytes:
    """Binary STL with the design version in its free-text 80-byte header."""
    header = f"Hope Turtle {stem} turtle_body {DESIGN_VERSION} {LICENSE_ID}".encode("ascii")
    return header[:80].ljust(80) + path.read_bytes()[80:]


def generate(
    inputs: ControlTowerInputs,
    output_root: Path,
    public_url_prefix: str = "/ecojoiner_exports",
    font_dir: Optional[Path] = None,
    dry_run: bool = False,
) -> Dict[str, object]:
    errors = validate_inputs(inputs)
    if errors:
        return {"ok": False, "errors": errors}

    d = derive_dimensions(inputs)
    slug = make_job_slug(inputs, d)
    base = {
        "ok": True,
        "object_type": OBJECT_TYPE,
        "design_version": DESIGN_VERSION,
        "license": LICENSE_ID,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "job_slug": slug,
        "inputs": asdict(inputs),
        "derived": asdict(d),
        "notices": [],
    }
    if dry_run:
        return {**base, "dry_run": True, "files": []}

    job_dir = output_root / slug
    job_dir.mkdir(parents=True, exist_ok=True)
    files: List[GeneratedFile] = []

    for component in d.components:
        for bundle, customizer, stem, label, bottle_sized in COMPONENT_FILES[component]:
            stl = prebuilt_stl(stem) if "stl" in inputs.formats else None
            if stl:
                p = job_dir / f"{slug}_{stem}.stl"
                p.write_bytes(stamped_stl(stl, stem))
                files.append(GeneratedFile("stl", f"{label} (STL)", str(p),
                                           f"{public_url_prefix}/{slug}/{p.name}"))
            if "scad" in inputs.formats or not stl:
                p = job_dir / f"{slug}_{stem}.scad"
                p.write_text(build_scad(inputs, bundle, customizer, label, bottle_sized), encoding="utf-8")
                files.append(GeneratedFile("scad", f"{label} (OpenSCAD)", str(p),
                                           f"{public_url_prefix}/{slug}/{p.name}"))

    manifest = {**base, "files": [asdict(f) for f in files]}
    manifest_path = job_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path)
    manifest["manifest_url"] = f"{public_url_prefix}/{slug}/manifest.json"
    return manifest
