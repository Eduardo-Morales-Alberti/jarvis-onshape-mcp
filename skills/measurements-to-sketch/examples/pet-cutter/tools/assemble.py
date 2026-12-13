#!/usr/bin/env python3
"""Build every part (parts/*/out/sketches.json) with CadQuery, place its
instances, check interferences and export STEP files.

usage:
  uv run --no-project --with cadquery python tools/assemble.py [--parts a,b] [--z-blade 10]

Writes out/parts/<part>.step (local frame), out/assembly.step (placed) and
out/assembly.json (volumes, bounding boxes, pairwise interference volumes).
Rotating parts (gears) are checked at the placed phase only.
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import cadquery as cq                        # noqa: E402
from json_to_cq import build_part, placed    # noqa: E402

IGNORE_TOUCH_MM3 = 0.01                      # coincident faces give ~0 volume


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parts", help="comma list (default: all with out/sketches.json)")
    ap.add_argument("--z-blade", type=float, help="override the carriages' blade height")
    a = ap.parse_args()
    names = a.parts.split(",") if a.parts else sorted(
        p for p in os.listdir(os.path.join(ROOT, "parts"))
        if os.path.exists(os.path.join(ROOT, "parts", p, "out", "sketches.json")))
    os.makedirs(os.path.join(ROOT, "out", "parts"), exist_ok=True)
    report, inst = {"parts": {}, "interference": []}, []
    for n in names:
        d = json.load(open(os.path.join(ROOT, "parts", n, "out", "sketches.json")))
        t = time.time()
        s = build_part(d)
        cq.exporters.export(s, os.path.join(ROOT, "out", "parts", n + ".step"))
        if any(isinstance(x, dict) and "thread" in x for x in d["build"]):
            cq.exporters.export(build_part(d, threads="cosmetic"), os.path.join(ROOT, "out", "parts", n + "_draw.step"))
        bb = s.BoundingBox()
        report["parts"][n] = {"valid": s.isValid(), "solids": len(s.Solids()), "volume_mm3": round(s.Volume(), 1),
                              "mass_g_pla": round(s.Volume() * 1.24e-3, 1),
                              "bbox_local": [round(v, 3) for v in (bb.xmin, bb.xmax, bb.ymin, bb.ymax, bb.zmin, bb.zmax)],
                              "build_s": round(time.time() - t, 1)}
        for pl in d.get("placements", [{"name": n}]):
            pl = dict(pl)
            if a.z_blade is not None and pl.get("follow_blade"):
                pl["translate"] = [pl["translate"][0], pl["translate"][1], a.z_blade]
            inst.append((pl["name"], n, placed(s, pl), d.get("color")))
    for i in range(len(inst)):
        for j in range(i + 1, len(inst)):
            bi, bj = inst[i][2].BoundingBox(), inst[j][2].BoundingBox()
            if (bi.xmax < bj.xmin or bj.xmax < bi.xmin or bi.ymax < bj.ymin or bj.ymax < bi.ymin
                    or bi.zmax < bj.zmin or bj.zmax < bi.zmin):
                continue
            v = inst[i][2].intersect(inst[j][2]).Volume()
            if v > IGNORE_TOUCH_MM3:
                report["interference"].append({"a": inst[i][0], "b": inst[j][0], "volume_mm3": round(v, 3)})
    asm = cq.Assembly()
    for name, part, shape, color in inst:
        asm.add(shape, name=name, color=cq.Color(color) if color else None)
    asm.save(os.path.join(ROOT, "out", "assembly.step"))
    report["instances"] = [x[0] for x in inst]
    with open(os.path.join(ROOT, "out", "assembly.json"), "w") as f:
        json.dump(report, f, indent=1)
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
