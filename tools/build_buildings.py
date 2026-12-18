"""Build the village buildings in Blender and export them as .glb files.

Run with Blender's Python (Blender 4.x or 5.x):
    blender --background --python tools/build_buildings.py
or, with the `bpy` pip package:
    python tools/build_buildings.py

Makes assets/house_small.glb, house_tall.glb, house_long.glb and pagoda.glb:
whitewashed walls, dark timber frames, stone plinths, red doors, glowing
lattice windows, and curved tiled roofs with upturned corners and hip ridges.
The roof tiles are real geometry, so they catch the moonlight.
"""
import math
from pathlib import Path

import bpy

OUT = Path(__file__).resolve().parent.parent / "assets"


# --------------------------------------------------------------------------
# Materials
# --------------------------------------------------------------------------
def material(name, color, rough=0.8, metal=0.0, emit=None, strength=0.0):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes.get("Principled BSDF")
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    if emit:
        p.inputs["Emission Color"].default_value = (*emit, 1)
        p.inputs["Emission Strength"].default_value = strength
    return m


def srgb(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)


MATS = {}


def mats():
    MATS.update(
        plaster=material("plaster", srgb("#c9c1b0"), 0.95),
        timber=material("timber", srgb("#3b2519"), 0.72),
        stone=material("stone", srgb("#6d6961"), 0.9),
        tile=material("roof_tile", srgb("#3a3d40"), 0.62),
        ridge=material("ridge", srgb("#2b2d30"), 0.55),
        door=material("door_red", srgb("#7b1610"), 0.55),
        window=material("window_glow", srgb("#ffcf94"), 0.6, emit=srgb("#ffad5c"), strength=2.5),
        gold=material("finial", srgb("#8f6c3a"), 0.35, metal=0.7),
    )


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def link(obj, mat):
    obj.data.materials.append(mat)
    for poly in obj.data.polygons:
        poly.use_smooth = False
    return obj


def box(name, size, loc, mat):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object
    o.name = name
    o.scale = size
    bpy.ops.object.transform_apply(scale=True)
    return link(o, mat)


def cylinder(name, r, h, loc, mat, verts=12):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r, depth=h, location=loc)
    o = bpy.context.object
    o.name = name
    return link(o, mat)


def mesh_from(name, verts, faces, mat, smooth=True):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    o.data.materials.append(mat)
    for poly in me.polygons:
        poly.use_smooth = smooth
    return o


def roof_height(x, y, hw, hd, rx, H, lift):
    sx = max(abs(x) - rx, 0) / hd
    sy = abs(y) / hd
    s = min(max(sx, sy), 1.0)
    z = H * (1 - s) ** 1.6                          # concave sweep down to the eaves
    z += lift * (min(sx, sy) ** 3)                  # corners curl up
    z += lift * 0.18 * s ** 5                       # the whole eave line lifts a little
    return z, sx, sy


def roof(name, W, D, H, overhang=0.7, lift=0.55, z0=0.0, tile=0.32, nx=None, ny=None):
    """Curved hip roof over a W x D footprint, tiles as real ridges."""
    hw, hd = W / 2 + overhang, D / 2 + overhang
    rx = max(hw - hd, 0.0)
    nx = nx or int(hw * 2 / 0.08)
    ny = ny or int(hd * 2 / 0.08)
    verts, faces = [], []
    for i in range(nx + 1):
        x = -hw + 2 * hw * i / nx
        for j in range(ny + 1):
            y = -hd + 2 * hd * j / ny
            z, sx, sy = roof_height(x, y, hw, hd, rx, H, lift)
            along = x if sy >= sx else y            # tile rows run down the slope
            near_ridge = max(sx, sy)
            z += 0.045 * abs(math.sin(math.pi * along / tile)) * min(1, near_ridge * 6)
            verts.append((x, y, z0 + z))
    for i in range(nx):
        for j in range(ny):
            a = i * (ny + 1) + j
            faces.append((a, a + ny + 1, a + ny + 2, a + 1))
    o = mesh_from(name, verts, faces, MATS["tile"])
    mod = o.modifiers.new("thickness", "SOLIDIFY")
    mod.thickness = 0.12
    mod.offset = -1

    parts = [o]
    # Main ridge with upturned ends.
    if rx > 0.05:
        r = cylinder(name + "_ridge", 0.11, rx * 2 + 0.3, (0, 0, z0 + H + 0.08), MATS["ridge"], 10)
        r.rotation_euler = (0, math.pi / 2, 0)
        parts.append(r)
    for sx_ in (-1, 1):
        bpy.ops.mesh.primitive_cone_add(vertices=8, radius1=0.13, radius2=0.03, depth=0.6,
                                        location=(sx_ * (rx + 0.15), 0, z0 + H + 0.25))
        horn = bpy.context.object
        horn.rotation_euler = (0, sx_ * -0.7, 0)
        parts.append(link(horn, MATS["ridge"]))
    # Hip ridges from the ridge ends down to each corner.
    for sx_ in (-1, 1):
        for sy_ in (-1, 1):
            pts = []
            for k in range(25):
                t = k / 24
                x = sx_ * (rx + (hw - rx) * t)
                y = sy_ * hd * t
                z, _, _ = roof_height(x, y, hw, hd, rx, H, lift)
                pts.append((x * 0.985, y * 0.985, z0 + z + 0.08))
            cd = bpy.data.curves.new(name + "_hip", "CURVE")
            cd.dimensions = "3D"
            cd.bevel_depth = 0.075
            cd.bevel_resolution = 2
            sp = cd.splines.new("POLY")
            sp.points.add(len(pts) - 1)
            for p_, c in zip(sp.points, pts):
                p_.co = (*c, 1)
            co = bpy.data.objects.new(name + "_hip", cd)
            bpy.context.collection.objects.link(co)
            co.data.materials.append(MATS["ridge"])
            parts.append(co)
    return parts


def walls(prefix, W, D, Hw, z0, door=True, windows=2):
    parts = [box(prefix + "_walls", (W, D, Hw), (0, 0, z0 + Hw / 2), MATS["plaster"])]
    # Timber posts and beams.
    n = max(2, round(W / 1.7))
    for i in range(n + 1):
        x = -W / 2 + W * i / n
        for y in (-D / 2, D / 2):
            parts.append(cylinder(f"{prefix}_post", 0.1, Hw, (x, y, z0 + Hw / 2), MATS["timber"]))
    for y in (-D / 2, D / 2):
        parts.append(box(prefix + "_beam", (W + 0.2, 0.22, 0.24), (0, y, z0 + Hw - 0.1), MATS["timber"]))
        parts.append(box(prefix + "_sill", (W + 0.1, 0.2, 0.12), (0, y, z0 + 0.06), MATS["timber"]))
    for x in (-W / 2, W / 2):
        parts.append(box(prefix + "_beam", (0.22, D + 0.2, 0.24), (x, 0, z0 + Hw - 0.1), MATS["timber"]))
    front = -D / 2 - 0.03
    if door:
        dh = min(2.0, Hw - 0.5)
        parts.append(box(prefix + "_door", (1.1, 0.08, dh), (0, front, z0 + dh / 2 + 0.1), MATS["door"]))
        parts.append(box(prefix + "_doorframe", (1.4, 0.1, 0.14), (0, front - 0.01, z0 + dh + 0.17), MATS["timber"]))
    # Lattice windows, glowing from inside.
    xs = [(-W / 4), (W / 4)] if windows == 2 else [-W / 3, 0.0, W / 3]
    for x in xs:
        if door and abs(x) < 0.9:
            continue
        wz = z0 + Hw * 0.55
        parts.append(box(prefix + "_window", (0.9, 0.06, 0.75), (x, front, wz), MATS["window"]))
        for k in range(4):
            parts.append(box(prefix + "_lat", (0.04, 0.09, 0.8), (x - 0.36 + k * 0.24, front - 0.02, wz), MATS["timber"]))
        for k in range(3):
            parts.append(box(prefix + "_lat", (0.95, 0.09, 0.04), (x, front - 0.02, wz - 0.25 + k * 0.25), MATS["timber"]))
        parts.append(box(prefix + "_winframe", (1.05, 0.1, 0.9), (x, front + 0.04, wz), MATS["timber"]))
    return parts


def clear():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    MATS.clear()
    mats()


def export(name):
    for o in bpy.context.scene.objects:
        o.select_set(True)
    path = OUT / f"{name}.glb"
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True,
                              export_apply=True, export_yup=True)
    print("wrote", path, f"{path.stat().st_size / 1e6:.2f} MB")


# --------------------------------------------------------------------------
# Buildings
# --------------------------------------------------------------------------
def house(name, W, D, Hw, roofH, upper=None):
    clear()
    box("plinth", (W + 0.6, D + 0.6, 0.4), (0, 0, 0.2), MATS["stone"])
    box("step", (1.8, 0.6, 0.2), (0, -D / 2 - 0.55, 0.1), MATS["stone"])
    z = 0.4
    walls(name, W, D, Hw, z)
    z += Hw
    if upper:
        roof(name + "_eave", W, D, roofH * 0.55, overhang=0.8, lift=0.45, z0=z)
        uW, uD, uH = upper
        walls(name + "_up", uW, uD, uH, z + 0.35, door=False, windows=3)
        z += 0.35 + uH
    roof(name + "_roof", W if not upper else upper[0], D if not upper else upper[1], roofH, z0=z)
    export(name)


def pagoda(name="pagoda", tiers=5):
    clear()
    box("plinth", (5.2, 5.2, 0.6), (0, 0, 0.3), MATS["stone"])
    z, w = 0.6, 3.4
    for t in range(tiers):
        h = 1.9 if t == 0 else 1.35
        walls(f"t{t}", w, w, h, z, door=(t == 0), windows=2)
        z += h
        roof(f"t{t}_roof", w, w, 0.75 + 0.05 * t, overhang=0.85, lift=0.5, z0=z, tile=0.28)
        z += 0.45
        w *= 0.84
    cylinder("spire", 0.07, 2.4, (0, 0, z + 1.4), MATS["gold"], 8)
    for k, r in enumerate((0.3, 0.24, 0.18, 0.13)):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=(0, 0, z + 0.55 + k * 0.45), segments=16, ring_count=8)
        link(bpy.context.object, MATS["gold"])
    export(name)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    house("house_small", 5.0, 3.6, 2.6, 1.5)
    house("house_long", 8.5, 4.2, 2.8, 1.7)
    house("house_tall", 6.0, 4.4, 2.7, 1.7, upper=(4.6, 3.4, 2.1))
    pagoda()
