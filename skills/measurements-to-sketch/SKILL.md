---
name: measurements-to-sketch
description: From measurements or a written spec (no drawing needed) to validated, fully constrained 2D sections and dimensioned drawings, then to sketches in any CAD (Fusion 360, Onshape, FreeCAD, DXF). Use when the user gives dimensions, caliper readings or a spec and wants sections, dimensioned examples, 2D validation, or sketches in a CAD tool. Works on Windows, macOS and Linux. Starts by checking and preparing the environment.
argument-hint: <part name or measurements file>
---

# measurements-to-sketch

Turn numbers into geometry that has been checked in 2D before any CAD tool is
touched. The output of every step is plain files, so the pipeline is the same on
any operating system and any CAD: only the last step (the adapter) knows the
target software.

```
measurements ──> params.py ──> sections (design.py, sketchgen)
                                   │
                                   ├─ run.py: constraint residuals + structural checks
                                   ├─ dimensioned 2D sheet (SVG)  ──> user validates
                                   ▼
                           out/sketches.json   (neutral contract, sketchgen/1)
                                   │
          ┌────────────────────────┼──────────────────────────┐
          ▼                        ▼                          ▼
   Fusion 360 script        Onshape FeatureScript       DXF / other CAD
   (json_to_fusion.py)      (sketch-to-featurescript)   (adapter to write)
```

> **Paths:** `<skills>` is the `skills/` directory that contains this skill (the
> parent of its base directory, shown when the skill loads). Use absolute paths
> in commands. Part data lives in the user's project under `designs/<part>/`,
> never inside the skills folder.

## 0. Environment (do this first, every new machine)

Install the skill one of two ways. Either way, `measurements-to-sketch` and
`design-to-sketch` must be sibling folders, because this skill calls the other
one's scripts:
- **Without Onshape:** copy both folders from the repo's `skills/` into the
  user's skills folder (`%USERPROFILE%\.claude\skills\` on Windows,
  `~/.claude/skills/` elsewhere). No MCP server and no uv needed.
- **With Onshape:** install the whole `jarvis-onshape-mcp` plugin from a local
  clone (`/plugin marketplace add <clone>` then `/plugin install`). This also
  starts the Onshape MCP server, which needs uv and credentials.

Detect the OS and the tools, report what is missing, and **ask before installing
anything**. Never assume Linux: no `python3`, `/tmp`, `~` or forward-slash-only
paths in commands you give the user on Windows.

| need | why | check | install (ask first) |
|---|---|---|---|
| Python 3.10+ | `run.py`, `sketchgen`, adapters (stdlib only) | Windows: `py -3 --version` (or `python --version`; `python3` may open the Store alias). macOS/Linux: `python3 --version` | Windows: `winget install Python.Python.3.12`; macOS: `brew install python`; Linux: package manager |
| Chrome or Chromium | optional: rasterize SVG to PNG (`--png`, `--review`) | Windows: `%ProgramFiles%\Google\Chrome\Application\chrome.exe`; macOS: `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`; Linux: `google-chrome` / `chromium` on PATH | browser installer |
| ffmpeg | optional: crops the rasterized PNG | `ffmpeg -version` | `winget install Gyan.FFmpeg` / `brew install ffmpeg` |
| uv | only for the Onshape MCP server or CadQuery 3D previews | `uv --version` | `winget install astral-sh.uv` / `brew install uv` |
| Target CAD | last step only | Fusion 360 installed and signed in, or Onshape credentials | user does it |

Then run the smoke test (replace `py -3` with `python3` outside Windows). Copy
the template into the project first: `run.py` writes `out/` next to the design,
and the skills folder must stay clean.

```
copy the folder <skills>/measurements-to-sketch/examples/plate-with-hole to designs/_smoke/
py -3 <skills>/design-to-sketch/scripts/run.py designs/_smoke/design.py --quiet
```

It must end with `summary: 0 schema errors, 0 failing constraints` and write
`designs/_smoke/out/sketches.json`, `S1_plate.svg` and `all.svg`. If it does
not, fix the environment before going on, then delete `designs/_smoke/`.
The `design-to-sketch/examples/*` files cannot be used as a smoke test: they
expect a `reference.jpg` that is not distributed.

**Known portability gap, fix it in the library when you hit it:**
`design-to-sketch/scripts/run.py` looks for Chrome only by Linux command names
(`CHROME = ["google-chrome", ...]`). On Windows and macOS it prints
"no Chrome found, PNG skipped": SVGs are still written and are enough to
validate (open them in a browser). To get PNGs, extend that lookup with the
absolute paths above and an override env var (e.g. `SKETCHGEN_CHROME`), keep
the Linux behaviour unchanged, and tell the user it is a library change they
must commit.

## 1. Capture the measurements -> `designs/<part>/measurements.md` + `params.py`

Before any geometry, write one table with every number:

| name | value (mm / deg) | source | tolerance / note |
|---|---|---|---|
| `blade_len` | 80 | measured (caliper) | user to re-check |
| `wall` | 2.4 | decided | 3 perimeters of 0.4 nozzle |
| `rod_x` | 48.75 | derived: `pitch_r_wheel + ...` | |

- `source` is one of `measured`, `spec` (given by the user), `decided`
  (design choice), `derived` (formula of other names). Derived values are
  formulas in `params.py`, never hand-computed numbers.
- Write fit clearances as named parameters (e.g. `clr_slide = 0.3`,
  `clr_press = 0.15` for FDM PLA), never folded into other values.
- `params.py` is the single source of truth. Every `design.py` imports it;
  nothing else holds a dimension.
- If a value that changes the geometry is missing or ambiguous, **stop and
  ask**. List open questions at the end of `measurements.md`.
- Fix the **origin and axes** now and write them down: origin on the center of
  the main feature (main bore, axis of rotation, symmetry plane); X right,
  Y back, Z up; mid plane as datum when the part is symmetric in Z.

## 2. Decompose into sections

A section is one closed 2D profile on one plane that a single CAD operation
turns into material or removes it:

- one sketch per extrusion level (same start plane and depth);
- one half section per turned part (revolve about an axis; every vertex
  dimensioned from the axis and the base);
- one sketch for holes and cuts if they are not part of a profile;
- repeated features (bolt circles, spokes): model one instance and add a
  `circular_pattern` step.

Write the list of sections with plane, operation (new / add / remove,
extrude depth or revolve) and build order in `measurements.md` before coding.

## 3. Write `design.py` with sketchgen

Reuse the `design-to-sketch` library: read
`<skills>/design-to-sketch/SKILL.md` steps 3 to 5 and its references
(`reference/json-schema.md`, `reference/constraints.md`) before writing code.
Differences when the input is measurements instead of a drawing:

- No `reference` image: leave it out of `Design(...)`. The renderer then frames
  the sketches by their bounding box.
- `Params` values come from `params.py` (`P = Params({...PM values...})`) so
  every dimension keeps its name all the way to the CAD parameters.
- Dimension each sketch the way it will be measured on the real part (from the
  datum, across flats, center distances), with one dimension per number in the
  table. Every sketch must end **fully defined**: no free degree of freedom.
- Compute derived points with `sketchgen.geometry` (tangent arcs, tangent
  points, intersections), never by eye.
- Keep entity ids stable across edits: CAD adapters update in place by id.

Start from `<skills>/measurements-to-sketch/examples/plate-with-hole/design.py`
(no reference image, fully constrained, origin fixed). More patterns in
`<skills>/design-to-sketch/examples/*/design.py` (plates with
tangent arcs, turned parts with `polygon` + `revolve`, circular patterns).

## 4. Validate in 2D

Run (from the project root):

```
py -3 <skills>/design-to-sketch/scripts/run.py designs/<part>/design.py --quiet
```

Hard gates, all must pass before showing anything to the user:
1. exit code 0: every constraint residual < 1e-6, loops closed, regions valid;
2. every row of the measurements table is used by exactly one constraint
   (list any unused number: it is a missing feature or a wrong table);
3. no sketch is under-constrained;
4. fits: mating parts checked against each other (clearance parameters are
   applied on the right side, slots wider than tongues, holes larger than pins).

Then produce the **dimensioned sheet**, one per part, for the user to check:

- Generate it from the model, never draw it by hand: each `DISTANCE`,
  `LENGTH`, `DIAMETER`, `RADIUS` and `ANGLE` constraint becomes a dimension
  callout labelled with its parameter name and value (`blade_len = 80`).
- Status: `sketchgen/svg.py` draws geometry and labels but **no dimension
  callouts yet**. Add a `sheet` renderer to the library (new module, e.g.
  `sketchgen/sheet.py`, wired to a `run.py --sheet` flag) rather than a
  one-off script, so every part gets it. Reference for layout ideas: the
  PET cutter project's `tools/drawing.py` (dimension lines, arrows, text along
  the line); that one works on 3D solids with CadQuery, this one only needs the
  2D sketches.
- Output `out/<part>_sheet.svg` (and `.png` when Chrome is available). Open the
  SVG in a browser to review it.

Show the user the sheets and the open questions. **The user validates the 2D
sheets before any CAD tool is touched.** Do not write to a CAD document until
the user says go.

## 5. Send to the target CAD

`out/sketches.json` is the neutral hand-off; adapters only read it. Never edit
generated files by hand: fix `design.py` or the adapter and regenerate.

### Fusion 360 (adapter to build: `<skills>/measurements-to-sketch/scripts/json_to_fusion.py`)

Fusion runs Python scripts inside the app (Utilities > Add-Ins > Scripts and
Add-Ins > Create / Run). The adapter is a generator, same idea as
`json_to_fs.py` for Onshape: `json_to_fusion.py designs/<part>/out/sketches.json`
writes `designs/<part>/out/fusion/<part>/<part>.py` (+ the `.manifest` Fusion
requires) which, run inside Fusion:

1. creates one **User Parameter** per entry of `parameters` (unit `mm`), so the
   model stays editable from Modify > Change Parameters;
2. creates each sketch on the mapped construction plane, adds lines
   (`sketchLines`), arcs (`sketchArcs.addByCenterStartSweep` or three points)
   and circles, construction flags included;
3. adds geometric constraints and dimensions, with each dimension's
   `parameter.expression` set to the parameter name;
4. optionally extrudes / revolves the profiles following `build`.

Fusion API rules that bite:
- **Internal length unit is cm**, angles are radians. Convert every mm value
  (`/ 10`) except expressions that carry units (`"blade_len"` with the
  parameter in mm is fine).
- Default orientation is **Y up**. `sketchgen` planes assume Z up (`Top` = XY).
  Map Top -> `xZConstructionPlane`, Front -> `xYConstructionPlane`,
  Right -> `yZConstructionPlane`, and check the sketch axis directions with a
  test sketch (a point at (10, 0) and (0, 10) mm) before converting a real
  part; or ask the user to set Z up in Preferences and map Top -> XY. Record
  the choice in the adapter.
- Points must be shared: build each loop with the end point of one curve as
  the start of the next (or add a coincident constraint); otherwise profiles do
  not close.
- Add constraints before dimensions, and dimensions in the order of the
  sketch's dimension list; check `sketch.isFullyConstrained` at the end and
  report any sketch that is not.
- Constraint mapping from the catalog (`design-to-sketch/reference/constraints.md`):

| sketchgen | Fusion API (`sketch.geometricConstraints` / `sketch.sketchDimensions`) |
|---|---|
| COINCIDENT p,p / p,c | `addCoincident(point, entity)` |
| CONCENTRIC | `addConcentric(c1, c2)` |
| TANGENT | `addTangent(c1, c2)` |
| PARALLEL / PERPENDICULAR | `addParallel` / `addPerpendicular` |
| EQUAL | `addEqual` |
| MIDPOINT | `addMidPoint(point, line)` |
| HORIZONTAL / VERTICAL (line) | `addHorizontal` / `addVertical` |
| HORIZONTAL / VERTICAL (p,p) | `addHorizontalPoints` / `addVerticalPoints` |
| FIX | `point.isFixed = True` (after placing it) |
| LENGTH, DISTANCE p,p | `addDistanceDimension(p1, p2, orientation, textPoint)` (Aligned / Horizontal / Vertical) |
| DISTANCE c,p / line,line | `addOffsetDimension(line, entity, textPoint)` |
| DISTANCE arc,arc (concentric) | `addConcentricCircleDimension` |
| DIAMETER / RADIUS | `addDiameterDimension` / `addRadialDimension` |
| ANGLE | `addAngularDimension(line1, line2, textPoint)` |

Verify each API name against the Fusion API reference the first time you use
it and correct this table if Autodesk changed it.

Validation in Fusion: ask the user to run the script and report (or paste a
screenshot of) the Parameters table and the sketch status; compare areas or
volumes against the local values if the adapter prints them.

### DXF (any CAD, no constraints)

Lowest common denominator for Fusion, FreeCAD, LibreCAD, laser cutters: one
DXF per sketch (LINE, ARC, CIRCLE, construction on its own layer). Geometry
only, no parameters. A stdlib writer (DXF R12 ASCII) is enough; add it as an
adapter next to `json_to_fusion.py` if the user needs it.

### Onshape

Use the existing skill `sketch-to-featurescript` (custom feature, mass
validation) or the Onshape MCP `build_features` tool for native features.
It needs the Onshape MCP server (uv + credentials).

## Lessons carried over (PET cutter, 2026-09)

- A spec-driven multi-part design worked well as: master `params.py` ->
  one `design.py` per part -> local preview and validation sheets -> user
  approves -> only then build in CAD. Keep that order.
- Clearances used for FDM PLA: 0.3 mm sliding fit, 0.15 mm press fit;
  wall 2.4 mm. Treat them as defaults to confirm, not facts.
- Check assemblies for interference at every end of travel before CAD.
- One generator, many targets: when the CAD result is wrong, fix the JSON or
  the adapter, never the CAD model by hand.

## Rules

- Measurements and decisions in `measurements.md`, numbers in `params.py`, only.
- No CAD writes before the user validates the 2D sheets and says go.
- Extend `sketchgen` (and document it in its reference files) instead of
  writing one-off output; keep `sketches.json` within `sketchgen/1`.
- OS-neutral: use `os.path` / `pathlib` in code; give commands for the user's
  OS; never hardcode `/tmp`, `/home/...` or `C:\...` in library code.
- Lengths in mm and angles in degrees in every file you write; convert only
  inside an adapter.
- Library and adapter changes go in the plugin repo; the user commits them.
