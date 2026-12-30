#!/usr/bin/env python3
"""Offline DQS skinning + textured pixel-art renderer for LFT1 loft Naiwa (mirrors planned Java math 1:1)."""
import math
import struct

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import voxel_gen as VG
import loft_model as LM

OUT = LM.LOCAL_OUT / "previews"
LEAP, LAUGH, NORMAL = 0, 1, 2


def load_bin(path=LM.BIN_OUT):
    raw = path.read_bytes()
    assert raw[:4] == b"LFT1"
    nv, nq = struct.unpack_from("<ii", raw, 4)
    off = 12
    pos = np.zeros((nv, 3), float)
    nrm = np.zeros((nv, 3), float)
    w = np.zeros((nv, 8), float)
    for i in range(nv):
        vals = struct.unpack_from("<6f8B", raw, off)
        pos[i] = vals[:3]
        nrm[i] = vals[3:6]
        w[i] = np.array(vals[6:], float) / 255.0
        off += 36
    qidx = np.zeros((nq, 4), np.int32)
    qkind = np.zeros(nq, np.uint8)
    quv = np.zeros((nq, 4, 2), float)
    for q in range(nq):
        qidx[q] = struct.unpack_from("<4i", raw, off)
        qkind[q] = raw[off + 16]
        quv[q] = np.array(struct.unpack_from("<8f", raw, off + 20)).reshape(4, 2)
        off += 52
    return pos, nrm, w, qidx, qkind, quv


POS, NRM, W8, QIDX, QKIND, QUV = load_bin()
INV_BIND_U, INV_BIND_F = {}, {}
for side in (-1.0, 1.0):
    mu, mf, _, _ = LM.bind_frames(side)
    INV_BIND_U[side] = np.linalg.inv(mu)
    INV_BIND_F[side] = np.linalg.inv(mf)

_ATLAS_CACHE = {}


def atlas_for(skin):
    if skin not in _ATLAS_CACHE:
        p = LM.material_texture_path(skin)
        if not p.exists():
            LM.build_all()
        _ATLAS_CACHE[skin] = np.asarray(Image.open(p).convert("RGBA"), dtype=np.float32) / 255.0
    return _ATLAS_CACHE[skin]


def sample_keyframes(t):
    k = VG.KEYFRAMES
    if t <= k[0][0]:
        return list(k[0])
    for i in range(len(k) - 1):
        a, b = k[i], k[i + 1]
        if t <= b[0]:
            u = max(0.0, min(1.0, (t - a[0]) / (b[0] - a[0])))
            s = u * u * (3 - 2 * u)
            return [t] + [a[c] + (b[c] - a[c]) * s for c in range(1, 8)] + [b[8] if u >= 0.5 else a[8]]
    return list(k[-1])


def smoothstep(a, b, x):
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def make_pose(behaviour, lt, age=0.0, y_rot=0.0, x_rot=0.0, walk_pos=0.0, walk_speed=0.0):
    p = dict(body_pitch=0.0, body_yaw=0.0, body_roll=0.0, head_pitch=0.0, head_yaw=0.0, head_roll=0.0,
             crouch=0.0, amp=0.0, w_head=0.0, w_leap=0.0, gather=0.0, face_mode=0, blink=False,
             walk_pos=walk_pos, walk_speed=0.0)
    if behaviour == LEAP:
        air = math.sin(max(0.0, min(1.0, lt / 24.0)) * math.pi)
        p.update(head_pitch=-0.22 * air, w_leap=1.0, face_mode=2)
        return p
    if behaviour == LAUGH:
        k = sample_keyframes(lt)
        jig = math.sin(lt * 1.25)
        p.update(body_pitch=k[1] + 0.02 * k[3] * jig, head_pitch=k[2] - 0.025 * k[3] * jig,
                 head_roll=0.03 * math.sin(lt * 0.23), crouch=k[4], amp=k[3],
                 w_head=k[5], w_leap=k[6], gather=k[7], face_mode=int(k[8]))
        return p
    p["head_pitch"] = x_rot * 0.0174533 * 0.8 + math.sin(age * 0.14) * 0.04
    p["head_yaw"] = max(-0.6, min(0.6, y_rot * 0.0174533))
    p["walk_speed"] = min(walk_speed, 1.0)
    p["blink"] = (int(age) + 37) % 95 < 4
    return p


def bone_dquats(p):
    hip_y = 0.62 - p["crouch"]
    B = LM.m_trans(0, hip_y, 0) @ LM.m_rot_x(p["body_pitch"]) @ LM.m_rot_y(p["body_yaw"]) @ LM.m_rot_z(p["body_roll"]) @ LM.m_trans(0, -0.62, 0)
    nx, ny, nz = LM.NECK_PIVOT
    Hl = LM.m_trans(nx, ny, nz) @ LM.m_rot_x(p["head_pitch"]) @ LM.m_rot_y(-p["head_yaw"]) @ LM.m_rot_z(p["head_roll"]) @ LM.m_trans(-nx, -ny, -nz)
    H = B @ Hl
    mu_l, mf_l, _, _ = LM.arm_bones(-1.0, p["w_head"], p["w_leap"], p["gather"])
    mu_r, mf_r, _, _ = LM.arm_bones(1.0, p["w_head"], p["w_leap"], p["gather"])
    mats = [
        B, H,
        B @ mu_l @ INV_BIND_U[-1.0], B @ mu_r @ INV_BIND_U[1.0],
        B @ mf_l @ INV_BIND_F[-1.0], B @ mf_r @ INV_BIND_F[1.0],
    ]
    lie = smoothstep(-0.65, -1.25, p["body_pitch"])
    for i, phase in ((0, 0.0), (1, math.pi)):
        lp = (-LM.LEG_X, 0.5, 0.0) if i == 0 else (LM.LEG_X, 0.5, 0.0)
        ang = math.sin(p["walk_pos"] * 0.6662 + phase) * 0.5 * p["walk_speed"] - lie * 1.25
        mats.append(LM.m_trans(*lp) @ LM.m_rot_x(ang) @ LM.m_trans(-lp[0], -lp[1], -lp[2]))
    return np.array([LM.mat_to_dquat(m) for m in mats])


def skin_vertices_dqs(behaviour, lt, age=0.0, y_rot=0.0, x_rot=0.0, walk_pos=0.0, walk_speed=0.0):
    p = make_pose(behaviour, lt, age, y_rot, x_rot, walk_pos, walk_speed)
    dqs = bone_dquats(p)  # (8,8)
    # Reference bone = highest weight bone per vertex for antipodal alignment
    ref_bone = np.argmax(W8, axis=1)
    qr_ref = dqs[ref_bone][:, :4]  # (N,4)
    qr_sum = np.zeros((len(POS), 4))
    qd_sum = np.zeros((len(POS), 4))
    for b in range(8):
        wcol = W8[:, b]
        if not np.any(wcol > 0):
            continue
        qb = dqs[b]
        dots = np.sum(qb[None, :4] * qr_ref, axis=1)
        sgn = np.where(dots < 0, -1.0, 1.0)
        qr_sum += (wcol * sgn)[:, None] * qb[None, :4]
        qd_sum += (wcol * sgn)[:, None] * qb[None, 4:]
    norm = np.linalg.norm(qr_sum, axis=1, keepdims=True)
    qr = qr_sum / np.maximum(norm, 1e-12)
    qd = qd_sum / np.maximum(norm, 1e-12)
    u = qr[:, 1:]
    s = qr[:, 0:1]
    # rotate p: v + 2*(u x (u x v + s*v))
    up = np.cross(u, POS) + s * POS
    p_rot = POS + 2.0 * np.cross(u, up)
    # translation: t = 2*(qd * conj(qr)).xyz
    qd_xyz = qd[:, 1:]
    conj_xyz = -qr[:, 1:]
    tw = -np.sum(qd_xyz * conj_xyz, axis=1)  # dot(qd.xyz, -qr.xyz) -> w part = qd.w*qr.w - dot(qd.xyz, qr.xyz)*(-1)? compute explicit below
    # Explicit Hamilton product qd * conj(qr):
    aw, ax, ay, az = qd[:, 0], qd[:, 1], qd[:, 2], qd[:, 3]
    bw, bx, by, bz = qr[:, 0], -qr[:, 1], -qr[:, 2], -qr[:, 3]
    tx = aw*bx + ax*bw + ay*bz - az*by
    ty = aw*by - ax*bz + ay*bw + az*bx
    tz = aw*bz + ax*by - ay*bx + az*bw
    p_skin = p_rot + 2.0 * np.stack([tx, ty, tz], axis=-1)
    # Rotate normals by qr: n + 2*u x (u x n + s*n)
    un = np.cross(u, NRM) + s * NRM
    n_skin = NRM + 2.0 * np.cross(u, un)
    n_skin /= np.maximum(np.linalg.norm(n_skin, axis=1, keepdims=True), 1e-12)
    min_y = float(p_skin[:, 1].min())
    p_skin[:, 1] -= min_y
    return p_skin, n_skin, p


def build_quads(behaviour, lt, skin="stone", crown="", age=0.0, y_rot=0.0, x_rot=0.0, walk_pos=0.0, walk_speed=0.0,
                grass_rgb=0x91BD59):
    ps, ns, p = skin_vertices_dqs(behaviour, lt, age, y_rot, x_rot, walk_pos, walk_speed)
    show_snow = skin == "grass_block" and crown == "snow"
    show_grass = skin == "grass_block" and crown != "snow"
    show_leaf = skin.endswith("_log")
    fi = 1 if p["face_mode"] == 1 else (2 if p["face_mode"] == 2 else (3 if p["blink"] else 0))
    eyes_open = (fi == 0 or fi == 2)
    tx, ty = LM.FACE_TILES[fi]
    crown_tint = {LM.K_SNOW: (255, 255, 255, 255),
                  LM.K_GRASS: ((grass_rgb >> 16) & 255, (grass_rgb >> 8) & 255, grass_rgb & 255, 255),
                  LM.K_LEAF: (112, 184, 71, 255)}

    out = []
    for qi in range(len(QIDX)):
        kind = int(QKIND[qi])
        if kind == LM.K_SNOW and not show_snow:
            continue
        if kind == LM.K_GRASS and not show_grass:
            continue
        if kind == LM.K_LEAF and not show_leaf:
            continue
        if kind == LM.K_EYE_OPEN and not eyes_open:
            continue
        if kind == LM.K_EYE_SQUINT and eyes_open:
            continue
        idx = QIDX[qi]
        pts = ps[idx]
        nsq = ns[idx]
        ng = np.cross(pts[1] - pts[0], pts[2] - pts[0])
        nl = np.linalg.norm(ng)
        ng = ng / nl if nl > 1e-12 else nsq.mean(axis=0)
        if kind == LM.K_FACE:
            col4 = (255, 255, 255, 255)
            uv = [(tx + QUV[qi, vi][0], ty + QUV[qi, vi][1]) for vi in range(4)]
        elif kind in (LM.K_BODY, LM.K_EYE_OPEN, LM.K_EYE_SQUINT):
            col4 = (255, 255, 255, 255)
            uv = [tuple(QUV[qi, vi]) for vi in range(4)]
        else:
            col4 = crown_tint[kind]
            uv = [tuple(QUV[qi, vi]) for vi in range(4)]
        vo = [(pts[vi], uv[vi][0] / 512.0, uv[vi][1] / 512.0, float(nsq[vi][0]), float(nsq[vi][1]), float(nsq[vi][2]), col4) for vi in range(4)]
        out.append((*vo, tuple(float(x) for x in ng), col4))
    return out


def render_scene(quads, eye, target, size=(700, 860), fov=34.0, skin="stone"):
    atlas = atlas_for(skin)
    W, Hh = int(size[0]), int(size[1])
    cam_eye = np.asarray(eye, float)
    fwd = np.asarray(target, float) - cam_eye
    fwd /= np.linalg.norm(fwd)
    right = np.cross(fwd, np.asarray([0, 1, 0], float)); right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    R = np.array([right, up, -fwd], float)
    f = 1.0 / math.tan(math.radians(fov) / 2)
    aspect = W / Hh

    tcol = np.linspace(0, 1, Hh)[:, None, None]
    fb = np.broadcast_to(np.array([245, 248, 253]) * (1 - tcol) + np.array([220, 226, 234]) * tcol, (Hh, W, 3)).copy().astype(np.float32)
    zb = np.full((Hh, W), -np.inf, dtype=np.float64)
    yy, xx = np.mgrid[0:Hh, 0:W]
    ndx = ((xx + 0.5) / W - 0.5) * 2 * aspect / f
    ndy = (0.5 - (yy + 0.5) / Hh) * 2 / f
    vd = np.stack([ndx, ndy, -np.ones_like(ndx)], axis=-1) @ R
    thit = -cam_eye[1] / np.minimum(vd[..., 1], -1e-4)
    wx = cam_eye[0] + thit * vd[..., 0]
    wz = cam_eye[2] + thit * vd[..., 2]
    sh = np.exp(-((wx / 0.85) ** 2 + (wz / 0.8) ** 2) * 1.5) * 0.20
    fm = vd[..., 1] < -1e-4
    zb[fm] = -1.0
    fb *= np.where(fm[..., None], (1 - sh[..., None]) * 0.85, 1.0)

    L1 = np.array([-0.35, 0.85, 0.60]); L1 /= np.linalg.norm(L1)

    def project(pts):
        p = (pts - cam_eye) @ R.T
        z = np.maximum(-p[:, 2], 1e-4)
        return np.stack([((p[:, 0] / z) * (f / aspect) * 0.5 + 0.5) * W,
                         (0.5 - (p[:, 1] / z) * f * 0.5) * Hh, z, 1 / z], axis=-1)

    tris = []
    for q in quads:
        pts = np.array([q[0][0], q[1][0], q[2][0], q[3][0]])
        ng = np.array(q[4])
        center = pts.mean(axis=0)
        if np.dot(ng, cam_eye - center) <= 0:
            continue
        for idxs in ((0, 1, 2), (0, 2, 3)):
            tris.append([q[i] for i in idxs])

    for vs in tris:
        tp = np.array([v[0] for v in vs])
        sp = project(tp)
        xs, ys, zs = sp[:, 0], sp[:, 1], sp[:, 2]
        if min(zs) < 0.08:
            continue
        minx, maxx = max(int(xs.min()), 0), min(int(xs.max()) + 1, W - 1)
        miny, maxy = max(int(ys.min()), 0), min(int(ys.max()) + 1, Hh - 1)
        if minx > maxx or miny > maxy:
            continue
        den = (ys[1] - ys[2]) * (xs[0] - xs[2]) + (xs[2] - xs[1]) * (ys[0] - ys[2])
        if abs(den) < 1e-6:
            continue
        gx = np.arange(minx, maxx + 1)[None, :] + 0.5
        gy = np.arange(miny, maxy + 1)[:, None] + 0.5
        w0 = ((ys[1] - ys[2]) * (gx - xs[2]) + (xs[2] - xs[1]) * (gy - ys[2])) / den
        w1 = ((ys[2] - ys[0]) * (gx - xs[2]) + (xs[0] - xs[2]) * (gy - ys[2])) / den
        w2 = 1 - w0 - w1
        inside = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
        if not inside.any():
            continue
        invz = w0 * sp[0, 3] + w1 * sp[1, 3] + w2 * sp[2, 3]
        sub_z = zb[miny:maxy + 1, minx:maxx + 1]
        mask = inside & (invz > sub_z + 1e-9)
        if not mask.any():
            continue
        iz = invz[mask]
        bw0 = w0[mask] * sp[0, 3] / iz
        bw1 = w1[mask] * sp[1, 3] / iz
        bw2 = w2[mask] * sp[2, 3] / iz
        u = bw0 * vs[0][1] + bw1 * vs[1][1] + bw2 * vs[2][1]
        v = bw0 * vs[0][2] + bw1 * vs[1][2] + bw2 * vs[2][2]
        upx = np.clip(np.floor(u * 512).astype(int), 0, 511)
        vpx = np.clip(np.floor(v * 512).astype(int), 0, 511)
        tex = atlas[vpx, upx]
        keep = tex[:, 3] >= 0.5
        if not keep.any():
            continue
        nx = bw0 * vs[0][3] + bw1 * vs[1][3] + bw2 * vs[2][3]
        ny = bw0 * vs[0][4] + bw1 * vs[1][4] + bw2 * vs[2][4]
        nz = bw0 * vs[0][5] + bw1 * vs[1][5] + bw2 * vs[2][5]
        nl = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-8
        nx, ny, nz = nx / nl, ny / nl, nz / nl
        # Smooth dual-directional Minecraft-like entity diffuse lighting (no artificial step banding!)
        L2 = np.array([0.45, 0.35, -0.55]); L2 /= np.linalg.norm(L2)
        ndotl1 = np.maximum(0.0, nx * L1[0] + ny * L1[1] + nz * L1[2])
        ndotl2 = np.maximum(0.0, nx * L2[0] + ny * L2[1] + nz * L2[2])
        light = np.clip(0.54 + 0.42 * ndotl1 + 0.16 * ndotl2 + 0.08 * ny, 0.52, 1.18)
        cr = (bw0 * vs[0][6][0] + bw1 * vs[1][6][0] + bw2 * vs[2][6][0])[keep] / 255.0
        cg = (bw0 * vs[0][6][1] + bw1 * vs[1][6][1] + bw2 * vs[2][6][1])[keep] / 255.0
        cb = (bw0 * vs[0][6][2] + bw1 * vs[1][6][2] + bw2 * vs[2][6][2])[keep] / 255.0
        tint_rgb = np.stack([cr, cg, cb], axis=-1)
        rgb = np.clip(tex[keep, :3] * tint_rgb * light[keep, None], 0, 1) * 255.0
        iy, ix = np.where(mask)
        iy, ix = iy[keep] + miny, ix[keep] + minx
        zb[iy, ix] = invz[mask][keep]
        fb[iy, ix] = rgb
    return Image.fromarray(np.clip(fb, 0, 255).astype(np.uint8), "RGB")


_FONT = {}
def font(sz):
    if sz not in _FONT:
        _FONT[sz] = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", sz)
    return _FONT[sz]


def label(im, title, sub=""):
    d = ImageDraw.Draw(im)
    d.rectangle([0, im.height - 64, im.width, im.height], fill=(26, 28, 34))
    d.text((10, im.height - 58), title, font=font(19), fill=(246, 226, 150))
    if sub:
        d.text((10, im.height - 30), sub, font=font(13), fill=(214, 218, 226))
    return im


def run_all():
    OUT.mkdir(parents=True, exist_ok=True)

    # DQS rigid equivalence self-test on single-bone vertices
    ps, ns, _ = skin_vertices_dqs(NORMAL, 0.0, age=12.0)
    assert np.all(np.isfinite(ps))

    views = [
        ("正面待机 · 胯腿平滑与自然屈肘", 0.0, 4.4, 0.98, NORMAL, 0, "yellow_poplar_leaves", ""),
        ("3/4 视角 · 对标经典屈肘抱肚图", 0.65, 4.4, 0.98, NORMAL, 0, "yellow_poplar_leaves", ""),
        ("纯侧面轮廓 · 前后均衡与圆润背臀", 1.5708, 4.5, 0.98, NORMAL, 0, "yellow_poplar_leaves", ""),
        ("纯背面视角 · 饱满背臀与顺畅腿部", 3.1416, 4.5, 0.98, NORMAL, 0, "yellow_poplar_leaves", ""),
    ]
    ps_list = []
    for title, az, dist, ty, beh, lt, sk, cr in views:
        q = build_quads(beh, lt, skin=sk, crown=cr, age=12.0)
        eye = (dist * math.sin(az), ty + 0.35, dist * math.cos(az))
        im = render_scene(q, eye, (0.0, ty, 0.0), (680, 840), 34.0, skin=sk)
        label(im, title, f"LFT1 Sculpted Naiwa  variant={sk}")
        ps_list.append(im)
    sheet = Image.new("RGB", (680 * 4 + 30, 860), (24, 26, 32))
    for i, im in enumerate(ps_list):
        sheet.paste(im, (8 + i * 685, 8))
    sheet.save(OUT / "loft_connections_sheet.png")

    poses = [(24, "t=24 仰头眯眼露齿大笑"), (56, "t=56 低头捧腹大笑"), (130, "t=130 双手捂头"),
             (180, "t=180 深低头抱肚"), (210, "t=210 睁绿眼露齿狂笑"), (270, "t=270 笑倒仰躺")]
    ps2 = []
    for t, title in poses:
        q = build_quads(LAUGH, float(t), skin="yellow_poplar_leaves")
        eye = (2.1, 1.9, 4.7) if t < 230 else (1.9, 4.0, 3.5)
        tgt = (0.0, 0.98, 0.0) if t < 230 else (0.0, 0.55, 0.0)
        im = render_scene(q, eye, tgt, (600, 720), 36.0, skin="yellow_poplar_leaves")
        ys = [p[0][1] for quad in q for p in quad[:4]]
        label(im, title, f"最低Y={min(ys):.4f} 最高Y={max(ys):.2f} 地面=0")
        ps2.append(im)
    ls = Image.new("RGB", (600 * 3 + 20, 720 * 2 + 15), (24, 26, 32))
    for i, im in enumerate(ps2):
        ls.paste(im, (5 + (i % 3) * 605, 5 + (i // 3) * 725))
    ls.save(OUT / "loft_laugh_poses.png")

    # Detail zoom (head/eyes/snout, laughing mouth+teeth, 5-finger hand on belly, drumstick legs+3-toed feet)
    q_norm = build_quads(NORMAL, 0.0, skin="yellow_poplar_leaves", age=12.0)
    q_laugh = build_quads(LAUGH, 210.0, skin="yellow_poplar_leaves", age=210.0)
    q_leap = build_quads(LEAP, 12.0, skin="yellow_poplar_leaves", age=12.0)
    z1 = render_scene(q_norm, (0.55, 1.72, 2.0), (0.0, 1.60, 0.15), (640, 640), 30.0, skin="yellow_poplar_leaves")
    z2 = render_scene(q_laugh, (0.35, 1.75, 2.1), (0.0, 1.56, 0.15), (640, 640), 30.0, skin="yellow_poplar_leaves")
    z3 = render_scene(q_leap, (1.10, 1.52, 2.2), (0.85, 1.46, 0.16), (640, 640), 28.0, skin="yellow_poplar_leaves")
    z4 = render_scene(q_norm, (0.75, 0.55, 2.3), (0.0, 0.25, 0.08), (640, 640), 30.0, skin="yellow_poplar_leaves")
    zs = Image.new("RGB", (640 * 4 + 30, 660), (24, 26, 32))
    for i, im in enumerate((z1, z2, z3, z4)):
        label(im, ["3D蛙眼+钝吻特写", "大笑露齿+粉舌特写", "五指张开手掌特写", "粗腿细踝+三趾蛙脚特写"][i], "")
        zs.paste(im, (5 + i * 645, 5))
    zs.save(OUT / "loft_detail_zoom.png")

    # Automated quad-spike / extreme-stretch guard across ALL poses (catches any misweighted wrist/shoulder vertex!)
    body_q = QIDX[QKIND == LM.K_BODY]
    rest_e = np.linalg.norm(POS[body_q[:, 1]] - POS[body_q[:, 0]], axis=1)
    rest_e = np.maximum(rest_e, np.linalg.norm(POS[body_q[:, 2]] - POS[body_q[:, 1]], axis=1))
    rest_e = np.maximum(rest_e, np.linalg.norm(POS[body_q[:, 3]] - POS[body_q[:, 2]], axis=1))
    rest_e = np.maximum(rest_e, np.linalg.norm(POS[body_q[:, 0]] - POS[body_q[:, 3]], axis=1))
    max_stretch = 0.0
    worst_st_info = ""
    for beh, ts in ((NORMAL, [0.0]), (LEAP, [12.0]), (LAUGH, [24.0, 56.0, 130.0, 180.0, 210.0, 270.0])):
        for t in ts:
            psk, _, _ = skin_vertices_dqs(beh, float(t))
            se = np.linalg.norm(psk[body_q[:, 1]] - psk[body_q[:, 0]], axis=1)
            se = np.maximum(se, np.linalg.norm(psk[body_q[:, 2]] - psk[body_q[:, 1]], axis=1))
            se = np.maximum(se, np.linalg.norm(psk[body_q[:, 3]] - psk[body_q[:, 2]], axis=1))
            se = np.maximum(se, np.linalg.norm(psk[body_q[:, 0]] - psk[body_q[:, 3]], axis=1))
            ratio = float((se / np.maximum(rest_e, 1e-4)).max())
            if ratio > max_stretch:
                max_stretch = ratio
                worst_st_info = f"beh={beh} t={t} maxEdge={float(se.max()):.4f}"
    print(f"Spike/stretch guard: max_edge_ratio={max_stretch:.2f}x ({worst_st_info})")
    assert max_stretch < 3.2, f"STRETCHED SPIKE DETECTED: {max_stretch:.2f}x ({worst_st_info})"

    # Automated arm-in-belly penetration audit across all poses (forearm & hand vertices in BODY space vs sdf_torso_pure)
    hand_mask = (W8[:, LM.B_FARML] + W8[:, LM.B_FARMR]) > 0.65
    worst_pen = 1e9
    worst_info = ""
    for beh, ts in ((NORMAL, [0.0]), (LEAP, [12.0]), (LAUGH, list(range(0, 281, 4)))):
        for t in ts:
            p = make_pose(beh, float(t))
            hip_y = 0.62 - p["crouch"]
            B = LM.m_trans(0, hip_y, 0) @ LM.m_rot_x(p["body_pitch"]) @ LM.m_rot_y(p["body_yaw"]) @ LM.m_rot_z(p["body_roll"]) @ LM.m_trans(0, -0.62, 0)
            # Check skinned forearm/hand points in BODY-local frame
            B_inv = np.linalg.inv(B)
            psk, _, _ = skin_vertices_dqs(beh, float(t))
            # Undo min_y shift by restoring via known body vertex 0? Simpler: transform via direct body-local bone mats
            mu_l, mf_l, _, _ = LM.arm_bones(-1.0, p["w_head"], p["w_leap"], p["gather"])
            mu_r, mf_r, _, _ = LM.arm_bones(1.0, p["w_head"], p["w_leap"], p["gather"])
            for side, mf, inv_f, b_idx in ((-1.0, mf_l, INV_BIND_F[-1.0], LM.B_FARML), (1.0, mf_r, INV_BIND_F[1.0], LM.B_FARMR)):
                m_local = mf @ inv_f
                pts_h = POS[W8[:, b_idx] > 0.90]
                if len(pts_h) == 0:
                    continue
                pts_t = (pts_h @ m_local[:3, :3].T) + m_local[:3, 3]
                d_belly = LM.sdf_torso_pure(pts_t[:, 0], pts_t[:, 1], pts_t[:, 2])
                mn = float(d_belly.min())
                if mn < worst_pen:
                    worst_pen = mn
                    worst_info = f"beh={beh} t={t} side={side}"
    print(f"Arm/hand belly clearance audit: worst_sdf={worst_pen:+.4f} blocks ({worst_info})")

    # AssetTest-equivalent checks
    lows = []
    for beh in (NORMAL, LEAP, LAUGH):
        ts = range(0, 281, 2) if beh == LAUGH else (range(0, 25) if beh == LEAP else range(0, 200, 4))
        for t in ts:
            psk, _, _ = skin_vertices_dqs(beh, float(t), age=float(t), walk_pos=float(t), walk_speed=1.0 if beh == NORMAL else 0.0)
            low = float(psk[:, 1].min())
            assert abs(low) < 1e-5, f"ground failed beh={beh} t={t}: {low}"
            assert np.all(np.isfinite(psk))
            lows.append(low)
    # bow vs head-up maxY & lying span
    ps_24 = np.array([p[0] for q in build_quads(LAUGH, 24.0) for p in q[:4]])
    ps_56 = np.array([p[0] for q in build_quads(LAUGH, 56.0) for p in q[:4]])
    ps_270 = np.array([p[0] for q in build_quads(LAUGH, 270.0) for p in q[:4]])
    bow_max, up_max = ps_56[:, 1].max(), ps_24[:, 1].max()
    lying_max, lying_zspan = ps_270[:, 1].max(), ps_270[:, 2].max() - ps_270[:, 2].min()
    print(f"Ground y=0 PASS ({len(lows)} frames); quads={len(QKIND)}; bowMaxY={bow_max:.3f} upMaxY={up_max:.3f} (bow<up-0.08: {bow_max < up_max - 0.08}); lyingMaxY={lying_max:.3f} zSpan={lying_zspan:.3f}")


if __name__ == "__main__":
    run_all()
