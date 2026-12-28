# Vendored from `../turtle_sim` — do not edit by hand

These files are copied in by `generator/sync_from_turtle_sim.py`. They are the
machine-readable form of the upstream geometry contract (see the repo root
`CLAUDE.md` → "Turtle Generator" and `turtle_sim`'s `CLAUDE.md` §19).

| File | Source in turtle_sim | What it is |
|---|---|---|
| `params.json` | `build/params.json` (from `build/export_params.py`, run by `build/build.py`) | every `lib/params.scad` `p_*()` value + the version string |
| `scad/*.scad` | `scads_v1.1/*.scad` | the five self-contained wooden-component bundles + the seven 3D-printed control-tower bundles (`Control_*`, `control_tower`, `Sand_Ballast_Container_*`) |
| `stl/*.stl`, `stl/index.json` | rendered here from `scad/` by `sync_from_turtle_sim.py --render-stls` | print-ready STLs of the control-tower parts that don't depend on the bottle; the index holds the hash of the SCAD each came from |
| `VERSION` | — | `turtle_sim <version>`, stamped by the sync script |

## Updating after a turtle_sim release

```bash
# in ../turtle_sim:  git pull && python3 build/build.py
python3 generator/sync_from_turtle_sim.py --render-stls   # refresh this directory (needs OpenSCAD)
python3 generator/check_params_sync.py         # fail if a generator default drifted
git diff generator/turtle_sim/                # review the contract change
```

`check_params_sync.py` only checks the **input** layer (shared dimensions). The
formulas in each generator's `derive_dimensions()` still need a human eye against
the matching `scad/` bundle — see `generator/SYNC_PLAN.md`.
