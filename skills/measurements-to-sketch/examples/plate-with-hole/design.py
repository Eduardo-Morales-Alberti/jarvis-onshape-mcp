"""Smoke test and template for measurement-driven designs (no reference image).

Rectangular plate with a centered through hole. Origin at the hole center
(main feature), Top plane, Z up. All numbers live in P.
"""
from sketchgen import Design, Params, Sketch

P = Params({
    "plate_w": 60.0,   # spec: width along X
    "plate_d": 40.0,   # spec: depth along Y
    "plate_t": 5.0,    # spec: thickness
    "hole_d": 10.0,    # measured: pin diameter + clearance
})

W, D = P["plate_w"] / 2, P["plate_d"] / 2
BL, BR, TR, TL = (-W, -D), (W, -D), (W, D), (-W, D)


def s1_plate():
    sk = Sketch("S1_plate", plane="Top", notes="Plate outline and hole, origin at the hole center.")
    sk.point("o", (0.0, 0.0), construction=True)
    sk.constrain("FIX", "o", value=[0.0, 0.0])
    sk.line("bottom", BL, BR)
    sk.line("right", BR, TR)
    sk.line("top", TR, TL)
    sk.line("left", TL, BL)
    for a, b in (("bottom", "right"), ("right", "top"), ("top", "left"), ("left", "bottom")):
        sk.join(a, b)
    sk.constrain("HORIZONTAL", "bottom")
    sk.constrain("HORIZONTAL", "top")
    sk.constrain("VERTICAL", "left")
    sk.constrain("VERTICAL", "right")
    sk.constrain("LENGTH", "bottom", value=P["plate_w"])
    sk.constrain("LENGTH", "right", value=P["plate_d"])
    sk.constrain("DISTANCE", "o", "left", value=W)
    sk.constrain("DISTANCE", "o", "bottom", value=D)
    sk.circle("hole", (0.0, 0.0), P["hole_d"] / 2)
    sk.constrain("CONCENTRIC", "hole", "o")
    sk.constrain("DIAMETER", "hole", value=P["hole_d"])
    sk.region("plate", ["bottom", "right", "top", "left"], holes=[["hole"]],
              extrude={"height": P["plate_t"], "op": "NEW"})
    return sk


def build():
    return Design(part="plate-with-hole", parameters=P, sketches=[s1_plate()],
                  origin={"feature": "center of the hole", "evidence": ["main feature"]},
                  build=["S1_plate/plate"],
                  notes=["plate_t extruded up from the Top plane"])
