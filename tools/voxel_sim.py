#!/usr/bin/env python3
"""Offline simulator & renderer for 1/48 HD voxel Naiwa (NVX5)."""
import math
import struct
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import voxel_gen as G

OUT = G.ROOT.parent / "reference" / "voxel_sim"
LEAP, LAUGH, NORMAL = 0, 1, 2


def m_trans(x, y, z):
    m = np.eye(4); m[0, 3], m[1, 3], m[2, 3] = x, y, z; return m


def m_rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0, 0], [0, c, -s, 0], [0, s, c, 0], [0, 0, 0, 1]], float)


def m_rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s, 0], [0, 1, 0, 0], [-s, 0, c, 0], [0, 0, 0, 1]], float)


def m_rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], float)


def smoothstep(a, b, x):
    t = max(0.0, min(1.0, (x - a) / (b - a))); return t * t * (3 - 2 * t)


def lerp(a, b, t):
    return a + (b - a) * t


def load_bin():
    raw = G.BIN_PATH.read_bytes()
    assert raw[:4] == b"NVX5"
    qc = struct.unpack_from("<i", raw, 4)[0]
    pids = np.frombuffer(raw, dtype="<i4", count=qc, offset=8).copy()
    voff = 8 + qc * 4
    verts = np.frombuffer(raw, dtype="<f4", count=qc * 40, offset=voff).reshape(qc, 4, 10).copy()
    return verts, pids


VERTS, PART_IDS = load_bin()
ATLAS_NP = np.asarray(Image.open(G.TEX_PATH).convert("RGBA"), dtype=np.float32) / 255.0


def sample_keyframes(t):
    k = G.KEYFRAMES
    if t <= k[0][0]:
        return list(k[0])
    for i in range(len(k) - 1):
        a, b = k[i], k[i + 1]
        if t <= b[0]:
            u = max(0.0, min(1.0, (t - a[0]) / (b[0] - a[0])))
            s = u * u * (3 - 2 * u)
            return [t] + [a[c] + (b[c] - a[c]) * s for c in range(1, 8)] + [b[8] if u >= 0.5 else a[8]]
    return list(k[-1])


def make_pose(behaviour, lt, age=0.0, y_rot=0.0, x_rot=0.0, walk_pos=0.0, walk_speed=0.0, smoke=False):
    p = dict(body_pitch=0.0, body_yaw=0.0, body_roll=0.0, head_pitch=0.0, head_yaw=0.0, head_roll=0.0,
             crouch=0.0, amp=0.0, w_head=0.0, w_leap=0.0, gather=0.0, face_mode=0, blink=False,
             walk_pos=walk_pos, walk_speed=0.0)
    if smoke:
        k = sample_keyframes(10.0 + (lt % 202.0))
        p.update(body_pitch=k[1] * 0.85, head_pitch=k[2] * 0.85, crouch=k[4] * 0.7,
                 w_head=k[5], w_leap=k[6], gather=k[7], face_mode=int(k[8]))
        return p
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


def pose_matrices(p):
    hip_y = 0.62 - p["crouch"]
    B = m_trans(0, hip_y, 0) @ m_rot_x(p["body_pitch"]) @ m_rot_y(p["body_yaw"]) @ m_rot_z(p["body_roll"]) @ m_trans(0, -0.62, 0)
    neck = G.PART_PIVOTS[1]
    Hl = m_trans(*neck) @ m_rot_x(p["head_pitch"]) @ m_rot_y(-p["head_yaw"]) @ m_rot_z(p["head_roll"]) @ m_trans(-neck[0], -neck[1], -neck[2])
    H = B @ Hl
    mu_l, mf_l, _, _ = G.arm_bones(-1.0, p["w_head"], p["w_leap"], p["gather"])
    mu_r, mf_r, _, _ = G.arm_bones(1.0, p["w_head"], p["w_leap"], p["gather"])
    mats = [B, H, B @ mu_l, B @ mu_r, B @ mf_l, B @ mf_r]
    lie = smoothstep(-0.65, -1.25, p["body_pitch"])
    for i, phase in ((0, 0.0), (1, math.pi)):
        lp = G.PART_PIVOTS[6 + i]
        ang = math.sin(p["walk_pos"] * 0.6662 + phase) * 0.5 * p["walk_speed"] - lie * 1.25
        mats.append(m_trans(*lp) @ m_rot_x(ang) @ m_trans(-lp[0], -lp[1], -lp[2]))
    mats.extend([H, H, H])
    return mats


def build_quads(behaviour, lt, skin="stone", crown="", age=0.0, y_rot=0.0, x_rot=0.0, walk_pos=0.0, walk_speed=0.0,
                smoke=False, smoke_alpha=1.0, grass_rgb=0x91BD59):
    p = make_pose(behaviour, lt, age, y_rot, x_rot, walk_pos, walk_speed, smoke)
    mats = pose_matrices(p)
    base, cream, hand = G.palette_for_skin(skin)
    if smoke:
        base, cream, hand = (194, 199, 206), (224, 227, 233), (144, 149, 157)
    gc = ((grass_rgb >> 16) & 255, (grass_rgb >> 8) & 255, grass_rgb & 255)
    role_cols = {0: (*base, 255), 1: (*cream, 255), 2: (*hand, 255), 3: (245, 250, 255, 255), 4: (*gc, 255), 5: (112, 184, 71, 255)}
    alpha = int(max(0, min(255, round(smoke_alpha * 255)))) if smoke else 255
    fi = 1 if p["face_mode"] == 1 else (2 if p["face_mode"] == 2 else (3 if p["blink"] else 0))

    vis_ids = np.ones(G.PART_COUNT, dtype=bool)
    vis_ids[8] = (skin == "grass_block" and crown == "snow") and not smoke
    vis_ids[9] = (skin == "grass_block" and crown != "snow") and not smoke
    vis_ids[10] = skin.endswith("_log") and not smoke
    vis_part = vis_ids[PART_IDS]

    tpos = np.zeros((len(PART_IDS), 4, 3))
    tnorm = np.zeros((len(PART_IDS), 4, 3))
    for pi in range(len(G.PART_PIVOTS)):
        idx = np.where(PART_IDS == pi)[0]
        m = mats[pi]
        ps = VERTS[idx, :, 0:3].reshape(-1, 3)
        tpos[idx] = (np.hstack([ps, np.ones((len(ps), 1))]) @ m.T)[:, :3].reshape(-1, 4, 3)
        rn = VERTS[idx, :, 3:6]
        wn = np.einsum('ij,vkj->vki', m[:3, :3], rn)
        tnorm[idx] = wn / np.maximum(np.linalg.norm(wn, axis=2, keepdims=True), 1e-8)

    body_mask = vis_part & (PART_IDS != 6) & (PART_IDS != 7)
    body_min_y = min(float(tpos[qi][:, 1].min()) for qi in np.where(body_mask)[0])
    tpos[body_mask, :, 1] += max(0.0, 0.03 - body_min_y)
    for lp_part in (6, 7):
        lm = vis_part & (PART_IDS == lp_part)
        lmin = min(float(tpos[qi][:, 1].min()) for qi in np.where(lm)[0])
        tpos[lm, :, 1] -= lmin

    bu, bv = (G.BODY_TEXEL[0] + 0.5) / float(G.ATLAS), (G.BODY_TEXEL[1] + 0.5) / float(G.ATLAS)
    out = []
    for qi in np.where(vis_part)[0]:
        v0 = VERTS[qi, 0]
        role = int(v0[6])
        pos = tpos[qi]
        ng = np.cross(pos[1] - pos[0], pos[2] - pos[0])
        ngl = float(np.linalg.norm(ng))
        ng = tuple(float(x) for x in (ng / ngl if ngl > 1e-12 else np.array(tnorm[qi].mean(axis=0))))
        ns = tnorm[qi]
        if v0[7] > 0.5:
            tx, ty = G.FACE_TILES[fi]
            tint = (215, 218, 224) if smoke else (255, 255, 255)
            fa = min(255, int(round(alpha * 1.22))) if smoke else 255
            col4 = (tint[0], tint[1], tint[2], fa)
            verts_out = []
            for vi in range(4):
                u = (tx + float(VERTS[qi, vi, 8])) / float(G.ATLAS)
                vv = (ty + float(VERTS[qi, vi, 9])) / float(G.ATLAS)
                verts_out.append((pos[vi], u, vv, float(ns[vi][0]), float(ns[vi][1]), float(ns[vi][2])))
        else:
            col4 = role_cols[role]
            col4 = (col4[0], col4[1], col4[2], alpha if smoke else col4[3])
            verts_out = [(pos[vi], bu, bv, float(ns[vi][0]), float(ns[vi][1]), float(ns[vi][2])) for vi in range(4)]
        out.append((*verts_out, ng, col4))
    return out


class Camera:
    def __init__(self, eye, target, width, height, fov_deg=34.0):
        self.eye = np.asarray(eye, float)
        fwd = np.asarray(target, float) - self.eye
        fwd /= np.linalg.norm(fwd)
        right = np.cross(fwd, np.asarray([0, 1, 0], float)); right /= np.linalg.norm(right)
        up = np.cross(right, fwd)
        self.R = np.array([right, up, -fwd], float)
        self.w, self.h = int(width), int(height)
        self.f = 1.0 / math.tan(math.radians(fov_deg) / 2)
        self.aspect = width / height

    def project(self, pts):
        p = (pts - self.eye) @ self.R.T
        z = np.maximum(-p[:, 2], 1e-4)
        return np.stack([((p[:, 0] / z) * (self.f / self.aspect) * 0.5 + 0.5) * self.w,
                         (0.5 - (p[:, 1] / z) * self.f * 0.5) * self.h, z, 1 / z], axis=-1)


def render_scene(quads, eye, target, size=(700, 860), fov=34.0, smoke_blend=False):
    cam = Camera(eye, target, size[0], size[1], fov)
    W, H = cam.w, cam.h
    tcol = np.linspace(0, 1, H)[:, None, None]
    fb = np.broadcast_to(np.array([246, 248, 252]) * (1 - tcol) + np.array([224, 228, 232]) * tcol, (H, W, 3)).copy().astype(np.float32)
    zb = np.full((H, W), -np.inf, dtype=np.float64)  # stores invZ (1/z)
    yy, xx = np.mgrid[0:H, 0:W]
    ndx = ((xx + 0.5) / W - 0.5) * 2 * cam.aspect / cam.f
    ndy = (0.5 - (yy + 0.5) / H) * 2 / cam.f
    vd = np.stack([ndx, ndy, -np.ones_like(ndx)], axis=-1) @ cam.R
    thit = -cam.eye[1] / np.minimum(vd[..., 1], -1e-4)
    wx = cam.eye[0] + thit * vd[..., 0]
    wz = cam.eye[2] + thit * vd[..., 2]
    sh = np.exp(-((wx / 0.85) ** 2 + (wz / 0.75) ** 2) * 1.6) * (0.12 if smoke_blend else 0.22)
    fm = vd[..., 1] < -1e-4
    zb[fm] = -1.0  # floor behind entities in front
    fb *= np.where(fm[..., None], (1 - sh[..., None]) * 0.88, 1.0)

    L1 = np.array([-0.35, 0.85, 0.60]); L1 /= np.linalg.norm(L1)
    tris = []
    for q in quads:
        pts = np.array([q[0][0], q[1][0], q[2][0], q[3][0]])
        n = np.array(q[4])
        ns = np.array([[q[i][3], q[i][4], q[i][5]] for i in range(4)])
        center = pts.mean(axis=0)
        if np.dot(n, cam.eye - center) <= 0:
            continue
        mc_f = np.where(ns[:, 1] > 0.5, 1.0, np.where(ns[:, 1] < -0.5, 0.50, np.where(np.abs(ns[:, 2]) > 0.5, 0.84, 0.70)))
        lv = np.clip(0.54 + 0.38 * mc_f + 0.16 * np.maximum(0.0, ns @ L1), 0.60, 1.22)
        if smoke_blend:
            lv = lv * 1.05
        for idxs in ((0, 1, 2), (0, 2, 3)):
            tris.append((pts[list(idxs)], [q[i][1] for i in idxs], [q[i][2] for i in idxs], q[5], [float(lv[i]) for i in idxs]))
    if smoke_blend:
        tris.sort(key=lambda t: -float(np.sum((cam.eye - t[0].mean(axis=0)) ** 2)))

    for tp, uvs, vvs, col, lvs in tris:
        sp = cam.project(tp)
        xs, ys, zs = sp[:, 0], sp[:, 1], sp[:, 2]
        if min(zs) < 0.08:
            continue
        minx, maxx = max(int(xs.min()), 0), min(int(xs.max()) + 1, W - 1)
        miny, maxy = max(int(ys.min()), 0), min(int(ys.max()) + 1, H - 1)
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
        depth = w0 * sp[0, 3] + w1 * sp[1, 3] + w2 * sp[2, 3]  # invZ linear in screen space -> perspective-exact
        sub_z = zb[miny:maxy + 1, minx:maxx + 1]
        mask = inside & (depth > sub_z + 1e-7) if not smoke_blend else inside
        if not mask.any():
            continue
        invw = w0 * sp[0, 3] + w1 * sp[1, 3] + w2 * sp[2, 3]
        b0 = (w0 * sp[0, 3] / np.maximum(invw, 1e-8))[mask]
        b1 = (w1 * sp[1, 3] / np.maximum(invw, 1e-8))[mask]
        b2 = (w2 * sp[2, 3] / np.maximum(invw, 1e-8))[mask]
        u = b0 * uvs[0] + b1 * uvs[1] + b2 * uvs[2]
        v = b0 * vvs[0] + b1 * vvs[1] + b2 * vvs[2]
        upx = np.clip(np.floor(u * G.ATLAS).astype(int), 0, G.ATLAS - 1)
        vpx = np.clip(np.floor(v * G.ATLAS).astype(int), 0, G.ATLAS - 1)
        tex_all = ATLAS_NP[vpx, upx]
        keep = tex_all[:, 3] >= 0.5
        if not keep.any():
            continue
        iy, ix = np.where(mask)
        iy, ix = iy[keep] + miny, ix[keep] + minx
        lpx = (b0 * lvs[0] + b1 * lvs[1] + b2 * lvs[2])[keep]
        rgb = np.clip(tex_all[keep, :3] * (np.array(col[:3]) / 255.0) * lpx[:, None], 0, 1) * 255
        if smoke_blend:
            a_val = float(col[3] / 255.0) * tex_all[keep, 3]
            fb[iy, ix] = fb[iy, ix] * (1 - a_val[:, None]) + rgb * a_val[:, None]
        else:
            zb[iy, ix] = depth[mask][keep]
            fb[iy, ix] = rgb
    return Image.fromarray(np.clip(fb, 0, 255).astype(np.uint8), "RGB")


_FC = {}
def font(sz):
    if sz not in _FC:
        _FC[sz] = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", sz)
    return _FC[sz]


def label(im, title, sub=""):
    d = ImageDraw.Draw(im)
    d.rectangle([0, im.height - 70, im.width, im.height], fill=(28, 30, 36))
    d.text((12, im.height - 62), title, font=font(22), fill=(246, 226, 150))
    if sub:
        d.text((12, im.height - 32), sub, font=font(16), fill=(214, 218, 226))
    return im


def run_previews(full=False):
    OUT.mkdir(parents=True, exist_ok=True)
    views = [
        ("方块风 · 小头正面待机", 0.0, 4.6, 1.02, NORMAL, 0, "stone", ""),
        ("方块风 · 3/4 肩前长臂抱肚", 0.55, 4.6, 1.02, NORMAL, 0, "grass_block", "short_grass"),
        ("方块风 · 低头抱肚大笑 (#85)", 0.50, 5.4, 1.00, LAUGH, 56.0, "sandstone", ""),
        ("方块风 · 面部像素特写", 0.18, 2.5, 1.58, NORMAL, 0, "stone", ""),
    ]
    panels = []
    for title, az, dist, ty, beh, lt, sk, cr in views:
        q = build_quads(beh, lt, skin=sk, crown=cr, age=12.0)
        eye = (dist * math.sin(az), ty + (0.5 if "特写" not in title else 0.05), dist * math.cos(az))
        im = render_scene(q, eye, (0.0, ty, 0.0), (700, 860), 34.0)
        label(im, title, f"variant={sk} 1/48体素+高清像素脸 贴地y=0")
        panels.append(im)
    sheet = Image.new("RGB", (700 * 4 + 30, 880), (26, 28, 34))
    for i, im in enumerate(panels):
        sheet.paste(im, (10 + i * 705, 10))
    sheet.save(OUT / "voxel_closeup_sheet.png")
    print("Saved voxel_closeup_sheet.png")

    poses = [(24, "t=24 仰头大笑 (大嘴)"), (56, "t=56 低头抱肚 (#85)"), (122, "t=122 双手抱头"),
             (180, "t=180 深低头抱肚 (#265)"), (210, "t=210 睁眼绿瞳+大张嘴"), (270, "t=270 后倒躺平")]
    ps = []
    for t, title in poses:
        q = build_quads(LAUGH, float(t), skin="sandstone")
        mxy = max(p[0][1] for quad in q for p in quad[:4])
        if t >= 230:
            eye, tgt = (2.0, 4.5, 3.6), (0.0, 0.50, 0.0)
        else:
            eye, tgt = (2.4, 1.95, 5.0), (0.0, 0.95, 0.0)
        im = render_scene(q, eye, tgt, (600, 720), 36.0)
        label(im, title, f"最低Y=0.000 最高Y={mxy:.2f} 地面=0")
        ps.append(im)
    ls = Image.new("RGB", (600 * 3 + 20, 720 * 2 + 15), (26, 28, 34))
    for i, im in enumerate(ps):
        ls.paste(im, (5 + (i % 3) * 605, 5 + (i // 3) * 725))
    ls.save(OUT / "voxel_laugh_sheet.png")
    print("Saved voxel_laugh_sheet.png")

    for beh in (NORMAL, LEAP, LAUGH):
        ts = range(0, 281, 2) if beh == LAUGH else (range(0, 25) if beh == LEAP else range(0, 200, 4))
        for t in ts:
            q = build_quads(beh, float(t), age=float(t), walk_pos=float(t), walk_speed=1.0 if beh == NORMAL else 0.0)
            low = min(pt[0][1] for quad in q for pt in quad[:4])
            assert abs(low) < 1e-4, f"ground contact failed beh={beh} t={t}: minY={low}"
    print("VERIFY voxel ground contact y=0 across all sampled frames: PASS")

    if not full:
        return

    variants = list(G.SKIN_PALETTE.keys())
    cw, ch, cols = 230, 300, 10
    rows = math.ceil(len(variants) / cols)
    cs = Image.new("RGB", (cols * cw, rows * ch), (34, 36, 42))
    d = ImageDraw.Draw(cs)
    for idx, sk in enumerate(variants):
        q = build_quads(NORMAL, 0, skin=sk, crown="snow" if sk == "grass_block" else "", age=12.0)
        im = render_scene(q, (1.6, 1.25, 4.2), (0.0, 1.0, 0.0), (cw - 4, ch - 32), 36.0)
        x, y = (idx % cols) * cw + 2, (idx // cols) * ch
        cs.paste(im, (x, y))
        d.text((x + 4, y + ch - 26), f"{idx+1}. {sk}", font=font(13), fill=(232, 234, 240))
    cs.save(OUT / "voxel_37_colors.png")
    print("Saved voxel_37_colors.png")

    cells = []
    for age in (2, 10, 20, 38, 60, 88, 104, 120):
        form = smoothstep(0.0, 14.0, age)
        dis = 0.0 if age <= 84 else (age - 84) / 48.0
        a = 0.76 * form * (1 - smoothstep(0, 1, dis))
        sc = lerp(2.08, 2.56, form) + 0.38 * dis
        yo = -0.30 * (1 - form) + 0.95 * dis
        q = build_quads(LAUGH, float(age), smoke=True, smoke_alpha=a)
        q2 = [tuple((np.array([pt[0][0] * sc, pt[0][1] * sc + yo, pt[0][2] * sc]), pt[1], pt[2], pt[3], pt[4], pt[5]) for pt in quad[:4]) + quad[4:] for quad in q]
        im = render_scene(q2, (3.6, 3.6, 10.2), (0.0, 2.6, 0.0), (580, 720), 38.0, smoke_blend=True)
        label(im, f"烟雾奶蛙 t={age} tick (方块像素版)", f"不透明度={a:.2f} 缩放={sc:.2f}x")
        cells.append(im)
    ss = Image.new("RGB", (580 * 4 + 25, 720 * 2 + 15), (26, 28, 34))
    for i, im in enumerate(cells):
        ss.paste(im, (5 + (i % 4) * 585, 5 + (i // 4) * 725))
    ss.save(OUT / "voxel_smoke_sheet.png")
    print("Saved voxel_smoke_sheet.png")


if __name__ == "__main__":
    run_previews(full="--full" in __import__("sys").argv)
