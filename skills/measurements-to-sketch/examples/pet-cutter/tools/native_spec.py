"""Build a native Onshape feature tree (planes, sketches, extrudes, revolves,
part patterns) for the whole cutter, for build_features. No FeatureScript:
every feature is a standard, editable Onshape feature.

- Each part is sketched once, in assembly coordinates (placement applied here).
- The second copy of a paired part (rotate_z 180 about the origin) is a
  circular PART pattern of the first one about the world Z axis, so editing
  the right-hand copy updates the left-hand one.
- ADD / REMOVE are scoped to the part's own bodies (defaultScope false), so
  touching or nested parts are never merged or cut.
- Gear teeth: one tooth + circular part pattern + scoped ADD of the core.
- Threads: envelope cylinders (rod at the major diameter, nut bore at the
  major diameter + clearance); no helix.

Usage: python tools/native_spec.py  ->  out/native/features.json
"""
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
ORDER = ["base", "cover", "column", "cap", "rod-pinion", "wheel", "carriage", "clamp", "pointer", "scale", "guide"]
NAMES = {"base": "Base", "cover": "Tapa", "column": "Columna", "cap": "Sombrerete", "rod-pinion": "Varilla-piñón",
         "wheel": "Rueda", "carriage": "Carro", "clamp": "Pisador", "pointer": "Indicador", "scale": "Regla",
         "guide": "Guía"}


# Offset sketches: True = sketch on Top/Front and use the extrude's start offset
# (no construction planes, no FS eval to find a plane's face id). False = one
# offset plane per level, sketched on via its deterministic face id ($eval).
START_OFFSET = True

# deterministic ids of the default planes, the same in every Part Studio
STD_PLANE = {"Top": "JDC", "Front": "JCC", "Right": "JEC"}


# ADD regions that only touch their part (face contact): Onshape's extrude does
# not merge those, so start the sketch this much lower, inside the part (the
# footprint lies on it), and extrude that much further. Same final solid.
SINK = {("guide", "S2_blocks"): 1.0}


def q_ids(ids):
    return {"btType": "BTMIndividualQuery-138", "deterministicIds": ids}


def qlist(pid, queries):
    return {"btType": "BTMParameterQueryList-148", "parameterId": pid, "parameterName": "", "queries": queries}


def qty(pid, expr, integer=False):
    num, _, unit = expr.partition(" ")
    value = float(num) / 1000 if unit == "mm" else (int(num) if integer else float(num))
    return {"btType": "BTMParameterQuantity-147", "parameterId": pid, "parameterName": "", "expression": expr,
            "isInteger": integer, "value": value, "units": ""}


def enum(pid, name, value):
    return {"btType": "BTMParameterEnum-145", "parameterId": pid, "parameterName": "", "namespace": "",
            "enumName": name, "value": value}


def boolean(pid, value):
    return {"btType": "BTMParameterBoolean-144", "parameterId": pid, "parameterName": "", "value": value}


def ev(expr):
    return {"$eval": expr}


def bodies_of(refs):
    parts = ", ".join('qCreatedBy(makeId("{{%s}}"), EntityType.BODY)' % r for r in refs)
    return "qUnion([%s])" % parts


def created_by(ref, entity_type="BODY"):
    """Server-side query (resolved at regen, no FS eval call): what `ref` created."""
    q = {"btType": "BTMIndividualCreatedByQuery-137", "featureId": "{{%s}}" % ref, "entityType": entity_type}
    if entity_type == "BODY":
        q["bodyType"] = "SOLID"
    elif entity_type == "EDGE":
        q["bodyType"] = "WIRE"       # sketch curves are wire bodies
    return q


def scope_params(refs):
    return [boolean("defaultScope", False), qlist("booleanScope", [created_by(r) for r in refs])]


def fmt(v):
    return "%g mm" % round(v, 6)


class Tree:
    def __init__(self):
        self.features = []
        self.planes = {}
        self.axes = {}
        self.start_offset = {}
        self.n = 0

    def ref(self, stem):
        self.n += 1
        return "%s_%d" % (stem, self.n)

    def plane(self, base, offset):
        offset = round(offset, 6)
        if abs(offset) < 1e-9:
            return None
        key = (base, offset)
        if key not in self.planes:
            r = "pl_%s_%s" % (base, str(offset).replace("-", "m").replace(".", "p"))
            self.features.append({"op": "raw", "ref": r, "name": "Plano %s %+g" % (base, offset), "feature": {
                "featureType": "cPlane", "name": "Plano",
                "parameters": [
                    enum("cplaneType", "CPlaneType", "OFFSET"),
                    qlist("entities", [q_ids([STD_PLANE[base]])]),
                    qty("offset", fmt(abs(offset))),          # the spec only takes >= 0
                    boolean("oppositeDirection", offset < 0)]}})
            self.planes[key] = r
        return self.planes[key]

    def sketch(self, name, base, offset, entities, constraints):
        r = self.ref("sk")
        spec = {"op": "sketch", "ref": r, "name": name, "entities": entities, "constraints": constraints}
        if START_OFFSET:
            # sketch on the default plane; the extrude starts `offset` away from it
            spec["plane"] = base
            if abs(offset) > 1e-9:
                self.start_offset[r] = offset
        else:
            pl = self.plane(base, offset)
            if pl:
                spec["faceId"] = ev('qCreatedBy(makeId("{{%s}}"), EntityType.FACE)' % pl)
            else:
                spec["plane"] = base
        self.features.append(spec)
        return r

    def axis(self, base, offset, p0, p1):
        """One-line sketch used as a revolve / pattern axis (queried by CreatedBy)."""
        key = (base, round(offset, 6), tuple(p0), tuple(p1))
        if key not in self.axes:
            r = "axis_%d" % (len(self.axes) + 1)
            spec = {"op": "sketch", "ref": r, "name": "Eje %s x=%g" % (base, p0[0]),
                    "entities": [{"id": "a", "type": "line", "start": list(p0), "end": list(p1)}],
                    "constraints": [{"type": "VERTICAL", "entity": "a"}] if abs(p0[0] - p1[0]) < 1e-9 else []}
            pl = self.plane(base, offset)
            if pl:
                spec["faceId"] = ev('qCreatedBy(makeId("{{%s}}"), EntityType.FACE)' % pl)  # Onshape ignores a CreatedBy query as sketchPlane (falls back to Front)
            else:
                spec["plane"] = base
            self.features.append(spec)
            self.axes[key] = r
        return self.axes[key]


class Xf:
    """Placement: rotate_z (0 or 180) about the origin, then translate."""

    def __init__(self, pl):
        self.t = pl["translate"]
        self.flip = int(round(pl.get("rotate_z", 0))) % 360 == 180

    def top(self, p):
        x, y = p
        if self.flip:
            x, y = -x, -y
        return [round(x + self.t[0], 6), round(y + self.t[1], 6)]

    def front(self, p):
        u, v = p
        return [round((-u if self.flip else u) + self.t[0], 6), round(v + self.t[2], 6)]

    def pt(self, base, p):
        return self.top(p) if base == "Top" else self.front(p)

    def offset(self, base, o):
        return o + self.t[2] if base == "Top" else (-o if self.flip else o) - self.t[1]

    def mirrored(self, base):
        # a 180 deg turn keeps Top sketches' orientation; on Front it mirrors u
        return base == "Front" and self.flip


def entities_for(sk, ids, xf, base):
    by_id = {e["id"]: e for e in sk["entities"]}
    ents, cons = [], []
    mir = xf.mirrored(base)
    lines = []
    for i in ids:
        e = by_id[i]
        if e["type"] == "circle":
            ents.append({"id": i, "type": "circle", "center": xf.pt(base, e["center"]), "radius": fmt(e["radius"])})
        elif e["type"] == "line":
            ents.append({"id": i, "type": "line", "start": xf.pt(base, e["start"]), "end": xf.pt(base, e["end"]),
                         **({"construction": True} if e.get("construction") else {})})
            lines.append(ents[-1])
        elif e["type"] == "arc":
            c = xf.pt(base, e["center"])
            s, t = xf.pt(base, e["start"]), xf.pt(base, e["end"])
            ccw = e.get("direction", "ccw") == "ccw"
            if mir:
                ccw = not ccw
            if not ccw:
                s, t = t, s
            a0 = math.degrees(math.atan2(s[1] - c[1], s[0] - c[0]))
            a1 = math.degrees(math.atan2(t[1] - c[1], t[0] - c[0]))
            sweep = (a1 - a0) % 360
            ents.append({"id": i, "type": "arc", "center": c, "radius": fmt(e["radius"]),
                         "start_angle": round(a0, 6), "end_angle": round(a0 + sweep, 6),
                         **({"short_arc": False} if sweep > 180 else {})})
        else:
            raise ValueError("entity %s: %s" % (i, e["type"]))
    # line-only loops: stitch shared endpoints and keep axis-aligned lines so
    if len(lines) == len(ents):
        ends = [(ln["id"], k, tuple(ln[k])) for ln in lines if not ln.get("construction") for k in ("start", "end")]
        seen = set()
        for a in range(len(ends)):
            for b in range(a + 1, len(ends)):
                if ends[a][0] != ends[b][0] and math.dist(ends[a][2], ends[b][2]) < 1e-6 and (a, b) not in seen:
                    cons.append({"type": "COINCIDENT", "entities": ["%s.%s" % ends[a][:2], "%s.%s" % ends[b][:2]]})
        for ln in lines:
            if ln.get("construction"):
                continue
            (x0, y0), (x1, y1) = ln["start"], ln["end"]
            if abs(y0 - y1) < 1e-9:
                cons.append({"type": "HORIZONTAL", "entity": ln["id"]})
            elif abs(x0 - x1) < 1e-9:
                cons.append({"type": "VERTICAL", "entity": ln["id"]})
    return ents, cons


def region_ids(r):
    ids = list(r["loop"])
    for h in r.get("holes", []):
        ids += h
    return ids


def extrude(tree, name, sk_ref, h, op, opposite, scope):
    r = tree.ref("ex")
    spec = {"op": "extrude", "ref": r, "name": name, "sketchRef": sk_ref, "depth": fmt(h),
            "operationType": op, "endType": "BLIND", "oppositeDirection": bool(opposite)}
    extra = []
    off = tree.start_offset.get(sk_ref)
    if off is not None:
        extra += [boolean("startOffset", True),
                  enum("startOffsetBound", "StartOffsetType", "BLIND"),
                  qty("startOffsetDistance", fmt(abs(off))),
                  boolean("startOffsetOppositeDirection", off < 0)]
    if op in ("ADD", "REMOVE", "INTERSECT") and scope:   # unscoped INTERSECT trims every body
        extra += scope_params(scope)
    if extra:
        spec["extraParameters"] = extra
    tree.features.append(spec)
    return r


def revolve(tree, name, sk_ref, axis_ref, op, scope):
    r = tree.ref("rv")
    params = [
        enum("bodyType", "ExtendedToolBodyType", "SOLID"),
        enum("operationType", "NewBodyOperationType", op),
        {"btType": "BTMParameterQueryList-148", "parameterId": "entities", "queries": [{
            "btType": "BTMIndividualSketchRegionQuery-140", "queryString": 'query = qSketchRegion(id + "{{%s}}", true);' % sk_ref, "featureId": "{{%s}}" % sk_ref,
            "filterInnerLoops": True, "deterministicIds": []}]},
        qlist("axis", [created_by(axis_ref, "EDGE")]),
        enum("revolveType", "RevolveType", "FULL"),
    ]
    if op in ("ADD", "REMOVE") and scope:
        params += scope_params(scope)
    tree.features.append({"op": "raw", "ref": r, "name": name, "feature": {"featureType": "revolve", "name": name, "parameters": params}})
    return r


def part_pattern(tree, name, body_refs, axis_x, count):
    r = tree.ref("pt")
    tree.features.append({"op": "raw", "ref": r, "name": name, "feature": {"featureType": "circularPattern", "name": name, "parameters": [
        enum("patternType", "PatternType", "PART"),
        qlist("entities", [created_by(r) for r in body_refs]),
        qlist("axis", [created_by(tree.axis("Front", 0.0, (axis_x, -40.0), (axis_x, 60.0)), "EDGE")]),
        qty("angle", "360 deg"),
        qty("instanceCount", str(count), integer=True),
        boolean("equalSpace", True),
        enum("operationType", "NewBodyOperationType", "NEW")]}})
    return r


def build_part(tree, part):
    d = json.load(open(os.path.join(ROOT, "parts", part, "out", "sketches.json")))
    pls = d["placements"]
    xf = Xf(pls[0])
    sks = {s["id"]: s for s in d["sketches"]}
    label = NAMES[part] + (" D" if len(pls) > 1 else "")
    made = []                       # refs whose bodies belong to this part
    done_sketch = {}

    def region_step(sk_id, reg_ids):
        sk = sks[sk_id]
        regs = [r for r in sk["regions"] if r["id"] in reg_ids]
        base, off = sk["plane"], sk.get("offset", 0.0)
        ids = []
        for r in regs:
            ids += [i for i in region_ids(r) if i not in ids]
        hint = regs[0].get("revolve_hint")
        ents, cons = entities_for(sk, ids, xf, base)
        nm = "%s · %s" % (label, sk_id.split("_", 1)[1] + ("" if len(regs) == len(sk["regions"]) else " " + "+".join(reg_ids)))
        sink = SINK.get((part, sk_id), 0.0)
        skr = tree.sketch(nm, base, xf.offset(base, off) - sink, ents, cons)
        if hint:
            ax = next(e for e in sk["entities"] if e["id"] == hint["axis"])
            axr = tree.axis(base, xf.offset(base, off), xf.pt(base, ax["start"]), xf.pt(base, ax["end"]))
            return revolve(tree, nm, skr, axr, hint["op"], made)
        e = regs[0]["extrude_hint"]
        return extrude(tree, nm, skr, e["height"] + sink, e["op"], xf.mirrored(base), made)

    # group consecutive build steps of one sketch that share op / height / end
    steps = d["build"]
    groups = []
    for st in steps:
        if isinstance(st, str):
            sk_id, rid = st.split("/")
            reg = next(r for r in sks[sk_id]["regions"] if r["id"] == rid)
            key = (sk_id, json.dumps(reg.get("extrude_hint") or reg.get("revolve_hint"), sort_keys=True))
            if groups and groups[-1][0] == "reg" and groups[-1][1] == key and not reg.get("revolve_hint"):
                groups[-1][2].append(rid)
            else:
                groups.append(("reg", key, [rid]))
        else:
            groups.append(("special", None, st))
    for kind, key, val in groups:
        if kind == "reg":
            made.append(region_step(key[0], val))
        elif "circular_pattern" in val:
            cp = val["circular_pattern"]
            tooth = []
            for st in cp["steps"]:
                sk_id, rid = st.split("/")
                tooth.append(region_step(sk_id, [rid]))
            made += tooth
            cx = xf.top((0, 0))[0]
            made.append(part_pattern(tree, "%s · dientes x%d" % (label, cp["count"]), tooth, round(cx, 6), cp["count"]))
        elif "thread" in val:
            th = val["thread"]
            add = th["op"] == "ADD"
            dia = th["major_d"] + (0 if add else 2 * th.get("clearance", 0))
            c = xf.top(th["center"])
            nm = "%s · rosca Tr%gx%g (envolvente Ø%g)" % (label, th["major_d"], th["pitch"], dia)
            skr = tree.sketch(nm, "Top", xf.offset("Top", th["z0"]), [{"id": "th", "type": "circle", "center": c, "radius": fmt(dia / 2)}], [])
            made.append(extrude(tree, nm, skr, th["z1"] - th["z0"], th["op"], False, made))
    if len(pls) > 1:
        part_pattern(tree, "%s I (copia girada 180°)" % NAMES[part], made, 0.0, 2)


def main():
    tree = Tree()
    for part in ORDER:
        build_part(tree, part)
    out = os.path.join(ROOT, "out", "native")
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, "features.json")
    json.dump({"features": tree.features}, open(path, "w"), indent=1)
    ops = {}
    for f in tree.features:
        k = f["op"] if f["op"] != "raw" else f["feature"]["featureType"]
        ops[k] = ops.get(k, 0) + 1
    print(path, len(tree.features), "features", ops, "%.0f kB" % (os.path.getsize(path) / 1024))


if __name__ == "__main__":
    main()
