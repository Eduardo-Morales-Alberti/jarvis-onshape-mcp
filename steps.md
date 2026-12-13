# Resultado — Reproduction Steps

Pillow block bearing housing (60×35×60mm). Reproducible in ~30 seconds via `build_features`.

---

## TL;DR — one tool call

```
1. create_part_studio in the target doc (or pick an existing empty one)
2. build_features  <-  examples/resultado.json
```

Open `examples/resultado.json`, paste in `documentId` / `workspaceId` / `elementId`, fire `build_features`. Done.

Verified end-to-end run (2026-05-11): 11 features, 1 body, bbox 60×35×60mm, volume 37545.8mm³, **27.7 seconds wall-clock**.

---

## What the spec encodes

The 11 features in `examples/resultado.json` map to:

| # | op | ref | summary |
|---|---|---|---|
| 1 | `sketch_rect` | `base` | 60×35mm rect on **Top** plane |
| 2 | `extrude` (ref→`base`) | | NEW BLIND 10mm — base plate |
| 3 | `fillet` (edgeFilter) | | R=5mm on the 4 vertical 10mm corner edges |
| 4 | `sketch` | `triangle_legs` | **Front** plane, constraint-first; base + 2 tangent lines + bottom arc (`short_arc: false`) |
| 5 | `extrude` (ref→`triangle_legs`) | | ADD SYMMETRIC 10mm |
| 6 | `sketch` | `boss` | **Front** plane, two concentric circles (R=15, R=7.5) — donut region auto-formed |
| 7 | `extrude` (ref→`boss`) | | ADD SYMMETRIC 25mm |
| 8 | `sketch` | `nub` | **Front** plane, rectangle Z=45→55 + top semicircle (Z=45 not Z=50 — see gotcha) |
| 9 | `extrude` (ref→`nub`) | | ADD SYMMETRIC 5mm |
| 10 | `sketch_rect` | `slot` | **Front** plane, 30×5mm at Z=0 |
| 11 | `extrude` (ref→`slot`) | | REMOVE SYMMETRIC 35mm (full Y depth) |

---

## Three gotchas baked into the spec

1. **Nub bottom at Z=45, NOT Z=50.** The boss apex at Z=50 is a single point — exact-Z=50 contact fails `BOOLEAN_UNION_NO_OP`. Z=45 gives 5mm volume overlap inside the boss so the ADD merges cleanly.
2. **Triangle arc uses `short_arc: false`.** The arc going from the right tangent through the BOTTOM of the boss circle to the left tangent sweeps 235° CCW. Without `short_arc: false` the builder swaps to the 125° top arc.
3. **`THROUGH_ALL` → `SYMMETRIC depth=35`.** MCP `create_extrude` only supports BLIND and SYMMETRIC. For a slot cut through the full Y depth of the 35mm-wide base, SYMMETRIC at 35mm reaches from Y=-17.5 to Y=+17.5.

---

## Conventions used by the spec

- All lengths in mm (bare numbers = mm).
- **Top plane**: sketch X = world X, sketch Y = world Y, normal +Z.
- **Front plane**: sketch X = world X, sketch Y = world Z, normal -Y.
- **SYMMETRIC** from Front: ±depth/2 in Y direction.

---

## If batch fails — fallback to incremental

If `build_features` halts at some `failed_at_index`:

1. The prior features stayed in the Part Studio. Open it and check what got built.
2. Edit the failing feature in your spec (most likely culprits: a constraint that can't solve, an `edgeFilter` that matched zero edges, an ADD that doesn't volume-overlap).
3. Re-run `build_features` with **only the suffix** (`features[failed_at:]`) on the same elementId. The earlier features won't be re-created — the dispatcher just appends.

You can also drop into incremental mode at any time: each feature spec corresponds 1:1 to the equivalent standalone tool (`sketch_rect` → `create_sketch_rectangle`, etc.), so you can keep building feature-by-feature with `describe_part_studio` between each.

---

## Differences from the original Onshape model

The original "Resultado" used **one Fase 2 sketch with three region-selective extrudes**. MCP `create_extrude` has no region selection, so the spec splits into **three separate sketches** (one per depth level). This adds ~2 cylinder faces at the arc-to-boss seam and a ~0.02% volume difference. Geometry is functionally equivalent — same bbox, same bore, same nub.
