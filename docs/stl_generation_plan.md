# STL generation plan — control tower

Status: **in progress.** STL export works for the Hugger, control cap and
board sandwich (2026-12-03; not committed or deployed yet).

> **2026-12-10, turtle_body v8.0.0 (Turtle v1.2):** the cage is retired. The **Hugger**
> (`Hugger.scad`, `part="print"`, pipe-sized) replaces it as a component and a prebuilt STL.
> The cage timings and speed-up notes below are history.

- [x] Step 0: faster SCAD upstream.
- [x] Step 2: prebuilt STLs for all fixed parts. The boards and spacer got flat print poses in
  turtle_body v7.14.3.
- [x] Steps 3–5 for the fixed parts: generator, server and page.
- [ ] Step 1: OpenSCAD on the server (next).
- [ ] Steps 3–5 for the bottle-sized parts: plug and ballast container, rendered per request.
- [ ] Steps 6–8.

Until a part has an STL, choosing STL delivers its SCAD instead.
Page: `/turtles/generate_control_tower`. Generator: `generator/objects/control_tower.py`.

## Where we are

The control tower generator writes **SCAD only**, one file per chosen component, each built
from a vendored turtle_body bundle (`generator/turtle_body/scad/`) with the builder's bottle
written into the base `p_*()` literals. (This section describes the state before
2026-12-03.)

Not every part depends on the bottle (turtle_body v7.13.0):

| Component | Files | Follows the bottle? |
|---|---|---|
| Hugger (replaced the cage, v8.0.0) | `Hugger.scad` (`part="print"`) | No — pipe-sized |
| Control cap | `Control_Tower_Cap.scad` | No — pipe-sized |
| Bottom plug | `control_tower.scad` (`part="plug"`) | **Yes** — mouth: `p_bottle_cap_d`, `p_collar_d`, `p_bottle_cap_h` |
| Ballast container | `Sand_Ballast_Container_Bottom.scad` + `_Lid.scad` | **Yes** — `p_bottle_d`, `p_bottle_h`, `p_top_dome_h` |
| Board sandwich | `Control_Board.scad` (`part="board_pos_x"` = board A, curved edges; `"board_neg_x"` = board B), `Control_Board_Spacer.scad` | No — pipe-sized |

The board sandwich is **wood** (two boards + the spacer); the PCB is mounted on it later. Builders
without carpentry access get the option to **3D-print** all three pieces, so they are real
printable parts here, not reference outlines.

### Measured render times

OpenSCAD 2021.01 (CGAL), dev machine, 90 mm test bottle, `openscad -o part.stl part.scad`:

| Part | Time | STL size |
|---|---|---|
| Cage | 84.5 s → **9.1 s** since v7.13.1 | 12.9 → 1.8 MB (ASCII) |
| Control cap | 13.6 s → **7.1 s** since v7.13.1 | 1.7 MB |
| Bottom plug | 3.6 s | 0.8 MB |
| Boards (old "pair" view) | 2.5 s | 0.6 MB |
| Ballast tray | 0.9 s | 0.1 MB |
| Ballast lid | 0.5 s | 0.05 MB |
| Board spacer | 0.3 s | 0.1 MB |

All rendered with no upstream `assert()` failures. Before v7.13.1 the generator timeout
(`ECOJOINER_TIMEOUT_MS`, default 30 s) was shorter than the cage render alone.

### Why the cage is slow (measured)

The cage bundle rendered *everything* at `curve_segments = 120`, including the eight Ø9 bearing
hemispheres (`sphere(d = bump_d, $fn = nn)` intersected with a cube: ~7,000 facets each, and
CGAL booleans scale badly with facet count), the eight Ø3.2 M3 holes, and a 240-segment wave
wall. Experiments on the vendored bundle, same OpenSCAD 2021.01:

| Change | Render |
|---|---|
| As shipped | 84.5 s |
| Hemispheres at `$fn = 32` | 10.3 s |
| + M3 holes at `$fn = 24` | 8.5 s |
| + `wave_segments` 120, `curve_segments` 96 | 7.4 s |

The hemispheres alone are ~88 % of the time. At 32 segments a Ø9 hemisphere deviates from
the true sphere by ~0.02 mm, far below print resolution. The control cap (13.6 s) has the
same pattern: its wire channels are hulls of spheres at `$fn = 120`.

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

### Step 0 — Simplify the slow SCAD upstream (turtle_body) — DONE (v7.13.1, 2026-12-02)

Done in turtle_body v7.13.1 and synced here: `cage_detail_fn()` = 32 for the bearing bumps
(now a revolved quarter-disc with an exact pole vertex) and the M3 holes; the cap's wire-channel
spheres at 24. Cage 84.5 → 9.1 s, cap 13.6 → 7.1 s, bounding boxes unchanged. The wave wall
was left at 240 (only ~1 s more to gain). Upstream's mesh regression (`build/test.py`) is
maintainer-run and was **not** run; it compares bounding boxes, which did not move.

Original notes:

The cage/cap fixes belong in **turtle_body** (`lib/control_cage.scad`, `lib/control_cap.scad`),
not in the vendored copies here (those are never hand-edited). A patch bump per the bump rules:

- Give small features their own resolution, independent of the part's `fn`: bearing
  hemispheres and wire-channel spheres at ~32, M3/USB-C holes at ~24–32. Better still, build
  the hemisphere as a `rotate_extrude` of a quarter circle instead of sphere ∩ cube.
- Consider lowering the cage's `wave_segments` default (240 → 120) if the print looks the same.
- Check the control_cage / control_cap render baselines still match within tolerance
  (`build/baseline.py`), then sync here.

This makes SCAD-to-STL fast for users exporting at home as well as for the server.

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

### Step 2 — Prebuilt STLs for the fixed parts — DONE (2026-12-03)

- In `generator/sync_from_turtle_body.py`, add a vendoring step for prebuilt STLs into
  `generator/turtle_body/stl/`. Two options:
  1. Copy turtle_body's `stls_v1.1/` exports. These are currently **v7.11.1** — they must be
     re-exported upstream (`build/export_stl.py`) at the vendored version first, and the
     sync should refuse a version mismatch.
  2. Render them here from the vendored bundles (a `--render-stls` flag on the sync script,
     needs OpenSCAD on the dev machine), so they always match `VERSION`.
  Option 2 is preferred: one source, no version skew.
- The board sandwich (board A, board B, spacer) ships as STLs: it's wood, but printing is the
  no-workshop option. Upstream gaps to close first (turtle_body):
  - the boards have no print pose: they stand 200 mm tall and 6 mm thin. Add a
    `part="print"` that lays each board flat (a slicer can rotate it, but the default
    should already print well);
  - `Control_Board.scad` still describes the board as a "6 mm envelope: PCB + components".
    Correct it to the wooden board and confirm the 6 mm thickness is the wood stock you
    want printed;
  - the spacer is 12 mm wood stock (`p_wood_t()`); check that its rounded-corner-down pose
    prints without supports.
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

## How the turtle_body link works (and why STL can use it too)

There is **no live link** to turtle_body over the web. `generator/sync_from_turtle_body.py`
copies files from a local turtle_body checkout (`~/PycharmProjects/turtle_body`) into
`generator/turtle_body/` (`params.json`, the `scad/` bundles, `VERSION`). Those copies are
committed to this repo and reach production with the normal deploy (`git pull`). On every
upstream release someone runs:

```bash
python3 generator/sync_from_turtle_body.py   # copy the new master files in
npm run lint                                 # includes check_params_sync.py
git commit generator/turtle_body/ ...        # then deploy
```

So the server always holds a **pinned, reviewed master copy** of the SCAD. Until someone
syncs, it keeps serving the previous version. That's deliberate: an untested upstream change
can't reach users by itself, and the site doesn't depend on GitHub being up.

STL generation uses the same mechanism:
- the bottle-sized parts render on the server from those same vendored SCAD masters;
- the fixed parts' STLs are rendered **at sync time** (Step 2, option 2) and vendored next
  to the SCAD, so one sync refreshes both, stamped with the same `VERSION`.

Possible later improvement: make staleness visible. Add `sync_from_turtle_body.py --check`
to CI (or to a turtle_body release checklist) so a new upstream version is flagged instead
of silently lagging. Fetching straight from GitHub at runtime is not recommended. If it's
ever wanted, pin it to a release tag, not `main`.

## Open questions

- Which OpenSCAD build goes on the server, and how is it updated?
- ~~Should fixed-part STLs live in git?~~ Yes: all five are about 1.2 MB as binary STL.
- Whether boards A and B should be one print plate (separate files today).
