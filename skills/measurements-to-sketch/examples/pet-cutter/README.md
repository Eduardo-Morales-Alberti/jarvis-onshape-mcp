# PET bottle cutter (cortador de tiras de botella)

Multi-part design from specifications (no drawing). `params.py` holds every
master dimension; each part in `parts/<part>/design.py` (sketchgen) reads it.

| step | command |
|---|---|
| sketches + checks | `python3 <plugin>/skills/design-to-sketch/scripts/run.py parts/<part>/design.py --quiet` |
| 3D build, placement, interference | `uv run --no-project --with cadquery python tools/assemble.py` |
| validation drawings | `uv run --no-project --with cadquery python tools/sheets.py` -> `out/drawings/*.png` |

Frame: origin on the adjustment wheel axis at the channel floor; X right, Y back, Z up.
Parts (11 designs, 16 instances): base, cover, column x2, cap x2, rod-pinion x2,
wheel, carriage x2, clamp x2, pointer, scale, guide (+ the steel blade).
Interference-free with the blade at 0, 10 and 20 mm (`assemble.py --z-blade`).
Pending: engraved numbers on the scale (needs a text entity in sketchgen).

Notes
- Threads: sketchgen build step `{"thread": {...}}` (plugin). Local preview builds them as
  a ruled loft (OCC booleans fail on helical sweeps); drawings use the cosmetic convention.
- Gear phase: odd pinion teeth, left copies turned 180 deg: checked, 0 overlap, 0.095 mm backlash.
