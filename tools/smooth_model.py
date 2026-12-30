#!/usr/bin/env python3
"""Local smooth SDF Naiwa (v3): SDF smooth-union fillets + Marching Cubes + Taubin,
harmonic surface Laplacian bone weights (LBS), and per-material Blockbench-style pixel-art UV textures.
Local build into build/smooth_local only (no deployment)."""
import json
import math
from pathlib import Path

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla
import trimesh
from PIL import Image
from skimage import measure

import voxel_gen as VG

ROOT = VG.ROOT
LOCAL_OUT = ROOT / "build" / "smooth_local"
TEX_DIR = LOCAL_OUT / "textures"

# SMD2 binary format:
# header: 'SMD2', int vertexCount, int quadCount
# vertex record (40B): 6f pos+normal (24B), 8f bone weights for all 8 bones (32B)? -> use 4x4 half? Keep explicit floats below:
#   pos 3f (12), norm 3f (12), weights 8 uint8 (8), pad 4B -> 36B; simpler: pos 3f, norm 3f, weights 8f = 44B? Use 8 uint8 + 4B pad = 36B exact.
BIN_OUT = LOCAL_OUT / "smooth_naiwa.bin"

H = 1.0 / 28.0
BOUNDS = ((-0.98, -0.06, -0.70), (0.98, 1.98, 0.88))
BONE_COUNT = 8
B_BODY, B_HEAD, B_UARML, B_UARMR, B_FARML, B_FARMR, B_LEGL, B_LEGR = range(8)

K_BODY, K_FACE, K_SNOW, K_GRASS, K_LEAF = 0, 1, 2, 3, 4  # quad kinds (body uses UV texture island, face uses face tiles)

# Bind A-pose (arms angled outward away from belly surface so fillets stay local)
BIND_ED_DIR = (0.0, -1.0, 0.0)
BIND_FD_DIR = (0.0, -1.0, 0.0)
NECK_PIVOT = (0.0, VG.Y_HINGE, 0.02)

# Pixel density on UV islands (pixels per block on model surface)
PX_BLOCK_TORSO = 42.0
PX_BLOCK_HEAD = 44.0
PX_BLOCK_ARM = 34.0
PX_BLOCK_LEG = 38.0

# UV island boxes in 512x512 texture: (u0, v0, u1, v1) exclusive
ISL_TORSO = (4, 32, 180, 100)
ISL_HEAD = (188, 32, 316, 96)
ISL_ARM = [
    (4, 108, 32, 142),    # UARML (2)
    (36, 108, 64, 142),   # UARMR (3)
    (68, 108, 96, 142),   # FARML (4, includes dark mitten band)
    (100, 108, 128, 142), # FARMR (5, includes dark mitten band)
]
ISL_LEG = [
    (136, 108, 166, 144), # LEGL (6)
    (170, 108, 200, 144), # LEGR (7)
]


def smin(a, b, k):
    h = np.maximum(k - np.abs(a - b), 0.0) / k
    return np.minimum(a, b) - h * h * k * 0.25


def sd_ellipsoid(x, y, z, cx, cy, cz, rx, ry, rz):
    px, py, pz = x - cx, y - cy, z - cz
    k0 = np.sqrt((px / rx) ** 2 + (py / ry) ** 2 + (pz / rz) ** 2)
    k1 = np.sqrt((px / (rx * rx)) ** 2 + (py / (ry * ry)) ** 2 + (pz / (rz * rz)) ** 2)
    return k0 * (k0 - 1.0) / np.maximum(k1, 1e-6)


def sd_capsule(x, y, z, a, b, ra, rb):
    ax, ay, az = a
    bx, by, bz = b
    pax, pay, paz = x - ax, y - ay, z - az
    bax, bay, baz = bx - ax, by - ay, bz - az
    t = np.clip((pax * bax + pay * bay + paz * baz) / (bax * bax + bay * bay + baz * baz), 0.0, 1.0)
    dx, dy, dz = pax - bax * t, pay - bay * t, paz - baz * t
    return np.sqrt(dx * dx + dy * dy + dz * dz) - (ra + (rb - ra) * t)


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


ARM_L1, ARM_L2 = 0.40, 0.48
SHOULDER_P = (0.38, 1.25, 0.20)
POSE_H_BELLY = (0.26, 0.86, 0.646)
POSE_HINT_BELLY = (0.2, -1.2, 1.8)
POSE_H_BIND = (0.36, 0.88, 0.716)
POSE_HINT_BIND = (0.8, -0.8, 1.6)
POSE_H_HEAD = (0.335, 1.76, 0.15)
POSE_HINT_HEAD = (1.0, -0.2, 0.05)
POSE_H_LEAP = (0.85, 2.00, 0.28)
POSE_HINT_LEAP = (1.0, 0.2, 0.05)


def _ik_bones(side, ht_target, hint_vec):
    s = np.array([side * SHOULDER_P[0], SHOULDER_P[1], SHOULDER_P[2]], float)
    ht = np.array([side * ht_target[0], ht_target[1], ht_target[2]], float)
    hint = np.array([side * hint_vec[0], hint_vec[1], hint_vec[2]], float)
    l1, l2 = ARM_L1, ARM_L2
    d = ht - s
    dist = float(np.linalg.norm(d))
    dist_c = min(max(dist, abs(l1 - l2) + 0.01), l1 + l2 - 0.005)
    direc = d / dist
    et = s + direc * dist_c
    cos_a = max(-1.0, min(1.0, (l1*l1 + dist_c*dist_c - l2*l2) / (2*l1*dist_c)))
    proj = l1 * cos_a
    hh = l1 * math.sqrt(max(0.0, 1.0 - cos_a*cos_a))
    perp = hint - np.dot(hint, direc) * direc
    pn = np.linalg.norm(perp)
    perp = perp / pn if pn > 1e-6 else np.array([side, 0.0, 0.0])
    el = s + direc * proj + perp * hh
    r_u = VG.rotation_between(0, -1, 0, el[0]-s[0], el[1]-s[1], el[2]-s[2])
    m_u = m_trans(s[0], s[1], s[2]) @ mat3_to_mat4(r_u)
    hd = et - el
    hd /= max(np.linalg.norm(hd), 1e-9)
    hd_local = r_u.T @ hd
    r_f = VG.rotation_between(0, -1, 0, hd_local[0], hd_local[1], hd_local[2])
    m_f = m_u @ m_trans(0, -l1, 0) @ mat3_to_mat4(r_f)
    return m_u, m_f


def smooth_arm_bones(side, w_head, w_leap, gather):
    w_b = max(0.0, 1.0 - w_head - w_leap)
    htx = w_b * POSE_H_BELLY[0] + w_head * POSE_H_HEAD[0] + w_leap * POSE_H_LEAP[0]
    hty = (w_b * POSE_H_BELLY[1] + w_head * POSE_H_HEAD[1] + w_leap * POSE_H_LEAP[1]) - 0.035 * gather
    htz = w_b * POSE_H_BELLY[2] + w_head * POSE_H_HEAD[2] + w_leap * POSE_H_LEAP[2]
    hintx = w_b * POSE_HINT_BELLY[0] + w_head * POSE_HINT_HEAD[0] + w_leap * POSE_HINT_LEAP[0]
    hinty = w_b * POSE_HINT_BELLY[1] + w_head * POSE_HINT_HEAD[1] + w_leap * POSE_HINT_LEAP[1]
    hintz = w_b * POSE_HINT_BELLY[2] + w_head * POSE_HINT_HEAD[2] + w_leap * POSE_HINT_LEAP[2]
    ht_t = (htx * (1.0 - 0.14 * gather), hty, htz)
    hint_v = (hintx, hinty, hintz)
    m_u, m_f = _ik_bones(side, ht_t, hint_v)
    hand_pos = (m_f @ np.array([0.0, -ARM_L2, 0.0, 1.0]))[:3]
    el = (m_u @ np.array([0.0, -ARM_L1, 0.0, 1.0]))[:3]
    return m_u, m_f, hand_pos, el


def bind_arm_matrices(side):
    m_u, m_f = _ik_bones(side, POSE_H_BIND, POSE_HINT_BIND)
    elbow = (m_u @ np.array([0.0, -ARM_L1, 0.0, 1.0]))[:3]
    wrist = (m_f @ np.array([0.0, -ARM_L2, 0.0, 1.0]))[:3]
    return m_u, m_f, elbow, wrist


def eval_sdf(x, y, z):
    d_belly = sd_ellipsoid(x, y, z, 0.0, 0.88, 0.04, 0.63, 0.54, 0.58)
    d_chest = sd_ellipsoid(x, y, z, 0.0, 1.18, 0.0, 0.435, 0.235, 0.39)
    d_torso = smin(d_belly, d_chest, 0.18)
    d_neck = sd_capsule(x, y, z, (0.0, 1.20, 0.01), (0.0, 1.39, 0.02), 0.205, 0.222)
    d_torso_neck = smin(d_torso, d_neck, 0.09)
    d_head = sd_ellipsoid(x, y, z, 0.0, 1.57, 0.02, 0.315, 0.30, 0.292)
    d_body = smin(d_torso_neck, d_head, 0.07)

    d_legs = None
    for side in (-1.0, 1.0):
        d_leg = sd_capsule(x, y, z, (side * 0.235, 0.54, 0.0), (side * 0.235, 0.10, 0.01), 0.108, 0.082)
        d_foot = sd_ellipsoid(x, y, z, side * 0.235, 0.07, 0.06, 0.122, 0.072, 0.175)
        d_l = smin(d_leg, d_foot, 0.045)
        d_legs = d_l if d_legs is None else np.minimum(d_legs, d_l)
    d_body_legs = smin(d_body, d_legs, 0.085)

    arm_dists = []
    for side in (-1.0, 1.0):
        _, _, e_b, w_b = bind_arm_matrices(side)
        s_root = (side * 0.33, 1.24, 0.18)
        d_up = sd_capsule(x, y, z, s_root, tuple(e_b), 0.10, 0.074)
        d_fore = sd_capsule(x, y, z, tuple(e_b), tuple(w_b), 0.072, 0.060)
        d_arm = smin(d_up, d_fore, 0.045)
        d_hand = sd_ellipsoid(x, y, z, w_b[0], w_b[1], w_b[2], 0.09, 0.10, 0.085)
        d_arm = smin(d_arm, d_hand, 0.035)
        arm_dists.append(d_arm)
    d_arms = np.minimum(arm_dists[0], arm_dists[1])
    return smin(d_body_legs, d_arms, 0.085)


def dist_point_seg(px, py, pz, a, b):
    ax, ay, az = a
    bax, bay, baz = b[0] - ax, b[1] - ay, b[2] - az
    vx, vy, vz = px - ax, py - ay, pz - az
    t = np.clip((vx * bax + vy * bay + vz * baz) / (bax * bax + bay * bay + baz * baz), 0.0, 1.0)
    cx, cy, cz = ax + bax * t, ay + bay * t, az + baz * t
    return np.sqrt((px - cx) ** 2 + (py - cy) ** 2 + (pz - cz) ** 2), t


def smoothstep_np(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


# ---------------- Harmonic skin weights on surface mesh ----------------

def compute_harmonic_weights(verts, faces):
    n = len(verts)
    px, py, pz = verts[:, 0], verts[:, 1], verts[:, 2]

    # Seed masks per bone (w_b = 1 Dirichlet boundary on seed, all other bone seeds fixed to 0)
    seeds = [np.zeros(n, bool) for _ in range(BONE_COUNT)]
    # Body core seeds: belly/chest away from limbs & neck
    seeds[B_BODY] = (py > 0.62) & (py < 1.12) & (np.abs(px) < 0.38)
    # Head seeds: upper head
    seeds[B_HEAD] = py > 1.70

    for side, u_col, f_col in ((-1.0, B_UARML, B_FARML), (1.0, B_UARMR, B_FARMR)):
        s_b = np.array([side * SHOULDER_P[0], SHOULDER_P[1], SHOULDER_P[2]])
        _, _, e_b, w_b = bind_arm_matrices(side)
        d_u, t_u = dist_point_seg(px, py, pz, s_b, e_b)
        d_f, t_f = dist_point_seg(px, py, pz, e_b, w_b)
        # Upper arm shaft mid section seeds (outside body surface so no torso vertices)
        seeds[u_col] = (d_u < 0.068) & (t_u > 0.38) & (t_u < 0.88) & (side * px > 0.40)
        # Forearm shaft & hand seeds
        seeds[f_col] = (d_f < 0.06) & (t_f > 0.18) & (t_f < 1.0)

    # Leg seeds: lower legs & feet
    for side, l_col in ((-1.0, B_LEGL), (1.0, B_LEGR)):
        d_l, _ = dist_point_seg(px, py, pz, (side * 0.235, 0.54, 0.0), (side * 0.235, 0.10, 0.01))
        seeds[l_col] = (py < 0.34) & (d_l < 0.095) & (np.abs(px - side * 0.235) < 0.13)

    # Ensure seeds for different bones are disjoint (priority to non-body specific limb/head seeds)
    for b in (B_HEAD, B_UARML, B_UARMR, B_FARML, B_FARMR, B_LEGL, B_LEGR):
        seeds[B_BODY] &= ~seeds[b]
    # Make any overlapping limb seeds exclusive by bone order
    assigned = np.zeros(n, int) - 1
    fixed_owner = np.zeros(n, np.int32) - 1
    for b in range(BONE_COUNT):
        for v in np.where(seeds[b])[0]:
            if fixed_owner[v] == -1:
                fixed_owner[v] = b

    is_fixed = fixed_owner >= 0
    free_idx = np.where(~is_fixed)[0]
    fixed_idx = np.where(is_fixed)[0]
    remap = -np.ones(n, dtype=np.int32)
    remap[free_idx] = np.arange(len(free_idx))

    # Build uniform cotangent-like graph Laplacian L = D - A on mesh edges (area-weighted edges for smoothness)
    edges = trimesh.geometry.faces_to_edges(faces)
    # Compute per-edge cotangent weights approximation via triangle areas or uniform (uniform robust on smooth MC)
    rows = np.concatenate([edges[:, 0], edges[:, 1]])
    cols = np.concatenate([edges[:, 1], edges[:, 0]])
    data = np.ones(len(rows), float)
    A = sp.coo_matrix((data, (rows, cols)), shape=(n, n)).tocsr()
    deg = np.asarray(A.sum(axis=1)).ravel()
    L = sp.diags(deg) - A

    L_ff = L[free_idx][:, free_idx].tocsc()
    L_fc = L[free_idx][:, fixed_idx].tocsr()

    W = np.zeros((n, BONE_COUNT), float)
    for b in range(BONE_COUNT):
        col_fixed = fixed_owner[fixed_idx] == b
        rhs = -L_fc @ col_fixed.astype(float)
        sol = spla.spsolve(L_ff, rhs)
        W[free_idx, b] = np.clip(sol, 0.0, 1.0)
    for b in range(BONE_COUNT):
        W[fixed_owner == b, b] = 1.0

    # Slight smoothing & cleanup of tiny cross-weights, then normalize
    W = np.where(W < 0.015, 0.0, W)
    W /= np.maximum(W.sum(axis=1, keepdims=True), 1e-8)
    return W


# ---------------- Pixel-art UV islands & textures ----------------

def bone_island_uv(pts, bone_id):
    """Map quad 3D corners to continuous UV pixel coords inside that bone's texture island box."""
    c = pts.mean(axis=0)
    if bone_id == B_BODY:
        u0, v0, u1, v1 = ISL_TORSO
        cxu, cvy = 0.5 * (u0 + u1), 0.5 * (v0 + v1)
        theta_c = math.atan2(c[0], c[2] - 0.04)
        y_c = c[1]
        uc = 0.5 * (u0 + u1) + (theta_c / (2 * math.pi)) * (u1 - u0 - 20)
        vc = v0 + 10 + (1.50 - y_c) * PX_BLOCK_TORSO
        # keep center inside box
        uc = min(max(uc, u0 + 10), u1 - 10)
        vc = min(max(vc, v0 + 4), v1 - 4)
        uvs = []
        for p in pts:
            th = math.atan2(p[0], p[2] - 0.04)
            dth = math.atan2(math.sin(th - theta_c), math.cos(th - theta_c))
            r_c = math.hypot(c[0], c[2] - 0.04)
            u = uc + dth * r_c * PX_BLOCK_TORSO
            v = v0 + 10 + (1.50 - p[1]) * PX_BLOCK_TORSO
            uvs.append((u, v))
        return uvs

    if bone_id == B_HEAD:
        u0, v0, u1, v1 = ISL_HEAD
        theta_c = math.atan2(c[0], c[2] - 0.02)
        uc = 0.5 * (u0 + u1) + (theta_c / (2 * math.pi)) * (u1 - u0 - 16)
        uc = min(max(uc, u0 + 8), u1 - 8)
        uvs = []
        for p in pts:
            th = math.atan2(p[0], p[2] - 0.02)
            dth = math.atan2(math.sin(th - theta_c), math.cos(th - theta_c))
            r_c = math.hypot(c[0], c[2] - 0.02)
            u = uc + dth * r_c * PX_BLOCK_HEAD
            v = v0 + 6 + (1.93 - p[1]) * PX_BLOCK_HEAD
            uvs.append((u, v))
        return uvs

    if bone_id in (B_UARML, B_UARMR):
        side = -1.0 if bone_id == B_UARML else 1.0
        m_u, _, _, _ = bind_arm_matrices(side)
        invm = np.linalg.inv(m_u)
        u0, v0, u1, v1 = ISL_ARM[0 if side < 0 else 1]
        # Bone local coords: y from 0 down to -L1
        loc_c = (invm @ np.array([c[0], c[1], c[2], 1.0]))[:3]
        th_c = math.atan2(loc_c[0], loc_c[2])
        uc = 0.5 * (u0 + u1) + (th_c / (2 * math.pi)) * (u1 - u0 - 8)
        uc = min(max(uc, u0 + 4), u1 - 4)
        uvs = []
        for p in pts:
            lp = (invm @ np.array([p[0], p[1], p[2], 1.0]))[:3]
            th = math.atan2(lp[0], lp[2])
            dth = math.atan2(math.sin(th - th_c), math.cos(th - th_c))
            r_c = math.hypot(loc_c[0], loc_c[2])
            u = uc + dth * r_c * PX_BLOCK_ARM
            v = v0 + 4 + (-lp[1]) * PX_BLOCK_ARM
            v = min(max(v, v0 + 2), v1 - 2)
            uvs.append((u, v))
        return uvs

    if bone_id in (B_FARML, B_FARMR):
        side = -1.0 if bone_id == B_FARML else 1.0
        _, m_f, _, _ = bind_arm_matrices(side)
        invm = np.linalg.inv(m_f)
        u0, v0, u1, v1 = ISL_ARM[2 if side < 0 else 3]
        loc_c = (invm @ np.array([c[0], c[1], c[2], 1.0]))[:3]
        th_c = math.atan2(loc_c[0], loc_c[2])
        uc = 0.5 * (u0 + u1) + (th_c / (2 * math.pi)) * (u1 - u0 - 8)
        uc = min(max(uc, u0 + 4), u1 - 4)
        uvs = []
        for p in pts:
            lp = (invm @ np.array([p[0], p[1], p[2], 1.0]))[:3]
            th = math.atan2(lp[0], lp[2])
            dth = math.atan2(math.sin(th - th_c), math.cos(th - th_c))
            r_c = math.hypot(loc_c[0], loc_c[2])
            u = uc + dth * r_c * PX_BLOCK_ARM
            v = v0 + 4 + (-lp[1]) * PX_BLOCK_ARM
            v = min(max(v, v0 + 2), v1 - 2)
            uvs.append((u, v))
        return uvs

    # Legs
    side = -1.0 if bone_id == B_LEGL else 1.0
    u0, v0, u1, v1 = ISL_LEG[0 if side < 0 else 1]
    th_c = math.atan2(c[0] - side * 0.235, c[2])
    uc = 0.5 * (u0 + u1) + (th_c / (2 * math.pi)) * (u1 - u0 - 8)
    uc = min(max(uc, u0 + 4), u1 - 4)
    uvs = []
    for p in pts:
        th = math.atan2(p[0] - side * 0.235, p[2])
        dth = math.atan2(math.sin(th - th_c), math.cos(th - th_c))
        r_c = math.hypot(c[0] - side * 0.235, c[2])
        u = uc + dth * r_c * PX_BLOCK_LEG
        v = v0 + 4 + (0.60 - p[1]) * PX_BLOCK_LEG
        v = min(max(v, v0 + 2), v1 - 2)
        uvs.append((u, v))
    return uvs


def write_pixel_islands(arr, base, cream, hand):
    """Fill UV islands with MC-style pixel-art color patterns (3-tone pixel noise, pixel-stepped belly & mittens)."""
    br, bg, bb = base
    cr, cg, cb = cream
    hr, hg, hb = hand
    rng = np.random.default_rng(1234)

    # Skin tones (3-4 pixel shade levels like MC mob textures)
    skin_shades = [
        (min(255, int(br * 0.90)), min(255, int(bg * 0.90)), min(255, int(bb * 0.90))),
        (min(255, int(br * 0.96)), min(255, int(bg * 0.96)), min(255, int(bb * 0.96))),
        (br, bg, bb),
        (min(255, int(br * 1.04) + 2), min(255, int(bg * 1.04) + 2), min(255, int(bb * 1.04) + 2)),
    ]
    sp = np.array([1, 3, 4, 1]) / 9.0

    def fill_skin_rect(u0, v0, u1, v1):
        for y in range(v0, v1):
            for x in range(u0, u1):
                s = skin_shades[int(rng.choice(4, p=sp))]
                arr[y, x] = (*s, 255)

    # Fill islands with skin pixel pattern (only mapped interior region needs detail; fill full boxes cleanly)
    for box in [ISL_TORSO, ISL_HEAD] + ISL_ARM + ISL_LEG:
        fill_skin_rect(*box)

    # Paint pixel-stepped cream belly in torso UV by mapping each texel center back to body surface x,y
    u0, v0, u1, v1 = ISL_TORSO
    for y in range(v0 + 2, v1 - 2):
        py = 1.50 - (y - (v0 + 10)) / PX_BLOCK_TORSO
        for x in range(u0 + 2, u1 - 2):
            theta = (x + 0.5 - 0.5 * (u0 + u1)) / (0.58 * PX_BLOCK_TORSO)
            # Approximate front x on torso: front is theta=0; x along front chord = sin(theta)*rx
            rx = 0.62 * (0.75 + 0.25 * math.cos(max(-1.5, min(1.5, (py - 0.9) * 1.4))))
            fx = math.sin(theta) * rx
            e = (fx / 0.45) ** 2 + ((py - 0.90) / 0.40) ** 2
            # Only front half theta in (-1.2, 1.2)
            if abs(theta) < 1.15 and e <= 1.0:
                # Pixel-art cream 2-tone texture
                shade = 0.97 if rng.random() < 0.25 else 1.0
                c = tuple(min(255, int(ch * shade)) for ch in cream)
                arr[y, x] = (*c, 255)

    # Paint dark mitten pixel band at bottom of forearm islands (y_local below threshold -> mitten)
    for side, island in ((-1.0, ISL_ARM[2]), (1.0, ISL_ARM[3])):
        _, m_f, _, _ = bind_arm_matrices(side)
        u0, v0, u1, v1 = island
        for y in range(v0 + 2, v1 - 2):
            for x in range(u0 + 2, u1 - 2):
                # Inverse V of uvs: v = v0+4 + (-lp_y)*PX_BLOCK_ARM -> lp_y = -(v - (v0+4))/PX_BLOCK_ARM
                lp_y = -(y + 0.5 - (v0 + 4)) / PX_BLOCK_ARM
                if lp_y < -0.39:  # wrist/hand mitten region along forearm bone
                    shade = 0.92 if rng.random() < 0.2 else 1.0
                    hc = tuple(max(0, min(255, int(ch * shade))) for ch in hand)
                    arr[y, x] = (*hc, 255)

    # Paint dark foot pixel band at bottom of leg islands (y < 0.16)
    for island in ISL_LEG:
        u0, v0, u1, v1 = island
        for y in range(v0 + 2, v1 - 2):
            yy_world = 0.60 - (y + 0.5 - (v0 + 4)) / PX_BLOCK_LEG
            for x in range(u0 + 2, u1 - 2):
                if yy_world < 0.155:
                    shade = 0.92 if rng.random() < 0.2 else 1.0
                    hc = tuple(max(0, min(255, int(ch * shade))) for ch in hand)
                    arr[y, x] = (*hc, 255)


def material_texture_path(skin):
    return TEX_DIR / f"{skin}.png"


def build_material_textures(skins):
    TEX_DIR.mkdir(parents=True, exist_ok=True)
    face_tiles = VG.make_face_tiles()
    for skin in skins:
        base, cream, hand = VG.palette_for_skin(skin)
        arr = np.full((512, 512, 4), 255, dtype=np.uint8)
        arr[VG.BODY_TEXEL[1], VG.BODY_TEXEL[0]] = (255, 255, 255, 255)
        for (tx, ty), t in zip(VG.FACE_TILES, face_tiles):
            arr[ty:ty + VG.TILE_H, tx:tx + VG.TILE_W] = t[:VG.TILE_H, :VG.TILE_W]
        write_pixel_islands(arr, base, cream, hand)
        Image.fromarray(arr, "RGBA").save(material_texture_path(skin))


def merge_triangles_to_quads(verts, tris, normals):
    edge_map = {}
    for ti, t in enumerate(tris):
        a, b, c = int(t[0]), int(t[1]), int(t[2])
        for e in ((a, b), (b, c), (c, a)):
            key = (min(e), max(e))
            edge_map.setdefault(key, []).append(ti)
    used = np.zeros(len(tris), bool)
    quads = []
    def elen(k):
        a, b = k
        return float(np.linalg.norm(verts[a] - verts[b]))
    items_sorted = sorted(edge_map.items(), key=lambda kv: -elen(kv[0]))
    for key, tls in items_sorted:
        if len(tls) != 2:
            continue
        t0, t1 = tls
        if used[t0] or used[t1]:
            continue
        u, v = key
        set0 = set(int(x) for x in tris[t0])
        sq = set(int(x) for x in tris[t1]) - {u, v}
        if u not in set0 or v not in set0:
            continue
        sp_set = set0 - {u, v}
        if len(sp_set) != 1 or len(sq) != 1:
            continue
        p = next(iter(sp_set))
        q = next(iter(sq))
        quad = [u, p, v, q]
        vn_sum = np.sum(normals[np.array(quad, dtype=np.int32)], axis=0)
        nl = np.linalg.norm(vn_sum) or 1.0
        n = vn_sum / nl
        ok = True
        for k in range(4):
            pa, pb, pc = verts[quad[k]], verts[quad[(k + 1) % 4]], verts[quad[(k + 2) % 4]]
            if np.dot(np.cross(pb - pa, pc - pb), n) <= 1e-10:
                ok = False
                break
        if ok:
            used[t0] = used[t1] = True
            quads.append(quad)
    for ti, t in enumerate(tris):
        if not used[ti]:
            quads.append([int(t[0]), int(t[1]), int(t[2]), int(t[2])])
    return np.array(quads, dtype=np.int32)


def make_crown_quads():
    from voxel_gen import greedy_part_quads
    snow_vox, grass_vox, leaf_vox = {}, {}, {}
    for iy in range(int(1.84 / VG.V), int(1.97 / VG.V)):
        py = (iy + 0.5) * VG.V
        for ix in range(-8, 9):
            for iz in range(-8, 9):
                px, pz = (ix + 0.5) * VG.V, (iz + 0.5) * VG.V
                if px * px + (pz - 0.02) ** 2 <= 0.14 ** 2:
                    if float(eval_sdf(np.array([px]), np.array([py]), np.array([pz]))[0]) < 0.0:
                        snow_vox[(ix, iy, iz)] = 1
    for bx, bz, lean in ((-3, 0, -1), (2, 0, 1), (0, -3, 0)):
        for h in range(9):
            grass_vox[(bx + (lean * h // 4), int(1.87 / VG.V) + h, bz)] = 1
    for side in (-1, 1):
        for dx in range(7):
            for dy in range(4):
                y_leaf = 1.68 + dy * VG.V + dx * VG.V * 0.4
                x_leaf = side * (0.27 + dx * VG.V)
                leaf_vox[(int(math.floor(x_leaf / VG.V)), int(math.floor(y_leaf / VG.V)), 1)] = 1

    out = []
    for kind, vox, pid in ((K_SNOW, snow_vox, 20), (K_GRASS, grass_vox, 21), (K_LEAF, leaf_vox, 22)):
        for _, pts, n, _r in greedy_part_quads(pid, vox, []):
            out.append((kind, pts, n))
    return out


def build_face_lattice():
    FACE_TOP, FACE_BOT = 1.78, 1.33
    cols, rows = VG.TILE_W, VG.TILE_H
    positions = np.zeros((rows + 1, cols + 1, 3))
    normals = np.zeros((rows + 1, cols + 1, 3))
    for j in range(rows + 1):
        fy = FACE_TOP + (FACE_BOT - FACE_TOP) * (j / float(rows))
        for i in range(cols + 1):
            fx = -0.225 + 0.45 * (i / float(cols))
            zlo, zhi = 0.08, 0.42
            for _ in range(22):
                zm = 0.5 * (zlo + zhi)
                if float(eval_sdf(np.array([fx]), np.array([fy]), np.array([zm]))[0]) > 0:
                    zhi = zm
                else:
                    zlo = zm
            fz = 0.5 * (zlo + zhi) + 0.005
            eps = 0.004
            gx = float(eval_sdf(np.array([fx + eps]), np.array([fy]), np.array([fz]))[0] - eval_sdf(np.array([fx - eps]), np.array([fy]), np.array([fz]))[0])
            gy = float(eval_sdf(np.array([fx]), np.array([fy + eps]), np.array([fz]))[0] - eval_sdf(np.array([fx]), np.array([fy - eps]), np.array([fz]))[0])
            gz = float(eval_sdf(np.array([fx]), np.array([fy]), np.array([fz + eps]))[0] - eval_sdf(np.array([fx]), np.array([fy]), np.array([fz - eps]))[0])
            nl = math.sqrt(gx * gx + gy * gy + gz * gz) or 1.0
            positions[j, i] = (fx, fy, fz)
            normals[j, i] = (gx / nl, gy / nl, gz / nl)
    return positions, normals


def build_all(local_skins=("stone", "sandstone", "grass_block", "oak_log", "cherry_leaves", "snow")):
    LOCAL_OUT.mkdir(parents=True, exist_ok=True)
    build_material_textures(local_skins)

    (x0, y0, z0), (x1, y1, z1) = BOUNDS
    xs = np.arange(x0, x1 + 1e-9, H)
    ys = np.arange(y0, y1 + 1e-9, H)
    zs = np.arange(z0, z1 + 1e-9, H)
    X, Y, Z = np.meshgrid(xs, ys, zs, indexing="ij")
    sdf = eval_sdf(X.ravel(), Y.ravel(), Z.ravel()).reshape(X.shape)
    mverts, mfaces, _, _ = measure.marching_cubes(sdf, level=0.0, spacing=(H, H, H), method="lewiner")
    mverts = mverts + np.array([x0, y0, z0])

    mesh = trimesh.Trimesh(vertices=mverts, faces=mfaces, process=True)
    trimesh.smoothing.filter_taubin(mesh, lamb=0.5, nu=-0.53, iterations=14)
    mesh.remove_unreferenced_vertices()
    verts = np.asarray(mesh.vertices, dtype=np.float64)
    tris = np.asarray(mesh.faces, dtype=np.int32)
    vn = np.array(mesh.vertex_normals, dtype=np.float64, copy=True)
    vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-8)

    W = compute_harmonic_weights(verts, tris)

    v_pos = list(verts)
    v_norm = list(vn)
    v_w = [list(w) for w in W]  # all 8 weights stored as uint8

    quads_idx, quads_kind, quads_uv = [], [], []
    body_quads = merge_triangles_to_quads(verts, tris, vn)
    for bq in body_quads:
        wmean = W[bq].mean(axis=0)
        bid = int(np.argmax(wmean))
        pts = verts[bq]
        uvs = bone_island_uv(pts, bid)
        quads_idx.append(bq.tolist())
        quads_kind.append(K_BODY)
        quads_uv.append(uvs)

    bu = VG.BODY_TEXEL[0] + 0.5
    bv = VG.BODY_TEXEL[1] + 0.5
    for kind, qpts, nrm in make_crown_quads():
        start = len(v_pos)
        for p in qpts:
            v_pos.append(np.asarray(p, float))
            v_norm.append(np.asarray(nrm, float))
            hw = np.zeros(8); hw[B_HEAD] = 1.0
            v_w.append(list(hw))
        quads_idx.append([start, start + 1, start + 2, start + 3])
        quads_kind.append(kind)
        quads_uv.append([(bu, bv)] * 4)

    fpos, fnorm = build_face_lattice()
    base_idx = len(v_pos)
    for j in range(VG.TILE_H + 1):
        for i in range(VG.TILE_W + 1):
            v_pos.append(fpos[j, i])
            v_norm.append(fnorm[j, i])
            hw = np.zeros(8); hw[B_HEAD] = 1.0
            v_w.append(list(hw))
    eps_uv = 0.06
    for j in range(VG.TILE_H):
        for i in range(VG.TILE_W):
            idx = [base_idx + (j + 1) * (VG.TILE_W + 1) + i,
                   base_idx + (j + 1) * (VG.TILE_W + 1) + (i + 1),
                   base_idx + j * (VG.TILE_W + 1) + (i + 1),
                   base_idx + j * (VG.TILE_W + 1) + i]
            uv = [(i + eps_uv, j + 1 - eps_uv), (i + 1 - eps_uv, j + 1 - eps_uv),
                  (i + 1 - eps_uv, j + eps_uv), (i + eps_uv, j + eps_uv)]
            p0, p1, p2 = fpos[j + 1, i], fpos[j + 1, i + 1], fpos[j, i + 1]
            if np.dot(np.cross(p1 - p0, p2 - p0), fnorm[j, i]) < 0:
                idx = [idx[0], idx[3], idx[2], idx[1]]
                uv = [uv[0], uv[3], uv[2], uv[1]]
            # Store face UV offsets in texels; simulator & Java convert via /512 after adding TILE_X/Y
            quads_idx.append(idx)
            quads_kind.append(K_FACE)
            quads_uv.append(uv)

    all_v_pos = np.array(v_pos, dtype=np.float32)
    all_v_norm = np.array(v_norm, dtype=np.float32)
    w_arr = np.array(v_w, dtype=np.float32)
    w_int = np.round(w_arr * 255.0).astype(np.int32)
    # Normalize uint8 rows to sum exactly 255 via largest remainder
    for r in range(len(w_int)):
        diff = 255 - int(w_int[r].sum())
        if diff != 0:
            frac = w_arr[r] * 255.0 - np.floor(w_arr[r] * 255.0)
            if diff > 0:
                order = np.argsort(-frac)
                for k in range(diff):
                    w_int[r, order[k % 8]] += 1
            else:
                order = np.argsort(-frac)
                for k in range(-diff):
                    col = order[-(k + 1)]
                    if w_int[r, col] > 0:
                        w_int[r, col] -= 1
    w_u8 = w_int.astype(np.uint8)

    import struct
    nverts, nquads = len(all_v_pos), len(quads_idx)
    with open(BIN_OUT, "wb") as f:
        f.write(b"SMD2")
        f.write(struct.pack("<ii", nverts, nquads))
        for i in range(nverts):
            # pos 3f + norm 3f + w 8B + pad 4B = 36 bytes
            f.write(struct.pack("<6f", *all_v_pos[i], *all_v_norm[i]))
            f.write(w_u8[i].tobytes())
            f.write(b"\x00" * 4)
        for qi in range(nquads):
            f.write(struct.pack("<4i", *quads_idx[qi]))
            f.write(struct.pack("<4B", quads_kind[qi], 0, 0, 0))
            for u, v in quads_uv[qi]:
                # Non-face UVs stored in pixel coords for non-face (convert in reader via kind), face in texel offsets
                f.write(struct.pack("<2f", u, v))

    print(f"SMD2 smooth model built: vertices={nverts}, quads={nquads} (body {len(body_quads)}, crowns & face included), tris pre-merge={len(tris)}")
    print("Saved local materials for:", local_skins)
    return True


if __name__ == "__main__":
    build_all()
