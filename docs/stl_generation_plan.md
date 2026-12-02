# STL generation plan — control tower

Status: **planned, not started** (written 2026-12-02).
Page: `/turtles/generate_control_tower`. Generator: `generator/objects/control_tower.py`.

## Where we are

The control tower generator writes **SCAD only**, one file per chosen component, each built
from a vendored turtle_body bundle (`generator/turtle_body/scad/`) with the builder's bottle
written into the base `p_*()` literals. The STL toggle on the page is disabled with a
"Coming soon" badge.

Not every part depends on the bottle (turtle_body v7.13.0):

| Component | Files | Follows the bottle? |
|---|---|---|
| Turtle cage | `Control_Tower_Cage.scad` (`part="print"`) | No — pipe-sized |
| Control cap | `Control_Tower_Cap.scad` | No — pipe-sized |
| Bottom plug | `control_tower.scad` (`part="plug"`) | **Yes** — mouth: `p_bottle_cap_d`, `p_collar_d`, `p_bottle_cap_h` |
| Ballast container | `Sand_Ballast_Container_Bottom.scad` + `_Lid.scad` | **Yes** — `p_bottle_d`, `p_bottle_h`, `p_top_dome_h` |
| Circuit boards + spacer | `Control_Board.scad` (`part="pair"`), `Control_Board_Spacer.scad` | No — pipe-sized (and not printed: board outline reference + wooden spacer) |

### Measured render times

OpenSCAD 2021.01 (CGAL), dev machine, 90 mm test bottle, `openscad -o part.stl part.scad`:

| Part | Time | STL size |
|---|---|---|
| Cage | 84.5 s | 12.9 MB (ASCII) |
| Control cap | 13.6 s | 1.7 MB |
| Bottom plug | 3.6 s | 0.8 MB |
| Circuit boards | 2.5 s | 0.6 MB |
| Ballast tray | 0.9 s | 0.1 MB |
| Ballast lid | 0.5 s | 0.05 MB |
| Board spacer | 0.3 s | 0.1 MB |

All rendered with no upstream `assert()` failures. The generator timeout
(`ECOJOINER_TIMEOUT_MS`, default 30 s) is shorter than the cage render alone.

## Approach

**Use the OpenSCAD CLI, not pure Python.** These are curved, revolved, filleted solids defined
in turtle_body's SCAD. Re-modelling them with `trimesh`/`shapely` would mean hand-copying
geometry and breaking the "turtle_body is the source of truth" rule. (The pure-Python STL idea
in CLAUDE.md's backlog is for the *flat wooden* parts and stays separate.)

**Split the parts by whether they follow the bottle:**

- **Fixed parts** (cage, cap, boards, spacer): render once per turtle_body release, vendor the
  STLs, and copy them into the job folder. No per-request render.
- **Bottle-sized parts** (plug, ballast tray + lid): render per request. About 5 s total even on
  the old OpenSCAD.

## Steps

### Step 1 — Install a modern OpenSCAD on the production server

- Install an OpenSCAD build with the Manifold backend (2024.x+ development snapshot or a later
  release; AppImage is fine) on the server.
- Add `ECOJOINER_OPENSCAD` (path to the binary) to `.env.example` and `config/env.js`
  (`config.ecojoiner.openscad`), defaulting to `openscad` on `PATH`.
- Extend `checkGeneratorHealth()` in `utils/ecojoinerGenerator.js` to probe
  `openscad --version` and warn (not fail) if it is missing. SCAD export must keep working
  without it.
- Re-time the seven renders with `--backend=manifold` and record them in this doc.
  If the cage comes in under a few seconds, Step 2 becomes optional.

### Step 2 — Prebuilt STLs for the fixed parts

- In `generator/sync_from_turtle_body.py`, add a vendoring step for prebuilt STLs into
  `generator/turtle_body/stl/`. Two options:
  1. Copy turtle_body's `stls_v1.1/` exports. These are currently **v7.11.1** — they must be
     re-exported upstream (`build/export_stl.py`) at the vendored version first, and the
     sync should refuse a version mismatch.
  2. Render them here from the vendored bundles (a `--render-stls` flag on the sync script,
     needs OpenSCAD on the dev machine), so they always match `VERSION`.
  Option 2 is preferred: one source, no version skew.
- Board outlines: decide whether to ship STLs at all (the boards are PCBs, not printed). The
  spacer is wood; an STL is still useful as a reference. Probably: spacer yes, boards no.
- Use **binary** STL (the cage is ~13 MB as ASCII).
- `--check` should flag stale STLs the same way it flags stale bundles.

### Step 3 — STL writer in `control_tower.py`

- Add `"stl"` to `SUPPORTED_FORMATS`.
- For each chosen component:
  - fixed part → copy `generator/turtle_body/stl/<name>.stl` into the job folder;
  - bottle-sized part → write the SCAD to a temp file (or the job folder), then
    `subprocess.run([openscad, "-o", out.stl, "--export-format", "binstl", in.scad],
    timeout=...)`, **no shell**, args never derived from user text (the job slug is already
    slugified).
- If OpenSCAD is missing or a render fails, return a clear error
  (`"STL export is not available on this server"`) rather than a partial job; keep the SCAD
  path untouched.
- Add each STL to the manifest as `GeneratedFile("stl", ...)`, file stems matching the SCAD
  stems (`_cage.stl`, `_bottom_plug.stl`, ...) so the page's label map works unchanged.
- Check output: non-empty file and, optionally, bounding box within expected limits (turtle_body
  `build/export_stl.py` has `stl_bounds()` to borrow from).

### Step 4 — Node side

- `utils/ecojoinerGenerator.js`: add `'stl'` to `CONTROL_TOWER_FORMATS`.
- Timeout: renders run inside the generator call, so either raise the timeout for
  `control_tower` jobs only (e.g. 120 s) or move to Step 6. Don't raise it for the wooden
  generators.
- Rate limiting: STL renders are CPU-heavy. Add a stricter limiter for control-tower STL jobs
  (or a single-render-at-a-time queue) so a few users can't saturate the server.
- Map an `openscad` / `STL export is not available` failure to a friendly message, like the
  existing reportlab/ezdxf messages in `runGenerator()`.

### Step 5 — Page

- `views/generate_control_tower.ejs`: re-enable `cb-fmt-stl`, drop its "Coming soon" badge,
  make STL checked by default (SCAD optional).
- `public/js/control-tower-generate.js`: extend `FILE_LABELS` patterns to match `.stl` as well
  as `.scad` (e.g. `/_cage\.(scad|stl)$/`).
- Longer wait: show a "this can take up to a minute" hint while generating.
- Update `cbgen_res_ready_lede` in `locales/en.json`: it currently tells users to export STL
  themselves in OpenSCAD.

### Step 6 — (If needed) background jobs

Only if renders still take more than ~30 s after Step 1:

- `POST /generate` returns a job id immediately, rendering runs in the background, and the page
  polls `GET /api/ecojoiner/jobs/:id` (or reads `manifest.json` when it appears).
- Limit concurrency (one or two OpenSCAD processes at a time).

### Step 7 — Print clearance (separate design decision)

The form's Tight / Standard / Loose clearance (0.15 / 0.25 / 0.4 mm) is recorded in the manifest
but **not applied**: turtle_body has no single print-clearance parameter. The fits are
separate values (`p_insert_shaft_radial_clearance()`, `p_cap_cage_radial_clearance()`,
`ct_cheek_clearance()`, ...). Decide **in turtle_body** which ones the setting should drive
(ideally a new `p_print_clearance()` they derive from), then override that one literal here.
Don't invent the mapping in this repo.

### Step 8 — Docs and tidy-up

- CLAUDE.md: update the `control_tower.py` row (STL supported, OpenSCAD dependency) and the
  "Safety rules" paragraph (OpenSCAD is now invoked, argv-only, no shell).
- `generator/turtle_body/README.md`: document `stl/`.
- `generator/SYNC_LOG.md`: note that a turtle_body bump now also means refreshing the
  prebuilt STLs.
- Consider removing the **wall thickness** and **cut height** fields from the form: no
  v1.1 part uses them (left over from the cut-bottle control tower).

## Open questions

- Which OpenSCAD build goes on the server, and how is it updated?
- Should fixed-part STLs live in git (~5 MB binary) or be fetched at deploy time?
- Ship board-outline STLs at all?
