"""Spur gear tooth geometry (involute) for sketchgen sketches.

One tooth is drawn as a closed region pointing along +X (its axis at angle 0):
right flank (polyline on the involute), tip arc, left flank, and a closing arc
slightly inside the root circle so it overlaps the gear disc. The part builds
it as a NEW seed body and patterns it z times around the gear axis.
"""
import math


def inv(a):
    return math.tan(a) - a


def gear_geom(m, z, pressure_deg=20.0, backlash=0.0):
    a = math.radians(pressure_deg)
    rp = m * z / 2
    return dict(rp=rp, rb=rp * math.cos(a), ra=rp + m, rf=rp - 1.25 * m,
                # half tooth thickness angle on the pitch circle (thinned by backlash)
                psi=(math.pi * m / 2 - backlash) / (2 * rp), alpha=a)


def flank_angle(G, r):
    """Angle of the flank from the tooth axis at radius r (>= rb)."""
    ar = math.acos(min(1.0, G["rb"] / r))
    return G["psi"] + inv(G["alpha"]) - inv(ar)


def tooth(sk, prefix, m, z, pressure_deg=20.0, backlash=0.0, n=6, overlap=0.4):
    """Add one tooth region to `sk` (Sketch) centred on the origin, pointing +X.
    Returns (region loop ids, geometry dict)."""
    G = gear_geom(m, z, pressure_deg, backlash)
    r0 = max(G["rb"], G["rf"])                 # involute starts at the base circle
    rin = G["rf"] - overlap                    # closing arc inside the disc
    rs = [r0 + (G["ra"] - r0) * k / n for k in range(n + 1)]
    right = [(r * math.cos(-flank_angle(G, r)), r * math.sin(-flank_angle(G, r))) for r in rs]
    left = [(x, -y) for x, y in right]
    t0 = flank_angle(G, r0)                    # radial line below the base circle keeps this angle
    bot_r = (rin * math.cos(-t0), rin * math.sin(-t0))
    bot_l = (bot_r[0], -bot_r[1])
    ids = []
    # radial foot, right flank (up), tip arc, left flank (down), left foot, closing arc
    pts = [bot_r] + right
    for k in range(len(pts) - 1):
        i = "%s_r%d" % (prefix, k)
        sk.line(i, pts[k], pts[k + 1])
        ids.append(i)
    tip = "%s_tip" % prefix
    sk.arc(tip, (0, 0), G["ra"], right[-1], left[-1])      # ccw from right (-) to left (+)
    ids.append(tip)
    pts = left[::-1] + [bot_l]
    for k in range(len(pts) - 1):
        i = "%s_l%d" % (prefix, k)
        sk.line(i, pts[k], pts[k + 1])
        ids.append(i)
    base = "%s_in" % prefix
    sk.arc(base, (0, 0), rin, bot_r, bot_l)                 # ccw from -t0 to +t0: the short way, under the tooth
    ids.append(base)
    return ids, G
