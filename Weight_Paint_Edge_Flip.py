bl_info = {
    "name": "Weight Paint Edge Flip",
    "author": "Zafio",
    "version": (1, 0, 0),
    "blender": (4, 5, 0),
    "location": "3D View > Weight Paint: Ctrl+Alt+F",
    "description": "Flips the triangle edge below the cursor without leaving Weight Paint. "
                   "Over a quad or n-gon, triangulates that face instead",
    "category": "Paint",
}

import bpy
import bmesh
from bpy_extras import view3d_utils
from mathutils import Vector
from mathutils.bvhtree import BVHTree


# Modifiers that make new geometry: they are switched off for a moment while looking for
# the face below the cursor, so the posed mesh has the same faces as the original.
GENERATIVE = {
    'ARRAY', 'BEVEL', 'BOOLEAN', 'BUILD', 'DECIMATE', 'EDGE_SPLIT', 'EXPLODE', 'FLUID',
    'MASK', 'MIRROR', 'MULTIRES', 'NODES', 'OCEAN', 'PARTICLE_INSTANCE', 'REMESH', 'SCREW',
    'SKIN', 'SOLIDIFY', 'SUBSURF', 'TRIANGULATE', 'VOLUME_TO_MESH', 'WELD', 'WIREFRAME',
}

STILL_RADIUS = 4    # pixels the mouse may move and still count as "the same spot"
UV_EPSILON = 1e-5

# Last quad worked on, so pressing again on the same spot flips that same diagonal back
# (after a flip, another edge may be the closest one to the cursor).
_last = {"mesh": None, "mouse": None, "view": None, "verts": None}


###############   PICKING
def _same_topology(a, b):
    return (len(a.vertices) == len(b.vertices) and len(a.edges) == len(b.edges)
            and len(a.polygons) == len(b.polygons) and len(a.loops) == len(b.loops))


def _ray(context, mouse, matrix):
    """Mouse ray in the space of `matrix`: (origin, direction)."""
    region, rv3d = context.region, context.region_data
    inv = matrix.inverted_safe()
    origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, mouse)
    direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, mouse)
    return inv @ origin, (inv.to_3x3() @ direction).normalized()


def _pick_on(context, obj, mouse):
    """Pick on the object as evaluated right now: None if its faces aren't the original's,
    else (face index or -1, posed vertex positions, world matrix, triangles of the face)."""
    eval_obj = obj.evaluated_get(context.evaluated_depsgraph_get())
    mesh = eval_obj.data
    if not _same_topology(mesh, obj.data):
        return None
    matrix = eval_obj.matrix_world.copy()
    coords = [v.co.copy() for v in mesh.vertices]
    # faces hidden with the paint mask can't be picked
    shown = [p for p in obj.data.polygons if not p.hide]
    tree = BVHTree.FromPolygons(coords, [tuple(p.vertices) for p in shown])
    hit = tree.ray_cast(*_ray(context, mouse, matrix))[2]
    if hit is None:
        return -1, coords, matrix, []
    index = shown[hit].index
    tris = [tuple(t.vertices) for t in mesh.loop_triangles if t.polygon_index == index]
    return index, coords, matrix, tris


def pick_face(context, obj, mouse):
    picked = _pick_on(context, obj, mouse)
    if picked is not None:
        return picked
    switched = [m for m in obj.modifiers if m.type in GENERATIVE and m.show_viewport]
    try:
        for m in switched:
            m.show_viewport = False
        return _pick_on(context, obj, mouse)
    finally:
        for m in switched:
            m.show_viewport = True


def _screen_distance(context, mouse, matrix, a, b):
    """Pixels from the mouse to the segment a-b."""
    region, rv3d = context.region, context.region_data
    p = view3d_utils.location_3d_to_region_2d(region, rv3d, matrix @ a)
    q = view3d_utils.location_3d_to_region_2d(region, rv3d, matrix @ b)
    if p is None or q is None:
        return float("inf")
    d = q - p
    t = max(0.0, min(1.0, (mouse - p).dot(d) / d.length_squared)) if d.length_squared else 0.0
    return (mouse - (p + d * t)).length


###############   MESH
def is_flippable(edge):
    """An edge between two triangles."""
    return (len(edge.link_faces) == 2 and edge.is_contiguous
            and all(len(f.verts) == 3 for f in edge.link_faces))


def _opposite(edge):
    return [next(v for v in f.verts if v not in edge.verts) for f in edge.link_faces]


def flip_problem(bm, edge):
    """Why flipping the edge would break something, or None."""
    f, g = edge.link_faces
    c, d = _opposite(edge)
    if c == d or bm.edges.get((c, d)) is not None:
        return "Can't flip: there's already an edge on the other diagonal"
    if f.material_index != g.material_index:
        return "Can't flip: the edge separates two materials"
    for layer in bm.loops.layers.uv.values():
        for v in edge.verts:
            uvs = [loop[layer].uv for loop in v.link_loops if loop.face in (f, g)]
            if (uvs[0] - uvs[1]).length > UV_EPSILON:
                return "Can't flip: the edge is a UV seam, the texture would break"
    # the new triangles must face the same way as the old ones
    a, b = next((lp.vert, lp.link_loop_next.vert) for lp in f.loops if lp.edge == edge)
    old = ((b.co - a.co).cross(c.co - a.co).normalized()
           + (a.co - b.co).cross(d.co - b.co).normalized())
    new1 = (d.co - a.co).cross(c.co - a.co)
    new2 = (c.co - b.co).cross(d.co - b.co)
    if old.length_squared > 1e-12 and (new1.dot(old) <= 0 or new2.dot(old) <= 0):
        return "Can't flip: the two triangles don't make a convex quad"
    return None


def triangulate(bm, face, tris):
    """Cuts the face. A quad gets the diagonal Blender was already drawing (from `tris`),
    so its shape doesn't change. Returns the quad's vertices, None for an n-gon."""
    if len(face.verts) == 4:
        verts = list(face.verts)
        drawn = set(tris[0]) if tris else set()
        pair = next(((verts[i], verts[i + 2]) for i in range(2)
                     if verts[i].index in drawn and verts[i + 2].index in drawn),
                    (verts[0], verts[2]))
        if bm.edges.get(pair) is None:
            bmesh.utils.face_split(face, *pair)
            return [v.index for v in verts]
    bmesh.ops.triangulate(bm, faces=[face], quad_method='BEAUTY', ngon_method='BEAUTY')
    return None


def read_custom_normals(mesh):
    """Corner normals by (face vertices, vertex), None if the mesh has no custom ones."""
    if not mesh.has_custom_normals:
        return None
    normals = {}
    for p in mesh.polygons:
        key = frozenset(p.vertices)
        for i in p.loop_indices:
            normals[key, mesh.loops[i].vertex_index] = mesh.corner_normals[i].vector.copy()
    return normals


def write_custom_normals(mesh, normals):
    """Puts the normals back (Blender stores them relative to the faces around, so new faces
    turn them). The new faces' corners take the normals of the faces they replace."""
    keys = {frozenset(p.vertices) for p in mesh.polygons}
    replaced = {}
    for (key, vert), normal in normals.items():
        if key not in keys:
            replaced[vert] = replaced.get(vert, Vector()) + normal
    result = [Vector() for _ in mesh.loops]
    for p in mesh.polygons:
        key = frozenset(p.vertices)
        for i in p.loop_indices:
            vert = mesh.loops[i].vertex_index
            normal = normals.get((key, vert)) or replaced.get(vert)
            if normal is not None:
                result[i] = normal.normalized()
    mesh.normals_split_custom_set(result)   # a zero vector means the automatic normal


###############   OPERATOR
class PAINT_OT_weight_paint_edge_flip(bpy.types.Operator):
    bl_idname = "paint.weight_paint_edge_flip"
    bl_label = "Flip Edge Below Cursor"
    bl_description = ("Flip the triangle edge closest to the cursor. "
                      "Over a quad or n-gon, triangulate that face")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return (context.mode == 'PAINT_WEIGHT' and context.area is not None
                and context.area.type == 'VIEW_3D' and context.region_data is not None)

    def fail(self, message):
        self.report({'WARNING'}, message)
        return {'CANCELLED'}

    def invoke(self, context, event):
        obj = context.active_object
        mesh = obj.data
        if not mesh.is_editable:
            return self.fail("The mesh is linked from another file")
        if any(m.type == 'MULTIRES' for m in obj.modifiers):
            return self.fail("Can't change the faces of a mesh with Multiresolution")

        mouse = Vector((event.mouse_region_x, event.mouse_region_y))
        picked = pick_face(context, obj, mouse)
        if picked is None:
            return self.fail("A modifier changes the mesh too much to tell the face below the cursor")
        index, coords, matrix, tris = picked
        if index < 0:
            return self.fail("No face below the cursor")

        bm = bmesh.new()
        try:
            bm.from_mesh(mesh)
            bm.verts.ensure_lookup_table()
            bm.faces.ensure_lookup_table()
            face = bm.faces[index]
            if len(face.verts) > 3:
                quad = triangulate(bm, face, tris)
                message = "Face triangulated"
            else:
                edge = self.repeated_edge(context, bm, mesh, mouse)
                if edge is None:
                    edges = [e for e in face.edges if is_flippable(e)]
                    if not edges:
                        return self.fail("No edge to flip: the triangle has no triangle next to it")
                    edge = min(edges, key=lambda e: _screen_distance(
                        context, mouse, matrix, *(coords[v.index] for v in e.verts)))
                problem = flip_problem(bm, edge)
                if problem:
                    return self.fail(problem)
                quad = [v.index for v in (*edge.verts, *_opposite(edge))]
                if bmesh.utils.edge_rotate(edge, False) is None:
                    return self.fail("Can't flip this edge")
                message = "Edge flipped"
            normals = read_custom_normals(mesh)
            bm.to_mesh(mesh)
            if normals is not None:
                write_custom_normals(mesh, normals)
        finally:
            bm.free()
        mesh.update()
        _last.update(mesh=mesh.session_uid, mouse=mouse, verts=quad,
                     view=context.region_data.perspective_matrix.copy())
        context.area.tag_redraw()
        self.report({'INFO'}, message)
        return {'FINISHED'}

    def repeated_edge(self, context, bm, mesh, mouse):
        """The diagonal of the last quad, if the mouse and the view haven't moved."""
        if (_last["mesh"] != mesh.session_uid or _last["verts"] is None
                or (_last["mouse"] - mouse).length > STILL_RADIUS
                or _last["view"] != context.region_data.perspective_matrix
                or max(_last["verts"]) >= len(bm.verts)):
            return None
        quad = {bm.verts[i] for i in _last["verts"]}
        for v in quad:
            for e in v.link_edges:
                if is_flippable(e) and {*e.verts, *_opposite(e)} == quad:
                    return e
        return None


###############   KEYMAP
addon_keymaps = []


def register():
    bpy.utils.register_class(PAINT_OT_weight_paint_edge_flip)
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc is None:
        return
    km = kc.keymaps.new(name="Weight Paint", space_type='EMPTY')
    kmi = km.keymap_items.new(PAINT_OT_weight_paint_edge_flip.bl_idname, 'F', 'PRESS',
                              ctrl=True, alt=True)
    addon_keymaps.append((km, kmi))


def unregister():
    for km, kmi in addon_keymaps:
        try:
            km.keymap_items.remove(kmi)
        except Exception:
            pass
    addon_keymaps.clear()
    bpy.utils.unregister_class(PAINT_OT_weight_paint_edge_flip)


if __name__ == "__main__":
    register()
