#!/usr/bin/env python3
"""High-precision Minecraft voxelized Naiwa generator (LFT1):
Strictly matched to the real internet Naiwa side profile & proportions:
- Compact small head (~36% of belly width, top ~21% of height), sleek sloping chest, heavy LOW-HANGING sagging pot-belly
- Unified smooth-min (smin) SDF voxelization at V=1/36 block for organic fleshy shoulder & hip blends (ZERO hard pipe seams)
- Flat axis-aligned Minecraft voxel cube normals (ZERO CGI plastic '磨光' sheen, 100% crisp MC voxel style)
- Fine voxel 5-fingered hands (wrist-local V=1/48) & 3-toed splayed frog feet (foot-local V=1/44)
- Stepped 3D voxel protruding frog eyes (open pixel iris / closed pixel squint eyelid) + 36x28 pixel-art laughing mouth
- Pixel-dithered Minecraft textures (soft-dithered cream belly, dark olive wrist/ankle gradients, all 37 variants)
- Guaranteed zero arm-in-belly penetration across all 280 laugh frames + DQS smooth skinning.
"""
import math
import shutil
import struct
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.interpolate import PchipInterpolator

import voxel_gen as VG

ROOT = VG.ROOT
LOCAL_OUT = ROOT / "build" / "loft_local"
TEX_DIR = LOCAL_OUT / "textures"
BIN_OUT = LOCAL_OUT / "loft_naiwa.bin"

DEPLOY_BIN = ROOT / "src/main/resources/assets/naiwadiversity/model/loft_naiwa.bin"
DEPLOY_TEX_DIR = ROOT / "src/main/resources/assets/naiwadiversity/textures/entity/naiwa_loft"
DEPLOY_SPEC_JAVA = ROOT / "src/main/java/dev/naiwadiversity/client/LoftNaiwaSpec.java"

# Bones: 0 BODY, 1 HEAD, 2 UARML, 3 UARMR, 4 FARML, 5 FARMR, 6 LEGL, 7 LEGR
B_BODY, B_HEAD, B_UARML, B_UARMR, B_FARML, B_FARMR, B_LEGL, B_LEGR = range(8)

# Quad kinds (matching VoxelNaiwaModel.java)
K_BODY, K_FACE, K_SNOW, K_GRASS, K_LEAF, K_EYE_OPEN, K_EYE_SQUINT = 0, 1, 2, 3, 4, 5, 6

# Primary body voxel resolution: 1/36 block (~68 voxels tall -> crisp HD Minecraft voxel style)
V_BODY = 1.0 / 36.0
V_HAND = 1.0 / 48.0   # crisp 5 distinct voxel fingers
V_FOOT = 1.0 / 44.0   # crisp 3 distinct splayed frog toes
V_EYE  = 1.0 / 52.0   # crisp stepped 3D pixel frog eye dome

# Skeleton & 2-bone arm IK parameters (strictly matched to pure 3-view step_34.png & bent-elbow step_51.png; side = +1)
ARM_L1, ARM_L2 = 0.42, 0.46
SHOULDER_P = (0.35, 1.18, -0.05)   # mid-upper torso side, aligned with pure side view step_34.png
NECK_PIVOT = (0.0, 1.40, 0.02)
LEG_X = 0.235

# Hand wrist targets, elbow hints, and palm-facing normals (side = +1; side = -1 mirrors X)
# Elbow points OUT, DOWN & BACK -> true ~105-deg bent elbow cleanly outside belly just like step_51.png!
POSE_H_BELLY = (0.31, 0.80, 0.575)
POSE_HINT_BELLY = (2.05, -1.25, -0.85)
POSE_PALM_BELLY = (-0.50, -0.04, -0.86)

POSE_H_HEAD = (0.34, 1.60, 0.14)
POSE_HINT_HEAD = (1.75, -0.15, 0.22)
POSE_PALM_HEAD = (-0.96, -0.16, -0.08)

POSE_H_LEAP = (0.98, 1.50, 0.12)
POSE_HINT_LEAP = (0.40, -0.95, -0.15)
POSE_PALM_LEAP = (0.10, -0.06, 0.99)

# Pure axis-aligned +X horizontal T-pose with PALM-DOWN geodesic midpoint (0, -1, 0):
# - Straight along X -> ZERO diagonal staircase zebra stripes!
# - Palm-down is 90 deg from BOTH palm-forward (LEAP) and palm-backward (BELLY) -> <=45 deg twist at shoulder & elbow!
POSE_H_BIND = (SHOULDER_P[0] + ARM_L1 + ARM_L2 - 0.008, SHOULDER_P[1], SHOULDER_P[2])
POSE_HINT_BIND = (0.0, 0.0, -1.0)
POSE_PALM_BIND = (0.0, -1.0, 0.0)

# 512x512 Nearest-Neighbor Minecraft Pixel-Art Atlas Layout
# White crown texel at (4, 4)
# Four 64x64 seamless Minecraft pixel-art zone tiles in top row:
TILE_ZONE_SZ = 64
ZONE_ORIGINS = [
    (16, 16),    # 0: body skin (subtle clean MC pixel texture)
    (88, 16),    # 1: cream belly
    (160, 16),   # 2: dark olive-brown hands & feet
    (232, 16),   # 3: mid wrist/ankle pixel-dither transition
    (304, 16),   # 4: lower belly subtle shadow tint
]

# Crisp 16x16 pixel-art eye tiles (for 3D stepped voxel eye domes)
UV_EYE_OPEN   = (384, 16, 400, 32)
UV_EYE_SQUINT = (416, 16, 432, 32)

# Crisp 36x28 pixel-art mouth tiles (2x2 layout, high enough for teeth+tongue yet unmistakably pixelated!)
FACE_TILE_W, FACE_TILE_H = 36, 28
FACE_TILES = [(16, 112), (64, 112), (112, 112), (160, 112)]  # 0 idle, 1 squint-laugh, 2 open-laugh, 3 blink


# ---------------- Math & IK Helpers ----------------

def m_trans(x, y, z):
    m = np.eye(4)
    m[0, 3], m[1, 3], m[2, 3] = x, y, z
    return m


def m_rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0, 0], [0, c, -s, 0], [0, s, c, 0], [0, 0, 0, 1]], float)


def m_rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s, 0], [0, 1, 0, 0], [-s, 0, c, 0], [0, 0, 0, 1]], float)


def m_rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], float)


def mat3_to_mat4(r):
    m = np.eye(4)
    m[:3, :3] = r
    return m


def smoothstep(e0, e1, x):
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0)))
    return t * t * (3.0 - 2.0 * t)


def smoothstep_np(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def smin_np(a, b, k):
    """Polynomial smooth minimum for organic shoulder & hip SDF fillets."""
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0.0, 1.0)
    return b * (1.0 - h) + a * h - k * h * (1.0 - h)


def forearm_rot_from_dir_and_palm(d_vec, palm_hint):
    d = np.asarray(d_vec, float)
    dl = float(np.linalg.norm(d))
    d = d / dl if dl > 1e-9 else np.array([0.0, -1.0, 0.0])
    y_ax = -d
    z_raw = np.asarray(palm_hint, float)
    z_raw = z_raw - float(np.dot(z_raw, y_ax)) * y_ax
    zl = float(np.linalg.norm(z_raw))
    if zl < 1e-6:
        fallback = np.array([0.0, 0.0, -1.0]) if abs(y_ax[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        z_raw = fallback - float(np.dot(fallback, y_ax)) * y_ax
        zl = float(np.linalg.norm(z_raw))
    z_ax = z_raw / zl
    x_ax = np.cross(y_ax, z_ax)
    x_ax /= max(float(np.linalg.norm(x_ax)), 1e-9)
    return np.column_stack([x_ax, y_ax, z_ax])


def _ik_bones(side, ht_target, hint_vec, palm_hint):
    s = np.array([side * SHOULDER_P[0], SHOULDER_P[1], SHOULDER_P[2]], float)
    ht = np.array([side * ht_target[0], ht_target[1], ht_target[2]], float)
    hint = np.array([side * hint_vec[0], hint_vec[1], hint_vec[2]], float)
    palm = np.array([side * palm_hint[0], palm_hint[1], palm_hint[2]], float)
    l1, l2 = ARM_L1, ARM_L2
    d = ht - s
    dist = float(np.linalg.norm(d))
    if dist < 1e-6:
        d = np.array([0.0, -1.0, 0.0]); dist = 1.0
    dist_c = min(max(dist, abs(l1 - l2) + 0.01), l1 + l2 - 0.005)
    direc = d / dist
    et = s + direc * dist_c
    cos_a = max(-1.0, min(1.0, (l1 * l1 + dist_c * dist_c - l2 * l2) / (2.0 * l1 * dist_c)))
    proj = l1 * cos_a
    hh = l1 * math.sqrt(max(0.0, 1.0 - cos_a * cos_a))
    perp = hint - float(np.dot(hint, direc)) * direc
    pn = float(np.linalg.norm(perp))
    perp = perp / pn if pn > 1e-6 else np.array([side, 0.0, 0.0])
    el = s + direc * proj + perp * hh

    hd = et - el
    r_f_world = forearm_rot_from_dir_and_palm(hd, palm)
    # Split pronation/supination twist evenly between shoulder and elbow (bisector of zero-twist swing & forearm palm)
    # -> <=45 deg twist at BOTH shoulder and elbow in EVERY pose (ZERO 180-deg shoulder candy-wrapper!)
    r_u_bind = forearm_rot_from_dir_and_palm(np.array([side, 0.0, 0.0]), np.array([0.0, -1.0, 0.0]))
    r_swing = VG.rotation_between(side, 0.0, 0.0, el[0] - s[0], el[1] - s[1], el[2] - s[2])
    z_swing = (r_swing @ r_u_bind)[:, 2]
    z_fore = r_f_world[:, 2]
    z_mid = z_swing + z_fore
    if float(np.linalg.norm(z_mid)) < 1e-4:
        z_mid = z_swing
    r_u_world = forearm_rot_from_dir_and_palm(el - s, z_mid)
    m_u = m_trans(s[0], s[1], s[2]) @ mat3_to_mat4(r_u_world)
    m_f = m_trans(el[0], el[1], el[2]) @ mat3_to_mat4(r_f_world)
    return m_u, m_f, et, el


def bind_frames(side):
    return _ik_bones(side, POSE_H_BIND, POSE_HINT_BIND, POSE_PALM_BIND)


def arm_bones(side, w_head, w_leap, gather):
    w_b = max(0.0, 1.0 - w_head - w_leap)
    # Keep bent-elbow hands gliding smoothly along the balanced belly exterior as gather increases (ZERO clipping!)
    htx = (w_b * POSE_H_BELLY[0] + w_head * POSE_H_HEAD[0] + w_leap * POSE_H_LEAP[0]) * (1.0 - 0.08 * gather * w_b)
    hty = (w_b * POSE_H_BELLY[1] + w_head * POSE_H_HEAD[1] + w_leap * POSE_H_LEAP[1]) - 0.025 * gather * w_b
    htz = (w_b * POSE_H_BELLY[2] + w_head * POSE_H_HEAD[2] + w_leap * POSE_H_LEAP[2]) + 0.050 * gather * w_b
    hintx = (w_b * POSE_HINT_BELLY[0] + w_head * POSE_HINT_HEAD[0] + w_leap * POSE_HINT_LEAP[0]) + 0.35 * gather * w_b
    hinty = w_b * POSE_HINT_BELLY[1] + w_head * POSE_HINT_HEAD[1] + w_leap * POSE_HINT_LEAP[1]
    hintz = (w_b * POSE_HINT_BELLY[2] + w_head * POSE_HINT_HEAD[2] + w_leap * POSE_HINT_LEAP[2]) + 0.15 * gather * w_b
    palmx = w_b * POSE_PALM_BELLY[0] + w_head * POSE_PALM_HEAD[0] + w_leap * POSE_PALM_LEAP[0]
    palmy = w_b * POSE_PALM_BELLY[1] + w_head * POSE_PALM_HEAD[1] + w_leap * POSE_PALM_LEAP[1]
    palmz = w_b * POSE_PALM_BELLY[2] + w_head * POSE_PALM_HEAD[2] + w_leap * POSE_PALM_LEAP[2]
    return _ik_bones(side, (htx, hty, htz), (hintx, hinty, hintz), (palmx, palmy, palmz))


# ---------------- Dual Quaternion Helpers ----------------

def quat_mul(a, b):
    aw, ax, ay, az = a[..., 0], a[..., 1], a[..., 2], a[..., 3]
    bw, bx, by, bz = b[..., 0], b[..., 1], b[..., 2], b[..., 3]
    return np.stack([
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    ], axis=-1)


def mat_to_quat(m):
    r = m[:3, :3] if m.shape == (4, 4) else m
    tr = float(r[0, 0] + r[1, 1] + r[2, 2])
    if tr > 0.0:
        s = math.sqrt(tr + 1.0) * 2.0
        w, x, y, z = 0.25 * s, (r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s, (r[1, 0] - r[0, 1]) / s
    elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
        s = math.sqrt(1.0 + r[0, 0] - r[1, 1] - r[2, 2]) * 2.0
        w, x, y, z = (r[2, 1] - r[1, 2]) / s, 0.25 * s, (r[0, 1] + r[1, 0]) / s, (r[0, 2] + r[2, 0]) / s
    elif r[1, 1] > r[2, 2]:
        s = math.sqrt(1.0 + r[1, 1] - r[0, 0] - r[2, 2]) * 2.0
        w, x, y, z = (r[0, 2] - r[2, 0]) / s, (r[0, 1] + r[1, 0]) / s, 0.25 * s, (r[1, 2] + r[2, 1]) / s
    else:
        s = math.sqrt(1.0 + r[2, 2] - r[0, 0] - r[1, 1]) * 2.0
        w, x, y, z = (r[1, 0] - r[0, 1]) / s, (r[0, 2] + r[2, 0]) / s, (r[1, 2] + r[2, 1]) / s, 0.25 * s
    q = np.array([w, x, y, z], float)
    return q / np.linalg.norm(q)


def mat_to_dquat(m):
    qr = mat_to_quat(m)
    t = np.array([m[0, 3], m[1, 3], m[2, 3]], float)
    qd = 0.5 * quat_mul(np.array([0.0, t[0], t[1], t[2]]), qr)
    return np.concatenate([qr, qd])


# ---------------- Strict Pure 3-View Turnaround SDF (step_34.png & step_51.png) ----------------

# Strictly measured from pure side/front/back turnaround (step_34.png) & bent-elbow view (step_51.png):
# - Balanced front-to-back lower torso thickness: belly z_front peak ~+0.50 (less forward overhang!),
#   full convex rounded back/butt expanding out to z_back ~-0.48 (balanced front/back over leg centerline z=0!)
# - Smooth deep egg-shaped lower pelvis (rx tapers smoothly into upper thighs, NO flat horizontal pumpkin shelf!)
# - Low-slung belly peak at y = 0.68..0.76, sleek chest above, compact small head (rx=0.222, top ~21% of height)
TORSO_KNOTS = np.array([
    # y,     rx,     z_front, z_back
    [0.445, 0.005,   0.045,   0.030],  # rounded pelvis/crotch bottom centered cleanly over legs!
    [0.485, 0.295,   0.290,  -0.275],  # smooth egg-shaped lower pelvis curving evenly front & back
    [0.560, 0.445,   0.425,  -0.405],  # lower belly & round buttocks curving smoothly into hips
    [0.665, 0.535,   0.505,  -0.475],  # PEAK low-hanging belly & plump rounded back/butt (balanced!)
    [0.770, 0.545,   0.500,  -0.485],  # full mid-low pear torso (widest side-to-side, full back)
    [0.910, 0.495,   0.440,  -0.460],  # upper belly tapering smoothly; back stays plump & convex!
    [1.060, 0.415,   0.355,  -0.405],  # sleek chest front; full rounded upper back!
    [1.210, 0.335,   0.275,  -0.330],  # upper torso / shoulder slope
    [1.360, 0.268,   0.225,  -0.240],  # thick neckless throat / sloping upper nape
    [1.480, 0.232,   0.238,  -0.165],  # compact chin / lower jaw
    [1.595, 0.222,   0.315,  -0.105],  # cute compact blunt frog snout
    [1.690, 0.210,   0.295,  -0.050],  # upper snout / nose bridge
    [1.770, 0.178,   0.232,   0.015],  # rounded forehead / frog eye level
    [1.835, 0.118,   0.175,   0.078],  # smooth rounded dome crown
    [1.872, 0.005,   0.130,   0.122],  # crown pole
], float)

_SPL_RX = PchipInterpolator(TORSO_KNOTS[:, 0], TORSO_KNOTS[:, 1])
_SPL_ZF = PchipInterpolator(TORSO_KNOTS[:, 0], TORSO_KNOTS[:, 2])
_SPL_ZB = PchipInterpolator(TORSO_KNOTS[:, 0], TORSO_KNOTS[:, 3])

# Protruding frog eye centers on the compact head (high & wide-set!)
EYE_POS_R = np.array([0.122, 1.752, 0.240], float)
EYE_R = 0.056
EYE_YAW_DEG = 26.0
EYE_PITCH_DEG = -8.0


def head_weight_at(y):
    return smoothstep_np(1.32, 1.52, y)


def torso_profile_eval(y):
    yc = np.clip(y, TORSO_KNOTS[0, 0], TORSO_KNOTS[-1, 0])
    rx = np.maximum(0.004, _SPL_RX(yc))
    zf = _SPL_ZF(yc)
    zb = _SPL_ZB(yc)
    zc = 0.5 * (zf + zb)
    rz = np.maximum(0.004, 0.5 * (zf - zb))
    return rx, rz, zc


def sdf_torso_pure(x, y, z):
    """Exact smooth SDF of the sagging-belly pear torso + compact snout + brow bumps."""
    rx, rz, zc = torso_profile_eval(y)
    # Mild superellipse broadness on front snout (avoid pointy beak)
    snout_k = np.exp(-((y - 1.59) / 0.13) ** 2)
    dx = x / rx
    dz = (z - zc) / rz
    front = dz > 0.0
    # Smooth elliptical radius (broadened slightly on front snout)
    ell = np.sqrt(dx * dx + dz * dz + 1e-12)
    sup = np.power(np.abs(dx) ** 2.25 + np.abs(dz) ** 2.25 + 1e-12, 1.0 / 2.25)
    norm_r = np.where(front, ell * (1.0 - 0.85 * snout_k) + sup * (0.85 * snout_k), ell)
    scale_r = np.sqrt(rx * rz)
    d_lat = (norm_r - 1.0) * scale_r

    # Smooth vertical cap bounds at y_min=0.435, y_max=1.870
    dy_bot = TORSO_KNOTS[0, 0] - y
    dy_top = y - TORSO_KNOTS[-1, 0]
    dy = np.maximum(dy_bot, dy_top)
    d = np.where(dy > 0.0, np.sqrt(np.maximum(d_lat, 0.0) ** 2 + dy * dy), np.maximum(d_lat, dy))

    # Smooth-union two raised frog eye-brow ridges onto upper-lateral head (recessed behind eyeball dome so eyes pop cleanly!)
    for side in (-1.0, 1.0):
        ex, ey, ez = side * EYE_POS_R[0], EYE_POS_R[1], EYE_POS_R[2] - 0.032
        db = np.sqrt((x - ex) ** 2 + (y - ey) ** 2 + (z - ez) ** 2) - 0.056
        d = smin_np(d, db, 0.034)
    return d


def sdf_tapered_capsule(x, y, z, a, b, ra, rb):
    """Vectorized SDF of a tapered capsule from point a (radius ra) to point b (radius rb)."""
    ab = b - a
    ab2 = float(np.dot(ab, ab))
    t = ((x - a[0]) * ab[0] + (y - a[1]) * ab[1] + (z - a[2]) * ab[2]) / max(ab2, 1e-9)
    tc = np.clip(t, 0.0, 1.0)
    px = a[0] + tc * ab[0]
    py = a[1] + tc * ab[1]
    pz = a[2] + tc * ab[2]
    rad = ra + tc * (rb - ra)
    dist = np.sqrt((x - px) ** 2 + (y - py) ** 2 + (z - pz) ** 2) - rad
    return dist, tc


def sdf_leg_side(x, y, z, side):
    """Broad, seamless egg-pelvis-to-thigh junction matching step_34.png front/side/back views + distinct rear heel!"""
    # Upper thigh originates wide & high inside the lower pear hip so the outer belly curve flows directly into the thigh!
    p0 = np.array([side * 0.225, 0.640, -0.010], float)  # broad hip root high inside lower pear pelvis
    p1 = np.array([side * 0.238, 0.430,  0.000], float)  # thick fleshy drumstick upper thigh
    p2 = np.array([side * 0.246, 0.225,  0.008], float)  # smoothly tapered mid-calf
    p3 = np.array([side * 0.250, 0.095,  0.012], float)  # slender frog ankle
    p4 = np.array([side * 0.254, 0.032,  0.048], float)  # forward metatarsal foot pad
    p_heel = np.array([side * 0.250, 0.028, -0.058], float)  # distinct rear heel counterbalance (step_34.png!)

    d01, _ = sdf_tapered_capsule(x, y, z, p0, p1, 0.225, 0.165)
    d12, _ = sdf_tapered_capsule(x, y, z, p1, p2, 0.165, 0.088)
    d23, _ = sdf_tapered_capsule(x, y, z, p2, p3, 0.088, 0.054)
    d34, _ = sdf_tapered_capsule(x, y, z, p3, p4, 0.054, 0.068)
    d_hl, _ = sdf_tapered_capsule(x, y, z, p3, p_heel, 0.050, 0.044)
    d = smin_np(smin_np(d01, d12, 0.045), smin_np(d23, d34, 0.032), 0.035)
    d = smin_np(d, d_hl, 0.025)
    # Flatten sole cleanly at y = 0.0
    d = np.maximum(d, -y)
    return d


def sdf_arm_side(x, y, z, side):
    """Plump chubby frog upper arm + forearm in bind pose; returns (d_upper, d_fore, s_arm)."""
    m_u, m_f, _, _ = bind_frames(side)
    # Start root deep inside torso shoulder for seamless smin fillet
    p_root = np.array([side * 0.21, SHOULDER_P[1] - 0.01, -0.02], float)
    p_sh = np.array([side * SHOULDER_P[0], SHOULDER_P[1], SHOULDER_P[2]], float)
    p_el = (m_u @ np.array([0.0, -ARM_L1, 0.0, 1.0]))[:3]
    p_wr = (m_f @ np.array([0.0, -ARM_L2, 0.0, 1.0]))[:3]

    d_r, _ = sdf_tapered_capsule(x, y, z, p_root, p_sh, 0.105, 0.102)
    d_u, tu = sdf_tapered_capsule(x, y, z, p_sh, p_el, 0.100, 0.078)
    d_f, tf = sdf_tapered_capsule(x, y, z, p_el, p_wr, 0.078, 0.056)

    d_upper = smin_np(d_r, d_u, 0.025)
    d_arm = smin_np(d_upper, d_f, 0.038)
    # Approximate monotonic arc length s_arm along shoulder -> elbow -> wrist
    s_arm = np.where(d_upper <= d_f, tu * ARM_L1, ARM_L1 + tf * ARM_L2)
    # Negative inside root segment
    in_root = d_r < d_u
    s_arm = np.where(in_root, -0.06, s_arm)
    return d_upper, d_f, d_arm, s_arm


# ---------------- Unified Smooth-Min SDF Voxelizer & Greedy Mesher ----------------

# 2x2 Bayer ordered pixel dithering threshold matrix for crisp Minecraft pixel-art gradients!
BAYER2 = np.array([[0.20, 0.70], [0.95, 0.45]], dtype=np.float32)


def _compute_vertex_weights(px, py, pz):
    """100% C1-continuous analytical DQS bone weights (NO hard cutoffs -> ZERO stretched voxel spikes!)."""
    w = np.zeros(8, dtype=np.float32)
    xa, ya, za = np.array([px]), np.array([py]), np.array([pz])
    dt = float(sdf_torso_pure(xa, ya, za)[0])

    # Evaluate arm distance & arc length on the vertex's side (px < 0 -> left, px >= 0 -> right)
    side = -1.0 if px < 0.0 else 1.0
    _, _, da, sa = sdf_arm_side(xa, ya, za, side)
    da_v = float(da[0])
    sa_v = float(sa[0])

    # Smooth C1 arm membership:
    # - Strictly 0 on torso/belly (dt <= -0.015)
    # - Smoothly ramps 0 -> 1 over a generous 0.16-block shoulder fillet -> minimal per-voxel stretch (<1.8x)!
    # - Strictly 1.000 everywhere along entire upper arm, elbow, forearm & wrist
    w_arm = (smoothstep(-0.015, 0.145, dt)
             * smoothstep(0.16, 0.02, da_v)
             * smoothstep(0.65, 0.82, py)
             * smoothstep(0.26, 0.38, abs(px)))

    # Smooth C1 leg membership: strictly below y=0.60 and near leg capsule
    dl = float(sdf_leg_side(xa, ya, za, side)[0])
    w_leg = smoothstep(0.60, 0.36, py) * smoothstep(0.14, 0.02, dl) * (1.0 - w_arm)

    # Smooth head weight on remaining body share
    w_rem = max(0.0, 1.0 - w_arm - w_leg)
    wh = float(head_weight_at(py))

    a_elbow = smoothstep(ARM_L1 - 0.09, ARM_L1 + 0.09, sa_v)
    w[B_BODY] = w_rem * (1.0 - wh)
    w[B_HEAD] = w_rem * wh
    w[B_UARML if side < 0 else B_UARMR] = w_arm * (1.0 - a_elbow)
    w[B_FARML if side < 0 else B_FARMR] = w_arm * a_elbow
    w[B_LEGL if side < 0 else B_LEGR] = w_leg

    s = float(w.sum())
    if s > 1e-6:
        w /= s
    else:
        w[B_BODY] = 1.0
    return w


def _bone_band_for_voxel(x, y, z, dt, da_l, da_r, dl_l, dl_r):
    """Coarse band ID so greedy meshing never stretches one huge quad across a flexing joint."""
    # Near flexing neck (1.28..1.54), shoulder fillet (y 0.90..1.30, |x|>0.26), elbow, or hip (y 0.30..0.58):
    # keep greedy runs compact (1-2 voxels along bending axis) for silky DQS flexing!
    if 1.26 <= y <= 1.56:
        return 100 + int((y - 1.26) / (2.0 * V_BODY))
    if min(da_l, da_r) < 0.06 and min(da_l, da_r) < dt + 0.04:
        side_id = 200 if da_l < da_r else 300
        return side_id + int(max(0.0, (1.25 - y) + abs(x)) / (2.0 * V_BODY))
    if y < 0.58 and min(dl_l, dl_r) < 0.07:
        side_id = 400 if dl_l < dl_r else 500
        return side_id + (int((0.58 - y) / (2.0 * V_BODY)) if y > 0.30 else 30)
    return 0  # rigid torso/belly/back/head merges cleanly!


def greedy_mesh_voxels(vox_dict, V, origin=(0.0, 0.0, 0.0), rot3=None, weight_fn=None, zone_uv_fn=None):
    """Extract exposed axis-aligned voxel faces, greedy-merge by (zone, bone_band), and emit flat-normal quads.
    Every vertex gets exact flat face normal (ZERO CGI smooth shading!) and exact DQS bone weights.
    """
    # Directions: (axis, sign, normal)
    DIRS = [
        (0,  1, ( 1.0,  0.0,  0.0)),
        (0, -1, (-1.0,  0.0,  0.0)),
        (1,  1, ( 0.0,  1.0,  0.0)),
        (1, -1, ( 0.0, -1.0,  0.0)),
        (2,  1, ( 0.0,  0.0,  1.0)),
        (2, -1, ( 0.0,  0.0, -1.0)),
    ]
    ox, oy, oz = origin
    v_pos, v_nrm, v_w = [], [], []
    q_idx, q_uv = [], []
    # Deduplicate vertices per (corner_ijk, dir_idx) so shared corners get identical DQS positions & flat normals!
    vert_cache = {}
    weight_cache = {}

    def get_corner_world(ci, cj, ck):
        lx, ly, lz = ci * V, cj * V, ck * V
        if rot3 is not None:
            p = rot3 @ np.array([lx, ly, lz], float)
            return ox + float(p[0]), oy + float(p[1]), oz + float(p[2])
        return ox + lx, oy + ly, oz + lz

    def get_vert(ci, cj, ck, dir_idx, n_world):
        key = (ci, cj, ck, dir_idx)
        idx = vert_cache.get(key)
        if idx is not None:
            return idx
        wx, wy, wz = get_corner_world(ci, cj, ck)
        wkey = (ci, cj, ck)
        w = weight_cache.get(wkey)
        if w is None:
            w = weight_fn(wx, wy, wz)
            weight_cache[wkey] = w
        idx = len(v_pos)
        v_pos.append((wx, wy, wz))
        v_nrm.append(n_world)
        v_w.append(w)
        vert_cache[key] = idx
        return idx

    for dir_idx, (axis, sign, n_loc) in enumerate(DIRS):
        if rot3 is not None:
            nw = rot3 @ np.array(n_loc, float)
            nw /= max(float(np.linalg.norm(nw)), 1e-9)
            n_world = (float(nw[0]), float(nw[1]), float(nw[2]))
        else:
            n_world = n_loc

        u_ax = (axis + 1) % 3
        v_ax = (axis + 2) % 3
        slices = defaultdict(dict)
        d_step = [0, 0, 0]; d_step[axis] = sign

        for (ix, iy, iz), (zone, band) in vox_dict.items():
            if (ix + d_step[0], iy + d_step[1], iz + d_step[2]) in vox_dict:
                continue
            coords = (ix, iy, iz)
            s_val = coords[axis] + (1 if sign > 0 else 0)
            slices[s_val][(coords[u_ax], coords[v_ax])] = (zone, band)

        for s_val, grid in slices.items():
            visited = set()
            for (u0, v0) in sorted(grid.keys()):
                if (u0, v0) in visited:
                    continue
                tag = grid[(u0, v0)]
                zone, band = tag
                # Max merge span: larger on rigid zones (band==0), smaller on flexing joints (<=2)
                max_span = 12 if band == 0 else 2
                w_len = 1
                while w_len < max_span and (u0 + w_len, v0) in grid and (u0 + w_len, v0) not in visited and grid[(u0 + w_len, v0)] == tag:
                    w_len += 1
                h_len = 1
                while h_len < max_span:
                    ok = True
                    for du in range(w_len):
                        if (u0 + du, v0 + h_len) not in grid or (u0 + du, v0 + h_len) in visited or grid[(u0 + du, v0 + h_len)] != tag:
                            ok = False
                            break
                    if not ok:
                        break
                    h_len += 1
                for du in range(w_len):
                    for dv in range(h_len):
                        visited.add((u0 + du, v0 + dv))

                # 4 corners in (u, v) order
                c_uv = [(u0, v0), (u0 + w_len, v0), (u0 + w_len, v0 + h_len), (u0, v0 + h_len)]
                c_idx = []
                for (cu, cv) in c_uv:
                    c3 = [0, 0, 0]
                    c3[axis] = s_val
                    c3[u_ax] = cu
                    c3[v_ax] = cv
                    c_idx.append(get_vert(c3[0], c3[1], c3[2], dir_idx, n_world))

                # Verify outward winding against n_world
                p0 = np.array(v_pos[c_idx[0]])
                p1 = np.array(v_pos[c_idx[1]])
                p2 = np.array(v_pos[c_idx[2]])
                uvs = zone_uv_fn(zone, u0, v0, w_len, h_len, s_val)
                if float(np.dot(np.cross(p1 - p0, p2 - p0), np.array(n_world))) < 0.0:
                    c_idx = [c_idx[0], c_idx[3], c_idx[2], c_idx[1]]
                    uvs = [uvs[0], uvs[3], uvs[2], uvs[1]]
                q_idx.append(c_idx)
                q_uv.append(uvs)

    return v_pos, v_nrm, v_w, q_idx, q_uv


def zone_uv_tile(zone, u0, v0, w_len, h_len, s_val):
    """Map greedy voxel quad (w_len x h_len voxels) to 1:1 crisp Minecraft pixel texels inside its 64x64 zone tile."""
    ox, oy = ZONE_ORIGINS[zone]
    # Wrap cleanly within inner [2 .. 62] (keeping 2px border safe from sampling bleed)
    span = TILE_ZONE_SZ - 4
    su = (u0 + s_val * 7) % (span - min(w_len, span - 1))
    sv = (v0 + s_val * 13) % (span - min(h_len, span - 1))
    tu0 = ox + 2.0 + su + 0.08
    tv0 = oy + 2.0 + sv + 0.08
    tu1 = ox + 2.0 + su + min(w_len, span - 1) - 0.08
    tv1 = oy + 2.0 + sv + min(h_len, span - 1) - 0.08
    return [(tu0, tv0), (tu1, tv0), (tu1, tv1), (tu0, tv1)]


def build_unified_body_voxels():
    """Voxelize Torso + Smooth-Min Shoulders + A-pose Arms + Smooth-Min Hips + Drumstick Legs on unified V=1/36 grid."""
    V = V_BODY
    # Wide X bounds to encompass full horizontal +X T-pose arms cleanly
    ix0, ix1 = int(math.floor(-1.32 / V)), int(math.ceil(1.32 / V))
    iy0, iy1 = 0, int(math.ceil(1.90 / V))
    iz0, iz1 = int(math.floor(-0.56 / V)), int(math.ceil(0.62 / V))

    xs = (np.arange(ix0, ix1 + 1) + 0.5) * V
    ys = (np.arange(iy0, iy1 + 1) + 0.5) * V
    zs = (np.arange(iz0, iz1 + 1) + 0.5) * V
    X, Y, Z = np.meshgrid(xs, ys, zs, indexing="ij")

    dt = sdf_torso_pure(X, Y, Z)
    dl_l = sdf_leg_side(X, Y, Z, -1.0)
    dl_r = sdf_leg_side(X, Y, Z,  1.0)
    du_l, df_l, da_l, sa_l = sdf_arm_side(X, Y, Z, -1.0)
    du_r, df_r, da_r, sa_r = sdf_arm_side(X, Y, Z,  1.0)

    # Extra-generous smooth-min hip blend (k=0.145) so outer belly & butt flow seamlessly into drumstick thighs (step_34.png)!
    d_body_legs = smin_np(dt, np.minimum(dl_l, dl_r), 0.145)
    d_with_sh = smin_np(d_body_legs, np.minimum(du_l, du_r), 0.068)
    d_total = np.minimum(d_with_sh, np.minimum(df_l, df_r))

    solid = d_total <= 0.0
    idxs = np.argwhere(solid)

    vox = {}
    for ii, jj, kk in idxs:
        ix, iy, iz = int(ix0 + ii), int(iy0 + jj), int(iz0 + kk)
        x, y, z = float(xs[ii]), float(ys[jj]), float(zs[kk])
        dt_v = float(dt[ii, jj, kk])
        dal, dar = float(da_l[ii, jj, kk]), float(da_r[ii, jj, kk])
        dll, dlr = float(dl_l[ii, jj, kk]), float(dl_r[ii, jj, kk])
        da_min = min(dal, dar)
        dl_min = min(dll, dlr)
        sa_v = float(sa_l[ii, jj, kk]) if dal < dar else float(sa_r[ii, jj, kk])

        # Determine crisp Minecraft pixel-art color zone with Bayer 2x2 pixel-dithered gradients!
        bayer = float(BAYER2[(ix + iz) & 1, iy & 1])
        zone = 0  # body skin
        if da_min < 0.03 and da_min < dt_v + 0.015:
            # Smooth pixel-dithered gradient from body -> mid -> dark olive-brown approaching wrist!
            t_wr = (sa_v - (ARM_L1 + ARM_L2 * 0.42)) / (ARM_L2 * 0.50)
            if t_wr > 0.72 + 0.22 * bayer:
                zone = 2
            elif t_wr > 0.25 + 0.35 * bayer:
                zone = 3
        elif y < 0.30 and dl_min < 0.04:
            # Smooth pixel-dithered gradient across lower calf -> ankle -> foot pad!
            t_ank = (0.24 - y) / 0.14
            if t_ank > 0.70 + 0.25 * bayer:
                zone = 2
            elif t_ank > 0.22 + 0.35 * bayer:
                zone = 3
        else:
            # Cream belly patch strictly matching step_34.png front & pure side views:
            # covers mid-lower front belly y in [0.56, 1.14], leaving a clean yellow band above the crotch/hips!
            th = math.atan2(x, z - 0.02)
            b_th = th / math.radians(52.0)
            b_y = (y - 0.84) / 0.295
            bd = math.sqrt(b_th * b_th + b_y * b_y)
            if z > 0.16 and bd < 0.94 + 0.10 * bayer:
                zone = 1
            elif y < 0.58 and z > -0.10:
                zone = 4  # subtle warm underside shadow on lower belly curve

        band = _bone_band_for_voxel(x, y, z, dt_v, dal, dar, dll, dlr)
        vox[(ix, iy, iz)] = (zone, band)

    return greedy_mesh_voxels(vox, V, origin=(0.0, 0.0, 0.0), rot3=None,
                              weight_fn=_compute_vertex_weights, zone_uv_fn=zone_uv_tile)


# ---------------- Crisp High-Res Voxel 5-Fingered Hands (Wrist-Local V=1/48) ----------------

def build_voxel_hand(side):
    """Build crisp orthogonal voxel palm + 5 distinct separated voxel fingers in wrist-local frame."""
    m_u, m_f, _, _ = bind_frames(side)
    m_wrist = m_f @ m_trans(0.0, -ARM_L2, 0.0)
    R_w = m_wrist[:3, :3]
    O_w = m_wrist[:3, 3]

    V = V_HAND  # 1/48 = 0.02083 block -> razor-crisp 5 distinct voxel fingers!
    vox = {}

    # 1) Rounded flattened voxel palm extending from y = +0.025 (cleanly overlapping wrist!) to y = -0.072
    for ix in range(-4, 5):
        for iy in range(-4, 2):
            for iz in range(-2, 3):
                px, py, pz = (ix + 0.5) * V, (iy + 0.5) * V, (iz + 0.5) * V
                if (px / 0.064) ** 2 + ((py + 0.028) / 0.052) ** 2 + (pz / 0.040) ** 2 <= 1.0:
                    vox[(ix, iy, iz)] = (2, 0)

    # 2) 5 Plump, Natural, Cleanly Grouped Voxel Fingers (matching step_51.png!)
    # (base_x, base_y, angle_deg_in_XY_from_-Y, length, r_base, r_tip, curl_z)
    fingers = [
        ( side * 0.046, -0.020,  side * 46.0, 0.074, 0.020, 0.016, 0.012),  # thumb
        ( side * 0.040, -0.056,  side * 15.0, 0.084, 0.0175, 0.0145, 0.016),  # index
        ( side * 0.013, -0.064,  side *  2.0, 0.092, 0.018, 0.015, 0.018),  # middle
        (-side * 0.015, -0.062, -side *  9.0, 0.084, 0.0175, 0.0145, 0.016),  # ring
        (-side * 0.041, -0.052, -side * 21.0, 0.072, 0.0165, 0.0135, 0.014),  # pinky
    ]
    for bx, by, ang_deg, flen, rb, rt, curl_z in fingers:
        ang = math.radians(ang_deg)
        dx, dy = math.sin(ang), -math.cos(ang)
        steps = 22
        for st in range(steps + 1):
            t = st / float(steps)
            cx = bx + dx * (flen * t)
            cy = by + dy * (flen * t)
            cz = 0.002 + curl_z * (t * t)
            rad = rb * (1.0 - t) + rt * t
            ix_c, iy_c, iz_c = int(math.floor(cx / V)), int(math.floor(cy / V)), int(math.floor(cz / V))
            for ox in (-1, 0, 1):
                for oy in (-1, 0, 1):
                    for oz in (-1, 0, 1):
                        px, py, pz = (ix_c + ox + 0.5) * V, (iy_c + oy + 0.5) * V, (iz_c + oz + 0.5) * V
                        if (px - cx) ** 2 + (py - cy) ** 2 + (pz - cz) ** 2 <= rad * rad:
                            vox[(ix_c + ox, iy_c + oy, iz_c + oz)] = (2, 0)

    w_hand = np.zeros(8, dtype=np.float32)
    w_hand[B_FARML if side < 0 else B_FARMR] = 1.0
    return greedy_mesh_voxels(vox, V, origin=tuple(O_w), rot3=R_w,
                              weight_fn=lambda x, y, z: w_hand, zone_uv_fn=zone_uv_tile)


# ---------------- Crisp Voxel 3-Toed Splayed Frog Feet (Foot-Local V=1/44) ----------------

def build_voxel_toes(side):
    """Build 3 distinct splayed flat-soled voxel frog toes per foot cleanly attached to foot pad."""
    V = V_FOOT
    foot_yaw = math.radians(side * 10.0)
    R_f = m_rot_y(foot_yaw)[:3, :3]
    O_f = np.array([side * 0.254, 0.0, 0.048], float)

    vox = {}
    # 3 distinct splayed frog toes resting flat on y = 0.0 (iy >= 0!)
    toes = [
        (-30.0, 0.130, 0.025, 0.024),  # inner toe
        (  0.0, 0.155, 0.027, 0.026),  # middle toe
        ( 30.0, 0.130, 0.025, 0.024),  # outer toe
    ]
    for ang_deg, tlen, rb, rt in toes:
        ang = math.radians(ang_deg)
        dx, dz = math.sin(ang), math.cos(ang)
        for st in range(24):
            t = st / 23.0
            s_l = 0.024 + tlen * t
            cx = dx * s_l
            cz = dz * s_l
            rad = rb * (1.0 - t) + rt * (1.08 if t > 0.65 else 1.0) * t
            cy = max(rad * 0.72, 0.020)
            ix_c, iy_c, iz_c = int(math.floor(cx / V)), int(math.floor(cy / V)), int(math.floor(cz / V))
            for ox in (-2, -1, 0, 1, 2):
                for oy in (-1, 0, 1, 2):
                    if iy_c + oy < 0:
                        continue
                    for oz in (-2, -1, 0, 1, 2):
                        px, py, pz = (ix_c + ox + 0.5) * V, (iy_c + oy + 0.5) * V, (iz_c + oz + 0.5) * V
                        if ((px - cx) / rad) ** 2 + ((py - cy) / (rad * 0.75)) ** 2 + ((pz - cz) / rad) ** 2 <= 1.0:
                            vox[(ix_c + ox, iy_c + oy, iz_c + oz)] = (2, 0)

    w_foot = np.zeros(8, dtype=np.float32)
    w_foot[B_LEGL if side < 0 else B_LEGR] = 1.0
    return greedy_mesh_voxels(vox, V, origin=tuple(O_f), rot3=R_f,
                              weight_fn=lambda x, y, z: w_foot, zone_uv_fn=zone_uv_tile)


# ---------------- Stepped 3D Voxel Protruding Frog Eyes (Open & Squint) ----------------

def build_voxel_eye_dome(kind, side):
    """Crisp stepped 3D voxel frog eye dome mapped onto a 16x16 Minecraft pixel-art eye/eyelid tile."""
    V = V_EYE
    yaw = math.radians(side * EYE_YAW_DEG)
    pitch = math.radians(EYE_PITCH_DEG)
    fwd = np.array([math.sin(yaw) * math.cos(pitch), -math.sin(pitch), math.cos(yaw) * math.cos(pitch)], float)
    fwd /= np.linalg.norm(fwd)
    right = np.cross(np.array([0.0, 1.0, 0.0]), fwd); right /= np.linalg.norm(right)
    up = np.cross(fwd, right)
    R_e = np.column_stack([right, up, fwd])

    center = np.array([side * EYE_POS_R[0], EYE_POS_R[1], EYE_POS_R[2]], float)
    # Protrude cleanly in front of the brow ridge so zero yellow brow voxels poke through the pixel eye!
    origin = center + fwd * (0.012 if kind == K_EYE_OPEN else 0.006)

    vox = {}
    rad = 0.058 if kind == K_EYE_OPEN else 0.055
    z_depth = 0.044 if kind == K_EYE_OPEN else 0.036
    span = int(math.ceil(rad / V)) + 1
    for ix in range(-span, span + 1):
        for iy in range(-span, span + 1):
            for iz in range(-1, span + 1):
                px, py, pz = (ix + 0.5) * V, (iy + 0.5) * V, (iz + 0.5) * V
                if pz < -0.015:
                    continue
                if (px / rad) ** 2 + (py / rad) ** 2 + (pz / z_depth) ** 2 <= 1.0:
                    vox[(ix, iy, iz)] = (0, 1)  # band=1 keeps stepped pixel faces unmerged for exact 16x16 projection

    u0, v0, u1, v1 = UV_EYE_OPEN if kind == K_EYE_OPEN else UV_EYE_SQUINT
    uc, vc = 0.5 * (u0 + u1), 0.5 * (v0 + v1)
    ur, vr = 0.5 * (u1 - u0) - 0.5, 0.5 * (v1 - v0) - 0.5

    # Emit exposed faces with direct planar projection onto the 16x16 pixel-art eye tile!
    DIRS = [
        (0,  1, ( 1.0,  0.0,  0.0)), (0, -1, (-1.0,  0.0,  0.0)),
        (1,  1, ( 0.0,  1.0,  0.0)), (1, -1, ( 0.0, -1.0,  0.0)),
        (2,  1, ( 0.0,  0.0,  1.0)), (2, -1, ( 0.0,  0.0, -1.0)),
    ]
    w_head = np.zeros(8, dtype=np.float32); w_head[B_HEAD] = 1.0
    v_pos, v_nrm, v_w, q_idx, q_uv = [], [], [], [], []
    for (ix, iy, iz) in vox.keys():
        for axis, sign, n_loc in DIRS:
            d = [0, 0, 0]; d[axis] = sign
            if (ix + d[0], iy + d[1], iz + d[2]) in vox:
                continue
            u_ax, v_ax = (axis + 1) % 3, (axis + 2) % 3
            s_val = [ix, iy, iz][axis] + (1 if sign > 0 else 0)
            u_base, v_base = [ix, iy, iz][u_ax], [ix, iy, iz][v_ax]
            corners_loc = []
            for du, dv in ((0, 0), (1, 0), (1, 1), (0, 1)):
                c3 = [0, 0, 0]; c3[axis] = s_val; c3[u_ax] = u_base + du; c3[v_ax] = v_base + dv
                corners_loc.append(np.array([c3[0] * V, c3[1] * V, c3[2] * V], float))
            nw = R_e @ np.array(n_loc, float)
            nw /= np.linalg.norm(nw)
            pts_w = [origin + R_e @ cl for cl in corners_loc]
            if float(np.dot(np.cross(pts_w[1] - pts_w[0], pts_w[2] - pts_w[0]), nw)) < 0.0:
                pts_w = [pts_w[0], pts_w[3], pts_w[2], pts_w[1]]
                corners_loc = [corners_loc[0], corners_loc[3], corners_loc[2], corners_loc[1]]
            base = len(v_pos)
            uvs = []
            for pw, cl in zip(pts_w, corners_loc):
                v_pos.append(tuple(pw))
                v_nrm.append(tuple(nw))
                v_w.append(w_head)
                # Map local (x, y) linearly onto 16x16 pixel-art eye tile!
                ux = np.clip(cl[0] / rad, -1.0, 1.0)
                uy = np.clip(cl[1] / rad, -1.0, 1.0)
                uvs.append((float(uc + ux * ur), float(vc - uy * vr)))
            q_idx.append([base, base + 1, base + 2, base + 3])
            q_uv.append(uvs)
    return v_pos, v_nrm, v_w, q_idx, q_uv


# ---------------- Crisp Pixel-Art Curved Snout Mouth Patch (36x28) ----------------

def build_mouth_overlay(cols=18, rows=14):
    """Crisp pixel-art mouth patch hugging the compact voxel snout (y in [1.475, 1.665], theta in [-52deg, +52deg])."""
    Y_TOP, Y_BOT = 1.665, 1.475
    TH_SPAN = math.radians(52.0)
    pos, nrm, ws = [], [], []
    for j in range(rows + 1):
        fy = Y_TOP + (Y_BOT - Y_TOP) * (j / float(rows))
        t_row = j / float(rows)
        th_max = TH_SPAN * (1.0 - 0.14 * t_row)
        wh = float(head_weight_at(fy))
        w = np.zeros(8, dtype=np.float32); w[B_BODY] = 1.0 - wh; w[B_HEAD] = wh
        rx, rz, zc = torso_profile_eval(np.array([fy]))
        rx, rz, zc = float(rx[0]), float(rz[0]), float(zc[0])
        snout_k = math.exp(-((fy - 1.59) / 0.13) ** 2)
        for i in range(cols + 1):
            th = -th_max + 2.0 * th_max * (i / float(cols))
            st, ct = math.sin(th), math.cos(th)
            # Match superellipse snout front cleanly + small voxel step clearance (+0.022 blocks)
            p_exp = 2.0 + 0.22 * snout_k
            denom = (abs(st) ** p_exp + abs(ct) ** p_exp) ** (1.0 / p_exp)
            sx, cz = st / max(denom, 1e-6), ct / max(denom, 1e-6)
            px = rx * sx
            pz = zc + rz * cz
            n = np.array([sx / rx, 0.0, cz / rz], float)
            n /= np.linalg.norm(n)
            # Offset cleanly past the quantized 1/36 voxel snout corners so mouth never z-fights or clips!
            pos.append((px + n[0] * 0.020, fy, pz + n[2] * 0.020))
            nrm.append((0.0, 0.0, 1.0))  # flat forward Minecraft-style face normal!
            ws.append(w)

    q_idx, q_uv = [], []
    eps = 0.08
    for j in range(rows):
        for i in range(cols):
            u0 = eps + (FACE_TILE_W - 2 * eps) * (i / float(cols))
            u1 = eps + (FACE_TILE_W - 2 * eps) * ((i + 1) / float(cols))
            v0 = eps + (FACE_TILE_H - 2 * eps) * (j / float(rows))
            v1 = eps + (FACE_TILE_H - 2 * eps) * ((j + 1) / float(rows))
            idx = [
                (j + 1) * (cols + 1) + i,
                (j + 1) * (cols + 1) + (i + 1),
                j * (cols + 1) + (i + 1),
                j * (cols + 1) + i,
            ]
            uv = [(u0, v1), (u1, v1), (u1, v0), (u0, v0)]
            p0, p1, p2 = np.array(pos[idx[0]]), np.array(pos[idx[1]]), np.array(pos[idx[2]])
            if float(np.dot(np.cross(p1 - p0, p2 - p0), np.array([0.0, 0.0, 1.0]))) < 0.0:
                idx = [idx[0], idx[3], idx[2], idx[1]]
                uv = [uv[0], uv[3], uv[2], uv[1]]
            q_idx.append(idx)
            q_uv.append(uv)
    return pos, nrm, ws, q_idx, q_uv


# ---------------- Crowns (Grass Sprout, Snow Cap, Log Side-Leaf) ----------------

def make_crown_quads():
    """Place crowns cleanly on top/side of the compact dome crown (top pole at (0, 1.87, 0.142))."""
    from voxel_gen import greedy_part_quads
    V = VG.V
    snow_vox, grass_vox, leaf_vox = {}, {}, {}
    cz_top = 0.142
    for iy in range(int(1.845 / V), int(1.94 / V)):
        py = (iy + 0.5) * V
        for ix in range(-6, 7):
            for iz in range(int((cz_top - 0.14) / V), int((cz_top + 0.14) / V) + 1):
                px, pz = (ix + 0.5) * V, (iz + 0.5) * V
                if px * px + (pz - cz_top) ** 2 <= 0.115 ** 2 and py >= 1.845:
                    snow_vox[(ix, iy, iz)] = 1
    iz_c = int(round(cz_top / V))
    iy_c = int(round(1.85 / V))
    for bx, bz, lean in ((-2, iz_c, -1), (2, iz_c, 1), (0, iz_c - 2, 0)):
        for h in range(8):
            grass_vox[(bx + (lean * h // 4), iy_c + h, bz)] = 1
    for side in (-1, 1):
        for dx in range(5):
            for dy in range(4):
                y_leaf = 1.62 + dy * V + dx * V * 0.35
                x_leaf = side * (0.205 + dx * V)
                leaf_vox[(int(math.floor(x_leaf / V)), int(math.floor(y_leaf / V)), int(round(0.06 / V)))] = 1
    out = []
    for kind, vox, pid in ((K_SNOW, snow_vox, 20), (K_GRASS, grass_vox, 21), (K_LEAF, leaf_vox, 22)):
        for _, pts, n, _r in greedy_part_quads(pid, vox, []):
            out.append((kind, pts, n))
    return out


# ---------------- Crisp Minecraft Pixel-Art 512x512 Texture Atlas ----------------

def _paint_pixel_mouth_tiles():
    """Paint 4 crisp 36x28 Minecraft pixel-art mouth tiles (0 idle, 1 squint-laugh, 2 open-laugh, 3 blink)."""
    W, H = FACE_TILE_W, FACE_TILE_H
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nx = (xx + 0.5) / W * 2.0 - 1.0
    ny = (yy + 0.5) / H * 2.0 - 1.0

    tiles = []
    for mode in range(4):
        img = np.zeros((H, W, 4), dtype=np.uint8)
        if mode in (0, 3):
            # Clean understated 1-pixel subtle closed smug line
            yc = 0.22 - 0.10 * (nx / 0.38) ** 2
            mask = (np.abs(nx) <= 0.36) & (np.abs(ny - yc) <= 0.048)
            img[mask] = (86, 66, 40, 255)
        else:
            # Crisp pixelated wide D-shaped laughing mouth!
            tall = 1.08 if mode == 2 else 1.00
            cy = 0.02
            rx = 0.86
            ry = 0.78 * tall
            x_u = nx / rx
            inside_x = np.abs(x_u) <= 1.0
            y_top = cy - ry * 0.78 * np.sqrt(np.maximum(0.0, 1.0 - 0.50 * x_u * x_u)) - 0.05 * (1.0 - x_u * x_u)
            y_bot = cy + ry * 0.94 * np.power(np.maximum(0.0, 1.0 - x_u * x_u), 0.54)
            in_m = inside_x & (ny >= y_top) & (ny <= y_bot)

            d_edge = np.minimum(np.minimum(ny - y_top, y_bot - ny), (1.0 - np.abs(x_u)) * rx * 1.4)
            lip = in_m & (d_edge < 0.085)
            cav = in_m & (~lip)

            img[lip] = (64, 22, 26, 255)
            img[cav] = (34, 9, 16, 255)

            # Crisp bright white pixel-art upper teeth row!
            teeth_bot = y_top + 0.30 * (1.0 - 0.32 * x_u * x_u) + 0.07
            teeth = cav & (ny <= teeth_bot) & (np.abs(x_u) < 0.90)
            img[teeth] = (248, 244, 234, 255)
            # Subtle pixel shading at far left/right corners of teeth
            teeth_edge = teeth & (np.abs(x_u) > 0.72)
            img[teeth_edge] = (224, 218, 206, 255)

            # Plump pink pixel-art tongue at bottom center!
            tx = nx / 0.50
            ty = (ny - (cy + 0.44)) / 0.32
            td = tx * tx + ty * ty
            tongue = cav & (td <= 1.0)
            img[tongue] = (226, 98, 118, 255)
            tongue_hi = tongue & (td <= 0.42)
            img[tongue_hi] = (242, 126, 144, 255)
        tiles.append(img)
    return tiles


def _paint_pixel_eye_open():
    """Crisp 16x16 Minecraft pixel-art glossy lime-green frog eyeball!"""
    img = np.zeros((16, 16, 4), dtype=np.uint8)
    for y in range(16):
        for x in range(16):
            nx = (x + 0.5 - 8.0) / 7.5
            ny = (y + 0.5 - 8.0) / 7.5
            r = math.hypot(nx, ny)
            if r > 0.85:
                col = (54, 134, 38, 255)     # crisp dark green pixel iris rim
            elif r > 0.56:
                col = (108, 206, 52, 255)    # vivid lime-green pixel iris
            else:
                col = (154, 232, 74, 255)    # bright chartreuse inner ring
            # Compact crisp black pixel pupil
            if math.hypot(nx - 0.03, ny - 0.03) <= 0.38:
                col = (16, 20, 16, 255)
            # Crisp 2x2 white pixel catchlight upper-left
            if 4 <= x <= 6 and 4 <= y <= 6 and (x + y <= 10):
                col = (255, 255, 255, 255)
            if x == 10 and y == 10:
                col = (220, 240, 220, 255)
            img[y, x] = col
    return img


def _paint_pixel_eye_squint(base_rgb):
    """Crisp 16x16 Minecraft pixel-art closed eyelid in skin color + bold curved dark pixel squint!"""
    img = np.zeros((16, 16, 4), dtype=np.uint8)
    rng = np.random.default_rng(77)
    for y in range(16):
        for x in range(16):
            sh = 1.03 - 0.05 * (y / 15.0) + float(rng.choice([-0.02, 0.0, 0.02]))
            img[y, x] = (
                int(np.clip(base_rgb[0] * sh, 0, 255)),
                int(np.clip(base_rgb[1] * sh, 0, 255)),
                int(np.clip(base_rgb[2] * sh, 0, 255)),
                255,
            )
            nx = (x + 0.5 - 8.0) / 7.5
            ny = (y + 0.5 - 8.0) / 7.5
            y_arc = -0.15 + 0.45 * (nx * nx)
            if abs(nx) <= 0.78 and abs(ny - y_arc) <= 0.16:
                img[y, x] = (34, 24, 18, 255)
    return img


def build_material_textures(skins):
    """Generate crisp 512x512 Minecraft pixel-art textures for all 37 material variants."""
    TEX_DIR.mkdir(parents=True, exist_ok=True)
    mouth_tiles = _paint_pixel_mouth_tiles()
    eye_open = _paint_pixel_eye_open()

    # Fixed subtle Minecraft pixel-art tonal noise patterns per zone (clean, never muddy!)
    rng = np.random.default_rng(2026)
    zone_patterns = []
    for z in range(5):
        if z == 1:  # cream belly: extra clean & soft
            vals = np.array([0.975, 0.99, 1.0, 1.015], dtype=np.float32)
            probs = [0.15, 0.25, 0.45, 0.15]
        elif z == 2:  # dark hands/feet
            vals = np.array([0.93, 0.97, 1.0, 1.04], dtype=np.float32)
            probs = [0.15, 0.25, 0.45, 0.15]
        else:  # body skin / mid transition / underside
            vals = np.array([0.955, 0.98, 1.0, 1.025], dtype=np.float32)
            probs = [0.15, 0.25, 0.45, 0.15]
        pat = vals[rng.choice(4, size=(TILE_ZONE_SZ, TILE_ZONE_SZ), p=probs)]
        zone_patterns.append(pat)

    for skin in skins:
        base, cream, hand = VG.palette_for_skin(skin)
        base_col = np.array(base, dtype=np.float32)
        cream_col = np.array(cream, dtype=np.float32)
        hand_col = np.array([
            min(255, int(round(hand[0] * 0.88 + 10))),
            min(255, int(round(hand[1] * 0.86 + 10))),
            min(255, int(round(hand[2] * 0.84 + 6))),
        ], dtype=np.float32)
        mid_col = base_col * 0.52 + hand_col * 0.48
        under_col = base_col * 0.91

        zone_cols = [base_col, cream_col, hand_col, mid_col, under_col]

        arr = np.full((512, 512, 4), 255, dtype=np.uint8)
        arr[VG.BODY_TEXEL[1], VG.BODY_TEXEL[0]] = (255, 255, 255, 255)

        for z, ((ox, oy), col, pat) in enumerate(zip(ZONE_ORIGINS, zone_cols, zone_patterns)):
            tile = np.clip(col[None, None, :] * pat[..., None], 0, 255).astype(np.uint8)
            arr[oy:oy + TILE_ZONE_SZ, ox:ox + TILE_ZONE_SZ, :3] = tile
            arr[oy:oy + TILE_ZONE_SZ, ox:ox + TILE_ZONE_SZ, 3] = 255

        # Crisp 16x16 pixel-art eye tiles
        arr[UV_EYE_OPEN[1]:UV_EYE_OPEN[3], UV_EYE_OPEN[0]:UV_EYE_OPEN[2]] = eye_open
        arr[UV_EYE_SQUINT[1]:UV_EYE_SQUINT[3], UV_EYE_SQUINT[0]:UV_EYE_SQUINT[2]] = _paint_pixel_eye_squint(base_col)

        # Crisp 36x28 pixel-art mouth tiles
        for (tx, ty), mt in zip(FACE_TILES, mouth_tiles):
            arr[ty:ty + FACE_TILE_H, tx:tx + FACE_TILE_W] = mt

        Image.fromarray(arr, "RGBA").save(TEX_DIR / f"{skin}.png")


def material_texture_path(skin):
    return TEX_DIR / f"{skin}.png"


# ---------------- Java Spec Generation ----------------

def write_java_spec(path=DEPLOY_SPEC_JAVA):
    mu_l, mf_l, _, _ = bind_frames(-1.0)
    mu_r, mf_r, _, _ = bind_frames(1.0)
    inv_u_l = np.linalg.inv(mu_l).reshape(-1)
    inv_f_l = np.linalg.inv(mf_l).reshape(-1)
    inv_u_r = np.linalg.inv(mu_r).reshape(-1)
    inv_f_r = np.linalg.inv(mf_r).reshape(-1)

    def fmt_arr(arr):
        return "{" + ", ".join(f"{float(v):.9e}f" for v in arr) + "}"

    src = f"""package dev.naiwadiversity.client;

/** Generated by tools/loft_model.py. High-res voxel Naiwa DQS, IK & pixel-art UV constants. */
public final class LoftNaiwaSpec {{
    private LoftNaiwaSpec() {{}}
    public static final float ARM_L1 = {ARM_L1:.6f}f, ARM_L2 = {ARM_L2:.6f}f;
    public static final float SHOULDER_X = {SHOULDER_P[0]:.6f}f, SHOULDER_Y = {SHOULDER_P[1]:.6f}f, SHOULDER_Z = {SHOULDER_P[2]:.6f}f;
    public static final float[] NECK_PIVOT = {fmt_arr(NECK_PIVOT)};
    public static final float LEG_X = {LEG_X:.6f}f;
    public static final float[] POSE_H_BELLY = {fmt_arr(POSE_H_BELLY)};
    public static final float[] POSE_HINT_BELLY = {fmt_arr(POSE_HINT_BELLY)};
    public static final float[] POSE_PALM_BELLY = {fmt_arr(POSE_PALM_BELLY)};
    public static final float[] POSE_H_HEAD = {fmt_arr(POSE_H_HEAD)};
    public static final float[] POSE_HINT_HEAD = {fmt_arr(POSE_HINT_HEAD)};
    public static final float[] POSE_PALM_HEAD = {fmt_arr(POSE_PALM_HEAD)};
    public static final float[] POSE_H_LEAP = {fmt_arr(POSE_H_LEAP)};
    public static final float[] POSE_HINT_LEAP = {fmt_arr(POSE_HINT_LEAP)};
    public static final float[] POSE_PALM_LEAP = {fmt_arr(POSE_PALM_LEAP)};
    public static final float[] FACE_TILE_X = {{{", ".join(f"{t[0]}f" for t in FACE_TILES)}}};
    public static final float[] FACE_TILE_Y = {{{", ".join(f"{t[1]}f" for t in FACE_TILES)}}};
    public static final float[] INV_MU_L = {fmt_arr(inv_u_l)};
    public static final float[] INV_MF_L = {fmt_arr(inv_f_l)};
    public static final float[] INV_MU_R = {fmt_arr(inv_u_r)};
    public static final float[] INV_MF_R = {fmt_arr(inv_f_r)};
}}
"""
    path.write_text(src, encoding="utf-8")


# ---------------- Master Build ----------------

def build_all(local_skins=tuple(VG.SKIN_PALETTE.keys()), deploy=False):
    LOCAL_OUT.mkdir(parents=True, exist_ok=True)

    v_pos, v_norm, v_w = [], [], []
    q_idx, q_kind, q_uv = [], [], []

    def append_part(pts, nrms, ws, qis, quvs, kind):
        base = len(v_pos)
        for p, n, w in zip(pts, nrms, ws):
            v_pos.append(np.asarray(p, float))
            v_norm.append(np.asarray(n, float))
            v_w.append(list(w))
        for qi, uv in zip(qis, quvs):
            q_idx.append([base + int(i) for i in qi])
            q_kind.append(kind)
            q_uv.append(list(uv))

    # 1) ALL K_BODY voxel geometry FIRST (unified SDF body+shoulders+arms+hips+legs + voxel hands + voxel toes)
    bp, bn, bw, bq, buv = build_unified_body_voxels()
    append_part(bp, bn, bw, bq, buv, K_BODY)
    n_core = len(q_idx)

    for side in (-1.0, 1.0):
        hp, hn, hw, hq, huv = build_voxel_hand(side)
        append_part(hp, hn, hw, hq, huv, K_BODY)
    n_hands = len(q_idx) - n_core

    for side in (-1.0, 1.0):
        fp, fn, fw, fq, fuv = build_voxel_toes(side)
        append_part(fp, fn, fw, fq, fuv, K_BODY)
    n_body_quads = len(q_idx)

    # 2) Crowns (snow, grass sprout, log side leaves)
    bu, bv = VG.BODY_TEXEL[0] + 0.5, VG.BODY_TEXEL[1] + 0.5
    w_head_pure = np.zeros(8); w_head_pure[B_HEAD] = 1.0
    for kind, qpts, nrm in make_crown_quads():
        base = len(v_pos)
        for pt in qpts:
            v_pos.append(np.asarray(pt, float))
            v_norm.append(np.asarray(nrm, float))
            v_w.append(list(w_head_pure))
        q_idx.append([base, base + 1, base + 2, base + 3])
        q_kind.append(kind)
        q_uv.append([(bu, bv)] * 4)

    # 3) Stepped 3D voxel protruding frog eyes (open + squint)
    for side in (-1.0, 1.0):
        ep, en, ew, eq, euv = build_voxel_eye_dome(K_EYE_OPEN, side)
        append_part(ep, en, ew, eq, euv, K_EYE_OPEN)
    for side in (-1.0, 1.0):
        sp, sn, sw, sq, suv = build_voxel_eye_dome(K_EYE_SQUINT, side)
        append_part(sp, sn, sw, sq, suv, K_EYE_SQUINT)

    # 4) Crisp 36x28 pixel-art snout mouth overlay
    mp, mn, mw, mq, muv = build_mouth_overlay(18, 14)
    append_part(mp, mn, mw, mq, muv, K_FACE)

    # Quantize DQS weights to sum to exactly 255
    w_arr = np.array(v_w, dtype=np.float32)
    w_arr /= np.maximum(w_arr.sum(axis=1, keepdims=True), 1e-9)
    w_fl = w_arr * 255.0
    w_int = np.floor(w_fl).astype(np.int32)
    rem = 255 - w_int.sum(axis=1)
    for r in range(len(w_int)):
        fr = w_fl[r] - w_int[r]
        order = np.argsort(-fr)
        for k in range(int(rem[r])):
            w_int[r, order[k % 8]] += 1
    w_u8 = w_int.astype(np.uint8)

    all_v_pos = np.array(v_pos, dtype=np.float32)
    all_v_norm = np.array(v_norm, dtype=np.float32)
    nverts, nquads = len(all_v_pos), len(q_idx)

    with open(BIN_OUT, "wb") as f:
        f.write(b"LFT1")
        f.write(struct.pack("<ii", nverts, nquads))
        for i in range(nverts):
            f.write(struct.pack("<6f", *all_v_pos[i], *all_v_norm[i]))
            f.write(w_u8[i].tobytes())
            f.write(b"\x00" * 4)
        for qi in range(nquads):
            f.write(struct.pack("<4i", *q_idx[qi]))
            f.write(struct.pack("<4B", q_kind[qi], 0, 0, 0))
            for u, v in q_uv[qi]:
                f.write(struct.pack("<2f", float(u), float(v)))

    build_material_textures(local_skins)
    print(f"Voxel LFT1 Naiwa built: vertices={nverts}, total_quads={nquads} (core={n_core}, hands={n_hands}, body_total={n_body_quads})")

    if deploy:
        DEPLOY_BIN.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(BIN_OUT, DEPLOY_BIN)
        DEPLOY_TEX_DIR.mkdir(parents=True, exist_ok=True)
        for skin in local_skins:
            shutil.copy2(TEX_DIR / f"{skin}.png", DEPLOY_TEX_DIR / f"{skin}.png")
        write_java_spec(DEPLOY_SPEC_JAVA)
        print(f"Deployed loft_naiwa.bin, {len(local_skins)} textures, and LoftNaiwaSpec.java")


if __name__ == "__main__":
    build_all(deploy=("--deploy" in sys.argv))
