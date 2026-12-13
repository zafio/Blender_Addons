bl_info = {
    'name': 'Frame hotkeys',
    'author': 'Julio Iglesias, Adrian Novoa',
    'version': (0, 8),
    'blender': (4, 5, 0),
    'location':  'Timeline, Graph, Dopesheet: W/E (prev/next frame), 2/3 (framerate), D/F (prev/next action), Q (toggle preview range). FPS field after the Timeline playback buttons. 3D Viewport: red dot + "Auto Key On" while auto keying; bones with a key on the current frame drawn in orange-red (their custom shapes when they have one)',
    'warning': '',
    'description': 'Adds hotkeys to Increase/Decrease Framerate, Previous/Next Frame, Action and toggle Preview Range',
    'doc_url': '',
    'tracker_url': '',
    'category': 'Render'}

import math
import re

import blf
import bpy
import gpu
from bpy.app.handlers import persistent
from gpu_extras.batch import batch_for_shader


class AreaPollMixin:
    '''Operators are meant for animation editors only, never the 3D viewport'''

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type != 'VIEW_3D'


def set_action(context, action):
    '''Assigns the action to the active object and fits the preview range to its keyframes'''
    ob = context.object
    if ob.animation_data is None:
        ob.animation_data_create()
    ob.animation_data.action = action

    scene = context.scene
    start, end = action.frame_range
    scene.frame_preview_start = math.floor(start)
    scene.frame_preview_end = math.ceil(end)


def cycle_action(context, step):
    '''Moves through bpy.data.actions by step (+1/-1), wrapping around at both ends'''
    ob = context.object
    actions = list(bpy.data.actions)
    if ob is None or not actions:
        return

    current = ob.animation_data.action if ob.animation_data else None
    if current is None or current not in actions:
        set_action(context, actions[0])
    else:
        set_action(context, actions[(actions.index(current) + step) % len(actions)])


# Jumps to next action in list, sets preview range based on its first and last keyframes (so it works with no bones selected)
class DOPESHEET_OT_next_action(AreaPollMixin, bpy.types.Operator):
    '''Dopesheet Next Action'''
    bl_idname = "dopesheet.next_action"
    bl_label = "Dopesheet Next Action"

    def execute(self, context):
        cycle_action(context, 1)
        return {'FINISHED'}


# Jumps to previous action in list, sets preview range based on its first and last keyframes (so it works with no bones selected)
class DOPESHEET_OT_previous_action(AreaPollMixin, bpy.types.Operator):
    '''Dopesheet Previous Action'''
    bl_idname = "dopesheet.previous_action"
    bl_label = "Dopesheet previous Action"

    def execute(self, context):
        cycle_action(context, -1)
        return {'FINISHED'}


# Increases framerate by 5 or the closest value to make it multiple of 5
class RENDER_OT_set_fps_increase(AreaPollMixin, bpy.types.Operator):
    '''FPS Increase'''
    bl_idname = "render.set_fps_increase"
    bl_label = "FPS increase"

    def execute(self, context):
        render = context.scene.render
        render.fps += 5 - render.fps % 5
        return {'FINISHED'}


# Decreases framerate by 5 or the closest value to make it multiple of 5
class RENDER_OT_set_fps_decrease(AreaPollMixin, bpy.types.Operator):
    '''FPS decrease'''
    bl_idname = "render.set_fps_decrease"
    bl_label = "FPS decrease"

    def execute(self, context):
        render = context.scene.render
        render.fps = max(1, render.fps - (render.fps % 5 or 5))
        return {'FINISHED'}


# Toggles preview range at timeline ON or OFF
class TIMELINE_OT_toggle_preview_range(AreaPollMixin, bpy.types.Operator):
    '''Toggle Preview Range'''
    bl_idname = "timeline.toggle_preview_range"
    bl_label = "Toggle Preview Range"

    def execute(self, context):
        scene = context.scene
        scene.use_preview_range = not scene.use_preview_range
        return {'FINISHED'}


# Jumps to next frame, or first frame when current frame equals to end frame
class TIMELINE_OT_next_frame(AreaPollMixin, bpy.types.Operator):
    '''Next Frame'''
    bl_idname = "timeline.next_frame"
    bl_label = "Next Frame"

    def execute(self, context):
        scene = context.scene
        if scene.use_preview_range:
            start, end = scene.frame_preview_start, scene.frame_preview_end
        else:
            start, end = scene.frame_start, scene.frame_end

        if scene.frame_current == end:
            scene.frame_current = start
        elif scene.frame_current < end:
            scene.frame_current += 1

        return {'FINISHED'}


# Jumps to previous frame, or last frame when current frame equals to start frame
class TIMELINE_OT_previous_frame(AreaPollMixin, bpy.types.Operator):
    '''Previous Frame'''
    bl_idname = "timeline.previous_frame"
    bl_label = "Previous Frame"

    def execute(self, context):
        scene = context.scene
        if scene.use_preview_range:
            start, end = scene.frame_preview_start, scene.frame_preview_end
        else:
            start, end = scene.frame_start, scene.frame_end

        if scene.frame_current == start:
            scene.frame_current = end
        elif scene.frame_current > start:
            scene.frame_current -= 1

        return {'FINISHED'}


# FPS field in the Timeline header, right after the playback buttons.
# Blender draws the playback buttons and the frame fields in one function
# (TIME_HT_editor_buttons.draw_header), with a spacer between them; it is wrapped so the
# field goes in just before that spacer. If a Blender version draws it differently, the
# field goes at the end instead.
_original_draw_header = None


def draw_fps(context, layout):
    render = context.scene.render
    row = layout.row(align=True)
    row.scale_x = 0.8
    row.prop(render, "fps", text="FPS")
    if render.fps_base != 1.0:
        row.label(text=f"({render.fps / render.fps_base:.4g})")


class _LayoutAfterPlayback:
    """Passes everything to the header layout; draws the FPS field before its second
    spacer (the one after the playback buttons)."""

    def __init__(self, layout, context):
        self._layout = layout
        self._context = context
        self._spacers = 0
        self.drawn = False

    def separator_spacer(self, *args, **kwargs):
        self._spacers += 1
        if self._spacers == 2 and not self.drawn:
            draw_fps(self._context, self._layout)
            self.drawn = True
        return self._layout.separator_spacer(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._layout, name)

    def __setattr__(self, name, value):
        if name.startswith('_') or name == 'drawn':
            object.__setattr__(self, name, value)
        else:
            setattr(self._layout, name, value)


def _draw_header_with_fps(context, layout):
    proxy = _LayoutAfterPlayback(layout, context)
    _original_draw_header(context, proxy)
    if not proxy.drawn:
        draw_fps(context, layout)


def _install_fps_field():
    global _original_draw_header
    try:
        from bl_ui import space_time
    except ImportError:
        return
    buttons = getattr(space_time, "TIME_HT_editor_buttons", None)
    if buttons is None or _original_draw_header is not None:
        return
    _original_draw_header = buttons.draw_header
    buttons.draw_header = staticmethod(_draw_header_with_fps)


def _remove_fps_field():
    global _original_draw_header
    if _original_draw_header is None:
        return
    from bl_ui import space_time
    space_time.TIME_HT_editor_buttons.draw_header = staticmethod(_original_draw_header)
    _original_draw_header = None


# "Auto Key On" in the 3D Viewport: red dot + text at the top centre while auto keying is on
AUTOKEY_TEXT = "Auto Key On"
AUTOKEY_RED = (0.9, 0.1, 0.1, 1.0)
_autokey_handle = None
_msgbus_owner = object()


def _circle(cx, cy, r, segments=24):
    pts = [(cx, cy)]
    for i in range(segments + 1):
        a = 2 * math.pi * i / segments
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def draw_autokey_indicator():
    context = bpy.context
    tool_settings = getattr(context.scene, "tool_settings", None) if context.scene else None
    if tool_settings is None or not tool_settings.use_keyframe_insert_auto:
        return
    region = context.region
    if region is None:
        return
    scale = context.preferences.system.ui_scale
    font = 0
    blf.size(font, 13 * scale)
    text_w, text_h = blf.dimensions(font, AUTOKEY_TEXT)
    radius = 5 * scale
    gap = 6 * scale
    total = radius * 2 + gap + text_w
    x0 = (region.width - total) / 2
    y = region.height - 28 * scale          # below the top edge (header / tool header)

    gpu.state.blend_set('ALPHA')
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    batch = batch_for_shader(shader, 'TRI_FAN', {"pos": _circle(x0 + radius, y, radius)})
    shader.bind()
    shader.uniform_float("color", AUTOKEY_RED)
    batch.draw(shader)
    gpu.state.blend_set('NONE')

    blf.position(font, x0 + radius * 2 + gap, y - text_h / 2 + 1 * scale, 0)
    blf.color(font, 1.0, 1.0, 1.0, 0.95)
    blf.enable(font, blf.SHADOW)
    blf.shadow(font, 3, 0.0, 0.0, 0.0, 0.8)
    blf.shadow_offset(font, 1, -1)
    blf.draw(font, AUTOKEY_TEXT)
    blf.disable(font, blf.SHADOW)


def _redraw_viewports():
    wm = bpy.context.window_manager
    for window in getattr(wm, "windows", ()):
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def _subscribe_autokey():
    """Redraw the viewports as soon as auto keying is toggled (the 3D Viewport doesn't
    redraw for that by itself)."""
    bpy.msgbus.clear_by_owner(_msgbus_owner)
    bpy.msgbus.subscribe_rna(
        key=(bpy.types.ToolSettings, "use_keyframe_insert_auto"),
        owner=_msgbus_owner, args=(), notify=_redraw_viewports)


@persistent
def _resubscribe_on_load(_dummy):
    _subscribe_autokey()   # subscriptions are dropped when a file loads


def _install_autokey_indicator():
    global _autokey_handle
    if _autokey_handle is None:
        _autokey_handle = bpy.types.SpaceView3D.draw_handler_add(
            draw_autokey_indicator, (), 'WINDOW', 'POST_PIXEL')
    _subscribe_autokey()
    if _resubscribe_on_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_resubscribe_on_load)


def _remove_autokey_indicator():
    global _autokey_handle
    if _autokey_handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_autokey_handle, 'WINDOW')
        _autokey_handle = None
    bpy.msgbus.clear_by_owner(_msgbus_owner)
    if _resubscribe_on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_resubscribe_on_load)
    try:
        _redraw_viewports()
    except Exception:
        pass


# Keyed bones: bones with a key on the current frame drawn over in a colour (an overlay;
# nothing in the file changes). On/off and colour in the add-on preferences and in the
# Viewport Overlays > Bones popover (Pose Mode).
KEY_FRAME_TOLERANCE = 0.01          # Blender's own threshold for "a key on this frame"
_BONE_PATH = re.compile(r'^pose\.bones\["((?:[^"\\]|\\.)*)"\]')
KEYED_BONE_COLOR = (1.0, 0.27, 0.05, 0.45)   # orange-red, fill alpha (outline opaque)
_keyed_handle = None
_keyed_cache = {}


def _prefs():
    addon = bpy.context.preferences.addons.get(__name__)
    return addon.preferences if addon is not None else None


def _action_fcurves(obj):
    """F-curves of the object's active action (its slot's channelbag on 4.4+ layered
    actions, else the classic list)."""
    ad = obj.animation_data
    action = ad.action if ad is not None else None
    if action is None:
        return ()
    slot = getattr(ad, "action_slot", None)
    if slot is not None:
        try:
            from bpy_extras import anim_utils
            bag = anim_utils.action_get_channelbag_for_slot(action, slot)
            if bag is not None:
                return bag.fcurves
        except (ImportError, AttributeError):
            pass
    return getattr(action, "fcurves", ())


def _has_key_at(fcurve, frame):
    points = fcurve.keyframe_points
    lo, hi = 0, len(points) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        x = points[mid].co[0]
        if abs(x - frame) <= KEY_FRAME_TOLERANCE:
            return True
        if x < frame:
            lo = mid + 1
        else:
            hi = mid - 1
    return False


def keyed_bone_names(obj, frame):
    """Names of the pose bones with a key on `frame` (cached until the next depsgraph
    update or frame change)."""
    ad = obj.animation_data
    action = ad.action if ad is not None else None
    key = (obj.name_full, getattr(action, "name_full", None), frame)
    if key in _keyed_cache:
        return _keyed_cache[key]
    names = set()
    for fc in _action_fcurves(obj):
        m = _BONE_PATH.match(fc.data_path)
        if m is None:
            continue
        name = m.group(1).replace('\\"', '"').replace('\\\\', '\\')
        if name not in names and _has_key_at(fc, frame):
            names.add(name)
    _keyed_cache[key] = names
    return names


@persistent
def _clear_keyed_cache(*_args):
    _keyed_cache.clear()
    _shape_cache.clear()


def _bone_visible(pbone):
    bone = pbone.bone
    if bone.hide:
        return False
    collections = getattr(bone, "collections", None)
    if collections:
        return any(getattr(c, "is_visible_effectively", getattr(c, "is_visible", True))
                   for c in collections)
    return True


def _octahedron(matrix, length):
    """World points of Blender's octahedral bone shape: head, tail and the ring at 10%."""
    r = 0.1 * length
    local = [(0, 0, 0), (0, length, 0), (r, r, 0), (0, r, r), (-r, r, 0), (0, r, -r)]
    from mathutils import Vector
    return [matrix @ Vector(p) for p in local]


def _custom_shape_matrix(obj, pbone):
    """Where Blender draws the bone's custom shape (overlay_armature.cc,
    draw_bone_update_disp_matrix_custom_shape): the bone's (or Override Transform bone's)
    pose matrix, then the shape's translation, XYZ rotation, and scale times the bone
    length (unless Scale to Bone Length is off)."""
    from mathutils import Matrix
    source = pbone.custom_shape_transform or pbone
    length = pbone.bone.length if pbone.use_custom_shape_bone_size else 1.0
    sx, sy, sz = (c * length for c in pbone.custom_shape_scale_xyz)
    return (obj.matrix_world @ source.matrix
            @ Matrix.Translation(pbone.custom_shape_translation)
            @ pbone.custom_shape_rotation_euler.to_matrix().to_4x4()
            @ Matrix.Diagonal((sx, sy, sz, 1.0)))


_shape_cache = {}


def _shape_geometry(shape):
    """(vertex positions, triangles, edges) of a custom shape object's mesh, cached until
    the next depsgraph update. None for shapes that aren't meshes."""
    mesh = getattr(shape, "data", None)
    if shape.type != 'MESH' or mesh is None:
        return None
    key = mesh.name_full
    if key not in _shape_cache:
        mesh.calc_loop_triangles()
        _shape_cache[key] = ([v.co.copy() for v in mesh.vertices],
                             [tuple(t.vertices) for t in mesh.loop_triangles],
                             [tuple(e.vertices) for e in mesh.edges])
    return _shape_cache[key]


_OCT_TRIS = [(0, 2, 3), (0, 3, 4), (0, 4, 5), (0, 5, 2), (1, 3, 2), (1, 4, 3), (1, 5, 4), (1, 2, 5)]
_OCT_LINES = [(0, 2), (0, 3), (0, 4), (0, 5), (2, 3), (3, 4), (4, 5), (5, 2),
              (1, 2), (1, 3), (1, 4), (1, 5)]


def draw_keyed_bones():
    context = bpy.context
    prefs = _prefs()
    if prefs is not None and not prefs.show_keyed_bones:
        return
    color = tuple(prefs.keyed_bone_color) if prefs is not None else KEYED_BONE_COLOR
    space = context.space_data
    if space is None or not getattr(space.overlay, "show_overlays", True) \
            or not getattr(space.overlay, "show_bones", True):
        return
    scene, view_layer = context.scene, context.view_layer
    frame = scene.frame_current_final
    tris, lines = [], []
    for obj in view_layer.objects:
        if obj.type != 'ARMATURE' or obj.mode == 'EDIT' or obj.pose is None \
                or not obj.visible_get(view_layer=view_layer):
            continue
        names = keyed_bone_names(obj, frame)
        if not names:
            continue
        mw = obj.matrix_world
        use_shapes = getattr(obj.data, "show_bone_custom_shapes", True)
        for name in names:
            pbone = obj.pose.bones.get(name)
            if pbone is None or not _bone_visible(pbone):
                continue
            geometry = _shape_geometry(pbone.custom_shape) \
                if use_shapes and pbone.custom_shape is not None else None
            if geometry is not None:
                # the custom shape: its faces filled, its edges outlined
                verts, shape_tris, shape_edges = geometry
                m = _custom_shape_matrix(obj, pbone)
                pts = [m @ co for co in verts]
                tris += [pts[i] for tri in shape_tris for i in tri]
                lines += [pts[i] for edge in shape_edges for i in edge]
            else:
                pts = _octahedron(mw @ pbone.matrix, pbone.length)
                tris += [pts[i] for tri in _OCT_TRIS for i in tri]
                lines += [pts[i] for seg in _OCT_LINES for i in seg]
    if not tris and not lines:
        return
    gpu.state.blend_set('ALPHA')
    gpu.state.depth_test_set('NONE')       # on top, like the bones' own overlay
    if tris:
        fill = gpu.shader.from_builtin('UNIFORM_COLOR')
        fill.bind()
        fill.uniform_float("color", color)
        batch_for_shader(fill, 'TRIS', {"pos": tris}).draw(fill)
    wire = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    wire.bind()
    wire.uniform_float("viewportSize", (context.region.width, context.region.height))
    # thick enough to cover wire custom shapes (usually edge-only circles) drawn underneath
    wire.uniform_float("lineWidth", 2.5 * context.preferences.system.ui_scale)
    wire.uniform_float("color", (color[0], color[1], color[2], 1.0))
    batch_for_shader(wire, 'LINES', {"pos": lines}).draw(wire)
    gpu.state.blend_set('NONE')


def draw_keyed_bones_toggle(self, context):
    prefs = _prefs()
    if prefs is None:
        return
    row = self.layout.row(align=True)
    row.prop(prefs, "show_keyed_bones", text="Keyed Bones")
    sub = row.row(align=True)
    sub.active = prefs.show_keyed_bones
    sub.prop(prefs, "keyed_bone_color", text="")


def _redraw_all_viewports(self, context):
    try:
        _redraw_viewports()
    except Exception:
        pass


class FrameHotkeysPreferences(bpy.types.AddonPreferences):
    bl_idname = __name__

    show_keyed_bones: bpy.props.BoolProperty(
        name="Keyed Bones", default=True, update=_redraw_all_viewports,
        description="Draw bones that have a key on the current frame in a colour, over "
                    "their custom shapes when they have one (3D Viewport, Pose and Object Mode)")
    keyed_bone_color: bpy.props.FloatVectorProperty(
        name="Keyed Bone Color", subtype='COLOR', size=4, min=0.0, max=1.0,
        default=KEYED_BONE_COLOR, update=_redraw_all_viewports,
        description="Fill colour of keyed bones (the outline uses it without transparency)")

    def draw(self, context):
        row = self.layout.row()
        row.prop(self, "show_keyed_bones")
        sub = row.row()
        sub.active = self.show_keyed_bones
        sub.prop(self, "keyed_bone_color")


def _install_keyed_bones():
    global _keyed_handle
    if _keyed_handle is None:
        _keyed_handle = bpy.types.SpaceView3D.draw_handler_add(
            draw_keyed_bones, (), 'WINDOW', 'POST_VIEW')
    for handlers in (bpy.app.handlers.depsgraph_update_post, bpy.app.handlers.frame_change_post):
        if _clear_keyed_cache not in handlers:
            handlers.append(_clear_keyed_cache)
    panel = getattr(bpy.types, "VIEW3D_PT_overlay_bones", None)
    if panel is not None:
        panel.append(draw_keyed_bones_toggle)


def _remove_keyed_bones():
    global _keyed_handle
    if _keyed_handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_keyed_handle, 'WINDOW')
        _keyed_handle = None
    for handlers in (bpy.app.handlers.depsgraph_update_post, bpy.app.handlers.frame_change_post):
        if _clear_keyed_cache in handlers:
            handlers.remove(_clear_keyed_cache)
    panel = getattr(bpy.types, "VIEW3D_PT_overlay_bones", None)
    if panel is not None:
        try:
            panel.remove(draw_keyed_bones_toggle)
        except Exception:
            pass
    _keyed_cache.clear()


classes = (
    FrameHotkeysPreferences,
    DOPESHEET_OT_next_action,
    DOPESHEET_OT_previous_action,
    RENDER_OT_set_fps_increase,
    RENDER_OT_set_fps_decrease,
    TIMELINE_OT_toggle_preview_range,
    TIMELINE_OT_next_frame,
    TIMELINE_OT_previous_frame,
)

# The Timeline is a mode of the Dopesheet editor since 2.80, so it shares the "Dopesheet" keymap
keymap_spaces = (
    ("Dopesheet", 'DOPESHEET_EDITOR'),
    ("Graph Editor", 'GRAPH_EDITOR'),
)

keymap_items = (
    ('dopesheet.next_action', 'F'),
    ('dopesheet.previous_action', 'D'),
    ('render.set_fps_increase', 'THREE'),
    ('render.set_fps_decrease', 'TWO'),
    ('timeline.toggle_preview_range', 'Q'),
    ('timeline.next_frame', 'E'),
    ('timeline.previous_frame', 'W'),
)

addon_keymaps = []


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    _install_fps_field()
    _install_autokey_indicator()
    _install_keyed_bones()

    kc = bpy.context.window_manager.keyconfigs.addon
    if kc:
        for name, space_type in keymap_spaces:
            km = kc.keymaps.new(name=name, space_type=space_type)
            for idname, key in keymap_items:
                kmi = km.keymap_items.new(idname, key, 'PRESS')
                addon_keymaps.append((km, kmi))


def unregister():
    _remove_fps_field()
    _remove_autokey_indicator()
    _remove_keyed_bones()
    for km, kmi in addon_keymaps:
        km.keymap_items.remove(kmi)
    addon_keymaps.clear()

    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
