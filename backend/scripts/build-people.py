"""Models the seated people of the 3D coffee game in Blender and writes
public/game3d/assets/people.bin (same layout as models.bin).

    blender -b -P scripts/build-people.py

Everything is authored in the game's coordinates (y up, z towards the viewer).
A vertex colour is (palette channel, second channel, blend), so one mesh can be
tinted with any skin tone and cloth colour at run time.
"""
import json
import math
import os
import random
import struct

import bmesh
import bpy
from mathutils import Matrix, Vector, noise
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

# The MPFB add-on (extensions.blender.org/add-ons/mpfb) supplies the human anatomy.
import bl_ext.user_default.mpfb as mpfb
from bl_ext.user_default.mpfb.services.humanservice import HumanService
from bl_ext.user_default.mpfb.services.targetservice import TargetService

MPFB_TEXTURES = os.path.join(os.path.dirname(mpfb.__file__), 'data', 'textures')

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'public', 'game3d', 'assets', 'people.bin')
SKIN, SHADE, LIP, NAIL, HAIR, DRESS, WRAP, TRIM, TRIM2, EYE, IRIS, PUPIL, GLINT = range(13)


def V(x, y, z):
    return Vector((x, y, z))


# ── Building blocks ──────────────────────────────────────────────────────────
def ellipsoid(bm, c, r, seg=28, rings=18):
    start = len(bm.verts)
    bmesh.ops.create_icosphere(bm, subdivisions=3, radius=1.0)
    bm.verts.ensure_lookup_table()
    for v in list(bm.verts)[start:]:
        v.co = V(c[0] + v.co.x * r[0], c[1] + v.co.y * r[1], c[2] + v.co.z * r[2])


def capsule(bm, points, radii, steps=5):
    """Overlapping spheres along a polyline: fused by the remesh into one limb."""
    for (a, b), (ra, rb) in zip(zip(points, points[1:]), zip(radii, radii[1:])):
        a, b = V(*a), V(*b)
        n = max(steps, int((b - a).length / (min(ra, rb) * 0.35)) + 1)
        for i in range(n + 1):
            t = i / n
            r = ra + (rb - ra) * t
            ellipsoid(bm, a.lerp(b, t), (r, r, r))


def link(name, bm):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    return ob


def apply(ob, kind, **settings):
    mod = ob.modifiers.new(kind, kind)
    for k, value in settings.items():
        setattr(mod, k, value)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.modifier_apply(modifier=mod.name)


def remesh(bm, voxel, smooth=6):
    ob = link('r', bm)
    apply(ob, 'REMESH', mode='VOXEL', voxel_size=voxel)
    apply(ob, 'SMOOTH', factor=0.6, iterations=smooth)
    return ob


def bvh(ob):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    tree = BVHTree.FromBMesh(bm)
    bm.free()
    return tree


class Part:
    """Collects finished pieces (positions, normals, colours, triangles)."""

    def __init__(self):
        self.pos, self.nor, self.col, self.idx = [], [], [], []

    def add(self, ob, paint, tris=None):
        if tris:
            count = sum(len(p.vertices) - 2 for p in ob.data.polygons)
            if count > tris:
                apply(ob, 'DECIMATE', ratio=tris / count)
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.normal_update()
        bm.verts.index_update()
        base = len(self.pos)
        for v in bm.verts:
            self.pos.append(v.co.copy())
            self.nor.append(v.normal.copy())
            colour = paint(v.co) if callable(paint) else (paint, paint, 0)
            self.col.append(colour)
        for f in bm.faces:
            self.idx.extend(base + v.index for v in f.verts)
        bm.free()
        bpy.data.objects.remove(ob)
        return self


def blend(a, b, t):
    return (a, b, int(round(max(0.0, min(1.0, t)) * 255)))


def seg_dist(p, pts):
    best = 9.0
    for a, b in zip(pts, pts[1:]):
        a, b = V(*a), V(*b)
        t = max(0.0, min(1.0, (p - a).dot(b - a) / (b - a).length_squared))
        best = min(best, (p - a.lerp(b, t)).length)
    return best


def strand(points, radii, seg=10, along=24):
    """A tapered tube through a smooth curve."""
    pts = [V(*p) for p in points]

    def at(t):
        k = min(len(pts) - 2, int(t * (len(pts) - 1)))
        u = t * (len(pts) - 1) - k
        p0, p1 = pts[max(0, k - 1)], pts[k]
        p2, p3 = pts[k + 1], pts[min(len(pts) - 1, k + 2)]
        return 0.5 * ((2 * p1) + (p2 - p0) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u + (3 * p1 - p0 - 3 * p2 + p3) * u ** 3)

    def radius(t):
        k = min(len(radii) - 2, int(t * (len(radii) - 1)))
        u = t * (len(radii) - 1) - k
        return radii[k] + (radii[k + 1] - radii[k]) * u

    bm = bmesh.new()
    rings = []
    for i in range(along + 1):
        t = i / along
        d = (at(min(1, t + 0.01)) - at(max(0, t - 0.01))).normalized()
        side = d.orthogonal().normalized()
        up = d.cross(side)
        rings.append([bm.verts.new(at(t) + (side * math.cos(a) + up * math.sin(a)) * radius(t))
                      for a in (j / seg * math.tau for j in range(seg))])
    for r0, r1 in zip(rings, rings[1:]):
        for j in range(seg):
            bm.faces.new((r0[j], r0[(j + 1) % seg], r1[(j + 1) % seg], r1[j]))
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return link('s', bm)


def grid(nu, nv, point, closed=True):
    """A parametric sheet: point(u, v) with u, v in 0..1."""
    bm = bmesh.new()
    cols = nu if closed else nu + 1
    rows = [[bm.verts.new(point(i / nu, j / nv)) for i in range(cols)] for j in range(nv + 1)]
    for j in range(nv):
        for i in range(nu):
            a, b = i, (i + 1) % cols
            bm.faces.new((rows[j][a], rows[j][b], rows[j + 1][b], rows[j + 1][a]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return link('g', bm)


def mottled(p):
    """Skin varies: warmer in patches, deeper in others, with fine freckling."""
    n = noise.noise(p * 48) * 0.8 + noise.noise(p * 190) * 0.5
    return blend(SKIN, SHADE, n * 0.09) if n > 0 else blend(SKIN, NAIL, -n * 0.05)


def hairs(part, roots, channel=HAIR):
    """Many single hairs, each a tiny three-sided blade from (root, middle, tip, thickness)."""
    for root, middle, tip, thick in roots:
        part.add(strand([tuple(root), tuple(middle), tuple(tip)], [thick, thick * 0.75, 0.00004], 3, 3), channel)


# ── Real human anatomy (MPFB, the MakeHuman add-on for Blender) ──────────────
def game(co):
    """Blender's z-up, facing -y  →  the game's y-up, facing +z."""
    return V(co.x, co.z, -co.y)


class Human:
    """One MakeHuman body: its skin, eye and joint positions, and painted masks."""

    def __init__(self, female):
        macro = TargetService.get_default_macro_info_dict()
        macro.update(gender=0.0 if female else 1.0, age=0.5 if female else 0.56, weight=0.46, muscle=0.45, proportions=0.75)
        macro['race'] = {'african': 0.62, 'caucasian': 0.38, 'asian': 0.0}
        base = HumanService.create_human(mask_helpers=False, feet_on_ground=True, scale=0.1, macro_detail_dict=macro)
        evaluated = base.evaluated_get(bpy.context.evaluated_depsgraph_get())
        me = evaluated.to_mesh()
        self.co = [game(v.co) for v in me.vertices]
        names = {g.index: g.name for g in base.vertex_groups}
        self.groups = {}
        for v in base.data.vertices:
            for g in v.groups:
                if g.weight > 0.5:
                    self.groups.setdefault(names[g.group], []).append(v.index)
        uv = me.uv_layers.active.data
        self.uv = {}
        self.faces = []
        body = set(self.groups['body'])
        for poly in me.polygons:
            if all(i in body for i in poly.vertices):
                self.faces.append(list(poly.vertices))
                for li in poly.loop_indices:
                    self.uv.setdefault(me.loops[li].vertex_index, uv[li].uv.copy())
        evaluated.to_mesh_clear()
        bpy.data.objects.remove(base)

    def centre(self, group):
        pts = [self.co[i] for i in self.groups[group]]
        return sum(pts, V(0, 0, 0)) / len(pts)


class Mask:
    def __init__(self, name):
        img = bpy.data.images.load(os.path.join(MPFB_TEXTURES, f'mpfb_{name}.jpg'))
        self.w, self.h = img.size
        self.px = list(img.pixels)

    def __call__(self, uv):
        x = min(self.w - 1, max(0, int(uv.x * self.w)))
        y = min(self.h - 1, max(0, int(uv.y * self.h)))
        return self.px[(y * self.w + x) * 4]


def cut(human, keep, move):
    """The part of the body whose faces pass `keep`, moved into game space, with UVs."""
    bm = bmesh.new()
    layer = bm.loops.layers.uv.new('uv')
    made = {}
    for face in human.faces:
        if not all(keep(human.co[i]) for i in face):
            continue
        for i in face:
            if i not in made:
                made[i] = bm.verts.new(move(human.co[i]))
        f = bm.faces.new([made[i] for i in face])
        for loop, i in zip(f.loops, face):
            loop[layer].uv = human.uv[i]
    bm.normal_update()
    return bm


def refine(name, bm, masks, level=1):
    """Smooth subdivision, then remember what the painted masks say at every point."""
    ob = link(name, bm)
    apply(ob, 'SUBSURF', levels=level, render_levels=level)
    me = ob.data
    uv = me.uv_layers.active.data
    first = {}
    for loop in me.loops:
        first.setdefault(loop.vertex_index, uv[loop.index].uv.copy())
    tree = KDTree(len(me.vertices))
    values = []
    for i, v in enumerate(me.vertices):
        tree.insert(v.co, i)
        values.append({k: m(first[i]) for k, m in masks.items()})
    tree.balance()
    return ob, lambda p: values[tree.find(p)[1]]


def on_face(tree, x, y, lift=0.0):
    hit = tree.ray_cast(V(x, y, 0.4), V(0, 0, -1))[0]
    return (x, y, (hit.z if hit else 0.08) + lift)


def trim_below(ob, y):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(0, y, 0), plane_no=(0, 1, 0), clear_inner=True)
    bm.to_mesh(ob.data)
    bm.free()


def smile(ob, mask):
    """A gentle, welcoming smile: lift the mouth corners and the cheeks above them."""
    lips = [v.co for v in ob.data.vertices if v.co.z > 0.06 and mask(v.co)['lips'] > 0.5]
    mid = sum(lips, V(0, 0, 0)) / len(lips)
    half = max(abs(p.x) for p in lips)
    moves = []
    for v in ob.data.vertices:
        lift = 0.0
        if v.co.z > mid.z - 0.045:
            for side in (-1, 1):
                d = (v.co - V(half * side, mid.y, mid.z - 0.008)).length
                lift += math.exp(-((d / 0.017) ** 2))
        moves.append((v.co.copy(), lift))
    # moved after sampling, so the painted lips stay on the lips
    for v, (p, lift) in zip(ob.data.vertices, moves):
        v.co = p + V(0.0006 * lift * (1 if p.x > 0 else -1), 0.0032 * lift, -0.0006 * lift)


class Head:
    """Head and neck in head space (origin at the base of the neck)."""

    def __init__(self, female, masks):
        self.female = female
        human = Human(female)
        eyes = [human.centre('helper-l-eye'), human.centre('helper-r-eye')]
        eye = (eyes[0] + eyes[1]) / 2
        neck = human.centre('joint-neck')
        top = max(human.co[i].y for i in human.groups['body'])
        k = 0.117 / (top - eye.y)
        target = V(0, 0.148, 0.07)

        def move(p):
            return (p - eye) * k + target

        radius = sum((human.co[i] - eyes[0]).length for i in human.groups['helper-l-eye']) / len(human.groups['helper-l-eye'])
        self.r = radius * k
        self.eyes = [move(e) for e in eyes]
        bm = cut(human, lambda p: p.y > neck.y - 0.015 and abs(p.x) < 0.11, move)
        self.ob, self.mask = refine('head', bm, masks)
        trim_below(self.ob, -0.004)  # a level edge for the collar to hide
        smile(self.ob, self.mask)
        self.tree = bvh(self.ob)
        verts = [v.co for v in self.ob.data.vertices]
        lips = [p for p in verts if p.z > 0.06 and self.mask(p)['lips'] > 0.5]
        self.mouth = sum(lips, V(0, 0, 0)) / len(lips)
        self.mouth_top = max(p.y for p in lips)
        self.chin = min(p.y for p in verts if abs(p.x) < 0.012 and p.z > self.mouth.z - 0.03 and p.y > self.mouth.y - 0.06)
        self.skull = V(0, self.eyes[0].y + 0.022, self.eyes[0].z - 0.082)

    def paint(self, p):
        m = self.mask(p)
        base = mottled(p)
        if m['lips'] > 0.05:
            crease = 0.18 * max(0.0, math.sin(p.x * 1500 + noise.noise(p * 300) * 3))
            return blend(SKIN, LIP, m['lips'] * ((0.8 if self.female else 0.45) - crease))
        for e in self.eyes:
            d = math.hypot((p.x - e.x) / 1.6, p.y - e.y - 0.002)
            if d < 0.015 and p.z > e.z - 0.01:
                return blend(SKIN, SHADE, (0.015 - d) / 0.008 * 0.55)
            c = (p - V(e.x * 1.35, e.y - 0.035, e.z + 0.005)).length
            if self.female and c < 0.028:
                return blend(SKIN, LIP, (0.028 - c) / 0.028 * 0.2)
        if m['ears'] > 0.5:
            return blend(SKIN, SHADE, 0.22)
        return base

    def margin(self, e, x, way):
        """The lid edge above (way = 1) or below (-1) a point of the eyeball, found by ray."""
        y = e.y
        while abs(y - e.y) < self.r:
            inside = self.r ** 2 - (x - e.x) ** 2 - (y - e.y) ** 2
            ball = e.z + math.sqrt(max(0.0, inside))
            hit = self.tree.ray_cast(V(x, y, 0.4), V(0, 0, -1))[0]
            if hit and hit.z >= ball - 0.0004:
                return V(x, y, hit.z)
            y += way * 0.0002
        return None

    def lid_edge(self, e, way):
        pts = [self.margin(e, e.x + (i / 16 - 0.5) * 1.7 * self.r, way) for i in range(17)]
        return [p for p in pts if p and abs(p.y - e.y) > 0.0006]


def make_head(head):
    part = Part()
    tris = sum(len(p.vertices) - 2 for p in head.ob.data.polygons)
    ob = head.ob.copy()
    ob.data = head.ob.data.copy()
    bpy.context.collection.objects.link(ob)
    part.add(ob, head.paint, min(tris, 15000))
    brows(part, head)
    return part


def brows(part, head):
    rng = random.Random(3 if head.female else 4)
    roots = []
    for e in head.eyes:
        s = 1 if e.x > 0 else -1
        x0 = abs(e.x)
        line = ((x0 - 0.021, e.y + 0.0155), (x0 - 0.01, e.y + 0.0205), (x0 + 0.002, e.y + 0.0225),
                (x0 + 0.014, e.y + 0.021), (x0 + 0.025, e.y + 0.0145))
        for i in range(120):
            t = i / 119 * (len(line) - 1.001)
            (ax, ay), (bx, by) = line[int(t)], line[int(t) + 1]
            u = t - int(t)
            wide = (0.0018 if head.female else 0.003) * (1 - 0.7 * i / 119)
            x, y = ax + (bx - ax) * u, ay + (by - ay) * u + rng.uniform(-wide, wide)
            rise = 0.004 * max(0.0, 1 - i / 40) - 0.0006
            end = (x + 0.0058, y + rise + rng.uniform(-0.0008, 0.0008))
            roots.append((V(*on_face(head.tree, x * s, y, -0.0001)),
                          V(*on_face(head.tree, (x + end[0]) / 2 * s, (y + end[1]) / 2, 0.001)),
                          V(*on_face(head.tree, end[0] * s, end[1], 0.0008)), 0.0003 if head.female else 0.0004))
    hairs(part, roots)


def make_eyes(head):
    """Eyeballs sized and placed for this head, with lashes along its own lids."""
    part = Part()
    rng = random.Random(11)
    for centre in head.eyes:
        s = 1 if centre.x > 0 else -1
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=3, radius=head.r)
        for v in bm.verts:
            v.co += centre
        look = V(-0.035 * s, -0.03, 1).normalized()
        part.add(link('eye', bm), lambda p, c=centre, d=look: blend(EYE, SHADE, ((p - c).angle(d) - 0.6) * 0.8))

        def cap(axis, half, lift, centre=centre):
            side = axis.orthogonal().normalized()
            up = axis.cross(side)

            def point(u, v):
                t = max(0.002, v * half)
                ring = side * math.cos(u * math.tau) + up * math.sin(u * math.tau)
                return centre + (axis * math.cos(t) + ring * math.sin(t)) * (head.r + lift)

            return grid(24, 4, point)

        part.add(cap(look, 0.47, 0.00025), IRIS)
        part.add(cap(look, 0.2, 0.0005), PUPIL)
        part.add(cap(V(0.18, 0.22, 1).normalized(), 0.085, 0.0008), GLINT)

        edge = head.lid_edge(centre, 1)
        if len(edge) > 3:
            line = [tuple(p + V(0, 0.0002, 0.0005)) for p in edge]
            part.add(strand(line, [0.0004, 0.0009, 0.0008, 0.0003], 5, 20), HAIR)
            roots = []
            for i in range(34):
                t = (i + 0.5) / 34
                k = min(len(edge) - 2, int(t * (len(edge) - 1)))
                root = edge[k].lerp(edge[k + 1], t * (len(edge) - 1) - k) + V(0, 0.0002, 0.0005)
                length = (0.0056 if head.female else 0.0035) * (0.55 + 0.45 * math.sin(t * math.pi)) * rng.uniform(0.85, 1.1)
                out = V((root.x - centre.x) * 30, 0.0, 1).normalized()
                roots.append((root, root + out * length * 0.6, root + out * length + V(0, length * 0.55, 0), 0.00024))
            hairs(part, roots)
    return part


def make_blink(head):
    """Closed lids, shown for a moment over the open eyes."""
    part = Part()
    for c in head.eyes:
        r = head.r + 0.0017
        ob = grid(14, 8, lambda u, v: V(
            c.x + math.sin((u - 0.5) * 2.0) * r * math.cos((v - 0.5) * 1.5),
            c.y + math.sin((v - 0.5) * 1.5) * r * 0.72,
            c.z + math.cos((u - 0.5) * 2.0) * r * math.cos((v - 0.5) * 1.5)), closed=False)
        part.add(ob, SKIN)
        line = [(c.x + math.sin(a) * r, c.y - 0.0022 * math.cos(a * 1.4), c.z + math.cos(a) * r + 0.0006) for a in (-0.85, -0.42, 0, 0.42, 0.85)]
        part.add(strand(line, [0.0004, 0.0011, 0.0004], 5, 16), HAIR)
    return part


def scalp(head, front, back, side, bump, nu=96, nv=30):
    """Hair or cloth lying on the skull, from the hairline to the nape."""
    centre = head.skull

    def point(u, v):
        a = u * math.tau
        facing = math.cos(a)
        limit = side + (front - side) * max(0, facing) ** 2 + (back - side) * max(0, -facing) ** 2
        t = max(0.001, v * limit)
        d = V(math.sin(t) * math.sin(a), math.cos(t), math.sin(t) * math.cos(a))
        hit = head.tree.ray_cast(centre + d * 0.4, -d)[0] or centre + d * 0.09
        return hit + d * (bump(hit, v) if v < 0.985 else -0.004)

    return grid(nu, nv, point)


def make_braids(head):
    """Shuruba: tight cornrows front to back, opening into a full puff."""
    part = Part()

    def rows(p, v):
        groove = abs(math.sin(p.x * math.pi / 0.021))
        plait = 0.0012 * math.sin((p.z - p.y) * 620 + p.x * 90)
        return 0.0022 + 0.0068 * groove ** 0.55 + plait * groove

    part.add(scalp(head, 1.19, 2.15, 1.52, rows), HAIR)
    rng = random.Random(7)
    roots = []
    centre = head.skull
    for _ in range(170):
        a = rng.uniform(-1.2, 1.2)
        d = V(math.sin(a), math.cos(1.19), math.cos(a) * math.sin(1.19)).normalized()
        hit = head.tree.ray_cast(centre + d * 0.4, -d)[0]
        if hit is None:
            continue
        end = hit + V(rng.uniform(-0.006, 0.006), -rng.uniform(0.001, 0.008), 0.0012)
        roots.append((hit + V(0, 0.005, -0.001), (hit + end) / 2 + d * 0.0016, end, 0.0002))
    hairs(part, roots)
    at = centre + V(0, -0.015, -0.105)
    bm = bmesh.new()
    ellipsoid(bm, at, (0.09, 0.076, 0.062))
    puff = remesh(bm, 0.004, 2)
    for v in puff.data.vertices:
        v.co += (v.co - at).normalized() * (noise.noise(v.co * 90) * 0.011)
    part.add(puff, HAIR, 1800)
    return part


def make_wrap(head):
    """A cotton head wrap with folds, a woven band and a knot behind."""
    part = Part()

    def folds(p, v):
        return 0.009 + 0.0035 * math.sin(p.y * 210 + p.x * 40) + 0.002 * math.sin(p.z * 160 - p.y * 90)

    c = head.skull

    def paint(p):
        t = (p.y - c.y) - 0.55 * (p.z - c.z)
        return (TRIM2, TRIM2, 0) if 0.012 < t < 0.027 else (WRAP, WRAP, 0)

    part.add(scalp(head, 1.12, 2.1, 1.57, folds), paint)
    bm = bmesh.new()
    ellipsoid(bm, c + V(0, 0.01, -0.115), (0.05, 0.038, 0.035))
    for s in (-1, 1):
        capsule(bm, [tuple(c + V(0.01 * s, 0.0, -0.12)), tuple(c + V(0.05 * s, -0.045, -0.112)),
                     tuple(c + V(0.062 * s, -0.09, -0.092))], [0.022, 0.016, 0.006])
    part.add(remesh(bm, 0.004, 3), WRAP, 1200)
    return part


def make_short_hair(head):
    def curls(p, v):
        return 0.0045 + noise.noise(p * 160) * 0.0042

    return Part().add(scalp(head, 1.14, 1.95, 1.4, curls), HAIR)


def make_beard(head):
    part = Part()
    low, mouth = head.chin - 0.004, head.mouth
    centre = V(0, mouth.y + 0.01, mouth.z - 0.09)

    def point(u, v):
        a = (u - 0.5) * 2.7  # ear to ear
        top = mouth.y - 0.014 + 0.046 * (abs(u - 0.5) * 2) ** 2
        y = low + (top - low) * v
        d = V(math.sin(a), (y - centre.y) / 0.09, math.cos(a)).normalized()
        hit = head.tree.ray_cast(centre + d * 0.4, -d)[0] or centre + d * 0.08
        thick = 0.0024 + noise.noise(hit * 220) * 0.0022
        if v in (0, 1) or u in (0, 1):
            thick = -0.003
        return hit + d * thick

    part.add(grid(90, 24, point, closed=False), HAIR)
    top = head.mouth_top
    pts = [on_face(head.tree, x, y, 0.001) for x, y in
           ((-0.025, top - 0.008), (-0.012, top + 0.002), (0, top + 0.001), (0.012, top + 0.002), (0.025, top - 0.008))]
    part.add(strand(pts, [0.0008, 0.0028, 0.002, 0.0028, 0.0008], 8, 22), HAIR)
    return part


# ── Body (origin at the waist) ───────────────────────────────────────────────
def arm(s):
    return [(0.135 * s, 0.262, -0.005), (0.208 * s, 0.14, 0.035), (0.185 * s, 0.062, 0.135)]


def body_mesh(female):
    bm = bmesh.new()
    wide = 0.93 if female else 1.04
    ellipsoid(bm, (0, 0.035, 0.0), (0.15, 0.085, 0.118))                # hips
    ellipsoid(bm, (0, 0.11, 0.004), (0.132 * wide, 0.09, 0.1))          # waist
    ellipsoid(bm, (0, 0.21, 0.0), (0.16 * wide, 0.1, 0.11))             # ribs
    if female:
        for s in (-1, 1):
            ellipsoid(bm, (0.052 * s, 0.19, 0.062), (0.056, 0.05, 0.05))
    capsule(bm, [(-0.14 * wide, 0.265, -0.008), (0, 0.29, -0.012), (0.14 * wide, 0.265, -0.008)], [0.05, 0.062, 0.05])
    capsule(bm, [(0, 0.3, -0.01), (0, 0.358, -0.01)], [0.066, 0.043])
    for s in (-1, 1):
        capsule(bm, arm(s), [0.054, 0.042, 0.036])
    ob = remesh(bm, 0.0045, 8)
    # soft folds in the cotton, mostly on the sleeves and at the waist
    for v in ob.data.vertices:
        p = v.co
        weight = 1.0 if abs(p.x) > 0.14 else max(0, 0.16 - p.y) * 7
        v.co += v.normal * (0.0028 * weight * math.sin(p.y * 190 + p.x * 70 + p.z * 40))
    return ob


def make_body(female):
    part = Part()
    body = body_mesh(female)
    tree = bvh(body)

    part.add(body, DRESS, 8000)

    def surface(a, y, lift):
        """A point just outside the body at angle a (0 = front) and height y."""
        out = V(math.sin(a), 0, math.cos(a))
        axis = V(0, y, -0.005)
        hit = tree.ray_cast(axis + out * 0.5, -out)[0]
        reach = (hit - axis).dot(out) if hit else 0.05
        return axis + out * (reach + lift)

    # Tibeb down the front: a border strip with diamonds on it. Men wear one narrow woven strip.
    def front(x, y, lift):
        hit = tree.ray_cast(V(x, y, 0.5), V(0, 0, -1))[0]
        return V(x, y, (hit.z if hit else 0.08) + lift)

    strips = ((-0.018, 0.018, TRIM2, 0.0016), (-0.012, 0.012, DRESS, 0.0024)) if female else ((-0.007, 0.007, TRIM, 0.0018),)
    for x0, x1, colour, lift in strips:
        part.add(grid(6, 40, lambda u, v: front(x0 + (x1 - x0) * u, 0.02 + 0.285 * v, lift), closed=False), colour)
    for i in range(10 if female else 0):
        cy = 0.035 + i * 0.028

        def diamond(u, v, cy=cy):
            p, q = u * 2 - 1, v * 2 - 1
            return front((p + q) * 0.0055, cy + (p - q) * 0.0085, 0.0034)

        part.add(grid(4, 4, diamond, closed=False), TRIM)

    # Woven cuffs.
    for s in (-1, 1):
        a, b = V(*arm(s)[1]), V(*arm(s)[2])
        d = (b - a).normalized()
        side = d.orthogonal().normalized()
        up = d.cross(side)
        for near, far, radius, colour in ((0.03, 0.006, 0.0392, TRIM), (0.008, -0.004, 0.0405, TRIM2)):
            def ring(u, v, near=near, far=far, radius=radius):
                return b - d * (near + (far - near) * v) + (side * math.cos(u * math.tau) + up * math.sin(u * math.tau)) * radius
            part.add(grid(32, 2, ring), colour)

    # Netela: a soft shawl, open at the front, falling over the upper arms with two long ends.
    gap = 0.34

    def netela_low(a):
        back = max(0, -math.cos(a))
        end = math.exp(-((abs(math.atan2(math.sin(a), math.cos(a))) - gap - 0.12) / 0.2) ** 2)
        long = 0.19 if math.sin(a) > 0 else 0.11  # one end longer than the other
        return 0.175 - 0.075 * back - long * end + 0.009 * math.sin(a * 5)

    def netela(u, v):
        a = gap + u * (math.tau - 2 * gap)
        y = 0.34 + (netela_low(a) - 0.34) * v
        ripple = math.sin(a * 13 + v * 4) * 0.006 * v + math.sin(v * 17 + a * 4) * 0.0022
        return surface(a, y, 0.016 + ripple)

    def netela_paint(p):
        rise = p.y - netela_low(math.atan2(p.x, p.z + 0.005) % math.tau)
        if rise < 0.02 or 0.028 < rise < 0.034:
            return (TRIM, TRIM, 0)
        return blend(DRESS, SKIN, 0.09)  # unbleached cotton, a shade warmer than the dress

    part.add(grid(96, 30, netela, closed=False), netela_paint)
    return part


def make_legs(female):
    """The lower half of a seated person: a lap, knees and shins under real cloth."""
    part = Part()
    bm = bmesh.new()
    ellipsoid(bm, (0, 0.505, 0.0), (0.152, 0.075, 0.122))
    for s in (-1, 1):
        if female:
            capsule(bm, [(0.075 * s, 0.502, 0.0), (0.084 * s, 0.502, 0.255)], [0.066, 0.056])
            capsule(bm, [(0.084 * s, 0.502, 0.255), (0.082 * s, 0.3, 0.305), (0.085 * s, 0.085, 0.3)], [0.058, 0.06, 0.078])
        else:
            capsule(bm, [(0.072 * s, 0.5, 0.0), (0.098 * s, 0.502, 0.265)], [0.066, 0.05])
            capsule(bm, [(0.098 * s, 0.502, 0.265), (0.104 * s, 0.3, 0.3), (0.106 * s, 0.07, 0.295)], [0.05, 0.043, 0.036])
    if female:
        # the cloth stretched between the legs, so the skirt hangs as one piece
        capsule(bm, [(0, 0.49, 0.02), (0, 0.49, 0.245)], [0.062, 0.05])
        capsule(bm, [(0, 0.47, 0.25), (0, 0.3, 0.3), (0, 0.095, 0.29)], [0.058, 0.07, 0.092])
    ob = remesh(bm, 0.0052, 10 if female else 5)
    for v in ob.data.vertices:  # folds hanging from the knees
        p = v.co
        low = max(0.0, min(1.0, (0.47 - p.y) / 0.3))
        turn = math.atan2(p.x, p.z - 0.29)
        v.co += v.normal * ((0.0075 if female else 0.0022) * low * math.sin(turn * (13 if female else 9) + p.y * 9))
    tree = bvh(ob)
    part.add(ob, DRESS if female else lambda p: blend(DRESS, WRAP, 0.3), 5200 if female else 3600)

    if female:
        # tibeb round the hem
        def hem(a, y, lift):
            out = V(math.sin(a), 0, math.cos(a))
            axis = V(0, y, 0.295)
            hit = tree.ray_cast(axis + out * 0.5, -out)[0]
            return axis + out * (((hit - axis).dot(out) if hit else 0.09) + lift)

        for y0, y1, colour, lift in ((0.062, 0.122, TRIM, 0.0028), (0.052, 0.062, TRIM2, 0.003), (0.122, 0.131, TRIM2, 0.003)):
            def band(u, v, y0=y0, y1=y1, lift=lift):
                return hem(u * math.tau, y0 + (y1 - y0) * v, lift)
            part.add(grid(96, 3, band), colour)
        for i in range(22):
            a = i / 22 * math.tau

            def jewel(u, v, a=a):
                p, q = u * 2 - 1, v * 2 - 1
                return hem(a + (p + q) * 0.075, 0.092 + (p - q) * 0.012, 0.0045)

            part.add(grid(3, 3, jewel, closed=False), TRIM2)
    else:
        tail = bmesh.new()  # the long shirt over the hips and thighs
        ellipsoid(tail, (0, 0.515, 0.02), (0.158, 0.062, 0.13))
        for s in (-1, 1):
            capsule(tail, [(0.072 * s, 0.508, 0.02), (0.085 * s, 0.508, 0.13)], [0.068, 0.062])
        part.add(remesh(tail, 0.005, 8), DRESS, 1800)

    for s in (-1, 1):  # soft leather shoes
        shoe = bmesh.new()
        x = (0.07 if female else 0.106) * s
        ellipsoid(shoe, (x, 0.033, 0.375 if female else 0.332), (0.038, 0.033, 0.064))
        part.add(remesh(shoe, 0.005, 3), HAIR, 260)
    return part


def make_hands(masks):
    """Real forearms and hands, laid in the lap with the fingers softly curled."""
    part = Part()
    human = Human(True)
    for s, side in ((-1, 'r'), (1, 'l')):
        elbow, wrist = human.centre(f'joint-{side}-elbow'), human.centre(f'joint-{side}-hand')
        if (wrist.x > 0) != (s > 0):
            side = 'l' if side == 'r' else 'r'
            elbow, wrist = human.centre(f'joint-{side}-elbow'), human.centre(f'joint-{side}-hand')
        tip = human.centre(f'joint-{side}-finger-3-4')
        axis = (tip - wrist).normalized()
        across = human.centre(f'joint-{side}-finger-5-1') - human.centre(f'joint-{side}-finger-2-1')
        across = (across - axis * across.dot(axis)).normalized()
        back = axis.cross(across).normalized()
        if back.y < 0:
            back.negate()
        k = 0.108 / (tip - wrist).length  # wrist to the last finger joint

        to = V(0.102 * s, 0.05, 0.236)
        ahead = V(-0.6 * s, -0.12, 0.8).normalized()
        up = V(0, 1, 0) - ahead * ahead.y
        up.normalize()
        right = ahead.cross(up).normalized()
        if right.dot(V(s, 0, 0)) < 0:  # the little finger lies outwards
            right.negate()
        frame = Matrix((ahead, up, right)).transposed()
        source = Matrix((axis, back, across))
        turn = frame @ source

        def move(p, turn=turn, wrist=wrist, to=to, k=k, ahead=ahead, up=up):
            q = turn @ ((p - wrist) * k)
            beyond = max(0.0, q.dot(ahead) - 0.052)
            return to + q - up * (beyond * beyond * 4.2)

        fore = (wrist - elbow).normalized()

        def keep(p, wrist=wrist, fore=fore, s=s, k=k):
            t = (p - wrist).dot(fore) * k
            off = ((p - wrist) - fore * (p - wrist).dot(fore)).length * k
            return p.x * s > 0 and -0.135 < t < 0.2 and off < 0.085

        ob, mask = refine('hand', cut(human, keep, move), masks)

        def paint(p, mask=mask):
            nail = mask(p)['fingernails']
            return blend(SKIN, NAIL, nail * 0.85) if nail > 0.05 else mottled(p)

        part.add(ob, paint, 5000)
    return part


# ── Export ───────────────────────────────────────────────────────────────────
def pack(parts):
    index, chunks, offset = {}, [], 0

    def push(data):
        nonlocal offset
        pad = (4 - len(data) % 4) % 4
        chunks.append(data + b'\0' * pad)
        at = offset
        offset += len(data) + pad
        return at

    for name, part in parts.items():
        n = len(part.pos)
        assert n <= 65535, f'{name}: {n} vertices'
        lo = [min(p[k] for p in part.pos) for k in range(3)]
        hi = [max(p[k] for p in part.pos) for k in range(3)]
        q = [round((p[k] - lo[k]) / ((hi[k] - lo[k]) or 1) * 65535) for p in part.pos for k in range(3)]
        index[name] = {
            'n': n, 'i': len(part.idx), 'min': [round(v, 4) for v in lo], 'max': [round(v, 4) for v in hi],
            'p': push(struct.pack(f'<{n * 3}H', *q)),
            'q': push(struct.pack(f'<{n * 3}b', *[round(max(-1, min(1, v[k])) * 127) for v in part.nor for k in range(3)])),
            'c': push(bytes(v for c in part.col for v in c)),
            'x': push(struct.pack(f'<{len(part.idx)}H', *part.idx)),
        }
        print(f'{name:10} {n:6} vertices {len(part.idx) // 3:6} triangles')

    head = json.dumps(index, separators=(',', ':')).encode()
    head += b' ' * ((4 - len(head) % 4) % 4)
    with open(OUT, 'wb') as f:
        f.write(struct.pack('<I', len(head)) + head + b''.join(chunks))
    print('wrote', os.path.normpath(OUT), os.path.getsize(OUT) // 1024, 'KB')


bpy.ops.wm.read_homefile(use_empty=True)
MASKS = {name: Mask(name) for name in ('lips', 'ears', 'fingernails')}
her, him = Head(True, MASKS), Head(False, MASKS)
pack({
    'headF': make_head(her), 'headM': make_head(him), 'eyesF': make_eyes(her), 'eyesM': make_eyes(him),
    'blinkF': make_blink(her), 'blinkM': make_blink(him), 'braids': make_braids(her), 'wrap': make_wrap(her),
    'hair': make_short_hair(him), 'beard': make_beard(him),
    'bodyF': make_body(True), 'bodyM': make_body(False),
    'legsF': make_legs(True), 'legsM': make_legs(False), 'hands': make_hands(MASKS),
})
