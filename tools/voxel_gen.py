#!/usr/bin/env python3
"""HD 1/48-block voxel Naiwa generator: greedy meshed voxels, 2-bone arms, 24x27 pixel face art."""
import math
import struct
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
TEX_PATH = ROOT / "src/main/resources/assets/naiwadiversity/textures/entity/naiwa_voxel.png"
BIN_PATH = ROOT / "src/main/resources/assets/naiwadiversity/model/voxel_naiwa.bin"
SMOKE_BIN_PATH = ROOT / "src/main/resources/assets/naiwadiversity/model/smoke_points.bin"
SPEC_JAVA = ROOT / "src/main/java/dev/naiwadiversity/client/VoxelNaiwaSpec.java"

V = 1.0 / 48.0  # 1/48 block -> 3x finer pixel/voxel density than 1/16
ATLAS = 512
BODY_TEXEL = (4, 4)
FACE_TILES = [(32, 0), (64, 0), (96, 0), (128, 0)]  # active 24x27 pixels inside 32x32 stride
TILE_W, TILE_H = 24, 27
FACE_QUAD_FLAG = 2.0

P_BODY, P_HEAD = 0, 1
P_UARML, P_UARMR, P_FARML, P_FARMR = 2, 3, 4, 5
P_LEGL, P_LEGR = 6, 7
P_SNOW, P_GRASS, P_LEAF = 8, 9, 10
PART_COUNT = 11

R_SKIN, R_BELLY, R_HAND, R_SNOW, R_GRASS, R_LEAF = range(6)

# Flat face wall plane: voxel iz_face front face at (iz_face+1)*V.
Z_FACE = 15 * V  # 0.3125 blocks
IZ_FACE = 14     # voxel iz=14 front face at (14+1)/48 = 15/48 = 0.3125
# Face quad covers 24x27 texels -> 24*V = 0.5 wide, 27*V = 0.5625 tall.
FACE_X0, FACE_X1 = -12 * V, 12 * V   # -0.25 .. +0.25
FACE_Y1 = 93 * V                    # 1.9375 (head top)
FACE_Y0 = FACE_Y1 - TILE_H * V      # 1.375 (bottom 3*1/16 above neck hinge 1.3125)

Y_HINGE = 63 * V  # 1.3125 blocks (neck hinge plane: body iy<=62, head iy>=63)

ARM_L1 = 0.40   # upper arm bone length
ARM_L2 = 0.48   # forearm bone length to mitten center
# Shoulder pivot in rest model coords (outer front shoulder)
SHOULDER_R = (0.42, 1.30, 0.22)
# Analytic 2-bone IK hand targets & elbow bend hints (right side +X; left mirrors X)
ARM_BELLY_H = (0.26, 0.96, 0.0)     # z computed from belly front in arm_targets
ARM_BELLY_HINT = (1.5, 0.4, 1.2)
ARM_HEAD_H = (0.355, 1.79, 0.15)    # palms cupping rounded head sides, elbows wide
ARM_HEAD_HINT = (1.0, -0.2, 0.05)
ARM_LEAP_H = (0.86, 2.02, 0.28)
ARM_LEAP_HINT = (1.0, 0.2, 0.05)

PART_PIVOTS = [
    (0.0, 0.62, 0.0),                 # 0 BODY
    (0.0, Y_HINGE, 0.02),             # 1 HEAD
    (-SHOULDER_R[0], SHOULDER_R[1], SHOULDER_R[2]),  # 2 upper L pivot
    (SHOULDER_R[0], SHOULDER_R[1], SHOULDER_R[2]),   # 3 upper R pivot
    (-SHOULDER_R[0], SHOULDER_R[1], SHOULDER_R[2]),  # 4 (chained to upper L)
    (SHOULDER_R[0], SHOULDER_R[1], SHOULDER_R[2]),   # 5 (chained to upper R)
    (-0.235, 0.50, 0.0),              # 6 LEG L
    (0.235, 0.50, 0.0),               # 7 LEG R
    (0.0, Y_HINGE, 0.02), (0.0, Y_HINGE, 0.02), (0.0, Y_HINGE, 0.02),  # 8,9,10 crowns
]

# [t, bodyPitch, headPitch, amp, crouch, wHeadArms, wLeapArms, gather, faceMode]
KEYFRAMES = [
    [0.0,    0.05,  0.08,  0.20, 0.00, 0.0, 0.0, 0.00, 0.0],
    [10.0,  -0.03, -0.20,  0.55, 0.00, 0.0, 0.0, 0.05, 1.0],
    [24.0,  -0.10, -0.35,  1.00, 0.02, 0.0, 0.0, 0.08, 1.0],
    [38.0,   0.13, -0.04,  0.85, 0.03, 0.0, 0.0, 0.20, 2.0],
    [56.0,   0.42,  0.14,  1.20, 0.15, 0.0, 0.0, 0.88, 1.0],
    [70.0,   0.22,  0.12,  0.80, 0.08, 0.0, 0.0, 0.40, 1.0],
    [84.0,  -0.06, -0.25,  1.00, 0.01, 0.0, 0.0, 0.10, 1.0],
    [104.0, -0.10, -0.33,  1.10, 0.02, 0.0, 0.0, 0.10, 1.0],
    [122.0, -0.04, -0.06,  0.70, 0.00, 1.0, 0.0, 0.00, 1.0],
    [138.0,  0.09,  0.08,  0.90, 0.03, 1.0, 0.0, 0.00, 1.0],
    [152.0,  0.01, -0.14,  0.90, 0.00, 0.0, 0.0, 0.15, 2.0],
    [164.0,  0.25,  0.16,  1.00, 0.10, 0.0, 0.0, 0.62, 1.0],
    [180.0,  0.46,  0.16,  1.30, 0.18, 0.0, 0.0, 1.00, 1.0],
    [196.0,  0.31,  0.20,  1.00, 0.12, 0.0, 0.0, 0.80, 1.0],
    [210.0, -0.12, -0.36,  1.10, 0.02, 0.0, 0.0, 0.10, 2.0],
    [226.0, -0.30, -0.14,  0.40, 0.00, 0.45, 0.0, 0.10, 2.0],
    [254.0, -1.32,  0.06,  0.25, 0.00, 0.0, 0.0, 0.10, 2.0],
    [280.0, -1.32,  0.06,  0.12, 0.00, 0.0, 0.0, 0.10, 2.0],
]

PROFILE = [
    (0.375, 0.000), (0.41, 0.195), (0.47, 0.335), (0.57, 0.475), (0.72, 0.585),
    (0.88, 0.635), (1.05, 0.620), (1.20, 0.545), (1.33, 0.455), (1.44, 0.380),
    (1.56, 0.340), (1.67, 0.338), (1.78, 0.300), (1.87, 0.230), (1.94, 0.135), (1.985, 0.000),
]

SKIN_PALETTE = {
    "stone": 0xA3A79E, "granite": 0xCC917B, "andesite": 0xAAADAF, "diorite": 0xE8E7DF,
    "sandstone": 0xEBDA9F, "red_sandstone": 0xDC9056, "calcite": 0xF2F0E6, "deepslate": 0x737985,
    "tuff": 0x989F85, "dripstone_block": 0xB08963, "grass_block": 0x7EC547, "oak_log": 0xBF9865,
    "spruce_log": 0x8B633B, "birch_log": 0xE3DBBC, "jungle_log": 0xB28050, "acacia_log": 0xB68255,
    "dark_oak_log": 0x7A5637, "mangrove_log": 0x895E4E, "cherry_log": 0xCD948A, "pale_oak_log": 0xD1C7AA,
    "poplar_log": 0xA79174, "oak_leaves": 0x6BB53C, "spruce_leaves": 0x64A46F, "birch_leaves": 0x8DC05B,
    "jungle_leaves": 0x3EC832, "acacia_leaves": 0x8ABF42, "dark_oak_leaves": 0x458D37, "mangrove_leaves": 0x64AE4C,
    "cherry_leaves": 0xF3AFCB, "pale_oak_leaves": 0x96AD8E, "red_poplar_leaves": 0xDC5339,
    "orange_poplar_leaves": 0xF29032, "yellow_poplar_leaves": 0xEED04A, "azalea_leaves": 0x69B846,
    "flowering_azalea_leaves": 0xE59EC1, "packed_ice": 0x95C5F6, "air": 0xD0E7F2,
}


def pchip_slopes(xs, ys):
    xs = np.asarray(xs, float); ys = np.asarray(ys, float)
    h = np.diff(xs); d = np.diff(ys) / h
    m = np.zeros(len(xs))
    for k in range(1, len(xs) - 1):
        if d[k - 1] * d[k] > 0:
            w1, w2 = 2 * h[k] + h[k - 1], h[k] + 2 * h[k - 1]
            m[k] = (w1 + w2) / (w1 / d[k - 1] + w2 / d[k])
    return m


_PY = np.array([p[0] for p in PROFILE])
_PR = np.array([p[1] for p in PROFILE])
_PM = pchip_slopes(_PY, _PR)


def radius_at(y):
    y = max(_PY[0], min(_PY[-1], y))
    i = min(max(int(np.searchsorted(_PY, y) - 1), 0), len(_PY) - 2)
    h = _PY[i + 1] - _PY[i]
    t = (y - _PY[i]) / h
    return float((2*t**3 - 3*t**2 + 1)*_PR[i] + (t**3 - 2*t**2 + t)*h*_PM[i]
                 + (-2*t**3 + 3*t**2)*_PR[i + 1] + (t**3 - t**2)*h*_PM[i + 1])


def zc_at(y):
    return 0.04 * math.exp(-((y - 0.90) / 0.40) ** 2) - 0.015 * math.exp(-((y - 1.32) / 0.16) ** 2) + 0.025 / (1.0 + math.exp(-(y - 1.50) * 14.0))


def torso_rz(y):
    r = radius_at(y)
    return r, r * 0.92, zc_at(y)


def inside_torso(x, y, z):
    if y < 0.375 or y > 1.985:
        return False
    r, rz, zc = torso_rz(y)
    if r < 0.02:
        return False
    return (x / r) ** 2 + ((z - zc) / rz) ** 2 <= 1.0


def front_z_at(x, y):
    r, rz, zc = torso_rz(y)
    s = max(-0.92, min(0.92, x / max(r, 1e-4)))
    return zc + rz * math.sqrt(1 - s * s)


HEAD_ZC = 0.02
# Rounded Naiwa head profile: [y, horizontal radius] (chin tucked at neck hinge, plump cheeks, dome top).
HEAD_PROFILE = [
    (1.25, 0.222), (1.3125, 0.248), (1.36, 0.276), (1.45, 0.303),
    (1.55, 0.314), (1.64, 0.309), (1.73, 0.290), (1.80, 0.258),
    (1.855, 0.210), (1.89, 0.140), (1.915, 0.0),
]
_HY = np.array([p[0] for p in HEAD_PROFILE], float)
_HR = np.array([p[1] for p in HEAD_PROFILE], float)
_HM = pchip_slopes(_HY, _HR)


def head_rx_at(y):
    y = max(_HY[0], min(_HY[-1] - 1e-5, y))
    i = min(max(int(np.searchsorted(_HY, y) - 1), 0), len(_HY) - 2)
    h = _HY[i + 1] - _HY[i]
    t = (y - _HY[i]) / h
    r = ((2*t**3 - 3*t**2 + 1)*_HR[i] + (t**3 - 2*t**2 + t)*h*_HM[i]
         + (-2*t**3 + 3*t**2)*_HR[i + 1] + (t**3 - t**2)*h*_HM[i + 1])
    return max(0.005, r)


def head_rz_at(y):
    return head_rx_at(y) * 0.94


def head_front_z(x, y):
    rx, rz = head_rx_at(y), head_rz_at(y)
    s = min(0.985, abs(x) / rx)
    return HEAD_ZC + rz * math.sqrt(max(0.0, 1.0 - s * s))


def rotation_between(ax, ay, az, bx, by, bz):
    """3x3 row-major rotation taking vector a to direction of b (Rodrigues formula)."""
    la = math.sqrt(ax*ax + ay*ay + az*az); a = np.array([ax/la, ay/la, az/la])
    lb = math.sqrt(bx*bx + by*by + bz*bz); b = np.array([bx/lb, by/lb, bz/lb])
    v = np.cross(a, b)
    c = float(np.dot(a, b))
    if c < -0.99999:
        return np.diag([1.0, -1.0, -1.0])
    vx, vy, vz = v
    K = np.array([[0, -vz, vy], [vz, 0, -vx], [-vy, vx, 0]], float)
    return np.eye(3) + K + (K @ K) * (1.0 / (1.0 + c))


def make_face_tiles():
    """Four 16x16 RGBA tiles with active 24x27 high-density pixel art; background alpha=0 shows skin."""
    tiles = []
    for mode in range(4):
        g = np.zeros((TILE_H, TILE_W), dtype=np.uint8)
        # Codes: 2 iris bright, 10 outline dark green, 3 pupil, 4 glint, 5 lip, 6 cavity, 7 teeth, 8 tongue, 9 smile/arc
        if mode in (0, 2):  # open eyes
            ecx_l, ecx_r = 5.5, 17.5  # centers on 0..23 grid (mirror 23 - 5.5 = 17.5)
            ecy = 7.2
            for y in range(TILE_H):
                for x in range(TILE_W):
                    for ec in (ecx_l, ecx_r):
                        dx, dy = x + 0.5 - ec, (y + 0.5 - ecy) * 1.12
                        d = math.sqrt(dx * dx + dy * dy)
                        if d <= 4.4:
                            if d >= 3.4:
                                g[y, x] = 10
                            else:
                                g[y, x] = 2
            # Pupils (same offset for both eyes so gaze forward)
            for ecx in (ecx_l, ecx_r):
                for y in range(TILE_H):
                    for x in range(TILE_W):
                        d = math.sqrt((x + 0.5 - (ecx - 0.3)) ** 2 + (y + 0.5 - (ecy + 0.4)) ** 2)
                        if d <= 1.95:
                            g[y, x] = 3
            # White highlights upper-left of each eye
            for ecx in (ecx_l, ecx_r):
                for y in range(TILE_H):
                    for x in range(TILE_W):
                        d = math.sqrt((x + 0.5 - (ecx - 2.0)) ** 2 + (y + 0.5 - (ecy - 2.1)) ** 2)
                        if d <= 1.15:
                            g[y, x] = 4
        else:  # closed happy arcs
            for y in range(TILE_H):
                for x in range(TILE_W):
                    for c0 in (2.0, 14.0):
                        u = (x + 0.5 - (c0 + 4.0)) / 4.0
                        if abs(u) <= 1.0:
                            arc_y = 9.2 - 2.6 * (1 - u * u)  # arch higher at center
                            if abs(y + 0.5 - arc_y) <= 1.05:
                                g[y, x] = 9

        if mode in (1, 2):  # big laughing mouth 22 wide x 16 tall
            mc_x, mc_y = 12.0, 19.2  # center on 24-wide canvas
            rx_m, ry_m = 10.2, 7.6
            for y in range(TILE_H):
                for x in range(TILE_W):
                    dx = (x + 0.5 - mc_x) / rx_m
                    dy = (y + 0.5 - mc_y) / ry_m
                    # Rounded trapezoid-oval laughing mouth: slightly wider at top
                    width_k = 1.0 - 0.10 * dy
                    d = math.sqrt((dx / max(width_k, 0.7)) ** 2 + dy * dy)
                    if d <= 1.0:
                        if d >= 0.84:
                            g[y, x] = 5  # dark lip border
                        else:
                            g[y, x] = 6
            # Cream teeth band along upper mouth interior
            for y in range(TILE_H):
                for x in range(TILE_W):
                    if g[y, x] == 6:
                        dy = (y + 0.5 - (mc_y - ry_m + 1.6)) / 2.0
                        if abs(dy) <= 1.0 and abs(x + 0.5 - mc_x) < 7.6:
                            g[y, x] = 7
            # Pink tongue crescent at bottom
            for y in range(TILE_H):
                for x in range(TILE_W):
                    if g[y, x] == 6:
                        d = math.sqrt(((x + 0.5 - mc_x) / 5.6) ** 2 + ((y + 0.5 - (mc_y + 4.6)) / 3.0) ** 2)
                        if d <= 1.0:
                            g[y, x] = 8
        else:  # small cute smile arc
            for y in range(TILE_H):
                for x in range(TILE_W):
                    u = (x + 0.5 - 12.0) / 4.8
                    if abs(u) <= 1.0:
                        sy = 20.2 + 1.9 * (u * u) - 1.9  # corners higher? smile u: center lower -> y larger at center
                        sy = 18.8 + 2.0 * (1 - u * u)
                        if abs(y + 0.5 - sy) <= 0.85:
                            g[y, x] = 9

        colors = {
            2: (92, 202, 78, 255), 10: (40, 112, 44, 255), 3: (24, 32, 22, 255), 4: (255, 255, 255, 255),
            5: (56, 18, 26, 255), 6: (86, 26, 46, 255), 7: (248, 240, 222, 255), 8: (238, 130, 150, 255),
            9: (50, 68, 30, 255),
        }
        t = np.zeros((16, 32, 32, 4)[0], dtype=np.uint8)
        t = np.zeros((32, 32, 4), dtype=np.uint8)
        for y in range(TILE_H):
            for x in range(TILE_W):
                c = int(g[y, x])
                if c:
                    t[y, x] = colors[c]
        tiles.append(t)
    return tiles


def make_atlas(tiles):
    arr = np.full((ATLAS, ATLAS, 4), 255, dtype=np.uint8)
    arr[BODY_TEXEL[1], BODY_TEXEL[0]] = (255, 255, 255, 255)
    for (tx, ty), t in zip(FACE_TILES, tiles):
        arr[ty:ty + TILE_H, tx:tx + TILE_W] = t[:TILE_H, :TILE_W]
    TEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr, "RGBA").save(TEX_PATH)


# ---------------------------------------------------------------------------
# Voxel & 2-bone arm helpers
# ---------------------------------------------------------------------------

def mat3_to_mat4(r):
    m = np.eye(4)
    m[:3, :3] = r
    return m


def m_trans(x, y, z):
    m = np.eye(4); m[0, 3], m[1, 3], m[2, 3] = x, y, z; return m


def arm_targets():
    hx, hy, _ = ARM_BELLY_H
    h_belly = np.array([hx, hy, front_z_at(hx, hy) + 0.068], float)
    return [h_belly, np.array(ARM_HEAD_H, float), np.array(ARM_LEAP_H, float),
            np.array(ARM_BELLY_HINT, float), np.array(ARM_HEAD_HINT, float), np.array(ARM_LEAP_HINT, float)]


def arm_bones(side, w_head, w_leap, gather, l1=ARM_L1, l2=ARM_L2):
    """Analytic 2-bone IK in BODY space. Returns (m_u, m_f, hand_pos, elbow)."""
    s = np.array([side * SHOULDER_R[0], SHOULDER_R[1], SHOULDER_R[2]], float)
    h_belly, h_head, h_leap, hint_b, hint_h, hint_l = arm_targets()
    w_b = max(0.0, 1.0 - w_head - w_leap)
    ht_pos = w_b * h_belly + w_head * h_head + w_leap * h_leap
    ht = np.array([side * ht_pos[0] * (1.0 - 0.16 * gather), ht_pos[1] - 0.04 * gather, ht_pos[2]], float)
    hint_pos = w_b * hint_b + w_head * hint_h + w_leap * hint_l
    hint = np.array([side * hint_pos[0], hint_pos[1], hint_pos[2]], float)
    if np.linalg.norm(hint) < 1e-6:
        hint = np.array([side, 0.0, 0.0])

    d = ht - s
    dist = float(np.linalg.norm(d))
    if dist < 1e-6:
        d = np.array([0.0, -1.0, 0.0]); dist = 1.0
    dist_c = min(max(dist, abs(l1 - l2) + 0.01), l1 + l2 - 0.005)
    direc = d / dist
    ht_eff = s + direc * dist_c
    cos_a = (l1 * l1 + dist_c * dist_c - l2 * l2) / (2.0 * l1 * dist_c)
    cos_a = max(-1.0, min(1.0, cos_a))
    proj = l1 * cos_a
    h = l1 * math.sqrt(max(0.0, 1.0 - cos_a * cos_a))
    perp = hint - float(np.dot(hint, direc)) * direc
    pn = float(np.linalg.norm(perp))
    perp = perp / pn if pn > 1e-6 else np.array([side, 0.0, 0.0])
    elbow = s + direc * proj + perp * h

    ed = elbow - s
    r_u = rotation_between(0, -1, 0, ed[0], ed[1], ed[2])
    hd = ht_eff - elbow
    if np.linalg.norm(hd) < 1e-6:
        hd = np.array([0.0, -1.0, 0.0])
    hd_world = hd / np.linalg.norm(hd)
    hd_local = r_u.T @ hd_world
    r_f = rotation_between(0, -1, 0, hd_local[0], hd_local[1], hd_local[2])

    m_u = m_trans(s[0], s[1], s[2]) @ mat3_to_mat4(r_u)
    m_f = m_u @ m_trans(0, -l1, 0) @ mat3_to_mat4(r_f)
    hand_pos = (m_f @ np.array([0.0, -l2, 0.0, 1.0]))[:3]
    return m_u, m_f, hand_pos, elbow


def make_local_upper(l1=ARM_L1):
    """Voxel upper arm in bone-local coords (shoulder at 0,0,0, extends along -Y to -l1)."""
    vox = {}
    iy_min = int(math.floor((-l1 - 0.06) / V))
    iy_max = int(math.ceil(0.06 / V))
    for iy in range(iy_min, iy_max + 1):
        py = (iy + 0.5) * V
        t = max(0.0, min(1.0, -py / l1))
        rad = 0.080 * (1 - t) + 0.068 * t
        span = int(math.ceil(rad / V)) + 1
        for ix in range(-span, span + 1):
            for iz in range(-span, span + 1):
                px, pz = (ix + 0.5) * V, (iz + 0.5) * V
                if px * px + pz * pz <= rad * rad:
                    vox[(ix, iy, iz)] = R_SKIN
    return vox


def make_local_fore(l2=ARM_L2):
    """Voxel forearm + distinct dark mitten hand in elbow-local coords (extends along -Y to -l2)."""
    vox = {}
    iy_min = int(math.floor((-l2 + 0.035) / V))  # stop shaft inside mitten so it never pokes through hand
    iy_max = int(math.ceil(0.05 / V))
    for iy in range(iy_min, iy_max + 1):
        py = (iy + 0.5) * V
        t = max(0.0, min(1.0, -py / l2))
        rad = 0.070 * (1 - t) + 0.060 * t
        span = int(math.ceil(rad / V)) + 1
        for ix in range(-span, span + 1):
            for iz in range(-span, span + 1):
                px, pz = (ix + 0.5) * V, (iz + 0.5) * V
                if px * px + pz * pz <= rad * rad:
                    vox[(ix, iy, iz)] = R_SKIN
    # Rounded voxel hand mitten centered at bone tip (0, -l2, 0)
    cy, cz = -l2, 0.0
    for ix in range(-6, 7):
        for iy in range(int((cy - 0.10) / V) - 1, int((cy + 0.10) / V) + 2):
            for iz in range(-5, 6):
                px, py, pz = (ix + 0.5) * V, (iy + 0.5) * V, (iz + 0.5) * V
                if ((px / 0.095) ** 2 + ((py - cy) / 0.088) ** 2 + ((pz - cz) / 0.072) ** 2) <= 1.0:
                    vox[(ix, iy, iz)] = R_HAND
    return vox


# ---------------------------------------------------------------------------
# Greedy mesher (merges coplanar same-role faces to keep quad count low)
# ---------------------------------------------------------------------------

def _basis_for(sign, axis):
    # Returns (ua, va) tangent axis indices so U x V points along sign*axis.
    if axis == 0:  # X
        return (1, 2) if sign > 0 else (2, 1)   # YxZ=X, ZxY=-X
    if axis == 1:  # Y
        return (2, 0) if sign > 0 else (0, 2)   # ZxX=Y, XxZ=-Y
    return (0, 1) if sign > 0 else (1, 0)       # XxY=Z, YxZ=-Z


def greedy_part_quads(part_id, vox, other_sets):
    own = set(vox.keys())
    other = set()
    for s in other_sets:
        if s is not own:
            other.update(s)
    other -= own
    # Group boundary faces by (axis, sign, slice_w, mergeKey)
    groups = {}
    for (ix, iy, iz), role in vox.items():
        pos = (ix, iy, iz)
        for axis in (0, 1, 2):
            for sign in (-1, 1):
                nb = list(pos)
                nb[axis] += sign
                nb = tuple(nb)
                if nb in own:
                    continue
                off = -0.004 if nb in other else 0.0
                r = role
                if part_id == P_BODY:
                    r = R_SKIN
                    if axis == 2 and sign > 0:
                        fx_c = (ix + 0.5) * V
                        fy_c = (iy + 0.5) * V
                        e = (fx_c / 0.47) ** 2 + ((fy_c - 0.93) / 0.40) ** 2
                        if e <= 1.0:
                            r = R_BELLY
                elif part_id == P_HEAD:
                    r = R_SKIN
                ua, va = _basis_for(sign, axis)
                u, v = pos[ua], pos[va]
                w_plane = pos[axis] + (1 if sign > 0 else 0)
                groups.setdefault((axis, sign, w_plane, r, off), []).append((u, v))
    quads = []
    for (axis, sign, w_plane, role, off), uv_list in sorted(groups.items()):
        ua, va = _basis_for(sign, axis)
        cells = {(u, v): 1 for u, v in uv_list}
        while cells:
            u0, v0 = next(iter(cells.keys()))
            # expand width along u
            u1 = u0 + 1
            while (u1, v0) in cells:
                u1 += 1
            # expand height along v while full row present
            v1 = v0 + 1
            while all((u, v1) in cells for u in range(u0, u1)):
                v1 += 1
            for vv in range(v0, v1):
                for uu in range(u0, u1):
                    del cells[(uu, vv)]
            def corner(u, v):
                c = [0, 0, 0]
                c[axis] = w_plane
                c[ua] = u
                c[va] = v
                c = [c[k] * V for k in range(3)]
                # apply inward offset along outward normal
                c[axis] += sign * off
                return (c[0], c[1], c[2])
            pts = [corner(u0, v0), corner(u1, v0), corner(u1, v1), corner(u0, v1)]
            n = [0.0, 0.0, 0.0]
            n[axis] = float(sign)
            quads.append((part_id, pts, tuple(n), role))
    # Verify winding CCW outward once at build time
    for pid, pts, n, role in quads:
        ax, ay, az = pts[1][0]-pts[0][0], pts[1][1]-pts[0][1], pts[1][2]-pts[0][2]
        bx, by, bz = pts[2][0]-pts[0][0], pts[2][1]-pts[0][1], pts[2][2]-pts[0][2]
        cx, cy, cz = ay*bz - az*by, az*bx - ax*bz, ax*by - ay*bx
        assert cx*n[0] + cy*n[1] + cz*n[2] > 0, "winding CCW check failed"
    return quads


def raster_ellipsoid(vox_dict, center, radii, role):
    cx, cy, cz = center
    rx, ry, rz = radii
    for ix in range(int((cx - rx) / V) - 1, int((cx + rx) / V) + 2):
        for iy in range(int((cy - ry) / V) - 1, int((cy + ry) / V) + 2):
            for iz in range(int((cz - rz) / V) - 1, int((cz + rz) / V) + 2):
                px, py, pz = (ix + 0.5) * V, (iy + 0.5) * V, (iz + 0.5) * V
                if ((px - cx) / rx) ** 2 + ((py - cy) / ry) ** 2 + ((pz - cz) / rz) ** 2 <= 1.0:
                    vox_dict[(ix, iy, iz)] = role


def position_normal_fn(pid, part_vox):
    """Continuous position-only normal field -> consistent across greedy T-junctions and quad edges."""
    if pid in (P_BODY, P_HEAD):
        def fn(x, y, z, fn_face):
            eps = V
            def f(px, py, pz):
                if pid == P_BODY:
                    r, rz, zc = torso_rz(max(0.376, min(1.984, py)))
                else:
                    r, rz, zc = head_rx_at(py), head_rz_at(py), HEAD_ZC
                return (px / r) ** 2 + ((pz - zc) / rz) ** 2 - 1.0
            gx = f(x + eps, y, z) - f(x - eps, y, z)
            gy = f(x, y + eps, z) - f(x, y - eps, z)
            gz = f(x, y, z + eps) - f(x, y, z - eps)
            l = math.sqrt(gx*gx + gy*gy + gz*gz) or 1.0
            sx, sy, sz = gx/l, gy/l, gz/l
            vx = 0.85 * sx + 0.15 * fn_face[0]
            vy = 0.85 * sy + 0.15 * fn_face[1]
            vz = 0.85 * sz + 0.15 * fn_face[2]
            vl = math.sqrt(vx*vx + vy*vy + vz*vz) or 1.0
            return (vx/vl, vy/vl, vz/vl)
        return fn

    own = set(part_vox.keys())
    field = {}
    for (ix, iy, iz) in list(own):
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    c = (ix + dx, iy + dy, iz + dz)
                    if c in field:
                        continue
                    cx, cy, cz = c
                    gx = ((cx - 1, cy, cz) in own) - ((cx + 1, cy, cz) in own)
                    gy = ((cx, cy - 1, cz) in own) - ((cx, cy + 1, cz) in own)
                    gz = ((cx, cy, cz - 1) in own) - ((cx, cy, cz + 1) in own)
                    l = math.sqrt(gx*gx + gy*gy + gz*gz)
                    field[c] = (gx/l, gy/l, gz/l) if l > 0 else None

    def fn(x, y, z, fn_face):
        gx, gy, gz = x / V - 0.5, y / V - 0.5, z / V - 0.5
        ix, iy, iz = math.floor(gx), math.floor(gy), math.floor(gz)
        tx, ty, tz = gx - ix, gy - iy, gz - iz
        acc = [0.0, 0.0, 0.0]
        for dx in (0, 1):
            wx = tx if dx else 1.0 - tx
            for dy in (0, 1):
                wy = ty if dy else 1.0 - ty
                for dz in (0, 1):
                    wz = tz if dz else 1.0 - tz
                    w = wx * wy * wz
                    v = field.get((ix + dx, iy + dy, iz + dz))
                    if v is not None:
                        acc[0] += v[0] * w; acc[1] += v[1] * w; acc[2] += v[2] * w
        l = math.sqrt(acc[0]**2 + acc[1]**2 + acc[2]**2)
        if l < 1e-6:
            return fn_face
        sx, sy, sz = acc[0]/l, acc[1]/l, acc[2]/l
        vx = 0.8 * sx + 0.2 * fn_face[0]
        vy = 0.8 * sy + 0.2 * fn_face[1]
        vz = 0.8 * sz + 0.2 * fn_face[2]
        vl = math.sqrt(vx*vx + vy*vy + vz*vz) or 1.0
        return (vx/vl, vy/vl, vz/vl)
    return fn


def build_rows():
    # 1. Torso in 1/48 grid
    body_vox, head_hinge_base = {}, {}
    iy_min = int(0.36 / V)
    iy_max = int(1.99 / V)
    hinge_iy = int(round(Y_HINGE / V))  # 63
    for iy in range(iy_min, iy_max + 1):
        py = (iy + 0.5) * V
        if py < 0.36 or py > 1.985:
            continue
        r, _, _ = torso_rz(py)
        span = int((r + 0.15) / V) + 2
        for ix in range(-span, span + 1):
            for iz in range(-span, span + 1):
                px, pz = (ix + 0.5) * V, (iz + 0.5) * V
                if inside_torso(px, py, pz):
                    if iy < hinge_iy:
                        body_vox[(ix, iy, iz)] = R_SKIN
                    elif iz < 0 and iy == hinge_iy:
                        body_vox[(ix, iy, iz)] = R_SKIN  # 1-voxel back collar at neck

    # 2. Rounded oval Naiwa head on 1/48 voxel grid (round cheeks, smooth dome, no square corners).
    head_vox = {}
    for iy in range(62, int(1.925 / V) + 1):
        py = (iy + 0.5) * V
        if py > 1.915:
            continue
        rx, rz = head_rx_at(py), head_rz_at(py)
        span = int(math.ceil(rx / V)) + 1
        for ix in range(-span, span + 1):
            px = (ix + 0.5) * V
            for iz in range(-span, span + 1):
                pz = (iz + 0.5) * V - HEAD_ZC
                if (px / rx) ** 2 + (pz / rz) ** 2 <= 1.0:
                    head_vox[(ix, iy, iz)] = R_SKIN

    # 3. Arms: build local straight segments, then pose them in BELLY rest orientation and merge? No:
    # Keep local binary vertices for upper/forearm parts so runtime bone transforms map local directly.
    upper_local = make_local_upper()
    fore_local = make_local_fore()

    # 4. Legs in model rest coords (feet on y=0)
    legs = {}
    for side in (-1, 1):
        vox = {}
        max_iy = int(0.62 / V)
        for iy in range(0, max_iy + 1):
            rad = 0.082 + 0.034 * min(1.0, iy / (0.5 / V))
            for ix in range(int(-0.35 / V), int(0.35 / V) + 1):
                for iz in range(int(-0.35 / V), int(0.35 / V) + 1):
                    px = (ix + 0.5) * V - side * 0.235
                    pz = (iz + 0.5) * V
                    if px * px + pz * pz <= rad * rad:
                        vox[(ix, iy, iz)] = R_SKIN
        raster_ellipsoid(vox, (side * 0.235, 0.065, 0.055), (0.118, 0.068, 0.172), R_HAND)
        legs[P_LEGL if side < 0 else P_LEGR] = vox

    # 5. Crowns placed on rounded head dome / curved side surface
    snow_vox = {}
    raster_ellipsoid(snow_vox, (0.0, 1.895, HEAD_ZC), (0.155, 0.05, 0.155), R_SNOW)
    grass_vox = {}
    for bx, bz, lean in ((-3, 0, -1), (2, 0, 1), (0, -3, 0)):
        for h in range(10):
            grass_vox[(bx + (lean * h // 4), int(1.885 / V) + h, bz)] = R_GRASS
    leaf_vox = {}
    for side in (-1, 1):
        for dx in range(8):
            for dy in range(4):
                y_leaf = 1.67 + dy * V + dx * V * 0.45
                rx_l = head_rx_at(y_leaf)
                x_leaf = side * (rx_l - 0.015 + dx * V)
                leaf_vox[(int(math.floor(x_leaf / V)), int(math.floor(y_leaf / V)), int(math.floor(HEAD_ZC / V)))] = R_LEAF

    part_quads = {
        P_BODY: greedy_part_quads(P_BODY, body_vox, [set(head_vox.keys())]),
        P_HEAD: greedy_part_quads(P_HEAD, head_vox, [set(body_vox.keys())]),
        P_UARML: greedy_part_quads(P_UARML, upper_local, []),
        P_UARMR: greedy_part_quads(P_UARMR, upper_local, []),
        P_FARML: greedy_part_quads(P_FARML, fore_local, []),
        P_FARMR: greedy_part_quads(P_FARMR, fore_local, []),
        P_LEGL: greedy_part_quads(P_LEGL, legs[P_LEGL], [set(body_vox.keys())]),
        P_LEGR: greedy_part_quads(P_LEGR, legs[P_LEGR], [set(body_vox.keys())]),
        P_SNOW: greedy_part_quads(P_SNOW, snow_vox, []),
        P_GRASS: greedy_part_quads(P_GRASS, grass_vox, []),
        P_LEAF: greedy_part_quads(P_LEAF, leaf_vox, []),
    }

    local_vox_by_part = {
        P_BODY: body_vox, P_HEAD: head_vox,
        P_UARML: upper_local, P_UARMR: upper_local,
        P_FARML: fore_local, P_FARMR: fore_local,
        P_LEGL: legs[P_LEGL], P_LEGR: legs[P_LEGR],
        P_SNOW: snow_vox, P_GRASS: grass_vox, P_LEAF: leaf_vox,
    }
    norm_fns = {pid: position_normal_fn(pid, v) for pid, v in local_vox_by_part.items()}

    rows = []
    for pid, ql in part_quads.items():
        fn = norm_fns[pid]
        for _, pts, n, role in ql:
            verts = []
            for p in pts:
                vn = fn(p[0], p[1], p[2], n)
                verts.append([p[0], p[1], p[2], vn[0], vn[1], vn[2], float(role), 0.0, 0.0, 0.0])
            rows.append((pid, verts))
    # Curved face overlay lattice: one sub-quad per texel of the 24x27 face tile, mapped onto rounded head front.
    # Shared lattice vertices keep the curved surface watertight; UVs inset slightly to avoid texel bleed.
    FACE_TOP, FACE_BOT = 1.835, 1.375
    grid = []
    grid_n = []
    for j in range(TILE_H + 1):
        fy = FACE_TOP + (FACE_BOT - FACE_TOP) * (j / float(TILE_H))
        hw = min(0.232, max(0.09, head_rx_at(fy) - 0.025))
        row = []
        nrow = []
        rx, rz = head_rx_at(fy), head_rz_at(fy)
        for i in range(TILE_W + 1):
            fx = -hw + 2.0 * hw * (i / float(TILE_W))
            fz = head_front_z(fx, fy) + 0.028
            row.append((fx, fy, fz))
            nx, ny, nz = fx / (rx * rx), 0.0, (fz - HEAD_ZC - 0.028) / (rz * rz)
            nl = math.sqrt(nx*nx + ny*ny + nz*nz) or 1.0
            nrow.append((nx/nl, ny/nl, nz/nl))
        grid.append(row)
        grid_n.append(nrow)
    eps_uv = 0.06  # texel inset against filtering bleed
    for j in range(TILE_H):
        for i in range(TILE_W):
            qpts = [grid[j + 1][i], grid[j + 1][i + 1], grid[j][i + 1], grid[j][i]]
            ns = [grid_n[j + 1][i], grid_n[j + 1][i + 1], grid[j][i + 1], grid[j][i]]
            u0, u1 = i + eps_uv, i + 1.0 - eps_uv
            v0, v1 = j + eps_uv, j + 1.0 - eps_uv
            uvs = [(u0, v1), (u1, v1), (u1, v0), (u0, v0)]
            fq_verts = [[qpts[k][0], qpts[k][1], qpts[k][2], ns[k][0], ns[k][1], ns[k][2], 0.0, FACE_QUAD_FLAG, uvs[k][0], uvs[k][1]] for k in range(4)]
            # Verify winding CCW toward outward normal
            ax, ay, az = qpts[1][0]-qpts[0][0], qpts[1][1]-qpts[0][1], qpts[1][2]-qpts[0][2]
            bx, by, bz = qpts[2][0]-qpts[0][0], qpts[2][1]-qpts[0][1], qpts[2][2]-qpts[0][2]
            cx, cy, cz = ay*bz - az*by, az*bx - ax*bz, ax*by - ay*bx
            n = ns[0]
            if cx*n[0] + cy*n[1] + cz*n[2] < 0:
                fq_verts = [fq_verts[0], fq_verts[3], fq_verts[2], fq_verts[1]]
            rows.append((P_HEAD, fq_verts))
    rows.sort(key=lambda r: r[0])
    return rows, local_vox_by_part, head_vox


def build_smoke_points(local_vox_by_part, head_vox):
    """Uniform outer-surface sample points in part-local coords for real smoke particle emission."""
    mu_l, mf_l, _, _ = arm_bones(-1.0, 0.0, 0.0, 0.0)
    mu_r, mf_r, _, _ = arm_bones(1.0, 0.0, 0.0, 0.0)
    arm_rest_m = {P_UARML: mu_l, P_UARMR: mu_r, P_FARML: mf_l, P_FARMR: mf_r}
    candidates = []
    for pid in range(8):
        vox = local_vox_by_part[pid]
        own = set(vox.keys())
        for (ix, iy, iz) in own:
            for axis in (0, 1, 2):
                for sign in (-1, 1):
                    nb = [ix, iy, iz]
                    nb[axis] += sign
                    nb = tuple(nb)
                    if nb in own:
                        continue
                    if pid == P_BODY:
                        if nb in head_vox:
                            continue
                    if pid == P_HEAD and axis == 1 and sign < 0:
                        continue  # bottom face of head hidden inside shoulders
                    fx = (ix + 0.5) * V + (sign * 0.012 if axis == 0 else 0.0)
                    fy = (iy + 0.5) * V + (sign * 0.012 if axis == 1 else 0.0)
                    fz = (iz + 0.5) * V + (sign * 0.012 if axis == 2 else 0.0)
                    if pid == P_BODY:
                        if fy < 0.55 and any((fx - s * 0.235) ** 2 + fz ** 2 < 0.11 ** 2 for s in (-1, 1)):
                            continue  # hidden inside leg top
                        wx, wy, wz = fx, fy, fz
                    elif pid == P_HEAD:
                        if inside_torso(fx, max(0.38, fy - 0.03), fz):
                            continue
                        wx, wy, wz = fx, fy, fz
                    elif pid in arm_rest_m:
                        m = arm_rest_m[pid]
                        p4 = m @ np.array([fx, fy, fz, 1.0])
                        wx, wy, wz = float(p4[0]), float(p4[1]), float(p4[2])
                    else:  # legs 6,7
                        wx, wy, wz = fx, fy, fz
                        if wy > 0.38 and inside_torso(wx, wy, wz):
                            continue
                    if inside_torso(wx, wy, wz) and pid != P_BODY:
                        continue  # buried inside belly from outside view
                    candidates.append((pid, fx, fy, fz))
    # Interior volume points (~1 voxel inside shell) so smoke has volumetric thickness instead of hollow shells.
    for pid in range(8):
        vox = local_vox_by_part[pid]
        own = set(vox.keys())
        for (ix, iy, iz) in own:
            deep = True
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        if (ix + dx, iy + dy, iz + dz) not in own:
                            deep = False
                            break
                    if not deep:
                        break
                if not deep:
                    break
            if deep:
                candidates.append((pid, (ix + 0.5) * V, (iy + 0.5) * V, (iz + 0.5) * V))

    # Per-part decimation cell size: denser on thin limbs and head so every limb contour is clear in smoke.
    rng = np.random.default_rng(42)
    order = rng.permutation(len(candidates))
    d_surf = {P_BODY: 0.095, P_HEAD: 0.072, P_UARML: 0.055, P_UARMR: 0.055, P_FARML: 0.055, P_FARMR: 0.055, P_LEGL: 0.075, P_LEGR: 0.075}
    d_inner = {P_BODY: 0.20, P_HEAD: 0.15, P_UARML: 0.14, P_UARMR: 0.14, P_FARML: 0.14, P_FARMR: 0.14, P_LEGL: 0.13, P_LEGR: 0.13}
    occ_surf = {pid: set() for pid in range(8)}
    occ_inner = {pid: set() for pid in range(8)}
    surf_keys = set()
    # Separate surface vs interior candidates so interior decimation never steals surface cells.
    surf_count = sum(len(local_vox_by_part[p]) for p in range(8))
    pts = []
    for idx in order:
        pid, fx, fy, fz = candidates[int(idx)]
        # Determine whether point is on exposed shell or interior by checking local voxel exposure
        vox = local_vox_by_part[pid]
        ix, iy, iz = int(math.floor(fx / V)), int(math.floor(fy / V)), int(math.floor(fz / V))
        is_inner = all((ix+dx, iy+dy, iz+dz) in vox for dx in (-1,0,1) for dy in (-1,0,1) for dz in (-1,0,1)) and (ix, iy, iz) in vox and abs(fx - (ix+0.5)*V) < 1e-5 and abs(fy - (iy+0.5)*V) < 1e-5 and abs(fz - (iz+0.5)*V) < 1e-5
        d = d_inner[pid] if is_inner else d_surf[pid]
        occ = occ_inner[pid] if is_inner else occ_surf[pid]
        key = (int(math.floor(fx / d)), int(math.floor(fy / d)), int(math.floor(fz / d)))
        if key in occ:
            continue
        occ.add(key)
        pts.append((pid, fx, fy, fz))
    return pts


def palette_for_skin(skin):
    base_hex = SKIN_PALETTE.get(skin or "stone", SKIN_PALETTE["stone"])
    base = ((base_hex >> 16) & 255, (base_hex >> 8) & 255, base_hex & 255)
    warm = (250.0, 244.0, 214.0)
    cream = tuple(min(255.0, base[i] * 0.22 + warm[i] * 0.78) for i in range(3))
    if skin == "flowering_azalea_leaves":
        cream = tuple(min(255.0, base[i] * 0.22 + 255.0 * (1.0, 0.90, 0.95)[i] * 0.78) for i in range(3))
    hr = min(255.0, (base[0] * 0.30 + 82 * 0.52) * 1.08)
    hg = min(255.0, (base[1] * 0.30 + 80 * 0.52) * 1.08)
    hb = min(255.0, (base[2] * 0.30 + 58 * 0.52) * 1.08)
    return base, cream, (hr, hg, hb)


def write_outputs(rows, smoke_pts):
    make_atlas(make_face_tiles())
    with open(SMOKE_BIN_PATH, "wb") as f:
        f.write(b"NSP1")
        f.write(struct.pack("<i", len(smoke_pts)))
        for pid, x, y, z in smoke_pts:
            f.write(struct.pack("<i3f", pid, x, y, z))
    BIN_PATH.parent.mkdir(parents=True, exist_ok=True)
    qcount = len(rows)
    part_ids = np.array([r[0] for r in rows], dtype=np.int32)
    vdata = np.array([r[1] for r in rows], dtype=np.float32)
    with open(BIN_PATH, "wb") as f:
        f.write(b"NVX5")
        f.write(struct.pack("<i", qcount))
        f.write(part_ids.astype("<i4").tobytes())
        f.write(vdata.astype("<f4").tobytes())

    # Compute reference arm placements to print for verification
    for label, wh, wl, ga in [("belly", 0.0, 0.0, 0.0), ("head", 1.0, 0.0, 0.0), ("leap", 0.0, 1.0, 0.0)]:
        _, _, hp, ep = arm_bones(1.0, wh, wl, ga)
        print(f"Arm {label}: elbow=({ep[0]:.3f},{ep[1]:.3f},{ep[2]:.3f}) hand=({hp[0]:.3f},{hp[1]:.3f},{hp[2]:.3f})")

    bu = (BODY_TEXEL[0] + 0.5) / ATLAS
    bv = (BODY_TEXEL[1] + 0.5) / ATLAS
    spec = [
        "package dev.naiwadiversity.client;",
        "",
        "/** Generated by tools/voxel_gen.py. 1/48 HD voxel Naiwa constants. */",
        "public final class VoxelNaiwaSpec {",
        "    private VoxelNaiwaSpec() {}",
        f"    public static final float VOXEL = {V:.9f}f;",
        f"    public static final int SMOKE_POINT_COUNT = {len(smoke_pts)};",
        f"    public static final int ATLAS_SIZE = {ATLAS};",
        f"    public static final float BODY_U = {bu:.9f}f, BODY_V = {bv:.9f}f;",
        "    public static final float[] TILE_X = {32f, 64f, 96f, 128f};",
        "    public static final float[] TILE_Y = {0f, 0f, 0f, 0f};",
        f"    public static final int TILE_W = {TILE_W}, TILE_H = {TILE_H};",
        "    public static final float FACE_QUAD_FLAG = 2.0f;",
        f"    public static final float ARM_L1 = {ARM_L1}f, ARM_L2 = {ARM_L2}f;",
        f"    public static final float SHOULDER_X = {SHOULDER_R[0]}f, SHOULDER_Y = {SHOULDER_R[1]}f, SHOULDER_Z = {SHOULDER_R[2]}f;",
        "    /** Rows: 0 hBelly, 1 hHead, 2 hLeap, 3 hintBelly, 4 hintHead, 5 hintLeap (right side +X). */",
        "    public static final float[][] ARM_TARGETS = {",
    ]
    for row in arm_targets():
        spec.append("        {" + ", ".join(f"{float(v):.6f}f" for v in row) + "},")
    spec += [
        "    };",
        "    /** Part pivots for parts 0 BODY, 1 HEAD, 6,7 LEG hips, 8..10 crowns (arms use bone-local coords). */",
        "    public static final float[][] PART_PIVOTS = {",
        "        {0f, 0.62f, 0f}, {0f, " + f"{Y_HINGE}f, 0.02f" + "},",
        "        {0f, 0f, 0f}, {0f, 0f, 0f}, {0f, 0f, 0f}, {0f, 0f, 0f},",
        f"        {{-0.235f, 0.5f, 0f}}, {{0.235f, 0.5f, 0f}},",
        "        {0f, " + f"{Y_HINGE}f, 0.02f" + "}, {0f, " + f"{Y_HINGE}f, 0.02f" + "}, {0f, " + f"{Y_HINGE}f, 0.02f" + "},",
        "    };",
        "    /** Columns: t, bodyPitch, headPitch, amp, crouch, wHeadArms, wLeapArms, gather, faceMode. */",
        "    public static final float[][] KEYFRAMES = {",
    ]
    for row in KEYFRAMES:
        spec.append("        {" + ", ".join(f"{v:.4f}f" for v in row) + "},")
    spec += [
        "    };",
        "    /** Returns {baseR, baseG, baseB, bellyR, bellyG, bellyB, handR, handG, handB}. */",
        "    public static int[] palette(String skin) {",
        "        int base = baseColor(skin);",
        "        int br = base >> 16 & 255, bg = base >> 8 & 255, bb = base & 255;",
        "        int cr = Math.round(br * 0.22f + 250f * 0.78f), cg = Math.round(bg * 0.22f + 244f * 0.78f), cb = Math.round(bb * 0.22f + 214f * 0.78f);",
        "        if (\"flowering_azalea_leaves\".equals(skin)) {",
        "            cr = Math.round(br * 0.22f + 255f * 0.78f);",
        "            cg = Math.round(bg * 0.22f + 255f * 0.90f * 0.78f);",
        "            cb = Math.round(bb * 0.22f + 255f * 0.95f * 0.78f);",
        "        }",
        "        int hr = Math.min(255, Math.round((br * 0.30f + 82 * 0.52f) * 1.08f));",
        "        int hg = Math.min(255, Math.round((bg * 0.30f + 80 * 0.52f) * 1.08f));",
        "        int hb = Math.min(255, Math.round((bb * 0.30f + 58 * 0.52f) * 1.08f));",
        "        return new int[]{br, bg, bb, cr, cg, cb, hr, hg, hb};",
        "    }",
        "    public static int baseColor(String skin) {",
        f"        if (skin == null) return 0x{SKIN_PALETTE['stone']:06X};",
        "        return switch (skin) {",
    ]
    for k, v in SKIN_PALETTE.items():
        spec.append(f"            case \"{k}\" -> 0x{v:06X};")
    spec += [f"            default -> 0x{SKIN_PALETTE['stone']:06X};", "        };", "    }", "}", ""]
    SPEC_JAVA.write_text("\n".join(spec), encoding="utf-8")
    return qcount


if __name__ == "__main__":
    import time
    t0 = time.time()
    rows, local_vox_by_part, head_vox = build_rows()
    smoke_pts = build_smoke_points(local_vox_by_part, head_vox)
    qc = write_outputs(rows, smoke_pts)
    from collections import Counter
    print(f"HD 1/48 NVX5 model built in {time.time()-t0:.1f}s: greedy quads = {qc}, smoke sample points = {len(smoke_pts)}, per part =",
          dict(sorted(Counter(r[0] for r in rows).items())))
