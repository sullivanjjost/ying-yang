"""Build the village: 14 buildings, every one of them different, in one .glb.

Run with Blender's Python (Blender 4.2+ or the `bpy` pip package):
    python tools/build_village.py

Writes assets/village.glb. Inside are 14 groups named b00 ... b13, in the same
order as VILLAGE in main.js, plus empties called "smoke" (chimney tops) and
"lamp" (lanterns that should cast light).

Every building is assembled from the same kit (walls, posts, lattice windows,
curved tiled roofs, firewalls, balconies, lanterns, barrels, fences...) but each
has its own shape: a merchant house, a thatched farmhouse, Huizhou houses with
stepped white firewalls, an L-shaped longhouse, an octagonal pagoda, a drum
tower, a hexagonal pavilion, a courtyard compound, a stilt house, a temple hall,
a row of terraced houses, a square tower and a granary.

Real-world detail that still reads at a distance is modelled as geometry: tile
rows, round tile ends along the eaves, hip ridges with upturned tips, lattice,
posts and beams. Dirt is baked into vertex colours: grime at the foot of every
wall and dark shadow under every eave (what your eye uses to judge depth). The
photo textures are added in main.js.
"""
import math
import random
from pathlib import Path

import bpy
from mathutils import noise, Vector

OUT = Path(__file__).resolve().parent.parent / "assets" / "village.glb"


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------
def srgb(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)


MATDEFS = {
    # name: (colour, roughness, metallic, emission)
    "plaster": ("#e2ddd2", 0.95, 0.0, None),
    "timber": ("#4a3a2e", 0.8, 0.0, None),
    "stone": ("#8a867e", 0.92, 0.0, None),
    "tile": ("#3c3f43", 0.55, 0.0, None),
    "ridge": ("#2c2e31", 0.5, 0.0, None),
    "thatch": ("#8e8576", 1.0, 0.0, None),
    "door": ("#3a2a22", 0.7, 0.0, None),
    "window_glow": ("#fff0dc", 0.6, 0.0, ("#ffe2b8", 2.0)),
    "window_dark": ("#191817", 0.4, 0.0, None),
    "lantern": ("#fff4e8", 0.6, 0.0, ("#fff0dc", 3.0)),
    "metal": ("#5e584e", 0.45, 0.8, None),
}
MATS = {}


def make_materials():
    for name, (col, rough, metal, emit) in MATDEFS.items():
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        p = m.node_tree.nodes.get("Principled BSDF")
        p.inputs["Base Color"].default_value = (*srgb(col), 1)
        p.inputs["Roughness"].default_value = rough
        p.inputs["Metallic"].default_value = metal
        if emit:
            p.inputs["Emission Color"].default_value = (*srgb(emit[0]), 1)
            p.inputs["Emission Strength"].default_value = emit[1]
        # Multiply by the vertex colour so the baked grime shows in Blender too.
        attr = m.node_tree.nodes.new("ShaderNodeVertexColor")
        attr.layer_name = "Col"
        mix = m.node_tree.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        mix.inputs[6].default_value = (*srgb(col), 1)
        m.node_tree.links.new(attr.outputs["Color"], mix.inputs[7])
        m.node_tree.links.new(mix.outputs[2], p.inputs["Base Color"])
        MATS[name] = m


# ---------------------------------------------------------------------------
# Geometry kit. Everything is written into one vertex list per material, so a
# building is a handful of meshes (fast to draw), not hundreds of objects.
# ---------------------------------------------------------------------------
class Acc:
    def __init__(self):
        self.v, self.f, self.tone, self.smooth = [], [], [], []


G = {}          # material -> Acc
EAVES = []      # (z, xmin, xmax, ymin, ymax): dark band under each roof
MARKS = []      # ("smoke" | "lamp", (x, y, z))
FR = [(0.0, 0.0, 0.0, 0.0)]   # transform stack: tx, ty, tz, rotation about z


def tf(p):
    tx, ty, tz, r = FR[-1]
    c, s = math.cos(r), math.sin(r)
    return (tx + p[0] * c - p[1] * s, ty + p[0] * s + p[1] * c, tz + p[2])


class frame:
    def __init__(self, dx=0.0, dy=0.0, dz=0.0, rot=0.0):
        self.a = (dx, dy, dz, rot)

    def __enter__(self):
        dx, dy, dz, rot = self.a
        t = tf((dx, dy, dz))
        FR.append((t[0], t[1], t[2], FR[-1][3] + rot))

    def __exit__(self, *e):
        FR.pop()


DEFAULT_JITTER = {"timber": (0.78, 1.18), "stone": (0.82, 1.15), "door": (0.85, 1.1),
                  "plaster": (0.94, 1.03), "tile": (0.9, 1.08)}


def put(mat, verts, faces, smooth=False, tone=None):
    if tone is None:
        lo, hi = DEFAULT_JITTER.get(mat, (1, 1))
        tone = random.uniform(lo, hi)
    a = G.setdefault(mat, Acc())
    o = len(a.v)
    a.v += [tf(p) for p in verts]
    a.tone += [tone] * len(verts)
    for f in faces:
        a.f.append(tuple(i + o for i in f))
        a.smooth.append(smooth)


def mark(kind, p):
    MARKS.append((kind, tf(p)))


def smoothstep(a, b, x):
    t = min(max((x - a) / (b - a), 0.0), 1.0)
    return t * t * (3 - 2 * t)


def box(mat, c, s, rot=0.0, tone=None, levels=()):
    """Box centred on c, size s, turned by rot. levels: extra horizontal cuts
    (heights from the bottom) so the baked grime and eave shadow have vertices."""
    hx, hy, hz = s[0] / 2, s[1] / 2, s[2] / 2
    zs = sorted({-hz, hz} | {l - hz for l in levels if 0 < l < s[2]})
    corners = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
    verts, faces = [], []
    for k in range(4):
        (x0, y0), (x1, y1) = corners[k], corners[(k + 1) % 4]
        b = len(verts)
        for z in zs:
            verts += [(x0, y0, z), (x1, y1, z)]
        for i in range(len(zs) - 1):
            a = b + 2 * i
            faces.append((a, a + 1, a + 3, a + 2))
    b = len(verts)
    verts += [(x, y, hz) for x, y in corners]
    faces.append((b, b + 1, b + 2, b + 3))
    b = len(verts)
    verts += [(x, y, -hz) for x, y in corners]
    faces.append((b + 3, b + 2, b + 1, b))
    with frame(*c, rot):
        put(mat, verts, faces, False, tone)


def _basis(d):
    d = Vector(d).normalized()
    a = Vector((0, 0, 1)) if abs(d.z) < 0.9 else Vector((1, 0, 0))
    u = d.cross(a).normalized()
    return u, d.cross(u)


def pipe(mat, pts, radii, n=8, cap=True, smooth=True, tone=None):
    """A tube along a polyline. radii: one number or one per point."""
    pts = [Vector(p) for p in pts]
    if not isinstance(radii, (list, tuple)):
        radii = [radii] * len(pts)
    verts, faces = [], []
    for i, p in enumerate(pts):
        d = pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]
        u, v = _basis(d)
        for k in range(n):
            a = 2 * math.pi * k / n
            verts.append(tuple(p + radii[i] * (math.cos(a) * u + math.sin(a) * v)))
    for i in range(len(pts) - 1):
        for k in range(n):
            a, b = i * n + k, i * n + (k + 1) % n
            faces.append((a, b, b + n, a + n))
    if cap:
        last = (len(pts) - 1) * n
        c0 = len(verts)
        verts.append(tuple(pts[0]))
        c1 = len(verts)
        verts.append(tuple(pts[-1]))
        for k in range(n):
            faces.append((c0, (k + 1) % n, k))
            faces.append((c1, last + k, last + (k + 1) % n))
    put(mat, verts, faces, smooth, tone)


def lathe(mat, c, profile, n=12, smooth=True, tone=None, a0=0.0):
    """Turned shape around a vertical axis: profile = [(radius, height), ...]."""
    verts, faces = [], []
    for r, z in profile:
        for k in range(n):
            a = a0 + 2 * math.pi * k / n
            verts.append((c[0] + r * math.cos(a), c[1] + r * math.sin(a), c[2] + z))
    for i in range(len(profile) - 1):
        for k in range(n):
            a, b = i * n + k, i * n + (k + 1) % n
            faces.append((a, b, b + n, a + n))
    top = len(verts)
    verts.append((c[0], c[1], c[2] + profile[-1][1]))
    bot = len(verts)
    verts.append((c[0], c[1], c[2] + profile[0][1]))
    last = (len(profile) - 1) * n
    for k in range(n):
        faces.append((top, last + k, last + (k + 1) % n))
        faces.append((bot, (k + 1) % n, k))
    put(mat, verts, faces, smooth, tone)


def prism(mat, n, R, z0, z1, levels=(), a0=0.0, tone=None):
    """Polygonal wall (n sides, corner radius R), flat-shaded."""
    prof = [(R, z0)] + [(R, z0 + l) for l in levels if 0 < l < z1 - z0] + [(R, z1)]
    lathe(mat, (0, 0, 0), prof, n=n, smooth=False, tone=tone, a0=a0)


# ---------------------------------------------------------------------------
# Roofs
# ---------------------------------------------------------------------------
def register_eave(z, hw, hd):
    pts = [tf((sx * hw, sy * hd, z)) for sx in (-1, 1) for sy in (-1, 1)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    EAVES.append((pts[0][2], min(xs), max(xs), min(ys), max(ys)))


def roof_rect(kind, W, D, H, z0, over=0.7, over_x=None, lift=0.5, tile=0.3,
              thick=0.14, caps=True, ridge=True, step=0.1, gable_walls=True, horns=True):
    """A curved roof over a W x D footprint (ridge along x).
    kind: hip | xieshan (hip-and-gable) | gable | shed | thatch."""
    hw = W / 2 + (over if over_x is None else over_x)
    hd = D / 2 + over
    rx = max(hw - hd, 0.0)
    mat = "thatch" if kind == "thatch" else "tile"

    def base(x, y):
        sy = min(abs(y) / hd, 1.0)
        sx = min(max(abs(x) - rx, 0.0) / hd, 1.0)
        if kind == "gable":
            return H * (1 - sy) ** 1.45 + lift * 0.12 * sy ** 5, x, sy
        if kind == "shed":
            t = (y + hd) / (2 * hd)
            return H * t + lift * 0.1 * (1 - t) ** 5, x, 1.0
        s = max(sx, sy)
        if kind == "thatch":
            z = H * max(1 - s ** 1.6, 0) ** 0.85
            z += 0.07 * noise.noise(Vector((x * 1.7, y * 1.7, z0)))
            return z, None, s
        zb = H * (1 - s) ** 1.6
        if kind == "xieshan":
            zb = min(H * (1 - sy) ** 1.6, zb * 1.9)
        z = zb + lift * min(sx, sy) ** 3 + lift * 0.18 * s ** 5
        return z, (x if sy >= sx else y), s

    def top(x, y):
        z, along, s = base(x, y)
        if along is not None:
            z += 0.045 * abs(math.sin(math.pi * along / tile)) * min(1, s * 6 if kind != "shed" else 1)
        return z

    nx, ny = max(2, math.ceil(2 * hw / step)), max(2, math.ceil(2 * hd / step))
    verts, faces = [], []
    for i in range(nx + 1):
        x = -hw + 2 * hw * i / nx
        for j in range(ny + 1):
            y = -hd + 2 * hd * j / ny
            verts.append((x, y, z0 + top(x, y)))
    for i in range(nx):
        for j in range(ny):
            a = i * (ny + 1) + j
            faces.append((a, a + ny + 1, a + ny + 2, a + 1))
    # Rim (the thickness of the eave), walking the border anticlockwise.
    border = [(i, 0) for i in range(nx)] + [(nx, j) for j in range(ny)] + \
             [(i, ny) for i in range(nx, 0, -1)] + [(0, j) for j in range(ny, 0, -1)]
    nb = len(verts)
    for (i, j) in border:
        x, y, z = verts[i * (ny + 1) + j]
        verts.append((x, y, z - thick))
    for k, (i, j) in enumerate(border):
        i2, j2 = border[(k + 1) % len(border)]
        p, q = i * (ny + 1) + j, i2 * (ny + 1) + j2
        faces.append((p, nb + k, nb + (k + 1) % len(border), q))
    put(mat, verts, faces, True, 1.0)
    # Underside: a coarse grid without tile rows.
    cx, cy = max(2, nx // 5), max(2, ny // 5)
    verts, faces = [], []
    for i in range(cx + 1):
        x = -hw + 2 * hw * i / cx
        for j in range(cy + 1):
            y = -hd + 2 * hd * j / cy
            verts.append((x, y, z0 + base(x, y)[0] - thick))
    for i in range(cx):
        for j in range(cy):
            a = i * (cy + 1) + j
            faces.append((a, a + 1, a + cy + 2, a + cy + 1))
    put("timber" if kind != "thatch" else "thatch", verts, faces, True, 0.55)
    register_eave(z0, hw, hd)

    if kind == "thatch":
        if ridge:
            pipe("thatch", [(-rx - 0.2, 0, z0 + H - 0.05), (rx + 0.2, 0, z0 + H - 0.05)], 0.2, n=10, tone=0.8)
        return base

    # Main ridge: a solid ridge block with a rounded cap and upturned ends.
    if ridge and kind != "shed":
        x1 = hw if kind == "gable" else rx + 0.1
        if x1 > 0.15:
            box("ridge", (0, 0, z0 + H + 0.08), (2 * x1, 0.2, 0.26))
            pipe("ridge", [(-x1, 0, z0 + H + 0.22), (x1, 0, z0 + H + 0.22)], 0.07, n=8)
        if horns:
            for sg in (-1, 1):
                pipe("ridge", [(sg * x1, 0, z0 + H + 0.12), (sg * (x1 + 0.18), 0, z0 + H + 0.25),
                               (sg * (x1 + 0.28), 0, z0 + H + 0.55)], [0.14, 0.1, 0.03], n=8)
    # Hip ridges, curving down to upturned corner tips.
    if kind in ("hip", "xieshan"):
        for sx_ in (-1, 1):
            for sy_ in (-1, 1):
                pts = []
                for k in range(16):
                    t = 0.06 + 0.94 * k / 15
                    x, y = sx_ * (rx + (hw - rx) * t), sy_ * hd * t
                    if kind == "xieshan" and t < 0.35:
                        continue
                    pts.append((x * 0.99, y * 0.99, z0 + base(x * 0.99, y * 0.99)[0] + 0.08))
                x, y, z = pts[-1]
                pts.append((x + sx_ * 0.18, y + sy_ * 0.18, z + 0.22))
                pipe("ridge", pts, [0.075] * (len(pts) - 1) + [0.035], n=7)
    # Barge boards up the gable edges.
    if kind in ("gable", "shed"):
        for sx_ in (-1, 1):
            pts = [(sx_ * hw, -hd + 2 * hd * k / 14, 0) for k in range(15)]
            pts = [(x, y, z0 + base(x, y)[0] + 0.03) for x, y, _ in pts]
            pipe("ridge", pts, 0.06, n=6)
        if gable_walls and kind == "gable":
            W2 = W / 2 - 0.02
            for sx_ in (-1, 1):
                ys = [-D / 2 + D * k / 12 for k in range(13)]
                verts, faces = [], []
                for y in ys:
                    verts += [(sx_ * W2, y, z0 - 0.05), (sx_ * W2, y, z0 + base(W2, y)[0] - thick)]
                for k in range(12):
                    a = 2 * k
                    f = (a, a + 2, a + 3, a + 1)
                    faces.append(f if sx_ > 0 else f[::-1])
                put("plaster", verts, faces, False, 0.92)
    # Round tile ends along the eaves.
    if caps:
        for sy_ in (-1, 1):
            k0 = int(-hw / tile) - 1
            for k in range(k0, -k0 + 1):
                x = (k + 0.5) * tile
                if abs(x) > hw - 0.08:
                    continue
                if kind == "shed" and sy_ > 0:
                    continue
                y = sy_ * hd
                z = z0 + base(x, y * 0.995)[0] + 0.02
                pipe("ridge", [(x, y - sy_ * 0.05, z), (x, y + sy_ * 0.03, z)], 0.058, n=6, smooth=False)
        if kind in ("hip", "xieshan"):
            for sx_ in (-1, 1):
                k0 = int(-hd / tile) - 1
                for k in range(k0, -k0 + 1):
                    y = (k + 0.5) * tile
                    if abs(y) > hd - 0.08:
                        continue
                    x = sx_ * hw
                    z = z0 + base(x * 0.995, y)[0] + 0.02
                    pipe("ridge", [(x - sx_ * 0.05, y, z), (x + sx_ * 0.03, y, z)], 0.058, n=6, smooth=False)
    return base


def roof_poly(n, Ra, H, z0, over=0.8, lift=0.6, tile=0.28, thick=0.14, a0=0.0, finial=True):
    """Pyramidal roof over a regular n-sided plan (apothem Ra)."""
    Ro = Ra + over
    seg = 2 * math.pi / n
    NR = max(6, int(Ro / 0.12))
    side = 2 * Ro * math.tan(math.pi / n)
    M = max(4, math.ceil(side / 0.08))

    def pos(r, s, t, corr=True):
        a = a0 + seg * (s + t)
        rho = Ro * r / math.cos(seg * (t - 0.5))
        x, y = rho * math.cos(a), rho * math.sin(a)
        corner = abs(2 * t - 1)
        z = H * (1 - r) ** 1.6 + lift * r ** 3 * corner ** 4 + lift * 0.15 * r ** 5
        if corr:
            z += 0.045 * abs(math.sin(math.pi * (t - 0.5) * side * r / tile)) * smoothstep(0.1, 0.35, r)
        return (x, y, z0 + z)

    verts, faces = [(0, 0, z0 + H)], []
    ring = n * M
    for j in range(1, NR + 1):
        r = j / NR
        for s in range(n):
            for m in range(M):
                verts.append(pos(r, s, m / M))
    for k in range(ring):
        faces.append((0, 1 + k, 1 + (k + 1) % ring))
    for j in range(NR - 1):
        for k in range(ring):
            a, b = 1 + j * ring + k, 1 + j * ring + (k + 1) % ring
            faces.append((a, a + ring, b + ring, b))
    last = 1 + (NR - 1) * ring
    nb = len(verts)
    for k in range(ring):
        x, y, z = verts[last + k]
        verts.append((x, y, z - thick))
    for k in range(ring):
        faces.append((last + k, nb + k, nb + (k + 1) % ring, last + (k + 1) % ring))
    put("tile", verts, faces, True, 1.0)
    # Underside.
    verts, faces = [(0, 0, z0 + H * 0.6)], []
    for s in range(n):
        for m in range(2):
            x, y, z = pos(1, s, m / 2, False)
            verts.append((x, y, z - thick))
    for k in range(2 * n):
        faces.append((0, 1 + (k + 1) % (2 * n), 1 + k))
    put("timber", verts, faces, True, 0.5)
    register_eave(z0, Ro, Ro)
    # Hip ridges with upturned tips.
    for s in range(n):
        pts = [pos(0.06 + 0.94 * k / 13, s, 0.0, False) for k in range(14)]
        pts = [(x, y, z + 0.07) for x, y, z in pts]
        a = a0 + seg * s
        x, y, z = pts[-1]
        pts.append((x + 0.2 * math.cos(a), y + 0.2 * math.sin(a), z + 0.25))
        pipe("ridge", pts, [0.07] * 14 + [0.03], n=7)
    # Round tile ends along each eave.
    for s in range(n):
        cnt = int(side / tile)
        for k in range(cnt):
            t = (k + 0.5) / cnt
            if abs(2 * t - 1) > 0.9:
                continue
            x, y, z = pos(1, s, t, False)
            a = a0 + seg * (s + 0.5)
            dx, dy = math.cos(a), math.sin(a)
            pipe("ridge", [(x - dx * 0.05, y - dy * 0.05, z + 0.02), (x + dx * 0.03, y + dy * 0.03, z + 0.02)],
                 0.055, n=6, smooth=False)
    if finial:
        lathe("metal", (0, 0, z0 + H - 0.05), [(0.16, 0), (0.22, 0.12), (0.1, 0.3), (0.16, 0.45), (0.12, 0.62),
                                                (0.05, 0.75), (0.03, 1.4), (0.0, 1.55)], n=10)


# ---------------------------------------------------------------------------
# Walls, doors, windows
# ---------------------------------------------------------------------------
FACE_ROT = {"front": 0.0, "right": math.pi / 2, "back": math.pi, "left": -math.pi / 2}


def face_half(W, D, f):
    return D / 2 if f in ("front", "back") else W / 2


def window(u, z, half, w=0.9, h=0.75, glow=True, kind="lattice"):
    """A window on the face whose outside is -y at y = -half (face frame)."""
    y = -half - 0.02
    if kind == "small":
        # A small high window in a stone frame (Huizhou style).
        box("stone", (u, y - 0.03, z), (w + 0.24, 0.1, h + 0.24))
        box("window_glow" if glow else "window_dark", (u, y - 0.06, z), (w, 0.06, h))
        for k in range(1, 4):
            box("timber", (u - w / 2 + w * k / 4, y - 0.1, z), (0.04, 0.05, h))
        return
    box("window_glow" if glow else "window_dark", (u, y + 0.01, z), (w, 0.06, h))
    nv, nh = max(2, round(w / 0.17)), max(2, round(h / 0.17))
    for k in range(1, nv):
        box("timber", (u - w / 2 + w * k / nv, y - 0.03, z), (0.035, 0.05, h), tone=0.9)
    for k in range(1, nh):
        box("timber", (u, y - 0.03, z - h / 2 + h * k / nh), (w, 0.05, 0.035), tone=0.9)
    # Frame and sill.
    box("timber", (u, y - 0.04, z + h / 2 + 0.05), (w + 0.22, 0.09, 0.1))
    box("timber", (u, y - 0.04, z - h / 2 - 0.05), (w + 0.22, 0.12, 0.1))
    for sg in (-1, 1):
        box("timber", (u + sg * (w / 2 + 0.05), y - 0.04, z), (0.1, 0.09, h + 0.2))


def door(u, z0, half, w=1.1, h=2.0, kind="plank", hood=False):
    y = -half - 0.02
    box("window_dark", (u, y + 0.015, z0 + h / 2), (w, 0.05, h))   # dark doorway behind
    if kind == "lattice":
        n = 2 if w < 1.5 else 4
        for k in range(n):
            cu = u - w / 2 + w * (k + 0.5) / n
            window(cu, z0 + h * 0.62, half + 0.01, w / n - 0.08, h * 0.55, glow=True)
            box("door", (cu, y - 0.02, z0 + h * 0.18), (w / n - 0.06, 0.06, h * 0.32))
    elif kind == "open":
        pass
    else:
        # Two plank leaves, one a little ajar.
        box("door", (u - w / 4, y - 0.02, z0 + h / 2), (w / 2 - 0.03, 0.07, h))
        with frame(u + w / 2, y, 0, 0.5):
            box("door", (-w / 4, -0.04, z0 + h / 2), (w / 2 - 0.03, 0.07, h))
    box("timber", (u, y - 0.05, z0 + h + 0.08), (w + 0.4, 0.12, 0.16))
    for sg in (-1, 1):
        box("timber", (u + sg * (w / 2 + 0.06), y - 0.05, z0 + h / 2), (0.12, 0.1, h + 0.05))
    box("stone", (u, y - 0.35, z0 - 0.08), (w + 0.5, 0.7, 0.16))
    if hood:
        with frame(u, y - 0.35, 0):
            roof_rect("gable", w + 0.6, 0.6, 0.35, z0 + h + 0.35, over=0.25, lift=0.25, tile=0.24,
                      thick=0.08, gable_walls=False, horns=True)


def lantern(x, y, z, light=False, s=1.0):
    pipe("metal", [(x, y, z + 0.55 * s), (x, y, z + 0.38 * s)], 0.01, n=4, cap=False)
    lathe("timber", (x, y, z + 0.34 * s), [(0.09 * s, 0), (0.09 * s, 0.04 * s)], n=10)
    lathe("lantern", (x, y, z), [(0.07 * s, 0.0), (0.16 * s, 0.07 * s), (0.19 * s, 0.17 * s),
                                  (0.16 * s, 0.27 * s), (0.07 * s, 0.34 * s)], n=12)
    lathe("timber", (x, y, z - 0.04 * s), [(0.08 * s, 0), (0.08 * s, 0.04 * s)], n=10)
    pipe("metal", [(x, y, z - 0.04 * s), (x, y, z - 0.2 * s)], 0.015, n=4)
    if light:
        mark("lamp", (x, y, z + 0.17 * s))


def walls(W, D, Hw, z0, bays=3, door_bay=None, door_kind="plank", lit=0.6, faces=("front", "back", "left", "right"),
          posts=True, win_h=None, side_windows=True, small=False):
    """Plaster walls with a timber frame, a door and lattice windows."""
    box("plaster", (0, 0, z0 + Hw / 2), (W, D, Hw), levels=(0.15, 0.55, Hw - 1.0, Hw - 0.4))
    if posts:
        for i in range(bays + 1):
            x = -W / 2 + W * i / bays
            for y in (-D / 2, D / 2):
                box("timber", (x, y, z0 + Hw / 2), (0.2, 0.2, Hw), levels=(0.5, Hw - 0.6))
        for x in (-W / 2, W / 2):
            box("timber", (x, 0, z0 + Hw / 2), (0.2, 0.2, Hw), levels=(0.5, Hw - 0.6))
        for y in (-D / 2, D / 2):
            box("timber", (0, y, z0 + Hw - 0.12), (W + 0.25, 0.24, 0.24))
            box("timber", (0, y, z0 + 0.08), (W + 0.1, 0.22, 0.16))
        for x in (-W / 2, W / 2):
            box("timber", (x, 0, z0 + Hw - 0.12), (0.24, D + 0.25, 0.24))
    wh = win_h or min(0.9, Hw * 0.32)
    for f in faces:
        half = face_half(W, D, f)
        span = W if f in ("front", "back") else D
        n = bays if f in ("front", "back") else max(1, round(D / 3))
        with frame(rot=FACE_ROT[f]):
            for i in range(n):
                u = -span / 2 + span * (i + 0.5) / n
                if f == "front" and i == door_bay:
                    door(u, z0, half, w=min(1.2, span / n - 0.5), h=min(2.1, Hw - 0.55), kind=door_kind)
                    continue
                if f in ("left", "right") and not side_windows:
                    continue
                if small:
                    window(u, z0 + Hw * 0.72, half, w=0.55, h=0.45, glow=random.random() < lit, kind="small")
                else:
                    window(u, z0 + Hw * 0.55, half, w=min(1.0, span / n - 0.6), h=wh, glow=random.random() < lit)


def plinth(W, D, h, steps_front=True, step_w=1.8):
    box("stone", (0, 0, h / 2), (W, D, h), levels=(0.1,))
    # A row of cut stones along the top edge.
    for y in (-D / 2, D / 2):
        n = max(2, int(W / 0.9))
        for k in range(n):
            box("stone", (-W / 2 + W * (k + 0.5) / n, y, h - 0.04), (W / n - 0.03, 0.32, 0.1))
    if steps_front:
        ns = max(1, round(h / 0.17))
        for k in range(ns):
            box("stone", (0, -D / 2 - 0.3 * (ns - k), (k + 0.5) * h / ns), (step_w, 0.32, h / ns))


def chimney(x, y, z0, z1):
    box("stone", (x, y, (z0 + z1) / 2), (0.5, 0.5, z1 - z0), levels=(z1 - z0 - 0.5,))
    box("tile", (x, y, z1 + 0.1), (0.7, 0.7, 0.08))
    box("stone", (x, y, z1 + 0.25), (0.3, 0.3, 0.22))
    box("tile", (x, y, z1 + 0.4), (0.55, 0.55, 0.07))
    mark("smoke", (x, y, z1 + 0.5))


def barrel(x, y, z=0.0, s=1.0):
    lathe("timber", (x, y, z), [(0.26 * s, 0), (0.31 * s, 0.32 * s), (0.26 * s, 0.64 * s)], n=12)
    for hz in (0.1, 0.54):
        lathe("metal", (x, y, z + hz * s), [(0.285 * s, 0), (0.29 * s, 0.04 * s)], n=12)
    lathe("window_dark", (x, y, z + 0.6 * s), [(0.25 * s, 0), (0.25 * s, 0.01)], n=12)


def woodpile(x, y, z, L=1.6, rows=3, rot=0.0):
    with frame(x, y, z, rot):
        for r in range(rows):
            n = rows - r + 2
            for k in range(n):
                u = (k - (n - 1) / 2) * 0.17
                pipe("timber", [(-L / 2 + random.uniform(-0.1, 0.1), u, 0.09 + r * 0.15),
                                (L / 2 + random.uniform(-0.1, 0.1), u, 0.09 + r * 0.15)],
                     random.uniform(0.06, 0.085), n=7)


def fence(points, h=1.0):
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        L = math.hypot(x1 - x0, y1 - y0)
        n = max(1, int(L / 0.9))
        for k in range(n + 1):
            t = k / n
            x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
            pipe("timber", [(x, y, 0), (x, y, h + random.uniform(-0.08, 0.05))], 0.05, n=6)
        for hz in (0.35, h - 0.15):
            pipe("timber", [(x0, y0, hz), (x1, y1, hz + random.uniform(-0.04, 0.04))], 0.035, n=5)


def yard_wall(x0, y0, x1, y1, h=1.8, t=0.4, gate=None):
    """A plastered wall with its own little tiled roof on top."""
    L = math.hypot(x1 - x0, y1 - y0)
    rot = math.atan2(y1 - y0, x1 - x0)
    with frame((x0 + x1) / 2, (y0 + y1) / 2, 0, rot):
        if gate:
            gw = gate
            for sg in (-1, 1):
                seg = (L - gw) / 2
                box("plaster", (sg * (gw / 2 + seg / 2), 0, h / 2), (seg, t, h), levels=(0.15, 0.5, h - 0.5))
                box("stone", (sg * (gw / 2 + seg / 2), 0, 0.15), (seg + 0.04, t + 0.06, 0.3))
            for sg in (-1, 1):
                box("timber", (sg * gw / 2, 0, h * 0.65), (0.22, 0.22, h * 1.3))
            box("timber", (0, 0, h * 1.25), (gw + 0.4, 0.25, 0.25))
            roof_rect("gable", gw + 0.6, t + 0.4, 0.5, h * 1.33, over=0.3, lift=0.3, tile=0.24, thick=0.08,
                      gable_walls=False)
            box("window_dark", (0, 0.05, h * 0.6), (gw - 0.1, 0.05, h * 1.2))
        else:
            box("plaster", (0, 0, h / 2), (L, t, h), levels=(0.15, 0.5, h - 0.5))
            box("stone", (0, 0, 0.15), (L + 0.04, t + 0.06, 0.3))
        roof_rect("gable", L, t, 0.22, h, over=0.16, over_x=0.08, lift=0.15, tile=0.24, thick=0.06,
                  gable_walls=False, horns=False, step=0.12)


def balcony(W, D, z, faces=("front",), depth=0.9):
    for f in faces:
        half = face_half(W, D, f)
        span = W if f in ("front", "back") else D
        with frame(rot=FACE_ROT[f]):
            box("timber", (0, -half - depth / 2, z), (span + 0.3, depth, 0.12))
            n = max(2, int(span / 0.35))
            for k in range(n + 1):
                u = -span / 2 + span * k / n
                box("timber", (u, -half - depth + 0.06, z + 0.45), (0.05, 0.05, 0.8), tone=0.9)
            box("timber", (0, -half - depth + 0.06, z + 0.86), (span + 0.1, 0.1, 0.08))
            box("timber", (0, -half - depth + 0.06, z + 0.12), (span + 0.1, 0.08, 0.08))
            for u in (-span / 2, span / 2):
                box("timber", (u, -half - depth + 0.06, z - 0.5), (0.14, 0.14, 1.0))


def firewall(W, D, Hw, roofH, sides=(-1, 1), steps=3, t=0.45):
    """Huizhou stepped 'horse-head' walls rising above the roof at the gable ends."""
    for sx in sides:
        x = sx * (W / 2 + t / 2 - 0.05)
        for sy in (-1, 1):
            for k in range(steps):
                y0 = sy * (D / 2 + 0.3) * (1 - k / steps)
                y1 = sy * (D / 2 + 0.3) * (1 - (k + 1) / steps) if k < steps - 1 else 0
                yc, L = (y0 + y1) / 2, abs(y1 - y0)
                ztop = Hw + roofH * (k + 1) / steps + 0.55
                box("plaster", (x, yc, ztop / 2), (t, L + 0.02, ztop), levels=(0.15, 0.55, ztop - 0.7, ztop - 0.3))
                with frame(x, yc, 0, math.pi / 2):
                    roof_rect("gable", L, t, 0.16, ztop, over=0.12, over_x=0.0, lift=0.1, tile=0.22,
                              thick=0.06, gable_walls=False, horns=False, step=0.1)
                # The upturned "horse head" at the outer end of each step.
                ye = y0 + sy * 0.05
                box("ridge", (x, ye, ztop + 0.16), (t + 0.2, 0.3, 0.16))
                pipe("ridge", [(x, ye, ztop + 0.22), (x, ye + sy * 0.25, ztop + 0.32), (x, ye + sy * 0.32, ztop + 0.5)],
                     [0.1, 0.07, 0.03], n=6)


# ---------------------------------------------------------------------------
# The fourteen buildings (same order as VILLAGE in main.js)
# ---------------------------------------------------------------------------
def b_merchant():
    """Two-storey merchant house: skirt roof, balcony, double-eave top roof, lanterns."""
    plinth(8.6, 6.0, 0.45)
    walls(8.0, 5.4, 3.0, 0.45, bays=3, door_bay=1, door_kind="lattice", lit=0.7)
    roof_rect("hip", 8.0, 5.4, 0.9, 3.45, over=0.9, lift=0.35, thick=0.12)
    walls(6.8, 4.4, 2.4, 3.75, bays=4, lit=0.8, side_windows=True)
    balcony(6.8, 4.4, 3.8, faces=("front",), depth=0.8)
    roof_rect("xieshan", 6.8, 4.4, 1.9, 6.15, over=0.85, lift=0.6)
    chimney(2.6, 1.6, 6.0, 7.9)
    for u in (-1.4, 1.4):
        lantern(u, -3.35, 2.55, light=(u < 0))
    barrel(3.9, -3.0, 0.45)
    barrel(3.3, -3.25, 0.45, 0.85)


def b_farmhouse():
    """Thatched farmhouse with a lean-to woodshed, woodpile and fence."""
    plinth(6.0, 4.4, 0.25, step_w=1.2)
    walls(5.4, 3.8, 2.3, 0.25, bays=3, door_bay=1, lit=0.5)
    roof_rect("thatch", 5.4, 3.8, 2.2, 2.45, over=0.75, thick=0.35, step=0.12)
    # Lean-to on the right.
    with frame(4.1, 0, 0, math.pi / 2):
        for u in (-1.6, 1.6):
            pipe("timber", [(u, -1.3, 0), (u, -1.3, 1.6)], 0.07, n=6)
        roof_rect("shed", 3.6, 2.4, 0.7, 1.55, over=0.3, lift=0.1, tile=0.26, thick=0.08)
        woodpile(0, 0.1, 0, L=2.6, rows=4, rot=0.0)
    chimney(-2.0, 1.2, 2.3, 5.0)
    fence([(-4.2, -2.6), (-4.2, -5.2), (-0.9, -5.2)], h=0.95)
    fence([(0.9, -5.2), (3.6, -5.2), (3.6, -3.4)], h=0.95)
    barrel(-3.3, -2.8, 0, 0.9)


def b_huizhou_big():
    """Huizhou house: tall white walls, stepped firewalls, small high windows."""
    W, D, Hw = 7.0, 6.2, 6.0
    plinth(W + 0.6, D + 0.6, 0.35, step_w=1.6)
    box("plaster", (0, 0, 0.35 + Hw / 2), (W, D, Hw), levels=(0.15, 0.55, 1.4, Hw - 1.1, Hw - 0.4))
    box("stone", (0, 0, 0.35 + 0.4), (W + 0.04, D + 0.04, 0.8), tone=0.85)
    roof_rect("gable", W, D, D * 0.32, 0.35 + Hw, over=0.45, over_x=0.0, lift=0.2, gable_walls=True)
    firewall(W, D, 0.35 + Hw, D * 0.32 + 0.1)
    with frame(rot=0):
        door(0, 0.35, D / 2, w=1.3, h=2.4, hood=True)
        for u in (-2.2, 2.2):
            window(u, 0.35 + Hw * 0.72, D / 2, w=0.6, h=0.5, glow=(u > 0), kind="small")
        window(0, 0.35 + Hw * 0.82, D / 2, w=0.5, h=0.4, glow=True, kind="small")
    with frame(rot=math.pi / 2):
        window(1.2, 0.35 + Hw * 0.7, W / 2 + 0.45, w=0.5, h=0.45, glow=False, kind="small")
    lantern(-0.95, -D / 2 - 0.45, 2.55, light=True)
    lantern(0.95, -D / 2 - 0.45, 2.55)


def b_longhouse():
    """L-shaped longhouse with gable roofs and a walled front yard."""
    plinth(9.6, 5.0, 0.35, step_w=1.4)
    walls(9.0, 4.4, 2.8, 0.35, bays=4, door_bay=1, lit=0.55)
    roof_rect("gable", 9.0, 4.4, 1.7, 3.15, over=0.65, lift=0.3)
    with frame(5.6, -2.8, 0, math.pi / 2):
        plinth(5.4, 4.0, 0.3, steps_front=False)
        walls(4.8, 3.4, 2.5, 0.3, bays=2, lit=0.4, faces=("front", "back", "right"))
        roof_rect("gable", 4.8, 3.4, 1.35, 2.8, over=0.55, lift=0.25)
    chimney(-3.2, 1.2, 3.0, 5.3)
    yard_wall(-4.8, -5.8, -0.5, -5.8, h=1.6, t=0.35)
    yard_wall(-4.8, -2.4, -4.8, -5.8, h=1.6, t=0.35)
    yard_wall(-0.5, -5.8, 3.6, -5.8, h=1.6, t=0.35, gate=None)
    barrel(-3.8, -3.0, 0.0)
    woodpile(2.2, 2.9, 0.0, L=2.0, rows=3)


def b_pagoda8():
    """Seven-tier octagonal pagoda."""
    n = 8
    lathe("stone", (0, 0, 0), [(3.4, 0), (3.4, 0.5), (3.1, 0.55), (3.1, 0.9)], n=n, smooth=False, a0=math.pi / 8)
    z, Ra = 0.9, 2.2
    for t in range(7):
        h = 2.3 if t == 0 else 1.35 - 0.04 * t
        R = Ra / math.cos(math.pi / n)
        prism("plaster", n, R, z, z + h, levels=(0.12, h - 0.5), a0=math.pi / 8)
        for s in range(n):
            a = math.pi / 8 + 2 * math.pi * s / n
            pipe("timber", [(R * math.cos(a), R * math.sin(a), z), (R * math.cos(a), R * math.sin(a), z + h)],
                 0.1, n=6, smooth=False)
        for s in range(n):
            a = 2 * math.pi * s / n + math.pi / 4
            with frame(0, 0, 0, a - math.pi / 2):
                if s % 2 == 0:
                    if t == 0 and s == 6:
                        door(0, z, Ra, w=1.0, h=1.8, kind="plank")
                    else:
                        window(0, z + h * 0.55, Ra, w=0.45, h=min(0.7, h * 0.45), glow=random.random() < 0.35)
        z += h
        last = t == 6
        roof_poly(n, Ra, 0.55 + (1.4 if last else 0), z, over=0.9 - 0.03 * t, lift=0.55, a0=math.pi / 8,
                  finial=last)
        if not last:
            # Little balcony floor above each roof.
            z += 0.4
            Ra *= 0.88
            lathe("timber", (0, 0, z - 0.1), [(Ra / math.cos(math.pi / n) + 0.25, 0), (Ra / math.cos(math.pi / n) + 0.25, 0.1)],
                  n=n, smooth=False, a0=math.pi / 8)
    for s in (0, 2, 4, 6):
        a = math.pi / 8 + 2 * math.pi * s / n
        lantern(3.05 * math.cos(a), 3.05 * math.sin(a), 2.65, light=(s == 6))


def b_drum_tower():
    """Drum tower: massive stone base with an arched passage, timber hall on top."""
    box("stone", (0, 0, 1.9), (6.4, 6.0, 3.8), levels=(0.12, 0.9, 3.5))
    box("stone", (0, 0, 3.85), (6.6, 6.2, 0.18))
    # Arched passage (dark opening with a round top) on the front and back.
    for sg in (-1, 1):
        box("window_dark", (0, sg * 3.01, 1.15), (1.8, 0.05, 2.3))
        verts = []
        lathe("window_dark", (0, sg * 3.01, 2.3), [(0.9, 0), (0.9, 0.02)], n=16)
        for k in range(9):
            a = math.pi * k / 8
            box("stone", (0.98 * math.cos(a), sg * 3.03, 2.3 + 0.98 * math.sin(a)), (0.32, 0.12, 0.32),
                rot=0, tone=random.uniform(0.85, 1.1))
    walls(4.6, 4.2, 2.6, 3.94, bays=3, door_bay=1, door_kind="lattice", lit=0.5, posts=True)
    balcony(4.6, 4.2, 4.0, faces=("front", "back", "left", "right"), depth=0.7)
    roof_rect("hip", 4.6, 4.2, 0.6, 6.54, over=1.15, lift=0.4)
    with frame(0, 0, 0):
        walls(3.6, 3.2, 0.9, 7.0, bays=3, lit=0.0, posts=True, side_windows=False, faces=())
    roof_rect("xieshan", 3.6, 3.2, 1.6, 7.9, over=0.95, lift=0.65)
    lantern(-1.2, -3.0, 5.2, light=True)
    lantern(1.2, -3.0, 5.2)


def b_pavilion():
    """Open hexagonal pavilion with a sweeping roof and benches."""
    n = 6
    lathe("stone", (0, 0, 0), [(2.7, 0), (2.7, 0.45), (2.55, 0.5)], n=n, smooth=False)
    for k in range(3):
        box("stone", (0, -2.55 - 0.3 * (3 - k), (k + 0.5) * 0.5 / 3), (1.4, 0.32, 0.5 / 3), rot=0)
    R = 2.1
    for s in range(n):
        a = 2 * math.pi * s / n
        x, y = R * math.cos(a), R * math.sin(a)
        lathe("stone", (x, y, 0.5), [(0.2, 0), (0.2, 0.18)], n=8, smooth=False)
        pipe("timber", [(x, y, 0.68), (x, y, 3.1)], 0.11, n=8)
        a2 = 2 * math.pi * (s + 1) / n
        x2, y2 = R * math.cos(a2), R * math.sin(a2)
        pipe("timber", [(x, y, 3.0), (x2, y2, 3.0)], 0.08, n=6)
        if s != 4:   # the gap faces the steps
            pipe("timber", [(x, y, 0.95), (x2, y2, 0.95)], 0.06, n=6)
            pipe("timber", [(x * 0.94, y * 0.94, 0.95), (x2 * 0.94, y2 * 0.94, 0.95)], 0.05, n=6)
            for k in range(1, 6):
                t = k / 6
                px, py = x + (x2 - x) * t, y + (y2 - y) * t
                pipe("timber", [(px, py, 0.5), (px, py, 0.95)], 0.025, n=4)
        # Hanging fretwork under the beams.
        for k in range(1, 7):
            t = k / 7
            px, py = x + (x2 - x) * t, y + (y2 - y) * t
            pipe("timber", [(px, py, 2.75), (px, py, 3.0)], 0.02, n=4)
    roof_poly(6, R * math.cos(math.pi / 6), 2.1, 3.1, over=0.85, lift=0.85, a0=0.0)
    lantern(0, 0, 2.3, light=True, s=1.3)
    lathe("stone", (0, 0, 0.5), [(0.45, 0), (0.45, 0.5), (0.5, 0.55)], n=12)   # stone table


def b_courtyard():
    """Courtyard compound: main hall, two side wings, front wall with a gate, a well."""
    box("stone", (0, 0, 0.08), (11.0, 11.0, 0.16))
    with frame(0, 3.0, 0):
        plinth(8.4, 4.8, 0.6, step_w=2.2)
        walls(7.8, 4.2, 3.0, 0.6, bays=5, door_bay=2, door_kind="lattice", lit=0.75)
        roof_rect("xieshan", 7.8, 4.2, 1.9, 3.6, over=0.85, lift=0.6)
        lantern(-1.4, -2.4, 2.6, light=True)
        lantern(1.4, -2.4, 2.6)
    for sg in (-1, 1):
        with frame(sg * 3.9, -1.2, 0, -sg * math.pi / 2):
            plinth(5.6, 3.4, 0.35, step_w=1.2)
            walls(5.0, 2.8, 2.5, 0.35, bays=3, door_bay=1, lit=0.5 if sg > 0 else 0.2, faces=("front", "back"))
            roof_rect("gable", 5.0, 2.8, 1.3, 2.85, over=0.55, lift=0.3)
    yard_wall(-5.4, -5.3, 5.4, -5.3, h=2.0, t=0.4, gate=1.8)
    yard_wall(-5.4, -5.3, -5.4, -3.8, h=2.0, t=0.4)
    yard_wall(5.4, -5.3, 5.4, -3.8, h=2.0, t=0.4)
    # The well.
    lathe("stone", (0, -1.6, 0.16), [(0.6, 0), (0.62, 0.55), (0.5, 0.6), (0.48, 0.05)], n=14)
    for sg in (-1, 1):
        pipe("timber", [(sg * 0.7, -1.6, 0.16), (sg * 0.7, -1.6, 1.6)], 0.05, n=6)
    pipe("timber", [(-0.8, -1.6, 1.5), (0.8, -1.6, 1.5)], 0.045, n=6)
    lathe("timber", (0.2, -1.6, 0.85), [(0.12, 0), (0.14, 0.22), (0.12, 0.24)], n=8)
    barrel(-3.0, 1.0, 0.16)
    barrel(3.1, 0.9, 0.16, 0.8)


def b_stilt_house():
    """Stilt house on posts with a veranda and stairs."""
    W, D, deck = 5.6, 4.0, 1.7
    for i in range(4):
        for j in range(3):
            x, y = -W / 2 + W * i / 3, -D / 2 - 1.0 + (D + 1.0) * j / 2
            lathe("stone", (x, y, 0), [(0.22, 0), (0.18, 0.3)], n=7, smooth=False)
            pipe("timber", [(x, y, 0.3), (x, y, deck)], 0.1, n=7)
    box("timber", (0, -0.5, deck + 0.08), (W + 0.4, D + 1.4, 0.16))
    walls(W, D, 2.4, deck + 0.16, bays=3, door_bay=1, lit=0.6)
    with frame(0, 0, 0):
        n = 14
        for k in range(n + 1):
            u = -W / 2 - 0.15 + (W + 0.3) * k / n
            if abs(u) < 0.6:
                continue
            box("timber", (u, -D / 2 - 1.1, deck + 0.6), (0.05, 0.05, 0.85), tone=0.9)
        box("timber", (-W / 4 - 0.3, -D / 2 - 1.1, deck + 1.02), (W / 2 - 0.4, 0.09, 0.07))
        box("timber", (W / 4 + 0.3, -D / 2 - 1.1, deck + 1.02), (W / 2 - 0.4, 0.09, 0.07))
    for k in range(9):
        z = deck * (k + 0.5) / 9
        box("timber", (0, -D / 2 - 1.3 - (9 - k) * 0.28, z), (1.0, 0.3, 0.06))
    for sg in (-1, 1):
        pipe("timber", [(sg * 0.5, -D / 2 - 1.3 - 9 * 0.28, 0), (sg * 0.5, -D / 2 - 1.2, deck)], 0.05, n=5)
    roof_rect("gable", W, D + 1.2, 1.9, deck + 2.56, over=0.75, lift=0.35)
    woodpile(0.6, 0.6, 0, L=2.0, rows=3)
    lantern(1.6, -D / 2 - 1.0, deck + 1.75, light=True)


def b_temple():
    """Temple hall: high platform, broad steps, front colonnade, double-eave hip roof."""
    plinth(11.0, 8.4, 1.05, step_w=3.4)
    W, D = 9.0, 6.2
    walls(W, D - 1.4, 3.6, 1.05, bays=5, door_bay=2, door_kind="lattice", lit=0.8)
    for i in range(6):
        x = -W / 2 + W * i / 5
        lathe("stone", (x, -D / 2 - 0.1, 1.05), [(0.26, 0), (0.22, 0.2)], n=8, smooth=False)
        pipe("timber", [(x, -D / 2 - 0.1, 1.25), (x, -D / 2 - 0.1, 4.6)], 0.15, n=10)
    box("timber", (0, -D / 2 - 0.1, 4.55), (W + 0.4, 0.28, 0.3))
    for i in range(6):   # bracket sets on top of each column, under the eave
        x = -W / 2 + W * i / 5
        box("timber", (x, -D / 2 - 0.1, 4.3), (0.7, 0.34, 0.16))
    roof_rect("hip", W, D, 1.1, 4.65, over=1.25, lift=0.5)
    walls(W - 2.2, D - 2.4, 1.3, 5.4, bays=5, lit=0.4, posts=True)
    roof_rect("hip", W - 2.2, D - 2.4, 2.4, 6.7, over=1.15, lift=0.8)
    lathe("metal", (0, -D / 2 - 2.6, 1.05), [(0.0, 0), (0.42, 0.05), (0.5, 0.4), (0.42, 0.62), (0.46, 0.68),
                                               (0.0, 0.7)], n=12)   # incense burner
    for sg in (-1, 1):
        lantern(sg * 2.2, -D / 2 - 0.4, 3.4, light=(sg > 0), s=1.3)


def b_row_houses():
    """Three terraced houses of different heights, sharing walls."""
    specs = [(-3.6, 3.4, 4.0, 2.5, 1.4, 0.7), (0.0, 3.8, 4.6, 3.1, 1.6, 0.4), (3.7, 3.6, 4.2, 2.7, 1.45, 0.9)]
    for k, (x, W, D, Hw, Hr, lit) in enumerate(specs):
        with frame(x, (D - 4.2) / 2, 0):
            plinth(W + 0.2, D + 0.4, 0.25, steps_front=(k != 1), step_w=1.0)
            walls(W, D, Hw, 0.25, bays=2, door_bay=k % 2, lit=lit, side_windows=False)
            roof_rect("gable", W, D, Hr, 0.25 + Hw, over=0.55, over_x=0.12, lift=0.25)
            if k != 2:
                chimney(W / 2 - 0.5, D / 2 - 0.6, Hw, Hw + Hr + 1.0)
    barrel(-5.6, -2.6, 0)
    lantern(0.0, -2.75, 2.6, light=True)
    woodpile(5.8, 1.0, 0, L=1.6, rows=3, rot=math.pi / 2)


def b_square_tower():
    """Four-tier square tower with balconies on each level."""
    plinth(5.6, 5.6, 0.7, step_w=1.4)
    z, w = 0.7, 4.0
    for t in range(4):
        h = 2.6 if t == 0 else 1.7
        walls(w, w, h, z, bays=2 if t else 3, door_bay=1 if t == 0 else None, lit=0.45, posts=True)
        z += h
        last = t == 3
        if last:
            roof_rect("hip", w, w, 2.0, z, over=1.0, lift=0.75)
            lathe("metal", (0, 0, z + 1.9), [(0.14, 0), (0.2, 0.15), (0.08, 0.4), (0.03, 1.5), (0, 1.6)], n=10)
        else:
            roof_rect("hip", w, w, 0.55, z, over=0.9, lift=0.45)
            z += 0.35
            balcony(w * 0.86, w * 0.86, z + 0.05, faces=("front", "back", "left", "right"), depth=0.55)
            w *= 0.86
    lantern(-1.0, -2.75, 2.7, light=True)


def b_huizhou_small():
    """Small Huizhou house with a lower annex."""
    W, D, Hw = 5.0, 5.0, 4.6
    plinth(W + 0.5, D + 0.5, 0.3, step_w=1.2)
    box("plaster", (0, 0, 0.3 + Hw / 2), (W, D, Hw), levels=(0.15, 0.55, Hw - 1.0, Hw - 0.4))
    box("stone", (0, 0, 0.3 + 0.35), (W + 0.04, D + 0.04, 0.7), tone=0.85)
    roof_rect("gable", W, D, D * 0.3, 0.3 + Hw, over=0.4, over_x=0.0, lift=0.2)
    firewall(W, D, 0.3 + Hw, D * 0.3 + 0.1, steps=2)
    door(0.6, 0.3, D / 2, w=1.1, h=2.2, hood=True)
    window(-1.4, 0.3 + Hw * 0.7, D / 2, w=0.5, h=0.45, glow=True, kind="small")
    with frame(-W / 2 - 1.6, 0.5, 0):
        box("plaster", (0, 0, 1.3), (3.0, 3.6, 2.6), levels=(0.15, 0.55, 1.6, 2.2))
        roof_rect("shed", 3.0, 3.6, 0.8, 2.6, over=0.35, lift=0.1, tile=0.24)
        door(0, 0.0, 1.8, w=0.9, h=1.9)


def b_granary():
    """Long granary hall on a raised base, with a walled side yard."""
    plinth(10.6, 5.6, 0.8, step_w=1.4)
    walls(10.0, 5.0, 3.0, 0.8, bays=5, door_bay=2, lit=0.3)
    # Vents under the eaves.
    for i in range(5):
        x = -4.0 + 2.0 * i
        box("window_dark", (x, -2.53, 3.35), (0.7, 0.05, 0.22))
    roof_rect("xieshan", 10.0, 5.0, 2.0, 3.8, over=0.85, lift=0.55)
    yard_wall(5.6, -2.6, 9.6, -2.6, h=1.8, t=0.35, gate=1.4)
    yard_wall(9.6, -2.6, 9.6, 2.6, h=1.8, t=0.35)
    yard_wall(5.6, 2.6, 9.6, 2.6, h=1.8, t=0.35)
    for k in range(3):
        barrel(6.6 + k * 0.7, 1.8, 0, 0.9)
    lantern(0, -3.25, 3.0, light=True)


BUILDINGS = [b_merchant, b_farmhouse, b_huizhou_big, b_longhouse, b_pagoda8, b_drum_tower, b_pavilion,
             b_courtyard, b_stilt_house, b_temple, b_row_houses, b_square_tower, b_huizhou_small, b_granary]


# ---------------------------------------------------------------------------
# Baking grime and eave shadow into vertex colours, then building the meshes
# ---------------------------------------------------------------------------
GRIMY = {"plaster", "timber", "stone", "door", "window_dark", "thatch"}
SHADED = {"plaster", "timber", "door", "window_glow", "window_dark", "stone"}


def shade(mat, p, tone):
    x, y, z = p
    g = tone
    if mat in GRIMY:
        g *= 0.58 + 0.42 * smoothstep(-0.05, 1.1, z)            # dirt splashed up from the ground
    if mat in SHADED:
        for (ze, x0, x1, y0, y1) in EAVES:
            if x0 - 0.1 <= x <= x1 + 0.1 and y0 - 0.1 <= y <= y1 + 0.1 and z <= ze + 0.06:
                g *= 0.42 + 0.58 * smoothstep(0.0, 1.7, ze - z)   # shadow under the eaves
    return max(0.05, min(g, 1.0))


def finish(name):
    root = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(root)
    for mat, a in G.items():
        me = bpy.data.meshes.new(f"{name}_{mat}")
        me.from_pydata(a.v, [], a.f)
        me.update()
        for poly, sm in zip(me.polygons, a.smooth):
            poly.use_smooth = sm
        col = me.color_attributes.new("Col", "FLOAT_COLOR", "POINT")
        for i, (p, t) in enumerate(zip(a.v, a.tone)):
            g = shade(mat, p, t)
            col.data[i].color = (g, g, g, 1.0)
        me.color_attributes.active_color = col
        me.materials.append(MATS[mat])
        ob = bpy.data.objects.new(f"{name}_{mat}", me)
        bpy.context.collection.objects.link(ob)
        ob.parent = root
    for kind, p in MARKS:
        e = bpy.data.objects.new(kind, None)
        e.location = p
        bpy.context.collection.objects.link(e)
        e.parent = root
    verts = sum(len(a.v) for a in G.values())
    ext = max(max(abs(v[0]), abs(v[1])) for a in G.values() for v in a.v)
    print(f"{name}: {verts} vertices, reaches {ext:.1f} m from its centre")


def centred(fn, dx, dy):
    def wrapped():
        with frame(dx, dy, 0):
            fn()
    wrapped.__name__ = fn.__name__
    return wrapped


BUILDINGS[3] = centred(b_longhouse, -1.0, 1.2)
BUILDINGS[13] = centred(b_granary, -2.4, 0.0)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    make_materials()
    for i, fn in enumerate(BUILDINGS):
        G.clear(), EAVES.clear(), MARKS.clear()
        random.seed(1000 + i)
        fn()
        finish(f"b{i:02d}")
    bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True,
                              export_vertex_color="ACTIVE", export_all_vertex_colors=False)
    print("wrote", OUT, f"{OUT.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
