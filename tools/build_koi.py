"""Build the sculpted koi in Blender and export it as assets/koi_sculpt.glb.

Run with Blender's Python (Blender 4.x or 5.x):
    blender --background --python tools/build_koi.py
or, with the `bpy` pip package:
    python tools/build_koi.py

The look follows porcelain koi sculptures: a smooth, full body, long flowing
"butterfly" fins made of fine pleats with ragged trailing edges, a long
two-lobed tail and curling whiskers. The scales are drawn on top in the
wallpaper (a bump texture), and the swimming is done there too, so the model
itself is still.

Axes: the head points along Blender -Y (glTF +Z), the back is up.
Body length is 2 units, from the snout to the root of the tail.
"""
import math
import random
from pathlib import Path

import bpy

OUT = Path(__file__).resolve().parent.parent / "assets"
rnd = random.Random(11)


def material(name, color, rough):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes.get("Principled BSDF")
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = rough
    return m


def smoothstep(a, b, x):
    t = min(1.0, max(0.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def mesh_from(name, verts, faces, mat, uvs=None, modifiers=()):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    if uvs:
        layer = me.uv_layers.new(name="UVMap")
        for poly in me.polygons:
            for li in poly.loop_indices:
                layer.data[li].uv = uvs[me.loops[li].vertex_index]
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    o.data.materials.append(mat)
    for poly in me.polygons:
        poly.use_smooth = True
    for kind, settings in modifiers:
        mod = o.modifiers.new(kind, kind)
        for k, v in settings.items():
            setattr(mod, k, v)
    return o


# --------------------------------------------------------------------------
# Body
# --------------------------------------------------------------------------
def height(s):
    """Half-height of the body at s (0 = snout, 1 = root of the tail)."""
    if s < 0.32:
        shape = math.sin(math.pi / 2 * s / 0.32) ** 0.45      # a blunt, rounded head
    else:
        shape = 1 - 0.82 * smoothstep(0.32, 1.0, s) ** 1.1
    return 0.42 * shape


def width(s):
    return height(s) * 0.78 * (1 + 0.15 * (1 - s))


def centre(s):
    return 0.05 * math.sin(math.pi * s) - 0.03 * (1 - smoothstep(0, 0.25, s))


def body_point(s, a):
    """A point on the skin: s along the body, a around it (0 = right side, pi/2 = back)."""
    c, sn = math.cos(a), math.sin(a)
    h = height(s) * (1.0 if sn > 0 else 0.82)       # a flatter belly
    # A rounder, slightly boxy cross-section (superellipse).
    x = width(s) * math.copysign(abs(c) ** 0.8, c)
    z = h * math.copysign(abs(sn) ** 0.9, sn) + centre(s)
    return (x, -1 + 2 * s, z)


def body(mat):
    ns, na = 90, 48
    verts, uvs, faces = [], [], []
    verts.append((0.0, -1.0, centre(0)))            # tip of the snout
    uvs.append((0.5, 0.0))
    for i in range(1, ns + 1):
        s = i / ns
        for j in range(na):
            a = j / na * 2 * math.pi
            verts.append(body_point(s, a))
            uvs.append((j / na, s))
    verts.append((0.0, 1.0, centre(1)))             # closes the tail end
    uvs.append((0.5, 1.0))
    last = len(verts) - 1
    ring = lambda i, j: 1 + (i - 1) * na + (j % na)
    for j in range(na):
        faces.append((0, ring(1, j + 1), ring(1, j)))
        faces.append((last, ring(ns, j), ring(ns, j + 1)))
    for i in range(1, ns):
        for j in range(na):
            faces.append((ring(i, j), ring(i, j + 1), ring(i + 1, j + 1), ring(i + 1, j)))
    return mesh_from("koi_body", verts, faces, mat, uvs, [("SUBSURF", {"levels": 1, "render_levels": 1})])


# --------------------------------------------------------------------------
# Fins: fans of fine pleated strands that flow back and droop
# --------------------------------------------------------------------------
def add(a, b, k=1.0):
    return (a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k)


def norm(v):
    l = math.sqrt(sum(c * c for c in v)) or 1
    return (v[0] / l, v[1] / l, v[2] / l)


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def fin(name, mat, roots, direction, length, flow, strands=36, segs=18, pleat=0.012, wave=0.035):
    """roots(t) -> root point, direction(t) -> unit vector, length(t) -> float, for t in 0..1.
    flow is a vector added along each strand (growing with the square of the distance),
    so the fin sweeps back and droops like silk in water."""
    verts, faces = [], []
    for i in range(strands):
        t = i / (strands - 1)
        root = roots(t)
        d = direction(t)
        nxt, prv = roots(min(1, t + 0.01)), roots(max(0, t - 0.01))
        along = norm((nxt[0] - prv[0], nxt[1] - prv[1], nxt[2] - prv[2]))
        side = norm(cross(d, along))      # the fin's surface normal
        # A soft, gently scalloped trailing edge rather than comb teeth.
        L = length(t) * (1 + 0.07 * math.sin(t * 17 + 1.3) + 0.04 * math.sin(t * 43))
        for j in range(segs + 1):
            u = j / segs
            p = add(root, d, L * u)
            p = add(p, flow(t) if callable(flow) else flow, (u * u) * L)
            # Soft folds in the membrane, plus faint fin rays.
            fold = math.sin(t * math.pi * 7) * pleat * 2.2 + (0.0025 if i % 2 else -0.0025)
            p = add(p, side, fold * min(1, u * 3))
            # Slow waves through the fin.
            p = add(p, side, math.sin(u * math.pi * 2.2 + t * 5.0) * wave * u)
            verts.append(p)
    w = segs + 1
    for i in range(strands - 1):
        for j in range(segs):
            a = i * w + j
            faces.append((a, a + 1, a + w + 1, a + w))
    return mesh_from(name, verts, faces, mat, None, [
        ("SOLIDIFY", {"thickness": 0.006, "offset": 0}),
        ("SUBSURF", {"levels": 1, "render_levels": 1}),
    ])


def lerp3(a, b, t):
    return tuple(a[k] + (b[k] - a[k]) * t for k in range(3))


def fins(mat):
    top = lambda s: (0.0, -1 + 2 * s, height(s) + centre(s) - 0.02)
    bottom = lambda s: (0.0, -1 + 2 * s, -height(s) * 0.82 + centre(s) + 0.02)

    # Tail: a long butterfly tail, two lobes with a shallow notch between them.
    # The two lobes curl to opposite sides, so the tail streams like silk.
    def tail_dir(t):
        phi = math.radians(38 - 76 * t)
        return norm((0.0, math.cos(phi), math.sin(phi)))
    fin("fin_tail", mat,
        lambda t: (0.0, 0.96, centre(1) + 0.06 - 0.12 * t),
        tail_dir,
        lambda t: 1.0 + 0.9 * abs(t - 0.5) * 2 - 0.25 * math.exp(-((t - 0.5) / 0.12) ** 2),
        lambda t: (0.32 * (t - 0.5) * 2, 0.1, -0.1), strands=56, segs=26, wave=0.07)

    # Dorsal: a long crest along the back that streams backwards.
    fin("fin_dorsal", mat,
        lambda t: top(0.3 + 0.55 * t),
        lambda t: norm((0.0, 0.55 + 0.4 * t, 0.85 - 0.4 * t)),
        lambda t: 0.55 - 0.1 * t,
        (0.04, 0.9, -0.2), strands=44, segs=16, wave=0.04)

    # Anal fin under the tail.
    fin("fin_anal", mat,
        lambda t: bottom(0.74 + 0.14 * t),
        lambda t: norm((0.0, 0.55, -0.8)),
        lambda t: 0.42 - 0.12 * t,
        (0.0, 0.35, 0.02), strands=16, segs=12, wave=0.025)

    for side in (1, -1):
        # Big pectoral "wings" behind the head.
        a = body_point(0.24, -0.55 if side > 0 else math.pi + 0.55)
        b = body_point(0.31, -0.65 if side > 0 else math.pi + 0.65)
        fin(f"fin_pectoral_{'r' if side > 0 else 'l'}", mat,
            lambda t, a=a, b=b: lerp3(a, b, t),
            lambda t, side=side: norm((side * (0.78 - 0.2 * t), 0.35 + 0.45 * t, -0.3)),
            lambda t: 1.15 - 0.4 * t,
            (side * 0.05, 0.7, -0.25), strands=34, segs=18, wave=0.06)
        # Pelvic fins on the belly.
        a = body_point(0.5, -1.2 if side > 0 else math.pi + 1.2)
        b = body_point(0.56, -1.25 if side > 0 else math.pi + 1.25)
        fin(f"fin_pelvic_{'r' if side > 0 else 'l'}", mat,
            lambda t, a=a, b=b: lerp3(a, b, t),
            lambda t, side=side: norm((side * 0.45, 0.6, -0.65)),
            lambda t: 0.65 - 0.15 * t,
            (side * 0.03, 0.6, -0.05), strands=20, segs=14, wave=0.04)


# --------------------------------------------------------------------------
# Whiskers and eyes
# --------------------------------------------------------------------------
def tube(name, pts, r0, r1, mat, sides=8):
    verts, faces = [], []
    n = len(pts)
    for i, p in enumerate(pts):
        d = norm(tuple(pts[min(n - 1, i + 1)][k] - pts[max(0, i - 1)][k] for k in range(3)))
        a = norm(cross(d, (0, 0, 1) if abs(d[2]) < 0.9 else (1, 0, 0)))
        b = cross(d, a)
        r = r0 + (r1 - r0) * i / (n - 1)
        for j in range(sides):
            q = j / sides * 2 * math.pi
            verts.append(add(add(p, a, math.cos(q) * r), b, math.sin(q) * r))
    for i in range(n - 1):
        for j in range(sides):
            faces.append((i * sides + j, i * sides + (j + 1) % sides, (i + 1) * sides + (j + 1) % sides, (i + 1) * sides + j))
    return mesh_from(name, verts, faces, mat)


def whiskers(mat):
    for side in (1, -1):
        pts = []
        for i in range(24):
            u = i / 23
            # Out from the corner of the mouth, forward and down, then a curl.
            x = side * (0.07 + 0.22 * u + 0.05 * math.sin(u * math.pi * 1.6))
            y = -0.98 - 0.28 * math.sin(u * math.pi * 0.6) + 0.12 * u * u
            z = -0.07 - 0.2 * u + 0.16 * u ** 3
            pts.append((x, y, z))
        tube(f"whisker_{side}", pts, 0.014, 0.004, mat)
        # A short second pair.
        pts = [(side * (0.06 + 0.1 * u), -0.97 - 0.08 * u, -0.04 - 0.05 * u) for u in (i / 9 for i in range(10))]
        tube(f"whisker_short_{side}", pts, 0.01, 0.004, mat)


def eyes(mat):
    s = 0.1
    for side in (1, -1):
        p = body_point(s, 0.35 if side > 0 else math.pi - 0.35)
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.045, segments=20, ring_count=12, location=(p[0] * 0.93, p[1], p[2]))
        o = bpy.context.object
        o.data.materials.append(mat)
        bpy.ops.object.shade_smooth()


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    skin = material("koi_body", (0.9, 0.9, 0.9), 0.5)
    finm = material("koi_fin", (0.9, 0.9, 0.9), 0.55)
    eye = material("koi_eye", (0.02, 0.02, 0.02), 0.15)
    body(skin)
    fins(finm)
    whiskers(skin)
    eyes(eye)
    for o in bpy.context.scene.objects:
        o.select_set(True)
    path = OUT / "koi_sculpt.glb"
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True,
                              export_apply=True, export_yup=True)
    print("wrote", path, f"{path.stat().st_size / 1e6:.2f} MB")


main()
