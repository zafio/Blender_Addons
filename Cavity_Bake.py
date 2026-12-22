"""
Cavity Bake  (Blender 4.5)

Bakes the Solid viewport's Cavity effect into a texture, with the viewport's
own settings (Type, Ridge, Valley, and Distance / Attenuation).

    3D View > N panel > "Cavity Bake" tab > Bake Cavity

The viewport computes cavity per screen pixel, so it changes with the view.
Here every texel is computed as if you were looking straight at it, so the
result doesn't depend on the view:

    * World:  Blender's formula, on a disc of "Distance" radius around the
              texel. Ray casts against the mesh replace the depth buffer.
    * Screen: Blender's formula compares the normals of neighbouring screen
              pixels. Here it compares them "Line Width" texels away, walking
              over the surface (so it also crosses UV seams).

Output modes:
    * Overlay:  grey 0.5 = no change, darker = valleys, lighter = ridges.
                Exact viewport look: Base Color x texture x 2 (linear).
    * Multiply: white = no change, valleys only.
    * Masks:    R = ridges, G = valleys, for shaders.
"""

bl_info = {
    "name": "Cavity Bake",
    "author": "Zafio",
    "version": (1, 0, 0),
    "blender": (4, 5, 0),
    "location": "3D View > Sidebar > Cavity Bake",
    "description": "Bakes the viewport's Cavity (World, Screen or Both) into a texture, "
                   "with the viewport's own settings",
    "category": "Paint",
}

import math
import time

import bpy
import numpy as np
from bpy.props import (BoolProperty, EnumProperty, FloatProperty, IntProperty,
                       PointerProperty)

IMAGE_TAG = "cavity_bake"           # marks the images this add-on may overwrite
RAYS_PER_CHUNK = 2_000_000
CURVATURE_DIRS = 16                 # per texel


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def _dot(a, b):
    return np.einsum('ij,ij->i', a, b)


def _normalized(v):
    length = np.sqrt(_dot(v, v))
    return v / np.maximum(length, 1e-20)[:, None]


def _tangents(n):
    """Any two axes perpendicular to each normal."""
    ref = np.zeros_like(n)
    use_x = np.abs(n[:, 0]) < 0.9
    ref[use_x, 0] = 1.0
    ref[~use_x, 1] = 1.0
    t = _normalized(np.cross(ref, n))
    return t, np.cross(n, t)


def _read(collection, name, count, width, dtype=np.float32):
    data = np.empty(count * width, dtype=dtype)
    collection.foreach_get(name, data)
    return data.reshape(count, width) if width > 1 else data


# --------------------------------------------------------------------------
# Meshes
# --------------------------------------------------------------------------

class Triangles:
    """World space triangles: corners (T,3,3), corner normals (T,3,3), UVs (T,3,2)."""

    def __init__(self, co, normals, uv=None):
        self.co = co
        self.normals = normals
        self.uv = uv

    @classmethod
    def from_mesh(cls, mesh, matrix, need_uv):
        mesh.calc_loop_triangles()
        count = len(mesh.loop_triangles)
        if not count:
            return None
        loops = _read(mesh.loop_triangles, "loops", count, 3, np.int32)
        verts = _read(mesh.loop_triangles, "vertices", count, 3, np.int32)
        co = _read(mesh.vertices, "co", len(mesh.vertices), 3)
        normals = _read(mesh.corner_normals, "vector", len(mesh.loops), 3)

        m = np.array(matrix, dtype=np.float64)
        rot = m[:3, :3]
        co = (co @ rot.T + m[:3, 3]).astype(np.float32)
        det = np.linalg.det(rot)
        if abs(det) > 1e-20:
            normals = normals @ np.linalg.inv(rot)      # = inverse transpose
        normals = _normalized(normals).astype(np.float32)
        if det < 0.0:                                   # mirrored: keep faces outward
            loops = loops[:, ::-1]
            verts = verts[:, ::-1]

        uv = None
        if need_uv:
            uv = _read(mesh.uv_layers.active.uv, "vector", len(mesh.loops), 2)[loops]
        return cls(co[verts], normals[loops], uv)

    @classmethod
    def joined(cls, parts):
        return cls(np.concatenate([p.co for p in parts]),
                   np.concatenate([p.normals for p in parts]))


def object_triangles(obj, depsgraph, matrix=None, need_uv=False):
    """The object as the viewport shows it (modifiers, pose), or None."""
    if obj.mode == 'EDIT':
        obj.update_from_editmode()
    evaluated = obj.evaluated_get(depsgraph)
    try:
        mesh = evaluated.to_mesh()
    except RuntimeError:
        return None
    try:
        if mesh is None or (need_uv and not mesh.uv_layers.active):
            return None
        return Triangles.from_mesh(mesh, matrix or evaluated.matrix_world, need_uv)
    finally:
        evaluated.to_mesh_clear()


def visible_triangles(context, depsgraph):
    """Everything visible in the scene that has faces, instances included."""
    parts = []
    space = context.space_data if context.area and context.area.type == 'VIEW_3D' else None
    for inst in depsgraph.object_instances:
        obj = inst.object
        if obj.type not in {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'} or not inst.show_self:
            continue
        original = inst.parent.original if inst.is_instance else obj.original
        if not original.visible_get(viewport=space) or original.display_type in {'WIRE', 'BOUNDS'}:
            continue
        matrix = inst.matrix_world.copy()
        mesh = obj.to_mesh()
        if mesh is not None:
            tris = Triangles.from_mesh(mesh, matrix, False)
            if tris:
                parts.append(tris)
        obj.to_mesh_clear()
    return parts


# --------------------------------------------------------------------------
# Ray casting (Geometry Nodes' Raycast: multithreaded, unlike mathutils' BVH)
# --------------------------------------------------------------------------

class RayCaster:
    """Runs a Raycast node in a temporary scene, away from the user's own."""

    def __init__(self):
        self.scene = bpy.data.scenes.new("CavityBakeTemp")
        self.group = bpy.data.node_groups.new("CavityBakeTemp", 'GeometryNodeTree')
        self.rays = bpy.data.objects.new("CavityBakeRays", bpy.data.meshes.new("CavityBakeRays"))
        self.scene.collection.objects.link(self.rays)
        self.targets = []
        self._build_nodes()
        modifier = self.rays.modifiers.new("Rays", 'NODES')
        modifier.node_group = self.group

    def _build_nodes(self):
        group = self.group
        nodes, links = group.nodes, group.links
        group.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
        group.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')

        def attribute(name, data_type):
            node = nodes.new('GeometryNodeInputNamedAttribute')
            node.data_type = data_type
            node.inputs["Name"].default_value = name
            return next(s for s in node.outputs if s.enabled and s.name == "Attribute")

        self.info = nodes.new('GeometryNodeObjectInfo')
        self.info.transform_space = 'ORIGINAL'
        cast = nodes.new('GeometryNodeRaycast')
        cast.data_type = 'FLOAT_VECTOR'
        cast.mapping = 'INTERPOLATED'
        links.new(self.info.outputs["Geometry"], cast.inputs["Target Geometry"])
        links.new(attribute("smooth_normal", 'FLOAT_VECTOR'),
                  next(s for s in cast.inputs if s.enabled and s.name == "Attribute"))
        links.new(attribute("ray_dir", 'FLOAT_VECTOR'), cast.inputs["Ray Direction"])
        links.new(attribute("ray_len", 'FLOAT'), cast.inputs["Ray Length"])

        geometry = nodes.new('NodeGroupInput').outputs[0]
        smooth = next(s for s in cast.outputs if s.enabled and s.name == "Attribute")
        for name, data_type, socket in (
                ("hit", 'BOOLEAN', cast.outputs["Is Hit"]),
                ("hit_dist", 'FLOAT', cast.outputs["Hit Distance"]),
                ("hit_face", 'FLOAT_VECTOR', cast.outputs["Hit Normal"]),
                ("hit_smooth", 'FLOAT_VECTOR', smooth)):
            store = nodes.new('GeometryNodeStoreNamedAttribute')
            store.data_type = data_type
            store.domain = 'POINT'
            store.inputs["Name"].default_value = name
            links.new(geometry, store.inputs["Geometry"])
            links.new(socket, next(s for s in store.inputs if s.enabled and s.name == "Value"))
            geometry = store.outputs["Geometry"]
        links.new(geometry, nodes.new('NodeGroupOutput').inputs[0])

    def add_target(self, tris):
        count = len(tris.co)
        mesh = bpy.data.meshes.new("CavityBakeTarget")
        mesh.vertices.add(count * 3)
        mesh.vertices.foreach_set("co", tris.co.ravel())
        mesh.loops.add(count * 3)
        mesh.loops.foreach_set("vertex_index", np.arange(count * 3, dtype=np.int32))
        mesh.polygons.add(count)
        mesh.polygons.foreach_set("loop_start", np.arange(0, count * 3, 3, dtype=np.int32))
        attr = mesh.attributes.new("smooth_normal", 'FLOAT_VECTOR', 'CORNER')
        attr.data.foreach_set("vector", tris.normals.ravel())
        mesh.update(calc_edges=True)
        obj = bpy.data.objects.new("CavityBakeTarget", mesh)
        self.targets.append(obj)
        return obj

    def cast(self, target, origin, direction, length):
        """Returns hit (bool), distance, face normal, smooth normal per ray."""
        count = len(origin)
        if not count:
            empty = np.empty((0, 3), np.float32)
            return np.empty(0, bool), np.empty(0, np.float32), empty, empty
        old = self.rays.data
        mesh = bpy.data.meshes.new("CavityBakeRays")
        mesh.vertices.add(count)
        mesh.vertices.foreach_set("co", origin.astype(np.float32).ravel())
        mesh.attributes.new("ray_dir", 'FLOAT_VECTOR', 'POINT').data.foreach_set(
            "vector", direction.astype(np.float32).ravel())
        mesh.attributes.new("ray_len", 'FLOAT', 'POINT').data.foreach_set(
            "value", np.broadcast_to(length, count).astype(np.float32))
        self.rays.data = mesh
        bpy.data.meshes.remove(old)
        if self.info.inputs["Object"].default_value != target:
            self.info.inputs["Object"].default_value = target

        view_layer = self.scene.view_layers[0]
        view_layer.update()
        attrs = self.rays.evaluated_get(view_layer.depsgraph).data.attributes
        if "hit" not in attrs:
            raise RuntimeError("the ray cast gave no result")
        return (_read(attrs["hit"].data, "value", count, 1, bool),
                _read(attrs["hit_dist"].data, "value", count, 1),
                _read(attrs["hit_face"].data, "vector", count, 3),
                _read(attrs["hit_smooth"].data, "vector", count, 3))

    def free(self):
        for obj in [self.rays] + self.targets:
            mesh = obj.data
            bpy.data.objects.remove(obj)
            bpy.data.meshes.remove(mesh)
        bpy.data.node_groups.remove(self.group)
        bpy.data.scenes.remove(self.scene)


# --------------------------------------------------------------------------
# UV rasterizer
# --------------------------------------------------------------------------

def rasterize(uv, width, height):
    """Which triangle covers each pixel center. Returns pixel index, triangle
    index and barycentric weights of the covered pixels."""
    p = uv.astype(np.float64) * (width, height) - 0.5       # pixel centers at integers
    owner = np.full(width * height, -1, dtype=np.int32)
    weights = np.zeros((width * height, 3), dtype=np.float32)

    lo = np.ceil(np.nan_to_num(p.min(axis=1)) - 1e-4)
    hi = np.floor(np.nan_to_num(p.max(axis=1)) + 1e-4)
    limit = np.array((width - 1, height - 1))
    lo = np.clip(lo, 0, limit + 1).astype(np.int64)
    hi = np.clip(hi, -1, limit).astype(np.int64)
    size = np.maximum(hi - lo + 1, 0)
    e1, e2 = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    area = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
    counts = size[:, 0] * size[:, 1]
    tris = np.nonzero((counts > 0) & (np.abs(area) > 1e-12))[0]
    if not len(tris):
        return np.empty(0, np.int64), np.empty(0, np.int32), weights[:0]

    # All (triangle, pixel of its bounding box) pairs, a few million at a time.
    chunk_id = np.cumsum(counts[tris]) // 4_000_000
    for part in np.split(tris, np.nonzero(np.diff(chunk_id))[0] + 1):
        n = counts[part]
        t = np.repeat(part, n)
        local = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
        x = lo[t, 0] + local % size[t, 0]
        y = lo[t, 1] + local // size[t, 0]
        dx, dy = x - p[t, 0, 0], y - p[t, 0, 1]
        b1 = (dx * e2[t, 1] - dy * e2[t, 0]) / area[t]
        b2 = (dy * e1[t, 0] - dx * e1[t, 1]) / area[t]
        b0 = 1.0 - b1 - b2
        inside = (b0 >= -1e-5) & (b1 >= -1e-5) & (b2 >= -1e-5)
        index = y[inside] * width + x[inside]
        owner[index] = t[inside]
        # Through "owner", so both arrays agree where triangles overlap.
        keep = owner[index] == t[inside]
        weights[index[keep]] = np.stack((b0, b1, b2), axis=1)[inside][keep]

    pixels = np.nonzero(owner >= 0)[0]
    return pixels, owner[pixels], np.clip(weights[pixels], 0.0, 1.0)


def dilate(values, mask, steps):
    """Extends the covered pixels outwards (bake margin)."""
    height, width = mask.shape
    for _ in range(steps):
        if mask.all():
            break
        total = np.zeros_like(values)
        count = np.zeros((height, width), np.float32)
        filled = np.where(mask[..., None], values, 0.0)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dx == dy == 0:
                    continue
                dst = (slice(max(dy, 0), height + min(dy, 0)),
                       slice(max(dx, 0), width + min(dx, 0)))
                src = (slice(max(-dy, 0), height + min(-dy, 0)),
                       slice(max(-dx, 0), width + min(-dx, 0)))
                total[dst] += filled[src]
                count[dst] += mask[src]
        grow = ~mask & (count > 0)
        values[grow] = total[grow] / count[grow][:, None]
        mask = mask | grow
    return values


# --------------------------------------------------------------------------
# The two cavity effects (ported from Blender 4.5's Workbench shaders)
# --------------------------------------------------------------------------

def world_cavity(caster, target, pos, face_n, smooth_n, opts, rng):
    """workbench_cavity_lib.glsl, seen from straight above each point.
    Returns the valley and ridge amounts."""
    count, samples, dist = len(pos), opts.samples, opts.distance
    tan, bitan = _tangents(face_n)
    # Same disc as Blender: even in radius, so denser near the center.
    i = np.arange(samples)
    radius = (i[None, :] + rng.random((count, 1))) / samples * dist
    angle = i[None, :] * (math.pi * (3.0 - math.sqrt(5.0))) + rng.random((count, 1)) * math.tau
    offset = ((np.cos(angle) * radius)[..., None] * tan[:, None]
              + (np.sin(angle) * radius)[..., None] * bitan[:, None]).reshape(-1, 3)

    ray_n = np.repeat(face_n, samples, axis=0)
    origin = np.repeat(pos, samples, axis=0) + offset + ray_n * dist
    hit, hit_dist, hit_face, _ = caster.cast(target, origin, -ray_n, dist * 2.0)
    # Height of the surface over the texel's plane. Nothing there: Blender
    # pretends there is something "distance" below, which gives the edges.
    level = np.where(hit, dist - hit_dist, -dist)
    # Started inside something taller than that, or behind a wall: the first
    # face met is seen from its back, going down or towards the texel.
    behind = hit & (_dot(hit_face, ray_n) < 0.0)
    rest = np.nonzero(~behind)[0]
    back = np.repeat(pos, samples, axis=0)[rest] - origin[rest]
    back_len = np.sqrt(_dot(back, back))
    back /= back_len[:, None]
    hit, _, hit_face, _ = caster.cast(target, origin[rest], back, back_len * 0.999)
    behind[rest[hit & (_dot(hit_face, back) > 0.0)]] = True
    level[behind] = dist

    vec = offset + ray_n * level[:, None]
    length = np.maximum(np.sqrt(_dot(vec, vec)), 1e-12)
    valley = _dot(vec, np.repeat(smooth_n, samples, axis=0))
    bias = 0.05 * length + 0.0001
    atten = 1.0 / (length * (1.0 + length * length * opts.attenuation))
    valleys = np.where(valley > -bias, valley * atten, 0.0).reshape(count, samples).mean(axis=1)
    ridges = np.where(-valley > bias, -valley * atten, 0.0).reshape(count, samples).mean(axis=1)
    return np.clip(valleys * opts.world_valley, 0.0, 1.0), ridges * opts.world_ridge


def _soft_clamp(curvature, control):
    return np.where(curvature < 0.5 / control,
                    curvature * (1.0 - curvature * control), 0.25 / control)


def screen_cavity(caster, target, pos, face_n, step, opts, rng):
    """workbench_curvature_lib.glsl with the neighbour pixels replaced by
    points "step" away on the surface. Returns the signed curvature."""
    count, dirs = len(pos), opts.directions
    tan, bitan = _tangents(face_n)
    angle = (np.arange(dirs)[None, :] + rng.random((count, 1))) * (math.tau / dirs)
    d = (np.cos(angle)[..., None] * tan[:, None]
         + np.sin(angle)[..., None] * bitan[:, None]).reshape(-1, 3)
    up = np.repeat(face_n, dirs, axis=0)
    base = np.repeat(pos, dirs, axis=0)
    size = np.repeat(step, dirs)[:, None]
    lift = size * 0.01
    found = np.zeros((count * dirs, 3), np.float32)
    todo = np.arange(count * dirs)

    # 1: along the surface: something rises in front (valley).
    # 2: down from the neighbour point: flat or gently bending surface.
    # 3: back from below the neighbour point: the far side of a sharp edge.
    for origin, direction, reach in (
            (base + up * lift, d, size),
            (base + d * size + up * lift, -up, size),
            (base + d * size - up * size * 0.5, -d, size)):
        hit, _, hit_face, hit_smooth = caster.cast(
            target, origin[todo], direction[todo], reach[todo, 0])
        good = hit & (_dot(hit_face, direction[todo]) < 0.0)
        found[todo[good]] = hit_smooth[good]
        todo = todo[~good]

    # Blender sums 4 neighbours (up - down, right - left).
    diff = _dot(_normalized(found), d).reshape(count, dirs).sum(axis=1) * (4.0 / dirs)
    ridge = 0.5 / max(opts.screen_ridge ** 2, 1e-4)
    valley = 0.7 / max(opts.screen_valley ** 2, 1e-4)
    return np.where(diff < 0.0, -2.0 * _soft_clamp(-diff, valley), 2.0 * _soft_clamp(diff, ridge))


# --------------------------------------------------------------------------
# Bake
# --------------------------------------------------------------------------

class Options:
    def __init__(self, scene, shading):
        s = scene.cavity_bake
        self.width, self.height = s.width, s.height
        self.oversample = int(s.antialiasing)
        # Both are per texel: anti-aliasing spreads them over its points.
        points = self.oversample ** 2
        self.samples = max(math.ceil(s.samples / points), 4)
        self.directions = max(CURVATURE_DIRS // points, 4)
        self.line_width = s.line_width
        self.margin = s.margin
        self.output = s.output
        self.world = shading.cavity_type in {'WORLD', 'BOTH'}
        self.screen = shading.cavity_type in {'SCREEN', 'BOTH'}
        self.world_ridge = shading.cavity_ridge_factor
        self.world_valley = shading.cavity_valley_factor
        self.screen_ridge = shading.curvature_ridge_factor
        self.screen_valley = shading.curvature_valley_factor
        self.distance = max(scene.display.matcap_ssao_distance, 1e-5)
        self.attenuation = scene.display.matcap_ssao_attenuation


def bake_triangles(caster, tris, world_target, self_target, opts, progress):
    """Cavity of one object: covered pixels (oversampled grid) and, for each,
    the factor of the ridges (>= 1) and of the valleys (<= 1)."""
    ss = opts.oversample
    pixels, owner, w = rasterize(tris.uv, opts.width * ss, opts.height * ss)
    ridges = np.ones(len(pixels), np.float32)
    valleys = np.ones(len(pixels), np.float32)
    if not len(pixels):
        return pixels, ridges, valleys

    e1, e2 = tris.co[:, 1] - tris.co[:, 0], tris.co[:, 2] - tris.co[:, 0]
    cross = np.cross(e1, e2).astype(np.float64)
    area = np.sqrt(_dot(cross, cross))
    face_normals = _normalized(cross)
    # World size of a texel of the final image, per triangle.
    uv = tris.uv.astype(np.float64) * (opts.width, opts.height)
    u1, u2 = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    uv_area = np.abs(u1[:, 0] * u2[:, 1] - u1[:, 1] * u2[:, 0])
    texel = np.sqrt(area / np.maximum(uv_area, 1e-12))

    rng = np.random.default_rng(0)
    per_point = max(opts.samples if opts.world else 1, opts.directions if opts.screen else 1)
    step = max(RAYS_PER_CHUNK // per_point, 1)
    for start in range(0, len(pixels), step):
        part = slice(start, start + step)
        t, weights = owner[part], w[part].astype(np.float64)
        pos = np.einsum('ij,ijk->ik', weights, tris.co[t])
        face_n = face_normals[t]
        smooth_n = _normalized(np.einsum('ij,ijk->ik', weights, tris.normals[t]))
        if opts.world:
            valley, ridge = world_cavity(caster, world_target, pos, face_n, smooth_n, opts, rng)
            valleys[part] *= 1.0 - valley
            ridges[part] *= 1.0 + ridge
        if opts.screen:
            curvature = screen_cavity(caster, self_target, pos, face_n,
                                      np.maximum(texel[t] * opts.line_width, 1e-7), opts, rng)
            valleys[part] *= 1.0 + np.minimum(curvature, 0.0)
            ridges[part] *= 1.0 + np.maximum(curvature, 0.0)
        progress(min(start + step, len(pixels)) / len(pixels))
    return pixels, ridges, valleys


def compose(results, opts):
    """Results of the objects sharing an image -> RGBA pixels, bottom row first."""
    ss, width, height = opts.oversample, opts.width, opts.height
    total = np.zeros((height * ss * width * ss, 2), np.float32)
    mask = np.zeros(height * ss * width * ss, np.float32)
    for pixels, ridges, valleys in results:
        total[pixels, 0] = ridges
        total[pixels, 1] = np.maximum(valleys, 0.0)
        mask[pixels] = 1.0
    if ss > 1:
        total = total.reshape(height, ss, width, ss, 2).sum(axis=(1, 3))
        mask = mask.reshape(height, ss, width, ss).sum(axis=(1, 3))
    total = total.reshape(height, width, 2)
    mask = mask.reshape(height, width)
    covered = mask > 0
    values = np.ones((height, width, 2), np.float32)
    values[covered] = total[covered] / mask[covered][:, None]
    values = dilate(values, covered, opts.margin)

    ridges, valleys = values[..., 0], values[..., 1]
    rgba = np.zeros((height, width, 4), np.float32)
    rgba[..., 3] = 1.0
    if opts.output == 'OVERLAY':
        rgba[..., :3] = (ridges * valleys * 0.5)[..., None]
    elif opts.output == 'MULTIPLY':
        rgba[..., :3] = valleys[..., None]
    else:
        rgba[..., 0] = ridges - 1.0
        rgba[..., 1] = 1.0 - valleys
    return np.clip(rgba, 0.0, 1.0)


def write_image(name, rgba):
    """Puts the pixels in the image of an earlier bake, or in a new one.
    Never touches an image this add-on didn't make."""
    height, width = rgba.shape[:2]
    image = next((i for i in bpy.data.images
                  if i.get(IMAGE_TAG) == name and not i.library), None)
    if image is None:
        image = bpy.data.images.new(name, width, height, alpha=False)
        image[IMAGE_TAG] = name
        try:
            image.colorspace_settings.name = 'Non-Color'
        except TypeError:       # custom color management without it
            pass
    elif tuple(image.size) != (width, height):
        image.scale(width, height)
    image.pixels.foreach_set(rgba.ravel())
    image.update()
    if not image.filepath_raw or image.packed_file:
        image.pack()            # or it'd be lost with the session
    return image


def show_image(context, image):
    """Shows it in the Image Editors that are empty or already had a cavity bake,
    or else in the first one that isn't pinned."""
    spaces = [area.spaces.active for window in context.window_manager.windows
              for area in window.screen.areas if area.type == 'IMAGE_EDITOR']
    chosen = [s for s in spaces if s.image is None or IMAGE_TAG in s.image]
    if not chosen:
        chosen = [s for s in spaces if not s.use_image_pin][:1]
    for space in chosen:
        pin = space.use_image_pin
        space.image = image
        space.use_image_pin = pin       # assigning an image pins it in UV Editors


def find_shading(context):
    if context.area and context.area.type == 'VIEW_3D':
        return context.space_data.shading
    for area in (context.screen.areas if context.screen else ()):
        if area.type == 'VIEW_3D':
            return area.spaces.active.shading
    return context.scene.display.shading


def bake_objects(context):
    objects = [o for o in context.selected_objects if o.type == 'MESH']
    active = context.active_object
    if active and active.type == 'MESH' and active not in objects and (
            not objects or active.mode != 'OBJECT'):
        objects.append(active)
    return objects


class CAVITYBAKE_OT_bake(bpy.types.Operator):
    bl_idname = "object.cavity_bake"
    bl_label = "Bake Cavity"
    bl_description = ("Bake the viewport's Cavity of the selected objects into a texture "
                      "(active UV map, modifiers and pose included)")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if not bake_objects(context):
            cls.poll_message_set("Select a mesh object")
            return False
        return True

    def execute(self, context):
        started = time.perf_counter()
        settings = context.scene.cavity_bake
        opts = Options(context.scene, find_shading(context))
        objects = bake_objects(context)
        for obj in objects:
            if obj.mode == 'EDIT':
                obj.update_from_editmode()
        depsgraph = context.evaluated_depsgraph_get()

        todo, skipped = [], []
        for obj in objects:
            tris = object_triangles(obj, depsgraph, need_uv=True)
            if tris:
                todo.append((obj.name, tris))
            else:
                skipped.append(obj.name)
        if not todo:
            self.report({'ERROR'}, "Nothing to bake: no faces or no UV map in " + ", ".join(skipped))
            return {'CANCELLED'}
        others = visible_triangles(context, depsgraph) if settings.use_others and opts.world else []

        wm = context.window_manager
        wm.progress_begin(0, 100)
        caster = RayCaster()
        results = []
        try:
            shared = caster.add_target(Triangles.joined(others)) if others else None
            for index, (_name, tris) in enumerate(todo):
                target = caster.add_target(tris)
                results.append(bake_triangles(
                    caster, tris, shared or target, target, opts,
                    lambda f, i=index: wm.progress_update((i + f) / len(todo) * 100)))
        finally:
            caster.free()
            wm.progress_end()

        empty = [name for (name, _), r in zip(todo, results) if not len(r[0])]
        if len(empty) == len(todo):
            self.report({'ERROR'}, "The UVs are outside the texture (0 to 1)")
            return {'CANCELLED'}
        if settings.one_image:
            active = context.active_object
            names = [name for name, _ in todo]
            name = active.name if active and active.name in names else names[0]
            groups = [(name, results)]
        else:
            groups = [(name, [r]) for (name, _), r in zip(todo, results) if len(r[0])]
        images = [write_image(name + "_cavity", compose(group, opts)) for name, group in groups]
        show_image(context, images[0])

        message = "Baked %s in %.1f s" % (", ".join(i.name for i in images),
                                          time.perf_counter() - started)
        if skipped:
            message += ". Skipped (no faces or UV map): " + ", ".join(skipped)
        if empty:
            message += ". UVs outside the texture: " + ", ".join(empty)
        self.report({'WARNING'} if skipped or empty else {'INFO'}, message)
        return {'FINISHED'}


# --------------------------------------------------------------------------
# Settings and panel
# --------------------------------------------------------------------------

class CavityBakeSettings(bpy.types.PropertyGroup):
    width: IntProperty(name="Width", default=256, min=1, max=8192, subtype='PIXEL')
    height: IntProperty(name="Height", default=256, min=1, max=8192, subtype='PIXEL')
    antialiasing: EnumProperty(
        name="Anti-Aliasing",
        description="Compute several points per texel and average them",
        items=(('1', "Off", "One point per texel: crisp, for pixel art"),
               ('2', "2x", "4 points per texel: smoother lines"),
               ('4', "4x", "16 points per texel: smoothest, more memory")),
        default='2')
    samples: IntProperty(
        name="Samples", default=64, min=4, max=4096,
        description="World space: rays per texel. More = less noise, slower")
    line_width: FloatProperty(
        name="Line Width", default=1.0, min=0.1, soft_max=8.0, max=64.0, step=10, precision=1,
        description="Screen space: thickness of the edge lines, in texels")
    margin: IntProperty(
        name="Margin", default=8, min=0, max=64, subtype='PIXEL',
        description="How far the bake extends past the UV islands")
    output: EnumProperty(
        name="Output",
        items=(('OVERLAY', "Overlay",
                "Ridges and valleys around 50% grey. Use it with Overlay, or for the exact "
                "viewport look multiply the color by the texture x 2"),
               ('MULTIPLY', "Multiply", "Valleys only, on white, to use with Multiply"),
               ('MASKS', "Masks", "Ridges in red, valleys in green, on black")),
        default='OVERLAY')
    one_image: BoolProperty(
        name="One Image for All", default=False,
        description="Bake all the selected objects into the same texture (their UVs share it)")
    use_others: BoolProperty(
        name="Other Objects Count", default=False,
        description="World space: the other visible objects also make cavities, as in the viewport")


class CAVITYBAKE_PT_panel(bpy.types.Panel):
    bl_label = "Cavity Bake"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Cavity Bake"

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        settings = context.scene.cavity_bake
        shading = context.space_data.shading
        display = context.scene.display
        world = shading.cavity_type in {'WORLD', 'BOTH'}
        screen = shading.cavity_type in {'SCREEN', 'BOTH'}

        box = layout.box()
        box.prop(shading, "show_cavity", text="Viewport Cavity")
        box.prop(shading, "cavity_type", text="Type")
        if world:
            col = box.column(align=True)
            col.prop(shading, "cavity_ridge_factor", text="World Ridge")
            col.prop(shading, "cavity_valley_factor", text="Valley")
            col.prop(display, "matcap_ssao_distance", text="Distance")
            col.prop(display, "matcap_ssao_attenuation", text="Attenuation")
        if screen:
            col = box.column(align=True)
            col.prop(shading, "curvature_ridge_factor", text="Screen Ridge")
            col.prop(shading, "curvature_valley_factor", text="Valley")

        col = layout.column(align=True)
        col.prop(settings, "width")
        col.prop(settings, "height")
        layout.prop(settings, "output")
        col = layout.column(align=True)
        if world:
            col.prop(settings, "samples")
        if screen:
            col.prop(settings, "line_width")
        col.prop(settings, "margin")
        layout.row().prop(settings, "antialiasing", expand=True)
        col = layout.column()
        if world:
            col.prop(settings, "use_others")
        if len(bake_objects(context)) > 1:
            col.prop(settings, "one_image")
        row = layout.row()
        row.scale_y = 1.5
        row.operator("object.cavity_bake", icon='RENDER_STILL')


classes = (CavityBakeSettings, CAVITYBAKE_OT_bake, CAVITYBAKE_PT_panel)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.cavity_bake = PointerProperty(type=CavityBakeSettings)


def unregister():
    del bpy.types.Scene.cavity_bake
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
