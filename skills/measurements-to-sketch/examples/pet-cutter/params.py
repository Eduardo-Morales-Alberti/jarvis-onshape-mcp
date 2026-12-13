"""Master dimensions of the PET bottle cutter: the ONLY place its numbers live.
Every part's design.py takes what it needs from here, so a change (teeth,
pitch, clearance) propagates to every part that depends on it.

Assembly frame (mm): origin on the adjustment wheel axis, at the channel floor.
  X: left -> right, Y: front (-) -> back (+), Z: up. Z = 0 is the channel floor,
  the zero of the strip-width scale (strip width = height of the blade's bottom face).
"""
import math

M = dict(
    # --- blade: 9 mm snap-off cutter blade (standard size, caliper-check the thickness)
    blade_l=80.0, blade_w=9.0, blade_t=0.4,
    # --- strip width = blade height above the floor
    travel=20.0,
    # --- gears (spur, 20 deg pressure angle): wheel meshes both pinions
    module=1.5, z_pinion=15, z_wheel=50, pressure_deg=20.0, gear_face=8.0,
    backlash=0.10,            # tooth thinning per gear on the pitch circle (mm)
    # --- threaded rods: printed trapezoidal thread
    rod_d=8.0, rod_pitch=2.0, thread_depth=1.0, thread_flank_deg=30.0,
    journal_d=6.0,            # plain ends of the rod, running in holes
    # --- printing fits
    clr_slide=0.30,           # sliding and threaded fits (per side)
    clr_press=0.15,           # press fits (per side)
    wall=2.4,                 # minimum wall
    # --- column cavity / dovetail (the carriage slides in it)
    carriage_x=17.4, carriage_y=16.0,   # carriage body inside the column
    dovetail_mouth=6.0, dovetail_depth=2.0, dovetail_deg=30.0,  # groove flank angle from its axis
    col_wall=4.5, col_back=4.0,
    # --- carriage heights, relative to the blade's bottom face (z_b)
    car_below=12.0, car_above=6.0,      # body from z_b - 12 to z_b + 6
    arm_t=5.0,                          # arm under the blade
    blade_seat_preload=0.05,            # pocket depth = blade_t - preload
    clamp_t=3.0, pin_d=2.5,
    # --- bottle guide
    guide_h=25.0, guide_len=25.0, guide_slot=1.0, guide_gap=0.5,
    bottle_d_min=60.0, bottle_d_max=110.0,
    # --- base
    base_floor=3.0, roof=2.5, gear_clear=1.0,
    wheel_protrusion=5.0,               # wheel sticks out of the front face (finger)
    screw_d=4.0, screw_head_d=8.0, flange_t=5.0,
)

# ---------------------------------------------------------------- derived
A = M["module"] * (M["z_pinion"] + M["z_wheel"]) / 2      # rod axis x = +-A, y = 0
D_PINION = M["module"] * M["z_pinion"]
D_WHEEL = M["module"] * M["z_wheel"]
TIP_PINION = D_PINION / 2 + M["module"]
TIP_WHEEL = D_WHEEL / 2 + M["module"]
MM_PER_WHEEL_TURN = M["rod_pitch"] * M["z_wheel"] / M["z_pinion"]

# carriage body inside the column: x in [A - cx/2, A + cx/2]
CAR_X0 = A - M["carriage_x"] / 2                            # inner face of the carriage body
BLADE_END = M["blade_l"] / 2                                # blade ends at x = +-40
ARM_X0 = BLADE_END - 12.0                                   # 12 mm grip -> arm from x = 28
CHANNEL_W = 2 * ARM_X0                                      # clear width between the arms

# heights (assembly Z)
Z_CAR_MIN = 0.0 - M["car_below"]                            # carriage bottom at blade height 0
Z_CAR_MAX = M["travel"] + M["car_above"]                    # carriage top at blade height 20
Z_WELL = Z_CAR_MIN - 0.5                                    # wells under the carriages
Z_ROOF_UNDER = Z_WELL - M["roof"]
Z_GEAR_TOP = Z_ROOF_UNDER - M["gear_clear"]
Z_GEAR_BOT = Z_GEAR_TOP - M["gear_face"]
Z_COMP_BOT = Z_GEAR_BOT - M["gear_clear"]                   # compartment floor (bottom cover top)
Z_BASE_BOT = Z_COMP_BOT - M["base_floor"]

# rod (assembly Z): bottom journal | pinion | plain neck | thread | top journal
ROD_Z = dict(
    journal_bot=(Z_COMP_BOT - 2.0, Z_GEAR_BOT),
    pinion=(Z_GEAR_BOT, Z_GEAR_TOP),
    neck=(Z_GEAR_TOP, Z_CAR_MIN),
    thread=(Z_CAR_MIN, Z_CAR_MAX + 0.5),
    journal_top=(Z_CAR_MAX + 0.5, Z_CAR_MAX + 4.5),
)


# ---------------------------------------------------------------- column (local: rod axis, assembly z)
CAV_X = M["carriage_x"] / 2 + M["clr_slide"]               # cavity half width (x), 9.0
CAV_Y = M["carriage_y"] / 2 + M["clr_slide"]               # cavity half depth (y), 8.3
COL_Y = CAV_Y + M["col_wall"]                               # outer half depth, 12.8
COL_X1 = CAV_X + M["col_back"]                              # outer back face, 13.0 (open side at -CAV_X)
COL_Z0 = Z_WELL                                             # column bottom, in the base socket
COL_Z1 = Z_CAR_MAX + 2.0                                    # column top (cap underside), 28
CAP_T = 4.0
GROOVE_W1 = M["dovetail_mouth"] / 2 + M["dovetail_depth"] * math.tan(math.radians(M["dovetail_deg"]))

# ---------------------------------------------------------------- base (assembly frame)
COMP_X = A + TIP_PINION + 1.0                               # gear compartment half width, 62.5
BASE_X = COMP_X + 2.5                                       # 65
BASE_Y0 = -(TIP_WHEEL - M["wheel_protrusion"])              # front face, -34 (wheel sticks out 5)
COMP_Y0 = BASE_Y0 + M["wall"]
COMP_Y1 = TIP_WHEEL + 1.5                                   # 40.5
BASE_Y1 = COMP_Y1 + 2.5                                     # 43
WINDOW_X = math.sqrt(TIP_WHEEL ** 2 - BASE_Y0 ** 2) + 3.0   # front window half width
FLANGE_X1 = BASE_X + 18.0
FLANGE_Y = (-12.5, 21.5)
HOLE_X = BASE_X + 9.0
HOLE_Y = (FLANGE_Y[0] + FLANGE_Y[1]) / 2
RIB = dict(x0=ARM_X0, x1=ARM_X0 + 3.0, h=3.0)               # channel ribs, front and back of the columns
WELL = dict(x0=ARM_X0 - 0.5, y=M["carriage_y"] / 2 + 0.5, z=-M["arm_t"] - 0.5)

# ---------------------------------------------------------------- guide, scale, pointer
GUIDE_X = 14.0
GUIDE_Y1 = -M["blade_w"] / 2 - M["guide_gap"]               # rear face, 0.5 in front of the blade edge
GUIDE_Y0 = GUIDE_Y1 - M["guide_len"]
GUIDE_R = (M["bottle_d_min"] + M["bottle_d_max"]) / 4      # slot radius in plan (42.5)
GUIDE_PLATE_T = 2.0
SCALE_T = 1.5


def summary():
    return {
        "rod axis x": A, "rod spacing": 2 * A,
        "pinion d / tip": (D_PINION, 2 * TIP_PINION), "wheel d / tip": (D_WHEEL, 2 * TIP_WHEEL),
        "mm per wheel turn": round(MM_PER_WHEEL_TURN, 3),
        "wheel turns full travel": round(M["travel"] / MM_PER_WHEEL_TURN, 2),
        "channel clear width": CHANNEL_W,
        "carriage z range": (Z_CAR_MIN, Z_CAR_MAX),
        "gear plane": (Z_GEAR_BOT, Z_GEAR_TOP), "base bottom": Z_BASE_BOT,
        "rod z": ROD_Z,
    }


if __name__ == "__main__":
    for k, v in summary().items():
        print("%-26s %s" % (k, v))
