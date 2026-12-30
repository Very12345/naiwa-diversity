#!/usr/bin/env python3
"""Offline LBS skinning + textured preview renderer for smooth SMD2 Naiwa (mirrors Java math)."""
import math
import struct

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import voxel_gen as G
import smooth_model as SM

OUT = G.ROOT / "build" / "smooth_local" / "previews"
LEAP, LAUGH, NORMAL = 0, 1, 2


def load_bin(path=SM.BIN_OUT):
    raw = path.read_bytes()
    assert raw[:4] == b"SMD2"
    nv, nq = struct.unpack_from("<ii", raw, 4)
    off = 12
    pos = np.zeros((nv, 3), float)
    nrm = np.zeros((nv, 3), float)
    bw = np.zeros((nv, 8), float)
    for i in range(nv):
        vals = struct.unpack_from("<6f8B", raw, off)
        pos[i] = vals[:3]
        nrm[i] = vals[3:6]
        bw[i] = np.array(vals[6:], float) / 255.0
        off += 36
    qidx = np.zeros((nq, 4), np.int32)
    qkind = np.zeros(nq, np.uint8)
    quv = np.zeros((nq, 4, 2), float)
    for q in range(nq):
        qidx[q] = struct.unpack_from("<4i", raw, off)
        qkind[q] = raw[off + 16]
        quv[q] = np.array(struct.unpack_from("<8f", raw, off + 20)).reshape(4, 2)
        off += 52
    return pos, nrm, bw, qidx, qkind, quv


POS, NRM, BW, QIDX, QKIND, QUV = load_bin()

BIND_U, BIND_F = {}, {}
for side in (-1.0, 1.0):
    mu, mf, _, _ = SM.bind_arm_matrices(side)
    BIND_U[side] = np.linalg.inv(mu)
    BIND_F[side] = np.linalg.inv(mf)

LEG_PIVOT = [(-0.235, 0.5, 0.0), (0.235, 0.5, 0.0)]
_ATLAS_CACHE = {}


def atlas_for(skin):
    if skin not in _ATLAS_CACHE:
        p = SM.material_texture_path(skin)
        if not p.exists():
            SM.build_material_textures([skin])
        _ATLAS_CACHE[skin] = np.asarray(Image.open(p).convert("RGBA"), dtype=np.float32) / 255.0
    return _ATLAS_CACHE[skin]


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


def bone_matrices(p):
    hip_y = 0.62 - p["crouch"]
    B = SM.m_trans(0, hip_y, 0) @ SM.m_rot_x(p["body_pitch"]) @ SM.m_rot_y(p["body_yaw"]) @ SM.m_rot_z(p["body_roll"]) @ SM.m_trans(0, -0.62, 0)
    nx, ny, nz = SM.NECK_PIVOT
    Hl = SM.m_trans(nx, ny, nz) @ SM.m_rot_x(p["head_pitch"]) @ SM.m_rot_y(-p["head_yaw"]) @ SM.m_rot_z(p["head_roll"]) @ SM.m_trans(-nx, -ny, -nz)
    H = B @ Hl
    mu_l, mf_l, _, _ = SM.smooth_arm_bones(-1.0, p["w_head"], p["w_leap"], p["gather"])
    mu_r, mf_r, _, _ = SM.smooth_arm_bones(1.0, p["w_head"], p["w_leap"], p["gather"])
    mats = [
        B, H,
        B @ mu_l @ BIND_U[-1.0], B @ mu_r @ BIND_U[1.0],
        B @ mf_l @ BIND_F[-1.0], B @ mf_r @ BIND_F[1.0],
    ]
    lie = smoothstep(-0.65, -1.25, p["body_pitch"])
    for i, phase in ((0, 0.0), (1, math.pi)):
        lp = LEG_PIVOT[i]
        ang = math.sin(p["walk_pos"] * 0.6662 + phase) * 0.5 * p["walk_speed"] - lie * 1.25
        mats.append(SM.m_trans(*lp) @ SM.m_rot_x(ang) @ SM.m_trans(-lp[0], -lp[1], -lp[2]))
    return np.array(mats)


def skin_vertices(behaviour, lt, age=0.0, y_rot=0.0, x_rot=0.0, walk_pos=0.0, walk_speed=0.0):
    p = make_pose(behaviour, lt, age, y_rot, x_rot, walk_pos, walk_speed)
    mats = bone_matrices(p)
    n = len(POS)
    p_skin = np.zeros((n, 3), float)
    for b in range(8):
        wcol = BW[:, b]
        if not np.any(wcol > 0):
            continue
        mb = mats[b][:3, :3]
        tb = mats[b][:3, 3]
        p_skin += wcol[:, None] * (POS @ mb.T + tb)
    min_y = float(p_skin[:, 1].min())
    p_skin[:, 1] -= min_y
    return p_skin, p


def build_quads(behaviour, lt, skin="stone", crown="", age=0.0, y_rot=0.0, x_rot=0.0, walk_pos=0.0, walk_speed=0.0,
                grass_rgb=0x91BD59):
    p_skin, p = skin_vertices(behaviour, lt, age, y_rot, x_rot, walk_pos, walk_speed)
    mats = bone_matrices(p)
    n_skin = np.zeros_like(NRM)
    for b in range(8):
        wcol = BW[:, b]
        if not np.any(wcol > 0):
            continue
        n_skin += wcol[:, None] * (NRM @ mats[b][:3, :3].T)
    n_skin /= np.maximum(np.linalg.norm(n_skin, axis=1, keepdims=True), 1e-8)

    show_snow = skin == "grass_block" and crown == "snow"
    show_grass = skin == "grass_block" and crown != "snow"
    show_leaf = skin.endswith("_log")
    fi = 1 if p["face_mode"] == 1 else (2 if p["face_mode"] == 2 else (3 if p["blink"] else 0))
    tx, ty = G.FACE_TILES[fi]

    crown_tint = {SM.K_SNOW: (255, 255, 255, 255),
                  SM.K_GRASS: ((grass_rgb >> 16) & 255, (grass_rgb >> 8) & 255, grass_rgb & 255, 255),
                  SM.K_LEAF: (112, 184, 71, 255)}

    out = []
    for qi in range(len(QIDX)):
        kind = int(QKIND[qi])
        if kind == SM.K_SNOW and not show_snow:
            continue
        if kind == SM.K_GRASS and not show_grass:
            continue
        if kind == SM.K_LEAF and not show_leaf:
            continue
        idx = QIDX[qi]
        pts = p_skin[idx]
        ns = n_skin[idx]
        ng = np.cross(pts[1] - pts[0], pts[2] - pts[0])
        nl = np.linalg.norm(ng)
        ng = ng / nl if nl > 1e-12 else ns.mean(axis=0)
        if kind == SM.K_FACE:
            col4 = (255, 255, 255, 255)
            uv_list = [(tx + QUV[qi, vi][0], ty + QUV[qi, vi][1]) for vi in range(4)]
        elif kind == SM.K_BODY:
            col4 = (255, 255, 255, 255)
            uv_list = [tuple(QUV[qi, vi]) for vi in range(4)]
        else:
            col4 = crown_tint[kind]
            uv_list = [tuple(QUV[qi, vi]) for vi in range(4)]
        verts_out = []
        for vi in range(4):
            u, v = uv_list[vi]
            verts_out.append((pts[vi], u / 512.0, v / 512.0, float(ns[vi][0]), float(ns[vi][1]), float(ns[vi][2]), col4))
        out.append((*verts_out, tuple(float(x) for x in ng), col4))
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
    fb = np.broadcast_to(np.array([244, 247, 252]) * (1 - tcol) + np.array([218, 224, 232]) * tcol, (Hh, W, 3)).copy().astype(np.float32)
    zb = np.full((Hh, W), -np.inf, dtype=np.float64)
    yy, xx = np.mgrid[0:Hh, 0:W]
    ndx = ((xx + 0.5) / W - 0.5) * 2 * aspect / f
    ndy = (0.5 - (yy + 0.5) / Hh) * 2 / f
    vd = np.stack([ndx, ndy, -np.ones_like(ndx)], axis=-1) @ R
    thit = -cam_eye[1] / np.minimum(vd[..., 1], -1e-4)
    wx = cam_eye[0] + thit * vd[..., 0]
    wz = cam_eye[2] + thit * vd[..., 2]
    sh = np.exp(-((wx / 0.85) ** 2 + (wz / 0.8) ** 2) * 1.5) * 0.22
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
        mc_f = np.where(ny > 0.5, 1.0, np.where(ny < -0.5, 0.5, np.where(np.abs(nz) > 0.5, 0.86, 0.74)))
        ndotl = np.maximum(0.0, nx * L1[0] + ny * L1[1] + nz * L1[2])
        light = np.clip(0.60 + 0.30 * mc_f + 0.14 * ndotl, 0.68, 1.22)
        rgb = np.clip(tex[keep, :3] * light[keep, None], 0, 1) * 255.0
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
    d.rectangle([0, im.height - 66, im.width, im.height], fill=(26, 28, 34))
    d.text((10, im.height - 60), title, font=font(20), fill=(246, 226, 150))
    if sub:
        d.text((10, im.height - 30), sub, font=font(14), fill=(214, 218, 226))
    return im


def preview_sheets():
    OUT.mkdir(parents=True, exist_ok=True)
    views = [
        ("正面待机 · 头身臂身平滑连接", 0.0, 4.4, 1.05, NORMAL, 0, "stone", ""),
        ("3/4 近景 · 肩颈与抱肚过渡", 0.75, 4.4, 1.05, NORMAL, 0, "sandstone", ""),
        ("侧面轮廓 · 颈肩背曲线", 1.57, 4.5, 1.05, NORMAL, 0, "stone", ""),
        ("背部视角 · 无拼接缝", 2.7, 4.5, 1.05, NORMAL, 0, "grass_block", "short_grass"),
    ]
    ps = []
    for title, az, dist, ty, beh, lt, sk, cr in views:
        q = build_quads(beh, lt, skin=sk, crown=cr, age=12.0)
        eye = (dist * math.sin(az), ty + 0.4, dist * math.cos(az))
        im = render_scene(q, eye, (0.0, ty, 0.0), (680, 840), 34.0, skin=sk)
        label(im, title, f"调和蒙皮+像素贴图  variant={sk}")
        ps.append(im)
    sheet = Image.new("RGB", (680 * 4 + 30, 860), (24, 26, 32))
    for i, im in enumerate(ps):
        sheet.paste(im, (8 + i * 685, 8))
    sheet.save(OUT / "smooth_connections_sheet.png")

    poses = [(24, "t=24 仰头大笑大嘴"), (56, "t=56 低头抱肚"), (130, "t=130 双手抱头"),
             (180, "t=180 深低头抱肚"), (210, "t=210 睁眼绿瞳大张嘴"), (270, "t=270 后倒躺平")]
    ps = []
    for t, title in poses:
        q = build_quads(LAUGH, float(t), skin="sandstone")
        eye = (2.3, 2.0, 4.9) if t < 230 else (2.0, 4.2, 3.6)
        tgt = (0.0, 1.0, 0.0) if t < 230 else (0.0, 0.55, 0.0)
        im = render_scene(q, eye, tgt, (600, 720), 36.0, skin="sandstone")
        ys = [p[0][1] for quad in q for p in quad[:4]]
        label(im, title, f"最低Y={min(ys):.4f} 最高Y={max(ys):.2f} 地面=0")
        ps.append(im)
    ls = Image.new("RGB", (600 * 3 + 20, 720 * 2 + 15), (24, 26, 32))
    for i, im in enumerate(ps):
        ls.paste(im, (5 + (i % 3) * 605, 5 + (i // 3) * 725))
    ls.save(OUT / "smooth_laugh_poses.png")

    # Close-up face & shoulder zoom check (stone idle)
    q = build_quads(NORMAL, 0.0, skin="stone", age=12.0)
    z1 = render_scene(q, (0.0, 1.75, 2.3), (0.0, 1.55, 0.05), (640, 640), 32.0, skin="stone")
    z2 = render_scene(q, (2.2, 1.85, 2.4), (0.25, 1.25, 0.05), (640, 640), 32.0, skin="stone")
    z3 = render_scene(q, (1.8, 1.75, 2.9), (0.0, 1.0, 0.1), (640, 640), 34.0, skin="stone")
    z4 = render_scene(q, (0.0, 1.35, 3.6), (0.0, 1.1, 0.1), (640, 640), 34.0, skin="oak_log")
    zs = Image.new("RGB", (640 * 4 + 30, 660), (24, 26, 32))
    for i, im in enumerate((z1, z2, z3, z4)):
        label(im, ["头部像素五官+颈部平滑", "肩部与手臂连接特写", "抱肚手与前臂连接特写", "树干材质+叶冠像素风"][i], "")
        zs.paste(im, (5 + i * 645, 5))
    zs.save(OUT / "smooth_detail_zoom.png")

    lows = []
    for beh in (NORMAL, LEAP, LAUGH):
        ts = range(0, 281, 2) if beh == LAUGH else (range(0, 25) if beh == LEAP else range(0, 200, 4))
        for t in ts:
            p_skin, _ = skin_vertices(beh, float(t), age=float(t), walk_pos=float(t), walk_speed=1.0 if beh == NORMAL else 0.0)
            low = float(p_skin[:, 1].min())
            assert abs(low) < 1e-5, f"ground failed beh={beh} t={t}: {low}"
            assert np.all(np.isfinite(p_skin))
            lows.append(low)
    print(f"Ground contact y=0 PASS across {len(lows)} frames; total quads={len(QKIND)}, vertices={len(POS)}")


if __name__ == "__main__":
    preview_sheets()
