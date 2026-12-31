bl_info = {
    'name': 'Frame hotkeys',
    'author': 'Julio Iglesias, Adrian Novoa',
    'version': (0, 12, 2),
    'blender': (4, 5, 0),
    'location':  'Timeline, Graph, Dopesheet (and the 3D Viewport in Pose Mode): W/E (prev/next frame), Alt+W/E (prev/next keyframe of the row under the cursor), 2/3 (framerate), Ctrl+Alt+W/E (prev/next action, back to frame 0), Q (toggle preview range, turned on when an Action Editor opens). FPS field after the Timeline playback buttons. 3D Viewport: red dot + "Auto Key On" while auto keying, "Auto Preview Range On (Q)" at the bottom; an orange-red dot on bones with a key on the current frame (Ctrl+Alt+D toggles)',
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
    '''Assigns the action to the active object, fits the preview range to its keyframes and puts
    the playhead back at frame 0'''
    ob = context.object
    if ob.animation_data is None:
        ob.animation_data_create()
    ob.animation_data.action = action

    scene = context.scene
    start, end = action.frame_range
    scene.frame_preview_start = math.floor(start)
    scene.frame_preview_end = math.ceil(end)
    scene.frame_set(0)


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


class FramePollMixin:
    """Animation editors, and the 3D Viewport in Pose Mode (W / E there too)."""

    @classmethod
    def poll(cls, context):
        if context.area is None:
            return False
        return context.area.type != 'VIEW_3D' or context.mode == 'POSE'


# Jumps to next frame, or first frame when current frame equals to end frame
class TIMELINE_OT_next_frame(FramePollMixin, bpy.types.Operator):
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
class TIMELINE_OT_previous_frame(FramePollMixin, bpy.types.Operator):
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


# Previous / next keyframe of the row (Dope Sheet, Timeline) or curve (Graph Editor) under the
# mouse. Python can't ask which row is there, so Blender's own "select the row's keys" click
# (Ctrl+Alt+click) is run, its keys are read, and every selection it touched is put back.
# Nothing under the mouse: Blender's keyframe jump (the summary's keys).
KEY_TOLERANCE = 1e-3


def _all_fcurves():
    """Every F-curve of every action (4.4+ layered actions: all slots' channelbags)."""
    curves = []
    for action in bpy.data.actions:
        layers = getattr(action, "layers", None)
        if layers:
            for layer in layers:
                for strip in layer.strips:
                    for bag in getattr(strip, "channelbags", ()):
                        curves.extend(bag.fcurves)
        else:
            curves.extend(getattr(action, "fcurves", ()))
    return curves


class _SelectionSnapshot:
    """Key, channel, bone and object selection, to put back after the borrowed click."""

    def __init__(self, context, curves):
        self.keys = [(kp, kp.select_control_point, kp.select_left_handle, kp.select_right_handle)
                     for fc in curves for kp in fc.keyframe_points]
        self.curves = [(fc, fc.select) for fc in curves]
        groups = []
        for fc in curves:
            if fc.group is not None and not any(g is fc.group for g in groups):
                groups.append(fc.group)
        self.groups = [(g, g.select) for g in groups]
        view_layer = context.view_layer
        self.objects = [(o, o.select_get()) for o in view_layer.objects]
        self.active = view_layer.objects.active
        self.bones = []
        self.active_bones = []
        for o in view_layer.objects:
            if o.type == 'ARMATURE' and o.data is not None:
                self.active_bones.append((o.data, o.data.bones.active))
                self.bones += [(b, b.select, b.select_head, b.select_tail) for b in o.data.bones]

    def restore(self, context):
        for kp, c, l, r in self.keys:
            kp.select_control_point, kp.select_left_handle, kp.select_right_handle = c, l, r
        for fc, sel in self.curves:
            fc.select = sel
        for g, sel in self.groups:
            g.select = sel
        for o, sel in self.objects:
            if o.select_get() != sel:
                o.select_set(sel)
        context.view_layer.objects.active = self.active
        # active bone first: making a bone active selects it, so the selection goes on top
        for arm, bone in self.active_bones:
            arm.bones.active = bone
        for b, sel, head, tail in self.bones:
            b.select, b.select_head, b.select_tail = sel, head, tail


MAX_ROW_PROBES = 400   # key columns tried along the row under the cursor


def _selected_frames(curves):
    return sorted({kp.co[0] for fc in curves for kp in fc.keyframe_points if kp.select_control_point})


def keys_of_row_under_mouse(context, curves, mouse):
    """Frames of the keys in the row (Dope Sheet / Timeline) or curve (Graph Editor) at `mouse`
    (region coordinates); empty if nothing is there.

    Blender's own row select (Ctrl+Alt+click) only acts on a click that lands on a key, so the
    click is tried at the cursor's height on each key column (nearest the cursor first) until
    one hits a key of that row. It runs directly (EXEC): invoked from a key press, Blender's
    select waits for the key's release with a modal handler of its own, which fired after the
    selection was put back and crashed Blender."""
    snapshot = _SelectionSnapshot(context, curves)
    x, y = mouse
    frames = []
    try:
        if context.area.type == 'GRAPH_EDITOR':
            bpy.ops.graph.clickselect('EXEC_DEFAULT', curves=True, deselect_all=True,
                                      wait_to_deselect_others=False, mouse_x=x, mouse_y=y)
            frames = _selected_frames(curves)
        else:
            view2d = context.region.view2d
            columns = sorted({kp.co[0] for fc in curves for kp in fc.keyframe_points})
            xs = []
            for f in columns:
                cx = view2d.view_to_region(f, 0.0, clip=False)[0]
                if 0 <= cx < context.region.width:
                    xs.append(cx)
            xs = sorted(set(xs), key=lambda cx: abs(cx - x))[:MAX_ROW_PROBES]
            for cx in xs:
                bpy.ops.action.clickselect('EXEC_DEFAULT', channel=True, deselect_all=True,
                                           wait_to_deselect_others=False, mouse_x=cx, mouse_y=y)
                frames = _selected_frames(curves)
                if frames:
                    break
    except RuntimeError:
        frames = []
    finally:
        snapshot.restore(context)
    return frames


def pick_key(frames, current, step):
    """The key before (step -1) or after (+1) `current`, or None."""
    if step > 0:
        later = [f for f in frames if f > current + KEY_TOLERANCE]
        return later[0] if later else None
    earlier = [f for f in frames if f < current - KEY_TOLERANCE]
    return earlier[-1] if earlier else None


class _RowKeyJump:
    bl_options = {'REGISTER', 'UNDO'}   # so the borrowed click adds no undo step of its own
    step = 1

    @classmethod
    def poll(cls, context):
        return (context.area is not None and context.area.type in {'DOPESHEET_EDITOR', 'GRAPH_EDITOR'}
                and context.region is not None and context.region.type == 'WINDOW')

    def invoke(self, context, event):
        scene = context.scene
        frames = keys_of_row_under_mouse(context, _all_fcurves(),
                                         (event.mouse_region_x, event.mouse_region_y))
        if not frames:
            # nothing readable under the cursor: the summary's keys
            try:
                return bpy.ops.screen.keyframe_jump(next=self.step > 0)
            except RuntimeError:
                return {'CANCELLED'}
        target = pick_key(frames, scene.frame_current + scene.frame_subframe, self.step)
        if target is None:
            self.report({'INFO'}, "No %s keyframe on this row" % ("next" if self.step > 0 else "previous"))
            return {'CANCELLED'}
        scene.frame_set(int(round(target)))
        return {'FINISHED'}

    def execute(self, context):
        try:
            return bpy.ops.screen.keyframe_jump(next=self.step > 0)
        except RuntimeError:
            return {'CANCELLED'}


class ANIM_OT_row_next_keyframe(_RowKeyJump, bpy.types.Operator):
    """Jump to the next keyframe of the row (or curve) under the mouse; the summary's next \
keyframe when there's nothing there"""
    bl_idname = "anim.row_next_keyframe"
    bl_label = "Next Keyframe (Row Under Cursor)"
    step = 1


class ANIM_OT_row_previous_keyframe(_RowKeyJump, bpy.types.Operator):
    """Jump to the previous keyframe of the row (or curve) under the mouse; the summary's \
previous keyframe when there's nothing there"""
    bl_idname = "anim.row_previous_keyframe"
    bl_label = "Previous Keyframe (Row Under Cursor)"
    step = -1


# Preview range: on when the add-on starts, and a note at the bottom of the 3D Viewport
PREVIEW_TEXT = "Auto Preview Range On (Q)"
PREVIEW_COLOR = (0.95, 0.55, 0.1, 1.0)
_preview_handle = None


# Turned on when an Action Editor is open at start / file load, or when an area becomes one
# (checked twice a second). Once per opening, so Q can still turn it off while it stays open.
ACTION_EDITOR_CHECK = 0.5
_action_editor_was_open = [False]


def _scenes_with_action_editor():
    scenes = []
    wm = bpy.context.window_manager
    for window in getattr(wm, "windows", ()):
        screen = window.screen
        if screen is None:
            continue
        for area in screen.areas:
            space = area.spaces.active if area.type == 'DOPESHEET_EDITOR' else None
            if space is not None and getattr(space, "ui_mode", getattr(space, "mode", None)) == 'ACTION':
                if window.scene not in scenes:
                    scenes.append(window.scene)
    return scenes


def _watch_action_editor():
    try:
        scenes = _scenes_with_action_editor()
    except Exception:
        return ACTION_EDITOR_CHECK
    if scenes and not _action_editor_was_open[0]:
        preview_range_on(scenes)
    _action_editor_was_open[0] = bool(scenes)
    return ACTION_EDITOR_CHECK


def preview_range_on(scenes):
    for scene in scenes:
        try:
            if scene.frame_preview_end <= scene.frame_preview_start:
                scene.frame_preview_start, scene.frame_preview_end = scene.frame_start, scene.frame_end
            scene.use_preview_range = True
        except Exception as exc:
            print("Frame Hotkeys: couldn't turn the preview range on:", exc)


def draw_preview_indicator():
    context = bpy.context
    scene = context.scene
    if scene is None or not scene.use_preview_range or context.region is None:
        return
    _draw_status_line(context, PREVIEW_TEXT, PREVIEW_COLOR, 22)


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


def _draw_status_line(context, text, color, from_bottom=None):
    """A coloured dot and white text, centred: near the top of the region, or `from_bottom`
    pixels (times the UI scale) above its bottom edge."""
    region = context.region
    scale = context.preferences.system.ui_scale
    font = 0
    blf.size(font, 13 * scale)
    text_w, text_h = blf.dimensions(font, text)
    radius = 5 * scale
    gap = 6 * scale
    total = radius * 2 + gap + text_w
    x0 = (region.width - total) / 2
    if from_bottom is None:
        y = region.height - 28 * scale      # below the top edge (header / tool header)
    else:
        y = from_bottom * scale

    gpu.state.blend_set('ALPHA')
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    batch = batch_for_shader(shader, 'TRI_FAN', {"pos": _circle(x0 + radius, y, radius)})
    shader.bind()
    shader.uniform_float("color", color)
    batch.draw(shader)
    gpu.state.blend_set('NONE')

    blf.position(font, x0 + radius * 2 + gap, y - text_h / 2 + 1 * scale, 0)
    blf.color(font, 1.0, 1.0, 1.0, 0.95)
    blf.enable(font, blf.SHADOW)
    blf.shadow(font, 3, 0.0, 0.0, 0.0, 0.8)
    blf.shadow_offset(font, 1, -1)
    blf.draw(font, text)
    blf.disable(font, blf.SHADOW)


def draw_autokey_indicator():
    context = bpy.context
    tool_settings = getattr(context.scene, "tool_settings", None) if context.scene else None
    if tool_settings is None or not tool_settings.use_keyframe_insert_auto:
        return
    if context.region is None:
        return
    _draw_status_line(context, AUTOKEY_TEXT, AUTOKEY_RED)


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
    bpy.msgbus.subscribe_rna(
        key=(bpy.types.Scene, "use_preview_range"),
        owner=_msgbus_owner, args=(), notify=_redraw_viewports)


@persistent
def _resubscribe_on_load(_dummy):
    _subscribe_autokey()   # subscriptions are dropped when a file loads
    _action_editor_was_open[0] = False   # a file opening with an Action Editor counts as opening one


def _install_autokey_indicator():
    global _autokey_handle, _preview_handle
    if _autokey_handle is None:
        _autokey_handle = bpy.types.SpaceView3D.draw_handler_add(
            draw_autokey_indicator, (), 'WINDOW', 'POST_PIXEL')
    if _preview_handle is None:
        _preview_handle = bpy.types.SpaceView3D.draw_handler_add(
            draw_preview_indicator, (), 'WINDOW', 'POST_PIXEL')
    _subscribe_autokey()
    if _resubscribe_on_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_resubscribe_on_load)


def _remove_autokey_indicator():
    global _autokey_handle, _preview_handle
    if _autokey_handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_autokey_handle, 'WINDOW')
        _autokey_handle = None
    if _preview_handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_preview_handle, 'WINDOW')
        _preview_handle = None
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


def _shape_center(shape):
    """Centre of a custom shape mesh's bounding box (in the shape's own space), cached until
    the next depsgraph update. None for shapes that aren't meshes or have no vertices."""
    mesh = getattr(shape, "data", None)
    if shape.type != 'MESH' or mesh is None:
        return None
    key = mesh.name_full
    if key not in _shape_cache:
        cos = [v.co for v in mesh.vertices]
        _shape_cache[key] = (tuple((min(c[i] for c in cos) + max(c[i] for c in cos)) / 2
                                   for i in range(3)) if cos else None)
    return _shape_cache[key]


def keyed_bone_point(obj, pbone):
    """Where a keyed bone's dot goes (world space): the centre of its custom shape when it
    has one and the armature shows them, else halfway along the bone."""
    from mathutils import Vector
    if pbone.custom_shape is not None and getattr(obj.data, "show_bone_custom_shapes", True):
        center = _shape_center(pbone.custom_shape)
        if center is not None:
            return _custom_shape_matrix(obj, pbone) @ Vector(center)
    return obj.matrix_world @ ((pbone.head + pbone.tail) / 2)


def _disc(cx, cy, r, segments=20):
    """A filled circle as triangles."""
    tris = []
    prev = (cx + r, cy)
    for i in range(1, segments + 1):
        a = 2 * math.pi * i / segments
        cur = (cx + r * math.cos(a), cy + r * math.sin(a))
        tris += [(cx, cy), prev, cur]
        prev = cur
    return tris


KEYED_DOT_RADIUS = 3.84     # pixels, times the UI scale
KEYED_DOT_RIM = 1.0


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
    region, rv3d = context.region, context.region_data
    if region is None or rv3d is None:
        return
    from bpy_extras.view3d_utils import location_3d_to_region_2d
    scene, view_layer = context.scene, context.view_layer
    frame = scene.frame_current_final
    scale = context.preferences.system.ui_scale
    radius = KEYED_DOT_RADIUS * scale
    rim, dots = [], []
    for obj in view_layer.objects:
        if obj.type != 'ARMATURE' or obj.mode == 'EDIT' or obj.pose is None \
                or not obj.visible_get(view_layer=view_layer):
            continue
        names = keyed_bone_names(obj, frame)
        if not names:
            continue
        for name in names:
            pbone = obj.pose.bones.get(name)
            if pbone is None or not _bone_visible(pbone):
                continue
            p = location_3d_to_region_2d(region, rv3d, keyed_bone_point(obj, pbone))
            if p is None:
                continue
            rim += _disc(p[0], p[1], radius + KEYED_DOT_RIM * scale)
            dots += _disc(p[0], p[1], radius)
    if not dots:
        return
    gpu.state.blend_set('ALPHA')
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    shader.bind()
    shader.uniform_float("color", (0.0, 0.0, 0.0, 0.7))          # dark rim: shows on any colour
    batch_for_shader(shader, 'TRIS', {"pos": rim}).draw(shader)
    shader.uniform_float("color", (color[0], color[1], color[2], 1.0))
    batch_for_shader(shader, 'TRIS', {"pos": dots}).draw(shader)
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
        description="Mark bones that have a key on the current frame with a dot (on their "
                    "custom shape when they have one; 3D Viewport, Pose and Object Mode)")
    keyed_bone_color: bpy.props.FloatVectorProperty(
        name="Keyed Bone Color", subtype='COLOR', size=4, min=0.0, max=1.0,
        default=KEYED_BONE_COLOR, update=_redraw_all_viewports,
        description="Colour of the keyed-bone dots")

    def draw(self, context):
        row = self.layout.row()
        row.prop(self, "show_keyed_bones")
        sub = row.row()
        sub.active = self.show_keyed_bones
        sub.prop(self, "keyed_bone_color")


class FRAMEHOTKEYS_OT_toggle_keyed_bones(bpy.types.Operator):
    bl_idname = "view3d.toggle_keyed_bones"
    bl_label = "Toggle Keyed Bones"
    bl_description = "Show or hide the dots on bones with a key on the current frame"

    def execute(self, context):
        prefs = _prefs()
        if prefs is None:
            return {'CANCELLED'}
        prefs.show_keyed_bones = not prefs.show_keyed_bones
        self.report({'INFO'}, "Keyed Bones: " + ("on" if prefs.show_keyed_bones else "off"))
        return {'FINISHED'}


def _install_keyed_bones():
    global _keyed_handle
    if _keyed_handle is None:
        _keyed_handle = bpy.types.SpaceView3D.draw_handler_add(
            draw_keyed_bones, (), 'WINDOW', 'POST_PIXEL')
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
    FRAMEHOTKEYS_OT_toggle_keyed_bones,
    DOPESHEET_OT_next_action,
    DOPESHEET_OT_previous_action,
    RENDER_OT_set_fps_increase,
    RENDER_OT_set_fps_decrease,
    TIMELINE_OT_toggle_preview_range,
    TIMELINE_OT_next_frame,
    TIMELINE_OT_previous_frame,
    ANIM_OT_row_next_keyframe,
    ANIM_OT_row_previous_keyframe,
)

# The Timeline is a mode of the Dopesheet editor since 2.80, so it shares the "Dopesheet" keymap
keymap_spaces = (
    ("Dopesheet", 'DOPESHEET_EDITOR'),
    ("Graph Editor", 'GRAPH_EDITOR'),
)

# (operator, key, ctrl, alt). Ctrl+Alt+W and Alt+W are Blender's New Main Window and toolbar
# pie (Window keymap): in these editors the add-on's keys come first.
keymap_items = (
    ('dopesheet.next_action', 'E', True, True),
    ('dopesheet.previous_action', 'W', True, True),
    ('anim.row_next_keyframe', 'E', False, True),
    ('anim.row_previous_keyframe', 'W', False, True),
    ('render.set_fps_increase', 'THREE', False, False),
    ('render.set_fps_decrease', 'TWO', False, False),
    ('timeline.toggle_preview_range', 'Q', False, False),
    ('timeline.next_frame', 'E', False, False),
    ('timeline.previous_frame', 'W', False, False),
)

addon_keymaps = []


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    _install_fps_field()
    _install_autokey_indicator()
    _install_keyed_bones()
    _action_editor_was_open[0] = False
    if not bpy.app.timers.is_registered(_watch_action_editor):
        bpy.app.timers.register(_watch_action_editor, first_interval=0.1, persistent=True)

    kc = bpy.context.window_manager.keyconfigs.addon
    if kc:
        for name, space_type in keymap_spaces:
            km = kc.keymaps.new(name=name, space_type=space_type)
            for idname, key, ctrl, alt in keymap_items:
                kmi = km.keymap_items.new(idname, key, 'PRESS', ctrl=ctrl, alt=alt)
                addon_keymaps.append((km, kmi))
        # W / E in the 3D Viewport in Pose Mode: previous / next frame (W there is Blender's
        # "cycle selection tools"; the owner doesn't use it)
        km = kc.keymaps.new(name="Pose", space_type='EMPTY')
        for idname, key in (('timeline.previous_frame', 'W'), ('timeline.next_frame', 'E')):
            kmi = km.keymap_items.new(idname, key, 'PRESS')
            addon_keymaps.append((km, kmi))
        # Ctrl+Alt+D in the 3D Viewport (Pose and Object Mode): keyed-bone dots on / off
        # (takes the place of Blender's Debug Menu there; it still works everywhere else)
        for name in ("Pose", "Object Mode"):
            km = kc.keymaps.new(name=name, space_type='EMPTY')
            kmi = km.keymap_items.new(FRAMEHOTKEYS_OT_toggle_keyed_bones.bl_idname, 'D', 'PRESS',
                                      ctrl=True, alt=True)
            addon_keymaps.append((km, kmi))


def unregister():
    if bpy.app.timers.is_registered(_watch_action_editor):
        bpy.app.timers.unregister(_watch_action_editor)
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
