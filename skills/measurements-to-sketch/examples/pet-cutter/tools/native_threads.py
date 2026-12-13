"""Real Tr8x2 threads for the native Part Studio, with standard features only:
profile sketch + start-point sketch + axis sketch -> helix -> sweep.

- Rod (ADD): sweep NEW, trimmed to z0..z1 by an INTERSECT extrude, united
  with the rod (booleanBodies UNION).
- Nut (REMOVE): the swept groove (grown by the clearance) is cut straight
  from the carriage (sweep REMOVE, scoped to the carriage).
Same profile maths as json_to_fs.thread_fs, so the result matches the
FeatureScript studio. Built on the right-hand parts; the left-hand copies are
re-made as part patterns afterwards, so they carry the threads and follow edits.

Usage: python tools/native_threads.py  ->  out/native/threads.json
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import native_spec as N                       # noqa: E402

ROOT = os.path.join(HERE, "..")
OUT = os.path.join(ROOT, "out", "native", "threads.json")

# features built in the native studio (see out/native/refs.json and redo runs)
BUILT = {
    "ex_52": "FJDM8sx8184bpVj_4", "pt_53": "FYKoSZbROW3xLvd_5", "rv_55": "Fkwn4DePeJS5lzm_5",
    "sk_56": "FVycGoTrjaZMXnE_5", "ex_57": "FxgjbsJjkqKdshg_5", "pt_58": "Fmz3gRb7FGm8vMQ_5",
    "ex_67": "F7CVEWEt9XiSGbf_6", "ex_69": "FQuKaFYG10QRpLL_7", "ex_71": "FATDLbCToGqEyWx_7",
    "ex_73": "Fbl0evaiQx68HAM_7", "ex_75": "FjAGv616PG5AVIP_7",
    "sk_76": "F07ebt9w8Tp8nd1_7", "ex_77": "FlKm2Ico7Q8EZX1_7", "pt_78": "FheZ61HpEpEGwdV_7",
    "axis_3": "FChIg3JwWPGBtgi_7",
}
# envelope cylinders and the left-hand patterns built on them (dependents first)
DELETE = ["pt_78", "ex_77", "sk_76", "pt_58", "ex_57", "sk_56"]

A = 48.75
THREADS = [
    # part label, op, z0, z1, clearance, bodies it belongs to
    ("Varilla-piñón D", "ADD", -12.0, 26.5, 0.0, ["ex_52", "pt_53", "rv_55"]),
    ("Carro D", "REMOVE", -6.0, 20.0, 0.3, ["ex_67", "ex_69", "ex_71", "ex_73", "ex_75"]),
]
MAJOR, PITCH, DEPTH, FLANK = 8.0, 2.0, 1.0, 30.0


def created_by(ref, entity_type, body_type=None):
    q = {"btType": "BTMIndividualCreatedByQuery-137", "featureId": "{{%s}}" % ref, "entityType": entity_type}
    if body_type:
        q["bodyType"] = body_type
    return q


def region(ref):
    return {"btType": "BTMIndividualSketchRegionQuery-140", "featureId": "{{%s}}" % ref,
            "queryString": 'query = qSketchRegion(id + "{{%s}}", true);' % ref,
            "filterInnerLoops": True, "deterministicIds": []}


def raw(ref, name, ftype, params):
    return {"op": "raw", "ref": ref, "name": name, "feature": {"featureType": ftype, "name": name, "parameters": params}}


def thread(tree, label, op, z0, z1, grow, owner):
    tag = "rod" if op == "ADD" else "nut"
    half = math.tan(math.radians(FLANK / 2))
    r1 = MAJOR / 2 + grow
    r0 = r1 - DEPTH - grow - 0.05
    w_mid = PITCH / 2 + 2 * grow * half
    hm = (r1 - r0) / 2
    w0, w1 = w_mid + 2 * hm * half, max(0.05, w_mid - 2 * hm * half)
    zs = z0 - PITCH
    turns = math.ceil((z1 - z0) / PITCH) + 2
    f = tree.features
    nm = "%s · rosca Tr%gx%g" % (label, MAJOR, PITCH)
    # axial profile on Front (u = world X, v = world Z), outside the axis at +X
    prof = [(A + r0, zs - w0 / 2), (A + r1, zs - w1 / 2), (A + r1, zs + w1 / 2), (A + r0, zs + w0 / 2)]
    lines = [{"id": "l%d" % k, "type": "line", "start": [round(prof[k][0], 6), round(prof[k][1], 6)],
              "end": [round(prof[(k + 1) % 4][0], 6), round(prof[(k + 1) % 4][1], 6)]} for k in range(4)]
    cons = [{"type": "COINCIDENT", "entities": ["l%d.end" % k, "l%d.start" % ((k + 1) % 4)]} for k in range(4)]
    cons += [{"type": "VERTICAL", "entity": "l1"}, {"type": "VERTICAL", "entity": "l3"}]
    f.append({"op": "sketch", "ref": "%s_prof" % tag, "name": nm + " · perfil", "plane": "Front",
              "entities": lines, "constraints": cons})
    f.append({"op": "sketch", "ref": "%s_start" % tag, "name": nm + " · inicio", "plane": "Front",
              "entities": [{"id": "p", "type": "point", "at": [round(A + r0, 6), zs]}]})
    f.append({"op": "sketch", "ref": "%s_axis" % tag, "name": nm + " · eje", "plane": "Front",
              "entities": [{"id": "a", "type": "line", "start": [A, zs], "end": [A, zs + turns * PITCH]}],
              "constraints": [{"type": "VERTICAL", "entity": "a"}]})
    f.append(raw("%s_helix" % tag, nm + " · hélice", "helix", [
        N.enum("axisType", "AxisType", "AXIS"),
        N.qlist("axis", [created_by("%s_axis" % tag, "EDGE", "WIRE")]),
        N.enum("pathType", "PathType", "PITCH"),
        N.qty("helicalPitch", N.fmt(PITCH)),
        N.qty("height", N.fmt(turns * PITCH)),
        N.enum("startType", "StartType", "START_POINT"),
        N.qlist("startPoint", [created_by("%s_start" % tag, "VERTEX", "POINT")]),
        N.enum("handedness", "Direction", "CCW")]))
    sweep_params = [
        N.enum("bodyType", "ExtendedToolBodyType", "SOLID"),
        N.enum("operationType", "NewBodyOperationType", "NEW" if op == "ADD" else "REMOVE"),
        N.qlist("profiles", [region("%s_prof" % tag)]),
        N.qlist("path", [created_by("%s_helix" % tag, "EDGE", "WIRE")]),
        N.enum("profileControl", "ProfileControlMode", "NONE")]
    if op == "REMOVE":
        sweep_params += [N.boolean("defaultScope", False),
                         N.qlist("booleanScope", [created_by(r, "BODY", "SOLID") for r in owner])]
    f.append(raw("%s_sweep" % tag, nm + " · barrido", "sweep", sweep_params))
    if op == "ADD":
        # trim the ridge to z0..z1 (a cylinder over the thread), then unite
        skr = tree.sketch(nm + " · recorte", "Top", z0,
                          [{"id": "c", "type": "circle", "center": [A, 0.0], "radius": N.fmt(r1 + 1)}], [])
        trim = N.extrude(tree, nm + " · recorte", skr, z1 - z0, "INTERSECT", False, ["%s_sweep" % tag])
        f.append(raw("%s_union" % tag, nm + " · unión", "booleanBodies", [
            N.enum("operationType", "BooleanOperationType", "UNION"),
            N.qlist("tools", [created_by(r, "BODY", "SOLID") for r in owner + ["%s_sweep" % tag, trim]])]))
        return owner + ["%s_sweep" % tag, trim]
    return owner


def main():
    tree = N.Tree()
    tree.n = 900                                  # keep new refs clear of the tree's
    tree.features += [{"op": "delete", "featureId": BUILT[r], "name": "borrar " + r} for r in DELETE]
    owners = {}
    for label, op, z0, z1, grow, owner in THREADS:
        owners[label] = thread(tree, label, op, z0, z1, grow, owner)
    for label, refs in owners.items():
        N.part_pattern(tree, "%s I (copia girada 180°)" % label.rsplit(" ", 1)[0], refs, 0.0, 2)
    # part_pattern creates the W axis sketch lazily unless it exists: reuse axis_3
    feats = [x for x in tree.features if not (x.get("ref", "").startswith("axis_"))]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump({"features": feats}, open(OUT, "w"), indent=1)
    need = sorted({t.split("}}")[0] for t in json.dumps(feats).split("{{")[1:]} - {x.get("ref") for x in feats})
    print(OUT, len(feats), "features; refs needed:", need)


if __name__ == "__main__":
    main()
