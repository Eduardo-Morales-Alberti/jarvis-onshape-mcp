"""sketches.json (sketchgen/1) -> CadQuery solid, with the same semantics as the
FeatureScript generator (json_to_fs.py), so the local preview is the part that
Onshape will build: planes Top (X, Y) / Front (X, Z, normal -Y) / Right (Y, Z,
normal +X) with offsets, extrude BLIND / SYMMETRIC / THROUGH_ALL, revolve 360
about a sketch line, circular patterns about a world axis (seed bodies copied
then everything united), and helical thread steps.

usage (library): build_part(json_dict) -> cq.Shape (local frame)
                 placed(shape, placement) -> cq.Shape (assembly frame)
"""
import math

import cadquery as cq

PLANES = {  # origin normal, x dir, normal
    "Top": ((1, 0, 0), (0, 0, 1)),
    "Front": ((1, 0, 0), (0, -1, 0)),
    "Right": ((0, 1, 0), (1, 0, 0)),
}
BIG = 2000.0


class Frame:
    def __init__(self, plane, offset):
        x, n = PLANES[plane]
        self.x, self.n = cq.Vector(*x), cq.Vector(*n)
        self.y = self.n.cross(self.x)
        self.o = self.n * offset

    def p(self, uv):
        return self.o + self.x * uv[0] + self.y * uv[1]


def _edge(F, e):
    if e["type"] == "line":
        return cq.Edge.makeLine(F.p(e["start"]), F.p(e["end"]))
    if e["type"] == "arc":
        return cq.Edge.makeThreePointArc(F.p(e["start"]), F.p(e["mid"]), F.p(e["end"]))
    if e["type"] == "circle":
        return cq.Edge.makeCircle(e["radius"], F.p(e["center"]), F.n)
    raise ValueError(e["type"])


def _wire(F, ents, loop):
    return cq.Wire.assembleEdges([_edge(F, ents[i]) for i in loop])


def region_face(sk, region):
    F = Frame(sk["plane"], sk.get("offset", 0.0))
    ents = {e["id"]: e for e in sk["entities"]}
    outer = _wire(F, ents, region["loop"])
    holes = [_wire(F, ents, h) for h in region.get("holes", [])]
    return cq.Face.makeFromWires(outer, holes), F, ents


def _extrude(face, F, h):
    end = h["end"]
    if end == "THROUGH_ALL":
        return cq.Solid.extrudeLinear(face.translate(F.n * -BIG), F.n * (2 * BIG))
    if end == "SYMMETRIC":
        return cq.Solid.extrudeLinear(face.translate(F.n * (-h["height"] / 2)), F.n * h["height"])
    if end == "BLIND":
        return cq.Solid.extrudeLinear(face, F.n * h["height"])
    raise ValueError("unsupported end %s" % end)


def _revolve(face, F, ents, rv):
    ax = ents[rv["axis"]]
    a, b = F.p(ax["start"]), F.p(ax["end"])
    return cq.Solid.revolve(face, float(rv.get("angle", 360)), a, b)


AXES = {"X": cq.Vector(1, 0, 0), "Y": cq.Vector(0, 1, 0), "Z": cq.Vector(0, 0, 1)}


def thread_solid(t, grow=0.0):
    """Helical trapezoidal ridge between radius (major/2 - depth) and major/2,
    z0..z1 along the axis through `center`. grow > 0 enlarges it (internal
    thread clearance); the ridge base sinks 0.05 into the core for clean booleans."""
    P, d = t["pitch"], t["depth"]
    half = math.radians(t["flank_deg"] / 2)
    r1 = t["major_d"] / 2 + grow
    r0 = r1 - d - grow - 0.05
    w_mid = P / 2 + 2 * grow * math.tan(half)            # width at mid depth
    hm = (r1 - r0) / 2
    w0 = w_mid + 2 * hm * math.tan(half)                 # base
    w1 = max(0.05, w_mid - 2 * hm * math.tan(half))      # crest
    # Ruled loft through the profile turned along the helix (N sections per turn).
    # A helical sweep is geometrically right but OCC booleans silently return
    # nothing with it (measured: 0 mm3 overlap with a tube); the ruled loft is
    # ~1 % smaller in volume at N = 24 and booleans work. Onshape uses a real helix.
    N = 24
    sign = -1 if t.get("hand", "right") == "left" else 1
    prof = [(r0, -w0 / 2), (r1, -w1 / 2), (r1, w1 / 2), (r0, w0 / 2)]
    z_start = t["z0"] - P
    turns = int(math.ceil((t["z1"] - t["z0"]) / P)) + 2
    secs = []
    for k in range(turns * N + 1):
        ang = sign * 2 * math.pi * k / N
        z = z_start + P * k / N
        secs.append(cq.Wire.makePolygon([cq.Vector(r * math.cos(ang), r * math.sin(ang), z + dz) for r, dz in prof],
                                        close=True))
    ridge = cq.Solid.makeLoft(secs, ruled=True)
    slab = cq.Solid.makeCylinder(r1 + 1, t["z1"] - t["z0"], cq.Vector(0, 0, t["z0"]))
    ridge = ridge.intersect(slab)
    c = t.get("center", [0, 0])
    if t["axis"] == "Z":
        return ridge.translate(cq.Vector(c[0], c[1], 0))
    raise NotImplementedError("thread axis %s" % t["axis"])


def build_part(d, threads="full"):
    """threads="cosmetic" (drawings): an external thread becomes its major-diameter
    cylinder and an internal one stays a minor-diameter bore, the drafting
    convention; the helical ridge makes hidden-line removal far too slow."""
    sk_by_id = {s["id"]: s for s in d["sketches"]}
    solid = None

    def region(step):
        sid, rid = step.split("/")
        sk = sk_by_id[sid]
        r = next(x for x in sk["regions"] if x["id"] == rid)
        face, F, ents = region_face(sk, r)
        if r.get("extrude_hint"):
            return _extrude(face, F, r["extrude_hint"]), r["extrude_hint"]["op"]
        return _revolve(face, F, ents, r["revolve_hint"]), r["revolve_hint"]["op"]

    def apply(body, op):
        nonlocal solid
        if solid is None or op == "NEW":
            solid = body if solid is None else solid.fuse(body)
        elif op == "ADD":
            solid = solid.fuse(body)
        elif op == "REMOVE":
            solid = solid.cut(body)
        elif op == "INTERSECT":
            solid = solid.intersect(body)

    for step in d["build"]:
        if isinstance(step, str):
            apply(*region(step))
        elif "circular_pattern" in step:
            cp = step["circular_pattern"]
            seed = None
            for s in cp["steps"]:
                b, op = region(s)
                seed = b if seed is None else (seed.cut(b) if op == "REMOVE" else seed.fuse(b))
            ang = float(cp.get("angle", 360))
            n = cp["count"]
            stepa = ang / n if ang == 360 else ang / (n - 1)
            copies = [seed] + [seed.rotate(cq.Vector(), AXES[cp["axis"]], k * stepa) for k in range(1, n)]
            group = copies[0].fuse(*copies[1:]).clean()
            apply(group, "ADD" if solid is not None else "NEW")
        elif "thread" in step:
            t = step["thread"]
            if threads == "cosmetic":
                if t["op"] == "ADD":
                    c = t.get("center", [0, 0])
                    apply(cq.Solid.makeCylinder(t["major_d"] / 2, t["z1"] - t["z0"],
                                                cq.Vector(c[0], c[1], t["z0"])), "ADD")
                continue
            if t["op"] == "ADD":
                apply(thread_solid(t), "ADD")
            else:
                apply(thread_solid(t, grow=t.get("clearance", 0.0)), "REMOVE")
    return solid.clean()


def placed(shape, pl):
    s = shape
    if pl.get("rotate_z"):
        s = s.rotate(cq.Vector(), cq.Vector(0, 0, 1), pl["rotate_z"])
    t = pl.get("translate", [0, 0, 0])
    return s.translate(cq.Vector(*t))
