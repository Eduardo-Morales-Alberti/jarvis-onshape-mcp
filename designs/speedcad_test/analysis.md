# Analysis — SpeedCAD T3 Exercise 2 — Tri-lobe bracket

Reference: `SPEEDCADT3_2.jpg`. **Review this document against the image before
building anything.** Confirm each diameter / radius / height and resolve the
open questions at the end.

## REFERENCE MASS (validation target)
- **891.75 g**, material **steel** (ρ ≈ 7.85 g/cm³) → volume ≈ **113,597 mm³**.
- After building, `get_mass_properties` must land on this value. If it doesn't,
  the geometry is wrong.

## OVERVIEW
A three-hub bracket (ring bosses) whose centers form an equilateral triangle,
joined by three curved arms and a central plate.

## ENVELOPE
- X × Y × Z ≈ **94.46 × 100.0 × 40.0 mm** (bbox).
- MANDATORY starting point is the **origin**: center of the large boss C at
  `[0, 0]` on the Top plane. Everything else is positioned relative to it.

## FEATURE TREE

Centers (equilateral triangle, side **60 mm**; frame: C at origin, A above, B to the left):

| Boss | Role | Center (mm) | OD | Bore | Height (Z) | dim_source |
|------|------|-------------|-----|------|-----------|-----------|
| C (bottom) | ring boss | (0, 0)          | Ø50 | Ø30 | **40** | callout |
| B (left)   | ring boss | (−51.96, 30)    | Ø35 | Ø20 | **35** | callout |
| A (top)    | ring boss | (0, 60)         | Ø30 | Ø15 | **30** | callout |

Arms and central plate (the "7" ×3 and "R45" ×3 callouts):
- **Arms ×3** — curved bar between two bosses, bounded by two concentric arcs
  **R45 (outer)** and **R52 (inner)** → radial width **7 mm**. Height **20 mm**.
- **Central plate** — triangle bounded by the three R52 arcs. Height **10 mm**.

Stacked heights (5 levels): 10 (center) / 20 (arms) / 30 (A) / 35 (B) / 40 (C).

Through bores: Ø15 in A, Ø20 in B, Ø30 in C, cut all the way through.

## RELATIONSHIPS
- The 3 bores are CUT from their bosses (one through-all REMOVE operation).
- The arms and central plate are ADDITIVE on top of the base footprint.
- The base outline is a 6-arc loop: 3 convex boss arcs + 3 concave R45 arm arcs,
  stitched with COINCIDENT at each junction (a DERIVED outline from circle
  intersections, not hand-drawn).
- Each arm center lies on the line joining the two boss centers, at distance
  45 + R_boss from the farther center.

## UNCERTAINTIES / QUESTIONS FOR THE USER
With the validated reference from history (`../speedcad-t3-2/`) there are no
missing measures, but please confirm:
1. Are the three boss heights A=30 / B=35 / C=40 mm (growing with diameter)?
2. Are the arms 20 mm and the central plate 10 mm tall?
3. Are all three bores full through-holes (not blind)?
4. Material steel, to validate the 891.75 g mass?

## BUILD PLAN (2 iterations)
1. **Iteration 1 — the base sketch ONLY** (6-arc footprint + arms), anchored to
   the origin. Render and confirm with you before extruding.
2. **Iteration 2 — extrudes**: base 10 → arms +20 → bosses +40/+35/+30 →
   bores REMOVE through-all. Verify mass ≈ 891.75 g.
