#!/usr/bin/env python3
"""Camera calibration (intrinsics + lens distortion) from ChArUco photos.

usage:
  uv run --no-project --with opencv-contrib-python-headless \\
      python calibrate_camera.py <photos_dir> <board.json> <out_camera.json>
        [--model full|k1k2|k1] [--features auto|charuco|markers]

--model k1 fits only the first radial term (k2 = k3 = p1 = p2 = 0): use it when the
photos do not cover the frame edges, where the higher terms are otherwise noise.
k1k2 (k3 = p1 = p2 = 0) is the usual choice for a phone once coverage is good.

--features: ChArUco corners are the best features when the white band between marker
and square is wide. On boards where the marker nearly fills the square (e.g. 23 on
25 mm: a 1 mm band) cornerSubPix is pulled into the band (0.5-0.7 mm bias, seen on
real photos), so "auto" switches to the ArUco marker corners when the band is under
10 % of the square. In both modes, markers/corners that do not fit the view's
homography and points over 3 px after a first calibration are dropped (blurred
views where the band closes and a marker merges with its neighbour square).
The fitted marker size is reported ("marker_mm_fitted"): printers bleed, so trust it
over the nominal value when they disagree.

board.json: {"dictionary", "squares_x", "squares_y", "square_mm", "marker_mm",
             "legacy_pattern"?} (make_board.py writes one; any ChArUco works).
Writes out_camera.json (K, distortion, image size, RMS, 1-sigma uncertainties,
per-view error, frame coverage) and <out>_coverage.png (every detected corner on
the frame, with the 6x4 coverage grid). The absolute square size does not affect
intrinsics or distortion; it matters later, when measuring.
"""
import json
import os

import cv2
import numpy as np

MIN_CORNERS = 8
MIN_MARKERS = 6
OUTLIER_PX = 3.0
GRID = (6, 4)


def load_board(spec):
    d = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, spec["dictionary"]))
    b = cv2.aruco.CharucoBoard((spec["squares_x"], spec["squares_y"]),
                               float(spec["square_mm"]), float(spec["marker_mm"]), d)
    b.setLegacyPattern(bool(spec.get("legacy_pattern", False)))
    return b


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("photos"); ap.add_argument("board_json"); ap.add_argument("out")
    ap.add_argument("--model", choices=["full", "k1k2", "k1"], default="k1k2")
    ap.add_argument("--features", choices=["auto", "charuco", "markers"], default="auto")
    a = ap.parse_args()
    photos, board_json, out = a.photos, a.board_json, a.out
    flags = {"full": 0,
             "k1k2": cv2.CALIB_FIX_K3 | cv2.CALIB_ZERO_TANGENT_DIST,
             "k1": cv2.CALIB_FIX_K2 | cv2.CALIB_FIX_K3 | cv2.CALIB_ZERO_TANGENT_DIST}[a.model]
    spec = json.load(open(board_json))
    board = load_board(spec)
    band = (spec["square_mm"] - spec["marker_mm"]) / 2 / spec["square_mm"]
    features = a.features if a.features != "auto" else ("markers" if band < 0.10 else "charuco")
    min_pts = MIN_CORNERS if features == "charuco" else 4 * MIN_MARKERS
    params = cv2.aruco.DetectorParameters()
    params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    params.cornerRefinementWinSize = 4
    det = cv2.aruco.CharucoDetector(board, cv2.aruco.CharucoParameters(), params)
    mdet = cv2.aruco.ArucoDetector(board.getDictionary(), params)
    mobj = {int(i): np.float32(o) for i, o in zip(board.getIds().flatten(), board.getObjPoints())}
    files = sorted(f for f in os.listdir(photos) if f.lower().endswith((".jpg", ".jpeg", ".png")))
    sizes = {}
    for f in files:
        h, w = cv2.imread(os.path.join(photos, f), cv2.IMREAD_GRAYSCALE).shape
        sizes.setdefault((w, h), []).append(f)
    size = max(sizes, key=lambda k: len(sizes[k]))
    skipped = {f: "image size %dx%d differs from %dx%d (rotated photo without EXIF?)" % (k + size)
               for k, fs in sizes.items() if k != size for f in fs}
    views = []   # [file, object pts (N,3), image pts (N,2)]
    for f in sizes[size]:
        g = cv2.imread(os.path.join(photos, f), cv2.IMREAD_GRAYSCALE)
        if features == "charuco":
            c, ids, _, _ = det.detectBoard(g)
            n = 0 if ids is None else len(ids)
            if n < MIN_CORNERS:
                skipped[f] = "only %d ChArUco corners" % n
                continue
            o, i = board.matchImagePoints(c, ids)
            o, i = o.reshape(-1, 3), i.reshape(-1, 2)
            H, _ = cv2.findHomography(o[:, :2], i, cv2.LMEDS)
            e = np.linalg.norm(cv2.perspectiveTransform(o[:, None, :2].astype(np.float64), H).reshape(-1, 2) - i, axis=1)
            keep = e < max(3 * np.median(e), 4)
        else:
            mc, mi, _ = mdet.detectMarkers(g)
            pairs = [] if mi is None else [(mobj[int(k)], c.reshape(4, 2)) for c, k in zip(mc, mi.flatten()) if int(k) in mobj]
            if len(pairs) < MIN_MARKERS:
                skipped[f] = "only %d markers" % len(pairs)
                continue
            O = np.array([p[0] for p in pairs]); I = np.array([p[1] for p in pairs])
            H, _ = cv2.findHomography(O[:, :, :2].reshape(-1, 2), I.reshape(-1, 2), cv2.LMEDS)
            e = np.linalg.norm(cv2.perspectiveTransform(O[:, :, :2].reshape(-1, 1, 2).astype(np.float64), H).reshape(-1, 4, 2) - I, axis=2).max(1)
            good = e < max(3 * np.median(e), 4)          # whole marker in or out
            keep = np.repeat(good, 4)
            o, i = O.reshape(-1, 3), I.reshape(-1, 2)
        if keep.sum() < min_pts:
            skipped[f] = "too few consistent points (%d)" % keep.sum()
            continue
        views.append([f, o[keep].astype(np.float32), i[keep].astype(np.float32)])

    def calibrate(vs):
        return cv2.calibrateCameraExtended([v[1] for v in vs], [v[2].reshape(-1, 1, 2) for v in vs],
                                           size, None, None, flags=flags)

    # reject points (and then views) that stay far from the model after a first fit
    for _ in range(3):
        if len(views) < 5:
            break
        _, K, dist, rvecs, tvecs, *_ = calibrate(views)
        nv = []
        for v, r, t in zip(views, rvecs, tvecs):
            e = np.linalg.norm(cv2.projectPoints(v[1], r, t, K, dist)[0].reshape(-1, 2) - v[2], axis=1)
            if features == "markers":
                e = np.repeat(e.reshape(-1, 4).max(1), 4)
            m = e < OUTLIER_PX
            if m.sum() >= min_pts:
                nv.append([v[0], v[1][m], v[2][m]])
            else:
                skipped[v[0]] = "only %d points under %.0f px after the first fit (blurred?)" % (m.sum(), OUTLIER_PX)
        views = nv
    if len(views) < 5:
        raise SystemExit("need at least 5 usable views, got %d: %s" % (len(views), skipped))
    used = [v[0] for v in views]
    per_count = {v[0]: len(v[1]) for v in views}
    imgp = [v[2].reshape(-1, 1, 2) for v in views]

    rms, K, dist, rvecs, tvecs, std_int, _, per_view = calibrate(views)

    # printed marker size: undistort, map each marker back to the board plane, measure it
    marker_fit = None
    if features == "markers":
        sz = []
        for v in views:
            u = cv2.undistortPoints(v[2].reshape(-1, 1, 2), K, dist, P=K).reshape(-1, 4, 2)
            o = v[1].reshape(-1, 4, 3)[:, :, :2]
            ctr = o.mean(1)
            Hc, _ = cv2.findHomography(ctr.reshape(-1, 1, 2).astype(np.float64), u.mean(1).reshape(-1, 1, 2).astype(np.float64))
            back = cv2.perspectiveTransform(u.reshape(-1, 1, 2).astype(np.float64), np.linalg.inv(Hc)).reshape(-1, 4, 2)
            sz += list(2 * np.abs(back - back.mean(1, keepdims=True)).mean((1, 2)))
        marker_fit = float(np.median(sz))
    std = std_int.flatten()
    names = ["fx", "fy", "cx", "cy", "k1", "k2", "p1", "p2", "k3"]

    # coverage of the frame by detected corners (distortion is only constrained where corners fall)
    cells = np.zeros(GRID[::-1], bool)
    for p in imgp:
        for x, y in p.reshape(-1, 2):
            cells[min(int(y / size[1] * GRID[1]), GRID[1] - 1), min(int(x / size[0] * GRID[0]), GRID[0] - 1)] = True
    coverage = float(cells.mean())

    w, h = size
    fov = [float(np.degrees(2 * np.arctan(w / (2 * K[0, 0])))), float(np.degrees(2 * np.arctan(h / (2 * K[1, 1]))))]
    result = {
        "image_size": [w, h], "K": K.tolist(), "dist": dist.flatten().tolist(), "model": "opencv k1 k2 p1 p2 k3 (fitted: %s)" % a.model, "features": features,
        "rms_px": float(rms), "views_used": len(used), "views_skipped": skipped,
        "per_view_rms_px": {f: float(e) for f, e in zip(used, per_view.flatten())},
        "corners_per_view": per_count,
        "sigma": {n: float(s) for n, s in zip(names, std[:9])},
        "coverage_6x4": coverage, "fov_deg": fov, "board": spec, "marker_mm_fitted": marker_fit,
    }
    with open(out, "w") as fh:
        json.dump(result, fh, indent=2)

    # coverage picture
    vis = np.full((h // 4, w // 4, 3), 255, np.uint8)
    for gx in range(1, GRID[0]):
        cv2.line(vis, (gx * w // 4 // GRID[0], 0), (gx * w // 4 // GRID[0], h // 4), (200, 200, 200), 1)
    for gy in range(1, GRID[1]):
        cv2.line(vis, (0, gy * h // 4 // GRID[1]), (w // 4, gy * h // 4 // GRID[1]), (200, 200, 200), 1)
    for k, p in enumerate(imgp):
        col = tuple(int(c) for c in cv2.applyColorMap(np.uint8([[k * 255 // max(1, len(imgp) - 1)]]), cv2.COLORMAP_JET)[0, 0])
        for x, y in p.reshape(-1, 2):
            cv2.circle(vis, (int(x / 4), int(y / 4)), 3, col, -1)
    cv2.imwrite(os.path.splitext(out)[0] + "_coverage.png", vis)

    print(json.dumps({"features": features, "rms_px": round(rms, 3), "views": len(used), "skipped": skipped,
                      "marker_mm_fitted": marker_fit and round(marker_fit, 3),
                      "fx": round(K[0, 0], 1), "fy": round(K[1, 1], 1), "cx": round(K[0, 2], 1), "cy": round(K[1, 2], 1),
                      "dist": [round(v, 4) for v in dist.flatten()],
                      "sigma": {n: round(float(s), 4) for n, s in zip(names, std[:9])},
                      "coverage_6x4": round(coverage, 2), "fov_deg": [round(v, 1) for v in fov]}, indent=1))


if __name__ == "__main__":
    main()
