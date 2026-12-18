"""Build the photo-real Blender (Cycles) version of the Moon Garden wallpaper.

    blender --background --factory-startup --python render/build_scene.py -- [options]

Options (after the --):
    --assets DIR     folder with the wallpaper's assets (default: ../assets next to
                     this file; if missing, they are downloaded from the live site)
    --out FILE       where to save the .blend (default: render/moon_garden.blend)
    --preview        small, quick settings (for checking the look)
    --still FILE     also render one frame to this image
    --frame N        which frame to render for --still (default 1)

It builds the same scene as the live wallpaper (the yin-yang pond with its two
koi, the cherry tree, the black moon and the misty village), then sets it up as
a seamless loop. Every moving thing is driven by the frame number with periods
that divide the loop, so the last frame flows straight back into the first.

Black and white like the wallpaper: every material is grey, except the cherry
blossom.
"""
import math
import os
import random
import sys
import urllib.request
from pathlib import Path

import bpy
import bmesh
from mathutils import Vector, Euler, Matrix, noise

HERE = Path(__file__).resolve().parent
LIVE = "https://sullivanjjost.github.io/ying-yang/"

FPS = 24
LOOP_SECONDS = 24
LOOP = FPS * LOOP_SECONDS           # frames in one loop
R = 5.0                             # pond radius
POND_DEPTH = 0.95


def args():
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    opt = {"assets": None, "out": str(HERE / "moon_garden.blend"), "preview": False, "still": None, "frame": 1}
    i = 0
    while i < len(a):
        k = a[i]
        if k == "--preview":
            opt["preview"] = True
        elif k in ("--assets", "--out", "--still", "--frame"):
            opt[k[2:]] = a[i + 1]
            i += 1
        i += 1
    opt["frame"] = int(opt["frame"])
    return opt


OPT = args()
ASSETS = Path(OPT["assets"]) if OPT["assets"] else HERE.parent / "assets"
NEEDED = ["koi_sculpt.glb", "village.glb", "rocks.glb", "lily.glb", "fern.glb", "moon.jpg",
          "tex/plaster.jpg", "tex/wood.jpg", "tex/cliff.jpg", "tex/rock.jpg", "tex/ground.jpg",
          "tex/gravel.jpg", "tex/bark.jpg"]


def fetch_assets():
    for name in NEEDED:
        p = ASSETS / name
        if p.exists():
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        print("downloading", name)
        urllib.request.urlretrieve(LIVE + "assets/" + name, p)


# Three.js is y-up with the camera looking down -z; Blender is z-up.
def B(x, y, z):
    return Vector((x, -z, y))


def smoothstep(a, b, x):
    t = min(max((x - a) / (b - a), 0.0), 1.0)
    return t * t * (3 - 2 * t)


def n01(x, y):
    return 0.5 + 0.5 * noise.noise(Vector((x, y, 0.37)))


def fbm(x, y, octaves=5):
    s, amp, f = 0.0, 0.5, 1.0
    for _ in range(octaves):
        s += amp * n01(x * f, y * f)
        f *= 2.03
        amp *= 0.5
    return s


def ridged(x, y):
    s, amp, f = 0.0, 0.55, 1.0
    for _ in range(5):
        s += amp * (1 - abs(n01(x * f, y * f) * 2 - 1)) ** 2
        f *= 2.1
        amp *= 0.5
    return s


# ---------------------------------------------------------------------------
# The valley (same layout as main.js, in three.js x/z ground coordinates)
# ---------------------------------------------------------------------------
FLOOR = -4
HILLS = [(-27, -50, 21, 9), (29, -55, 21, 10), (-58, -86, 26, 15), (60, -96, 26, 14)]
VILLAGE = [(-20, -37, 0.35, 1, 5.4), (-31, -42, -0.5, 1, 5.6), (-13, -48, 0.6, 1, 4.8), (-25, -56, -0.25, 0.95, 6.6),
           (-29, -67, 0.2, 1, 4.2), (-40, -59, 0.9, 0.9, 4.4), (-4, -42, -0.3, 1, 3.8), (4, -57, 0.15, 1, 6.4),
           (15, -38, 0.55, 1, 5.6), (25, -47, -0.45, 1, 6.2), (35, -55, 0.35, 0.9, 5.6), (29, -69, -0.2, 0.95, 4.6),
           (50, -86, 0.8, 0.8, 5.0), (-52, -80, -0.6, 0.8, 6.2)]
BUILDING_SCALE = 0.88


def base_height(x, z):
    plateau = 1 - smoothstep(14, 26, math.hypot(x * 0.8, z))
    h = FLOOR + fbm(x * 0.05, z * 0.05) * 1.6
    for hx, hz, hr, hh in HILLS:
        d = math.hypot(x - hx, z - hz) / hr
        if d >= 1:
            continue
        bump = hh * (0.5 + 0.5 * math.cos(math.pi * d)) * (0.85 + 0.3 * fbm(x * 0.1, z * 0.1))
        k = bump / 1.3
        frac = k - math.floor(k)
        h += (math.floor(k) + smoothstep(0.82, 1, frac)) * 1.3
    far = smoothstep(120, 230, -z) + smoothstep(90, 170, abs(x)) * smoothstep(0, 80, -z)
    h += far * (ridged(x * 0.011, z * 0.011) * 34 + fbm(x * 0.03, z * 0.03) * 8)
    return h * (1 - plateau)


PADS = [(x, z, r, base_height(x, z)) for x, z, _, _, r in VILLAGE]


def terrain_height(x, z):
    h = base_height(x, z)
    for px, pz, pr, ph in PADS:
        d = math.hypot(x - px, z - pz)
        if d < pr + 3:
            h += (ph - h) * (1 - smoothstep(pr, pr + 3, d))
    return h


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------
def grey(v):
    return (v, v, v, 1.0)


def new_mat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    return m, nt, out


def principled(nt, **kw):
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    for k, v in kw.items():
        p.inputs[k].default_value = v
    return p


def box_texture(nt, image, scale, space="Object", blend=0.35):
    """A photo texture projected from three sides (no UVs needed)."""
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1 / scale,) * 3
    nt.links.new(tc.outputs[space], mp.inputs["Vector"])
    tx = nt.nodes.new("ShaderNodeTexImage")
    tx.image = image
    tx.projection = "BOX"
    tx.projection_blend = blend
    tx.interpolation = "Cubic"
    nt.links.new(mp.outputs["Vector"], tx.inputs["Vector"])
    return tx


IMAGES = {}


def image(rel, non_color=False):
    if rel not in IMAGES:
        im = bpy.data.images.load(str(ASSETS / rel))
        if non_color:
            im.colorspace_settings.name = "Non-Color"
        IMAGES[rel] = im
    return IMAGES[rel]


def surface_mat(name, tex, scale, tint=0.5, rough=0.9, bump=0.25, space="Object", vcol=False, macro=True):
    """Grey material with a photo-scanned texture for colour, shine and bumps.
    The texture is greyscale with its average at the middle, so tint sets the
    overall brightness."""
    m, nt, out = new_mat(name)
    tx = box_texture(nt, image(tex), scale, space)
    # Linear-light texture value, around 1 on average.
    gain = nt.nodes.new("ShaderNodeMath")
    gain.operation = "MULTIPLY"
    gain.inputs[1].default_value = tint / 0.214
    nt.links.new(tx.outputs["Color"], gain.inputs[0])
    col = gain.outputs[0]
    if macro:
        # A second, much larger sample breaks up any repeat.
        tx2 = box_texture(nt, image(tex), scale * 8.7, space)
        mul = nt.nodes.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        nt.links.new(col, mul.inputs[0])
        g2 = nt.nodes.new("ShaderNodeMath")
        g2.operation = "MULTIPLY_ADD"
        g2.inputs[1].default_value = 0.5 / 0.214
        g2.inputs[2].default_value = 0.5
        nt.links.new(tx2.outputs["Color"], g2.inputs[0])
        nt.links.new(g2.outputs[0], mul.inputs[1])
        col = mul.outputs[0]
    if vcol:
        va = nt.nodes.new("ShaderNodeVertexColor")
        va.layer_name = "Col"
        mix = nt.nodes.new("ShaderNodeMath")
        mix.operation = "MULTIPLY"
        nt.links.new(col, mix.inputs[0])
        nt.links.new(va.outputs["Color"], mix.inputs[1])
        col = mix.outputs[0]
    p = principled(nt, Roughness=rough)
    nt.links.new(col, p.inputs["Base Color"])
    rr = nt.nodes.new("ShaderNodeMapRange")
    rr.inputs["To Min"].default_value = min(1, rough * 1.15)
    rr.inputs["To Max"].default_value = rough * 0.75
    nt.links.new(tx.outputs["Color"], rr.inputs["Value"])
    nt.links.new(rr.outputs["Result"], p.inputs["Roughness"])
    if bump:
        b = nt.nodes.new("ShaderNodeBump")
        b.inputs["Strength"].default_value = bump
        b.inputs["Distance"].default_value = scale * 0.02
        nt.links.new(tx.outputs["Color"], b.inputs["Height"])
        nt.links.new(b.outputs["Normal"], p.inputs["Normal"])
    nt.links.new(p.outputs[0], out.inputs["Surface"])
    return m


def plain_mat(name, v, rough=0.6, **kw):
    m, nt, out = new_mat(name)
    p = principled(nt, **{"Base Color": grey(v), "Roughness": rough, **kw})
    nt.links.new(p.outputs[0], out.inputs["Surface"])
    return m


def emit_mat(name, v, strength, base=None):
    m, nt, out = new_mat(name)
    p = principled(nt, **{"Base Color": grey(base if base is not None else v), "Roughness": 0.6,
                          "Emission Color": grey(v), "Emission Strength": strength})
    nt.links.new(p.outputs[0], out.inputs["Surface"])
    return m


# ---------------------------------------------------------------------------
# Mesh helpers
# ---------------------------------------------------------------------------
def mesh_obj(name, verts, faces, mat=None, smooth=True, collection=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    for p in me.polygons:
        p.use_smooth = smooth
    ob = bpy.data.objects.new(name, me)
    (collection or bpy.context.scene.collection).objects.link(ob)
    if mat:
        me.materials.append(mat)
    return ob


def driver(obj, path, expr, index=-1):
    fc = obj.driver_add(path, index) if index >= 0 else obj.driver_add(path)
    fc.driver.type = "SCRIPTED"
    fc.driver.expression = expr
    return fc


T = f"(frame / {LOOP})"     # 0..1 over one loop, for driver expressions


# ---------------------------------------------------------------------------
# Scene parts
# ---------------------------------------------------------------------------
def make_terrain():
    n, size = 360, 520
    verts, faces = [], []
    for i in range(n + 1):
        x = -size / 2 + size * i / n
        for j in range(n + 1):
            z = 40 - size * j / n
            verts.append(B(x, terrain_height(x, z), z))
    for i in range(n):
        for j in range(n):
            a = i * (n + 1) + j
            cx = -size / 2 + size * (i + 0.5) / n
            cz = 40 - size * (j + 0.5) / n
            if math.hypot(cx, cz) < R + 0.8:
                continue
            faces.append((a, a + 1, a + n + 2, a + n + 1))
    ob = mesh_obj("terrain", verts, faces, surface_mat("ground", "tex/ground.jpg", 3.2, tint=0.16, rough=1.0,
                                                       bump=0.5, space="Object"))
    # A finer ring of ground round the pond (the coarse grid is too blocky there).
    verts, faces = [], []
    nr, na = 24, 160
    for i in range(nr + 1):
        r = R + 0.05 + (16 - R) * (i / nr) ** 1.6
        for k in range(na):
            a = 2 * math.pi * k / na
            x, z = r * math.cos(a), r * math.sin(a)
            verts.append(B(x, terrain_height(x, z) + 0.02 + 0.03 * fbm(x * 0.7, z * 0.7), z))
    for i in range(nr):
        for k in range(na):
            a, b = i * na + k, i * na + (k + 1) % na
            faces.append((a, b, b + na, a + na))
    ring = mesh_obj("ground_ring", verts, faces, bpy.data.materials["ground"])
    return ob, ring


def make_grass(ring):
    """Grass as hair: thousands of thin, uneven blades round the pond."""
    vg = ring.vertex_groups.new(name="grass")
    for v in ring.data.vertices:
        p = v.co
        d = math.hypot(p.x, p.y)
        w = smoothstep(R + 0.4, R + 1.4, d) * (1 - smoothstep(12, 16, d))
        w *= 0.35 + 0.65 * fbm(p.x * 0.35, p.y * 0.35)
        vg.add([v.index], w, "REPLACE")
    mod = ring.modifiers.new("grass", "PARTICLE_SYSTEM")
    ps = mod.particle_system
    s = ps.settings
    s.type = "HAIR"
    s.count = 12000 if OPT["preview"] else 40000
    s.hair_length = 0.32
    s.use_advanced_hair = True
    s.child_type = "INTERPOLATED"
    s.rendered_child_count = 6 if OPT["preview"] else 14
    s.child_percent = 2
    s.child_length = 0.85
    s.child_length_threshold = 0.4
    s.clump_factor = 0.25
    s.roughness_1 = 0.06
    s.roughness_2 = 0.08
    s.roughness_endpoint = 0.12
    s.factor_random = 0.25
    s.normal_factor = 1.0
    s.brownian_factor = 0.0
    s.root_radius = 1.0
    s.tip_radius = 0.0
    s.radius_scale = 0.006
    s.display_step = 3
    s.render_step = 4
    ps.vertex_group_density = "grass"
    ps.vertex_group_length = "grass"
    ring.data.materials.append(plain_mat("grass", 0.06, rough=0.55, **{"Subsurface Weight": 0.2}))
    s.material = 2


def taijitu_yin(r, steps=96):
    """The dark half of the symbol as a polygon (three.js x/y plane, y forward)."""
    pts = []
    for k in range(steps + 1):                     # big left half-circle, top to bottom
        a = math.pi / 2 + math.pi * k / steps
        pts.append((r * math.cos(a), r * math.sin(a)))
    for k in range(1, steps // 2 + 1):             # bottom small arc (bulges right)
        a = -math.pi / 2 + math.pi * k / (steps // 2)
        pts.append(((r / 2) * math.cos(a), -r / 2 + (r / 2) * math.sin(a)))
    for k in range(1, steps // 2):                 # top small arc (bulges left)
        a = -math.pi / 2 - math.pi * k / (steps // 2)
        pts.append(((r / 2) * math.cos(a), r / 2 + (r / 2) * math.sin(a)))
    return pts


def disc_poly(name, pts, z, mat):
    bm = bmesh.new()
    vs = [bm.verts.new((x, y, z)) for x, y in pts]
    bm.faces.new(vs)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    me.materials.append(mat)
    return ob


def make_pond():
    bed = R - 0.2
    # The turning symbol on the pond floor.
    pivot = bpy.data.objects.new("pond_pivot", None)
    bpy.context.scene.collection.objects.link(pivot)
    pivot.location = (0, 0, -POND_DEPTH)
    driver(pivot, "rotation_euler", f"-2*pi*{T}", 2)
    slate = surface_mat("slate", "tex/rock.jpg", 1.2, tint=0.02, rough=0.45, bump=0.3, space="Object")
    pale = surface_mat("pale_stone", "tex/rock.jpg", 1.4, tint=0.62, rough=0.8, bump=0.3, space="Object")
    yin = disc_poly("yin", taijitu_yin(bed), 0.002, slate)
    yang = disc_poly("yang", [(-x, -y) for x, y in taijitu_yin(bed)], 0.0, pale)
    for o in (yin, yang):
        o.parent = pivot
    # Basin wall.
    verts, faces = [], []
    na = 128
    for k in range(na):
        a = 2 * math.pi * k / na
        verts += [(R * math.cos(a), R * math.sin(a), 0.03), (bed * math.cos(a), bed * math.sin(a), -POND_DEPTH - 0.01)]
    for k in range(na):
        a, b = 2 * k, 2 * ((k + 1) % na)
        faces.append((a, b, b + 1, a + 1))
    mesh_obj("pond_wall", verts, faces, surface_mat("pond_wall", "tex/cliff.jpg", 1.4, tint=0.05, rough=0.9))

    # Water: a solid body, so it darkens with depth, with a rippling surface.
    m, nt, out = new_mat("water")
    p = principled(nt, **{"Base Color": grey(1.0), "Roughness": 0.02, "IOR": 1.333, "Transmission Weight": 1.0})
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.noise_dimensions = "4D"
    nz.inputs["Scale"].default_value = 2.2
    nz.inputs["Detail"].default_value = 4
    nt.links.new(mp.outputs["Vector"], nz.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.12
    bump.inputs["Distance"].default_value = 0.02
    nt.links.new(nz.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], p.inputs["Normal"])
    nt.links.new(p.outputs[0], out.inputs["Surface"])
    vol = nt.nodes.new("ShaderNodeVolumeAbsorption")
    vol.inputs["Color"].default_value = grey(0.5)
    vol.inputs["Density"].default_value = 0.9
    nt.links.new(vol.outputs[0], out.inputs["Volume"])
    # The ripple pattern drifts in a circle, so it loops.
    for i, axis in ((0, "cos"), (1, "sin")):
        fc = mp.inputs["Location"].driver_add("default_value", i)
        fc.driver.expression = f"0.6*{axis}(2*pi*{T})"
    fc = nz.inputs["W"].driver_add("default_value")
    fc.driver.expression = f"0.4*sin(2*pi*{T}*2)"
    bpy.ops.mesh.primitive_cylinder_add(vertices=128, radius=R + 0.02, depth=POND_DEPTH - 0.05,
                                        location=(0, 0, -0.02 - (POND_DEPTH - 0.05) / 2))
    w = bpy.context.object
    w.name = "water"
    w.data.materials.append(m)
    w.data.polygons.foreach_set("use_smooth", [True] * len(w.data.polygons))
    # Let light into the pond: without caustics, a glass-like body would block
    # the light completely and leave the pond floor black.
    w.visible_shadow = False

    # Granite rim slabs.
    slabs = surface_mat("rim", "tex/rock.jpg", 0.9, tint=0.42, rough=0.8, bump=0.5, space="Object")
    count, gap = 34, 0.014
    for i in range(count):
        a0 = i / count * 2 * math.pi + gap
        a1 = (i + 1) / count * 2 * math.pi - gap
        inner, outer = R - 0.1, R + 0.4 + math.sin(i * 4.1) * 0.05
        top = 0.035 + math.sin(i * 2.7) * 0.015
        seg = 8
        verts, faces = [], []
        for k in range(seg + 1):
            a = a0 + (a1 - a0) * k / seg
            for rr, zz in ((inner, top), (outer, top), (outer, top - 0.22), (inner, top - 0.22)):
                verts.append((rr * math.cos(a), rr * math.sin(a), zz))
        for k in range(seg):
            for e in range(4):
                a, b = k * 4 + e, k * 4 + (e + 1) % 4
                faces.append((a, a + 4, b + 4, b))
        faces.append((3, 2, 1, 0))
        L = seg * 4
        faces.append((L, L + 1, L + 2, L + 3))
        o = mesh_obj(f"slab{i}", verts, faces, slabs, smooth=False)
        bev = o.modifiers.new("bevel", "BEVEL")
        bev.width = 0.02
        bev.segments = 2
        o.rotation_euler.z = 0
        o.location.z += 0
    return pivot


def greyify(mat):
    """Turn an imported material black-and-white (only the blossom keeps colour)."""
    if not mat or not mat.node_tree:
        return
    nt = mat.node_tree
    for p in [n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"]:
        sock = p.inputs["Base Color"]
        if sock.is_linked:
            src = sock.links[0].from_socket
            bw = nt.nodes.new("ShaderNodeRGBToBW")
            nt.links.new(src, bw.inputs[0])
            nt.links.new(bw.outputs[0], sock)
        else:
            r, g, b, a = sock.default_value
            v = 0.2126 * r + 0.7152 * g + 0.0722 * b
            sock.default_value = (v, v, v, a)


def import_glb(rel):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(ASSETS / rel))
    return [o for o in bpy.data.objects if o not in before]


def make_koi(pivot):
    """Two koi as the dots of the symbol, swimming round with it."""
    looks = [("white", 0.86, 0.35), ("black", 0.012, 0.18)]
    out = []
    for k, (name, tone, rough) in enumerate(looks):
        objs = import_glb("koi_sculpt.glb")
        root = bpy.data.objects.new(f"koi_{name}", None)
        bpy.context.scene.collection.objects.link(root)
        body_mat, nt, o = new_mat(f"koi_body_{name}")
        p = principled(nt, **{"Base Color": grey(tone), "Roughness": rough, "Coat Weight": 1.0,
                              "Coat Roughness": 0.08, "Subsurface Weight": 0.35 if tone > 0.5 else 0.0,
                              "Subsurface Radius": (0.03, 0.03, 0.03)})
        # Scales: rows of overlapping cells, as a bump.
        tc = nt.nodes.new("ShaderNodeTexCoord")
        vo = nt.nodes.new("ShaderNodeTexVoronoi")
        vo.feature = "F1"
        vo.inputs["Scale"].default_value = 26
        nt.links.new(tc.outputs["Object"], vo.inputs["Vector"])
        bp = nt.nodes.new("ShaderNodeBump")
        bp.inputs["Strength"].default_value = 0.35
        bp.inputs["Distance"].default_value = 0.004
        nt.links.new(vo.outputs["Distance"], bp.inputs["Height"])
        nt.links.new(bp.outputs["Normal"], p.inputs["Normal"])
        nt.links.new(p.outputs[0], o.inputs["Surface"])
        fin_mat, nt, o = new_mat(f"koi_fin_{name}")
        p = principled(nt, **{"Base Color": grey(min(0.95, tone * 1.05 + 0.03)), "Roughness": 0.3,
                              "Transmission Weight": 0.55, "Alpha": 0.78, "Subsurface Weight": 0.2})
        nt.links.new(p.outputs[0], o.inputs["Surface"])
        eye = plain_mat(f"koi_eye_{name}", 0.01, rough=0.05, **{"Coat Weight": 1.0})
        for ob in objs:
            if ob.type != "MESH":
                continue
            mname = ob.data.materials[0].name if ob.data.materials else ""
            ob.data.materials.clear()
            ob.data.materials.append(eye if "eye" in mname else fin_mat if "fin" in mname else body_mat)
            if ob.parent is None or ob.parent not in objs:
                ob.parent = root
        for ob in objs:
            if ob.parent is None:
                ob.parent = root
        # Swim: a sideways S-wave down the body.
        for ob in objs:
            if ob.type == "MESH":
                d = ob.modifiers.new("swim", "SIMPLE_DEFORM")
                d.deform_method = "BEND"
                d.deform_axis = "Z"
                driver(ob, 'modifiers["swim"].angle', f"0.35*sin(2*pi*{T}*18 + {k * 1.7})")
        root.scale = (0.575,) * 3          # same size as the live wallpaper
        holder = bpy.data.objects.new(f"koi_{name}_path", None)
        bpy.context.scene.collection.objects.link(holder)
        holder.parent = pivot
        sign = 1 if k == 0 else -1
        holder.location = (0, sign * (R - 0.2) / 2, POND_DEPTH - 0.34)
        root.parent = holder
        root.rotation_euler = (0, 0, math.pi / 2 if sign > 0 else -math.pi / 2)
        driver(root, "location", f"0.03*sin(2*pi*{T}*6 + {k})", 2)
        out.append(root)
    return out


def bezier_branch(name, pts, r0, r1, coll):
    cd = bpy.data.curves.new(name, "CURVE")
    cd.dimensions = "3D"
    cd.bevel_depth = 1.0
    cd.bevel_resolution = 4
    cd.use_fill_caps = True
    sp = cd.splines.new("NURBS")
    sp.points.add(len(pts) - 1)
    for i, (p, pt) in enumerate(zip(sp.points, pts)):
        p.co = (*pt, 1)
        p.radius = r0 + (r1 - r0) * i / (len(pts) - 1)
    sp.use_endpoint_u = True
    sp.order_u = min(4, len(pts))
    sp.resolution_u = 10
    ob = bpy.data.objects.new(name, cd)
    coll.objects.link(ob)
    return ob


def make_cherry_tree():
    """The cherry tree: an S-bent trunk, branching limbs, and thousands of blossoms."""
    rnd = random.Random(7)
    coll = bpy.data.collections.new("cherry")
    bpy.context.scene.collection.children.link(coll)
    bark = surface_mat("bark", "tex/bark.jpg", 0.9, tint=0.16, rough=0.95, bump=0.8, space="Object")
    tips = []
    parts = []

    def tw(p):          # tree-local three.js coords -> Blender
        return tuple(B(*p))

    trunk = [(0.2, -0.1, 0), (0.9, 1.3, 0.1), (-0.6, 2.9, -0.1), (-0.3, 4.4, 0.1), (0.6, 5.6, 0)]
    parts.append(bezier_branch("trunk", [tw(p) for p in trunk], 0.5, 0.22, coll))

    def along(pts, t):
        f = t * (len(pts) - 1)
        i = min(int(f), len(pts) - 2)
        u = f - i
        return [pts[i][c] + (pts[i + 1][c] - pts[i][c]) * u for c in range(3)]

    def grow(start, d, length, radius, depth):
        pts, p, d = [list(start)], list(start), list(d)
        for _ in range(4):
            d[0] += (rnd.random() - 0.5) * 0.5
            d[2] += (rnd.random() - 0.5) * 0.5
            d[1] += (rnd.random() - 0.5) * 0.3 + 0.04
            n = math.sqrt(sum(c * c for c in d))
            d = [c / n for c in d]
            p = [p[c] + d[c] * length / 4 for c in range(3)]
            pts.append(list(p))
        parts.append(bezier_branch("branch", [tw(q) for q in pts], radius, radius * 0.62, coll))
        if depth == 0:
            tips.append(p)
            return
        for _ in range(2 if depth > 2 else 3):
            axis = Vector((rnd.random() - 0.5, rnd.random() - 0.5, rnd.random() - 0.5)).normalized()
            cd = Matrix.Rotation(0.45 + rnd.random() * 0.5, 3, axis) @ Vector(d)
            cd.y = max(cd.y, -0.15)
            cd.normalize()
            grow(along(pts, 0.55 + rnd.random() * 0.45), list(cd), length * (0.68 + rnd.random() * 0.1),
                 radius * 0.6, depth - 1)
        if depth <= 2:
            tips.append(p)

    def nrm(v):
        n = math.sqrt(sum(c * c for c in v))
        return [c / n for c in v]

    grow(along(trunk, 0.78), nrm([-1, 0.45, 0.15]), 2.6, 0.2, 4)
    grow(along(trunk, 0.88), nrm([-0.5, 1, -0.3]), 2.2, 0.17, 4)
    grow(along(trunk, 1.0), nrm([0.6, 1, 0.2]), 2.0, 0.15, 4)
    grow(along(trunk, 0.95), nrm([1, 0.35, -0.2]), 1.8, 0.13, 3)
    grow(along(trunk, 0.55), nrm([1, 0.25, 0.3]), 1.5, 0.11, 3)
    for i in range(7):
        a = i / 7 * 2 * math.pi + rnd.random() * 0.5
        end = (math.cos(a) * (1.5 + rnd.random()), -0.6, math.sin(a) * (1.3 + rnd.random() * 0.6))
        parts.append(bezier_branch("root", [tw((0.2, 0.8, 0)), tw((end[0] * 0.4, 0.2, end[2] * 0.4)), tw(end)],
                                   0.26, 0.05, coll))
    for o in parts:
        o.data.materials.append(bark)

    # Blossoms: five-petal flowers, merged into one mesh, pink (the one colour).
    petal = []
    for k in range(9):
        t = k / 8
        w = math.sin(math.pi * min(t * 1.15, 1)) * 0.38
        petal.append((w, t, t * t * 0.35))
    verts, faces, cols = [], [], []
    pinks = [(0.93, 0.55, 0.65), (0.91, 0.38, 0.52), (0.96, 0.7, 0.78), (0.85, 0.27, 0.42), (0.99, 0.88, 0.91)]
    lin = [tuple(c ** 2.2 for c in p) for p in pinks]
    for tip in tips:
        for _ in range(40 if not OPT["preview"] else 26):
            centre = Vector(tw([tip[0] + (rnd.random() - 0.5) * 1.25, tip[1] + (rnd.random() - 0.3) * 1.0,
                                tip[2] + (rnd.random() - 0.5) * 1.25]))
            rot = Euler((rnd.random() * 6.28, rnd.random() * 6.28, rnd.random() * 6.28)).to_matrix()
            s = 0.08 + rnd.random() * 0.06
            col = lin[rnd.randrange(len(lin))]
            for pi_ in range(5):
                rz = Matrix.Rotation(pi_ / 5 * 2 * math.pi, 3, "Z") @ Matrix.Rotation(-0.35, 3, "X")
                base = len(verts)
                for (w, t, z) in petal:
                    for side in (-1, 1):
                        v = rot @ (rz @ Vector((side * w, t, z))) * s + centre
                        verts.append(v)
                        cols.append(col)
                for k in range(len(petal) - 1):
                    a = base + 2 * k
                    faces.append((a, a + 1, a + 3, a + 2))
    ob = mesh_obj("blossoms", verts, faces, None, smooth=True, collection=coll)
    ca = ob.data.color_attributes.new("Col", "FLOAT_COLOR", "POINT")
    for i, c in enumerate(cols):
        ca.data[i].color = (*c, 1)
    m, nt, out = new_mat("blossom")
    va = nt.nodes.new("ShaderNodeVertexColor")
    va.layer_name = "Col"
    p = principled(nt, **{"Roughness": 0.5, "Subsurface Weight": 0.3, "Sheen Weight": 0.5,
                          "Transmission Weight": 0.15})
    nt.links.new(va.outputs["Color"], p.inputs["Base Color"])
    tr = nt.nodes.new("ShaderNodeBsdfTranslucent")
    nt.links.new(va.outputs["Color"], tr.inputs["Color"])
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.inputs[0].default_value = 0.35
    nt.links.new(p.outputs[0], mix.inputs[1])
    nt.links.new(tr.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    ob.data.materials.append(m)
    ob.pass_index = 1

    tree = bpy.data.objects.new("cherry_tree", None)
    bpy.context.scene.collection.objects.link(tree)
    for o in coll.objects:
        o.parent = tree
    tree.location = B(-R - 1.2, 0, -2.4)
    tree.rotation_euler.z = math.pi - 0.5
    driver(tree, "rotation_euler", f"0.006*sin(2*pi*{T}*4)", 1)
    return tree, [Vector(tw(t)) for t in tips], m


def make_petals(tree, tips, blossom_mat):
    """Petals drifting down from the tree and lying on the water and grass."""
    rnd = random.Random(11)
    verts = []
    for k in range(9):
        t = k / 8
        w = math.sin(math.pi * min(t * 1.15, 1)) * 0.38
        verts += [(-w, t, t * t * 0.5), (w, t, t * t * 0.5)]
    faces = [(2 * k, 2 * k + 1, 2 * k + 3, 2 * k + 2) for k in range(8)]
    me = bpy.data.meshes.new("petal")
    me.from_pydata(verts, [], faces)
    ca = me.color_attributes.new("Col", "FLOAT_COLOR", "POINT")
    for i in range(len(verts)):
        ca.data[i].color = (0.9 ** 2.2, 0.5 ** 2.2, 0.6 ** 2.2, 1)
    me.materials.append(blossom_mat)
    mw = tree.matrix_world
    bpy.context.view_layer.update()
    n = 70 if not OPT["preview"] else 40
    for i in range(n):
        ob = bpy.data.objects.new(f"petal{i}", me)
        bpy.context.scene.collection.objects.link(ob)
        ob.scale = (0.11,) * 3
        ob.pass_index = 1
        start = tree.matrix_world @ tips[rnd.randrange(len(tips))]
        period = LOOP / rnd.choice((2, 3, 4))                   # divides the loop
        phase = rnd.random()
        fall = start.z + 0.1
        drift = Vector((rnd.uniform(1.5, 4), rnd.uniform(-1, 1.5), 0))
        P = f"((frame/{period:.3f} + {phase:.3f}) - floor(frame/{period:.3f} + {phase:.3f}))"
        driver(ob, "location", f"{start.x:.3f} + {drift.x:.3f}*{P} + 0.3*sin(6.283*{P}*3 + {i})", 0)
        driver(ob, "location", f"{start.y:.3f} + {drift.y:.3f}*{P} + 0.3*cos(6.283*{P}*2 + {i})", 1)
        driver(ob, "location", f"max({start.z:.3f} - {fall:.3f}*{P}*1.25, 0.02)", 2)
        driver(ob, "rotation_euler", f"{rnd.uniform(-2, 2):.2f}*6.283*{P} + {i}", 0)
        driver(ob, "rotation_euler", f"{rnd.uniform(-2, 2):.2f}*6.283*{P}", 1)
    # Petals already lying on the water and lawn.
    for i in range(60):
        ob = bpy.data.objects.new(f"petal_rest{i}", me)
        bpy.context.scene.collection.objects.link(ob)
        ob.scale = (0.11,) * 3
        ob.pass_index = 1
        a = rnd.random() * 6.283
        d = rnd.uniform(1, R - 0.4) if i < 25 else rnd.uniform(R + 0.6, R + 5)
        ob.location = (d * math.cos(a), d * math.sin(a), 0.0 if i < 25 else 0.06)
        ob.rotation_euler = (rnd.uniform(-0.3, 0.3), rnd.uniform(-0.3, 0.3), a * 3)


def make_village():
    objs = import_glb("village.glb")
    mats = {
        "plaster": surface_mat("v_plaster", "tex/plaster.jpg", 2.4, tint=0.55, rough=0.95, vcol=True),
        "timber": surface_mat("v_timber", "tex/wood.jpg", 1.3, tint=0.1, rough=0.8, vcol=True),
        "door": surface_mat("v_door", "tex/wood.jpg", 1.1, tint=0.06, rough=0.7, vcol=True),
        "stone": surface_mat("v_stone", "tex/cliff.jpg", 1.8, tint=0.3, rough=0.9, vcol=True),
        "tile": surface_mat("v_tile", "tex/rock.jpg", 3.0, tint=0.05, rough=0.5, vcol=True, bump=0.15),
        "ridge": surface_mat("v_ridge", "tex/rock.jpg", 2.0, tint=0.035, rough=0.45, vcol=True, bump=0.1),
        "thatch": surface_mat("v_thatch", "tex/bark.jpg", 1.0, tint=0.18, rough=1.0, vcol=True, bump=1.0),
        "metal": plain_mat("v_metal", 0.15, rough=0.4, Metallic=0.8),
        "window_glow": emit_mat("v_window", 1.0, 3.0, base=0.8),
        "window_dark": plain_mat("v_window_dark", 0.015, rough=0.3),
        "lantern": emit_mat("v_lantern", 1.0, 8.0, base=0.9),
    }
    lamps, smokes = [], []
    for i, (x, z, turn, size, _) in enumerate(VILLAGE):
        root = bpy.data.objects.get(f"b{i:02d}")
        if not root:
            continue
        root.location = B(x, terrain_height(x, z) - 0.12, z)
        root.rotation_mode = "XYZ"
        root.rotation_euler = (math.pi / 2, 0, turn)          # glTF import is y-up under its root
        root.scale = (BUILDING_SCALE * size,) * 3
    for ob in objs:
        if ob.type == "MESH" and ob.data.materials:
            name = ob.data.materials[0].name.split(".")[0]
            if name in mats:
                ob.data.materials[0] = mats[name]
    bpy.context.view_layer.update()
    for ob in objs:
        if ob.name.startswith("lamp"):
            lamps.append(ob.matrix_world.translation.copy())
        if ob.name.startswith("smoke"):
            smokes.append(ob.matrix_world.translation.copy())
    for p in lamps:
        bpy.ops.object.light_add(type="POINT", location=p)
        l = bpy.context.object
        l.data.energy = 60
        l.data.shadow_soft_size = 0.15
        l.data.color = (1, 1, 1)
    return smokes


def make_rocks_and_plants():
    rocks = import_glb("rocks.glb")
    parts = [o for o in rocks if o.type == "MESH"]
    for o in parts:
        for m in o.data.materials:
            m.use_nodes = True
    k = 0
    rnd = random.Random(3)
    for a, n in ((0.2, 3), (1.05, 1), (2.25, 3), (3.75, 5), (5.25, 3)):
        for i in range(n):
            src = parts[(k * 5 + 2) % len(parts)]
            o = src.copy()
            bpy.context.scene.collection.objects.link(o)
            o.parent = None
            big = 1.25 if i == n // 2 else 0.55 + (k % 3) * 0.18
            dims = max(src.dimensions)
            s = 1.5 * big / dims
            ang = a + (i - (n - 1) / 2) * 0.2 + math.sin(k * 7.3) * 0.05
            dist = R + 1.3 + math.sin(k * 3.1) * 0.5 + (i % 2) * 0.6
            o.scale = (s * src.scale.x, s * src.scale.y, s * src.scale.z)
            o.location = B(math.cos(ang) * dist, -0.25 * big, math.sin(ang) * dist)
            o.rotation_euler = (rnd.uniform(-0.2, 0.2), rnd.uniform(-0.2, 0.2), k * 2.4)
            k += 1
    for o in parts:
        o.hide_render = True
        o.hide_viewport = True

    fern = import_glb("fern.glb")
    fern_meshes = [o for o in fern if o.type == "MESH"]
    froot = [o for o in fern if o.parent is None]
    for a, s in ((2.3, 1), (2.9, 0.8), (3.5, 0.9), (4.2, 1.1), (4.9, 0.8), (0.9, 0.8), (1.5, 1), (5.6, 0.9)):
        for r in froot:
            c = r.copy()
            bpy.context.scene.collection.objects.link(c)
            for ch in r.children:
                cc = ch.copy()
                bpy.context.scene.collection.objects.link(cc)
                cc.parent = c
            c.location = B(math.cos(a) * (R + 2.4), 0, math.sin(a) * (R + 2.4))
            c.rotation_euler.z = a * 3
            c.scale = (s,) * 3
    for o in fern:
        o.hide_render = True
    for o in fern_meshes:
        for m in o.data.materials:
            greyify(m)

    lily = import_glb("lily.glb")
    for o in lily:
        if o.type == "MESH":
            for m in o.data.materials:
                greyify(m)
    lroot = [o for o in lily if o.parent is None]
    for k, (a, d) in enumerate(((0.6, 4.1), (2.1, 3.9), (3.4, 4.2), (4.6, 3.6), (5.6, 4.0))):
        for r in lroot:
            c = r.copy()
            bpy.context.scene.collection.objects.link(c)
            for ch in r.children:
                cc = ch.copy()
                bpy.context.scene.collection.objects.link(cc)
                cc.parent = c
            c.location = (d * math.cos(a), d * math.sin(a), -0.02)
            c.rotation_euler.z = k * 1.3
    for o in lily:
        o.hide_render = True


def make_pines():
    """A real-looking pine: trunk, drooping tiers of branches, and needles as hair."""
    coll = bpy.data.collections.new("pine")
    bpy.context.scene.collection.children.link(coll)
    rnd = random.Random(5)
    trunk = bezier_branch("pine_trunk", [(0, 0, -0.5), (0.05, 0.02, 4), (0, 0, 9.5)], 0.32, 0.04, coll)
    trunk.data.materials.append(surface_mat("pine_bark", "tex/bark.jpg", 0.7, tint=0.08, rough=1.0, bump=0.6))
    verts, faces = [], []
    tiers = 11
    for t in range(tiers):
        h = 1.6 + t * 0.72
        L = 2.6 * (1 - t / tiers) + 0.4
        nb = 7 + rnd.randrange(3)
        for b in range(nb):
            a = b / nb * 2 * math.pi + rnd.uniform(-0.3, 0.3) + t
            base = len(verts)
            segs = 6
            for s in range(segs + 1):
                u = s / segs
                r = L * u
                droop = -0.9 * u * u * L / 2.6 + 0.25 * u
                w = 0.55 * (1 - u) * L / 2.6 + 0.06
                cx, cy = r * math.cos(a), r * math.sin(a)
                px, py = -math.sin(a), math.cos(a)
                for side in (-1, 1):
                    verts.append((cx + px * w * side, cy + py * w * side, h + droop + rnd.uniform(-0.05, 0.05)))
            for s in range(segs):
                q = base + 2 * s
                faces.append((q, q + 1, q + 3, q + 2))
    br = mesh_obj("pine_branches", verts, faces, None, collection=coll)
    needles_m = plain_mat("pine_needles", 0.03, rough=0.6)
    br.data.materials.append(plain_mat("pine_twig", 0.02, rough=0.9))
    br.data.materials.append(needles_m)
    mod = br.modifiers.new("needles", "PARTICLE_SYSTEM")
    s = mod.particle_system.settings
    s.type = "HAIR"
    s.count = 9000
    s.hair_length = 0.22
    s.normal_factor = 0.6
    s.factor_random = 0.6
    s.use_advanced_hair = True
    s.child_type = "INTERPOLATED"
    s.rendered_child_count = 5
    s.child_percent = 3
    s.roughness_1 = 0.1
    s.root_radius = 1.0
    s.tip_radius = 0.1
    s.radius_scale = 0.008
    s.material = 2
    coll.hide_render = True
    coll.hide_viewport = False
    # Scatter instances on the hills (same rules as the wallpaper).
    placed = 0
    tries = 0
    while placed < (90 if OPT["preview"] else 220) and tries < 20000:
        tries += 1
        x, z = rnd.uniform(-90, 90), rnd.uniform(-130, -20)
        if math.hypot(x * 0.8, z) < 24:
            continue
        if any(math.hypot(x - px, z - pz) < pr + 0.6 for px, pz, pr, _ in PADS):
            continue
        near = any(math.hypot(x - px, z - pz) < pr + 4 for px, pz, pr, _ in PADS)
        if n01(x * 0.06 + 3, z * 0.06) < (0.3 if near else 0.5):
            continue
        e = bpy.data.objects.new("pine", None)
        e.instance_type = "COLLECTION"
        e.instance_collection = coll
        bpy.context.scene.collection.objects.link(e)
        e.location = B(x, terrain_height(x, z) - 0.2, z)
        sc = rnd.uniform(0.7, 1.25)
        e.scale = (sc, sc, sc * rnd.uniform(0.9, 1.2))
        e.rotation_euler = (rnd.uniform(-0.04, 0.04), rnd.uniform(-0.04, 0.04), rnd.uniform(0, 6.28))
        placed += 1


def make_paths():
    nodes = [(0.0, -18.0)] + [(x, z) for x, z, *_ in VILLAGE]
    joined, links = [0], []
    while len(joined) < len(nodes):
        best = None
        for i in range(len(nodes)):
            if i in joined:
                continue
            for j in joined:
                d = math.hypot(nodes[i][0] - nodes[j][0], nodes[i][1] - nodes[j][1])
                if best is None or d < best[0]:
                    best = (d, i, j)
        joined.append(best[1])
        links.append((nodes[best[2]], nodes[best[1]]))
    verts, faces = [], []
    for k, (a, b) in enumerate(links):
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        nx, nz = -(b[1] - a[1]) / L, (b[0] - a[0]) / L
        bend = math.sin(k * 12.9) * L * 0.12
        steps = max(4, int(L / 0.8))
        base = len(verts)
        for s in range(steps + 1):
            t = s / steps
            x = a[0] + (b[0] - a[0]) * t + nx * bend * math.sin(math.pi * t)
            z = a[1] + (b[1] - a[1]) * t + nz * bend * math.sin(math.pi * t)
            hw = 0.45 + n01(x * 0.7, z * 0.7) * 0.35
            for side in (-1, 1):
                px, pz = x + nx * hw * side, z + nz * hw * side
                verts.append(B(px, terrain_height(px, pz) + 0.05, pz))
        for s in range(steps):
            q = base + 2 * s
            faces.append((q, q + 2, q + 3, q + 1))
    mesh_obj("paths", verts, faces, surface_mat("gravel", "tex/gravel.jpg", 1.4, tint=0.2, rough=0.95, bump=0.6))


def corona_image():
    """The eclipse corona: a bright rim and long, uneven streamers."""
    import numpy as np
    S = 1024
    y, x = np.mgrid[0:S, 0:S].astype(np.float32)
    c = S / 2
    dx, dy = (x - c) / c, (y - c) / c
    r = np.sqrt(dx * dx + dy * dy) + 1e-6
    a = np.arctan2(dy, dx)
    edge = 0.22
    rng = np.random.default_rng(4)
    streak = np.zeros_like(r)
    for _ in range(160):
        a0 = rng.uniform(-np.pi, np.pi)
        w = rng.uniform(0.01, 0.06)
        ln = edge * (1.3 + rng.random() ** 2.5 * 2.8)
        da = np.angle(np.exp(1j * (a - a0 - 0.05 * (r - edge))))
        streak += np.exp(-(da / w) ** 2) * np.clip(1 - (r - edge) / (ln - edge), 0, 1) ** 1.5 * rng.uniform(0.2, 0.6)
    rim = np.exp(-((r - edge) / 0.02) ** 2) * 1.5 + np.exp(-np.clip(r - edge, 0, None) / 0.08) * 0.8
    v = (rim + streak) * (r > edge * 0.985)
    v = np.clip(v, 0, 4).astype(np.float32)
    img = bpy.data.images.new("corona", S, S, alpha=True, float_buffer=True)
    px = np.zeros((S, S, 4), np.float32)
    px[..., 0] = px[..., 1] = px[..., 2] = v
    px[..., 3] = np.clip(v, 0, 1)
    img.pixels.foreach_set(px.ravel())
    img.pack()
    return img


def make_sky():
    world = bpy.data.worlds.new("night")
    bpy.context.scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputWorld")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    els = ramp.color_ramp.elements
    els[0].position, els[0].color = 0.0, grey(0.03)
    els[1].position, els[1].color = 0.5, grey(0.12)
    e = els.new(0.1)
    e.color = grey(0.09)
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 1.0
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs[0], out.inputs["Surface"])
    # Mist over the whole valley: things far away fade and the light glows.
    vol = nt.nodes.new("ShaderNodeVolumePrincipled")
    vol.inputs["Color"].default_value = grey(0.7)
    vol.inputs["Density"].default_value = 0.0022
    vol.inputs["Anisotropy"].default_value = 0.6
    nt.links.new(vol.outputs[0], out.inputs["Volume"])

    # The black moon, with its corona and a light behind it.
    pos = B(95, 70, -420)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=16, segments=64, ring_count=32, location=pos)
    moon = bpy.context.object
    moon.name = "moon"
    m, nt2, o = new_mat("moon")
    tx = nt2.nodes.new("ShaderNodeTexImage")
    tx.image = image("moon.jpg")
    em = nt2.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = 0.08
    nt2.links.new(tx.outputs["Color"], em.inputs["Color"])
    nt2.links.new(em.outputs[0], o.inputs["Surface"])
    moon.data.materials.append(m)
    bpy.ops.object.shade_smooth()
    moon.visible_volume_scatter = False

    cam_pos = B(0, 6.8, 16.8)
    to_cam = (cam_pos - pos).normalized()
    bpy.ops.mesh.primitive_plane_add(size=16 / 0.22 * 2, location=pos - to_cam * 2)
    corona = bpy.context.object
    corona.name = "corona"
    corona.rotation_mode = "QUATERNION"
    corona.rotation_quaternion = to_cam.to_track_quat("Z", "Y")
    m, nt3, o = new_mat("corona")
    tx = nt3.nodes.new("ShaderNodeTexImage")
    tx.image = corona_image()
    em = nt3.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = 3.0
    nt3.links.new(tx.outputs["Color"], em.inputs["Color"])
    tr = nt3.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt3.nodes.new("ShaderNodeMixShader")
    nt3.links.new(tx.outputs["Alpha"], mix.inputs[0])
    nt3.links.new(tr.outputs[0], mix.inputs[1])
    nt3.links.new(em.outputs[0], mix.inputs[2])
    nt3.links.new(mix.outputs[0], o.inputs["Surface"])
    corona.data.materials.append(m)
    corona.visible_shadow = False

    # Moonlight from just behind the moon (rim-lights everything, long shadows).
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.object
    sun.name = "moonlight"
    sun.data.energy = 1.4
    sun.data.angle = math.radians(3)
    d = (pos - B(0, 0, 0)).normalized()
    sun.rotation_mode = "QUATERNION"
    sun.rotation_quaternion = (-d).to_track_quat("-Z", "Y")
    # A soft cool fill from the camera side so the front of things isn't black.
    bpy.ops.object.light_add(type="AREA", location=B(0, 18, 30))
    fill = bpy.context.object
    fill.data.energy = 25000
    fill.data.size = 30
    fill.rotation_mode = "QUATERNION"
    fill.rotation_quaternion = (B(0, 0, -10) - fill.location).normalized().to_track_quat("-Z", "Y")


def make_mist_banks():
    """Low banks of fog lying between the hills (a noise-shaped volume)."""
    bpy.ops.mesh.primitive_cube_add(location=B(0, -1.5, -75))
    c = bpy.context.object
    c.name = "mist_banks"
    c.scale = (140, 70, 3.5)
    m, nt, out = new_mat("mist")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 3.0
    nz.inputs["Detail"].default_value = 3
    nt.links.new(tc.outputs["Generated"], nz.inputs["Vector"])
    mp = nt.nodes.new("ShaderNodeMapRange")
    mp.inputs["From Min"].default_value = 0.45
    mp.inputs["From Max"].default_value = 0.75
    mp.inputs["To Max"].default_value = 0.05
    nt.links.new(nz.outputs["Fac"], mp.inputs["Value"])
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    fade = nt.nodes.new("ShaderNodeMapRange")
    fade.inputs["From Min"].default_value = 1.0
    fade.inputs["From Max"].default_value = 0.0
    nt.links.new(sep.outputs["Z"], fade.inputs["Value"])
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    nt.links.new(mp.outputs["Result"], mul.inputs[0])
    nt.links.new(fade.outputs["Result"], mul.inputs[1])
    vol = nt.nodes.new("ShaderNodeVolumePrincipled")
    vol.inputs["Color"].default_value = grey(0.8)
    nt.links.new(mul.outputs[0], vol.inputs["Density"])
    nt.links.new(vol.outputs[0], out.inputs["Volume"])
    c.data.materials.append(m)
    # Drift: the noise slides slowly sideways and back, once per loop.
    fc = nt.nodes["Noise Texture"].inputs["W"] if False else None
    mpn = nt.nodes.new("ShaderNodeMapping")
    nt.links.new(tc.outputs["Generated"], mpn.inputs["Vector"])
    nt.links.new(mpn.outputs["Vector"], nz.inputs["Vector"])
    f = mpn.inputs["Location"].driver_add("default_value", 0)
    f.driver.expression = f"0.08*sin(2*pi*{T})"
    f = mpn.inputs["Location"].driver_add("default_value", 1)
    f.driver.expression = f"0.08*cos(2*pi*{T})"


def make_camera():
    cam_d = bpy.data.cameras.new("camera")
    cam_d.sensor_fit = "VERTICAL"
    cam_d.angle_y = math.radians(42)
    cam_d.clip_end = 1500
    cam_d.dof.use_dof = True
    cam_d.dof.aperture_fstop = 5.6
    cam = bpy.data.objects.new("camera", cam_d)
    bpy.context.scene.collection.objects.link(cam)
    bpy.context.scene.camera = cam
    home, look = B(0, 6.8, 16.8), B(0, 2.2, -9)
    target = bpy.data.objects.new("camera_target", None)
    bpy.context.scene.collection.objects.link(target)
    target.location = look
    tc = cam.constraints.new("TRACK_TO")
    tc.target = target
    tc.track_axis = "TRACK_NEGATIVE_Z"
    tc.up_axis = "UP_Y"
    # A slow, gentle drift (whole cycles per loop).
    driver(cam, "location", f"{home.x:.3f} + 0.7*sin(2*pi*{T})", 0)
    driver(cam, "location", f"{home.y:.3f} - 0.4*cos(2*pi*{T}*2)", 1)
    driver(cam, "location", f"{home.z:.3f} + 0.2*sin(2*pi*{T}*3)", 2)
    focus = bpy.data.objects.new("focus", None)
    bpy.context.scene.collection.objects.link(focus)
    focus.location = (0, 0, 0)
    cam_d.dof.focus_object = focus
    cam.location = home


def setup_render():
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    s.render.fps = FPS
    s.frame_start, s.frame_end = 1, LOOP
    s.render.resolution_x, s.render.resolution_y = 1920, 1080
    s.render.resolution_percentage = 100
    s.cycles.samples = 256
    s.cycles.use_denoising = True
    s.cycles.max_bounces = 8
    s.cycles.volume_bounces = 1
    s.cycles.transparent_max_bounces = 16
    s.cycles.volume_step_rate = 4.0
    s.cycles.caustics_reflective = False
    s.cycles.caustics_refractive = False
    s.render.use_motion_blur = True
    s.render.motion_blur_shutter = 0.4
    s.view_settings.view_transform = "AgX"
    s.view_settings.look = "AgX - Base Contrast" if "AgX - Base Contrast" in \
        [l.identifier for l in s.view_settings.bl_rna.properties["look"].enum_items] else "None"
    s.view_settings.exposure = 0.6
    s.render.film_transparent = False
    s.render.image_settings.file_format = "PNG"
    s.render.filepath = str(HERE / "frames" / "frame_")
    if OPT["preview"]:
        s.render.resolution_percentage = 40
        s.cycles.samples = 24
        s.cycles.use_denoising = False
        s.render.use_motion_blur = False
        s.cycles.max_bounces = 4
        s.cycles.volume_step_rate = 8.0


def main():
    fetch_assets()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    make_sky()
    make_mist_banks()
    terrain, ring = make_terrain()
    make_grass(ring)
    make_paths()
    pivot = make_pond()
    make_koi(pivot)
    tree, tips, blossom = make_cherry_tree()
    make_petals(tree, tips, blossom)
    make_village()
    make_rocks_and_plants()
    make_pines()
    make_camera()
    setup_render()
    scene.frame_set(OPT["frame"])
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=OPT["out"])
    print("saved", OPT["out"])
    if OPT["still"]:
        scene.render.filepath = OPT["still"]
        bpy.ops.render.render(write_still=True)
        print("rendered", OPT["still"])


main()
