"""Small sketch helpers for the PET cutter parts: a fixed origin with its two
construction axes, rectangles/polygons dimensioned from it, holes at a point."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# sketchgen lives in <skills>/design-to-sketch/scripts. This example sits in
# <skills>/measurements-to-sketch/examples/pet-cutter/tools; a copy in a user
# project can point at it with the SKETCHGEN_PATH environment variable.
_CANDIDATES = [
    os.environ.get("SKETCHGEN_PATH", ""),
    os.path.join(HERE, "..", "..", "..", "..", "design-to-sketch", "scripts"),
]
for _p in _CANDIDATES:
    if _p and os.path.isdir(os.path.join(_p, "sketchgen")):
        sys.path.insert(0, os.path.abspath(_p))
        break

from sketchgen import Sketch             # noqa: E402
from sketchgen import patterns as pt     # noqa: E402


def sketch(id, plane="Top", offset=0.0, notes=None, span=120):
    sk = Sketch(id, plane=plane, offset=offset, notes=notes)
    sk.point("O", (0, 0))
    sk.constrain("FIX", "O", value=(0, 0), note="part origin")
    sk.line("hx", (-span, 0), (span, 0), construction=True)
    sk.line("vy", (0, -span), (0, span), construction=True)
    sk.constrain("HORIZONTAL", "hx")
    sk.constrain("VERTICAL", "vy")
    sk.constrain("COINCIDENT", "O", "hx")
    sk.constrain("COINCIDENT", "O", "vy")
    return sk


def poly(sk, prefix, pts):
    return pt.polygon(sk, prefix, pts, "O", hline="hx", vline="vy")


def rect(sk, prefix, x0, y0, x1, y1):
    return poly(sk, prefix, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def hole_at(sk, id, center, d):
    """Circle of diameter d whose centre is dimensioned from the origin."""
    x, y = center
    p = id + "_c"
    sk.point(p, (x, y))
    if abs(x) > 1e-9:
        sk.constrain("DISTANCE", "O", p, value=abs(x), direction="horizontal")
    else:
        sk.constrain("COINCIDENT", p, "vy")
    if abs(y) > 1e-9:
        sk.constrain("DISTANCE", "O", p, value=abs(y), direction="vertical")
    else:
        sk.constrain("COINCIDENT", p, "hx")
    return pt.hole(sk, id, (x, y), p, d)
