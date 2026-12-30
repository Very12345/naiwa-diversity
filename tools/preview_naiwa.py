"""Small software preview rasterizer for the generated Naiwa model.

This does not touch Minecraft; it reads tools/naiwa_model_spec.json and the
generated texture to render orthographic previews of a few animation poses.
Run: python tools/preview_naiwa.py [output.png]
"""
import json
import math
import sys
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
spec = json.loads((ROOT / "tools/naiwa_model_spec.json").read_text(encoding="utf-8"))
TEX_DIR = ROOT / "src/main/resources/assets/naiwadiversity/textures/entity/naiwa"
_TEXTURES = {}


def texture(skin):
    key = skin if skin in spec["variants"] else "stone"
    if key not in _TEXTURES:
        _TEXTURES[key] = Image.open(TEX_DIR / f"{key}.png").convert("RGBA")
    return _TEXTURES[key]
TEX = spec["texture"]
BOXES = spec["boxes"]
PARTS = {p[0]: dict(parent=p[1], offset=p[2], rot=p[3], field=p[5]) for p in spec["parts"]}
KEYFRAMES = json.loads((ROOT / "tools/naiwa_laugh_keyframes.json").read_text(encoding="utf-8"))

DEG = math.pi / 180


def rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return [[1, 0, 0], [0, c, -s], [0, s, c]]


def rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return [[c, 0, s], [0, 1, 0], [-s, 0, c]]


def rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return [[c, -s, 0], [s, c, 0], [0, 0, 1]]


def mmul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def mvec(m, v):
    return [sum(m[i][k] * v[k] for k in range(3)) for i in range(3)]


def face_rects(u, v, w, h, d):
    d = int(d); w = int(w); h = int(h)
    if d == 0:
        return {"front": (u, v, w, h)}
    return {
        "top": (u + d, v, w, d),
        "bottom": (u + d + w, v, w, d),
        "right": (u, v + d, d, h),
        "front": (u + d, v + d, w, h),
        "left": (u + d + w, v + d, d, h),
        "back": (u + d + w + d, v + d, w, h),
    }


# face corners in local box coordinates, with UV normalised coords. Order: (pos, (tu,tv)) with tv 0 = top.
def face_geometry(origin, dims, face, rect):
    x, y, z = origin
    w, h, d = dims
    u0, v0, rw, rh = rect
    # use float bounds
    x0, y0, z0, x1, y1, z1 = x, y, z, x + w, y + h, z + d
    if face == "front":
        # viewed from -Z: left = x0, top = y0
        quad = [(x0, y0, z0, 0, 0), (x1, y0, z0, 1, 0), (x1, y1, z0, 1, 1), (x0, y1, z0, 0, 1)]
    elif face == "back":
        quad = [(x1, y0, z1, 0, 0), (x0, y0, z1, 1, 0), (x0, y1, z1, 1, 1), (x1, y1, z1, 0, 1)]
    elif face == "right":  # +X
        quad = [(x1, y0, z0, 0, 0), (x1, y0, z1, 1, 0), (x1, y1, z1, 1, 1), (x1, y1, z0, 0, 1)]
    elif face == "left":  # -X
        quad = [(x0, y0, z1, 0, 0), (x0, y0, z0, 1, 0), (x0, y1, z0, 1, 1), (x0, y1, z1, 0, 1)]
    elif face == "top":
        quad = [(x0, y0, z0, 0, 0), (x1, y0, z0, 1, 0), (x1, y0, z1, 1, 1), (x0, y0, z1, 0, 1)]
    else:  # bottom
        quad = [(x0, y1, z1, 0, 0), (x1, y1, z1, 1, 0), (x1, y1, z0, 1, 1), (x0, y1, z0, 0, 1)]
    return [(px_, py_, pz_, u0 + tu * rw, v0 + tv * rh) for (px_, py_, pz_, tu, tv) in quad]


def render(state, width=300, height=380, yaw=-18 * DEG, pitch=10 * DEG, center=(0, 12.5, 0), scale=8.0):
    """Render a pose; state provides per-part transform dicts and visibility."""
    transforms = state["transforms"]
    hidden_fields = set(state.get("hidden", []))
    world = {}
    for name, p in PARTS.items():
        if p["parent"] is None:
            world[name] = ([[1, 0, 0], [0, 1, 0], [0, 0, 1]], [0, 0, 0])
            continue
        pm, po = world[p["parent"]]
        t = transforms.get(name, {})
        ox, oy, oz = p["offset"]
        if "abs" in t:
            ox, oy, oz = t["abs"]
        oy += t.get("yAdd", 0.0)
        ox += t.get("xAdd", 0.0)
        oz += t.get("zAdd", 0.0)
        local_t = [po[i] + sum(pm[i][k] * (ox, oy, oz)[k] for k in range(3)) for i in range(3)]
        arx = t.get("xRot", p["rot"][0])
        ary = t.get("yRot", p["rot"][1])
        arz = t.get("zRot", p["rot"][2])
        rot = mmul(rot_z(arz), mmul(rot_y(ary), rot_x(arx)))
        sc = [t.get("xScale", 1), t.get("yScale", 1), t.get("zScale", 1)]
        sm = [[sc[0], 0, 0], [0, sc[1], 0], [0, 0, sc[2]]]
        local_m = mmul(pm, mmul(rot, sm))
        world[name] = (local_m, local_t)

    bg = (36, 38, 48, 255)
    tex = texture(state.get("skin", "stone"))
    img = Image.new("RGBA", (width, height), bg)
    pix = img.load()
    # camera rotation: yaw around Y then pitch around X
    cam = mmul(rot_x(pitch), rot_y(yaw))

    faces = []
    for b in BOXES:
        part = b["part"]
        cur = part
        hidden_now = False
        while cur is not None:
            if PARTS[cur]["field"] in hidden_fields or cur in hidden_fields:
                hidden_now = True
                break
            cur = PARTS[cur]["parent"]
        if hidden_now:
            continue
        M, T = world[part]
        u, v = b["uv"]
        w, h, d = b["dims"]
        rects = face_rects(u, v, w, h, d)
        faces_to_draw = ["front"] if d == 0 else list(rects.keys())
        for face in faces_to_draw:
            quad = face_geometry(b["origin"], (w, h, d), face, rects[face])
            pts = []
            for (lx, ly, lz, tu, tv) in quad:
                p = [T[i] + sum(M[i][k] * (lx, ly, lz)[k] for k in range(3)) for i in range(3)]
                p[0] -= center[0]; p[1] -= center[1]; p[2] -= center[2]
                c = mvec(cam, p)
                pts.append((c, tu, tv))
            depth = sum(p[0][2] for p in pts) / 4
            faces.append((depth, part, face, pts))
    # Z-buffered rendering, matching OpenGL per-pixel depth tests.
    zbuf = [[float("inf")] * width for _ in range(height)]

    def sample(tex_x, tex_y):
        ix = int(math.floor(tex_x)); iy = int(math.floor(tex_y))
        if ix < 0 or iy < 0 or ix >= TEX or iy >= TEX:
            return (0, 0, 0, 0)
        return tex.getpixel((ix, iy))

    for depth, part, face, pts in faces:
        # screen coords
        scr = []
        for c, tu, tv in pts:
            sx = width / 2 + c[0] * scale
            sy = height / 2 + c[1] * scale
            scr.append((sx, sy, c[2], tu, tv))
        # split into two triangles (0,1,2) and (0,2,3)
        for tri in ((0, 1, 2), (0, 2, 3)):
            (ax, ay, az, au, av), (bx, by, bz, bu, bv), (cx, cy, cz, cu, cv) = [scr[i] for i in tri]
            minx = max(0, int(min(ax, bx, cx)))
            maxx = min(width - 1, int(max(ax, bx, cx)) + 1)
            miny = max(0, int(min(ay, by, cy)))
            maxy = min(height - 1, int(max(ay, by, cy)) + 1)
            den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
            if abs(den) < 1e-9:
                continue
            inv = 1.0 / den
            for py_ in range(miny, maxy + 1):
                pyc = py_ + 0.5
                for px_ in range(minx, maxx + 1):
                    pxc = px_ + 0.5
                    l1 = ((by - cy) * (pxc - cx) + (cx - bx) * (pyc - cy)) * inv
                    l2 = ((cy - ay) * (pxc - cx) + (ax - cx) * (pyc - cy)) * inv
                    l3 = 1.0 - l1 - l2
                    if l1 < -1e-4 or l2 < -1e-4 or l3 < -1e-4:
                        continue
                    tu = l1 * au + l2 * bu + l3 * cu
                    tv = l1 * av + l2 * bv + l3 * cv
                    tz = l1 * az + l2 * bz + l3 * cz
                    if tz > zbuf[py_][px_] + 1e-5:
                        continue
                    c = sample(tu, tv)
                    if c[3] < 128:
                        continue
                    zbuf[py_][px_] = tz
                    pix[px_, py_] = c[:3] + (255,)
    return img.convert("RGB")


def sample_pose(t):
    def pack(k):
        return [k[1], k[2], k[3], k[4], k[5], k[6]]
    if t <= KEYFRAMES[0][0]:
        return pack(KEYFRAMES[0])
    for a, b in zip(KEYFRAMES, KEYFRAMES[1:]):
        if t <= b[0]:
            u = max(0.0, min(1.0, (t - a[0]) / (b[0] - a[0])))
            s = u * u * (3 - 2 * u)
            out = [a[k + 1] + (b[k + 1] - a[k + 1]) * s for k in range(4)]
            out += [b[5] if u >= 0.5 else a[5], b[6] if u >= 0.5 else a[6]]
            return out
    return pack(KEYFRAMES[-1])


def preset(name, skin="stone", crown=""):
    tr = {}
    arms_belly = True
    arms_head = False
    face = (True, False, False, True)

    if name.startswith("laugh_"):
        t = float(name.split("_")[1])
        if t >= 232:
            p = max(0.0, min(1.0, (t - 232) / (254 - 232)))
            ease = p * p
            tr["all"] = dict(abs=(0, 32 + (25.5 - 32) * ease, -4 * ease), xRot=(-3.14159265 / 2) * ease)
            tr["head"] = dict(xRot=-0.20)
            face = (True, False, True, False)
            if p < 1:
                arms_belly, arms_head = False, True
            else:
                arms_belly, arms_head = True, False
        else:
            pose = sample_pose(t)
            bp, hp, amp, cr, hh, fm = pose
            jig = math.sin(t * 1.25)
            tr["body"] = dict(xRot=bp + 0.025 * amp * jig, yAdd=cr, yScale=1 + 0.06 * amp * jig, zScale=1 + 0.10 * amp * jig, xScale=1 + 0.035 * amp * jig)
            tr["head"] = dict(xRot=hp - 0.03 * amp * jig, zRot=0.04 * math.sin(t * 0.23))
            tr["legLeft"] = dict(xRot=0.12 * cr)
            tr["legRight"] = dict(xRot=0.12 * cr)
            hands = int(round(hh))
            arms_belly = hands != 1
            arms_head = hands == 1
            face = (fm != 1, fm == 1, fm != 0, fm == 0)
    elif name == "leap":
        air = math.sin(math.pi * 0.5)
        tr["body"] = dict(yScale=1 + 0.15 * air, xScale=1 - 0.05 * air, zScale=1 - 0.04 * air, xRot=0.12 * air)
        tr["head"] = dict(xRot=-0.22 * air)
        arms_belly, arms_head = False, True
        face = (True, False, True, False)

    visible = {
        "armsBelly": arms_belly, "armsHead": arms_head,
        "eyesOpen": face[0], "eyesShut": face[1], "mouthOpen": face[2], "mouthClosed": face[3],
        "crownTuft": skin == "grass_block" and crown != "snow",
        "snowCap": crown == "snow",
        "leafTuft": skin.endswith("_log"),
    }
    hidden = [k for k, show in visible.items() if not show]
    return dict(transforms=tr, hidden=hidden, skin=skin, crown=crown)


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "reference" / "naiwa_preview.png"
    poses = ["idle_open", "laugh_24", "laugh_56", "laugh_132", "laugh_180", "laugh_244", "laugh_270"]
    imgs = []
    for p in poses:
        if p == "laugh_270":
            im = render(preset(p), width=280, height=340, scale=10, yaw=35 * DEG, pitch=55 * DEG, center=(0, 18, 8))
        else:
            im = render(preset(p), width=280, height=340, scale=8.5, yaw=-22 * DEG, pitch=8 * DEG)
        imgs.append(im)
        im.save(str(out).replace(".png", f"_{p}.png"))
    sheet = Image.new("RGB", (len(imgs) * 280, 340), (36, 38, 48))
    for i, im in enumerate(imgs):
        sheet.paste(im, (i * 280, 0))
    sheet.save(out)
    # front closeup of face/upper body
    im = render(preset("laugh_80"), width=360, height=360, scale=15, yaw=0, pitch=0, center=(0, 7, 0))
    im.save(str(out).replace(".png", "_face.png"))
    im = render(preset("idle_open"), width=360, height=360, scale=15, yaw=0, pitch=0, center=(0, 7, 0))
    im.save(str(out).replace(".png", "_idle_face.png"))
    print("wrote", out)
