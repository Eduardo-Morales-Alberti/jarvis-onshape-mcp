#!/usr/bin/env python3
"""Printable ChArUco calibration board at exact physical scale.

usage (OpenCV is only needed here, not by the rest of the pipeline):
  uv run --no-project --with opencv-contrib-python-headless --with pillow \\
      python make_board.py <out_dir> [--paper A4] [--square 30] [--marker 22]

Writes <out_dir>/charuco_<paper>.pdf (print at 100 %, no "fit to page"),
charuco_<paper>.png (preview) and charuco_<paper>.json (the board definition the
calibration/rectification scripts load). The page carries a 100 mm scale bar and
the nominal square size: measure a square with a caliper after printing and put
the real value in the JSON ("square_mm_measured") if the printer rescaled.
"""
import argparse
import json
import os

import cv2
import numpy as np
from PIL import Image

PAPERS = {"A4": (297.0, 210.0), "A3": (420.0, 297.0)}   # landscape, mm
PX_PER_MM = 20                                           # 508 dpi: every mm is whole pixels
DICT_NAME = "DICT_5X5_100"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir")
    ap.add_argument("--paper", default="A4", choices=sorted(PAPERS))
    ap.add_argument("--square", type=float, default=30.0, help="square side, mm")
    ap.add_argument("--marker", type=float, default=22.0, help="ArUco marker side, mm")
    ap.add_argument("--margin", type=float, default=12.0, help="min page margin, mm (printers clip ~5)")
    a = ap.parse_args()

    pw, ph = PAPERS[a.paper]
    nx = int((pw - 2 * a.margin) // a.square)
    ny = int((ph - 2 * a.margin - 12) // a.square)          # 12 mm strip for the legend
    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, DICT_NAME))
    board = cv2.aruco.CharucoBoard((nx, ny), a.square / 1000.0, a.marker / 1000.0, dictionary)

    bw, bh = int(round(nx * a.square * PX_PER_MM)), int(round(ny * a.square * PX_PER_MM))
    board_img = board.generateImage((bw, bh), marginSize=0, borderBits=1)

    W, H = int(pw * PX_PER_MM), int(ph * PX_PER_MM)
    page = np.full((H, W), 255, np.uint8)
    x0 = (W - bw) // 2
    y0 = int(a.margin * PX_PER_MM)
    page[y0:y0 + bh, x0:x0 + bw] = board_img

    # legend: 100 mm scale bar with 10 mm ticks + the board definition
    ly = y0 + bh + int(5 * PX_PER_MM)
    lx = x0
    cv2.line(page, (lx, ly), (lx + 100 * PX_PER_MM, ly), 0, 6)
    for k in range(11):
        t = 3 if k % 5 else 5
        x = lx + k * 10 * PX_PER_MM
        cv2.line(page, (x, ly - t * PX_PER_MM // 2), (x, ly + t * PX_PER_MM // 2), 0, 6)
    font = cv2.FONT_HERSHEY_SIMPLEX
    cv2.putText(page, "100 mm", (lx + 40 * PX_PER_MM, ly + 5 * PX_PER_MM), font, 2.2, 0, 5)
    text = (f"ChArUco {nx}x{ny}  square {a.square:g} mm  marker {a.marker:g} mm  {DICT_NAME}  "
            f"- print at 100 %, check a square with a caliper")
    cv2.putText(page, text, (lx + 110 * PX_PER_MM, ly + 1 * PX_PER_MM), font, 1.6, 0, 4)

    os.makedirs(a.out_dir, exist_ok=True)
    base = os.path.join(a.out_dir, "charuco_%s" % a.paper)
    img = Image.fromarray(page)
    img.save(base + ".pdf", resolution=PX_PER_MM * 25.4)        # page = W/dpi inches = exact mm
    img.resize((W // 4, H // 4)).save(base + ".png")
    spec = {"type": "charuco", "dictionary": DICT_NAME, "squares_x": nx, "squares_y": ny,
            "square_mm": a.square, "marker_mm": a.marker, "square_mm_measured": None,
            "paper": a.paper, "page_mm": [pw, ph], "px_per_mm": PX_PER_MM}
    with open(base + ".json", "w") as f:
        json.dump(spec, f, indent=2)

    # self-check: the rendered board must be fully detectable
    det = cv2.aruco.CharucoDetector(board)
    corners, ids, _, _ = det.detectBoard(page)
    expected = (nx - 1) * (ny - 1)
    found = 0 if ids is None else len(ids)
    print(json.dumps({"pdf": base + ".pdf", "board": [nx, ny], "board_mm": [nx * a.square, ny * a.square],
                      "charuco_corners_detected": found, "expected": expected}))
    if found != expected:
        raise SystemExit("self-check failed: not every ChArUco corner was detected")


if __name__ == "__main__":
    main()
