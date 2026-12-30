#!/usr/bin/env python3
"""Smooth pear Naiwa generator + offline software-rendered simulator (no MC client needed).

Usage:
  python tools/smooth_naiwa.py            # atlas, bin, Java spec, fast preview sheets
  python tools/smooth_naiwa.py --full     # also 37-variant sheet and laugh/smoke GIFs
"""
import math
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT_SIM = ROOT.parent / "reference" / "smooth_sim"
TEX_PATH = ROOT / "src/main/resources/assets/naiwadiversity/textures/entity/smooth_naiwa.png"
BIN_PATH = ROOT / "src/main/resources/assets/naiwadiversity/model/smooth_torso.bin"
SPEC_JAVA = ROOT / "src/main/java/dev/naiwadiversity/client/SmoothNaiwaSpec.java"

ATLAS_SIZE = 1024
TILES = {
    "body": (0, 0, 512, 512),
    "eye_open": (0, 512, 256, 256),
    "eye_shut": (256, 512, 256, 256),
    "mouth_smile": (512, 512, 256, 256),
    "mouth_open": (768, 512, 256, 256),
}

LEAP, LAUGH, NORMAL = 0, 1, 2
LEAP_TICKS, LAUGH_TICKS = 24, 280

SMOKE_FORM_TICKS = 14
SMOKE_HOLD_END = 84
SMOKE_LIFE = 132
SMOKE_PEAK_ALPHA = 0.76

# [t, bodyPitch, headPitch, amp, crouch, armHead, handGather, faceMode]
# bodyPitch > 0 bows forward toward +Z (head down). faceMode 0=open eyes+smile, 1=closed happy arcs+open mouth, 2=open eyes+open mouth.
KEYFRAMES = [
    [0.0,    0.05,  0.08,  0.20, 0.00, 0.0, 0.00, 0.0],
    [10.0,  -0.03, -0.20,  0.55, 0.00, 0.0, 0.05, 1.0],
    [24.0,  -0.10, -0.35,  1.00, 0.02, 0.0, 0.08, 1.0],
    [38.0,   0.13, -0.04,  0.85, 0.03, 0.0, 0.20, 2.0],
    [56.0,   0.35,  0.25,  1.20, 0.14, 0.0, 0.88, 1.0],
    [70.0,   0.22,  0.12,  0.80, 0.08, 0.0, 0.40, 1.0],
    [84.0,  -0.06, -0.25,  1.00, 0.01, 0.0, 0.10, 1.0],
    [104.0, -0.10, -0.33,  1.10, 0.02, 0.0, 0.10, 1.0],
    [122.0, -0.04, -0.08,  0.70, 0.00, 1.0, 0.00, 1.0],
    [138.0,  0.09,  0.10,  0.90, 0.03, 1.0, 0.00, 1.0],
    [152.0,  0.01, -0.14,  0.90, 0.00, 0.0, 0.15, 2.0],
    [164.0,  0.24,  0.16,  1.00, 0.10, 0.0, 0.62, 1.0],
    [180.0,  0.40,  0.28,  1.30, 0.17, 0.0, 1.00, 1.0],
    [196.0,  0.30,  0.20,  1.00, 0.12, 0.0, 0.80, 1.0],
    [210.0, -0.12, -0.36,  1.10, 0.02, 0.0, 0.10, 2.0],
    [226.0, -0.32, -0.16,  0.40, 0.00, 0.45, 0.10, 2.0],
    [254.0, -1.33,  0.08,  0.25, 0.00, 0.0, 0.10, 2.0],
    [280.0, -1.33,  0.08,  0.12, 0.00, 0.0, 0.10, 2.0],
]

SKIN_PALETTE = {
    "stone": 0xA3A79E,
    "granite": 0xCC917B,
    "andesite": 0xAAADAF,
    "diorite": 0xE8E7DF,
    "sandstone": 0xEBDA9F,
    "red_sandstone": 0xDC9056,
    "calcite": 0xF2F0E6,
    "deepslate": 0x737985,
    "tuff": 0x989F85,
    "dripstone_block": 0xB08963,
    "grass_block": 0x7EC547,
    "oak_log": 0xBF9865,
    "spruce_log": 0x8B633B,
    "birch_log": 0xE3DBBC,
    "jungle_log": 0xB28050,
    "acacia_log": 0xB68255,
    "dark_oak_log": 0x7A5637,
    "mangrove_log": 0x895E4E,
    "cherry_log": 0xCD948A,
    "pale_oak_log": 0xD1C7AA,
    "poplar_log": 0xA79174,
    "oak_leaves": 0x6BB53C,
    "spruce_leaves": 0x64A46F,
    "birch_leaves": 0x8DC05B,
    "jungle_leaves": 0x3EC832,
    "acacia_leaves": 0x8ABF42,
    "dark_oak_leaves": 0x458D37,
    "mangrove_leaves": 0x64AE4C,
    "cherry_leaves": 0xF3AFCB,
    "pale_oak_leaves": 0x96AD8E,
    "red_poplar_leaves": 0xDC5339,
    "orange_poplar_leaves": 0xF29032,
    "yellow_poplar_leaves": 0xEED04A,
    "azalea_leaves": 0x69B846,
    "flowering_azalea_leaves": 0xE59EC1,
    "packed_ice": 0x95C5F6,
    "air": 0xD0E7F2,
}
FLOWERING_BELLY_TINT = (0.99, 0.82, 0.89)


# ---------------------------------------------------------------------------
# Meridian profile (polar parameter alpha in [0, pi], bottom -> top)
# ---------------------------------------------------------------------------

MERIDIAN = [
    (0.00, 0.380, 0.000),
    (0.26, 0.402, 0.205),
    (0.52, 0.448, 0.358),
    (0.80, 0.520, 0.476),
    (1.06, 0.612, 0.554),
    (1.28, 0.720, 0.598),
    (1.46, 0.845, 0.614),
    (1.64, 0.982, 0.594),
    (1.80, 1.115, 0.540),
    (1.96, 1.238, 0.478),
    (2.12, 1.358, 0.423),
    (2.28, 1.468, 0.388),
    (2.42, 1.562, 0.381),
    (2.54, 1.652, 0.376),
    (2.68, 1.756, 0.349),
    (2.82, 1.855, 0.288),
    (2.96, 1.940, 0.192),
    (3.07, 1.985, 0.096),
    (math.pi, 2.000, 0.000),
]


def pchip_slopes(xs, ys):
    xs = np.asarray(xs, dtype=float)
    ys = np.asarray(ys, dtype=float)
    h = np.diff(xs)
    d = np.diff(ys) / h
    n = len(xs)
    m = np.zeros(n)
    for k in range(1, n - 1):
        if d[k - 1] * d[k] <= 0:
            m[k] = 0.0
        else:
            w1, w2 = 2 * h[k] + h[k - 1], h[k] + 2 * h[k - 1]
            m[k] = (w1 + w2) / (w1 / d[k - 1] + w2 / d[k])
    for idx, h0, h1, d0, d1 in ((0, h[0], h[1], d[0], d[1]), (n - 1, h[-1], h[-2], d[-1], d[-2])):
        val = ((2 * h0 + h1) * d0 - h0 * d1) / (h0 + h1)
        if val * d0 <= 0:
            val = 0.0
        elif d0 * d1 < 0 and abs(val) > 3 * abs(d0):
            val = 3 * d0
        m[idx] = val
    return m


def hermite_interp(xs, ys, ms, x):
    x = np.clip(x, xs[0], xs[-1])
    idx = np.clip(np.searchsorted(xs, x, side="right") - 1, 0, len(xs) - 2)
    h = xs[idx + 1] - xs[idx]
    t = (x - xs[idx]) / h
    return ((2 * t ** 3 - 3 * t ** 2 + 1) * ys[idx] + (t ** 3 - 2 * t ** 2 + t) * h * ms[idx]
            + (-2 * t ** 3 + 3 * t ** 2) * ys[idx + 1] + (t ** 3 - t ** 2) * h * ms[idx + 1])


_MA = np.array([p[0] for p in MERIDIAN])
_MY = np.array([p[1] for p in MERIDIAN])
_MR = np.array([p[2] for p in MERIDIAN])
_MY_M = pchip_slopes(_MA, _MY)
_MR_M = pchip_slopes(_MA, _MR)

LUT_N = 1024
LUT_ALPHA = np.linspace(0.0, math.pi, LUT_N)
LUT_Y = hermite_interp(_MA, _MY, _MY_M, LUT_ALPHA)
LUT_R = hermite_interp(_MA, _MR, _MR_M, LUT_ALPHA)


def zc_of_y(y):
    belly = 0.055 * math.exp(-((y - 0.90) / 0.40) ** 2)
    chest = -0.020 * math.exp(-((y - 1.34) / 0.18) ** 2)
    head = 0.045 / (1.0 + math.exp(-(y - 1.48) * 14.0))
    return belly + chest + head


LUT_ZC = np.array([zc_of_y(float(y)) for y in LUT_Y])


def profile_at_y(y):
    idx = np.clip(np.searchsorted(LUT_Y, y) - 1, 0, LUT_N - 2)
    y0, y1 = LUT_Y[idx], LUT_Y[idx + 1]
    f = 0.0 if y1 <= y0 else float(np.clip((y - y0) / (y1 - y0), 0.0, 1.0))
    r = float(LUT_R[idx] + (LUT_R[idx + 1] - LUT_R[idx]) * f)
    zc = float(LUT_ZC[idx] + (LUT_ZC[idx + 1] - LUT_ZC[idx]) * f)
    return r, zc


def surface_point(theta, alpha):
    u = (float(np.clip(alpha, 0.0, math.pi)) / math.pi) * (LUT_N - 1)
    i = min(int(u), LUT_N - 2)
    f = u - i
    y = float(LUT_Y[i] + (LUT_Y[i + 1] - LUT_Y[i]) * f)
    r = float(LUT_R[i] + (LUT_R[i + 1] - LUT_R[i]) * f)
    zc = float(LUT_ZC[i] + (LUT_ZC[i + 1] - LUT_ZC[i]) * f)
    rz = r * 0.92
    return np.array([r * math.sin(theta), y, zc + rz * math.cos(theta)], dtype=float)


def surface_normal(theta, alpha):
    e = 1e-3
    dth = (surface_point(theta + e, alpha) - surface_point(theta - e, alpha)) / (2 * e)
    a0, a1 = max(0.0, alpha - e), min(math.pi, alpha + e)
    da = (surface_point(theta, a1) - surface_point(theta, a0)) / (a1 - a0)
    n = np.cross(dth, da)
    return n / max(np.linalg.norm(n), 1e-9)


def surface_front_at(x, y):
    r, _ = profile_at_y(y)
    s = max(-0.95, min(0.95, x / max(r, 1e-4)))
    theta = math.asin(s)
    alpha_a = float(np.interp(y, LUT_Y, LUT_ALPHA))
    return surface_point(theta, alpha_a), surface_normal(theta, alpha_a)


def smoothstep(a, b, x):
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def lerp_val(a, b, t):
    return a + (b - a) * t


# ---------------------------------------------------------------------------
# Row-major 4x4 helpers (identical math to Java SmoothNaiwaModel)
# ---------------------------------------------------------------------------

def m_trans(x, y, z):
    m = np.eye(4, dtype=float)
    m[0, 3], m[1, 3], m[2, 3] = x, y, z
    return m


def m_rot_x(rad):
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[1, 0, 0, 0], [0, c, -s, 0], [0, s, c, 0], [0, 0, 0, 1]], dtype=float)


def m_rot_y(rad):
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[c, 0, s, 0], [0, 1, 0, 0], [-s, 0, c, 0], [0, 0, 0, 1]], dtype=float)


def m_rot_z(rad):
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], dtype=float)


def m_apply_point(m, p):
    v = m @ np.array([p[0], p[1], p[2], 1.0])
    return v[:3]


def m_apply_points(m, pts):
    hom = np.hstack([pts, np.ones((len(pts), 1))])
    return (hom @ m.T)[:, :3]


def m_apply_dir(m, d):
    return m[:3, :3] @ np.asarray(d, float)


def m_apply_dirs(m, ds):
    return ds @ m[:3, :3].T


# ---------------------------------------------------------------------------
# Torso static template + cached vectorized arrays
# ---------------------------------------------------------------------------

NR_RINGS = 60
NA_SEGS = 56
BELLY_C = np.array([0.0, 0.90, 0.06])
TORSO_CACHE = None


def tile_uv(name):
    x, y, w, h = TILES[name]
    pad = 1.0
    return np.array([(x + pad) / ATLAS_SIZE, (y + pad) / ATLAS_SIZE,
                     (x + w - pad) / ATLAS_SIZE, (y + h - pad) / ATLAS_SIZE])


def build_torso_template():
    verts = []
    quads = []
    bx, by, bw, bh = TILES["body"]
    body_u0, body_v0 = bx / ATLAS_SIZE, by / ATLAS_SIZE
    body_u1, body_v1 = (bx + bw) / ATLAS_SIZE, (by + bh) / ATLAS_SIZE
    alphas = np.linspace(0.0018, math.pi - 0.0018, NR_RINGS + 1)
    for alpha in alphas:
        y = float(hermite_interp(_MA, _MY, _MY_M, alpha))
        hw = smoothstep(1.25, 1.48, y)
        bsw = 1.0 - smoothstep(1.15, 1.45, y)
        ao = 1.0 - 0.07 * math.exp(-((y - 0.48) / 0.13) ** 2) - 0.03 * math.exp(-((y - 1.36) / 0.09) ** 2)
        for j in range(NA_SEGS + 1):
            theta = 2.0 * math.pi * j / NA_SEGS
            p = surface_point(theta, alpha)
            n = surface_normal(theta, alpha)
            dth = abs((theta + math.pi) % (2 * math.pi) - math.pi)
            e = math.sqrt((dth / 1.05) ** 2 + ((y - 0.95) / 0.43) ** 2)
            belly_f = 1.0 - smoothstep(0.80, 1.05, e)
            u = body_u0 + 0.006 + (body_u1 - body_u0 - 0.012) * (j / NA_SEGS)
            v = body_v0 + 0.006 + (body_v1 - body_v0 - 0.012) * ((y - 0.38) / (2.0 - 0.38))
            verts.append([p[0], p[1], p[2], n[0], n[1], n[2], u, v, hw, belly_f, bsw, ao])
    stride = NA_SEGS + 1
    for i in range(NR_RINGS):
        for j in range(NA_SEGS):
            v00 = i * stride + j
            quads.append([v00, v00 + 1, v00 + stride + 1, v00 + stride])
    return np.array(verts, dtype=np.float32), np.array(quads, dtype=np.int32)


# ---------------------------------------------------------------------------
# Quad builder
# ---------------------------------------------------------------------------

def rgba4(c, alpha=None):
    if len(c) == 4:
        return (int(c[0]), int(c[1]), int(c[2]), int(c[3] if alpha is None else alpha))
    return (int(c[0]), int(c[1]), int(c[2]), int(255 if alpha is None else alpha))


def add_quad(out, p0, p1, p2, p3, n0, n1, n2, n3, uvs, c0, c1=None, c2=None, c3=None):
    c0 = rgba4(c0)
    c1 = c0 if c1 is None else rgba4(c1)
    c2 = c0 if c2 is None else rgba4(c2)
    c3 = c0 if c3 is None else rgba4(c3)
    out.append((
        (np.asarray(p0, float), np.asarray(n0, float), uvs[0], c0),
        (np.asarray(p1, float), np.asarray(n1, float), uvs[1], c1),
        (np.asarray(p2, float), np.asarray(n2, float), uvs[2], c2),
        (np.asarray(p3, float), np.asarray(n3, float), uvs[3], c3),
    ))


def rgb_lerp(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def skin_colors(skin):
    base_hex = SKIN_PALETTE.get(skin or "stone", SKIN_PALETTE["stone"])
    base = ((base_hex >> 16) & 255, (base_hex >> 8) & 255, base_hex & 255)
    lift = tuple(min(255.0, c + (252 - c) * 0.58) for c in base)
    cream = tuple(min(255.0, base[i] * 0.38 + lift[i] * 0.62) for i in range(3))
    if skin == "flowering_azalea_leaves":
        cream = tuple(min(255.0, base[i] * 0.28 + 255.0 * FLOWERING_BELLY_TINT[i] * 0.72) for i in range(3))
    hr = min(255.0, (base[0] * 0.30 + 82 * 0.52) * 1.08)
    hg = min(255.0, (base[1] * 0.30 + 80 * 0.52) * 1.08)
    hb = min(255.0, (base[2] * 0.30 + 58 * 0.52) * 1.08)
    return base, cream, (hr, hg, hb)


def bezier3(p0, p1, p2, p3, t):
    u = 1.0 - t
    return u ** 3 * p0 + 3 * u * u * t * p1 + 3 * u * t * t * p2 + t ** 3 * p3


def belly_scale_point(p, sx, sy, sz):
    w = 1.0 - smoothstep(1.15, 1.45, p[1])
    ax = 1.0 + (sx - 1.0) * w
    ay = 1.0 + (sy - 1.0) * w
    az = 1.0 + (sz - 1.0) * w
    return np.array([BELLY_C[0] + (p[0] - BELLY_C[0]) * ax,
                     BELLY_C[1] + (p[1] - BELLY_C[1]) * ay,
                     BELLY_C[2] + (p[2] - BELLY_C[2]) * az])


def add_tube(out, centers, radii, segs, col_start, col_end, alpha=255):
    n = len(centers) - 1
    tangents = []
    for i in range(n + 1):
        t = centers[min(n, i + 1)] - centers[max(0, i - 1)]
        L = np.linalg.norm(t)
        tangents.append(t / L if L > 1e-8 else np.array([0.0, 1.0, 0.0]))
    up = np.array([0.0, 0.0, 1.0])
    if abs(np.dot(up, tangents[0])) > 0.9:
        up = np.array([1.0, 0.0, 0.0])
    u_prev = np.cross(tangents[0], up)
    u_prev /= max(np.linalg.norm(u_prev), 1e-8)
    uvs = tile_uv("body")
    rings_p, rings_n, rings_uv = [], [], []
    for i in range(n + 1):
        T = tangents[i]
        u = u_prev - np.dot(u_prev, T) * T
        u = u / max(np.linalg.norm(u), 1e-8)
        u_prev = u
        v = np.cross(T, u)
        t_frac = i / n
        slope = (radii[min(n, i + 1)] - radii[max(0, i - 1)]) / max(
            np.linalg.norm(centers[min(n, i + 1)] - centers[max(0, i - 1)]), 1e-5)
        rp, rn, ruv = [], [], []
        for k in range(segs + 1):
            phi = 2 * math.pi * k / segs
            d = math.cos(phi) * u + math.sin(phi) * v
            rp.append(centers[i] + radii[i] * d)
            nn = d - slope * T
            rn.append(nn / max(np.linalg.norm(nn), 1e-8))
            ruv.append((uvs[0] + (uvs[2] - uvs[0]) * (k / segs), uvs[1] + (uvs[3] - uvs[1]) * t_frac))
        rings_p.append(rp)
        rings_n.append(rn)
        rings_uv.append(ruv)
    for i in range(n):
        c0 = rgba4(rgb_lerp(col_start, col_end, i / n), alpha)
        c1 = rgba4(rgb_lerp(col_start, col_end, (i + 1) / n), alpha)
        for k in range(segs):
            add_quad(out, rings_p[i][k], rings_p[i][k + 1], rings_p[i + 1][k + 1], rings_p[i + 1][k],
                     rings_n[i][k], rings_n[i][k + 1], rings_n[i + 1][k + 1], rings_n[i + 1][k],
                     (rings_uv[i][k], rings_uv[i][k + 1], rings_uv[i + 1][k + 1], rings_uv[i + 1][k]), c0, c0, c1, c1)


def add_ellipsoid(out, center, ex, ey, ez, rx, ry, rz, color, segs_u=10, segs_v=18, squash_bottom=False, alpha=255):
    center = np.asarray(center, float)
    ex, ey, ez = np.asarray(ex, float), np.asarray(ey, float), np.asarray(ez, float)
    uvs = tile_uv("body")
    rings_p, rings_n, rings_uv = [], [], []
    for i in range(segs_u + 1):
        alpha_p = 0.002 + (math.pi - 0.004) * i / segs_u
        sa, ca = math.sin(alpha_p), math.cos(alpha_p)
        rp, rn, ruv = [], [], []
        for j in range(segs_v + 1):
            th = 2 * math.pi * j / segs_v
            dx, dy, dz = sa * math.sin(th), ca, sa * math.cos(th)
            dy_use = -((-dy) ** 0.72) if (squash_bottom and dy < 0) else dy
            p = center + ex * (rx * dx) + ey * (ry * dy_use) + ez * (rz * dz)
            n = ex * (dx / max(rx, 1e-4)) + ey * (dy_use / max(ry, 1e-4)) + ez * (dz / max(rz, 1e-4))
            if squash_bottom and dy_use < -0.35:
                n = n * 0.35 - ey * 0.65
            n = n / max(np.linalg.norm(n), 1e-8)
            rp.append(p)
            rn.append(n)
            ruv.append((uvs[0] + (uvs[2] - uvs[0]) * j / segs_v, uvs[1] + (uvs[3] - uvs[1]) * i / segs_u))
        rings_p.append(rp)
        rings_n.append(rn)
        rings_uv.append(ruv)
    for i in range(segs_u):
        for j in range(segs_v):
            add_quad(out, rings_p[i][j], rings_p[i + 1][j], rings_p[i + 1][j + 1], rings_p[i][j + 1],
                     rings_n[i][j], rings_n[i + 1][j], rings_n[i + 1][j + 1], rings_n[i][j + 1],
                     (rings_uv[i][j], rings_uv[i + 1][j], rings_uv[i + 1][j + 1], rings_uv[i][j + 1]), rgba4(color, alpha))


def add_decal(out, tile_name, cx, cy, hw, hh, matrix, color=(255, 255, 255), alpha=255, grid=10):
    u0, v0, u1, v1 = tile_uv(tile_name)
    uvs = np.array([[u0 + (u1 - u0) * i / grid, v0 + (v1 - v0) * j / grid]
                    for j in range(grid + 1) for i in range(grid + 1)])
    ps, ns = [], []
    for j in range(grid + 1):
        gy = 1.0 - 2.0 * j / grid
        for i in range(grid + 1):
            gx = -1.0 + 2.0 * i / grid
            p, n = surface_front_at(cx + gx * hw, cy + gy * hh)
            ps.append(p + n * 0.0075)
            ns.append(n)
    ps = m_apply_points(matrix, np.array(ps))
    ns = m_apply_dirs(matrix, np.array(ns))
    c = rgba4(color, alpha)
    for j in range(grid):
        for i in range(grid):
            a = j * (grid + 1) + i
            b, d = a + 1, a + grid + 1
            e = d + 1
            out.append(((ps[a], ns[a], uvs[a], c), (ps[b], ns[b], uvs[b], c),
                        (ps[e], ns[e], uvs[e], c), (ps[d], ns[d], uvs[d], c)))


# ---------------------------------------------------------------------------
# Pose evaluation (mirrored by Java SmoothNaiwaModel)
# ---------------------------------------------------------------------------

def sample_keyframes(t):
    k = KEYFRAMES
    if t <= k[0][0]:
        return list(k[0])
    for i in range(len(k) - 1):
        a, b = k[i], k[i + 1]
        if t <= b[0]:
            u = max(0.0, min(1.0, (t - a[0]) / (b[0] - a[0])))
            s = u * u * (3.0 - 2.0 * u)
            out = [t]
            for c in range(1, 7):
                out.append(a[c] + (b[c] - a[c]) * s)
            out.append(b[7] if u >= 0.5 else a[7])
            return out
    return list(k[-1])


def make_pose(behaviour, laugh_ticks, age=0.0, y_rot=0.0, x_rot=0.0, walk_pos=0.0, walk_speed=0.0,
              smoke=False, smoke_alpha=1.0):
    p = {
        "body_pitch": 0.0, "body_yaw": 0.0, "body_roll": 0.0,
        "head_pitch": 0.0, "head_yaw": 0.0, "head_roll": 0.0,
        "crouch": 0.0, "jiggle": 0.0, "arm_belly": 1.0, "arm_head": 0.0, "arm_leap": 0.0,
        "hand_gather": 0.0, "face_mode": 0, "blink": False, "walk_speed": 0.0, "walk_pos": 0.0,
        "alpha": int(max(0, min(255, round(smoke_alpha * 255)))) if smoke else 255,
        "smoke": smoke, "feature_rgb": (255, 255, 255),
    }
    if smoke:
        tt = 10.0 + (laugh_ticks % 202.0)
        k = sample_keyframes(tt)
        p.update(body_pitch=k[1] * 0.85, head_pitch=k[2] * 0.85, jiggle=k[3] * math.sin(laugh_ticks * 1.25) * 0.7,
                 crouch=k[4] * 0.7, arm_head=k[5], hand_gather=k[6], face_mode=int(k[7]))
        p["arm_belly"] = 1.0 - p["arm_head"]
        return p
    if behaviour == LEAP:
        pr = max(0.0, min(1.0, laugh_ticks / float(LEAP_TICKS)))
        air = math.sin(pr * math.pi)
        p.update(body_pitch=0.14 * air, head_pitch=-0.22 * air, arm_belly=0.0, arm_leap=1.0, jiggle=-0.8 * air, face_mode=2)
        return p
    if behaviour == LAUGH:
        k = sample_keyframes(laugh_ticks)
        jig = math.sin(laugh_ticks * 1.25)
        p.update(body_pitch=k[1] + 0.022 * k[3] * jig, head_pitch=k[2] - 0.028 * k[3] * jig,
                 head_roll=0.035 * math.sin(laugh_ticks * 0.23), crouch=k[4], jiggle=k[3] * jig,
                 arm_head=k[5], hand_gather=k[6], face_mode=int(k[7]))
        p["arm_belly"] = 1.0 - p["arm_head"]
        if laugh_ticks >= 254.0:
            settle = max(0.0, min(1.0, (laugh_ticks - 254.0) / 10.0))
            p["jiggle"] = -math.sin(settle * math.pi) * 0.6 * (1.0 - settle)
        return p
    p["head_pitch"] = x_rot * 0.017453292 * 0.8 + math.sin(age * 0.14) * 0.045
    p["head_yaw"] = max(-0.6, min(0.6, y_rot * 0.017453292))
    p["jiggle"] = math.sin(age * 0.09) * 0.16
    p["walk_pos"] = walk_pos
    p["walk_speed"] = min(walk_speed, 1.0)
    p["blink"] = (int(age) + 37) % 95 < 4
    p["face_mode"] = 0
    return p


def torso_bones(pose):
    hip_y = 0.62 - pose["crouch"]
    B = (m_trans(0, hip_y - 0.62, 0) @ m_trans(0, 0.62, 0) @ m_rot_x(pose["body_pitch"])
         @ m_rot_y(pose["body_yaw"]) @ m_rot_z(pose["body_roll"]) @ m_trans(0, -0.62, 0))
    neck = (0.0, 1.40, 0.03)
    H_local = m_trans(*neck) @ m_rot_x(pose["head_pitch"]) @ m_rot_y(-pose["head_yaw"]) @ m_rot_z(pose["head_roll"]) @ m_trans(-neck[0], -neck[1], -neck[2])
    H = B @ H_local
    return B, H


def build_torso_posed(pose, base, cream, alpha):
    arr, qidx = TORSO_CACHE
    B, H = torso_bones(pose)
    sx, sy, sz = 1.0 + 0.045 * pose["jiggle"], 1.0 - 0.030 * pose["jiggle"], 1.0 + 0.060 * pose["jiggle"]
    bsw = arr[:, 10:11]
    ax = 1.0 + (sx - 1.0) * bsw
    ay = 1.0 + (sy - 1.0) * bsw
    az = 1.0 + (sz - 1.0) * bsw
    sc = np.hstack([(BELLY_C[0] + (arr[:, 0:1] - BELLY_C[0]) * ax),
                    (BELLY_C[1] + (arr[:, 1:2] - BELLY_C[1]) * ay),
                    (BELLY_C[2] + (arr[:, 2:3] - BELLY_C[2]) * az)])
    ns = np.column_stack([arr[:, 3] / ax[:, 0], arr[:, 4] / ay[:, 0], arr[:, 5] / az[:, 0]])
    ns /= np.maximum(np.linalg.norm(ns, axis=1, keepdims=True), 1e-8)
    pB, pH = m_apply_points(B, sc), m_apply_points(H, sc)
    hw = arr[:, 8:9]
    pos = pB + (pH - pB) * hw
    nB, nH = m_apply_dirs(B, ns), m_apply_dirs(H, ns)
    nb = nB + (nH - nB) * hw
    nb /= np.maximum(np.linalg.norm(nb, axis=1, keepdims=True), 1e-8)
    min_y = float(pos[:, 1].min())
    lift = max(0.0, 0.035 - min_y)
    pos[:, 1] += lift
    bf = arr[:, 9:10]
    ao = arr[:, 11:12]
    rgb = (np.array(base) + (np.array(cream) - np.array(base)) * bf) * ao
    rgba = np.clip(np.round(rgb), 0, 255).astype(int)
    uvs = [(float(arr[i][6]), float(arr[i][7])) for i in range(len(arr))]
    vlist = np.empty(len(arr), dtype=object)
    for i in range(len(arr)):
        c = rgba[i]
        vlist[i] = (pos[i], nb[i], uvs[i], (int(c[0]), int(c[1]), int(c[2]), alpha))
    return vlist[qidx].tolist(), lift, B, H


def build_posed_quads(pose, base_rgb, cream_rgb, hand_rgb, alpha=None, feature_rgb=None, include_crown=True):
    alpha = pose["alpha"] if alpha is None else alpha
    fcol = feature_rgb if feature_rgb is not None else pose.get("feature_rgb", (255, 255, 255))
    q, lift, B0, H0 = build_torso_posed(pose, base_rgb, cream_rgb, alpha)
    L = m_trans(0, lift, 0)
    B, H = L @ B0, L @ H0

    wB, wH_arm, wL = pose["arm_belly"], pose["arm_head"], pose["arm_leap"]
    wsum = max(wB + wH_arm + wL, 1e-5)
    wB, wH_arm, wL = wB / wsum, wH_arm / wsum, wL / wsum
    gather = pose["hand_gather"]
    arm_head_skin = min(1.0, wH_arm + 0.4 * wL)
    sx, sy, sz = 1.0 + 0.045 * pose["jiggle"], 1.0 - 0.030 * pose["jiggle"], 1.0 + 0.060 * pose["jiggle"]

    for side in (-1.0, 1.0):
        hx = lerp_val(0.145, 0.095, gather)
        hy = lerp_val(0.97, 0.86, gather)
        hp0, hpN = surface_front_at(hx, hy)
        s_b = np.array([side * 0.30, 1.32, 0.03])
        p1_b = np.array([side * 0.56, 1.13, 0.12])
        p2_y = lerp_val(0.97, 0.86, gather)
        p2_b = np.array([side * 0.50, p2_y, surface_front_at(side * 0.42, p2_y)[0][2] + 0.03])
        h_b = np.array([side * hx, hy, hp0[2] + 0.035])
        s_b, p1_b, p2_b, h_b = [belly_scale_point(v, sx, sy, sz) for v in (s_b, p1_b, p2_b, h_b)]

        s_h = np.array([side * 0.30, 1.32, 0.03])
        p1_h = np.array([side * 0.61, 1.50, 0.06])
        p2_h = np.array([side * 0.52, 1.73, 0.16])
        h_h = np.array([side * 0.27, 1.77, 0.19])

        s_l = np.array([side * 0.30, 1.32, 0.03])
        p1_l = np.array([side * 0.64, 1.50, 0.05])
        p2_l = np.array([side * 0.72, 1.76, 0.08])
        h_l = np.array([side * 0.67, 1.95, 0.11])

        S = wB * s_b + wH_arm * s_h + wL * s_l
        P1 = wB * p1_b + wH_arm * p1_h + wL * p1_l
        P2 = wB * p2_b + wH_arm * p2_h + wL * p2_l
        Hand = wB * h_b + wH_arm * h_h + wL * h_l

        steps = 24
        centers = [bezier3(S, P1, P2, Hand, i / steps) for i in range(steps + 1)]
        radii = [lerp_val(0.102, 0.066, i / steps) + 0.012 * math.sin(math.pi * (i / steps)) for i in range(steps + 1)]
        centers_w = [m_apply_point(B, c) * (1 - arm_head_skin) + m_apply_point(H, c) * arm_head_skin for c in centers]
        arm_col = tuple(c * 0.99 for c in base_rgb)
        add_tube(q, centers_w, radii, 16, arm_col, arm_col, alpha)

        T_end = centers_w[-1] - centers_w[-2]
        T_end /= max(np.linalg.norm(T_end), 1e-6)
        N_raw = m_apply_dir(B, hpN)
        ez_h = N_raw - np.dot(N_raw, T_end) * T_end * 0.35
        ez_h /= max(np.linalg.norm(ez_h), 1e-6)
        up = np.array([0.0, 1.0, 0.0])
        ey_h = up - np.dot(up, ez_h) * ez_h
        ey_h /= max(np.linalg.norm(ey_h), 1e-6)
        ex_h = np.cross(ey_h, ez_h)
        hcenter = centers_w[-1] + T_end * 0.008 + ez_h * 0.012
        add_ellipsoid(q, hcenter, ex_h, ey_h, ez_h, 0.098, 0.112, 0.072, hand_rgb, segs_u=10, segs_v=18, alpha=alpha)

    lie = smoothstep(-0.65, -1.30, pose["body_pitch"])
    walk_sp = pose["walk_speed"]
    walk_p = pose["walk_pos"]
    for side, phase in ((-1.0, 0.0), (1.0, math.pi)):
        hip_local = np.array([side * 0.23, 0.58, 0.0])
        hip_w = m_apply_point(B, hip_local)
        swing = math.sin(walk_p * 0.6662 + phase) * 0.55 * walk_sp
        foot_lift = max(0.0, math.cos(walk_p * 0.6662 + phase)) * 0.09 * walk_sp
        ax = side * (0.25 + 0.035 * min(pose["crouch"] / 0.17, 1.0) + 0.05 * lie)
        az_f = lerp_val(0.02, 0.78, lie) + swing * 0.32
        ankle = np.array([ax, 0.10 + foot_lift + 0.05 * lie, az_f])
        knee = np.array([lerp_val(ax, hip_w[0], 0.45), lerp_val(ankle[1], hip_w[1], 0.55), (ankle[2] + hip_w[2]) * 0.5 + 0.035 + 0.22 * lie])
        steps_l = 12
        lc = [(1 - t) ** 2 * hip_w + 2 * (1 - t) * t * knee + t ** 2 * ankle for t in [i / steps_l for i in range(steps_l + 1)]]
        lr = [lerp_val(0.136, 0.088, i / steps_l) for i in range(steps_l + 1)]
        add_tube(q, lc, lr, 14, base_rgb, base_rgb, alpha)

        toe_dir = np.array([side * 0.10, 0.24 * lie, 1.0])
        ez_f = toe_dir / np.linalg.norm(toe_dir)
        ey_f = np.array([0.0, 1.0, 0.0])
        ey_f = ey_f - np.dot(ey_f, ez_f) * ez_f
        ey_f /= np.linalg.norm(ey_f)
        ex_f = np.cross(ey_f, ez_f)
        f_before = len(q)
        foot_center = np.array([ax, 0.068 + foot_lift + 0.04 * lie, az_f + 0.065])
        add_ellipsoid(q, foot_center, ex_f, ey_f, ez_f, 0.114, 0.074, 0.182, hand_rgb, segs_u=10, segs_v=18, squash_bottom=True, alpha=alpha)
        min_fy = min(v[0][1] for quad in q[f_before:] for v in quad)
        target_min = foot_lift + 0.04 * lie
        dy_f = target_min - min_fy
        for qi in range(f_before, len(q)):
            q[qi] = tuple((np.array([v[0][0], v[0][1] + dy_f, v[0][2]]), v[1], v[2], v[3]) for v in q[qi])

    face_mode = pose["face_mode"]
    eye_tile = "eye_open" if (face_mode != 1 and not pose["blink"]) else "eye_shut"
    for side in (-1.0, 1.0):
        add_decal(q, eye_tile, side * 0.122, 1.80, 0.064, 0.068, H, fcol, alpha, grid=10)
    if face_mode == 0:
        add_decal(q, "mouth_smile", 0.0, 1.59, 0.090, 0.050, H, fcol, alpha, grid=10)
    else:
        add_decal(q, "mouth_open", 0.0, 1.575, 0.180, 0.145, H, fcol, alpha, grid=14)

    if include_crown and not pose["smoke"]:
        crown = pose.get("crown", "")
        skin = pose.get("skin", "")
        grass_rgb = pose.get("grass_rgb", 0x91BD59)
        if crown == "snow" and skin == "grass_block":
            uvs = tile_uv("body")
            rows_p, rows_n, rows_uv = [], [], []
            for ri in range(11):
                y = lerp_val(1.86, 1.992, ri / 10)
                alpha_a = np.interp(y, LUT_Y, LUT_ALPHA)
                rp, rn, ruv = [], [], []
                for j in range(33):
                    th = 2 * math.pi * j / 32
                    n_rest = surface_normal(th, alpha_a)
                    p_rest = surface_point(th, alpha_a) + n_rest * 0.022
                    rp.append(m_apply_point(H, p_rest))
                    rn.append(m_apply_dir(H, n_rest))
                    ruv.append((uvs[0] + (uvs[2] - uvs[0]) * j / 32, uvs[1] + (uvs[3] - uvs[1]) * ri / 10))
                rows_p.append(rp); rows_n.append(rn); rows_uv.append(ruv)
            for ri in range(10):
                for j in range(32):
                    add_quad(q, rows_p[ri][j], rows_p[ri][j + 1], rows_p[ri + 1][j + 1], rows_p[ri + 1][j],
                             rows_n[ri][j], rows_n[ri][j + 1], rows_n[ri + 1][j + 1], rows_n[ri + 1][j],
                             (rows_uv[ri][j], rows_uv[ri][j + 1], rows_uv[ri + 1][j + 1], rows_uv[ri + 1][j]), (244, 248, 252, 255))
        elif skin == "grass_block":
            gc = ((grass_rgb >> 16) & 255, (grass_rgb >> 8) & 255, grass_rgb & 255)
            for bx, bz, bend, hgt in ((-0.05, 0.03, -0.06, 0.17), (0.05, 0.02, 0.07, 0.20), (0.0, -0.05, 0.02, 0.15)):
                cs = [m_apply_point(H, np.array([bx + bend * (i / 6) ** 2, 1.955 + (hgt - 0.05) * (i / 6), bz])) for i in range(7)]
                rs = [lerp_val(0.026, 0.005, i / 6) for i in range(7)]
                add_tube(q, cs, rs, 8, gc, gc)
        if skin.endswith("_log"):
            leaf_c = (112, 184, 71)
            for side in (-1.0, 1.0):
                ey = np.array([side * 0.84, 0.50, 0.16])
                ey /= np.linalg.norm(ey)
                ez = np.array([0.0, 0.0, 1.0])
                ex = np.cross(ey, ez)
                ex /= np.linalg.norm(ex)
                ez = np.cross(ex, ey)
                c_rest = np.array([side * 0.31, 1.80, 0.06]) + ex * 0.035
                c = m_apply_point(H, c_rest)
                add_ellipsoid(q, c, m_apply_dir(H, ex), m_apply_dir(H, ey), m_apply_dir(H, ez),
                              0.036, 0.095, 0.022, leaf_c, segs_u=8, segs_v=12)
    return q


# ---------------------------------------------------------------------------
# Verification across full animation range (ground contact, normals, UVs)
# ---------------------------------------------------------------------------

def verify_geometry():
    worst_min_y = 1e9
    worst_info = None
    non_unit_n = 0
    bad_uv = 0
    for behaviour in (NORMAL, LAUGH, LEAP):
        ts = range(0, LAUGH_TICKS + 1, 2) if behaviour == LAUGH else (range(0, LEAP_TICKS + 1, 1) if behaviour == LEAP else range(0, 300, 3))
        for t in ts:
            p = make_pose(behaviour, float(t), age=float(t), walk_pos=float(t), walk_speed=1.0 if behaviour == NORMAL else 0.0)
            p["skin"] = "oak_log"
            q = build_posed_quads(p, *skin_colors("oak_log"))
            mny = min(v[0][1] for quad in q for v in quad)
            if mny < worst_min_y:
                worst_min_y = mny
                worst_info = (behaviour, t)
            for quad in q:
                for v in quad:
                    if abs(float(np.linalg.norm(v[1])) - 1.0) > 1e-3:
                        non_unit_n += 1
                    if not (0.0 <= v[2][0] <= 1.0 and 0.0 <= v[2][1] <= 1.0):
                        bad_uv += 1
    print(f"VERIFY ground min Y over all behaviours/frames = {worst_min_y:.5f} at {worst_info}, non-unit normals={non_unit_n}, bad UVs={bad_uv}")
    assert worst_min_y >= -1e-4, f"geometry penetrates ground: {worst_min_y} at {worst_info}"
    assert non_unit_n == 0 and bad_uv == 0


# ---------------------------------------------------------------------------
# Atlas PNG (1024x1024, 4x supersampled)
# ---------------------------------------------------------------------------

def make_atlas():
    SS = 4
    img = Image.new("RGBA", (ATLAS_SIZE, ATLAS_SIZE), (0, 0, 0, 0))
    bx, by, bw, bh = TILES["body"]
    rng = np.random.default_rng(20261229)
    n1 = np.array(Image.fromarray((rng.random((32, 32)) * 255).astype(np.uint8)).resize((bw, bh), Image.BICUBIC), dtype=float) / 255.0
    n2 = np.array(Image.fromarray((rng.random((128, 128)) * 255).astype(np.uint8)).resize((bw, bh), Image.BICUBIC), dtype=float) / 255.0
    grain = np.clip(245.0 + (n1 - 0.5) * 6.0 + (n2 - 0.5) * 6.0, 234, 252).astype(np.uint8)
    img.paste(Image.fromarray(np.stack([grain, grain, grain, np.full_like(grain, 255)], axis=-1), "RGBA"), (bx, by))

    def paste_tile(canvas, name):
        x, y, w, h = TILES[name]
        img.paste(canvas.resize((w, h), Image.LANCZOS), (x, y))

    S = 256 * SS
    eye = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ed = ImageDraw.Draw(eye)
    cx = cy = S / 2
    R = S * 0.37
    ed.ellipse([cx - R - S * 0.02, cy - R - S * 0.02, cx + R + S * 0.02, cy + R + S * 0.02], fill=(45, 88, 42, 255))
    for i in range(36, 0, -1):
        f = i / 36
        rr = R * f
        col = (int(106 * (1 - f) + 62 * f), int(202 * (1 - f) + 160 * f), int(92 * (1 - f) + 56 * f), 255)
        ed.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=col)
    pr = R * 0.43
    px, py = cx - R * 0.04, cy + R * 0.04
    ed.ellipse([px - pr, py - pr * 1.08, px + pr, py + pr * 1.08], fill=(24, 30, 24, 255))
    gr = R * 0.19
    gx, gy = px - R * 0.17, py - R * 0.20
    ed.ellipse([gx - gr, gy - gr, gx + gr, gy + gr], fill=(255, 255, 255, 246))
    gr2 = R * 0.085
    gx2, gy2 = px + R * 0.20, py + R * 0.23
    ed.ellipse([gx2 - gr2, gy2 - gr2, gx2 + gr2, gy2 + gr2], fill=(255, 255, 255, 215))
    paste_tile(eye, "eye_open")

    shut = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shut)
    arc = [(S * 0.5 + u * S * 0.33, S * 0.57 - (1 - u * u) * S * 0.17) for u in np.linspace(-1, 1, 65)]
    sd.line(arc, fill=(54, 76, 34, 255), width=int(S * 0.085), joint="curve")
    for (px, py) in (arc[0], arc[-1]):
        r = S * 0.0425
        sd.ellipse([px - r, py - r, px + r, py + r], fill=(54, 76, 34, 255))
    paste_tile(shut, "eye_shut")

    sm = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sm)
    pts = [(S * 0.5 + u * S * 0.30, S * 0.56 - (u * u) * S * 0.13) for u in np.linspace(-1, 1, 65)]
    sd.line(pts, fill=(68, 54, 34, 255), width=int(S * 0.055), joint="curve")
    for (px, py) in (pts[0], pts[-1]):
        r = S * 0.0275
        sd.ellipse([px - r, py - r, px + r, py + r], fill=(68, 54, 34, 255))
    paste_tile(sm, "mouth_smile")

    mo = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    md = ImageDraw.Draw(mo)
    outline = []
    for i in range(200):
        th = 2 * math.pi * i / 200
        ct, st = math.cos(th), math.sin(th)
        width_k = 0.86 - 0.14 * st
        outline.append((S * 0.5 + ct * S * 0.42 * width_k, S * 0.50 + st * S * 0.42 * (1.0 if st < 0 else 1.06)))
    md.polygon(outline, fill=(54, 26, 28, 255))
    cav_center = (S * 0.5, S * 0.51)
    for k in range(28, 0, -1):
        f = 0.95 * k / 28
        t = k / 28.0
        poly = [(cav_center[0] + (x - cav_center[0]) * f, cav_center[1] + (y - cav_center[1]) * f) for x, y in outline]
        md.polygon(poly, fill=(int(64 + (38 - 64) * t), int(22 + (12 - 22) * t), int(28 + (18 - 28) * t), 255))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).polygon([(cav_center[0] + (x - cav_center[0]) * 0.93, cav_center[1] + (y - cav_center[1]) * 0.93) for x, y in outline], fill=255)
    tongue = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    td = ImageDraw.Draw(tongue)
    td.ellipse([S * 0.24, S * 0.64, S * 0.76, S * 1.12], fill=(232, 116, 132, 255))
    td.ellipse([S * 0.29, S * 0.66, S * 0.71, S * 1.06], fill=(242, 138, 150, 255))
    mo.paste(tongue, (0, 0), Image.composite(tongue.getchannel("A"), Image.new("L", (S, S), 0), mask))
    teeth = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(teeth).pieslice([S * 0.14, S * 0.06, S * 0.86, S * 0.62], 180, 360, fill=(248, 243, 226, 255))
    mo.paste(teeth, (0, 0), Image.composite(teeth.getchannel("A"), Image.new("L", (S, S), 0), mask))
    paste_tile(mo, "mouth_open")

    TEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    img.save(TEX_PATH)
    return img


def write_binary_and_spec():
    global TORSO_CACHE
    arr, qidx = build_torso_template()
    TORSO_CACHE = (arr, qidx)
    BIN_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(BIN_PATH, "wb") as f:
        f.write(b"NSM3")
        f.write(struct.pack("<i", len(arr)))
        f.write(struct.pack("<i", len(qidx)))
        f.write(arr.astype("<f4").tobytes())
        f.write(qidx.astype("<i4").tobytes())
        f.write(struct.pack("<i", LUT_N))
        f.write(np.stack([LUT_Y, LUT_R, LUT_ZC], axis=-1).astype("<f4").tobytes())

    L = [
        "package dev.naiwadiversity.client;",
        "",
        "/** Generated by tools/smooth_naiwa.py. Shared palette, atlas tiles and reference laugh keyframes. */",
        "public final class SmoothNaiwaSpec {",
        "    private SmoothNaiwaSpec() {}",
        "    public static final int ATLAS_SIZE = 1024;",
        "    public static final float[] TILE_BODY = tile(0, 0, 512, 512);",
        "    public static final float[] TILE_EYE_OPEN = tile(0, 512, 256, 256);",
        "    public static final float[] TILE_EYE_SHUT = tile(256, 512, 256, 256);",
        "    public static final float[] TILE_MOUTH_SMILE = tile(512, 512, 256, 256);",
        "    public static final float[] TILE_MOUTH_OPEN = tile(768, 512, 256, 256);",
        "",
        "    private static float[] tile(float x, float y, float w, float h) {",
        "        return new float[]{(x + 1f) / ATLAS_SIZE, (y + 1f) / ATLAS_SIZE, (x + w - 1f) / ATLAS_SIZE, (y + h - 1f) / ATLAS_SIZE};",
        "    }",
        "",
        "    /** Columns: t, bodyPitch, headPitch, amp, crouch, armHead, handGather, faceMode. */",
        "    public static final float[][] KEYFRAMES = {",
    ]
    for row in KEYFRAMES:
        L.append("        {" + ", ".join(f"{v:.4f}f" for v in row) + "},")
    L += [
        "    };",
        "",
        "    /** Returns {baseR, baseG, baseB, bellyR, bellyG, bellyB, handR, handG, handB}. */",
        "    public static int[] palette(String skin) {",
        "        int base = baseColor(skin);",
        "        int br = base >> 16 & 255, bg = base >> 8 & 255, bb = base & 255;",
        "        int lr = Math.min(255, br + Math.round((252 - br) * 0.58f));",
        "        int lg = Math.min(255, bg + Math.round((252 - bg) * 0.58f));",
        "        int lb = Math.min(255, bb + Math.round((252 - bb) * 0.58f));",
        "        int cr = Math.round(br * 0.38f + lr * 0.62f), cg = Math.round(bg * 0.38f + lg * 0.62f), cb = Math.round(bb * 0.38f + lb * 0.62f);",
        "        if (\"flowering_azalea_leaves\".equals(skin)) {",
        "            cr = Math.round(br * 0.28f + 255f * 0.99f * 0.72f);",
        "            cg = Math.round(bg * 0.28f + 255f * 0.82f * 0.72f);",
        "            cb = Math.round(bb * 0.28f + 255f * 0.89f * 0.72f);",
        "        }",
        "        int hr = Math.min(255, Math.round((br * 0.30f + 82 * 0.52f) * 1.08f));",
        "        int hg = Math.min(255, Math.round((bg * 0.30f + 80 * 0.52f) * 1.08f));",
        "        int hb = Math.min(255, Math.round((bb * 0.30f + 58 * 0.52f) * 1.08f));",
        "        return new int[]{br, bg, bb, cr, cg, cb, hr, hg, hb};",
        "    }",
        "",
        "    public static int baseColor(String skin) {",
        f"        if (skin == null) return 0x{SKIN_PALETTE['stone']:06X};",
        "        return switch (skin) {",
    ]
    for k, v in SKIN_PALETTE.items():
        L.append(f"            case \"{k}\" -> 0x{v:06X};")
    L += [f"            default -> 0x{SKIN_PALETTE['stone']:06X};", "        };", "    }", "}", ""]
    SPEC_JAVA.write_text("\n".join(L), encoding="utf-8")


# ---------------------------------------------------------------------------
# Software rasterizer
# ---------------------------------------------------------------------------

class Camera:
    def __init__(self, eye, target, up, width, height, fov_deg=34.0):
        self.eye = np.asarray(eye, float)
        fwd = np.asarray(target, float) - self.eye
        fwd /= np.linalg.norm(fwd)
        right = np.cross(fwd, np.asarray(up, float))
        right /= np.linalg.norm(right)
        upv = np.cross(right, fwd)
        self.R = np.array([right, upv, -fwd], dtype=float)
        self.width, self.height = int(width), int(height)
        self.f = 1.0 / math.tan(math.radians(fov_deg) / 2.0)
        self.aspect = width / height


def project(cam, pts):
    p = (pts - cam.eye) @ cam.R.T
    z = -p[:, 2]
    z_safe = np.maximum(z, 1e-4)
    x_ndc = (p[:, 0] / z_safe) * (cam.f / cam.aspect)
    y_ndc = (p[:, 1] / z_safe) * cam.f
    return np.stack([(x_ndc * 0.5 + 0.5) * cam.width, (0.5 - y_ndc * 0.5) * cam.height, z_safe, 1.0 / z_safe], axis=-1)


def floor_background(cam, bg_color=(232, 234, 236), draw_floor=True):
    H, W = cam.height, cam.width
    fb = np.empty((H, W, 3), dtype=np.float32)
    tcol = np.linspace(0, 1, H)[:, None, None]
    top_c = np.array([247, 248, 250]) if draw_floor else np.array(bg_color)
    fb[:] = (top_c * (1 - tcol) + np.array(bg_color) * tcol)
    zb = np.full((H, W), np.inf, dtype=np.float32)
    if draw_floor:
        yy, xx = np.mgrid[0:H, 0:W]
        f = cam.f
        ndc_x = ((xx + 0.5) / W - 0.5) * 2 * cam.aspect / f
        ndc_y = (0.5 - (yy + 0.5) / H) * 2 / f
        vd_world = np.stack([ndc_x, ndc_y, -np.ones_like(ndc_x)], axis=-1) @ cam.R
        t_hit = -cam.eye[1] / np.minimum(vd_world[..., 1], -1e-4)
        wx = cam.eye[0] + t_hit * vd_world[..., 0]
        wz = cam.eye[2] + t_hit * vd_world[..., 2]
        r2 = (wx / 0.82) ** 2 + (wz / 0.70) ** 2
        shadow = np.exp(-r2 * 1.7) * 0.26 * np.clip(1.6 - t_hit * 0.03, 0.2, 1.0)
        floor_mask = (vd_world[..., 1] < -1e-4)
        zb[floor_mask] = t_hit[floor_mask]
        fb *= np.where(floor_mask[..., None], (1.0 - shadow[..., None]) * 0.86, 1.0)
    return fb, zb


def render_quads(quads, cam, atlas_img, bg_color=(232, 234, 236), show_floor=True, light_dir=(-0.42, 0.86, 0.62), brightness=1.0):
    W, H = cam.width, cam.height
    fb, zb = floor_background(cam, bg_color, show_floor)
    atlas_np = np.asarray(atlas_img, dtype=np.float32) / 255.0
    AH, AW = atlas_np.shape[:2]
    L = np.asarray(light_dir, float)
    L /= np.linalg.norm(L)
    L2 = np.array([0.65, 0.25, -0.55])
    L2 /= np.linalg.norm(L2)

    ps = np.asarray([[v[0] for v in q] for q in quads])
    ns = np.asarray([[v[1] for v in q] for q in quads])
    uvs = np.asarray([[v[2] for v in q] for q in quads])
    cs = np.asarray([[v[3] for v in q] for q in quads], np.float32)
    avg_n = ns.mean(axis=1)
    avg_n /= np.maximum(np.linalg.norm(avg_n, axis=1, keepdims=True), 1e-8)
    centers = ps.mean(axis=1)
    vis = ((cam.eye - centers) * avg_n).sum(axis=1) > 0.0
    ps, ns, uvs, cs = ps[vis], ns[vis], uvs[vis], cs[vis]
    avg_nv = avg_n[vis]
    cross03 = np.cross(ps[:, 1] - ps[:, 0], ps[:, 2] - ps[:, 0])
    flip = (cross03 * avg_nv).sum(axis=1) < 0
    idx = np.array([[0, 1, 2, 3]] * len(ps))
    idx[flip] = [0, 3, 2, 1]
    ar = np.arange(len(ps))[:, None]
    ps, ns, uvs, cs = ps[ar, idx], ns[ar, idx], uvs[ar, idx], cs[ar, idx]

    tp = np.concatenate([ps[:, [0, 1, 2]], ps[:, [0, 2, 3]]], axis=0)
    tn = np.concatenate([ns[:, [0, 1, 2]], ns[:, [0, 2, 3]]], axis=0)
    tuv = np.concatenate([uvs[:, [0, 1, 2]], uvs[:, [0, 2, 3]]], axis=0)
    tc = np.concatenate([cs[:, [0, 1, 2]], cs[:, [0, 2, 3]]], axis=0)

    sp_all = project(cam, tp.reshape(-1, 3)).reshape(-1, 3, 4)
    tn_n = tn / np.maximum(np.linalg.norm(tn, axis=2, keepdims=True), 1e-6)
    ndl = np.maximum((tn_n @ L), 0.0)
    ndl2 = np.maximum((tn_n @ L2), 0.0)
    vlight = (0.48 + 0.58 * ndl + 0.14 * ndl2 + np.clip(1.0 - np.abs(tn_n[:, :, 2]), 0, 1) * 0.06) * brightness

    for ti in range(tp.shape[0]):
        sp = sp_all[ti]
        xs, ys, zs = sp[:, 0], sp[:, 1], sp[:, 2]
        if zs[0] <= 0.08 or zs[1] <= 0.08 or zs[2] <= 0.08:
            continue
        minx, maxx = max(int(xs.min()), 0), min(int(xs.max()) + 1, W - 1)
        miny, maxy = max(int(ys.min()), 0), min(int(ys.max()) + 1, H - 1)
        if minx > maxx or miny > maxy:
            continue
        denom = (ys[1] - ys[2]) * (xs[0] - xs[2]) + (xs[2] - xs[1]) * (ys[0] - ys[2])
        if abs(denom) < 1e-6:
            continue
        gx = np.arange(minx, maxx + 1)[None, :] + 0.5
        gy = np.arange(miny, maxy + 1)[:, None] + 0.5
        w0 = ((ys[1] - ys[2]) * (gx - xs[2]) + (xs[2] - xs[1]) * (gy - ys[2])) / denom
        w1 = ((ys[2] - ys[0]) * (gx - xs[2]) + (xs[0] - xs[2]) * (gy - ys[2])) / denom
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
        if not inside.any():
            continue
        invw = w0 * sp[0, 3] + w1 * sp[1, 3] + w2 * sp[2, 3]
        depth = 1.0 / np.maximum(invw, 1e-8)
        sub_z = zb[miny:maxy + 1, minx:maxx + 1]
        mask = inside & (depth < sub_z)
        if not mask.any():
            continue
        b0 = (w0 * sp[0, 3] * depth)[mask]
        b1 = (w1 * sp[1, 3] * depth)[mask]
        b2 = (w2 * sp[2, 3] * depth)[mask]
        uv = b0[:, None] * tuv[ti, 0] + b1[:, None] * tuv[ti, 1] + b2[:, None] * tuv[ti, 2]
        u = np.clip((uv[:, 0] * AW - 0.5).astype(int), 0, AW - 1)
        v = np.clip((uv[:, 1] * AH - 0.5).astype(int), 0, AH - 1)
        tex = atlas_np[v, u]
        alpha = tex[:, 3] * (tc[ti, 0, 3] / 255.0)
        keep = alpha >= 0.35
        if not keep.any():
            continue
        iy, ix = np.where(mask)
        iy, ix = iy[keep] + miny, ix[keep] + minx
        zb[iy, ix] = depth[mask][keep]
        light = (b0[keep] * vlight[ti, 0] + b1[keep] * vlight[ti, 1] + b2[keep] * vlight[ti, 2])[:, None]
        vcol = (b0[keep, None] * tc[ti, 0, :3] + b1[keep, None] * tc[ti, 1, :3] + b2[keep, None] * tc[ti, 2, :3]) / 255.0
        rgb = np.clip(tex[keep, :3] * vcol * light * 1.06, 0.0, 1.0)
        fb[iy, ix] = rgb * 255.0
    return Image.fromarray(np.clip(fb, 0, 255).astype(np.uint8), "RGB")


def render_single(quads, eye, target, size=(760, 940), fov=32.0, floor=True, bg=(232, 234, 236)):
    return render_quads(quads, Camera(eye, target, (0, 1, 0), size[0], size[1], fov), ATLAS_CACHE,
                        bg_color=bg, show_floor=floor)


_FONT_CACHE = {}


def get_font(size=20):
    if size not in _FONT_CACHE:
        for fp in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"):
            if Path(fp).exists():
                _FONT_CACHE[size] = ImageFont.truetype(fp, size)
                break
        else:
            _FONT_CACHE[size] = ImageFont.load_default()
    return _FONT_CACHE[size]


def label(img, text, sub=None):
    d = ImageDraw.Draw(img)
    d.rectangle([0, img.height - (72 if sub else 44), img.width, img.height], fill=(30, 32, 38))
    d.text((14, img.height - (62 if sub else 34)), text, font=get_font(24), fill=(245, 226, 150))
    if sub:
        d.text((14, img.height - 30), sub, font=get_font(17), fill=(210, 214, 222))
    return img


# ---------------------------------------------------------------------------
# Smoke simulation
# ---------------------------------------------------------------------------

def smoke_params(age):
    form = smoothstep(0.0, float(SMOKE_FORM_TICKS), age)
    dissolve = 0.0 if age <= SMOKE_HOLD_END else (age - SMOKE_HOLD_END) / float(SMOKE_LIFE - SMOKE_HOLD_END)
    alpha = SMOKE_PEAK_ALPHA * form * (1.0 - smoothstep(0.0, 1.0, dissolve))
    scale = lerp_val(2.08, 2.56, form) + 0.38 * dissolve
    y_off = -0.30 * (1.0 - form) + 0.95 * dissolve
    return alpha, scale, y_off, age, dissolve


def simulate_smoke_puffs():
    puffs = []
    for a in (0, 3, 6, 9):
        for k in range(3 if a > 0 else 2):
            ang = a * 0.71 + k * (2 * math.pi / 3)
            puffs.append(((math.cos(ang) * 2.65, 0.2, math.sin(ang) * 2.65), a, 1.0))
    for a in range(86, 126, 6):
        for k in range(4):
            ang = a * 0.71 + k * (math.pi / 2)
            puffs.append(((math.cos(ang) * 2.65, 0.25, math.sin(ang) * 2.65), a, 1.1))
    return puffs


def render_smoke_frame(age):
    alpha, scale, y_off, laugh_t, dissolve = smoke_params(age)
    pose = make_pose(LAUGH, 10.0 + (laugh_t % 202.0), smoke=True)
    pose["feature_rgb"] = (140, 145, 152)
    base_s, cream_s, hand_s = (218, 222, 228), (236, 238, 242), (192, 197, 204)
    q = build_posed_quads(pose, base_s, cream_s, hand_s, alpha=255)
    s_q = []
    for quad in q:
        s_q.append(tuple((np.array([v[0][0] * scale, v[0][1] * scale + y_off, v[0][2] * scale]), v[1], v[2], v[3]) for v in quad))

    W, H = 620, 760
    cam = Camera((3.9, 3.8, 9.8), (0.0, 2.55, 0.0), (0, 1, 0), W, H, fov_deg=38.0)
    sentinel = (255, 0, 254)
    im_s = render_quads(s_q, cam, ATLAS_CACHE, bg_color=sentinel, show_floor=False, brightness=0.96)
    arr_m = np.asarray(im_s, dtype=np.float32) / 255.0
    mmask = (np.abs(arr_m[:, :, 0] * 255 - 255) + np.abs(arr_m[:, :, 1] * 255) + np.abs(arr_m[:, :, 2] * 255 - 254)) > 24

    bg_arr = np.zeros((H, W, 3), np.float32)
    tcol = np.linspace(0, 1, H)[:, None, None]
    bg_arr[:] = np.array([246, 247, 249]) * (1 - tcol) + np.array([230, 233, 237]) * tcol
    yy, xx = np.mgrid[0:H, 0:W]
    ndc_x = ((xx + 0.5) / W - 0.5) * 2 * cam.aspect / cam.f
    ndc_y = (0.5 - (yy + 0.5) / H) * 2 / cam.f
    vd_world = np.stack([ndc_x, ndc_y, -np.ones_like(ndc_x)], axis=-1) @ cam.R
    t_hit = -cam.eye[1] / np.minimum(vd_world[..., 1], -1e-4)
    wx = cam.eye[0] + t_hit * vd_world[..., 0]
    wz = cam.eye[2] + t_hit * vd_world[..., 2]
    shadow = np.exp(-((wx / 2.1) ** 2 + (wz / 1.8) ** 2) * 1.4) * 0.22
    bg_arr *= np.where((vd_world[..., 1] < 0)[..., None], 1.0 - shadow[..., None], 1.0)
    eff_a = np.where(mmask, alpha, 0.0).astype(np.float32)
    comp = (bg_arr / 255.0) * (1 - eff_a[:, :, None]) + arr_m * eff_a[:, :, None]
    base_im = Image.fromarray(np.clip(comp * 255, 0, 255).astype(np.uint8), "RGB").convert("RGBA")

    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    for (px, py, pz), birth, m in SMOKE_PUFFS:
        life = age - birth
        if life < 0 or life > 46:
            continue
        t = life / 46.0
        wp = np.array([px + math.sin(birth + px) * 0.2 * t, py + 0.02 * life, pz])
        sp = project(cam, np.array([wp]))[0]
        if sp[2] <= 0.2:
            continue
        r = max(3, int(0.45 * m * (0.8 + 0.9 * t) * cam.f / sp[2] * W * 0.5))
        a = int(52 * (1 - t) ** 1.4 * min(1.0, t * 5 + 0.25))
        d.ellipse([sp[0] - r, sp[1] - r, sp[0] + r, sp[1] + r], fill=(172, 175, 180, a))
    overlay = overlay.filter(ImageFilter.GaussianBlur(9))
    return Image.alpha_composite(base_im, overlay).convert("RGB")


ATLAS_CACHE = None
SMOKE_PUFFS = None


def pose_with_skin(behaviour, laugh_ticks, skin="stone", crown="", age=0.0, y_rot=0.0, x_rot=0.0, walk_pos=0.0, walk_speed=0.0):
    p = make_pose(behaviour, laugh_ticks, age, y_rot, x_rot, walk_pos, walk_speed)
    p["skin"] = skin
    p["crown"] = crown
    return build_posed_quads(p, *skin_colors(skin))


def run_sim(full=False):
    global ATLAS_CACHE, SMOKE_PUFFS
    ATLAS_CACHE = Image.open(TEX_PATH).convert("RGBA")
    SMOKE_PUFFS = simulate_smoke_puffs()
    OUT_SIM.mkdir(parents=True, exist_ok=True)

    views = [
        ("idle_front", "单只近景 · 正面待机", 0.0, 4.7, 1.05, NORMAL, 0.0, "stone", ""),
        ("idle_34", "单只 3/4 · 长臂捧大肚", 0.58, 4.7, 1.05, NORMAL, 0.0, "grass_block", "short_grass"),
        ("bow_34", "低头抱肚大笑 (#85 深鞠躬)", 0.50, 5.2, 1.05, LAUGH, 56.0, "sandstone", ""),
        ("face_close", "面部特写 · 小圆绿瞳", 0.22, 2.45, 1.68, NORMAL, 0.0, "stone", ""),
    ]
    panels = []
    for key, title, az, dist, ty, beh, lt, sk, cr in views:
        q = pose_with_skin(beh, lt, skin=sk, crown=cr, age=12.0)
        eye = (dist * math.sin(az), ty + (0.75 if key != "face_close" else 0.12), dist * math.cos(az))
        im = render_single(q, eye, (0.0, ty, 0.0), size=(760, 940), fov=32.0)
        label(im, title, f"variant={sk} 平滑曲面+奶油肚皮渐变")
        im.save(OUT_SIM / f"single_{key}.png")
        panels.append(im)
    sheet = Image.new("RGB", (760 * 4 + 30, 960), (28, 30, 36))
    for i, im in enumerate(panels):
        sheet.paste(im, (10 + i * 765, 10))
    sheet.save(OUT_SIM / "single_closeup_sheet.png")
    print("Saved single_closeup_sheet.png")

    poses = [
        (24.0, "t=24 仰头张嘴大笑"),
        (56.0, "t=56 低头抱肚 (#85)"),
        (122.0, "t=122 双手贴头侧 (帧175)"),
        (180.0, "t=180 深低头抱肚 (#265)"),
        (210.0, "t=210 绿瞳睁眼大笑"),
        (270.0, "t=270 后倒屈膝躺平"),
    ]
    ps = []
    for t, title in poses:
        q = pose_with_skin(LAUGH, t, skin="sandstone")
        mny = min(v[0][1] for quad in q for v in quad)
        mxy = max(v[0][1] for quad in q for v in quad)
        if t >= 230:
            eye, tgt, dist_fov = (2.1, 3.9, 4.9), (0.0, 0.50, 0.0), 36.0
        else:
            az = 0.40
            eye, tgt, dist_fov = (5.2 * math.sin(az), 2.0, 5.2 * math.cos(az)), (0.0, 0.98, 0.0), 35.0
        im = render_single(q, eye, tgt, size=(640, 780), fov=dist_fov)
        label(im, title, f"最低Y={mny:.3f} 最高Y={mxy:.2f} 地面=0 (全程贴地不穿模)")
        ps.append(im)
    lsheet = Image.new("RGB", (640 * 3 + 20, 780 * 2 + 15), (28, 30, 36))
    for i, im in enumerate(ps):
        lsheet.paste(im, (5 + (i % 3) * 645, 5 + (i // 3) * 785))
    lsheet.save(OUT_SIM / "laugh_keyposes_sheet.png")
    print("Saved laugh_keyposes_sheet.png")

    ages = [2, 10, 20, 38, 60, 88, 104, 120]
    cells = []
    for age in ages:
        im = render_smoke_frame(age)
        a, sc, yo, _, dis = smoke_params(age)
        label(im, f"烟雾大笑奶蛙 t={age} tick", f"不透明度={a:.2f} 放大={sc:.2f}x 总寿命{SMOKE_LIFE}tick(约6.6秒)")
        cells.append(im)
    s_sheet = Image.new("RGB", (620 * 4 + 25, 760 * 2 + 15), (28, 30, 36))
    for i, im in enumerate(cells):
        s_sheet.paste(im, (5 + (i % 4) * 625, 5 + (i // 4) * 765))
    s_sheet.save(OUT_SIM / "smoke_timeline_sheet.png")
    print("Saved smoke_timeline_sheet.png; smoke puffs total =", len(SMOKE_PUFFS))

    if not full:
        return

    variants = list(SKIN_PALETTE.keys())
    cell_w, cell_h, cols = 260, 340, 10
    rows = math.ceil(len(variants) / cols)
    c_sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), (34, 36, 42))
    d = ImageDraw.Draw(c_sheet)
    for idx, v in enumerate(variants):
        quads = pose_with_skin(NORMAL, 0, skin=v, crown="snow" if v == "grass_block" else "", age=12.0)
        im = render_single(quads, (1.9, 1.35, 4.4), (0.0, 1.02, 0.0), size=(cell_w - 4, cell_h - 34), fov=36.0)
        x, y = (idx % cols) * cell_w + 2, (idx // cols) * cell_h
        c_sheet.paste(im, (x, y))
        d.text((x + 5, y + cell_h - 29), f"{idx + 1}. {v}", font=get_font(14), fill=(230, 232, 238))
    c_sheet.save(OUT_SIM / "variants_37_colors.png")
    print("Saved variants_37_colors.png")

    gif_frames = [render_smoke_frame(a).resize((372, 456), Image.LANCZOS) for a in range(0, SMOKE_LIFE, 3)]
    gif_frames[0].save(OUT_SIM / "smoke_simulation.gif", save_all=True, append_images=gif_frames[1:], duration=150, loop=0)
    print("Saved smoke_simulation.gif")

    lg_frames = []
    for t in range(0, 280, 5):
        q = pose_with_skin(LAUGH, float(t), skin="sandstone")
        lg_frames.append(render_single(q, (1.9, 2.1, 5.4), (0.0, 1.0, 0.0), size=(380, 466), fov=36.0))
    lg_frames[0].save(OUT_SIM / "laugh_single_closeup.gif", save_all=True, append_images=lg_frames[1:], duration=250, loop=0)
    print("Saved laugh_single_closeup.gif")


def main():
    global TORSO_CACHE
    full = "--full" in sys.argv
    gen_only = "--gen-only" in sys.argv
    TORSO_CACHE = build_torso_template()
    make_atlas()
    write_binary_and_spec()
    print("Generated atlas, smooth_torso.bin, SmoothNaiwaSpec.java")
    if not gen_only:
        verify_geometry()
        run_sim(full=full)


if __name__ == "__main__":
    main()
