# speedcad-t3-2: tri-lobe bracket

Reference: `reference.jpg` (SpeedCAD T3 #2). Target mass 891.75399 g, steel (7850 kg/m3).

## Views
- Top view (center): XY plane, right = +X, up = +Y.
- Right view (right): horizontal callouts are heights (Z), measured from the base face.

## Origin
| candidate | reason | chosen |
|---|---|---|
| center of Ø50 boss (C) | largest/tallest boss, vertex of 60°, start of both `60` | yes |
| center of Ø35 boss (B) | end of aligned `60` | no |
| center of Ø30 boss (A) | end of vertical `60` | no |

Z datum: base face, all extrudes BLIND upward.

## Dimension table
| callout | value | feature | source |
|---|---|---|---|
| 60 (vertical) | 60 | C -> A distance, vertical | callout |
| 60 (aligned) | 60 | C -> B distance | callout |
| 60° | 60 | angle CA / CB | callout |
| Ø50 / Ø30 | 50 / 30 | boss C OD / bore | callout |
| Ø35 / Ø20 | 35 / 20 | boss B OD / bore | callout |
| Ø30 / Ø15 | 30 / 15 | boss A OD / bore | callout |
| R45 x3 | 45 | concave arm arcs, tangent to both bosses | callout |
| 7 x3 | 7 | arm band width (inner arc concentric, R52) | callout |
| 40 | 40 | height boss C | callout |
| 35 | 35 | height boss B | callout |
| 30 | 30 | height boss A | callout |
| 20 | 20 | height arms | callout |
| 10 | 10 | height plate (whole footprint) | callout |

## Topology
- Footprint: 3 convex boss arcs + 3 concave R45 arcs, tangent at every junction.
- Arms: band between R45 arc and concentric R52 arc, closed by short boss arcs; the R52 arc intersects (not tangent) the bosses.
- Bores: through all.

## Build order
footprint 10 (NEW) -> arms 20 (ADD) -> bosses 30/35/40 (ADD) -> bores (REMOVE, THROUGH_ALL).

## Open questions
None. Overlay (`out/review.png`) checked: all curves on the drawing lines, 12 junctions OK.
