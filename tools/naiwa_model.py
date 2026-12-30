"""Generate material-textured Naiwa skins, long-arm pear model and Java source.

Usage:
    python tools/naiwa_model.py [path/to/client-26.3.jar]

- Model height is 32 pixels (~2 blocks), with a wide pear belly and LONG two-bone
  arms whose hands rest right on the belly front.
- Geometry shares ONE flat front plane (z = -5) across non-overlapping strips;
  segment rotations follow ModelPart's rotationZYX convention exactly.
- Laugh keyframes follow the reference sequence, including the iconic HEAD-DOWN
  forward belly-laugh bows around t=56 and t=180 ticks.
"""
from pathlib import Path
import io
import json
import math
import sys
import zipfile
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
TEX = 256
OUT_DIR = ROOT / "src/main/resources/assets/naiwadiversity/textures/entity/naiwa"
OUT_JAVA = ROOT / "src/main/java/dev/naiwadiversity/client/NaiwaModel.java"
OUT_SPEC = ROOT / "tools/naiwa_model_spec.json"
OUT_KEYS = ROOT / "tools/naiwa_laugh_keyframes.json"

DEFAULT_MC_JAR = ROOT.parent / "toolchain/prism/libraries/net/minecraft/client/26.3/client-26.3.jar"
MC_JAR_PATH = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_MC_JAR

# Part tuple: (name, parent, offset(x,y,z), rot(xRot,yRot,zRot), boxes, fieldName)
# Boxes: (boxName, (x,y,z,w,h,d), painter)
BODY_WORLD_Y = 27.0  # body part sits 5 px above the ground (ground = 32 model px).

PARTS = [
    ("root", None, (0, 0, 0), (0, 0, 0), [], "root"),
    ("all", "root", (0, 24, 0), (0, 0, 0), [], "all"),
    ("body", "all", (0, -5, 0), (0, 0, 0), [
        ("belly_top", (-6, -15, -6, 12, 2, 12), "body"),
        ("belly_mid", (-9, -13, -6, 18, 11, 12), "body"),
        ("belly_low", (-6, -2, -6, 12, 3, 12), "body"),
    ], "body"),
    ("belly_patch", "body", (0, 0, 0), (0, 0, 0), [
        ("belly_plane", (-9, -15, -6.04, 18, 16, 0), "belly_patch"),
    ], "bellyPatch"),
    ("leg_left", "all", (3.0, -5, 0), (0, 0, 0), [
        ("leg_l", (-2, 0, -2, 4, 4, 4), "arm"),
        ("foot_l", (-2.5, 4, -3.5, 5, 1, 6), "feet"),
    ], "legLeft"),
    ("leg_right", "all", (-3.0, -5, 0), (0, 0, 0), [
        ("leg_r", (-2, 0, -2, 4, 4, 4), "arm"),
        ("foot_r", (-2.5, 4, -3.5, 5, 1, 6), "feet"),
    ], "legRight"),
    ("head", "body", (0, -17, 0), (0, 0, 0), [
        ("head_top", (-5, -10, -6, 10, 3, 12), "head"),
        ("head_mid", (-6, -7, -6, 12, 6, 12), "head"),
        ("head_low", (-5, -1, -6, 10, 3, 12), "head"),
    ], "head"),
]


def add_segment(name, parent, a_world, b_world, width, depth, painter, field):
    """Create a child part under `parent` (group sits at body origin) from world a to world b."""
    ax, ay, az = a_world[0], a_world[1] - BODY_WORLD_Y, a_world[2]
    dx, dy, dz = b_world[0] - a_world[0], b_world[1] - a_world[1], b_world[2] - a_world[2]
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    x_rot = math.asin(max(-1.0, min(1.0, dz / length)))
    z_rot = math.atan2(-dx, dy)
    h = int(round(length))
    PARTS.append((name, parent, (round(ax, 4), round(ay, 4), round(az, 4)), (x_rot, 0.0, z_rot), [
        (name + "_box", (-width / 2, -0.4, -depth / 2, width, h, depth), painter),
    ], field))


def add_hand(name, wrist_world, size, field):
    x, y, z = wrist_world[0], wrist_world[1] - BODY_WORLD_Y, wrist_world[2]
    w, h, d = size
    PARTS.append((name, "arms_belly", (round(x, 4), round(y, 4), round(z, 4)), (0, 0, 0), [
        (name + "_box", (-w / 2, -h / 2, -d / 2, w, h, d), "hand"),
    ], field))


# Belly arms group: long shoulder->elbow->wrist segments, hands pressed onto belly front.
PARTS.append(("arms_belly", "body", (0, 0, 0), (0, 0, 0), [], "armsBelly"))
for side, tag, sx in ((1, "r", 1), (-1, "l", -1)):
    shoulder = (sx * 5.6, 12.0, -5.2)
    elbow = (sx * 8.8, 18.2, -6.6)
    wrist = (sx * 2.8, 18.8, -8.3)
    add_segment(f"arm_ub_{tag}", "arms_belly", shoulder, elbow, 4, 3, "arm", f"armUb_{tag}")
    add_segment(f"arm_fb_{tag}", "arms_belly", elbow, wrist, 4, 3, "arm", f"armFb_{tag}")
    add_hand(f"hand_belly_{tag}", wrist, (5, 4, 2), f"handBelly_{tag}")

# Hands-to-head group (laugh interlude).
PARTS.append(("arms_head", "body", (0, 0, 0), (0, 0, 0), [], "armsHead"))
for side, tag, sx in ((1, "r", 1), (-1, "l", -1)):
    shoulder = (sx * 5.6, 12.0, -4.8)
    elbow = (sx * 8.0, 6.5, -5.4)
    wrist = (sx * 3.2, 2.0, -5.2)
    # Reuse add_segment then retarget parent/field under arms_head.
    before = len(PARTS)
    add_segment(f"arm_hb_{tag}", "arms_belly", shoulder, elbow, 3, 3, "arm", f"armHb_{tag}")
    p = PARTS[-1]
    PARTS[-1] = (p[0], "arms_head", p[2], p[3], p[4], p[5])
    add_segment(f"arm_hf_{tag}", "arms_belly", elbow, wrist, 3, 3, "arm", f"armHf_{tag}")
    p = PARTS[-1]
    PARTS[-1] = (p[0], "arms_head", p[2], p[3], p[4], p[5])
    PARTS.append((f"hand_head_{tag}", "arms_head",
                  (round(wrist[0], 4), round(wrist[1] - BODY_WORLD_Y, 4), round(wrist[2], 4)), (0, 0, 0), [
                      (f"hand_head_{tag}_box", (-2, -1, -1.5, 4, 2, 3), "hand"),
                  ], f"handHead_{tag}"))

PARTS += [
    ("snow_cap", "head", (0, 0, 0), (0, 0, 0), [
        ("snow_cap", (-4.5, -11, -4.5, 9, 1, 9), "snow"),
    ], "snowCap"),
    ("crown_tuft", "head", (0, 0, 0), (0, 0, 0), [
        ("tuft_mid", (-1, -13, -1, 2, 3, 2), "grass"),
        ("tuft_left", (-3, -12, -1, 1, 2, 2), "grass"),
        ("tuft_right", (2, -12, -1, 1, 2, 2), "grass"),
    ], "crownTuft"),
    ("leaf_tuft", "head", (0, 0, 0), (0, 0, 0), [
        ("leaf_a", (4.0, -8.0, -5.0, 2, 3, 2), "leaf"),
        ("leaf_b", (5.0, -9.0, -4.0, 2, 2, 2), "leaf"),
    ], "leafTuft"),
    # Lively green eyes: 4x4 rounded green with a single tiny pupil pixel (green dominates).
    ("eyes_open", "head", (0, 0, 0), (0, 0, 0), [
        ("eye_l_open", (-4.5, -8.0, -6.06, 4, 4, 0), "eye_open"),
        ("eye_r_open", (0.5, -8.0, -6.06, 4, 4, 0), "eye_open"),
    ], "eyesOpen"),
    # Soft green closed lids (still clearly green when bowing / squinting).
    ("eyes_shut", "head", (0, 0, 0), (0, 0, 0), [
        ("eye_l_shut", (-4.4, -7.0, -6.06, 4, 2, 0), "eye_shut"),
        ("eye_r_shut", (0.4, -7.0, -6.06, 4, 2, 0), "eye_shut"),
    ], "eyesShut"),
    ("mouth_closed", "head", (0, 0, 0), (0, 0, 0), [
        ("mouth_line", (-2.0, -1.4, -6.06, 4, 1, 0), "mouth_closed"),
    ], "mouthClosed"),
    ("mouth_open", "head", (0, 0, 0), (0, 0, 0), [
        ("mouth_laugh", (-4.0, -3.8, -6.06, 8, 5, 0), "mouth_open"),
    ], "mouthOpen"),
]

# Validate flat front planes for belly & head strips and non-overlap.
for pname, parent, off, rot, blist, field in PARTS:
    if field in ("body", "head"):
        zs = {b[1][2] for b in blist}
        ds = {b[1][5] for b in blist}
        assert zs == {-6} and ds == {12}, f"front plane mismatch on {field}"
        iv = sorted([(b[1][1], b[1][1] + b[1][4]) for b in blist])
        for a, b in zip(iv, iv[1:]):
            assert a[1] <= b[0] + 1e-6, f"overlapping strips on {field}"

# Laugh keyframes from the reference frames:
# (timeTicks, bodyPitch, headPitch, bellyAmp, crouchDrop, handsOnHead, faceMode)
# faceMode 0 = eyes open + small smile; 1 = squint green + open laugh mouth; 2 = eyes open + open mouth smile.
KEYFRAMES = [
    (0,   0.04,  0.06, 0.2, 0.0, 0, 0),
    (10,  0.02, -0.14, 0.5, 0.0, 0, 1),  # burst start
    (24, -0.08, -0.40, 1.0, 0.0, 0, 1),  # head-up laugh burst (#25/#50)
    (38,  0.18, -0.02, 1.0, 0.5, 0, 1),
    (56,  0.32,  0.22, 1.3, 1.1, 0, 1),  # HEAD-DOWN belly laugh (#85): ~31 deg down, mouth stays visible
    (68,  0.24,  0.16, 1.0, 0.7, 0, 1),
    (82,  0.03, -0.04, 0.3, 0.0, 0, 2),  # green-eyes smile breather (#115)
    (102, -0.08, -0.38, 1.0, 0.0, 0, 1), # burst (#150)
    (122, -0.05, -0.25, 0.7, 0.0, 1, 1), # hands on head (#175)
    (138,  0.05, -0.12, 0.8, 0.2, 1, 1),
    (150, -0.02, -0.15, 0.9, 0.2, 0, 1), # hands return to belly (#225)
    (164,  0.24,  0.10, 1.0, 0.8, 0, 1),
    (180,  0.40,  0.28, 1.4, 1.35, 0, 1), # DEEP HEAD-DOWN belly laugh (#265): ~39 deg down
    (195,  0.32,  0.22, 1.1, 1.0, 0, 1),
    (210, -0.10, -0.40, 1.2, 0.0, 0, 1), # final head-up burst (#300)
    (232, -0.06, -0.32, 1.0, 0.0, 0, 1), # start toppling backward
]
OUT_KEYS.write_text(json.dumps(KEYFRAMES, indent=1), encoding="utf-8")

VARIANT_IDS = [
    "stone", "granite", "andesite", "diorite", "sandstone", "red_sandstone", "calcite",
    "deepslate", "tuff", "dripstone_block", "grass_block",
    "oak_log", "spruce_log", "birch_log", "jungle_log", "acacia_log", "dark_oak_log",
    "mangrove_log", "cherry_log", "pale_oak_log", "poplar_log",
    "oak_leaves", "spruce_leaves", "birch_leaves", "jungle_leaves", "acacia_leaves",
    "dark_oak_leaves", "mangrove_leaves", "cherry_leaves", "pale_oak_leaves",
    "red_poplar_leaves", "orange_poplar_leaves", "yellow_poplar_leaves",
    "azalea_leaves", "flowering_azalea_leaves",
    "packed_ice", "air",
]
LEAF_TINTS = {"spruce_leaves": 0x619961, "birch_leaves": 0x80a755, "mangrove_leaves": 0x92bf49}


def hexc(s):
    s = s.lstrip("#")
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), 255)


def lerp(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(len(a)))


def multiply_tint(c, rgb, gain=1.06):
    out = []
    for k in range(3):
        factor = ((rgb >> (16 - k * 8)) & 255) / 255.0
        out.append(min(255, int(round(c[k] * factor * gain))))
    return tuple(out) + (255,)


def make_air_tile():
    im = Image.new("RGBA", (16, 16), (255, 255, 255, 255))
    for y in range(16):
        for x in range(16):
            wave = math.sin(x * 0.7 + y * 0.4) * 0.5 + math.cos(y * 0.9 - x * 0.3) * 0.5
            im.putpixel((x, y), lerp(hexc("BCE6F5"), hexc("E8F8FF"), 0.45 + 0.25 * wave))
    return im


MC = zipfile.ZipFile(MC_JAR_PATH)


def load_block_tile(name):
    im = Image.open(io.BytesIO(MC.read(f"assets/minecraft/textures/block/{name}.png"))).convert("RGBA")
    im.load()
    return im


def normalize_tile(im, tint_rgb=None):
    im = im.convert("RGBA")
    if im.size != (16, 16):
        im = im.resize((16, 16), Image.Resampling.BICUBIC)
    out = Image.new("RGBA", (16, 16))
    for y in range(16):
        for x in range(16):
            c = im.getpixel((x, y))
            if tint_rgb is not None:
                c = multiply_tint(c, tint_rgb)
            out.putpixel((x, y), c)
    opaque = [out.getpixel((x, y)) for y in range(16) for x in range(16) if out.getpixel((x, y))[3] > 128]
    ar = sum(c[0] for c in opaque) // len(opaque)
    ag = sum(c[1] for c in opaque) // len(opaque)
    ab = sum(c[2] for c in opaque) // len(opaque)
    for y in range(16):
        for x in range(16):
            c = out.getpixel((x, y))
            if c[3] < 128:
                out.putpixel((x, y), (int(ar * 0.86), int(ag * 0.86), int(ab * 0.86), 255))
            else:
                out.putpixel((x, y), (c[0], c[1], c[2], 255))
    return out


def avg_color(tile):
    n = 256
    r = sum(tile.getpixel((x, y))[0] for y in range(16) for x in range(16)) // n
    g = sum(tile.getpixel((x, y))[1] for y in range(16) for x in range(16)) // n
    b = sum(tile.getpixel((x, y))[2] for y in range(16) for x in range(16)) // n
    return (r, g, b, 255)


def tiles_for(variant):
    if variant == "air":
        t = make_air_tile()
        return t, t, avg_color(t)
    if variant == "grass_block":
        side = normalize_tile(load_block_tile("grass_block_side"))
        top = normalize_tile(load_block_tile("grass_block_top"), 0x79AA43)
        return side, top, avg_color(top)  # grassy green base tone for the frog body
    if variant.endswith("_leaves"):
        raw = load_block_tile(variant)
        colored = [raw.getpixel((x, y)) for y in range(16) for x in range(16) if raw.getpixel((x, y))[3] > 128]
        sat = sum(max(c[:3]) - min(c[:3]) for c in colored) / max(1, len(colored))
        tint = LEAF_TINTS.get(variant, 0x77AB2F) if sat < 5.0 else None
        t = normalize_tile(raw, tint)
        return t, t, avg_color(t)
    side = normalize_tile(load_block_tile(variant))
    try:
        top = normalize_tile(load_block_tile(variant + "_top"))
    except KeyError:
        top = side
    return side, top, avg_color(side)


PART_WORLD = {}
for pname, parent, off, rot, blist, field in PARTS:
    if parent is None:
        PART_WORLD[pname] = (0.0, 0.0, 0.0)
    else:
        pw = PART_WORLD[parent]
        PART_WORLD[pname] = tuple(pw[i] + off[i] for i in range(3))


def footprint(dims):
    w, h, d = dims
    if d == 0:
        return int(math.ceil(w)), int(math.ceil(h))
    return int(math.ceil(2 * (w + d))), int(math.ceil(h + d))


boxes = []
cursor_x = 1
cursor_y = 1
row_h = 0
for pname, parent, off, rot, blist, field in PARTS:
    po = PART_WORLD[pname]
    for bname, (x, y, z, w, h, d), painter in blist:
        fw, fh = footprint((w, h, d))
        if cursor_x + fw + 1 > TEX:
            cursor_x = 1
            cursor_y += row_h + 1
            row_h = 0
        u, v = cursor_x, cursor_y
        cursor_x += fw + 1
        row_h = max(row_h, fh)
        boxes.append(dict(part=pname, name=bname, origin=[x, y, z], dims=[w, h, d],
                          world_origin=[po[0] + x, po[1] + y, po[2] + z],
                          uv=[u, v], painter=painter))
assert cursor_y + row_h + 1 <= TEX, f"atlas overflow: {cursor_y + row_h}"


def face_rects(u, v, w, h, d):
    d = int(d); w = int(w); h = int(h)
    if d == 0:
        return {"front": (u, v, w, h)}
    return {
        "top": (u + d, v, w, d), "bottom": (u + d + w, v, w, d),
        "right": (u, v + d, d, h), "front": (u + d, v + d, w, h),
        "left": (u + d + w, v + d, d, h), "back": (u + d + w + d, v + d, w, h),
    }


GREEN_CORNER = hexc("7CC259")
GREEN_EDGE = hexc("A9E080")
GREEN_BRIGHT = hexc("C9F29B")
PUPIL = hexc("1C2416")
MOUTH_O = hexc("2B1913")
MOUTH_D = hexc("4D1D22")
MOUTH_T = hexc("D47373")
MOUTH_H = hexc("EA9A94")


def render_material_texture(side, top, base_rgb):
    img = Image.new("RGBA", (TEX, TEX), (0, 0, 0, 0))
    px = img.load()

    def sample_tile(tile, u, v):
        return tile.getpixel((min(15, max(0, int(u * 16))), min(15, max(0, int(v * 16)))))

    def shade_color(c, factor):
        return (min(255, int(c[0] * factor)), min(255, int(c[1] * factor)), min(255, int(c[2] * factor)), 255)

    def material_painter(face, rect, box, limb=False):
        x0, y0, w, h = rect
        ox, oy, oz = box["world_origin"]
        bw, bh, bd = box["dims"]
        tile = top if face in ("top", "bottom") else side
        face_factor = {"top": 1.07, "bottom": 0.76, "front": 1.0, "back": 0.92}.get(face, 0.88)
        limb_factor = 0.76 if limb else 1.0
        is_hand = limb and face in ("front", "back", "left", "right", "top")
        hand_tone = hexc("756552") if limb_factor == 0.80 else None
        if limb and box["name"].startswith("hand"):
            hand_tone = hexc("6E5F4C")
        for yy in range(h):
            for xx in range(w):
                ub = (xx + 0.5) / w
                vb = (yy + 0.5) / h
                if face in ("front", "back"):
                    wx, wy = ox + ub * bw, oy + vb * bh
                    u, v = (wx + 9.0) / 18.0, wy / 28.0
                    shade_grad = 1.04 - 0.08 * ((wy - 10.0) / 18.0)
                elif face in ("left", "right"):
                    wy = oy + vb * bh
                    wz = oz + (ub if face == "right" else 1 - ub) * bd
                    u, v = wz / 12.0, wy / 28.0
                    shade_grad = 1.0
                else:
                    u, v = ub, vb
                    shade_grad = 1.0
                tex_c = sample_tile(tile, u, v)
                base_use = base_rgb
                grain = 0.42
                fac_use = face_factor * shade_grad * limb_factor
                if box["name"].startswith("hand"):
                    # Distinct dark olive-tan hands so belly-clutching reads at a glance.
                    base_use = hexc("6E5F4C")
                    grain = 0.30
                    fac_use = face_factor * 1.05
                elif box["name"].startswith("foot"):
                    base_use = hexc("5E5040")
                    grain = 0.32
                    fac_use = face_factor
                soft = shade_color(base_use, fac_use)
                actual = shade_color(tex_c, fac_use)
                px[x0 + xx, y0 + yy] = lerp(soft, actual, grain)

    def belly_patch_painter(rect):
        x0, y0, w, h = rect
        cx, cy = (w - 1) / 2.0, h * 0.50
        rx, ry = w * 0.41, h * 0.465
        cream = hexc("FFF1D2")
        for yy in range(h):
            for xx in range(w):
                d = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2
                if d > 1.0:
                    continue
                mat = sample_tile(side, xx / max(1, w - 1), 0.30 + 0.62 * (yy / max(1, h - 1)))
                belly_tint = lerp(base_rgb, cream, 0.72)
                blend_tile = 0.34 if d < 0.84 else 0.28
                c = lerp(belly_tint, mat, blend_tile)
                if d > 0.88:
                    c = lerp(c, base_rgb, 0.28)
                light = 0.95 + 0.09 * (1 - d)
                px[x0 + xx, y0 + yy] = shade_color(c, light)

    def green_painter(face, rect, box):
        x0, y0, w, h = rect
        for yy in range(h):
            for xx in range(w):
                t = (xx + yy) / max(1, w + h - 1)
                px[x0 + xx, y0 + yy] = lerp(hexc("8CC45A"), hexc("3F7430"), t)

    def snow_painter(face, rect, box):
        x0, y0, w, h = rect
        for yy in range(h):
            for xx in range(w):
                px[x0 + xx, y0 + yy] = hexc("FFFFFF") if yy == 0 else hexc("D6EAF7")

    def eye_open(rect):
        x0, y0, w, h = rect
        art = [
            [GREEN_CORNER, GREEN_BRIGHT, GREEN_BRIGHT, GREEN_CORNER],
            [GREEN_BRIGHT, GREEN_BRIGHT, PUPIL, GREEN_EDGE],
            [GREEN_BRIGHT, GREEN_EDGE, GREEN_EDGE, GREEN_EDGE],
            [GREEN_CORNER, GREEN_EDGE, GREEN_EDGE, GREEN_CORNER],
        ]
        for yy in range(4):
            for xx in range(4):
                px[x0 + xx, y0 + yy] = art[yy][xx]

    def eye_shut(rect):
        x0, y0, w, h = rect
        gd = hexc("62A64B"); gl = hexc("B4E48E")
        for xx in range(4):
            px[x0 + xx, y0] = gd
            px[x0 + xx, y0 + 1] = gl

    def mouth_closed(rect):
        x0, y0, w, h = rect
        px[x0, y0] = hexc("5A4030"); px[x0 + 1, y0] = hexc("2E2118")
        px[x0 + 2, y0] = hexc("2E2118"); px[x0 + 3, y0] = hexc("5A4030")

    def mouth_open(rect):
        x0, y0, w, h = rect
        art = [
            [None, MOUTH_O, MOUTH_O, MOUTH_O, MOUTH_O, MOUTH_O, MOUTH_O, None],
            [MOUTH_O, MOUTH_D, MOUTH_D, MOUTH_D, MOUTH_D, MOUTH_D, MOUTH_D, MOUTH_O],
            [MOUTH_O, MOUTH_D, MOUTH_D, MOUTH_D, MOUTH_D, MOUTH_D, MOUTH_D, MOUTH_O],
            [MOUTH_O, MOUTH_T, MOUTH_H, MOUTH_T, MOUTH_T, MOUTH_T, MOUTH_D, MOUTH_O],
            [None, MOUTH_O, MOUTH_O, MOUTH_O, MOUTH_O, MOUTH_O, MOUTH_O, None],
        ]
        for yy in range(5):
            for xx in range(8):
                c = art[yy][xx]
                if c is not None:
                    px[x0 + xx, y0 + yy] = c

    for b in boxes:
        u, v = b["uv"]
        w, h, d = b["dims"]
        rects = face_rects(u, v, w, h, d)
        kind = b["painter"]
        if kind == "belly_patch":
            belly_patch_painter(rects["front"])
        elif kind == "eye_open":
            eye_open(rects["front"])
        elif kind == "eye_shut":
            eye_shut(rects["front"])
        elif kind == "mouth_closed":
            mouth_closed(rects["front"])
        elif kind == "mouth_open":
            mouth_open(rects["front"])
        elif kind == "grass":
            for face, rect in rects.items():
                green_painter(face, rect, b)
        elif kind == "snow":
            for face, rect in rects.items():
                snow_painter(face, rect, b)
        else:
            limb = kind in ("hand", "feet")
            for face, rect in rects.items():
                material_painter(face, rect, b, limb=limb)
    return img


OUT_DIR.mkdir(parents=True, exist_ok=True)
for variant_id in VARIANT_IDS:
    side, top, base_rgb = tiles_for(variant_id)
    render_material_texture(side, top, base_rgb).save(OUT_DIR / f"{variant_id}.png")
OUT_SPEC.write_text(json.dumps({"texture": TEX, "parts": PARTS, "boxes": boxes,
                               "variants": VARIANT_IDS}, indent=1), encoding="utf-8")


def fnum(n):
    if isinstance(n, int) or float(n).is_integer():
        return f"{int(n)}f"
    return f"{float(n):.6f}f"


def emit_boxes(part_name):
    lines = []
    for b in boxes:
        if b["part"] != part_name:
            continue
        u, v = b["uv"]
        x, y, z = b["origin"]
        w, h, d = b["dims"]
        lines.append(f"            .texOffs({u}, {v}).addBox({fnum(x)}, {fnum(y)}, {fnum(z)}, {fnum(w)}, {fnum(h)}, {fnum(d)})")
    return "\n".join(lines)


order = ["all", "body", "belly_patch", "leg_left", "leg_right", "head", "arms_belly", "arms_head",
         "snow_cap", "crown_tuft", "leaf_tuft", "eyes_open", "eyes_shut", "mouth_closed", "mouth_open"]
# Include nested arm segment parts before groups are fine because PartDefinition handles child lookup by parent var name.
part_var = {}


def emit_part(name, indent):
    _, parent, off, rot, blist, field = info[name]
    pname_var = "p_" + name
    lines = []
    if name in ("root",):
        return []
    lines.append(f"{indent}var {pname_var} = CubeListBuilder.create();")
    for b in blist:
        u, v = next((bb["uv"] for bb in boxes if bb["name"] == b[0] and bb["part"] == name), None)
        x, y, z, w, h, d = b[1]
        lines.append(f"{indent}{pname_var}.texOffs({u}, {v}).addBox({fnum(x)}, {fnum(y)}, {fnum(z)}, {fnum(w)}, {fnum(h)}, {fnum(d)});")
    parent_var = part_var.get(parent, "root")
    lines.append(f"{indent}part_var_put(\"{name}\", {parent_var}.addOrReplaceChild(\"{name}\", {pname_var}, PartPose.offsetAndRotation({fnum(off[0])}, {fnum(off[1])}, {fnum(off[2])}, {fnum(rot[0])}, {fnum(rot[1])}, {fnum(rot[2])})));")
    return lines


# Simpler: emit nested children explicitly using declared PartDefinition variables.
info = {p[0]: p for p in PARTS}
children_map = {}
for p in PARTS:
    children_map.setdefault(p[1], []).append(p[0])

emit_lines = ["        var p_root = mesh.getRoot();"]
visited = set()


def build_children(parent, indent):
    for child in children_map.get(parent, []):
        if child in visited:
            continue
        visited.add(child)
        _, par, off, rot, blist, field = info[child]
        pv = "p_" + child
        builder_lines = []
        for bname, dims, painter in blist:
            bb = next(x for x in boxes if x["part"] == child and x["name"] == bname)
            u, v = bb["uv"]
            x, y, z, w, h, d = dims
            builder_lines.append(f"            .texOffs({u}, {v}).addBox({fnum(x)}, {fnum(y)}, {fnum(z)}, {fnum(w)}, {fnum(h)}, {fnum(d)})")
        parent_var = "p_" + par
        if builder_lines:
            cb = "\n".join(builder_lines)
            emit_lines.append(f"{indent}var {pv} = {parent_var}.addOrReplaceChild(\"{child}\", CubeListBuilder.create()\n{cb},\n{indent}    PartPose.offsetAndRotation({fnum(off[0])}, {fnum(off[1])}, {fnum(off[2])}, {fnum(rot[0])}, {fnum(rot[1])}, {fnum(rot[2])}));")
        else:
            emit_lines.append(f"{indent}var {pv} = {parent_var}.addOrReplaceChild(\"{child}\", CubeListBuilder.create(), PartPose.offsetAndRotation({fnum(off[0])}, {fnum(off[1])}, {fnum(off[2])}, {fnum(rot[0])}, {fnum(rot[1])}, {fnum(rot[2])}));")
        build_children(child, indent)


# In Java, PartDefinition children need to be attached AFTER grandchildren? No: attach child to parent
# immediately after creating child, but our recursion emits children right after parent creation, so all
# parents exist before their children are added (we keep parent var names as PartDefinition). Fix var types:
build_children("root", "        ")
emit_lines_java = [l.replace("var p_", "net.minecraft.client.model.geom.builders.PartDefinition p_") for l in emit_lines]

# Fields we directly access in setupAnim (groups and simple parts).
group_fields = {
    "all": "all", "body": "body", "belly_patch": "bellyPatch", "leg_left": "legLeft", "leg_right": "legRight",
    "head": "head", "arms_belly": "armsBelly", "arms_head": "armsHead", "snow_cap": "snowCap",
    "crown_tuft": "crownTuft", "leaf_tuft": "leafTuft", "eyes_open": "eyesOpen", "eyes_shut": "eyesShut",
    "mouth_closed": "mouthClosed", "mouth_open": "mouthOpen",
}
fields = [group_fields[k] for k in group_fields]
gets = []
for name, field in group_fields.items():
    parent = info[name][1]
    if parent is None:
        gets.append(f"        this.{field} = root.getChild(\"{name}\");")
    else:
        # Chain direct child lookups from root down to target part.
        chain = []
        cur = name
        while info[cur][1] is not None:
            chain.append(info[cur][0])
            cur = info[cur][1]
        expr = "root"
        for seg in reversed(chain):
            expr += f".getChild(\"{seg}\")"
        gets.append(f"        this.{field} = {expr};")

valid_ids = sorted(VARIANT_IDS)
case_block = '            case ' + ', '.join(f'"{v}"' for v in valid_ids) + ' -> skin;\n            default -> "stone";'

# Java keyframe table from KEYFRAMES
kf_java_lines = []
for row in KEYFRAMES:
    t, bp, hp, amp, cr, hh, fm = row
    kf_java_lines.append(f"            new float[]{{{t}f, {bp}f, {hp}f, {amp}f, {cr}f, {hh}f, {fm}f}},")
kf_java = "\n".join(kf_java_lines)

setup_anim = r'''
    private static final float[][] KEYFRAMES = {
__KF__
    };

    @Override
    public void setupAnim(NaiwaRenderState state) {
        all.xRot = 0; all.yRot = 0; all.zRot = 0; all.x = 0; all.y = 32; all.z = 0;
        body.xRot = 0; body.yRot = 0; body.zRot = 0; body.x = 0; body.y = -5f; body.z = 0;
        body.xScale = 1; body.yScale = 1; body.zScale = 1;
        head.xRot = 0; head.yRot = 0; head.zRot = 0;
        legLeft.xRot = 0; legRight.xRot = 0;

        boolean logVariant = state.skin != null && state.skin.endsWith("_log");
        boolean grassVariant = "grass_block".equals(state.skin);
        boolean snowy = "snow".equals(state.crown);
        leafTuft.visible = logVariant;
        snowCap.visible = snowy;
        crownTuft.visible = grassVariant && !snowy;
        armsBelly.visible = true;
        armsHead.visible = false;

        float age = state.ageInTicks;
        int behaviour = state.behaviour;
        float t = state.laughTicks;

        if (behaviour == NaiwaEntity.LEAP) {
            // Jumping out of the broken blocks: stretch up and throw long arms wide.
            float p = Mth.clamp(t / (float) NaiwaEntity.LEAP_TICKS, 0f, 1f);
            float air = Mth.sin(p * 3.14159265f);
            body.yScale = 1f + 0.15f * air;
            body.xScale = 1f - 0.05f * air;
            body.zScale = 1f - 0.04f * air;
            body.xRot = 0.12f * air;
            head.xRot = -0.22f * air;
            setFace(true, false, true, false);
            armsBelly.visible = false;
            armsHead.visible = true;
            legLeft.xRot = 0.35f * air;
            legRight.xRot = 0.35f * air;
            all.y = 24f + 1.0f * air;
            return;
        }

        if (behaviour == NaiwaEntity.LAUGH) {
            final float fallEnd = 254f;
            if (t >= NaiwaEntity.PULSE_END) {
                // Topple backward onto the back, belly up, ending the standard laugh.
                float p = Mth.clamp((t - NaiwaEntity.PULSE_END) / (fallEnd - NaiwaEntity.PULSE_END), 0f, 1f);
                float ease = p * p;
                all.xRot = FALL_ROT * ease;
                all.y = 24f + (LYING_Y - 24f) * ease;
                all.z = LYING_Z * ease;
                setFace(true, false, true, false);
                if (p < 1f) {
                    armsBelly.visible = false;
                    armsHead.visible = true;
                    head.xRot = -0.20f;
                } else {
                    float settle = Mth.clamp((t - fallEnd) / 10f, 0f, 1f);
                    float bounce = Mth.sin(settle * 3.14159265f) * 0.035f * (1f - settle);
                    body.zScale = 1f + bounce;
                    body.yScale = 1f - bounce * 0.5f;
                    all.xRot = FALL_ROT + bounce * 1.2f;
                    armsBelly.visible = true; // hands rest on the big belly while lying
                    armsHead.visible = false;
                }
                return;
            }

            // Sample the reference keyframe table (smoothstep interpolation on body/head/crouch).
            float[] pose = samplePose(t);
            float bodyPitch = pose[K_BODY];
            float headPitch = pose[K_HEAD];
            float amp = pose[K_AMP];
            float crouch = pose[K_CROUCH];
            float jig = Mth.sin(t * 1.25f);
            body.xRot = bodyPitch + 0.025f * amp * jig;
            head.xRot = headPitch - 0.03f * amp * jig;
            head.zRot = 0.04f * Mth.sin(t * 0.23f);
            body.y = -5f + crouch;
            body.yScale = 1f + 0.06f * amp * jig;
            body.zScale = 1f + 0.10f * amp * jig;
            body.xScale = 1f + 0.035f * amp * jig;
            legLeft.xRot = 0.12f * crouch;
            legRight.xRot = 0.12f * crouch;

            boolean handsOnHead = ((int) pose[K_HANDS]) == 1;
            armsBelly.visible = !handsOnHead;
            armsHead.visible = handsOnHead;
            int faceMode = (int) pose[K_FACE];
            setFace(faceMode != 1, faceMode == 1, faceMode != 0, faceMode == 0);
            return;
        }

        // NORMAL (water-tamed): friendly pear with long hands resting on its big belly.
        setFace(true, false, false, true);
        head.xRot = state.xRot * 0.017453292f + Mth.sin(age * 0.14f) * 0.05f;
        head.yRot = state.yRot * 0.017453292f;
        float walk = state.walkAnimationPos * 0.6662f;
        float speed = Math.min(state.walkAnimationSpeed, 1f);
        legLeft.xRot = Mth.cos(walk) * 0.65f * speed;
        legRight.xRot = Mth.cos(walk + 3.14159265f) * 0.65f * speed;
        all.y = 24f + Mth.abs(Mth.cos(walk)) * 0.4f * speed;
        float breathe = Mth.sin(age * 0.09f) * 0.012f;
        body.yScale = 1f + breathe;
        body.zScale = 1f + breathe;
    }

    private static final int K_TIME = 0, K_BODY = 1, K_HEAD = 2, K_AMP = 3, K_CROUCH = 4, K_HANDS = 5, K_FACE = 6;

    private static float[] samplePose(float t) {
        if (t <= KEYFRAMES[0][K_TIME]) return KEYFRAMES[0];
        for (int i = 0; i < KEYFRAMES.length - 1; i++) {
            float[] a = KEYFRAMES[i];
            float[] b = KEYFRAMES[i + 1];
            if (t <= b[K_TIME]) {
                float u = Mth.clamp((t - a[K_TIME]) / (b[K_TIME] - a[K_TIME]), 0f, 1f);
                float s = u * u * (3f - 2f * u);
                float[] out = new float[a.length];
                out[K_TIME] = t;
                for (int k = 1; k <= 4; k++) out[k] = a[k] + (b[k] - a[k]) * s;
                boolean useNext = u >= 0.5f;
                out[K_HANDS] = useNext ? b[K_HANDS] : a[K_HANDS];
                out[K_FACE] = useNext ? b[K_FACE] : a[K_FACE];
                return out;
            }
        }
        return KEYFRAMES[KEYFRAMES.length - 1];
    }

    private void setFace(boolean eyesOpen, boolean eyesShut, boolean mouthOpen, boolean mouthClosed) {
        this.eyesOpen.visible = eyesOpen;
        this.eyesShut.visible = eyesShut;
        this.mouthOpen.visible = mouthOpen;
        this.mouthClosed.visible = mouthClosed;
    }

    private static final float FALL_ROT = -1.5707964f;
    private static final float LYING_Y = 21.0f;
    private static final float LYING_Z = -4f;
'''.replace("__KF__", kf_java)

java = f'''package dev.naiwadiversity.client;

import dev.naiwadiversity.NaiwaEntity;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;

/** Generated by tools/naiwa_model.py. Big pear Naiwa with long belly-clutching arms and material-textured skins. */
public final class NaiwaModel extends EntityModel<NaiwaRenderState> {{
    private final ModelPart {", ".join(fields)};

    public NaiwaModel(ModelPart root) {{
        super(root);
{chr(10).join(gets)}
    }}

    public static LayerDefinition createBodyLayer() {{
        MeshDefinition mesh = new MeshDefinition();
{chr(10).join(emit_lines_java)}
        return LayerDefinition.create(mesh, {TEX}, {TEX});
    }}

    public static Identifier textureFor(String skin) {{
        String variant = skin == null ? "stone" : switch (skin) {{
{case_block}
        }};
        return Identifier.fromNamespaceAndPath("naiwadiversity", "textures/entity/naiwa/" + variant + ".png");
    }}
{setup_anim}
}}
'''
OUT_JAVA.write_text(java.replace("\r\n", "\n"), encoding="utf-8")
print("wrote big pear model, long arms, material-blended skins and laugh keyframes; atlas rows", cursor_y + row_h)
