#!/usr/bin/env python3
"""Metric top view of a part photographed on the calibration board.

usage:
  uv run --no-project --with opencv-contrib-python-headless \\
      python rectify.py <photo> <camera.json> <board.json> <out_prefix>
          [--height-mm 0[,h2,...]] [--px-per-mm 10] [--margin-mm 15]
          [--roi x0,y0,x1,y1] [--check]

The board's markers give its pose (solvePnP on the undistorted marker corners, with
outlier rejection). Every output pixel is a point of the plane parallel to the board
at --height-mm above the paper, projected into the photo through the calibrated
lens model and sampled (cv2.remap). The result is a true orthographic view of that
plane at --px-per-mm: distances between features lying on that plane can be
measured directly in pixels / px_per_mm.

Why the height matters: the markers fix the scale at the paper surface. A face h mm
above it is closer to the camera and looks bigger by about h / distance (10 mm at
30 cm = 3 %). Give the caliper height of the face you want to measure; several
heights (comma list) write one image per height.

Coordinates: board frame, mm, origin at the board's top-left outer corner, x to the
right and y down along the printed board (as OpenCV defines the ChArUco board).
Output pixel (u, v) is board point (x0 + (u + 0.5) / s, y0 + (v + 0.5) / s).
Default region: the whole board plus --margin-mm; --roi overrides it.
Portrait photos are turned to the landscape calibration orientation (both turns are
tried, the better pose fit wins), so the phone can be held either way.

Writes, per height: <out_prefix>_h<h>.png and one <out_prefix>.json with the pose,
quality figures and warnings. --check re-detects the markers in the h = 0 view and
reports how far they land from where the board says they are (mm): the end-to-end
accuracy of calibration + pose + resampling for that photo.
"""
import argparse
import json
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from calibrate_camera import load_board  # noqa: E402

MIN_MARKERS = 6
EDGE_R = 0.6          # normalised radius beyond which the lens model is poorly constrained
MAX_TILT_DEG = 20.0


def detector(board):
    p = cv2.aruco.DetectorParameters()
    p.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    p.cornerRefinementWinSize = 4
    return cv2.aruco.ArucoDetector(board.getDictionary(), p)


def marker_points(det, board, gray):
    """Object (N,3) and image (N,2) points of every detected marker corner, plus ids."""
    mobj = {int(i): np.float64(o) for i, o in zip(board.getIds().flatten(), board.getObjPoints())}
    mc, mi, _ = det.detectMarkers(gray)
    if mi is None:
        return np.zeros((0, 3)), np.zeros((0, 2)), []
    pairs = [(int(k), mobj[int(k)], c.reshape(4, 2)) for c, k in zip(mc, mi.flatten()) if int(k) in mobj]
    if not pairs:
        return np.zeros((0, 3)), np.zeros((0, 2)), []
    return (np.vstack([p[1] for p in pairs]), np.vstack([p[2] for p in pairs]).astype(np.float64),
            [p[0] for p in pairs])


def board_pose(obj, img, K, D):
    """Planar pose with whole-marker outlier rejection; returns rvec, tvec, inlier mask, rms px."""
    ok, rv, tv, inl = cv2.solvePnPRansac(obj, img, K, D, reprojectionError=4.0,
                                         flags=cv2.SOLVEPNP_IPPE, iterationsCount=200)
    if not ok:
        raise SystemExit("could not estimate the board pose")
    mask = np.zeros(len(obj), bool)
    mask[inl.flatten()] = True
    mask = np.repeat(mask.reshape(-1, 4).all(1), 4)          # a marker is in or out as a whole
    rv, tv = cv2.solvePnPRefineLM(obj[mask], img[mask], K, D, rv, tv)
    e = np.linalg.norm(cv2.projectPoints(obj[mask], rv, tv, K, D)[0].reshape(-1, 2) - img[mask], axis=1)
    return rv, tv, mask, float(np.sqrt((e ** 2).mean()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("photo"); ap.add_argument("camera_json"); ap.add_argument("board_json"); ap.add_argument("out_prefix")
    ap.add_argument("--height-mm", default="0", help="height(s) above the paper, comma separated")
    ap.add_argument("--px-per-mm", type=float, default=10.0)
    ap.add_argument("--margin-mm", type=float, default=15.0)
    ap.add_argument("--roi", help="x0,y0,x1,y1 in board mm (default: board + margin)")
    ap.add_argument("--check", action="store_true", help="re-detect markers in the h=0 view and report the error")
    a = ap.parse_args()

    cam = json.load(open(a.camera_json))
    spec = json.load(open(a.board_json))
    K, D = np.array(cam["K"], float), np.array(cam["dist"], float)
    board = load_board(spec)
    det = detector(board)

    img = cv2.imread(a.photo)                                  # EXIF orientation applied
    if img is None:
        raise SystemExit("cannot read %s" % a.photo)
    size = list(cam["image_size"])
    if [img.shape[1], img.shape[0]] == size:
        candidates = [("none", img)]
    elif [img.shape[0], img.shape[1]] == size:
        # portrait shot: the sensor is landscape, but which way the phone was turned is
        # unknown (EXIF orientation is often already baked in); try both, keep the best fit
        candidates = [("cw", cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)),
                      ("ccw", cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE))]
    else:
        raise SystemExit("photo is %dx%d but the camera was calibrated at %dx%d: use the same resolution"
                         % (img.shape[1], img.shape[0], *size))
    best = None
    for rot, im in candidates:
        obj, pts, ids = marker_points(det, board, cv2.cvtColor(im, cv2.COLOR_BGR2GRAY))
        if len(ids) < MIN_MARKERS:
            continue
        fit = board_pose(obj, pts, K, D)
        if best is None or fit[3] < best[1][3]:
            best = ((rot, im, ids), fit)
    if best is None:
        raise SystemExit("fewer than %d board markers visible: leave more of the board uncovered" % MIN_MARKERS)
    (rotation, img, ids), (rv, tv, mask, rms) = best
    h_img, w_img = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    used = int(mask.sum() // 4)
    R, _ = cv2.Rodrigues(rv)
    cam_center = (-R.T @ tv).flatten()                         # camera centre in board mm
    toward_cam = np.sign(cam_center[2])                        # board +z may point into the table
    distance = abs(cam_center[2])                              # camera to paper plane, along its normal
    tilt = float(np.degrees(np.arccos(abs(R[2, 2]))))          # optical axis vs board normal

    nx, ny = spec["squares_x"], spec["squares_y"]
    sq = spec["square_mm"]
    if a.roi:
        x0, y0, x1, y1 = (float(v) for v in a.roi.split(","))
    else:
        m = a.margin_mm
        x0, y0, x1, y1 = -m, -m, nx * sq + m, ny * sq + m
    s = a.px_per_mm
    W, H = int(round((x1 - x0) * s)), int(round((y1 - y0) * s))
    if W * H > 60e6:
        raise SystemExit("output would be %dx%d px: lower --px-per-mm or narrow --roi" % (W, H))
    u, v = np.meshgrid(np.arange(W, dtype=np.float64), np.arange(H, dtype=np.float64))
    bx, by = x0 + (u + 0.5) / s, y0 + (v + 0.5) / s

    heights = [float(h) for h in a.height_mm.split(",")]
    base = a.out_prefix
    os.makedirs(os.path.dirname(os.path.abspath(base)), exist_ok=True)
    warnings, outputs = [], {}
    if used < MIN_MARKERS:
        warnings.append("only %d markers agree with the pose" % used)
    if tilt > MAX_TILT_DEG:
        warnings.append("camera tilted %.0f deg from the board normal: side faces will hide edges; shoot from above" % tilt)
    if rms > 1.5:
        warnings.append("pose reprojection rms %.2f px (> 1.5): blurred photo or board not flat" % rms)

    for hmm in heights:
        z = toward_cam * hmm                                   # plane hmm mm towards the camera
        P = np.stack([bx.ravel(), by.ravel(), np.full(bx.size, z)], 1)
        proj = cv2.projectPoints(P, rv, tv, K, D)[0].reshape(H, W, 2).astype(np.float32)
        out = cv2.remap(img, proj[..., 0], proj[..., 1], cv2.INTER_CUBIC,
                        borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
        # how much of the view comes from the poorly modelled frame corners / outside the photo
        n = (proj.reshape(-1, 2) - K[:2, 2]) / [K[0, 0], K[1, 1]]
        inside = ((proj[..., 0] >= 0) & (proj[..., 0] < w_img) & (proj[..., 1] >= 0) & (proj[..., 1] < h_img)).ravel()
        edge = inside & (np.linalg.norm(n, axis=1) > EDGE_R)
        path = "%s_h%g.png" % (base, hmm)
        cv2.imwrite(path, out)
        outputs[path] = {"height_mm": hmm, "size_px": [W, H],
                         "outside_photo_pct": round(100 * (1 - inside.mean()), 1),
                         "from_frame_corners_pct": round(100 * edge.mean(), 1)}
        if edge.mean() > 0.02:
            outputs[path]["note"] = ("%.0f %% of this view comes from the frame corners (r > %.1f), where the lens "
                                     "model is weakest: keep the part near the centre of the photo" % (100 * edge.mean(), EDGE_R))

    check = None
    if a.check:
        P = np.stack([bx.ravel(), by.ravel(), np.zeros(bx.size)], 1)
        proj = cv2.projectPoints(P, rv, tv, K, D)[0].reshape(H, W, 2).astype(np.float32)
        top = cv2.remap(gray, proj[..., 0], proj[..., 1], cv2.INTER_CUBIC)
        o2, p2, ids2 = marker_points(det, board, top)
        if len(ids2):
            got = np.stack([x0 + (p2[:, 0] + 0.5) / s, y0 + (p2[:, 1] + 0.5) / s], 1)
            e = np.linalg.norm(got - o2[:, :2], axis=1).reshape(-1, 4).max(1)
            good = e < 1.0                                     # same whole-marker rejection as the pose
            ee = np.linalg.norm(got - o2[:, :2], axis=1).reshape(-1, 4)[good].ravel()
            check = {"markers_redetected": len(ids2), "markers_consistent": int(good.sum()),
                     "corner_error_mm": {"median": round(float(np.median(ee)), 3),
                                         "p95": round(float(np.percentile(ee, 95)), 3),
                                         "max": round(float(ee.max()), 3)} if len(ee) else None}
            if len(ee) and np.percentile(ee, 95) > 0.3:
                warnings.append("check: 95 %% of marker corners within %.2f mm (> 0.3)" % np.percentile(ee, 95))
        else:
            check = {"markers_redetected": 0}
            warnings.append("check: no markers found again in the rectified view")

    report = {
        "photo": os.path.abspath(a.photo), "camera": os.path.abspath(a.camera_json), "board": os.path.abspath(a.board_json),
        "px_per_mm": s, "roi_mm": [x0, y0, x1, y1],
        "pixel_to_board_mm": "x = %g + (u + 0.5) / %g ; y = %g + (v + 0.5) / %g" % (x0, s, y0, s),
        "pose": {"rvec": rv.flatten().tolist(), "tvec_mm": tv.flatten().tolist(),
                 "camera_center_mm": cam_center.tolist(), "distance_to_paper_mm": round(distance, 1),
                 "tilt_deg": round(tilt, 1), "reprojection_rms_px": round(rms, 3),
                 "markers_detected": len(ids), "markers_used": used,
                 "photo_rotation_to_sensor": rotation},
        "scale_error_pct_per_mm_of_height": round(100.0 / distance, 3),
        "photo_px_per_mm_on_paper": round(float(K[0, 0]) / distance, 2),
        "outputs": outputs, "check": check, "warnings": warnings,
    }
    with open(base + ".json", "w") as fh:
        json.dump(report, fh, indent=2)
    print(json.dumps({k: report[k] for k in ("pose", "scale_error_pct_per_mm_of_height",
                                              "photo_px_per_mm_on_paper", "outputs", "check", "warnings")}, indent=1))


if __name__ == "__main__":
    main()
