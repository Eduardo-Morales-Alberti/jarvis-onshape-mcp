"""Technical drawing sheets from CadQuery shapes: orthographic views with hidden
lines (OCC HLR), hatched sections, dimensions and notes, on one common scale.
European (first-angle) layout is up to the caller; each view is labelled.

Coordinates: every view maps model points to its own (u, v) in mm through a
right-handed frame (dir = towards the viewer, xdir = drawing right); the sheet
places the view's (0, 0) at a pixel and scales by px_per_mm.
"""
import html
import math
import os
import shutil
import subprocess
import tempfile

import cadquery as cq
from OCP.BRepLib import BRepLib
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
from OCP.HLRAlgo import HLRAlgo_Projector
from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape

VIEWS = {  # name: (dir towards the viewer, drawing-right direction)
    "front": ((0, -1, 0), (1, 0, 0)),     # alzado: seen from the front, up = Z
    "top": ((0, 0, 1), (1, 0, 0)),        # planta: seen from above, up = +Y (back)
    "left": ((-1, 0, 0), (0, -1, 0)),     # perfil izquierdo: seen from the left, up = Z
    "right": ((1, 0, 0), (0, 1, 0)),
    "back": ((0, 1, 0), (-1, 0, 0)),
    "bottom": ((0, 0, -1), (1, 0, 0)),
    "iso": ((1, -1, 0.8), (1, 1, 0)),
}


def _polyline(edge, tol=0.01):
    c = edge._geomAdaptor()
    pts = GCPnts_QuasiUniformDeflection(c, tol, c.FirstParameter(), c.LastParameter())
    if not pts.IsDone():
        return []
    return [(pts.Value(i + 1).X(), pts.Value(i + 1).Y()) for i in range(pts.NbPoints())]


def hlr(shape, dir_, xdir):
    """Visible and hidden 2D polylines of `shape` seen along dir_ (view frame, mm)."""
    algo = HLRBRep_Algo()
    algo.Add(shape.wrapped)
    algo.Projector(HLRAlgo_Projector(gp_Ax2(gp_Pnt(), gp_Dir(*dir_), gp_Dir(*xdir))))
    algo.Update()
    algo.Hide()
    h = HLRBRep_HLRToShape(algo)
    out = {"visible": [], "hidden": []}
    for key, comps in (("visible", (h.VCompound(), h.Rg1LineVCompound(), h.OutLineVCompound())),
                       ("hidden", (h.HCompound(), h.OutLineHCompound()))):
        for comp in comps:
            if comp.IsNull():
                continue
            BRepLib.BuildCurves3d_s(comp, 1e-4)
            for e in cq.Shape(comp).Edges():
                pl = _polyline(e)
                if len(pl) > 1:
                    out[key].append(pl)
    return out


class View:
    def __init__(self, sheet, name, dir_, xdir, at, scale=None):
        self.sheet, self.name, self.at = sheet, name, at
        self.s = scale or sheet.s
        self.clip = None                     # (x, y, w, h) sheet px, for detail views
        d = cq.Vector(*dir_).normalized()
        x = cq.Vector(*xdir)
        x = (x - d * x.dot(d)).normalized()
        self.d, self.x, self.y = d, x, d.cross(x)
        self.parts = []

    def uv(self, p):
        p = cq.Vector(*p)
        return (p.dot(self.x), p.dot(self.y))

    def px(self, uv):
        s = self.s
        return (self.at[0] + uv[0] * s, self.at[1] - uv[1] * s)

    def P(self, p3):
        return self.px(self.uv(p3))

    def _path(self, pl):
        return "M " + " L ".join("%.2f %.2f" % self.px(q) for q in pl)

    def shape(self, shp, hidden=True, width=1.4, color="#000"):
        g = hlr(shp, tuple(self.d), tuple(self.x))
        if hidden:
            for pl in g["hidden"]:
                self.parts.append('<path d="%s" stroke="#888" stroke-width="0.8" stroke-dasharray="4 3" fill="none"/>'
                                  % self._path(pl))
        for pl in g["visible"]:
            self.parts.append('<path d="%s" stroke="%s" stroke-width="%.2f" fill="none" stroke-linejoin="round"/>'
                              % (self._path(pl), color, width))
        return self

    def section(self, shp, origin, normal, keep_towards_viewer=False):
        """Cut `shp` with the plane (origin, normal); draw the half behind the plane
        (the normal must point to the viewer) with its cut faces hatched."""
        n = cq.Vector(*normal).normalized()
        o = cq.Vector(*origin)
        big = 5000.0
        # half-space box on the viewer side of the plane, removed
        pl = cq.Plane(origin=o, xDir=self._perp(n), normal=n)
        box = cq.Solid.makeBox(2 * big, 2 * big, big, pnt=cq.Vector(-big, -big, 0)).transformShape(pl.rG)
        half = shp.cut(box)
        face = cq.Face.makePlane(2 * big, 2 * big, basePnt=o, dir=n)
        cut = shp.intersect(face)
        self.shape(half, hidden=False)
        for f in cut.Faces():
            loops = [f.outerWire()] + list(f.innerWires())
            d = " ".join(self._path([self.uv(v.toTuple()) for v in self._wire_pts(w)]) + " Z" for w in loops)
            self.parts.append('<path d="%s" fill="url(#hatch)" fill-rule="evenodd" stroke="#000" stroke-width="1.4"/>' % d)
        return self

    @staticmethod
    def _perp(n):
        a = cq.Vector(0, 0, 1) if abs(n.z) < 0.9 else cq.Vector(1, 0, 0)
        return a.cross(n).normalized()

    @staticmethod
    def _wire_pts(w):
        pts = []
        for e in w.Edges():
            n = max(2, int(e.Length() / 0.2))
            seg = [e.positionAt(k / n) for k in range(n + 1)]
            if pts and (pts[-1] - seg[0]).Length > 1e-6 and (pts[-1] - seg[-1]).Length < 1e-6:
                seg = seg[::-1]
            elif pts and (pts[-1] - seg[0]).Length > 1e-6:
                if (pts[0] - seg[0]).Length < 1e-6 or (pts[0] - seg[-1]).Length < 1e-6:
                    pts = pts[::-1]
                    if (pts[-1] - seg[-1]).Length < 1e-6:
                        seg = seg[::-1]
            pts += seg
        return pts

    # ------------------------------------------------------------- annotation
    def _txt(self, x, y, t, size=13, anchor="middle", rot=0, color="#0b3d91"):
        tr = ' transform="rotate(%.1f %.1f %.1f)"' % (rot, x, y) if rot else ""
        self.parts.append('<text x="%.1f" y="%.1f" font-size="%d" font-family="DejaVu Sans, sans-serif" '
                          'text-anchor="%s" fill="%s"%s>%s</text>' % (x, y, size, anchor, color, tr, html.escape(t)))

    def dim(self, p1, p2, kind="h", off=8.0, text=None, fmt="%g"):
        """Linear dimension between model points p1, p2: kind h (along u), v (along
        v) or a (aligned); off = distance of the dimension line in mm (sign = side)."""
        a, b = self.uv(p1), self.uv(p2)
        if kind == "h":
            val = abs(b[0] - a[0])
            y = (max(a[1], b[1]) if off > 0 else min(a[1], b[1])) + off
            A, B = (a[0], y), (b[0], y)
            ext = [(a, A), (b, B)]
        elif kind == "v":
            val = abs(b[1] - a[1])
            x = (max(a[0], b[0]) if off > 0 else min(a[0], b[0])) + off
            A, B = (x, a[1]), (x, b[1])
            ext = [(a, A), (b, B)]
        else:
            val = math.hypot(b[0] - a[0], b[1] - a[1])
            t = ((b[0] - a[0]) / val, (b[1] - a[1]) / val)
            nn = (-t[1], t[0])
            A = (a[0] + nn[0] * off, a[1] + nn[1] * off)
            B = (b[0] + nn[0] * off, b[1] + nn[1] * off)
            ext = [(a, A), (b, B)]
        text = text or (fmt % round(val, 3))
        for q, Q in ext:
            (x1, y1), (x2, y2) = self.px(q), self.px(Q)
            L = math.hypot(x2 - x1, y2 - y1) or 1
            ex, ey = (x2 - x1) / L, (y2 - y1) / L
            self.parts.append('<path d="M %.1f %.1f L %.1f %.1f" stroke="#0b3d91" stroke-width="0.7"/>'
                              % (x1 + ex * 2, y1 + ey * 2, x2 + ex * 4, y2 + ey * 4))
        (x1, y1), (x2, y2) = self.px(A), self.px(B)
        self.parts.append('<path d="M %.1f %.1f L %.1f %.1f" stroke="#0b3d91" stroke-width="0.8" '
                          'marker-start="url(#arr)" marker-end="url(#arr)"/>' % (x1, y1, x2, y2))
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        ang = math.degrees(math.atan2(y2 - y1, x2 - x1))
        if ang > 90 or ang <= -90:
            ang += 180
        L = math.hypot(x2 - x1, y2 - y1)
        if L < 7 * len(text) + 10:                     # short: text outside, after B
            ox, oy = (x2 - x1) / (L or 1), (y2 - y1) / (L or 1)
            mx, my = x2 + ox * (4 + 3.6 * len(text)), y2 + oy * (4 + 3.6 * len(text))
        nx_, ny_ = math.sin(math.radians(ang)), -math.cos(math.radians(ang))
        self._txt(mx + nx_ * 4, my + ny_ * 4, text, rot=ang)
        return val

    def dia(self, center, r, ang_deg=45, text=None, prefix="Ø", out=10.0):
        """Leader to a circle/arc of radius r around `center` (model point in the
        view plane), text outside."""
        c = self.uv(center)
        a = math.radians(ang_deg)
        p = (c[0] + r * math.cos(a), c[1] + r * math.sin(a))
        q = (c[0] + (r + out) * math.cos(a), c[1] + (r + out) * math.sin(a))
        (x1, y1), (x2, y2) = self.px(p), self.px(q)
        right = math.cos(a) >= 0
        x3 = x2 + (30 if right else -30)
        self.parts.append('<path d="M %.1f %.1f L %.1f %.1f L %.1f %.1f" stroke="#0b3d91" stroke-width="0.8" '
                          'fill="none" marker-start="url(#arr)"/>' % (x1, y1, x2, y2, x3, y2))
        self._txt(x3 + (2 if right else -2), y2 - 3, text or "%s%g" % (prefix, round(2 * r if prefix == "Ø" else r, 3)),
                  anchor="start" if right else "end")

    def poly(self, uvs, closed=True, hatch=False, width=1.4, color="#000", dash=None):
        d = "M " + " L ".join("%.2f %.2f" % self.px(q) for q in uvs) + (" Z" if closed else "")
        fill = "url(#hatch)" if hatch else "none"
        da = ' stroke-dasharray="%s"' % dash if dash else ""
        self.parts.append('<path d="%s" fill="%s" stroke="%s" stroke-width="%.2f"%s/>' % (d, fill, color, width, da))

    def line3(self, p1, p2, width=0.7, color="#000", dash=None):
        self.poly([self.uv(p1), self.uv(p2)], closed=False, width=width, color=color, dash=dash)

    def note(self, uv, text, size=12, anchor="start", color="#333"):
        x, y = self.px(uv)
        self._txt(x, y, text, size=size, anchor=anchor, color=color)

    def axis(self, p1, p2):
        (x1, y1), (x2, y2) = self.P(p1), self.P(p2)
        self.parts.append('<path d="M %.1f %.1f L %.1f %.1f" stroke="#c00" stroke-width="0.6" '
                          'stroke-dasharray="12 3 2 3"/>' % (x1, y1, x2, y2))

    def label(self, text, uv):
        x, y = self.px(uv)
        self._txt(x, y, text, size=14, color="#000")


class Sheet:
    def __init__(self, title, px_per_mm, size=(1654, 1169), subtitle=""):
        self.title, self.s, self.size, self.subtitle = title, px_per_mm, size, subtitle
        self.views, self.extra = [], []

    def view(self, name, kind, at, label=None, scale=None, label_at=None):
        """label_at: sheet px of the view title (default: 40 px under the origin)."""
        d, x = VIEWS[kind]
        v = View(self, name, d, x, at, scale)
        v.label_at = label_at
        self.views.append((v, label or name))
        return v

    def text(self, x, y, lines, size=13, title=None):
        out = []
        if title:
            out.append('<text x="%d" y="%d" font-size="%d" font-weight="bold" font-family="DejaVu Sans, sans-serif">%s</text>'
                       % (x, y, size + 1, html.escape(title)))
            y += size + 8
        for ln in lines:
            out.append('<text x="%d" y="%d" font-size="%d" font-family="DejaVu Sans Mono, monospace" '
                       'xml:space="preserve">%s</text>' % (x, y, size, html.escape(ln)))
            y += size + 5
        self.extra += out

    def svg(self):
        W, H = self.size
        parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">' % (W, H, W, H),
                 '<defs><marker id="arr" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="8" markerHeight="8" '
                 'orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="#0b3d91"/></marker>'
                 '<pattern id="hatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
                 '<rect width="7" height="7" fill="#e8eef8"/><line x1="0" y1="0" x2="0" y2="7" stroke="#556" stroke-width="1"/>'
                 '</pattern></defs>',
                 '<rect width="100%" height="100%" fill="white"/>',
                 '<rect x="10" y="10" width="%d" height="%d" fill="none" stroke="#000" stroke-width="2"/>' % (W - 20, H - 20),
                 '<text x="30" y="48" font-size="26" font-weight="bold" font-family="DejaVu Sans, sans-serif">%s</text>'
                 % html.escape(self.title),
                 '<text x="30" y="74" font-size="14" fill="#444" font-family="DejaVu Sans, sans-serif">%s</text>'
                 % html.escape(self.subtitle)]
        for k, (v, label) in enumerate(self.views):
            if v.clip:
                x, y, w, h = v.clip
                parts.append('<clipPath id="clip%d"><rect x="%.1f" y="%.1f" width="%.1f" height="%.1f"/></clipPath>'
                             % (k, x, y, w, h))
                parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="none" stroke="#999" '
                             'stroke-dasharray="6 4"/>' % (x, y, w, h))
                parts.append('<g clip-path="url(#clip%d)">' % k)
            parts += v.parts
            if v.clip:
                parts.append("</g>")
        for v, label in self.views:
            x, y = v.label_at or (v.at[0], v.at[1] + 40)
            parts.append('<text x="%.1f" y="%.1f" font-size="15" font-weight="bold" font-family="DejaVu Sans, sans-serif" '
                         'fill="#222" text-anchor="middle">%s</text>' % (x, y, html.escape(label)))
        parts += self.extra
        parts.append("</svg>")
        return "\n".join(parts)

    def save(self, path_svg, png=True):
        with open(path_svg, "w") as f:
            f.write(self.svg())
        if png:
            return rasterize(path_svg, self.size)
        return path_svg


def rasterize(svg_path, size):
    exe = next((shutil.which(c) for c in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
                if shutil.which(c)), None)
    if not exe:
        return None
    png = svg_path[:-4] + ".png"
    w, h = size
    shot = png + ".raw.png"
    prof = tempfile.mkdtemp(prefix="sheet-chrome-")
    q = dict(check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)
    subprocess.run([exe, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--user-data-dir=" + prof,
                    "--no-first-run", "--screenshot=" + shot, "--window-size=%d,%d" % (w, h + 200),
                    "file://" + os.path.abspath(svg_path)], **q)
    subprocess.run(["ffmpeg", "-y", "-i", shot, "-vf", "crop=%d:%d:0:0" % (w, h), png], **q)
    os.remove(shot)
    return png
