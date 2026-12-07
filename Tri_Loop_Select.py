bl_info = {
    "name": "Tri Loop Select",
    "author": "Zafio",
    "version": (0, 2, 2),
    "blender": (4, 5, 0),
    "location": "3D View > Edit Mode: Alt+click (edge loop), Ctrl+Alt+click (edge ring)",
    "description": "Edge loop and edge ring selection that carries on through triangles: "
                   "pairs of triangles that make a quad are walked as that quad",
    "category": "Mesh",
}

import math

import bpy
import bmesh
from bpy_extras import view3d_utils
from mathutils import Vector
from mathutils.bvhtree import BVHTree


###############   TOPOLOGY: triangle pairs read as quads
MAX_NORMAL_ANGLE = 40.0     # degrees between the two triangles' normals
MAX_CORNER_ERROR = 60.0     # degrees a quad corner may be off 90


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _len(a):
    return math.sqrt(_dot(a, a))


def _angle(a, b):
    la, lb = _len(a), _len(b)
    if la == 0 or lb == 0:
        return 180.0
    return math.degrees(math.acos(max(-1.0, min(1.0, _dot(a, b) / (la * lb)))))


def _tri_normal(f):
    a, b, c = (v.co for v in f.verts)
    return _cross(_sub(b, a), _sub(c, a))


def _shared_edge(f, g):
    for e in f.edges:
        if g in e.link_faces:
            return e
    return None


def quad_score(f, g):
    """How quad-like triangles f and g are together (lower is better), None if they
    don't make a sensible quad. Same idea as Blender's Tris to Quads."""
    e = _shared_edge(f, g)
    if e is None:
        return None
    a, b = e.verts
    c = next(v for v in f.verts if v not in (a, b))
    d = next(v for v in g.verts if v not in (a, b))
    normal_angle = _angle(_tri_normal(f), _tri_normal(g))
    if normal_angle > 90.0:     # winding differs: compare as unoriented
        normal_angle = 180.0 - normal_angle
    if normal_angle > MAX_NORMAL_ANGLE:
        return None
    # quad a, c, b, d (the shared edge a-b is its diagonal)
    ring = [a.co, c.co, b.co, d.co]
    error = 0.0
    for i in range(4):
        p, here, n = ring[i - 1], ring[i], ring[(i + 1) % 4]
        corner = _angle(_sub(p, here), _sub(n, here))
        if corner >= 179.0:
            return None
        error = max(error, abs(corner - 90.0))
    if error > MAX_CORNER_ERROR:
        return None
    # convex: a and b on opposite sides of c-d (and c, d on opposite sides of a-b)
    cd = _sub(d.co, c.co)
    if _dot(_cross(_sub(a.co, c.co), cd), _cross(_sub(b.co, c.co), cd)) >= 0:
        return None
    return error + normal_angle


class Topology:
    """Lazy pairing of triangles into quads: two triangles pair when each is the other's
    best quad partner."""

    def __init__(self):
        self._best = {}
        self._partner = {}

    def _best_of(self, f):
        if f in self._best:
            return self._best[f]
        best, best_score = None, None
        if len(f.verts) == 3:
            for e in f.edges:
                if len(e.link_faces) != 2:
                    continue
                g = e.link_faces[0] if e.link_faces[1] == f else e.link_faces[1]
                if len(g.verts) != 3 or getattr(g, "hide", False):
                    continue
                score = quad_score(f, g)
                if score is not None and (best_score is None or score < best_score):
                    best, best_score = g, score
        self._best[f] = best
        return best

    def partner(self, f):
        if f not in self._partner:
            g = self._best_of(f)
            self._partner[f] = g if g is not None and self._best_of(g) == f else None
        return self._partner[f]

    def vface(self, f):
        """The faces of f's quad: [f] for a quad, [f, partner] for a paired triangle, else
        None (lone triangle, n-gon)."""
        n = len(f.verts)
        if n == 4:
            return [f]
        if n == 3:
            g = self.partner(f)
            if g is not None:
                return [f, g]
        return None

    def vface_key(self, f):
        faces = self.vface(f)
        return frozenset(faces) if faces else frozenset((f,))

    def is_diagonal(self, e):
        faces = e.link_faces
        return (len(faces) == 2 and len(faces[0].verts) == 3 and len(faces[1].verts) == 3
                and self.partner(faces[0]) == faces[1])


def _boundary_edges(faces, topo):
    edges = []
    for f in faces:
        for e in f.edges:
            if not (len(faces) == 2 and topo.is_diagonal(e) and set(e.link_faces) == set(faces)):
                edges.append(e)
    return edges


def ring_next(topo, e, f):
    """Across face f from edge e: (opposite edge, face beyond it or None) or None to stop.
    Second value True if a triangle pair was walked."""
    faces = topo.vface(f)
    if faces is None:
        return None
    edges = _boundary_edges(faces, topo)
    if len(edges) != 4 or e not in edges:
        return None
    ev = set(e.verts)
    opposite = [x for x in edges if not (set(x.verts) & ev)]
    if len(opposite) != 1:
        return None
    o = opposite[0]
    beyond = [g for g in o.link_faces if g not in faces]
    return o, (beyond[0] if len(beyond) == 1 else None), len(faces) == 2


###############   DIRECTION GUESS (where the topology alone would stop)
GUESS_MARGIN = 10.0   # degrees the best candidate must beat the next one by


def _edge_dir(e, start):
    other = e.other_vert(start)
    return _sub(other.co, start.co)


def _pick_clear(scored, max_angle):
    """The candidate with the smallest angle, if within max_angle and clearly ahead."""
    scored = sorted(scored, key=lambda c: c[0])
    if not scored or scored[0][0] > max_angle:
        return None
    if len(scored) > 1 and scored[1][0] - scored[0][0] < GUESS_MARGIN:
        return None
    return scored[0][1]


def _face_normal(f):
    """Newell's normal (any polygon; doesn't rely on stored normals being up to date)."""
    nx = ny = nz = 0.0
    verts = [v.co for v in f.verts]
    for i, a in enumerate(verts):
        b = verts[(i + 1) % len(verts)]
        nx += (a[1] - b[1]) * (a[2] + b[2])
        ny += (a[2] - b[2]) * (a[0] + b[0])
        nz += (a[0] - b[0]) * (a[1] + b[1])
    length = math.sqrt(nx * nx + ny * ny + nz * nz)
    return (nx / length, ny / length, nz / length) if length else (0.0, 0.0, 0.0)


def _vertex_normal(v):
    faces = {f for e in v.link_edges for f in e.link_faces}
    n = (0.0, 0.0, 0.0)
    for f in faces:
        fn = _face_normal(f)
        n = (n[0] + fn[0], n[1] + fn[1], n[2] + fn[2])
    return n


def _flatten(a, n):
    """a on the plane with normal n."""
    nn = _dot(n, n)
    if nn == 0:
        return a
    k = _dot(a, n) / nn
    return (a[0] - k * n[0], a[1] - k * n[1], a[2] - k * n[2])


def _loop_candidates(topo, e, v, max_angle):
    """Edges at v that continue e within max_angle (measured along the surface), least bend
    first, as (bend, edge)."""
    n = _vertex_normal(v)
    incoming = _flatten(_sub(v.co, e.other_vert(v).co), n)
    scored = []
    for x in v.link_edges:
        if x is e or topo.is_diagonal(x):
            continue
        bend = _angle(incoming, _flatten(_edge_dir(x, v), n))
        if bend <= max_angle:
            scored.append((bend, x))
    return sorted(scored, key=lambda c: c[0])


LOOKAHEAD = 256   # edges a closing test may walk


def _closes(topo, first, v, target, seen, max_angle):
    """Whether walking on from edge `first` (leaving vertex v) gets back to vertex
    `target` without crossing `seen` edges: the loop closes that way."""
    e, v = first, first.other_vert(v)
    walked = set(seen)
    walked.add(first)
    for _ in range(LOOKAHEAD):
        if v is target:
            return True
        step = loop_next(topo, e, v)
        nxt = step[0] if step is not None else (loop_guess(topo, e, v, max_angle)
                                                if len(e.link_faces) == 2 else None)
        if nxt is None or nxt in walked:
            return False
        walked.add(nxt)
        e, v = nxt, nxt.other_vert(v)
    return False


def loop_guess_closing(topo, e, v, max_angle, target, seen):
    """loop_guess, but where several edges are within the bend limit, the one that brings
    the loop back round to where it started wins (two loops sharing a stretch: stay on the
    clicked one)."""
    candidates = _loop_candidates(topo, e, v, max_angle)
    if len(candidates) > 1:
        for _bend, x in candidates:
            if x not in seen and _closes(topo, x, v, target, seen, max_angle):
                return x
    return loop_guess(topo, e, v, max_angle)


def loop_guess(topo, e, v, max_angle):
    """Where the loop would stop at v: the edge that carries straight on from e (the
    direction the loop was going), never a triangle diagonal. Bends are measured along the
    surface (on the plane it faces at v), so loops round a low-poly tube, which turn a lot
    in 3D, still read as straight. Sideways edges are ruled out by the bend limit (not by
    sharing a face: next to an n-gon the straight one does)."""
    n = _vertex_normal(v)
    incoming = _flatten(_sub(v.co, e.other_vert(v).co), n)
    scored = []
    for x in v.link_edges:
        if x is e or topo.is_diagonal(x):
            continue
        scored.append((_angle(incoming, _flatten(_edge_dir(x, v), n)), x))
    return _pick_clear(scored, max_angle)


def ring_guess(topo, e, f, max_angle):
    """Where the ring would stop in face f (n-gon, lone triangle): the edge of f that runs
    most parallel to e without touching it."""
    ev = set(e.verts)
    d = _sub(e.verts[1].co, e.verts[0].co)
    scored = []
    for x in f.edges:
        if x is e or set(x.verts) & ev:
            continue
        a = _angle(d, _sub(x.verts[1].co, x.verts[0].co))
        scored.append((min(a, 180.0 - a), x))
    o = _pick_clear(scored, max_angle)
    if o is None:
        return None
    beyond = [g for g in o.link_faces if g is not f]
    return o, (beyond[0] if len(beyond) == 1 else None), True


def walk_ring(topo, e0, guess_angle=None):
    """Edges of the ring through e0, and whether it went through a triangle pair (or a
    direction guess, with guess_angle set)."""
    path = [e0]
    seen = {e0}
    used = False
    for f in list(e0.link_faces):
        e, face = e0, f
        while face is not None:
            step = ring_next(topo, e, face)
            if step is None and guess_angle is not None:
                step = ring_guess(topo, e, face, guess_angle)
            if step is None:
                break
            o, beyond, pair = step
            used = used or pair
            if o in seen:
                break
            seen.add(o)
            path.append(o)
            e, face = o, beyond
    return path, used


def loop_next(topo, e, v):
    """The edge that carries the loop on from edge e through vertex v, or None.
    Second value True if a triangle diagonal had to be skipped."""
    if len(e.link_faces) == 1:
        # boundary loop: the one other boundary edge at v
        others = [x for x in v.link_edges if x is not e and len(x.link_faces) == 1]
        return (others[0], False) if len(others) == 1 else None
    if len(e.link_faces) != 2:
        return None
    all_edges = list(v.link_edges)
    edges = [x for x in all_edges if not topo.is_diagonal(x)]
    skipped = len(edges) != len(all_edges)
    if len(edges) != 4 or any(len(x.link_faces) != 2 for x in edges):
        return None
    e_keys = {topo.vface_key(f) for f in e.link_faces}
    candidates = [x for x in edges
                  if x is not e and not ({topo.vface_key(f) for f in x.link_faces} & e_keys)]
    if len(candidates) != 1:
        return None
    return candidates[0], skipped


def walk_loop(topo, e0, guess_angle=None):
    """Edges of the loop through e0, and whether it skipped a triangle diagonal (or took a
    direction guess, with guess_angle set)."""
    path = [e0]
    seen = {e0}
    used = False
    for v0 in e0.verts:
        e, v = e0, v0
        target = e0.other_vert(v0)
        while True:
            if v is target:
                break   # back round to the clicked edge: the loop is closed
            step = loop_next(topo, e, v)
            if step is None and guess_angle is not None and len(e.link_faces) == 2:
                guess = loop_guess_closing(topo, e, v, guess_angle, target, seen)
                step = (guess, True) if guess is not None else None
            if step is None:
                break
            nxt, skipped = step
            used = used or skipped
            if nxt in seen:
                break
            seen.add(nxt)
            path.append(nxt)
            e, v = nxt, nxt.other_vert(v)
    return path, used


###############   PICKING
PICK_RADIUS = 25.0   # pixels, times the UI scale


def _xray(context):
    shading = getattr(context.space_data, "shading", None)
    if shading is None:
        return False
    if shading.type == 'WIREFRAME':
        return shading.show_xray_wireframe
    return shading.show_xray


def pick_edge(context, mouse):
    """(object, bmesh, edge) nearest to the mouse among the meshes in Edit Mode, or None.
    Hidden edges are skipped; without X-ray, edges behind faces are too."""
    region, rv3d = context.region, context.region_data
    if region is None or rv3d is None:
        return None
    radius = PICK_RADIUS * context.preferences.system.ui_scale
    xray = _xray(context)
    mx, my = mouse
    candidates = []
    for obj in context.objects_in_mode_unique_data:
        if obj.type != 'MESH':
            continue
        bm = bmesh.from_edit_mesh(obj.data)
        mw = obj.matrix_world
        screen = {}
        for e in bm.edges:
            if e.hide:
                continue
            pts = []
            for v in e.verts:
                if v not in screen:
                    screen[v] = view3d_utils.location_3d_to_region_2d(region, rv3d, mw @ v.co)
                pts.append(screen[v])
            p, q = pts
            if p is None or q is None:
                continue
            dx, dy = q.x - p.x, q.y - p.y
            length2 = dx * dx + dy * dy
            t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((mx - p.x) * dx + (my - p.y) * dy) / length2))
            cx, cy = p.x + t * dx, p.y + t * dy
            dist = math.hypot(mx - cx, my - cy)
            if dist <= radius:
                candidates.append((dist, obj, bm, e, t))
    candidates.sort(key=lambda c: c[0])
    trees = {}
    origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, Vector(mouse))
    for dist, obj, bm, e, t in candidates[:12]:
        if xray or _edge_visible(obj, bm, e, t, origin, trees):
            return obj, bm, e
    return None


def _edge_visible(obj, bm, e, t, origin, trees):
    if obj not in trees:
        trees[obj] = BVHTree.FromBMesh(bm)
    inv = obj.matrix_world.inverted()
    a, b = e.verts
    point = a.co.lerp(b.co, t)
    o = inv @ origin
    d = point - o
    length = d.length
    if length == 0:
        return True
    hit, _normal, index, hit_dist = trees[obj].ray_cast(o, d / length, length)
    if hit is None or hit_dist >= length - max(1e-4, length * 1e-3):
        return True
    return any(f.index == index for f in e.link_faces)


###############   PREFERENCES
class TriLoopSelectPreferences(bpy.types.AddonPreferences):
    bl_idname = __name__

    follow_direction: bpy.props.BoolProperty(
        name="Follow Direction Where It Stops", default=True,
        description="Where a loop or ring would stop (poles, n-gons), carry on along the edge "
                    "that clearly continues the direction it was going")
    max_bend: bpy.props.FloatProperty(
        name="Max Bend", default=40.0, min=1.0, max=89.0, subtype='NONE',
        description="Largest turn (degrees, measured along the surface) a guessed "
                    "continuation may make")

    def draw(self, context):
        row = self.layout.row()
        row.prop(self, "follow_direction")
        sub = row.row()
        sub.enabled = self.follow_direction
        sub.prop(self, "max_bend")


def _prefs(context):
    addon = context.preferences.addons.get(__name__)
    return addon.preferences if addon is not None else None


###############   OPERATOR
class MESH_OT_tri_loop_select(bpy.types.Operator):
    bl_idname = "mesh.tri_loop_select"
    bl_label = "Loop / Ring Select Through Triangles"
    bl_description = ("Select an edge loop (or ring) that carries on through triangles: pairs of "
                      "triangles that make a quad are walked as that quad. Quad-only paths "
                      "are left to Blender's own selection")
    bl_options = {'REGISTER', 'UNDO'}

    ring: bpy.props.BoolProperty(name="Ring", default=False, options={'SKIP_SAVE'})
    extend: bpy.props.BoolProperty(name="Extend", default=False, options={'SKIP_SAVE'},
                                   description="Add to the selection (or remove it if the clicked "
                                               "edge is already selected)")

    @classmethod
    def poll(cls, context):
        return (context.mode == 'EDIT_MESH' and context.area is not None
                and context.area.type == 'VIEW_3D')

    def invoke(self, context, event):
        # Face select mode selects face loops: Blender's own does that
        if context.tool_settings.mesh_select_mode[2] and not context.tool_settings.mesh_select_mode[1]:
            return {'PASS_THROUGH'}
        picked = pick_edge(context, (event.mouse_region_x, event.mouse_region_y))
        if picked is None:
            return {'PASS_THROUGH'}
        obj, bm, e0 = picked
        topo = Topology()
        if topo.is_diagonal(e0):
            return {'PASS_THROUGH'}   # a triangle diagonal isn't part of a loop or ring
        prefs = _prefs(context)
        if prefs is None:
            guess = 40.0
        else:
            guess = prefs.max_bend if prefs.follow_direction else None
        path, used = walk_ring(topo, e0, guess) if self.ring else walk_loop(topo, e0, guess)
        if not used:
            return {'PASS_THROUGH'}   # no triangles on the way: Blender's own selection
        self.apply(context, obj, bm, e0, path)
        return {'FINISHED'}

    def apply(self, context, obj, bm, e0, path):
        deselect = self.extend and e0.select
        if not self.extend:
            for other in context.objects_in_mode_unique_data:
                if other.type != 'MESH' or other == obj:
                    continue
                obm = bmesh.from_edit_mesh(other.data)
                for elems in (obm.verts, obm.edges, obm.faces):
                    for el in elems:
                        el.select = False
                obm.select_history.clear()
                bmesh.update_edit_mesh(other.data, loop_triangles=False, destructive=False)
            for elems in (bm.verts, bm.edges, bm.faces):
                for el in elems:
                    el.select = False
            bm.select_history.clear()
        for e in path:
            e.select_set(not deselect)
        if deselect:
            # keep edges that are still selected elsewhere whole
            bm.select_flush_mode()
            if e0 in bm.select_history:
                bm.select_history.remove(e0)
        else:
            if e0 in bm.select_history:
                bm.select_history.remove(e0)
            bm.select_history.add(e0)
            bm.select_flush_mode()
        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)


###############   KEYMAP
addon_keymaps = []


def _blender_click(idname, alt, ctrl):
    """Type and value of Blender's own loop / ring click, so this add-on's items match it
    (a press here and a click there would run both)."""
    kc = bpy.context.window_manager.keyconfigs.default
    km = kc.keymaps.get("Mesh") if kc else None
    if km is not None:
        for kmi in km.keymap_items:
            if kmi.idname == idname and kmi.alt == alt and bool(kmi.ctrl) == ctrl and not kmi.shift:
                return kmi.type, kmi.value
    return 'LEFTMOUSE', 'CLICK'


def register():
    bpy.utils.register_class(TriLoopSelectPreferences)
    bpy.utils.register_class(MESH_OT_tri_loop_select)
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc is None:
        return
    km = kc.keymaps.new(name="Mesh", space_type='EMPTY')
    loop_type, loop_value = _blender_click("mesh.loopselect", True, False)
    ring_type, ring_value = _blender_click("mesh.edgering_select", True, True)
    for ring, ctrl, key, value in ((False, False, loop_type, loop_value),
                                   (True, True, ring_type, ring_value)):
        for extend in (False, True):
            kmi = km.keymap_items.new(MESH_OT_tri_loop_select.bl_idname, key, value,
                                      alt=True, ctrl=ctrl, shift=extend)
            kmi.properties.ring = ring
            kmi.properties.extend = extend
            addon_keymaps.append((km, kmi))


def unregister():
    for km, kmi in addon_keymaps:
        try:
            km.keymap_items.remove(kmi)
        except Exception:
            pass
    addon_keymaps.clear()
    bpy.utils.unregister_class(MESH_OT_tri_loop_select)
    bpy.utils.unregister_class(TriLoopSelectPreferences)


if __name__ == "__main__":
    register()
