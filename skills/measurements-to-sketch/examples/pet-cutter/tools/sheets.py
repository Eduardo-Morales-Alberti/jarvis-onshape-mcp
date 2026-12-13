#!/usr/bin/env python3
"""Validation drawings of the PET cutter parts (one sheet per part).

usage: uv run --no-project --with cadquery python tools/sheets.py [part ...]
Reads out/parts/<part>.step (run tools/assemble.py first), writes
out/drawings/<part>.svg|png. Dimensions are placed from params.py, so a sheet
shows the numbers the model was built from; the views are the real solid.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

import cadquery as cq                  # noqa: E402
import params as PM                    # noqa: E402
from drawing import Sheet             # noqa: E402
from gears import gear_geom           # noqa: E402

M = PM.M
OUT = os.path.join(ROOT, "out", "drawings")


def load(part):
    """Drawing shape: cosmetic threads when the part has any (drafting convention)."""
    base = os.path.join(ROOT, "out", "parts", part)
    path = base + "_draw.step" if os.path.exists(base + "_draw.step") else base + ".step"
    return cq.importers.importStep(path).val()


def thread_profile(P, depth, flank_deg, r1, turns=3, z0=0.0, grow=0.0):
    """Axial section of a trapezoidal thread (one flank side), as (r, z) points."""
    h = math.tan(math.radians(flank_deg / 2))
    r0 = r1 - depth
    w_mid = P / 2
    w0, w1 = w_mid + depth * h, w_mid - depth * h
    pts = [(r0, z0)]
    for k in range(turns):
        zc = z0 + P / 2 + k * P
        pts += [(r0, zc - w0 / 2), (r1, zc - w1 / 2), (r1, zc + w1 / 2), (r0, zc + w0 / 2)]
    pts.append((r0, z0 + turns * P))
    return pts


def rod_sheet():
    s = load("rod-pinion")
    Z = PM.ROD_Z
    G = gear_geom(M["module"], M["z_pinion"], M["pressure_deg"], M["backlash"])
    sh = Sheet("Varilla roscada + piñón (x2, blanco)", 7.0,
               subtitle="PLA · cotas en mm · sistema europeo · origen: eje de la varilla, z = 0 = suelo del canal")
    zb, zt = Z["pinion"][0], Z["journal_top"][1]
    # alzado
    v = sh.view("front", "front", (260, 600), "ALZADO", label_at=(260, 860))
    v.shape(s)
    v.axis((0, 0, zb - 6), (0, 0, zt + 6))
    v.dim((0, 0, zb), (0, 0, zt), "v", off=-24, text="%g" % (zt - zb))
    v.dim((0, 0, zb), (0, 0, Z["pinion"][1]), "v", off=18, text="%g" % M["gear_face"])
    v.dim((0, 0, Z["neck"][0]), (0, 0, Z["neck"][1]), "v", off=18)
    v.dim((0, 0, Z["thread"][0]), (0, 0, Z["thread"][1]), "v", off=18, text="%g rosca" % (Z["thread"][1] - Z["thread"][0]))
    v.dim((0, 0, Z["journal_top"][0]), (0, 0, zt), "v", off=18)
    v.dim((-G["ra"], 0, zb), (G["ra"], 0, zb), "h", off=-8, text="Ø%g" % (2 * G["ra"]))
    v.dim((-M["rod_d"] / 2, 0, 8), (M["rod_d"] / 2, 0, 8), "h", off=0.01, text="Tr%gx%g" % (M["rod_d"], M["rod_pitch"]))
    v.dim((-M["journal_d"] / 2, 0, zt), (M["journal_d"] / 2, 0, zt), "h", off=5, text="Ø%g" % M["journal_d"])
    v.note((33, 0.8), "z = 0 (suelo del canal)", size=11)
    v.axis((-30, 0, 0), (30, 0, 0))
    # section A-A
    a = sh.view("secA", "front", (620, 600), "SECCIÓN A-A (plano XZ por el eje)", label_at=(640, 880))
    a.section(s, (0, 0, 0), (0, -1, 0))
    a.axis((0, 0, zb - 6), (0, 0, zt + 6))
    ph = M["journal_d"] + 2 * M["clr_slide"]
    a.dim((-ph / 2, 0, zb), (ph / 2, 0, zb), "h", off=-8, text="Ø%g" % ph)
    a.dim((ph / 2, 0, zb), (ph / 2, 0, zb + 4), "v", off=14, text="4")
    a.dim((-G["rf"], 0, Z["pinion"][1]), (G["rf"], 0, Z["pinion"][1]), "h", off=6, text="Ø%g raíz" % (2 * G["rf"]))
    a.note((-16, zb - 12), "agujero: gira sobre el pivote Ø6 de la tapa inferior", size=11)
    # planta
    t = sh.view("top", "top", (260, 1010), "PLANTA", label_at=(260, 1130))
    t.shape(s, hidden=False)
    t.dia((0, 0, 0), G["ra"], 30, text="Ø%g punta" % (2 * G["ra"]))
    t.dia((0, 0, 0), G["rf"], 150, text="Ø%g raíz" % (2 * G["rf"]))
    # conventional thread: thin line at the minor diameter over the threaded length
    r0 = M["rod_d"] / 2 - M["thread_depth"]
    for vv in (v, a):
        for sx in (-1, 1):
            vv.line3((sx * r0, 0, Z["thread"][0]), (sx * r0, 0, Z["thread"][1]), width=0.6)
    # detail B: axial profile of the thread, drawn from its definition
    dt = sh.view("det", "front", (1000, 520), "DETALLE B: perfil de rosca (x10)", scale=70.0, label_at=(1080, 560))
    r1 = M["rod_d"] / 2
    prof = thread_profile(M["rod_pitch"], M["thread_depth"], M["thread_flank_deg"], r1, turns=3)
    core = [(r1 - 2.2, 0)] + prof + [(r1 - 2.2, 3 * M["rod_pitch"])]
    dt.at = (1000 - (r1 - 2.2) * 70, 520)
    dt.poly(core, closed=True, hatch=True)
    dt.note((r1 - 2.15, 6.35), "← hacia el eje", size=11)
    dt.dim((r0, 0, 2.5), (r1, 0, 2.5), "h", off=0.01, text="%g" % M["thread_depth"])
    zc = M["rod_pitch"] / 2
    dt.dim((r1, 0, zc), (r1, 0, zc + M["rod_pitch"]), "v", off=0.8, text="P %g" % M["rod_pitch"])
    dt.note((r1 + 0.25, 5.2), "ángulo %g°" % M["thread_flank_deg"], size=13)
    dt.note((r0 - 1.9, -1.3), "Ø interior %g · Ø exterior %g" % (2 * r0, 2 * r1), size=12)
    dt.note((r0 - 1.9, -1.6), "tuerca del carro: +%g por lado" % M["clr_slide"], size=12)
    # iso
    i = sh.view("iso", "iso", (1390, 820), "ISOMÉTRICA", label_at=(1390, 1080))
    i.shape(s, hidden=False, width=1.0)
    sh.text(980, 690, [
        "Piñón: m %g, z %d, α %g°, ancho %g" % (M["module"], M["z_pinion"], M["pressure_deg"], M["gear_face"]),
        "  Ø primitivo %g, Ø punta %g, Ø raíz %g" % (2 * G["rp"], 2 * G["ra"], 2 * G["rf"]),
        "  juego: diente adelgazado %g en el primitivo" % M["backlash"],
        "Rosca Tr%gx%g a derechas, profundidad %g" % (M["rod_d"], M["rod_pitch"], M["thread_depth"]),
        "  de z %g a %g (recorrido del carro 0..%g)" % (Z["thread"][0], Z["thread"][1], M["travel"]),
        "Cuello Ø%g: pasa por el techo (Ø%g)" % (M["rod_d"], M["rod_d"] + 2 * M["clr_slide"]),
        "Muñón superior Ø%g en la tapa de la columna" % M["journal_d"],
        "Impresión: de pie sobre la cara del piñón",
        "Montaje: izquierda = misma pieza girada 180°",
    ], title="Datos")
    os.makedirs(OUT, exist_ok=True)
    return sh.save(os.path.join(OUT, "rod-pinion.svg"))


def wheel_sheet():
    s = load("wheel")
    G = gear_geom(M["module"], M["z_wheel"], M["pressure_deg"], M["backlash"])
    zb, zt = PM.Z_GEAR_BOT, PM.Z_GEAR_TOP
    bore = M["journal_d"] + 2 * M["clr_slide"]
    sh = Sheet("Rueda de ajuste (x1, naranja)", 6.5,
               subtitle="PLA · cotas en mm · sistema europeo · origen: eje de la rueda, z = 0 = suelo del canal")
    t = sh.view("top", "top", (430, 400), "PLANTA", label_at=(430, 690))
    t.shape(s, hidden=False)
    t.poly([(G["rp"] * math.cos(k * math.pi / 90), G["rp"] * math.sin(k * math.pi / 90)) for k in range(181)],
           closed=True, width=0.6, color="#c00", dash="12 3 2 3")
    t.axis((-45, 0, 0), (45, 0, 0)); t.axis((0, -45, 0), (0, 45, 0))
    t.dia((0, 0, 0), G["ra"], 35, text="Ø%g punta" % (2 * G["ra"]))
    t.dia((0, 0, 0), G["rp"], 145, text="Ø%g primitivo" % (2 * G["rp"]))
    t.dia((0, 0, 0), G["rf"], 215, text="Ø%g raíz" % (2 * G["rf"]))
    t.dia((0, 0, 0), bore / 2, 300, text="Ø%g (pivote Ø%g)" % (bore, M["journal_d"]), out=36)
    t.dia((0, 0, 0), 31.0, 330, text="Ø62 rebaje", out=14)
    t.dia((0, 0, 0), 8.0, 250, text="Ø16", out=40)
    t.note((-48, 1), "A", size=15); t.note((46, 1), "A", size=15)
    a = sh.view("secA", "front", (430, 800), "SECCIÓN A-A", label_at=(430, 1000))
    a.section(s, (0, 0, 0), (0, -1, 0))
    a.axis((0, 0, zb - 5), (0, 0, zt + 5))
    a.dim((-G["ra"], 0, zt), (G["ra"], 0, zt), "h", off=6, text="Ø%g" % (2 * G["ra"]))
    a.dim((G["ra"], 0, zb), (G["ra"], 0, zt), "v", off=6, text="%g" % M["gear_face"])
    a.dim((-25, 0, zt - 4), (-25, 0, zt), "v", off=0.01, text="4")
    a.dim((-bore / 2, 0, zb), (bore / 2, 0, zb), "h", off=-6, text="Ø%g" % bore)
    a.note((-60, zb - 9), "z %g a %g (mismo plano que los piñones)" % (zb, zt), size=11)
    i = sh.view("iso", "iso", (1150, 420), "ISOMÉTRICA", label_at=(1150, 700))
    i.shape(s, hidden=False, width=0.9)
    sh.text(930, 800, [
        "Engranaje recto: m %g, z %d, α %g°, ancho %g" % (M["module"], M["z_wheel"], M["pressure_deg"], M["gear_face"]),
        "  Ø primitivo %g · Ø punta %g · Ø raíz %g" % (2 * G["rp"], 2 * G["ra"], 2 * G["rf"]),
        "  juego: diente adelgazado %g en el primitivo" % M["backlash"],
        "Engrana con los dos piñones: distancia entre ejes %g" % PM.A,
        "  una vuelta de rueda = %.2f mm de cuchilla (3 vueltas = 20 mm)" % PM.MM_PER_WHEEL_TURN,
        "Sobresale %g mm por la ventana frontal para girarla con el dedo" % M["wheel_protrusion"],
        "Rebaje anular Ø16-Ø62, 4 de profundidad (alma de 4)",
        "Impresión: plana sobre la cara inferior",
    ], title="Datos")
    os.makedirs(OUT, exist_ok=True)
    return sh.save(os.path.join(OUT, "wheel.svg"))


def carriage_sheet():
    s = load("carriage")
    c = M["clr_slide"]
    HX, HY = M["carriage_x"] / 2, M["carriage_y"] / 2
    arm_x = PM.ARM_X0 - PM.A
    tan = math.tan(math.radians(M["dovetail_deg"]))
    ycav = HY + c
    ttop = ycav + M["dovetail_depth"] - c
    hw0 = M["dovetail_mouth"] / 2 - c / math.cos(math.radians(M["dovetail_deg"]))
    hw1 = hw0 + (ttop - ycav) * tan
    seat = M["blade_t"] - M["blade_seat_preload"]
    bore = M["rod_d"] - 2 * M["thread_depth"] + 2 * c
    xm = (arm_x - HX) / 2
    yp = M["blade_w"] / 2 + 0.1 + M["pin_d"] / 2 + 0.5
    sh = Sheet("Carro (x2, azul)", 11.0,
               subtitle="PLA · cotas en mm · sistema europeo · origen: eje de la varilla, z = 0 = cara inferior de la cuchilla")
    f = sh.view("front", "front", (400, 330), "ALZADO", label_at=(320, 530))
    f.shape(s)
    f.axis((0, 0, -15), (0, 0, 9))
    f.dim((arm_x, 0, 6), (HX, 0, 6), "h", off=6, text="%g" % round(HX - arm_x, 3))
    f.dim((-HX, 0, 6), (HX, 0, 6), "h", off=3, text="%g" % M["carriage_x"])
    f.dim((HX, 0, -M["car_below"]), (HX, 0, M["car_above"]), "v", off=5, text="%g" % (M["car_below"] + M["car_above"]))
    f.dim((HX, 0, 0), (HX, 0, M["car_above"]), "v", off=12, text="%g" % M["car_above"])
    f.dim((arm_x, 0, -M["arm_t"]), (arm_x, 0, seat), "v", off=-4, text="%g" % (M["arm_t"] + seat))
    f.note((arm_x - 1, -8.5), "z = 0: cara inferior", size=11)
    f.note((arm_x - 1, -9.8), "de la cuchilla", size=11)
    t = sh.view("top", "top", (400, 760), "PLANTA", label_at=(320, 940))
    t.shape(s)
    t.axis((-24, 0, 0), (12, 0, 0)); t.axis((0, -13, 0), (0, 13, 0))
    t.dim((HX, -HY, 0), (HX, HY, 0), "v", off=5, text="%g" % M["carriage_y"])
    t.dim((-hw1, ttop, 0), (hw1, ttop, 0), "h", off=2.5, text="%.2f" % (2 * hw1))
    t.dim((-hw0, -HY, 0), (hw0, -HY, 0), "h", off=-4.5, text="%.2f" % (2 * hw0))
    t.dim((HX, HY, 0), (HX, ttop, 0), "v", off=9, text="%g" % round(ttop - HY, 3))
    t.dim((arm_x, -M["blade_w"] / 2 - 0.1, 0), (arm_x, M["blade_w"] / 2 + 0.1, 0), "v", off=-4, text="%g asiento" % (M["blade_w"] + 0.2))
    t.dia((0, 0, 0), bore / 2, 40, text="Ø%g (Tr%gx%g interior)" % (bore, M["rod_d"], M["rod_pitch"]), out=14)
    t.dia((xm, yp, 0), (M["pin_d"] + 2 * M["clr_press"]) / 2, 120, text="2x Ø%g prof. 4" % (M["pin_d"] + 2 * M["clr_press"]), out=3)
    t.dim((xm, -yp, 0), (xm, yp, 0), "v", off=-6.5, text="%g" % (2 * yp))
    l = sh.view("left", "left", (860, 330), "PERFIL IZQUIERDO", label_at=(860, 560))
    l.shape(s)
    l.dim((0, ttop, -M["car_below"]), (0, -ttop, -M["car_below"]), "h", off=-5, text="%g" % (2 * ttop))
    l.dim((0, ttop, -M["arm_t"]), (0, ttop, M["car_above"]), "v", off=-4)
    a = sh.view("secA", "front", (1300, 330), "SECCIÓN A-A (plano XZ por el eje)", label_at=(1230, 560))
    a.section(s, (0, 0, 0), (0, -1, 0))
    for sx in (-1, 1):
        a.line3((sx * (M["rod_d"] / 2 + c), 0, -M["car_below"]), (sx * (M["rod_d"] / 2 + c), 0, M["car_above"]),
                width=0.6, dash="3 2")
    a.dim((-bore / 2, 0, -M["car_below"]), (bore / 2, 0, -M["car_below"]), "h", off=-4, text="Ø%g" % bore)
    a.dim((arm_x, 0, 0), (arm_x, 0, seat), "v", off=-3, text="%g" % seat)
    a.note((-22, 9.5), "asiento de cuchilla: %g de fondo (cuchilla %g, apriete %g)" % (seat, M["blade_t"], M["blade_seat_preload"]), size=11)
    d = sh.view("det", "top", (1180, 800), "DETALLE C: cola de milano (x3)", scale=33.0, label_at=(1180, 1000))
    d.clip = (1010, 610, 340, 330)
    d.at = (1180, 800 + 9.0 * 33)
    d.shape(s, hidden=False)
    d.poly([(-hw0 - 0.346, ycav), (-M["dovetail_mouth"] / 2 - M["dovetail_depth"] * tan, ycav + M["dovetail_depth"]),
            (M["dovetail_mouth"] / 2 + M["dovetail_depth"] * tan, ycav + M["dovetail_depth"]), (hw0 + 0.346, ycav)],
           closed=False, width=1.0, color="#c00", dash="5 3")
    sh.text(1020, 640, ["ranura de la columna (roja): boca %g, fondo %g, flancos %g°"
                        % (M["dovetail_mouth"], M["dovetail_depth"], M["dovetail_deg"]),
                        "lengüeta del carro (negra): %g menos por flanco" % c], size=11)
    i = sh.view("iso", "iso", (820, 790), "ISOMÉTRICA", label_at=(820, 950))
    i.shape(s, hidden=False, width=1.0)
    sh.text(40, 1010, [
        "Tuerca: rosca interior Tr%gx%g a derechas, holgura %g por lado (Ø interior %g, Ø exterior %g)"
        % (M["rod_d"], M["rod_pitch"], c, bore, M["rod_d"] + 2 * c),
        "Cuerpo %g x %g x %g dentro de la cavidad de la columna (%g x %g): %g por lado"
        % (M["carriage_x"], M["carriage_y"], M["car_below"] + M["car_above"], M["carriage_x"] + 2 * c, M["carriage_y"] + 2 * c, c),
        "Brazo hasta x = %g del eje (canal libre de %g entre brazos); sujeta %g de cuchilla" % (arm_x, PM.CHANNEL_W, 12),
        "Placa de sujeción (pieza aparte): 2 pivotes Ø%g a presión en los agujeros Ø%g" % (M["pin_d"], M["pin_d"] + 2 * M["clr_press"]),
        "Recorrido: z de la cuchilla 0..%g · Impresión: de pie, cara inferior en la cama" % M["travel"],
        "Montaje: el carro izquierdo es la misma pieza girada 180° (misma rosca, se mueven juntos)",
    ], size=12, title="Datos")
    os.makedirs(OUT, exist_ok=True)
    return sh.save(os.path.join(OUT, "carriage.svg"))


def base_sheet():
    s = load("base")
    sh = Sheet("Base (x1, gris oscuro)", 4.2,
               subtitle="PLA · cotas en mm · sistema europeo · origen: eje de la rueda, z = 0 = cara superior = suelo del canal")
    t = sh.view("top", "top", (470, 335), "PLANTA", label_at=(470, 565))
    t.shape(s)
    t.axis((-90, 0, 0), (90, 0, 0)); t.axis((0, -40, 0), (0, 47, 0))
    t.dim((-PM.FLANGE_X1, PM.BASE_Y1, 0), (PM.FLANGE_X1, PM.BASE_Y1, 0), "h", off=12, text="%g" % (2 * PM.FLANGE_X1))
    t.dim((-PM.BASE_X, PM.BASE_Y1, 0), (PM.BASE_X, PM.BASE_Y1, 0), "h", off=5, text="%g" % (2 * PM.BASE_X))
    t.dim((-PM.RIB["x0"], PM.BASE_Y0, 0), (PM.RIB["x0"], PM.BASE_Y0, 0), "h", off=-6, text="canal %g" % PM.CHANNEL_W)
    t.dim((-PM.A, PM.BASE_Y0, 0), (PM.A, PM.BASE_Y0, 0), "h", off=-13, text="%g ejes" % (2 * PM.A))
    t.dim((PM.FLANGE_X1, PM.BASE_Y0, 0), (PM.FLANGE_X1, PM.BASE_Y1, 0), "v", off=6, text="%g" % (PM.BASE_Y1 - PM.BASE_Y0))
    t.dim((PM.FLANGE_X1, PM.BASE_Y0, 0), (PM.FLANGE_X1, 0, 0), "v", off=14, text="%g" % -PM.BASE_Y0)
    t.dim((-PM.HOLE_X, PM.HOLE_Y, 0), (-PM.A, PM.HOLE_Y, 0), "h", off=0.01, text="%g" % (PM.HOLE_X - PM.A))
    t.dia((PM.HOLE_X, PM.HOLE_Y, 0), (M["screw_d"] + 0.5) / 2, 60, text="2x Ø%g avellanado 90° Ø%g" % (M["screw_d"] + 0.5, M["screw_head_d"] + 1), out=12)
    t.note((-84, -40), "delante (-Y) abajo", size=11)
    f = sh.view("front", "front", (470, 720), "ALZADO", label_at=(470, 865))
    f.shape(s)
    f.dim((PM.FLANGE_X1, 0, PM.Z_BASE_BOT), (PM.FLANGE_X1, 0, 0), "v", off=6, text="%g" % -PM.Z_BASE_BOT)
    f.dim((PM.FLANGE_X1, 0, PM.Z_BASE_BOT), (PM.FLANGE_X1, 0, PM.Z_BASE_BOT + M["flange_t"]), "v", off=16, text="%g" % M["flange_t"])
    f.dim((-PM.WINDOW_X, 0, PM.Z_ROOF_UNDER), (PM.WINDOW_X, 0, PM.Z_ROOF_UNDER), "h", off=5, text="ventana %.1f" % (2 * PM.WINDOW_X))
    f.dim((-PM.RIB["x1"], 0, 0), (-PM.RIB["x1"], 0, PM.RIB["h"]), "v", off=-4, text="%g" % PM.RIB["h"])
    a = sh.view("secA", "front", (470, 1000), "SECCIÓN A-A (plano XZ por los ejes)", label_at=(260, 905))
    a.section(s, (0, 0, 0), (0, -1, 0))
    a.dim((PM.A, 0, PM.Z_ROOF_UNDER), (PM.A, 0, PM.COL_Z0), "v", off=19, text="techo %g" % M["roof"])
    a.dim((-PM.COMP_X, 0, PM.Z_BASE_BOT), (PM.COMP_X, 0, PM.Z_BASE_BOT), "h", off=-5, text="compartimento %g" % (2 * PM.COMP_X))
    a.dim((-PM.FLANGE_X1, 0, PM.Z_BASE_BOT), (-PM.FLANGE_X1, 0, PM.Z_ROOF_UNDER), "v", off=-5, text="%g" % (PM.Z_ROOF_UNDER - PM.Z_BASE_BOT))
    a.dim((-PM.FLANGE_X1, 0, PM.COL_Z0), (-PM.FLANGE_X1, 0, 0), "v", off=-5, text="%g zócalo" % -PM.COL_Z0)
    a.dim((PM.WELL["x0"], 0, PM.WELL["z"]), (PM.WELL["x0"], 0, 0), "v", off=-4, text="%g" % -PM.WELL["z"])
    b = sh.view("secB", "left", (1280, 720), "SECCIÓN B-B (plano YZ por el canal)", label_at=(1280, 865))
    b.section(s, (0, 0, 0), (-1, 0, 0))
    b.dim((0, PM.GUIDE_Y0, -PM.GUIDE_PLATE_T), (0, PM.GUIDE_Y1, -PM.GUIDE_PLATE_T), "h", off=-4, text="guía %g" % M["guide_len"])
    b.dim((0, PM.BASE_Y0, PM.Z_COMP_BOT), (0, PM.BASE_Y0, PM.Z_ROOF_UNDER), "v", off=-4, text="%g" % (PM.Z_ROOF_UNDER - PM.Z_COMP_BOT))
    b.note((-44, -31), "ventana de la rueda", size=11)
    i = sh.view("iso", "iso", (1280, 300), "ISOMÉTRICA", label_at=(1280, 520))
    i.shape(s, hidden=False, width=0.9)
    sh.text(930, 920, [
        "Cara superior z = 0: suelo del canal y cero de la escala",
        "Nervios del canal: %g x %g de alto, delante y detrás de las columnas" % (PM.RIB["x1"] - PM.RIB["x0"], PM.RIB["h"]),
        "Zócalos de columna: ajuste a presión (+%g por lado), fondo z %g" % (M["clr_press"], PM.COL_Z0),
        "Pozos de los brazos: hasta z %g (cuchilla hasta 0)" % PM.WELL["z"],
        "Compartimento abierto por abajo: lo cierra la tapa inferior",
        "Techo: agujeros Ø%g (varillas) y Ø%g ciego (eje de la rueda)" % (M["rod_d"] + 2 * M["clr_slide"], M["journal_d"] + 2 * M["clr_slide"]),
        "Alojamiento de la guía: 2 de fondo (placa enrasada con el suelo)",
        "Impresión: boca abajo (cara superior en la cama)",
    ], size=12, title="Datos")
    return sh.save(os.path.join(OUT, "base.svg"))


def column_sheet():
    s, cap = load("column"), load("cap")
    sh = Sheet("Columna (x2) + tapa de columna (x2), gris oscuro", 9.0,
               subtitle="PLA · cotas en mm · sistema europeo · origen: eje de la varilla, z del conjunto (0 = suelo del canal)")
    t = sh.view("top", "top", (330, 900), "PLANTA (columna)", label_at=(330, 1080))
    t.shape(s)
    t.axis((-14, 0, 0), (17, 0, 0)); t.axis((0, -16, 0), (0, 16, 0))
    t.dim((-PM.CAV_X, PM.COL_Y, 0), (PM.COL_X1, PM.COL_Y, 0), "h", off=3, text="%g" % (PM.CAV_X + PM.COL_X1))
    t.dim((-PM.CAV_X, -PM.CAV_Y, 0), (PM.CAV_X, -PM.CAV_Y, 0), "h", off=-9.5, text="cavidad %g" % (2 * PM.CAV_X))
    t.dim((PM.COL_X1, -PM.COL_Y, 0), (PM.COL_X1, PM.COL_Y, 0), "v", off=4, text="%g" % (2 * PM.COL_Y))
    t.dim((PM.CAV_X, -PM.CAV_Y, 0), (PM.CAV_X, PM.CAV_Y, 0), "v", off=-1.5, text="%g" % (2 * PM.CAV_Y))
    t.dim((-M["dovetail_mouth"] / 2, PM.CAV_Y, 0), (M["dovetail_mouth"] / 2, PM.CAV_Y, 0), "h", off=-2.5, text="boca %g" % M["dovetail_mouth"])
    t.dim((-PM.GROOVE_W1, -PM.CAV_Y - M["dovetail_depth"], 0), (PM.GROOVE_W1, -PM.CAV_Y - M["dovetail_depth"], 0), "h", off=-4.0, text="fondo %.2f" % (2 * PM.GROOVE_W1))
    t.note((-13.5, 1.0), "abierta hacia el canal", size=11)
    f = sh.view("front", "front", (330, 470), "ALZADO (columna + tapa)", label_at=(330, 640))
    f.shape(s); f.shape(cap, width=1.2, color="#555")
    f.dim((PM.COL_X1, 0, PM.COL_Z0), (PM.COL_X1, 0, PM.COL_Z1), "v", off=5, text="%g" % (PM.COL_Z1 - PM.COL_Z0))
    f.dim((PM.COL_X1, 0, PM.COL_Z1), (PM.COL_X1, 0, PM.COL_Z1 + PM.CAP_T), "v", off=5, text="%g tapa" % PM.CAP_T)
    f.dim((-PM.CAV_X, 0, PM.COL_Z0), (-PM.CAV_X, 0, 0), "v", off=-10, text="%g en el zócalo" % -PM.COL_Z0)
    f.dim((-6.5, 0, 0), (-6.5, 0, 5), "v", off=-4.5, text="5")
    f.dim((-6.5, 0, 5), (-6.5, 0, 17), "v", off=-4.5, text="12")
    f.line3((-14, 0, 0), (16, 0, 0), width=0.8, color="#2a8", dash="6 3")
    f.note((-20, 0.5), "z = 0", size=11, color="#2a8")
    l = sh.view("left", "left", (760, 470), "PERFIL IZQUIERDO (lado abierto)", label_at=(760, 640))
    l.shape(s); l.shape(cap, width=1.2, color="#555")
    a = sh.view("secA", "front", (1100, 760), "SECCIÓN A-A (tapa, por el eje)", label_at=(1100, 560))
    a.section(cap, (0, 0, 0), (0, -1, 0))
    a.dim((-(M["journal_d"] / 2 + M["clr_slide"]), 0, PM.COL_Z1), ((M["journal_d"] / 2 + M["clr_slide"]), 0, PM.COL_Z1), "h", off=-4, text="Ø%g prof. 3" % (M["journal_d"] + 2 * M["clr_slide"]))
    ta = sh.view("topcap", "bottom", (760, 900), "TAPA VISTA DESDE ABAJO", label_at=(760, 1080))
    ta.shape(cap)
    ta.dia((7.0, 10.8, 0), M["pin_d"] / 2, 45, text="2x pivote Ø%g x 3.5" % M["pin_d"], out=5)
    i = sh.view("iso", "iso", (1440, 860), "ISOMÉTRICA", label_at=(1440, 1100))
    i.shape(s, hidden=False, width=0.9); i.shape(cap, hidden=False, width=0.9, color="#555")
    sh.text(930, 150, [
        "Carril: 2 ranuras de cola de milano (boca %g, fondo %g, flancos %g°)" % (M["dovetail_mouth"], M["dovetail_depth"], M["dovetail_deg"]),
        "Cavidad %g x %g: el carro (%g x %g) desliza con %g por lado" % (2 * PM.CAV_X, 2 * PM.CAV_Y, M["carriage_x"], M["carriage_y"], M["clr_slide"]),
        "Encaja a presión en el zócalo de la base (%g por debajo del suelo)" % -PM.COL_Z0,
        "Agujeros de la escala Ø%g en las dos caras laterales (la izquierda" % (M["pin_d"] + 2 * M["clr_press"]),
        "  es la misma pieza girada 180°, su cara delantera lleva la escala)",
        "Tapa: 2 pivotes a presión + agujero ciego del muñón superior",
        "Impresión: columna de pie; tapa con los pivotes hacia arriba",
    ], size=12, title="Datos")
    return sh.save(os.path.join(OUT, "column.svg"))


def cover_sheet():
    s = load("cover")
    sh = Sheet("Tapa inferior (x1, gris oscuro)", 5.0,
               subtitle="PLA · cotas en mm · origen: eje de la rueda · encaja a presión en la abertura inferior de la base")
    t = sh.view("top", "top", (520, 400), "PLANTA", label_at=(520, 640))
    t.shape(s)
    t.axis((-70, 0, 0), (70, 0, 0)); t.axis((0, -36, 0), (0, 45, 0))
    x1, y0, y1 = PM.COMP_X - M["clr_press"], PM.COMP_Y0 + M["clr_press"], PM.COMP_Y1 - M["clr_press"]
    t.dim((-x1, y1, 0), (x1, y1, 0), "h", off=5, text="%.1f" % (2 * x1))
    t.dim((x1, y0, 0), (x1, y1, 0), "v", off=5, text="%.1f" % (y1 - y0))
    t.dim((x1, y0, 0), (x1, 0, 0), "v", off=14, text="%.2f" % -y0)
    t.dim((-PM.A, y0, 0), (PM.A, y0, 0), "h", off=-6, text="%g" % (2 * PM.A))
    t.dia((PM.A, 0, 0), 5.0, 50, text="3x anillo Ø10 x 0.7", out=10)
    t.dia((-PM.A, 0, 0), 3.0, 130, text="3x pivote Ø%g" % M["journal_d"], out=14)
    a = sh.view("secA", "front", (520, 900), "SECCIÓN A-A (por los pivotes)", label_at=(520, 1090))
    a.section(s, (0, 0, 0), (0, -1, 0))
    a.dim((0, 0, PM.Z_BASE_BOT), (0, 0, PM.Z_ROOF_UNDER + 2), "v", off=-8, text="%g eje rueda" % (PM.Z_ROOF_UNDER + 2 - PM.Z_BASE_BOT))
    a.dim((PM.A, 0, PM.Z_BASE_BOT), (PM.A, 0, PM.Z_COMP_BOT + 4.5), "v", off=8, text="%g" % (PM.Z_COMP_BOT + 4.5 - PM.Z_BASE_BOT))
    a.dim((-x1, 0, PM.Z_BASE_BOT), (-x1, 0, PM.Z_COMP_BOT), "v", off=-4, text="%g" % M["base_floor"])
    i = sh.view("iso", "iso", (1250, 420), "ISOMÉTRICA", label_at=(1250, 730))
    i.shape(s, hidden=False, width=0.9)
    sh.text(930, 780, [
        "Pivotes Ø%g: varillas (4.5 de alto, en su agujero Ø6.6 x 4)" % M["journal_d"],
        "  y eje de la rueda (hasta z %g, entra en el techo)" % (PM.Z_ROOF_UNDER + 2),
        "Anillos de apoyo Ø10 x 0.7: dejan 0.3 bajo piñones y rueda",
        "Ajuste a presión en la abertura (%g por lado)" % M["clr_press"],
        "Montaje: carros en las columnas, varillas desde abajo,",
        "  rueda en su eje, y se cierra con esta tapa",
        "Impresión: plana, pivotes hacia arriba",
    ], size=12, title="Datos")
    return sh.save(os.path.join(OUT, "cover.svg"))


def guide_sheet():
    s = load("guide")
    sh = Sheet("Guía de botella (x1, gris oscuro)", 9.0,
               subtitle="PLA · cotas en mm · origen del conjunto · la ranura acaba 0.5 delante del filo de la cuchilla")
    t = sh.view("top", "top", (430, 360), "PLANTA", label_at=(430, 720))
    t.shape(s)
    t.dim((-PM.GUIDE_X, PM.GUIDE_Y0, 0), (PM.GUIDE_X, PM.GUIDE_Y0, 0), "h", off=-4, text="%g" % (2 * PM.GUIDE_X))
    t.dim((PM.GUIDE_X, PM.GUIDE_Y0, 0), (PM.GUIDE_X, PM.GUIDE_Y1, 0), "v", off=4, text="%g" % M["guide_len"])
    t.dim((PM.GUIDE_X, PM.GUIDE_Y1, 0), (PM.GUIDE_X, 0, 0), "v", off=4, text="%g" % -PM.GUIDE_Y1)
    t.dim((-0.5, PM.GUIDE_Y1, 0), (0.5, PM.GUIDE_Y1, 0), "h", off=7, text="ranura %g" % M["guide_slot"])
    t.note((-14, PM.GUIDE_Y0 - 9), "ranura curva R%g (arcos R%g y R%g, centro a %g a la izquierda)"
           % (PM.GUIDE_R, PM.GUIDE_R - 0.5, PM.GUIDE_R + 0.5, PM.GUIDE_R), size=12)
    t.line3((-16, 0, 0), (16, 0, 0), width=0.6, color="#c00", dash="10 3 2 3")
    t.note((5, 0.8), "eje de la cuchilla (y = 0)", size=11, color="#c00")
    t.line3((-16, -4.5, 0), (16, -4.5, 0), width=0.8, color="#888", dash="5 3")
    t.note((5, -3.9), "filo de la cuchilla", size=11, color="#666")
    f = sh.view("front", "front", (1100, 420), "ALZADO", label_at=(1100, 480))
    f.shape(s)
    f.dim((PM.GUIDE_X, 0, -PM.GUIDE_PLATE_T), (PM.GUIDE_X, 0, M["guide_h"]), "v", off=4, text="%g" % (M["guide_h"] + PM.GUIDE_PLATE_T))
    f.dim((PM.GUIDE_X, 0, -PM.GUIDE_PLATE_T), (PM.GUIDE_X, 0, 0), "v", off=12, text="%g placa" % PM.GUIDE_PLATE_T)
    i = sh.view("iso", "iso", (1100, 900), "ISOMÉTRICA", label_at=(1100, 1080))
    i.shape(s, hidden=False, width=1.0)
    sh.text(40, 960, [
        "Dos bloques de %g de alto sobre una placa de %g, que encaja en la base" % (M["guide_h"], PM.GUIDE_PLATE_T),
        "  (cara superior de la placa = suelo del canal)",
        "Ranura de %g entre los bloques, curva en planta R%g: botellas Ø%g a Ø%g" % (M["guide_slot"], PM.GUIDE_R, M["bottle_d_min"], M["bottle_d_max"]),
        "Bloque izquierdo: queda dentro de la botella; derecho: fuera",
        "Holgura de %g con la cuchilla y los carros (se mueven libres)" % M["guide_gap"],
        "Impresión: de pie sobre la placa",
    ], size=12, title="Datos")
    return sh.save(os.path.join(OUT, "guide.svg"))


def small_sheet():
    clamp, pointer, scale = load("clamp"), load("pointer"), load("scale")
    sh = Sheet("Piezas pequeñas: placa de sujeción (x2, azul), puntero y escala (x1, amarillo)", 12.0,
               subtitle="PLA · cotas en mm · placa y puntero en coordenadas del carro (z = 0 cara inferior de la cuchilla); escala en las de la columna")
    HX, HY = M["carriage_x"] / 2, M["carriage_y"] / 2
    arm_x = PM.ARM_X0 - PM.A
    seat = M["blade_t"] - M["blade_seat_preload"]
    c1 = sh.view("ctop", "top", (420, 330), "PLACA: PLANTA", label_at=(300, 480))
    c1.shape(clamp)
    c1.dim((arm_x, HY, 0), (-HX, HY, 0), "h", off=3, text="%.2f" % (arm_x * -1 - HX))
    c1.dim((-HX, -HY, 0), (-HX, HY, 0), "v", off=3, text="%g" % (2 * HY))
    c2 = sh.view("cfront", "front", (420, 620), "PLACA: ALZADO", label_at=(300, 720))
    c2.shape(clamp)
    c2.dim((-HX, 0, seat), (-HX, 0, seat + M["clamp_t"]), "v", off=3, text="%g" % M["clamp_t"])
    c2.dim((arm_x, 0, seat - 3.5), (arm_x, 0, seat), "v", off=-3, text="pivotes %g" % 3.5)
    p1 = sh.view("ptop", "top", (1000, 420), "PUNTERO: PLANTA", label_at=(950, 480))
    p1.shape(pointer)
    p1.dim((-12.1, 15.3, 0), (-4.75, 15.3, 0), "h", off=2, text="%.2f" % (12.1 - 4.75))
    p1.dim((-12.1, 5.15, 0), (-12.1, 15.3, 0), "v", off=-2, text="%.2f" % (15.3 - 5.15))
    p1.dim((-12.1, 5.15, 0), (-9.4, 5.15, 0), "h", off=-2, text="%.1f" % 2.7)
    p1.note((-8.8, 9.0), "lengüeta: va en el hueco del brazo del carro,", size=11)
    p1.note((-8.8, 8.0), "sujeta por la placa (espesor %.2f)" % (seat + 0.6), size=11)
    s1 = sh.view("sfront", "back", (1060, 1000), "ESCALA: VISTA DE FRENTE (como se ve montada)", label_at=(1060, 1060))
    s1.shape(scale)
    s1.dim((-PM.CAV_X, 0, 0), (-1, 0, 0), "h", off=-3, text="%g" % (PM.CAV_X - 1))
    s1.dim((-1, 0, 0), (-1, 0, M["travel"] + 3), "v", off=-3, text="%g" % (M["travel"] + 3))
    for z in range(0, 21, 2):
        s1.note((0.5, z - 0.3), "%d" % z, size=11, anchor="end")
    sh.text(40, 900, [
        "Placa: 2 pivotes Ø%g a presión en el brazo del carro, a los lados de la cuchilla" % M["pin_d"],
        "  aprieta la cuchilla (asiento %g, cuchilla %g) y la lengüeta del puntero" % (seat, M["blade_t"]),
        "Puntero: su punta marca la altura de la cara inferior de la cuchilla",
        "Escala: marcas cada 1 mm (largas cada 2, más largas cada 10), cero en el suelo",
        "  números 0-20: pendientes de grabar (los de la vista son una anotación)",
        "  2 pivotes Ø%g en la cara delantera de la columna izquierda" % M["pin_d"],
    ], size=12, title="Datos")
    return sh.save(os.path.join(OUT, "small-parts.svg"))


def assembly_sheet():
    """Every part placed; one hidden-line projection of the whole set (correct
    occlusion between parts), two sections and the parts list."""
    import json
    from json_to_cq import placed
    zb = 10.0
    inst, bom = [], []
    for part in ("base", "cover", "column", "cap", "rod-pinion", "wheel", "carriage", "clamp", "pointer", "scale", "guide"):
        d = json.load(open(os.path.join(ROOT, "parts", part, "out", "sketches.json")))
        shp = load(part)
        for pl in d["placements"]:
            inst.append(placed(shp, pl))
        full = cq.importers.importStep(os.path.join(ROOT, "out", "parts", part + ".step")).val()
        bom.append((part, len(d["placements"]), full.Volume() * 1.24e-3))
    inst.append(cq.Solid.makeBox(M["blade_l"], M["blade_w"], M["blade_t"], cq.Vector(-M["blade_l"] / 2, -M["blade_w"] / 2, zb)))
    allp = cq.Compound.makeCompound(inst)
    sh = Sheet("Conjunto: cortador de tiras de botella PET", 3.9,
               subtitle="cotas en mm · origen: eje de la rueda en el suelo del canal (z = 0) · cuchilla a 10 mm (tira de 10 mm)")
    f = sh.view("front", "front", (400, 330), "ALZADO", label_at=(400, 495))
    f.shape(allp, hidden=False, width=0.9)
    f.dim((-PM.FLANGE_X1, 0, PM.Z_BASE_BOT), (PM.FLANGE_X1, 0, PM.Z_BASE_BOT), "h", off=-6, text="%g" % (2 * PM.FLANGE_X1))
    f.dim((PM.FLANGE_X1, 0, PM.Z_BASE_BOT), (PM.FLANGE_X1, 0, PM.COL_Z1 + PM.CAP_T), "v", off=5,
          text="%g" % (PM.COL_Z1 + PM.CAP_T - PM.Z_BASE_BOT))
    f.dim((PM.FLANGE_X1, 0, 0), (PM.FLANGE_X1, 0, PM.COL_Z1 + PM.CAP_T), "v", off=14, text="%g" % (PM.COL_Z1 + PM.CAP_T))
    t = sh.view("top", "top", (400, 690), "PLANTA", label_at=(400, 890))
    t.shape(allp, hidden=False, width=0.9)
    t.dim((PM.FLANGE_X1, PM.BASE_Y0, 0), (PM.FLANGE_X1, PM.BASE_Y1, 0), "v", off=5, text="%g" % (PM.BASE_Y1 - PM.BASE_Y0))
    a = sh.view("secA", "front", (1180, 330), "SECCIÓN A-A (plano XZ por los ejes)", label_at=(1180, 470))
    a.section(allp, (0, 0, 0), (0, -1, 0))
    b = sh.view("secB", "left", (1180, 690), "SECCIÓN B-B (plano YZ por el canal)", label_at=(1180, 830))
    b.section(allp, (0, 0, 0), (-1, 0, 0))
    b.note((-44, 30), "delante →", size=11)
    b.dim((0, 0, 0), (0, 0, zb), "v", off=-3, text="tira %g" % zb)
    names = {"base": "Base", "cover": "Tapa inferior", "column": "Columna", "cap": "Tapa de columna",
             "rod-pinion": "Varilla + piñón", "wheel": "Rueda de ajuste", "carriage": "Carro", "clamp": "Placa de sujeción",
             "pointer": "Puntero", "scale": "Escala", "guide": "Guía de botella"}
    colors = {"base": "gris", "cover": "gris", "column": "gris", "cap": "gris", "rod-pinion": "blanco", "wheel": "naranja",
              "carriage": "azul", "clamp": "azul", "pointer": "amarillo", "scale": "amarillo", "guide": "gris"}
    rows = ["%-18s %4s  %-9s %8s" % ("pieza", "uds", "color", "g sólida")]
    tot = 0.0
    for part, n, g in bom:
        rows.append("%-18s %4d  %-9s %8.1f" % (names[part], n, colors[part], g))
        tot += n * g
    rows.append("%-18s %4s  %-9s %8.1f" % ("Cuchilla 9 mm", "1", "acero", 0))
    rows.append("total PLA (100 %% relleno): %.0f g; con 20 %% de relleno ~%.0f g" % (tot, tot * 0.45))
    sh.text(820, 890, rows, size=12, title="Lista de piezas")
    sh.text(40, 960, [
        "Rueda z%d entre dos piñones z%d (m %g): las dos varillas giran igual" % (M["z_wheel"], M["z_pinion"], M["module"]),
        "  y suben o bajan juntos los carros: %.2f mm por vuelta, 20 mm = 3 vueltas" % PM.MM_PER_WHEEL_TURN,
        "Comprobado en 3D, cuchilla a 0, 10 y 20 mm: sin interferencias",
        "Sin tornillos salvo los 2 de la mesa: encajes a presión",
        "Pendiente: números de la escala (texto grabado)",
    ], size=12, title="Funcionamiento")
    return sh.save(os.path.join(OUT, "assembly.svg"))

SHEETS = {"rod-pinion": rod_sheet, "wheel": wheel_sheet, "carriage": carriage_sheet, "base": base_sheet,
          "column": column_sheet, "cover": cover_sheet, "guide": guide_sheet, "small-parts": small_sheet,
          "assembly": assembly_sheet}

if __name__ == "__main__":
    for n in (sys.argv[1:] or SHEETS):
        print(SHEETS[n]())
