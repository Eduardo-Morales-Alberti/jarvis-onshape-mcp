#!/usr/bin/env python3
"""Outline and holes of a part, in mm, from a rectify.py view.

usage:
  uv run --no-project --with opencv-contrib-python-headless \\
      python measure_outline.py <rectify_report.json> <out.json>
          [--height-mm H] [--background board|plain] [--seed x,y] [--roi x0,y0,x1,y1]
          [--hull] [--close-mm 3] [--min-hole-mm 2] [--search-mm 1.5]

Input is the JSON written by rectify.py; the view used is the one rectified at
--height-mm (the height of the edge that forms the outline seen from above; for a
part with rounded edges, the height of its widest point). If only one view exists,
it is used.

Two steps:
1. Coarse mask (only a guide).
   board: the part sits on the printed board. For every view pixel, the ray through
     the point at height h hits the paper at a known board point: the colour the
     board should have there is rendered from its definition and compared with the
     photo, normalised by the local white/black levels. Pixels that disagree are the
     part. The outer ring of squares is ignored (printers clip it). A dark part on a
     black square (or a light one on white) gives no signal: --hull uses the convex
     hull of the mask (convex parts), otherwise put a white sheet under the part and
     use plain.
   plain: the part sits on a uniform surface (e.g. a white sheet over the board, the
     markers around it still visible): Otsu threshold inside --roi.
   --seed x,y (board mm) picks the component when several are found (default: the
   largest). Enclosed background regions are hole candidates. Clipped board edges
   (even a whole row lost off the page) are detected and ignored; check
   "board_clipped_mm" in the output and override with --board-valid if it is wrong.
2. Sub-pixel edges. Along the normal of the coarse contour, every 0.5 mm, the
   strongest intensity step within +-search-mm is located (parabolic peak), skipping
   steps that coincide with an edge of the board pattern. Weak steps are dropped:
   stretches with no contrast get no points, and the fitted primitives bridge them.
   The outline is split at the corners of a coarse polygon and each run is fitted
   with a line or, for runs of short turning pieces, a circular arc; holes are
   fitted with circles (polygons if they are not round).

Output (schema "outline/1"): primitives in board mm (x right, y down along the
board) and in a part frame (origin at the centre of the minimum-area rectangle,
x along its side nearest to the board x axis, y up, ready for a CAD sketch), each
with its RMS residual and "support" (fraction of its length backed by measured edge
points: low support means it was bridged, trust it less). Also <out>_overlay.png.
"""
import argparse
import json
import math
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from calibrate_camera import load_board  # noqa: E402

STEP_MM = 0.5           # spacing of the edge samples along the contour
MIN_STEP = 0.10         # minimum normalised intensity step per 0.1 mm to accept an edge
LINE_TOL_MM = 0.25      # RANSAC inlier band for lines
ARC_MAX_PIECE_MM = 6.0  # coarse polygon pieces shorter than this may belong to an arc
ARC_OK_RMS_MM = 0.15


# ----------------------------------------------------------------- view and model

def load_view(report, height):
    outs = report["outputs"]
    if height is None:
        if len(outs) != 1:
            raise SystemExit("the report has %d views; choose one with --height-mm" % len(outs))
        path = next(iter(outs))
    else:
        path = next((p for p, o in outs.items() if abs(o["height_mm"] - height) < 1e-6), None)
        if path is None:
            raise SystemExit("no view at %g mm in the report (have %s)" % (height, [o["height_mm"] for o in outs.values()]))
    img = cv2.imread(path)
    if img is None:
        raise SystemExit("cannot read %s" % path)
    return path, outs[path]["height_mm"], img


def expected_board(report, spec, h, shape):
    """Board colour behind every view pixel: E in [0, 1] (nan = unknown) and the
    pattern-edge mask, both in the view's pixel grid."""
    s = report["px_per_mm"]
    x0, y0 = report["roi_mm"][:2]
    H, W = shape
    u, v = np.meshgrid(np.arange(W, dtype=np.float64), np.arange(H, dtype=np.float64))
    bx, by = x0 + (u + 0.5) / s, y0 + (v + 0.5) / s
    C = np.array(report["pose"]["camera_center_mm"])
    zh = math.copysign(h, C[2])
    f = C[2] / (C[2] - zh)                               # ray from C through (bx, by, zh) meets z = 0
    px, py = C[0] + (bx - C[0]) * f, C[1] + (by - C[1]) * f

    nx, ny, sq = spec["squares_x"], spec["squares_y"], spec["square_mm"]
    k = 10.0                                             # px/mm of the rendered board
    board = load_board(spec)
    synth = board.generateImage((int(round(nx * sq * k)), int(round(ny * sq * k))), marginSize=0, borderBits=1)
    E = cv2.remap(synth.astype(np.float32) / 255.0, (px * k - 0.5).astype(np.float32),
                  (py * k - 0.5).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=np.nan)
    return E, px, py


def mask_clipped(E, N, px, py, spec, valid=None):
    """Printers clip the board: an edge strip, or even a whole row (off the page).
    From each side, walk inwards in 0.5 mm strips; a strip counts as printed when
    most of its should-be-black pixels are dark (judged over the whole strip, so a
    part lying on some of it does not matter). Everything before the first printed
    strip becomes unknown."""
    nx, ny, sq = spec["squares_x"], spec["squares_y"], spec["square_mm"]
    sides = (("left", px, 0.0, nx), ("right", -px, -nx * sq, nx), ("top", py, 0.0, ny), ("bottom", -py, -ny * sq, ny))
    clip = {k: 0.0 for k, *_ in sides}
    for _ in range(3):                  # a clipped row biases the columns' test and vice versa: iterate
        ok = ((px >= clip["left"]) & (px <= nx * sq - clip["right"])
              & (py >= clip["top"]) & (py <= ny * sq - clip["bottom"]))
        new = {}
        for side, coord, lim, extent in sides:
            depth = 0.0
            for d in np.arange(0.0, (extent / 2) * sq, 0.5):
                strip = (coord - lim >= d) & (coord - lim < d + 0.5) & (E < 0.1) & ok
                if strip.sum() < 20:
                    continue
                if (N[strip] < 0.4).mean() > 0.5:
                    break
                depth = d + 0.5
            new[side] = depth
        if new == clip:
            break
        clip = new
    if valid:                                            # --board-valid overrides the detection
        nxm, nym = nx * sq, ny * sq
        clip = {"left": valid[0], "top": valid[1], "right": nxm - valid[2], "bottom": nym - valid[3]}
    pad = lambda d: d + 0.5 if d else 0.0
    bad = ((px < pad(clip["left"])) | (px > nx * sq - pad(clip["right"]))
           | (py < pad(clip["top"])) | (py > ny * sq - pad(clip["bottom"])))
    E = E.copy()
    E[bad] = np.nan
    inner = ~np.isnan(E)
    gx, gy = np.gradient(np.nan_to_num(E, nan=0.5))
    edge = np.hypot(gx, gy) > 0.05
    edge = cv2.dilate(edge.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    return E, edge, inner, clip


def normalise(gray, E):
    """Map the photo to ~0 (board black) .. ~1 (paper white) with smooth local levels."""
    sig = 60
    def level(m):
        m = m.astype(np.float32)
        num = cv2.GaussianBlur(gray * m, (0, 0), sig)
        den = cv2.GaussianBlur(m, (0, 0), sig)
        return num / np.maximum(den, 1e-3), den
    known = ~np.isnan(E)
    white, wd = level(known & (E > 0.9))
    black, bd = level(known & (E < 0.1))
    gw = float(np.median(gray[known & (E > 0.9)])) if (known & (E > 0.9)).any() else float(np.percentile(gray, 95))
    gb = float(np.median(gray[known & (E < 0.1)])) if (known & (E < 0.1)).any() else float(np.percentile(gray, 5))
    white = np.where(wd > 0.02, white, gw)
    black = np.where(bd > 0.02, black, gb)
    # not clipped: saturating a dark part or a white sheet flattens one side of the
    # step and drags the sub-pixel edge towards it (measured: 1 px)
    return (gray - black) / np.maximum(white - black, 10)


# ----------------------------------------------------------------- coarse mask

def coarse_mask(N, E, inner, mode, s, roi_px, close_mm):
    N = np.clip(N, -0.5, 1.5)
    if mode == "board":
        fg = inner & (np.abs(N - np.nan_to_num(E, nan=0.5)) > 0.5)
    else:
        x0, y0, x1, y1 = roi_px
        sub = np.clip(N[y0:y1, x0:x1] * 255, 0, 255).astype(np.uint8)
        t, _ = cv2.threshold(sub, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        fg = np.zeros(N.shape, bool)
        dark = sub < t
        # the part is the class that does not touch the ROI border the most
        border = np.r_[dark[0], dark[-1], dark[:, 0], dark[:, -1]]
        fg[y0:y1, x0:x1] = dark if border.mean() < 0.5 else ~dark
    k_open = max(1, int(round(0.6 * s)))
    fg = cv2.morphologyEx(fg.astype(np.uint8), cv2.MORPH_OPEN, np.ones((k_open, k_open), np.uint8))
    k_close = max(1, int(round(close_mm * s)))
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_close, k_close)))
    return fg


def pick_part(fg, seed_px, hull, min_area_px):
    n, lab, stats, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
    if n < 2:
        raise SystemExit("no part found (nothing differs from the board): check --height-mm/--background/--roi")
    if hull:
        # a dark part on black squares shows up as disconnected patches: hull of all of them
        # (limit the search with --roi when other things are in the view)
        keep = [j for j in range(1, n) if stats[j, cv2.CC_STAT_AREA] >= min_area_px]
        pts = np.vstack([np.argwhere(lab == j)[:, ::-1] for j in keep])
        outer = cv2.convexHull(pts.astype(np.int32))
        outer = densify(outer.reshape(-1, 2).astype(np.float64), 1.0).reshape(-1, 1, 2)
        return outer, []
    if seed_px is not None:
        i = lab[seed_px[1], seed_px[0]]
        if i == 0:
            d = [np.hypot(*(np.argwhere(lab == j).mean(0)[::-1] - seed_px)) for j in range(1, n)]
            i = 1 + int(np.argmin(d))
    else:
        i = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    part = (lab == i).astype(np.uint8)
    cs, hier = cv2.findContours(part, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    outer_i = max(range(len(cs)), key=lambda j: cv2.contourArea(cs[j]) if hier[0][j][3] < 0 else -1)
    outer = cs[outer_i]
    holes = [cs[j] for j in range(len(cs)) if hier[0][j][3] == outer_i]
    return outer, holes


def densify(poly, step):
    out = []
    for a, b in zip(poly, np.roll(poly, -1, 0)):
        n = max(1, int(np.ceil(np.linalg.norm(b - a) / step)))
        out += [a + (b - a) * t / n for t in range(n)]
    return np.array(out)


# ----------------------------------------------------------------- sub-pixel edges

def refine(contour, N, edge, s, search_mm):
    """Sub-pixel edge points along the normals of a closed contour (px)."""
    c = contour.reshape(-1, 2).astype(np.float64)
    if len(c) > 10:                                      # circular smoothing (~1 mm): stable normals
        sig = max(2.0, s * 0.8)
        k = np.exp(-0.5 * (np.arange(-3 * int(sig), 3 * int(sig) + 1) / sig) ** 2)
        k /= k.sum()
        pad = len(k) // 2
        cc = np.vstack([c[-pad:], c, c[:pad]])
        c = np.stack([np.convolve(cc[:, 0], k, "valid"), np.convolve(cc[:, 1], k, "valid")], 1)
    c = np.vstack([c, c[:1]])                            # closed
    length = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))]
    ts = np.arange(0, length[-1], STEP_MM * s)
    pts = np.stack([np.interp(ts, length, c[:, 0]), np.interp(ts, length, c[:, 1])], 1)
    tang = np.gradient(pts, axis=0)
    tang /= np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-9)
    nrm = np.stack([tang[:, 1], -tang[:, 0]], 1)
    R = search_mm * s
    t = np.arange(-R, R + 1e-9, 0.25)
    X = (pts[:, None, 0] + nrm[:, None, 0] * t[None]).astype(np.float32)
    Y = (pts[:, None, 1] + nrm[:, None, 1] * t[None]).astype(np.float32)
    prof = cv2.remap(N.astype(np.float32), X, Y, cv2.INTER_LINEAR, borderValue=np.nan)
    ed = cv2.remap(edge.astype(np.float32), X, Y, cv2.INTER_NEAREST, borderValue=1) > 0.5
    lag = max(1, int(round(0.1 * s / 0.25)))            # step measured over ~0.1 mm
    d = np.full(prof.shape, 0.0)
    d[:, lag:-lag] = np.abs(prof[:, 2 * lag:] - prof[:, :-2 * lag])
    d[ed] = 0
    d = np.nan_to_num(d)
    out, idx = [], []
    for i in range(len(pts)):
        j = int(np.argmax(d[i]))
        if d[i, j] < MIN_STEP or j in (0, len(t) - 1):
            continue
        a, b, cc = d[i, j - 1], d[i, j], d[i, j + 1]
        den = a - 2 * b + cc
        off = 0.5 * (a - cc) / den if den else 0.0
        out.append(pts[i] + nrm[i] * (t[j] + off * 0.25))
        idx.append(ts[i])
    return np.array(out), np.array(idx), length[-1], pts


# ----------------------------------------------------------------- fitting

def fit_line(P):
    best = None
    rng = np.random.default_rng(0)
    for _ in range(min(300, len(P) * 3)):
        i, j = rng.choice(len(P), 2, replace=False)
        d = P[j] - P[i]
        if np.linalg.norm(d) < 1e-9:
            continue
        n = np.array([-d[1], d[0]]) / np.linalg.norm(d)
        inl = np.abs((P - P[i]) @ n) < LINE_TOL_MM
        if best is None or inl.sum() > best.sum():
            best = inl
    Q = P[best]
    m = Q.mean(0)
    _, _, vt = np.linalg.svd(Q - m)
    dirv = vt[0]
    r = (Q - m) @ vt[1]
    return {"point": m, "dir": dirv, "rms": float(np.sqrt((r ** 2).mean())), "inliers": best}


def fit_circle(P):
    A = np.c_[2 * P, np.ones(len(P))]
    b = (P ** 2).sum(1)
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    cx, cy = sol[:2]
    r = math.sqrt(max(sol[2] + cx ** 2 + cy ** 2, 0))
    for _ in range(10):                                   # geometric refinement (Gauss-Newton)
        dxy = P - [cx, cy]
        dist = np.linalg.norm(dxy, axis=1)
        J = np.c_[-dxy / dist[:, None], -np.ones(len(P))]
        res = dist - r
        step, *_ = np.linalg.lstsq(J, -res, rcond=None)
        cx, cy, r = cx + step[0], cy + step[1], r + step[2]
    res = np.linalg.norm(P - [cx, cy], axis=1) - r
    return {"center": np.array([cx, cy]), "radius": float(r), "rms": float(np.sqrt((res ** 2).mean()))}


def split_runs(coarse_mm, pts_mm, arc_len):
    """Corners of a coarse polygon -> list of (start, end) arc-length intervals, each
    tagged 'line' or 'arc?' (a run of short pieces turning the same way)."""
    total = arc_len[-1]
    poly = cv2.approxPolyDP(coarse_mm.astype(np.float32).reshape(-1, 1, 2), 0.8, True).reshape(-1, 2)
    # arc length of each polygon vertex along the densified coarse contour
    vs = []
    for p in poly:
        vs.append(arc_len[int(np.argmin(np.linalg.norm(coarse_mm - p, axis=1)))])
    vs = sorted(set(vs))
    pieces = [(vs[i], vs[(i + 1) % len(vs)] + (total if i == len(vs) - 1 else 0)) for i in range(len(vs))]
    runs, cur = [], None
    for a, b in pieces:
        short = (b - a) < ARC_MAX_PIECE_MM
        if short and cur is not None and cur[2] == "arc?":
            cur[1] = b
        else:
            if cur is not None:
                runs.append(cur)
            cur = [a, b, "arc?" if short else "line"]
    runs.append(cur)
    if len(runs) > 1 and runs[0][2] == runs[-1][2] == "arc?":     # wrap-around merge
        runs[0][0] = runs[-1][0] - total
        runs.pop()
    return runs, total


def fit_outline(ref_mm, ref_t, coarse_mm, total_len):
    arc_len = np.r_[0, np.cumsum(np.linalg.norm(np.diff(coarse_mm, axis=0), axis=1))]
    runs, total = split_runs(coarse_mm, ref_mm, arc_len)
    prims = []
    for a, b, kind in runs:
        tt = ref_t % total
        sel = ((tt >= a) & (tt < b)) | ((tt + total >= a) & (tt + total < b)) | ((tt - total >= a) & (tt - total < b))
        order = np.argsort((tt - a) % total)                    # along the contour, also across its start
        ref_o, tt_o, sel = ref_mm[order], tt[order], sel[order]
        margin = 0.15 * (b - a)                                    # keep away from corners
        core = sel & (((tt_o - a) % total > margin) & ((b - tt_o) % total > margin))
        P = ref_o[core] if core.sum() >= 5 else ref_o[sel]
        span = b - a
        if len(P) < 4:
            prims.append({"type": "gap", "span_mm": span})
            continue
        line = fit_line(P)
        if kind == "arc?" or line["rms"] > ARC_OK_RMS_MM:
            circ = fit_circle(ref_o[sel]) if sel.sum() >= 5 else None
            if circ and circ["rms"] < min(line["rms"], ARC_OK_RMS_MM) and circ["radius"] < 5 * span:
                prims.append({"type": "arc", **circ, "pts": ref_o[sel], "span_mm": span})
                continue
        prims.append({"type": "line", **line, "pts": P, "span_mm": span})
    # merge consecutive collinear lines
    merged = []
    for p in prims:
        q = merged[-1] if merged else None
        if q and p["type"] == q["type"] == "line":
            ang = math.degrees(math.acos(min(1, abs(float(p["dir"] @ q["dir"])))))
            off = abs(float((p["point"] - q["point"]) @ np.array([-q["dir"][1], q["dir"][0]])))
            if ang < 1.5 and off < 0.3:
                P = np.vstack([q["pts"], p["pts"]])
                merged[-1] = {"type": "line", **fit_line(P), "pts": P, "span_mm": q["span_mm"] + p["span_mm"]}
                continue
        merged.append(p)
    if len(merged) > 2 and merged[0]["type"] == merged[-1]["type"] == "line":
        p, q = merged[0], merged[-1]
        ang = math.degrees(math.acos(min(1, abs(float(p["dir"] @ q["dir"])))))
        off = abs(float((p["point"] - q["point"]) @ np.array([-q["dir"][1], q["dir"][0]])))
        if ang < 1.5 and off < 0.3:
            P = np.vstack([q["pts"], p["pts"]])
            merged[0] = {"type": "line", **fit_line(P), "pts": P, "span_mm": q["span_mm"] + p["span_mm"]}
            merged.pop()
    return [m for m in merged if m["type"] != "gap"]


def intersect(l1, l2):
    A = np.c_[l1["dir"], -l2["dir"]]
    if abs(np.linalg.det(A)) < 1e-9:
        return None
    t = np.linalg.solve(A, l2["point"] - l1["point"])
    return l1["point"] + t[0] * l1["dir"]


def close_outline(prims):
    """Endpoints: line-line intersections; lines next to arcs end at the projection of
    the arc's end point; arcs keep their measured angular extent."""
    n = len(prims)
    for p in prims:
        if p["type"] == "arc":
            ang = np.arctan2(p["pts"][:, 1] - p["center"][1], p["pts"][:, 0] - p["center"][0])
            p["a0"], p["a1"] = ang[0], ang[-1]
            p["start"] = p["center"] + p["radius"] * np.array([np.cos(ang[0]), np.sin(ang[0])])
            p["end"] = p["center"] + p["radius"] * np.array([np.cos(ang[-1]), np.sin(ang[-1])])
    for i, p in enumerate(prims):
        if p["type"] != "line":
            continue
        prv, nxt = prims[i - 1], prims[(i + 1) % n]
        proj = lambda q: p["point"] + ((q - p["point"]) @ p["dir"]) * p["dir"]
        s = intersect(prv, p) if prv["type"] == "line" else proj(prv["end"])
        e = intersect(p, nxt) if nxt["type"] == "line" else proj(nxt["start"])
        # nearly parallel neighbours meet far away: end at the measured points instead
        far = lambda q, pts: q is not None and np.min(np.linalg.norm(pts - q, axis=1)) > max(5.0, 0.5 * p["span_mm"])
        if far(s, p["pts"]) or (s is not None and far(s, prv["pts"])):
            s = None
        if far(e, p["pts"]) or (e is not None and far(e, nxt["pts"])):
            e = None
        # orient the direction along the contour
        if s is None or e is None:
            t = (p["pts"] - p["point"]) @ p["dir"]
            s = p["point"] + t.min() * p["dir"] if s is None else s
            e = p["point"] + t.max() * p["dir"] if e is None else e
        p["start"], p["end"] = s, e
    # line-arc joins that are tangent: move the join to the exact tangent point (foot of
    # the perpendicular from the arc centre) and flag it for the sketch constraints
    for i, p in enumerate(prims):
        q = prims[(i + 1) % n]
        p["tangent_next"] = False
        if {p["type"], q["type"]} != {"line", "arc"}:
            continue
        line, arc = (p, q) if p["type"] == "line" else (q, p)
        foot = line["point"] + ((arc["center"] - line["point"]) @ line["dir"]) * line["dir"]
        dist = np.linalg.norm(foot - arc["center"])
        if abs(dist - arc["radius"]) < max(0.3, 0.05 * arc["radius"]):
            p["tangent_next"] = True
            if p is line:
                line["end"] = foot; arc["start"] = foot
                arc["a0"] = math.atan2(foot[1] - arc["center"][1], foot[0] - arc["center"][0])
            else:
                arc["end"] = foot; line["start"] = foot
                arc["a1"] = math.atan2(foot[1] - arc["center"][1], foot[0] - arc["center"][0])
    for p in prims:
        L = (np.linalg.norm(p["end"] - p["start"]) if p["type"] == "line"
             else p["radius"] * abs(np.angle(np.exp(1j * (p["a1"] - p["a0"])))))
        p["length_mm"] = float(L)
        p["support"] = float(min(1.0, len(p["pts"]) * STEP_MM / max(L, 1e-6)))
    return prims


# ----------------------------------------------------------------- output

def to_part_frame(points, center, theta):
    c, s_ = math.cos(-theta), math.sin(-theta)
    d = np.atleast_2d(points) - center
    x = d[:, 0] * c - d[:, 1] * s_
    y = d[:, 0] * s_ + d[:, 1] * c
    return np.c_[x, -y]                                    # y up


def prim_json(p, center, theta):
    r = lambda a: [round(float(v), 3) for v in a]
    if p["type"] == "line":
        s, e = to_part_frame(np.vstack([p["start"], p["end"]]), center, theta)
        return ({"type": "line", "start": r(p["start"]), "end": r(p["end"]), "length_mm": round(p["length_mm"], 3),
                 "rms_mm": round(p["rms"], 3), "support": round(p["support"], 2), "tangent_next": p["tangent_next"]},
                {"type": "line", "start": r(s), "end": r(e), "length_mm": round(p["length_mm"], 3), "tangent_next": p["tangent_next"]})
    c = to_part_frame(p["center"], center, theta)[0]
    s, e = to_part_frame(np.vstack([p["start"], p["end"]]), center, theta)
    return ({"type": p["type"], "center": r(p["center"]), "radius": round(p["radius"], 3),
             "start": r(p["start"]), "end": r(p["end"]), "rms_mm": round(p["rms"], 3), "support": round(p["support"], 2),
             "tangent_next": p["tangent_next"]},
            {"type": p["type"], "center": r(c), "radius": round(p["radius"], 3), "start": r(s), "end": r(e),
             "tangent_next": p["tangent_next"]})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("report"); ap.add_argument("out")
    ap.add_argument("--height-mm", type=float)
    ap.add_argument("--background", choices=["board", "plain"], default="board")
    ap.add_argument("--seed", help="x,y board mm inside the part")
    ap.add_argument("--roi", help="x0,y0,x1,y1 board mm (plain mode: the uniform area around the part)")
    ap.add_argument("--hull", action="store_true", help="use the convex hull of the mask as the guide (convex parts)")
    ap.add_argument("--board-valid", help="x0,y0,x1,y1 board mm fully printed (overrides the clipping detection)")
    ap.add_argument("--close-mm", type=float, default=3.0)
    ap.add_argument("--min-hole-mm", type=float, default=2.0, help="smallest hole diameter reported")
    ap.add_argument("--search-mm", type=float, default=1.5)
    a = ap.parse_args()

    report = json.load(open(a.report))
    spec = json.load(open(report["board"]))
    path, h, img = load_view(report, a.height_mm)
    s = report["px_per_mm"]
    x0, y0 = report["roi_mm"][:2]
    to_px = lambda x, y: (int(round((x - x0) * s)), int(round((y - y0) * s)))
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    E, bpx, bpy = expected_board(report, spec, h, gray.shape)
    sq, nx, ny = spec["square_mm"], spec["squares_x"], spec["squares_y"]
    central = (bpx > sq) & (bpx < (nx - 1) * sq) & (bpy > sq) & (bpy < (ny - 2) * sq)
    N = normalise(gray, np.where(central, E, np.nan))          # levels from squares surely printed
    E, edge, inner, clip = mask_clipped(E, N, bpx, bpy, spec,
                                        [float(v) for v in a.board_valid.split(",")] if a.board_valid else None)
    N = normalise(gray, E)

    roi_px = None
    if a.roi:
        rx0, ry0, rx1, ry1 = (float(v) for v in a.roi.split(","))
        (px0, py0), (px1, py1) = to_px(rx0, ry0), to_px(rx1, ry1)
        roi_px = (max(px0, 0), max(py0, 0), min(px1, gray.shape[1]), min(py1, gray.shape[0]))
    elif a.background == "plain":
        raise SystemExit("plain background needs --roi (the uniform area around the part)")
    fg = coarse_mask(N, E, inner, a.background, s, roi_px, a.close_mm)
    if a.background == "board" and roi_px:
        m = np.zeros_like(fg); m[roi_px[1]:roi_px[3], roi_px[0]:roi_px[2]] = 1; fg &= m
    seed = to_px(*(float(v) for v in a.seed.split(","))) if a.seed else None
    outer, holes = pick_part(fg, seed, a.hull, int((2 * s) ** 2))
    edge_ref = edge if a.background == "board" else np.zeros_like(edge)

    px2mm = lambda P: np.c_[x0 + (P[:, 0] + 0.5) / s, y0 + (P[:, 1] + 0.5) / s]
    ref, ref_t, total, samples = refine(outer, N, edge_ref, s, a.search_mm)
    warnings = []
    if len(ref) < 20:
        raise SystemExit("only %d edge points found: no contrast along the outline" % len(ref))
    coverage = len(ref) / max(1, len(samples))
    if coverage < 0.6:
        warnings.append("only %.0f %% of the outline has a measurable edge (dark part on black squares?): "
                        "bridged stretches are less reliable; a white sheet under the part fixes it" % (100 * coverage))
    ref_mm, ref_t_mm = px2mm(ref), ref_t / s
    coarse_mm = px2mm(samples)
    prims = close_outline(fit_outline(ref_mm, ref_t_mm, coarse_mm, total / s))

    # holes
    hole_out = []
    for hc in holes:
        area_mm2 = cv2.contourArea(hc) / s ** 2
        if area_mm2 < math.pi * (a.min_hole_mm / 2) ** 2:
            continue
        hr, _, _, hs = refine(hc, N, edge_ref, s, min(a.search_mm, 1.0))
        if len(hr) < 12:
            continue
        P = px2mm(hr)
        circ = fit_circle(P)
        cov = len(hr) / max(1, len(hs))
        if circ["rms"] < 0.1 + 0.01 * circ["radius"]:
            hole_out.append({"type": "circle", "center": circ["center"], "radius": circ["radius"], "rms": circ["rms"],
                             "support": cov, "pts": P})
        else:
            poly = cv2.approxPolyDP(P.astype(np.float32).reshape(-1, 1, 2), 0.3, True).reshape(-1, 2)
            hole_out.append({"type": "polygon", "points": poly, "support": cov, "pts": P})

    # part frame: minimum-area rectangle of the measured outline
    allp = np.vstack([p["pts"] for p in prims])
    (cx, cy), (rw, rh), ang = cv2.minAreaRect(allp.astype(np.float32))
    theta = math.radians(ang)
    theta = (theta + math.pi / 4) % (math.pi / 2) - math.pi / 4   # side nearest the board x axis
    if abs(math.degrees(theta) - ang) % 180 > 45:
        rw, rh = rh, rw
    center = np.array([cx, cy])
    ext = to_part_frame(allp, center, theta)
    size = [float(ext[:, 0].max() - ext[:, 0].min()), float(ext[:, 1].max() - ext[:, 1].min())]

    board_prims, part_prims = zip(*[prim_json(p, center, theta) for p in prims])
    holes_b, holes_p = [], []
    for hh in hole_out:
        if hh["type"] == "circle":
            c = to_part_frame(hh["center"], center, theta)[0]
            holes_b.append({"type": "circle", "center": [round(float(v), 3) for v in hh["center"]],
                            "diameter": round(2 * hh["radius"], 3), "rms_mm": round(hh["rms"], 3), "support": round(hh["support"], 2)})
            holes_p.append({"type": "circle", "center": [round(float(v), 3) for v in c], "diameter": round(2 * hh["radius"], 3)})
        else:
            holes_b.append({"type": "polygon", "points": [[round(float(v), 3) for v in q] for q in hh["points"]],
                            "support": round(hh["support"], 2)})
            holes_p.append({"type": "polygon", "points": [[round(float(v), 3) for v in q]
                                                          for q in to_part_frame(hh["points"], center, theta)]})
    low = [i for i, p in enumerate(prims) if p["support"] < 0.3]
    if low:
        warnings.append("primitives %s have support < 0.3 (mostly bridged)" % low)

    result = {
        "schema": "outline/1", "view": path, "height_mm": h, "px_per_mm": s, "background": a.background,
        "edge_coverage": round(coverage, 2), "board_clipped_mm": clip,
        "bbox": {"size_mm": [round(v, 3) for v in size], "center_board_mm": [round(cx, 3), round(cy, 3)],
                 "angle_deg": round(math.degrees(theta), 3)},
        "board_frame": {"outer": list(board_prims), "holes": holes_b},
        "part_frame": {"note": "origin at the bbox centre, x along its side nearest to the board x axis, y up",
                       "outer": list(part_prims), "holes": holes_p},
        "warnings": warnings,
    }
    with open(a.out, "w") as fh:
        json.dump(result, fh, indent=1)

    # overlay
    vis = img.copy()
    P = lambda q: tuple(int(round(v)) for v in ((q[0] - x0) * s, (q[1] - y0) * s))
    cv2.polylines(vis, [samples.astype(np.int32).reshape(-1, 1, 2)], True, (255, 200, 0), 1)
    for q in ref:
        cv2.circle(vis, (int(q[0]), int(q[1])), 2, (0, 255, 0), -1)
    for i, p in enumerate(prims):
        if p["type"] == "line":
            cv2.line(vis, P(p["start"]), P(p["end"]), (0, 0, 255), 2)
            mid = (p["start"] + p["end"]) / 2
        else:
            pts = [p["center"] + p["radius"] * np.array([math.cos(t), math.sin(t)])
                   for t in np.linspace(p["a0"], p["a0"] + np.angle(np.exp(1j * (p["a1"] - p["a0"]))), 30)]
            cv2.polylines(vis, [np.array([P(q) for q in pts], np.int32).reshape(-1, 1, 2)], False, (0, 0, 255), 2)
            mid = pts[15]
        cv2.putText(vis, str(i), P(mid), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
    for hh in hole_out:
        if hh["type"] == "circle":
            cv2.circle(vis, P(hh["center"]), int(round(hh["radius"] * s)), (255, 0, 0), 2)
            cv2.putText(vis, "d%.2f" % (2 * hh["radius"]), P(hh["center"]), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 0, 0), 2)
        else:
            cv2.polylines(vis, [np.array([P(q) for q in hh["points"]], np.int32).reshape(-1, 1, 2)], True, (255, 0, 0), 2)
    cv2.imwrite(os.path.splitext(a.out)[0] + "_overlay.png", vis)

    print(json.dumps({"bbox_mm": result["bbox"], "edge_coverage": result["edge_coverage"],
                      "outer": [(i, q["type"], q.get("length_mm") or q.get("radius"), q["rms_mm"], q["support"])
                                for i, q in enumerate(result["board_frame"]["outer"])],
                      "holes": [(q["type"], q.get("diameter"), q.get("rms_mm")) for q in holes_b],
                      "warnings": warnings}, indent=1))


if __name__ == "__main__":
    main()
