bl_info = {
    "name": "QuickPaintSettingsPanel",
    "description": "Popup Panel and Hotkeys for quicker access to common paint settings",
    "author": "Zafio",
    "version": (0, 0, 54),
    "blender": (4, 5, 0),
    "location": "View3D (Image Paint & Vertex Paint) and Image Editor. "
                "Shift+Tab image list (Image Editor, 3D View Texture Paint / Object Mode), Shift+Q swap last two. "
                "Blend pie: RMB, Shift+X swap blend, Alt+X black & white, Alt+R reload painted image",
    "warning": "",
    "wiki_url": "",
    "tracker_url": "",
    "category": "Paint"
}


###############   IMPORTS
import bpy
from bpy.utils import previews
import os
import math
import time
import re
import array
from bpy.app.handlers import persistent


###############   INITIALIZE VARIABLES
quickpaintsettingspanel = {
    "imageeditorstatus": True, 
    "ui_size": 1.0, 
    "ui_icon_style": True, 
}


###############   SERPENS FUNCTIONS
def exec_line(line):
    exec(line)

def sn_print(tree_name, *args):
    if tree_name in bpy.data.node_groups:
        item = bpy.data.node_groups[tree_name].sn_graphs[0].prints.add()
        for arg in args:
            item.value += str(arg) + ";;;"
        if bpy.context and bpy.context.screen:
            for area in bpy.context.screen.areas:
                area.tag_redraw()
    print(*args)

def sn_cast_string(value):
    return str(value)

def sn_cast_boolean(value):
    if type(value) == tuple:
        for data in value:
            if bool(data):
                return True
        return False
    return bool(value)

def sn_cast_float(value):
    if type(value) == str:
        try:
            value = float(value)
            return value
        except:
            return float(bool(value))
    elif type(value) == tuple:
        return float(value[0])
    elif type(value) == list:
        return float(len(value))
    elif not type(value) in [float, int, bool]:
        try:
            value = len(value)
            return float(value)
        except:
            return float(bool(value))
    return float(value)

def sn_cast_int(value):
    return int(sn_cast_float(value))

def sn_cast_boolean_vector(value, size):
    if type(value) in [str, bool, int, float]:
        return_value = []
        for i in range(size):
            return_value.append(bool(value))
        return tuple(return_value)
    elif type(value) == tuple:
        return_value = []
        for i in range(size):
            return_value.append(bool(value[i]) if len(value) > i else bool(value[0]))
        return tuple(return_value)
    elif type(value) == list:
        return sn_cast_boolean_vector(tuple(value), size)
    else:
        try:
            value = tuple(value)
            return sn_cast_boolean_vector(value, size)
        except:
            return sn_cast_boolean_vector(bool(value), size)

def sn_cast_float_vector(value, size):
    if type(value) in [str, bool, int, float]:
        return_value = []
        for i in range(size):
            return_value.append(sn_cast_float(value))
        return tuple(return_value)
    elif type(value) == tuple:
        return_value = []
        for i in range(size):
            return_value.append(sn_cast_float(value[i]) if len(value) > i else sn_cast_float(value[0]))
        return tuple(return_value)
    elif type(value) == list:
        return sn_cast_float_vector(tuple(value), size)
    else:
        try:
            value = tuple(value)
            return sn_cast_float_vector(value, size)
        except:
            return sn_cast_float_vector(sn_cast_float(value), size)

def sn_cast_int_vector(value, size):
    return tuple(map(int, sn_cast_float_vector(value, size)))

def sn_cast_color(value, use_alpha):
    length = 4 if use_alpha else 3
    value = sn_cast_float_vector(value, length)
    tuple_list = []
    for data in range(length):
        data = value[data] if len(value) > data else value[0]
        tuple_list.append(sn_cast_float(min(1, max(0, data))))
    return tuple(tuple_list)

def sn_cast_list(value):
    if type(value) in [str, tuple, list]:
        return list(value)
    elif type(value) in [int, float, bool]:
        return [value]
    else:
        try:
            value = list(value)
            return value
        except:
            return [value]

def sn_cast_blend_data(value):
    if hasattr(value, "bl_rna"):
        return value
    elif type(value) in [tuple, bool, int, float, list]:
        return None
    elif type(value) == str:
        try:
            value = eval(value)
            return value
        except:
            return None
    else:
        return None

def sn_cast_enum(string, enum_values):
    for item in enum_values:
        if item[1] == string:
            return item[0]
        elif item[0] == string.upper():
            return item[0]
    return string


###############   IMPERATIVE CODE
addon_keymaps = {}


###############   PAINT CONTEXT
def image_editor_painting(context):
    """True in an Image Editor set to Paint mode (works without any object in Texture Paint)."""
    space = context.space_data
    # space.mode, not space.ui_mode (ui_mode has no 'UV' item and warns in the UV Editor)
    return space is not None and space.type == 'IMAGE_EDITOR' and getattr(space, "mode", None) == 'PAINT'


def is_texture_paint(context):
    """Texture painting: 3D View Texture Paint mode, or an Image Editor in Paint mode."""
    return image_editor_painting(context) or context.mode == 'PAINT_TEXTURE'


def in_paint_context(context):
    """Where the add-on's popups and hotkeys apply."""
    return is_texture_paint(context) or context.mode == 'PAINT_VERTEX'


###############   COLOR JITTER / RANDOMIZE COLOR LOGIC
def apply_color_jitter(context, h=None, s=None, v=None):
    ts = getattr(context.scene, "tool_settings", None) or getattr(context, "tool_settings", None)
    if not ts:
        return

    ups = getattr(ts, "unified_paint_settings", None)
    if ups and hasattr(ups, "use_color_jitter"):
        ups.use_color_jitter = True

    brushes = []
    if hasattr(ts, "image_paint") and getattr(ts.image_paint, "brush", None):
        brushes.append(ts.image_paint.brush)
    if hasattr(ts, "vertex_paint") and getattr(ts.vertex_paint, "brush", None):
        brushes.append(ts.vertex_paint.brush)
    if hasattr(ts, "sculpt") and getattr(ts.sculpt, "brush", None):
        brushes.append(ts.sculpt.brush)

    targets = ([ups] if ups else []) + brushes

    for target in targets:
        if not target:
            continue
        if hasattr(target, "use_color_jitter"):
            target.use_color_jitter = True

        if h is not None:
            for attr in ("color_jitter_hue", "jitter_hue", "hue_jitter", "random_hue"):
                if hasattr(target, attr):
                    setattr(target, attr, h)

        if s is not None:
            for attr in ("color_jitter_saturation", "jitter_saturation", "saturation_jitter", "random_saturation"):
                if hasattr(target, attr):
                    setattr(target, attr, s)

        if v is not None:
            for attr in ("color_jitter_value", "jitter_value", "value_jitter", "random_value"):
                if hasattr(target, attr):
                    setattr(target, attr, v)


def get_rand_hue(self):
    ts = getattr(bpy.context.scene, "tool_settings", None)
    if ts:
        ups = getattr(ts, "unified_paint_settings", None)
        targets = ([ups] if ups else []) + [getattr(getattr(ts, "image_paint", None), "brush", None)]
        for target in targets:
            if target:
                for attr in ("color_jitter_hue", "jitter_hue", "hue_jitter", "random_hue"):
                    if hasattr(target, attr):
                        return getattr(target, attr)
    return self.get("rand_hue", 0.0)

def set_rand_hue(self, value):
    self["rand_hue"] = value
    apply_color_jitter(bpy.context, h=value)


def get_rand_sat(self):
    ts = getattr(bpy.context.scene, "tool_settings", None)
    if ts:
        ups = getattr(ts, "unified_paint_settings", None)
        targets = ([ups] if ups else []) + [getattr(getattr(ts, "image_paint", None), "brush", None)]
        for target in targets:
            if target:
                for attr in ("color_jitter_saturation", "jitter_saturation", "saturation_jitter", "random_saturation"):
                    if hasattr(target, attr):
                        return getattr(target, attr)
    return self.get("rand_sat", 0.0)

def set_rand_sat(self, value):
    self["rand_sat"] = value
    apply_color_jitter(bpy.context, s=value)


def get_rand_val(self):
    ts = getattr(bpy.context.scene, "tool_settings", None)
    if ts:
        ups = getattr(ts, "unified_paint_settings", None)
        targets = ([ups] if ups else []) + [getattr(getattr(ts, "image_paint", None), "brush", None)]
        for target in targets:
            if target:
                for attr in ("color_jitter_value", "jitter_value", "value_jitter", "random_value"):
                    if hasattr(target, attr):
                        return getattr(target, attr)
    return self.get("rand_val", 0.0)

def set_rand_val(self, value):
    self["rand_val"] = value
    apply_color_jitter(bpy.context, v=value)


###############   PAINT SYMMETRY HANDLER
def get_paint_symmetry(context, axis):
    axis = axis.lower()
    attr_sym = f"use_symmetry_{axis}"
    attr_mesh = f"use_mesh_mirror_{axis}"
    attr_mirror = f"use_mirror_{axis}"

    # What the tool options' Mirror X / Y / Z show and painting uses (since Blender 2.91):
    # the mesh's own flag. The paint settings' use_symmetry_* are leftovers that can disagree.
    obj = getattr(context, "active_object", None)
    if obj is not None and hasattr(getattr(obj, "data", None), attr_mirror):
        return getattr(obj.data, attr_mirror)

    ts = getattr(context.scene, "tool_settings", None) or getattr(context, "tool_settings", None)
    if ts:
        ip = getattr(ts, "image_paint", None)
        if ip and hasattr(ip, attr_sym):
            return getattr(ip, attr_sym)

        vp = getattr(ts, "vertex_paint", None)
        if vp and hasattr(vp, attr_sym):
            return getattr(vp, attr_sym)

        sc = getattr(ts, "sculpt", None)
        if sc and hasattr(sc, attr_sym):
            return getattr(sc, attr_sym)

        for p in (ip, vp, sc):
            b = getattr(p, "brush", None)
            if b and hasattr(b, attr_sym):
                return getattr(b, attr_sym)

        if hasattr(ts, attr_mesh):
            return getattr(ts, attr_mesh)

    obj = getattr(context, "active_object", None)
    if obj:
        if hasattr(obj, attr_mesh):
            return getattr(obj, attr_mesh)
        if hasattr(getattr(obj, "data", None), attr_mirror):
            return getattr(obj.data, attr_mirror)

    return False


def toggle_paint_symmetry(context, axis):
    axis = axis.lower()
    attr_sym = f"use_symmetry_{axis}"
    attr_mesh = f"use_mesh_mirror_{axis}"
    attr_mirror = f"use_mirror_{axis}"

    new_val = not get_paint_symmetry(context, axis)

    ts = getattr(context.scene, "tool_settings", None) or getattr(context, "tool_settings", None)
    if ts:
        ip = getattr(ts, "image_paint", None)
        if ip and hasattr(ip, attr_sym):
            setattr(ip, attr_sym, new_val)

        vp = getattr(ts, "vertex_paint", None)
        if vp and hasattr(vp, attr_sym):
            setattr(vp, attr_sym, new_val)

        sc = getattr(ts, "sculpt", None)
        if sc and hasattr(sc, attr_sym):
            setattr(sc, attr_sym, new_val)

        for p in (ip, vp, sc):
            b = getattr(p, "brush", None)
            if b and hasattr(b, attr_sym):
                setattr(b, attr_sym, new_val)

        if hasattr(ts, attr_mesh):
            setattr(ts, attr_mesh, new_val)

    obj = getattr(context, "active_object", None)
    if obj:
        if hasattr(obj, attr_mesh):
            setattr(obj, attr_mesh, new_val)
        if hasattr(getattr(obj, "data", None), attr_mirror):
            setattr(obj.data, attr_mirror, new_val)


###############   OPERATORS
class SNA_OT_Toggle_X_Mirror(bpy.types.Operator):
    bl_idname = "sna.toggle_x_mirror"
    bl_label = "Toggle_X_Mirror"
    bl_description = "Toggles X Paint Symmetry"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return True

    def execute(self, context):
        try:
            toggle_paint_symmetry(context, 'x')
        except Exception as exc:
            print(str(exc) + " | Error in execute function of Toggle_X_Mirror")
        return {"FINISHED"}

    def invoke(self, context, event):
        return self.execute(context)


class SNA_OT_Toggle_Y_Mirror(bpy.types.Operator):
    bl_idname = "sna.toggle_y_mirror"
    bl_label = "Toggle_Y_Mirror"
    bl_description = "Toggles Y Paint Symmetry"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return True

    def execute(self, context):
        try:
            toggle_paint_symmetry(context, 'y')
        except Exception as exc:
            print(str(exc) + " | Error in execute function of Toggle_Y_Mirror")
        return {"FINISHED"}

    def invoke(self, context, event):
        return self.execute(context)


class SNA_OT_Toggle_Z_Mirror(bpy.types.Operator):
    bl_idname = "sna.toggle_z_mirror"
    bl_label = "Toggle_Z_Mirror"
    bl_description = "Toggles Z Paint Symmetry"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return True

    def execute(self, context):
        try:
            toggle_paint_symmetry(context, 'z')
        except Exception as exc:
            print(str(exc) + " | Error in execute function of Toggle_Z_Mirror")
        return {"FINISHED"}

    def invoke(self, context, event):
        return self.execute(context)


class SNA_OT_Toggle_Jitter_Mode(bpy.types.Operator):
    bl_idname = "sna.toggle_jitter_mode"
    bl_label = "Toggle_Jitter_Mode"
    bl_description = "Toggles Jitter mode between View and Brush"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return True

    def execute(self, context):
        try:
            if bpy.context.scene.tool_settings.image_paint.brush.jitter_unit == r"BRUSH":
                bpy.context.scene.tool_settings.image_paint.brush.jitter_unit = sn_cast_enum(r"VIEW", [("VIEW","View","Jittering happens in screen space, in pixels"),("BRUSH","Brush","Jittering happens relative to the brush size"),])
                bpy.context.scene.tool_settings.vertex_paint.brush.jitter_unit = sn_cast_enum(r"VIEW", [("VIEW","View","Jittering happens in screen space, in pixels"),("BRUSH","Brush","Jittering happens relative to the brush size"),])
            else:
                bpy.context.scene.tool_settings.image_paint.brush.jitter_unit = sn_cast_enum(r"BRUSH", [("VIEW","View","Jittering happens in screen space, in pixels"),("BRUSH","Brush","Jittering happens relative to the brush size"),])
                bpy.context.scene.tool_settings.vertex_paint.brush.jitter_unit = sn_cast_enum(r"BRUSH", [("VIEW","View","Jittering happens in screen space, in pixels"),("BRUSH","Brush","Jittering happens relative to the brush size"),])
        except Exception as exc:
            print(str(exc) + " | Error in execute function of Toggle_Jitter_Mode")
        return {"FINISHED"}

    def invoke(self, context, event):
        return self.execute(context)


###############   FIXED-WIDTH ROW
def draw_fixed_width_row(layout, items):
    """Draw buttons side by side, each in its own column of a fixed width.

    items: list of (width_fraction, draw_fn); draw_fn(sub_layout) adds one button.
    Uses a chain of aligned splits, so widths are exact and never overflow
    (unlike an aligned row, which sizes text buttons to fit their labels).
    """
    remaining = sum(w for w, _ in items)
    current = layout
    for width, draw in items[:-1]:
        split = current.split(factor=width / remaining, align=True)
        draw(split)
        remaining -= width
        current = split
    items[-1][1](current)


###############   PIXEL CURVE PRESET
# Hard step falloff: full strength up to just under half the radius, then zero.
PIXEL_CURVE_POINTS = ((0.0, 1.0), (0.499, 1.0), (0.5, 0.0), (1.0, 0.0))


def get_active_paint_brush(context):
    """Return the brush of the current paint mode (vertex or texture/image paint)."""
    ts = context.scene.tool_settings
    if not is_texture_paint(context) and context.mode == 'PAINT_VERTEX':
        return ts.vertex_paint.brush
    return ts.image_paint.brush


def apply_pixel_curve(brush):
    # Blender 4.5 uses brush.curve / curve_preset; 5.0 renames them to curve_distance_falloff*
    if hasattr(brush, "curve_distance_falloff"):
        brush.curve_distance_falloff_preset = 'CUSTOM'
        mapping = brush.curve_distance_falloff
    else:
        brush.curve_preset = 'CUSTOM'
        mapping = brush.curve

    points = mapping.curves[0].points
    # A curve must keep at least 2 points: trim down to 2, then rebuild
    while len(points) > 2:
        points.remove(points[-1])
    (x0, y0), (x1, y1) = PIXEL_CURVE_POINTS[0], PIXEL_CURVE_POINTS[-1]
    points[0].location = (x0, y0)
    points[1].location = (x1, y1)
    for x, y in PIXEL_CURVE_POINTS[1:-1]:
        points.new(x, y)
    # Vector handles keep the segments straight (no overshoot around the step)
    for p in points:
        p.handle_type = 'VECTOR'
    mapping.update()


class SNA_OT_Pixel_Curve_Preset(bpy.types.Operator):
    bl_idname = "sna.pixel_curve_preset"
    bl_label = "Pixel Curve Preset"
    bl_description = "Pixel preset"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return True

    def execute(self, context):
        try:
            brush = get_active_paint_brush(context)
            if brush is None:
                self.report({'WARNING'}, "No active paint brush")
                return {"CANCELLED"}
            apply_pixel_curve(brush)
        except Exception as exc:
            print(str(exc) + " | Error in execute function of Pixel_Curve_Preset")
        return {"FINISHED"}

    def invoke(self, context, event):
        return self.execute(context)


###############   BACKGROUND GRADIENT
def get_background_color(context):
    """Return the current 3D View theme background color."""
    try:
        theme = context.preferences.themes[0]
        return tuple(theme.view_3d.space.gradients.high_gradient)
    except Exception:
        return (0.05, 0.05, 0.05)


def set_background_color(context, color):
    """Set the 3D View theme background color while preserving alpha."""
    try:
        theme = context.preferences.themes[0]
        theme.view_3d.space.gradients.high_gradient = (
            float(color[0]), float(color[1]), float(color[2])
        )
    except Exception as exc:
        print(str(exc) + " | Error setting background color")


def get_bg_gradient(self):
    return get_background_color(bpy.context)


def set_bg_gradient(self, value):
    self["bg_gradient"] = tuple(value)
    set_background_color(bpy.context, value)
    if bpy.context.screen:
        for area in bpy.context.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


class SNA_OT_Reset_Background(bpy.types.Operator):
    bl_idname = "sna.reset_background"
    bl_label = "Reset Background"
    bl_description = "Reset the background color to the current theme's default"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return True

    def execute(self, context):
        try:
            # Restore Blender's built-in/theme background gradient value.
            # The theme's high_gradient is the background color used by the viewport.
            theme = context.preferences.themes[0]
            theme.view_3d.space.gradients.high_gradient = (
                0.05, 0.05, 0.05
            )

            if context.screen:
                for area in context.screen.areas:
                    if area.type == 'VIEW_3D':
                        area.tag_redraw()
        except Exception as exc:
            print(str(exc) + " | Error resetting background color")
        return {"FINISHED"}

    def invoke(self, context, event):
        return self.execute(context)


###############   UNIFIED TOGGLE
def draw_unified_toggle(layout, ups, prop, emboss):
    """Blender's "Use Unified" button (same icon as its own paint panels)."""
    for icon in ('BRUSHES_ALL', 'WORLD'):   # BRUSHES_ALL in 4.x; fallback if ever renamed
        try:
            layout.prop(ups, prop, text="", icon=icon, emboss=emboss, toggle=True)
            return
        except TypeError:
            continue


###############   PANEL
class SNA_PT_Brush_Settings_86BC5(bpy.types.Panel):
    bl_label = "Brush Settings"
    bl_idname = "SNA_PT_Brush_Settings_86BC5"
    bl_space_type = "VIEW_3D"
    bl_region_type = "WINDOW"
    bl_order = 0

    @classmethod
    def poll(cls, context):
        return in_paint_context(context)

    def draw_header(self, context):
        pass

    def draw(self, context):
        try:
            layout = self.layout
            # Image Editor in Paint mode counts as texture painting too
            tex_paint = is_texture_paint(context)
            ui_style = quickpaintsettingspanel["ui_icon_style"]

            col = layout.column(align=True)
            col.enabled = True
            col.alert = False
            col.scale_x = quickpaintsettingspanel["ui_size"]
            col.scale_y = quickpaintsettingspanel["ui_size"]

            # ── Color Selector ──
            ups = bpy.context.scene.tool_settings.unified_paint_settings
            if tex_paint:
                brush = bpy.context.scene.tool_settings.image_paint.brush
            else:
                brush = bpy.context.scene.tool_settings.vertex_paint.brush

            # Use unified color if enabled, otherwise use per-brush color
            if ups.use_unified_color:
                color_data = ups
            else:
                color_data = brush

            # Color picker wheel with value (brightness) slider
            col.template_color_picker(color_data, "color", value_slider=True)

            # Primary / Secondary color swatches + swap button
            row = col.row(align=True)
            row.scale_y = 0.8
            row.prop(color_data, "color", text="")
            row.prop(color_data, "secondary_color", text="")
            row.operator("paint.brush_colors_flip", icon='FILE_REFRESH', text="")

            col.separator(factor=0.5)

            # Row 1: Blend Mode + UI Style + UI Size
            row = col.row(align=True)
            row.enabled = True
            row.alert = False
            row.scale_x = 1.0
            row.scale_y = 1.0
            if tex_paint:
                row.prop(bpy.context.scene.tool_settings.image_paint.brush,'blend',icon_value=0,text=r"",emboss=ui_style,expand=False,)
            else:
                row.prop(bpy.context.scene.tool_settings.vertex_paint.brush,'blend',icon_value=0,text=r"",emboss=ui_style,expand=False,)
            op = row.operator("sna.toggle_ui_style",text=r"",emboss=False,depress=True,icon='PREFERENCES')
            op = row.operator("sna.toggle_ui_size",text=r"",emboss=False,depress=True,icon='FULLSCREEN_ENTER')
            
            # Row 2: Falloff Curve Presets | AA | Paint Symmetry
            # Every button gets its own fixed-width column, so nothing can overflow
            # the popup. Widths are fractions of the row and are symmetric so AA
            # sits exactly in the middle: 5 curves (44%) | AA (12%) | X Y Z (44%).
            curve_w = 0.44 / 5
            aa_w = 0.12
            mirror_w = 0.44 / 3
            brush_2d = bpy.context.scene.tool_settings.image_paint.brush
            depress_x = get_paint_symmetry(bpy.context, 'x')
            depress_y = get_paint_symmetry(bpy.context, 'y')
            depress_z = get_paint_symmetry(bpy.context, 'z')

            def curve_btn(shape, icon):
                def draw(lay):
                    op = lay.operator("brush.curve_preset",text=r"",emboss=ui_style,depress=False,icon=icon)
                    op.shape = sn_cast_enum(shape, [("SHARP","Sharp",""),("SMOOTH","Smooth",""),("MAX","Max",""),("LINE","Line",""),("ROUND","Round",""),("ROOT","Root",""),])
                return draw

            def pixel_btn(lay):
                lay.operator("sna.pixel_curve_preset",text=r"",emboss=ui_style,depress=False,icon='DOT')

            def aa_btn(lay):
                if brush_2d:
                    lay.prop(brush_2d,'use_paint_antialiasing',text=r"AA",emboss=ui_style,toggle=True,)
                else:
                    lay.label(text=r"")

            def mirror_btn(idname, text, depress):
                def draw(lay):
                    lay.operator(idname,text=text,emboss=ui_style,depress=depress,icon_value=0)
                return draw

            draw_fixed_width_row(col, [
                (curve_w, curve_btn(r"SMOOTH", 'SMOOTHCURVE')),
                (curve_w, curve_btn(r"ROUND", 'SPHERECURVE')),
                (curve_w, curve_btn(r"SHARP", 'SHARPCURVE')),
                (curve_w, curve_btn(r"MAX", 'NOCURVE')),
                (curve_w, pixel_btn),
                (aa_w, aa_btn),
                (mirror_w, mirror_btn("sna.toggle_x_mirror", r"X", depress_x)),
                (mirror_w, mirror_btn("sna.toggle_y_mirror", r"Y", depress_y)),
                (mirror_w, mirror_btn("sna.toggle_z_mirror", r"Z", depress_z)),
            ])
            
            col.separator(factor=0.18)
            
            # Row 3: Radius  |  Row 4: Strength
            # The slider edits the unified value when "Unified" is on, else the brush's own
            # value (like Blender's own paint panels). The unified toggle sits after pressure.
            ups = bpy.context.scene.tool_settings.unified_paint_settings
            paint_brush = (bpy.context.scene.tool_settings.image_paint.brush if tex_paint
                           else bpy.context.scene.tool_settings.vertex_paint.brush)
            for prop, label, unified in (('size', "Radius", 'use_unified_size'),
                                         ('strength', "Strength", 'use_unified_strength')):
                row = col.row(align=True)
                owner = ups if (getattr(ups, unified) or paint_brush is None) else paint_brush
                row.prop(owner, prop, text=label, emboss=ui_style, slider=True)
                if paint_brush is not None:
                    row.prop(paint_brush, f'use_pressure_{prop}', icon='STYLUS_PRESSURE',
                             text="", emboss=ui_style, toggle=True)
                draw_unified_toggle(row, ups, unified, ui_style)

            # Row 5: Spacing
            row = col.row(align=True)
            row.enabled = True
            row.alert = False
            row.scale_x = 1.0
            row.scale_y = 1.0
            row.prop(bpy.context.scene.tool_settings.image_paint.brush,'spacing',icon_value=0,text=r"Spacing",emboss=ui_style,slider=True,)
            if tex_paint:
                row.prop(bpy.context.scene.tool_settings.image_paint.brush,'use_pressure_spacing',icon='STYLUS_PRESSURE',text=r"",emboss=ui_style,toggle=True,)
            else:
                row.prop(bpy.context.scene.tool_settings.vertex_paint.brush,'use_pressure_spacing',icon='STYLUS_PRESSURE',text=r"",emboss=ui_style,toggle=True,)
            
            # Row 6: Jitter
            row = col.row(align=True)
            row.enabled = True
            row.alert = False
            row.scale_x = 1.0
            row.scale_y = 1.0
            if bpy.context.scene.tool_settings.image_paint.brush.jitter_unit == r"BRUSH":
                row.prop(bpy.context.scene.tool_settings.image_paint.brush,'jitter',icon_value=0,text=r"Jitter",emboss=ui_style,slider=True,)
            else:
                row.prop(bpy.context.scene.tool_settings.image_paint.brush,'jitter_absolute',icon_value=0,text=r"Jitter",emboss=ui_style,slider=False,)
            jitter_icon = 'BRUSH_DATA' if bpy.context.scene.tool_settings.image_paint.brush.jitter_unit == r"BRUSH" else 'RESTRICT_VIEW_OFF'
            op = row.operator("sna.toggle_jitter_mode",text=r"",emboss=ui_style,depress=False,icon=jitter_icon)
            row.prop(bpy.context.scene.tool_settings.image_paint.brush,'use_pressure_jitter',icon='STYLUS_PRESSURE',text=r"",emboss=ui_style,toggle=True,)
            
            # Row 7: Bleed
            if tex_paint:
                split = col.split(align=True,factor=0.9)
                split.enabled = True
                split.alert = False
                split.scale_x = 1.0
                split.scale_y = 1.0
                split.prop(bpy.context.scene.tool_settings.image_paint,'seam_bleed',icon_value=0,text=r"Bleed",emboss=ui_style,slider=True,)
                op = split.operator("sna.multiply_bleed",text=r"x2",emboss=ui_style,depress=False,icon_value=0)
            else:
                pass
            
            col.separator(factor=0.18)
            
            # Row 8: Randomize Color (Hue, Saturation, Value)
            col.prop(bpy.context.scene, 'rand_hue', text="Hue", emboss=ui_style, slider=True)
            col.prop(bpy.context.scene, 'rand_sat', text="Saturation", emboss=ui_style, slider=True)
            col.prop(bpy.context.scene, 'rand_val', text="Value", emboss=ui_style, slider=True)


            # Bottom: 3D View background gradient color/value control
            col.separator(factor=0.5)
            row = col.row(align=True)
            row.prop(bpy.context.scene, 'bg_gradient', text="Background", slider=True)
            row.operator("sna.reset_background", text="", icon='FILE_REFRESH', emboss=ui_style)

        except Exception as exc:
            print(str(exc) + " | Error in Brush Settings panel")


class SNA_OT_Multiply_Bleed(bpy.types.Operator):
    bl_idname = "sna.multiply_bleed"
    bl_label = "Multiply_Bleed"
    bl_description = "Multiply x2 (up to 64 then resets)"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return True

    def execute(self, context):
        try:
            if bpy.context.scene.tool_settings.image_paint.seam_bleed > 32:
                bpy.context.scene.tool_settings.image_paint.seam_bleed = 0
            else:
                if bpy.context.scene.tool_settings.image_paint.seam_bleed == 0:
                    bpy.context.scene.tool_settings.image_paint.seam_bleed = 1
                else:
                    bpy.context.scene.tool_settings.image_paint.seam_bleed = int((sn_cast_float(bpy.context.scene.tool_settings.image_paint.seam_bleed) * 2.0))
        except Exception as exc:
            print(str(exc) + " | Error in execute function of Multiply_Bleed")
        return {"FINISHED"}

    def invoke(self, context, event):
        return self.execute(context)


class SNA_OT_Toggle_Ui_Style(bpy.types.Operator):
    bl_idname = "sna.toggle_ui_style"
    bl_label = "Toggle_UI_Style"
    bl_description = "Changes the UI style"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return True

    def execute(self, context):
        try:
            quickpaintsettingspanel["ui_icon_style"] = not quickpaintsettingspanel["ui_icon_style"]
        except Exception as exc:
            print(str(exc) + " | Error in execute function of Toggle_UI_Style")
        return {"FINISHED"}

    def invoke(self, context, event):
        return self.execute(context)


class SNA_OT_Toggle_Ui_Size(bpy.types.Operator):
    bl_idname = "sna.toggle_ui_size"
    bl_label = "Toggle_UI_Size"
    bl_description = ""
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return True

    def execute(self, context):
        try:
            if quickpaintsettingspanel["ui_size"] == 1.0:
                quickpaintsettingspanel["ui_size"] = 1.5
            else:
                quickpaintsettingspanel["ui_size"] = 1.0
        except Exception as exc:
            print(str(exc) + " | Error in execute function of Toggle_UI_Size")
        return {"FINISHED"}

    def invoke(self, context, event):
        return self.execute(context)


def _register_brush_popup_key(tag, km_name, space, typ):
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc:
        km = kc.keymaps.new(name=km_name, space_type=space)
        kmi = km.keymap_items.new("sna.call_paint_popup", type=typ, value="PRESS")
        kmi.properties.panel = "SNA_PT_Brush_Settings_86BC5"
        kmi.properties.keep_open = True
        addon_keymaps[tag] = (km, kmi)

def register_key_757AB():
    _register_brush_popup_key('757AB', "3D View", "VIEW_3D", "S")

def register_key_C6025():
    _register_brush_popup_key('C6025', "Image", "IMAGE_EDITOR", "S")


###############   SEPARATE BRUSH SIZE: 3D VIEW / IMAGE EDITOR
# Texture painting in the 3D View and in the Image Editor share one Radius.
# A background watcher follows the mouse; when it moves from one kind of paint
# editor to the other, the current Radius is saved for the editor being left
# and the one saved for the editor being entered is restored.
# Sizes are stored on the scene, so they are kept in the .blend file.
SIZE_KEYS = {'VIEW3D': "qps_paint_size_view3d", 'IMAGE': "qps_paint_size_image"}
WATCHER_LIFETIME = 10.0   # seconds; the watcher restarts itself so autosave can run
_size_watch = {"enabled": False, "running": set(), "last_target": None}


def paint_size_target(context, area):
    """Which size slot the area under the mouse uses: 'VIEW3D', 'IMAGE' or None."""
    if area is None:
        return None
    if area.type == 'VIEW_3D':
        return 'VIEW3D' if context.mode == 'PAINT_TEXTURE' else None
    if area.type == 'IMAGE_EDITOR':
        space = area.spaces.active
        # Read space.mode, not space.ui_mode: ui_mode has no 'UV' item, so reading it
        # in the UV Editor prints "current value '3' matches no enum" warnings.
        mode = getattr(space, "mode", None)
        return 'IMAGE' if mode == 'PAINT' else None
    return None


def _size_owner(scene):
    """The datablock holding the Radius: unified settings, or the brush itself."""
    ts = scene.tool_settings
    ups = ts.unified_paint_settings
    if ups.use_unified_size or ts.image_paint.brush is None:
        return ups
    return ts.image_paint.brush


def switch_paint_size(context, target):
    last = _size_watch["last_target"]
    if target is None or target == last:
        return
    scene = context.scene
    owner = _size_owner(scene)
    if last is not None:
        scene[SIZE_KEYS[last]] = owner.size
    saved = scene.get(SIZE_KEYS[target])
    if saved is not None and saved != owner.size:
        owner.size = int(saved)
    _size_watch["last_target"] = target


def _area_under_mouse(window, event):
    x, y = event.mouse_x, event.mouse_y
    for area in window.screen.areas:
        if area.x <= x < area.x + area.width and area.y <= y < area.y + area.height:
            return area
    return None


class SNA_OT_Paint_Size_Watcher(bpy.types.Operator):
    bl_idname = "sna.paint_size_watcher"
    bl_label = "Paint Size Watcher"
    bl_description = "Keeps separate brush sizes for 3D View and Image Editor painting"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        self._start = time.monotonic()
        self._win = context.window.as_pointer()
        # Wakes the watcher up even when idle, so it can end on time
        self._timer = context.window_manager.event_timer_add(2.0, window=context.window)
        _size_watch["running"].add(self._win)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _finish(self, context):
        _size_watch["running"].discard(self._win)
        try:
            context.window_manager.event_timer_remove(self._timer)
        except Exception:
            pass

    def modal(self, context, event):
        if not _size_watch["enabled"] or time.monotonic() - self._start > WATCHER_LIFETIME:
            self._finish(context)
            return {'FINISHED', 'PASS_THROUGH'}
        if event.type == 'MOUSEMOVE' and context.window and context.window.screen:
            try:
                area = _area_under_mouse(context.window, event)
                switch_paint_size(context, paint_size_target(context, area))
            except Exception as exc:
                print(str(exc) + " | Error in Paint_Size_Watcher")
        return {'PASS_THROUGH'}


def _ensure_size_watchers():
    if not _size_watch["enabled"]:
        return None
    wm = bpy.context.window_manager
    if wm is None:
        return 0.5
    for window in wm.windows:
        if window.as_pointer() in _size_watch["running"] or window.screen is None:
            continue
        try:
            with bpy.context.temp_override(window=window, screen=window.screen):
                bpy.ops.sna.paint_size_watcher('INVOKE_DEFAULT')
        except Exception as exc:
            print(str(exc) + " | Could not start Paint_Size_Watcher")
    return 0.5


@persistent
def _size_watch_load_pre(*args):
    # Loading a file removes the watchers without telling them
    _size_watch["running"].clear()
    _size_watch["last_target"] = None


def start_size_watch():
    _size_watch["enabled"] = True
    if _size_watch_load_pre not in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.append(_size_watch_load_pre)
    if not bpy.app.timers.is_registered(_ensure_size_watchers):
        bpy.app.timers.register(_ensure_size_watchers, first_interval=0.5, persistent=True)


def stop_size_watch():
    _size_watch["enabled"] = False   # running watchers end on their next event
    if bpy.app.timers.is_registered(_ensure_size_watchers):
        bpy.app.timers.unregister(_ensure_size_watchers)
    if _size_watch_load_pre in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(_size_watch_load_pre)


###############   PAINT TEXTURE SWITCHER (Shift+Q swap; the Shift+Tab list is under IMAGE LIST)
NON_PAINT_IMAGE_TYPES = {'RENDER_RESULT', 'COMPOSITING'}
PICK_HISTORY_SIZE = 2
_pick_history = []  # names of the images picked in the Shift+Tab list (and by Shift+Q), newest last


def _paint_obj(context):
    obj = context.active_object
    return obj if obj is not None and obj.type == 'MESH' else None


def _uses_material_slots(context):
    return (context.mode == 'PAINT_TEXTURE' and _paint_obj(context) is not None and
            context.scene.tool_settings.image_paint.mode == 'MATERIAL')


def current_paint_texture(context):
    """(material_index, image) currently painted on."""
    if _uses_material_slots(context):
        obj = _paint_obj(context)
        mat = obj.active_material
        if mat is None:
            return (obj.active_material_index, None)
        images = mat.texture_paint_images
        k = mat.paint_active_slot
        return (obj.active_material_index, images[k] if 0 <= k < len(images) else None)
    if context.mode == 'PAINT_TEXTURE':
        return (-1, context.scene.tool_settings.image_paint.canvas)
    space = context.space_data
    if space is not None and space.type == 'IMAGE_EDITOR':
        return (-1, space.image)
    return (-1, None)


def sync_image_editors(context, old_image, image):
    """Switch Image / UV Editors that show `old_image` (the texture painted on until now) to
    `image`. Editors showing any other image, and pinned editors, are left alone. (Blender
    also pins a UV Editor by itself when an image is picked in its dropdown by hand: unpin it
    once to make it follow. The add-on never changes an editor's pin state.)
    """
    if old_image is None or old_image == image:
        return
    for window in context.window_manager.windows:
        screen = window.screen
        if screen is None:
            continue
        for area in screen.areas:
            if area.type != 'IMAGE_EDITOR':
                continue
            space = area.spaces.active
            if space.image != old_image:
                continue
            pinned = getattr(space, "use_image_pin", False)
            if pinned:
                continue
            space.image = image
            if hasattr(space, "use_image_pin") and space.use_image_pin != pinned:
                space.use_image_pin = pinned
            area.tag_redraw()


def remember_image(image):
    if image.name in _pick_history:
        _pick_history.remove(image.name)
    _pick_history.append(image.name)
    del _pick_history[:-PICK_HISTORY_SIZE]


def selected_texture_nodes_images(context):
    """Images of the selected Image Texture nodes in the active material, top to bottom."""
    obj = _paint_obj(context)
    mat = obj.active_material if obj else None
    if mat is None or mat.node_tree is None:
        return []
    nodes = [n for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE' and n.select and n.image]
    nodes.sort(key=lambda n: (-n.location.y, n.location.x))
    images = []
    for n in nodes:
        if n.image not in images:
            images.append(n.image)
    return images


class SNA_OT_Swap_Paint_Texture(bpy.types.Operator):
    bl_idname = "sna.swap_paint_texture"
    bl_label = "Swap Image"
    bl_description = ("Switch between the last two images used: picked in the Shift+Tab list, by Shift+Q, "
                      "or the one painted on now (same effect as picking it again). The first time, "
                      "with nothing to go back to, it goes to the next selected Image Texture node of "
                      "the active material")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return picks_affect_objects(context) or _image_editor(context) is not None

    def execute(self, context):
        cur = current_image(context)
        if cur is not None:
            remember_image(cur)   # changed some other way: that counts as the newest
        hist = [img for img in (bpy.data.images.get(n) for n in _pick_history) if img is not None]
        from_history = len(hist) == PICK_HISTORY_SIZE
        if from_history:
            older, newer = hist
            target = older if cur == newer else newer
        else:
            images = selected_texture_nodes_images(context)
            if not images:
                self.report({'INFO'}, "Pick two images with Shift+Tab, or select Image Texture "
                                      "nodes in the Shader Editor")
                return {'CANCELLED'}
            k = images.index(cur) + 1 if cur in images else 0
            target = images[k % len(images)]
        status, notes = apply_image(context, target)
        if status == 'ASK':
            self.report({'INFO'}, "Selected object has no material: pick the image with Shift+Tab first")
            return {'CANCELLED'}
        remember_image(target)    # the next Shift+Q comes back here: only ever two images
        self.report({'INFO'}, f"{target.name}" + (": " + "; ".join(notes) if notes else ""))
        return {'FINISHED'}


###############   BLEND MODE PIE (RMB), Shift+X swap, Alt+X reset colors
BLEND_PIE_ID = "SNA_MT_Blend_Mode_Pie"
# Pie slots in Blender's order: W, E, S, N, NW, NE, SW, SE -> (label, enum identifiers to try)
BLEND_PIE_SLOTS = (
    ("Multiply", ("MUL", "MULTIPLY")),
    ("Color Dodge", ("COLORDODGE", "COLOR_DODGE")),
    ("Erase Alpha", ("ERASE_ALPHA",)),
    ("Mix", ("MIX",)),
    ("Overlay", ("OVERLAY",)),
    ("Add", ("ADD",)),
    ("Color", ("COLOR",)),
    ("Darken", ("DARKEN",)),
)
BLEND_HISTORY_SIZE = 2
_blend_history = []   # blend modes picked in the pie / with Shift+X, newest last


def resolve_blend_mode(brush, label, candidates):
    """Enum identifier of a blend mode on this Blender version (by identifier, then by name)."""
    items = brush.bl_rna.properties['blend'].enum_items
    ids = {it.identifier for it in items}
    for c in candidates:
        if c in ids:
            return c
    for it in items:
        if it.name == label:
            return it.identifier
    return None


def remember_blend_mode(mode):
    if mode in _blend_history:
        _blend_history.remove(mode)
    _blend_history.append(mode)
    del _blend_history[:-BLEND_HISTORY_SIZE]


def set_brush_blend(context, mode):
    brush = get_active_paint_brush(context)
    if brush is None:
        return False
    brush.blend = mode
    remember_blend_mode(mode)
    if context.screen:
        for area in context.screen.areas:
            area.tag_redraw()
    return True


class SNA_OT_Set_Blend_Mode(bpy.types.Operator):
    bl_idname = "sna.set_blend_mode"
    bl_label = "Set Blend Mode"
    bl_description = "Set the brush blend mode (picking the current one again goes back to Mix)"
    bl_options = {'REGISTER', 'UNDO'}

    mode: bpy.props.StringProperty(options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return get_active_paint_brush(context) is not None

    def execute(self, context):
        brush = get_active_paint_brush(context)
        target = 'MIX' if brush.blend == self.mode else self.mode
        set_brush_blend(context, target)
        return {'FINISHED'}


class SNA_OT_Swap_Blend_Mode(bpy.types.Operator):
    bl_idname = "sna.swap_blend_mode"
    bl_label = "Swap Blend Mode"
    bl_description = "Switch between the last two blend modes picked in the blend pie"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return in_paint_context(context) and get_active_paint_brush(context) is not None

    def execute(self, context):
        brush = get_active_paint_brush(context)
        ids = {it.identifier for it in brush.bl_rna.properties['blend'].enum_items}
        hist = [m for m in _blend_history if m in ids]
        cur = brush.blend
        if len(hist) == BLEND_HISTORY_SIZE:
            older, newer = hist
            target = older if cur == newer else newer
        elif len(hist) == 1 and (hist[0] != cur or cur != 'MIX'):
            target = 'MIX' if cur == hist[0] else hist[0]
        else:
            self.report({'INFO'}, "Pick a blend mode in the blend pie (right mouse) first")
            return {'CANCELLED'}
        set_brush_blend(context, target)
        name = brush.bl_rna.properties['blend'].enum_items[target].name
        self.report({'INFO'}, f"Blend: {name}")
        return {'FINISHED'}


class SNA_OT_Reset_Paint_Colors(bpy.types.Operator):
    bl_idname = "sna.reset_paint_colors"
    bl_label = "Reset Paint Colors"
    bl_description = "Set the primary color to black and the secondary color to white"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return in_paint_context(context)

    def execute(self, context):
        ups = context.scene.tool_settings.unified_paint_settings
        brush = get_active_paint_brush(context)
        owner = ups if (ups.use_unified_color or brush is None) else brush
        owner.color = (0.0, 0.0, 0.0)
        owner.secondary_color = (1.0, 1.0, 1.0)
        if context.screen:
            for area in context.screen.areas:
                area.tag_redraw()
        return {'FINISHED'}


class SNA_OT_Reload_Paint_Image(bpy.types.Operator):
    bl_idname = "sna.reload_paint_image"
    bl_label = "Reload Paint Image"
    bl_description = ("Reload the image being painted on from disk (unsaved painting on it is lost, "
                      "like Image > Reload in the Image Editor)")
    bl_options = {'REGISTER'}

    @classmethod
    def poll(cls, context):
        # 3D View Texture Paint only; in the Image Editor Blender's own Alt+R reloads
        space = context.space_data
        return context.mode == 'PAINT_TEXTURE' and space is not None and space.type == 'VIEW_3D'

    def execute(self, context):
        image = current_paint_texture(context)[1]
        if image is None:
            self.report({'WARNING'}, "No image being painted on")
            return {'CANCELLED'}
        if image.source == 'GENERATED' or not (image.filepath or image.packed_file):
            # reloading a never-saved image would wipe it back to the generated pattern
            self.report({'WARNING'}, f"'{image.name}' has no file on disk to reload from")
            return {'CANCELLED'}
        image.reload()
        if context.screen:
            for area in context.screen.areas:
                area.tag_redraw()
        self.report({'INFO'}, f"Reloaded {image.name}")
        return {'FINISHED'}


class SNA_MT_Blend_Mode_Pie(bpy.types.Menu):
    bl_idname = BLEND_PIE_ID
    bl_label = "Blend Mode"

    def draw(self, context):
        pie = self.layout.menu_pie()
        brush = get_active_paint_brush(context)
        if brush is None:
            pie.label(text="No active brush")
            return
        for label, candidates in BLEND_PIE_SLOTS:
            mode = resolve_blend_mode(brush, label, candidates)
            if mode is None:
                pie.separator()
                continue
            op = pie.operator("sna.set_blend_mode", text=label, depress=(brush.blend == mode))
            op.mode = mode


BRUSH_PANEL_ID = "SNA_PT_Brush_Settings_86BC5"
BRUSH_POPUP_WIDTH = 200     # px, same as Blender's default popover width (10 UI units)
HOLD_CLOSE_TIME = 0.3       # hold S longer than this and the panel closes on release
BRUSH_POPUP_HEIGHT = 440    # px, rough height of the S panel (to center it on the cursor)


class SNA_OT_Brush_Settings_Popup(bpy.types.Operator):
    """The S brush settings panel as a popup that closes when the mouse moves away from it
    (Blender has no way for add-ons to close a stay-open popup, this kind can be closed)"""
    bl_idname = "sna.brush_settings_popup"
    bl_label = "Brush Settings"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        return invoke_popup_centered(self, context, event, BRUSH_POPUP_WIDTH, BRUSH_POPUP_HEIGHT)

    def draw(self, context):
        SNA_PT_Brush_Settings_86BC5.draw(self, context)

    def execute(self, context):
        return {'FINISHED'}


def _ui_px_scale(context):
    """Blender's UI scale factor (what popup widths are multiplied by)."""
    system = getattr(context.preferences, "system", None)
    scale = getattr(system, "ui_scale", None)
    if not scale:
        try:
            scale = float(context.preferences.view.ui_scale)
        except Exception:
            scale = 1.0
    return float(scale)


def invoke_popup_centered(op, context, event, width, height):
    """invoke_popup with the popup centered on the cursor. Blender puts the popup's top-left at
    the cursor position it knows (window.eventstate), so move the cursor up-left by half the
    estimated size, open it, then put the cursor back (no mouse event needed for this)."""
    wm, window = context.window_manager, context.window
    if window is None or event is None:
        return wm.invoke_popup(op, width=width)
    scale = _ui_px_scale(context)
    x, y = event.mouse_x, event.mouse_y
    tx = int(max(0, x - width * scale / 2))
    ty = int(min(window.height - 1, y + height * scale / 2))
    try:
        window.cursor_warp(tx, ty)
        return wm.invoke_popup(op, width=width)
    finally:
        window.cursor_warp(x, y)


def close_popup_by_cursor(window, x, y, then=None):
    """Close a popup that closes on mouse-away: move the cursor to the far window corner
    (Blender sees the mouse leave the popup and closes it), then put it back and call `then`."""
    far_x = 0 if x > window.width / 2 else window.width - 1
    far_y = 0 if y > window.height / 2 else window.height - 1
    window.cursor_warp(far_x, far_y)

    def put_back():
        try:
            window.cursor_warp(x, y)
            if then is not None:
                then()
        except (ReferenceError, RuntimeError) as exc:
            print(str(exc) + " | Quick Paint Settings: popup switch failed")
        return None
    bpy.app.timers.register(put_back, first_interval=0.05)


class SNA_OT_Call_Paint_Popup(bpy.types.Operator):
    """Open one of the add-on's popups (or the blend mode pie), only where painting happens
    (else the key passes through to Blender). For the brush panel: tap the key to keep it open,
    hold it longer than HOLD_CLOSE_TIME and it closes on release"""
    bl_idname = "sna.call_paint_popup"
    bl_label = "Quick Paint Popup"
    bl_options = {'INTERNAL'}

    # SKIP_SAVE: Blender would otherwise reuse the last-used values for any property a hotkey
    # doesn't set, so e.g. S inherited pie_only from right-click and opened the blend pie.
    panel: bpy.props.StringProperty(options={'SKIP_SAVE'})
    keep_open: bpy.props.BoolProperty(default=True, options={'SKIP_SAVE'})
    texture_only: bpy.props.BoolProperty(default=False, options={'SKIP_SAVE'})
    pie_only: bpy.props.BoolProperty(default=False, options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return in_paint_context(context)

    def invoke(self, context, event):
        if self.texture_only and not is_texture_paint(context):
            return {'PASS_THROUGH'}
        if self.pie_only:
            # In an Image Editor only while it's in Paint mode (keep RMB menus in View / UV)
            space = context.space_data
            if space is not None and space.type == 'IMAGE_EDITOR' and not image_editor_painting(context):
                return {'PASS_THROUGH'}
            bpy.ops.wm.call_menu_pie('INVOKE_DEFAULT', name=BLEND_PIE_ID)
            return {'FINISHED'}
        if self.panel != BRUSH_PANEL_ID:
            bpy.ops.wm.call_panel('INVOKE_DEFAULT', name=self.panel, keep_open=self.keep_open)
            return {'FINISHED'}
        # Brush panel: open it, then watch the key. Added after the popup, so this handler sees
        # the key release before the popup does.
        bpy.ops.sna.brush_settings_popup('INVOKE_DEFAULT')
        self._key = event.type
        self._t0 = time.monotonic()
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        if event.type == self._key:
            if event.value == 'RELEASE':
                if time.monotonic() - self._t0 > HOLD_CLOSE_TIME and context.window:
                    close_popup_by_cursor(context.window, event.mouse_x, event.mouse_y)
                return {'FINISHED'}
            return {'RUNNING_MODAL'}            # auto-repeat while held
        if event.type == 'WINDOW_DEACTIVATE' or time.monotonic() - self._t0 > 120.0:
            return {'FINISHED', 'PASS_THROUGH'}  # release missed (focus lost): stop watching
        return {'PASS_THROUGH'}


###############   IMAGE LIST (Shift+Tab: Image Editor in any mode, 3D View in Texture Paint)
# One list of every image. Picking one:
#  - Image Editor: shows it there (in Paint mode, that's what the editor paints on).
#  - Texture Paint, Single Image mode: becomes the canvas.
#  - Texture Paint, Material mode: becomes the active Image Texture node (= paint slot) of the
#    active material of the active object and of every other selected mesh object; a node is
#    added when the material has none with that image. Objects with no material: asks first,
#    Single Image (switches the mode) or Material (new material named after the object).
# Image / UV Editors that showed the texture painted until then follow it (sync_image_editors).
# It's a mouse-away popup (invoke_popup) so a pick can close it (close_popup_by_cursor).
IMAGE_POPUP_WIDTH = 300     # px, room for the fake user / delete buttons
NO_MATERIAL_MENU_ID = "SNA_MT_No_Material_Choice"
_pending_pick = {"image": ""}   # image waiting for the Single Image / Material answer
_list_origin = {"xy": None}     # top center of the open image list: the question opens there
# Images / Materials tab: WindowManager.qps_list_materials (a property, so changing it from a
# button inside the popup makes Blender rebuild the popup in place; closing and reopening it
# left a duplicate when the old one didn't close)


def _image_editor(context):
    space = context.space_data
    return space if space is not None and space.type == 'IMAGE_EDITOR' else None


def browse_images():
    return [img for img in bpy.data.images if img.type not in NON_PAINT_IMAGE_TYPES]


def show_in_image_editor(space, image):
    """Show `image` in this Image Editor, keeping its pin state (Blender auto-pins on assign)."""
    if space.image == image:
        return
    pinned = getattr(space, "use_image_pin", False)
    space.image = image
    if hasattr(space, "use_image_pin") and space.use_image_pin != pinned:
        space.use_image_pin = pinned


def _ui_scale(context):
    try:
        return float(context.preferences.view.ui_scale)
    except Exception:
        return 1.0


def paint_target_objects(context):
    """Active mesh object first, then the other selected mesh objects."""
    active = _paint_obj(context)
    objs = [active] if active is not None else []
    for obj in getattr(context, "selected_objects", None) or []:
        if obj.type == 'MESH' and obj not in objs:
            objs.append(obj)
    return objs


def has_material(obj):
    return any(slot.material is not None for slot in obj.material_slots)


def fallback_material_index(obj):
    """Slot to use when the active slot is empty: the first slot with a material that faces
    use, else the first slot with a material; None when every slot is empty."""
    with_mat = [i for i, slot in enumerate(obj.material_slots) if slot.material is not None]
    if not with_mat:
        return None
    used = set()
    try:
        polys = obj.data.polygons
        indices = array.array('i', [0]) * len(polys)
        polys.foreach_get("material_index", indices)
        used = set(indices)
    except Exception:
        pass
    return next((i for i in with_mat if i in used), with_mat[0])


def effective_material(obj):
    """The active material, or (active slot empty) the one a pick would switch to."""
    if obj is None:
        return None
    mat = obj.active_material
    if mat is not None:
        return mat
    i = fallback_material_index(obj)
    return obj.material_slots[i].material if i is not None else None


def ensure_active_slot(obj):
    """Active slot empty but another slot has a material: make that slot active (Blender can't
    paint on an empty slot). Returns the material switched to, else None."""
    if obj.active_material is not None:
        return None
    i = fallback_material_index(obj)
    if i is None:
        return None
    obj.active_material_index = i
    return obj.material_slots[i].material


# Nodes this add-on puts in materials carry this custom property, so deleting their image from
# the Shift+Tab list can take them out too (nodes you made yourself are left alone).
QPS_NODE_TAG = "qps_node"


def remove_tracked_nodes(image):
    """Remove the Image Texture nodes the add-on added for `image` from every material, with
    the helper nodes it added after them (Normal Map, Separate Color) once nothing else feeds
    them. Returns how many nodes were removed."""
    removed = 0
    for mat in bpy.data.materials:
        tree = getattr(mat, "node_tree", None)
        if tree is None:
            continue
        doomed = [n for n in tree.nodes
                  if n.type == 'TEX_IMAGE' and n.image == image and n.get(QPS_NODE_TAG)]
        if not doomed:
            continue
        helpers = []
        for node in doomed:
            for link in tree.links:
                h = link.to_node
                if link.from_node != node or not h.get(QPS_NODE_TAG) or h in helpers:
                    continue
                feeders = {l.from_node for l in tree.links if l.to_node == h}
                if feeders <= set(doomed):
                    helpers.append(h)
        for node in doomed + helpers:
            tree.nodes.remove(node)
            removed += 1
    return removed


def ensure_image_node(mat, image):
    """The material's Image Texture node showing `image`, added (below the others) if missing."""
    if getattr(mat, "node_tree", None) is None and hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nodes = mat.node_tree.nodes
    tex_nodes = [n for n in nodes if n.type == 'TEX_IMAGE']
    for node in tex_nodes:
        if node.image == image:
            return node, False
    node = nodes.new('ShaderNodeTexImage')
    node.image = image
    node[QPS_NODE_TAG] = True
    if tex_nodes:
        node.location = (min(n.location.x for n in tex_nodes), min(n.location.y for n in tex_nodes) - 300)
    else:
        others = list(n for n in nodes if n != node)
        x = min((n.location.x for n in others), default=0.0)
        node.location = (x - 350, 300)
    return node, True


def _main_bsdf(mat):
    """Principled BSDF feeding the Material Output (else the first one), or None."""
    nodes = mat.node_tree.nodes
    bsdfs = [n for n in nodes if n.type == 'BSDF_PRINCIPLED']
    for link in mat.node_tree.links:
        if link.to_node.type == 'OUTPUT_MATERIAL' and link.from_node in bsdfs:
            return link.from_node
    return bsdfs[0] if bsdfs else None


def wire_to_base_color(mat, node):
    """Connect the image node's Color to the Principled BSDF's Base Color (replacing what was
    plugged in there). Returns False when the material has no Principled BSDF."""
    bsdf = _main_bsdf(mat)
    if bsdf is None or "Base Color" not in bsdf.inputs:
        return False
    base = bsdf.inputs["Base Color"]
    if any(link.from_node == node and link.to_socket == base for link in mat.node_tree.links):
        return True
    mat.node_tree.links.new(node.outputs["Color"], base)
    return True


IMAGE_EXTS = ('.png', '.jpg', '.jpeg', '.tga', '.tif', '.tiff', '.exr', '.bmp', '.webp', '.hdr', '.psd')


def texture_suffix(image):
    """Map type from the image name's suffix: '_c' albedo, '_n' normal, '_raom' roughness /
    AO / metal in R / G / B. Ignores the file extension and Blender's '.001' copies."""
    base = re.sub(r'\.\d{3}$', '', image.name).lower()
    root, ext = os.path.splitext(base)
    if ext in IMAGE_EXTS:
        base = root
    for suffix in ('_raom', '_c', '_n'):
        if base.endswith(suffix):
            return suffix
    return None


def _helper_after(mat, node, node_type, bl_idname, input_name):
    """The node of `node_type` the image's Color already feeds, else a new one to its right."""
    tree = mat.node_tree
    for link in tree.links:
        if link.from_node == node and link.to_node.type == node_type:
            return link.to_node
    helper = tree.nodes.new(bl_idname)
    helper[QPS_NODE_TAG] = True
    helper.location = (node.location.x + 300, node.location.y)
    tree.links.new(node.outputs["Color"], helper.inputs[input_name])
    return helper


def _link_once(mat, out_socket, in_socket):
    if not any(l.from_socket == out_socket and l.to_socket == in_socket for l in mat.node_tree.links):
        mat.node_tree.links.new(out_socket, in_socket)


def wire_by_suffix(mat, node, image):
    """Connect the image node to the main Principled BSDF by its name's suffix. Returns a short
    description of what was wired, or None (no known suffix / no Principled BSDF)."""
    kind = texture_suffix(image)
    if kind is None:
        return None
    if kind == '_c':
        return "Base Color" if wire_to_base_color(mat, node) else None
    bsdf = _main_bsdf(mat)
    if bsdf is None:
        return None
    try:
        image.colorspace_settings.name = 'Non-Color'   # data, not color
    except (AttributeError, TypeError):
        pass
    if kind == '_n':
        if "Normal" not in bsdf.inputs:
            return None
        normal_map = _helper_after(mat, node, 'NORMAL_MAP', 'ShaderNodeNormalMap', "Color")
        _link_once(mat, normal_map.outputs["Normal"], bsdf.inputs["Normal"])
        return "Normal (through a Normal Map node, Non-Color)"
    wired = [(out, inp) for out, inp in (("Red", "Roughness"), ("Blue", "Metallic"))
             if inp in bsdf.inputs]
    if not wired:
        return None
    separate = _helper_after(mat, node, 'SEPARATE_COLOR', 'ShaderNodeSeparateColor', "Color")
    for out, inp in wired:
        _link_once(mat, separate.outputs[out], bsdf.inputs[inp])
    return "Roughness (R) and Metallic (B) through Separate Color, Non-Color"


def active_material_image(obj):
    """Image of the active Image Texture node / paint slot of the object's active material."""
    mat = effective_material(obj)
    if mat is None or getattr(mat, "node_tree", None) is None:
        return None
    node = mat.node_tree.nodes.active
    if node is not None and node.type == 'TEX_IMAGE' and node.image is not None:
        return node.image
    images = list(mat.texture_paint_images)
    k = mat.paint_active_slot
    return images[k] if 0 <= k < len(images) else None


def picks_affect_objects(context):
    """Picks paint / assign on objects: Texture Paint (any editor) or Object Mode in the 3D View."""
    space = context.space_data
    in_3d_object_mode = context.mode == 'OBJECT' and space is not None and space.type == 'VIEW_3D'
    return (context.mode == 'PAINT_TEXTURE' or in_3d_object_mode) and bool(paint_target_objects(context))


def new_material_for(obj, image):
    """Material named after the object, with an Image Texture node (wired to Base Color)."""
    mat = bpy.data.materials.new(name=obj.name)
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    node, _ = ensure_image_node(mat, image)
    wire_to_base_color(mat, node)
    if len(obj.data.materials) == 0:
        obj.data.materials.append(mat)
    else:
        obj.active_material = mat         # fills the active (empty) slot
    return mat


def make_active_paint_node(mat, node):
    """Active node = paint slot. The slot index follows once Blender refreshes the slots."""
    mat.node_tree.nodes.active = node
    images = list(mat.texture_paint_images)
    if node.image in images:
        mat.paint_active_slot = images.index(node.image)


def refresh_after_pick(context, mats, objs, image):
    """Make the 3D View show the change right away: tag the materials / objects for update,
    let Blender rebuild the paint slots (re-setting the Texture Slots mode does that for the
    active object), point the active slot at the image and redraw the editors."""
    for mat in mats:
        for data in (getattr(mat, "node_tree", None), mat):
            if data is not None:
                try:
                    data.update_tag()
                except Exception:
                    pass
    for obj in objs:
        try:
            obj.update_tag()
        except Exception:
            pass
    if context.mode == 'PAINT_TEXTURE':
        ip = context.scene.tool_settings.image_paint
        try:
            ip.mode = ip.mode            # Blender refreshes the active object's paint slots here
        except Exception:
            pass
        active = _paint_obj(context)
        mat = active.active_material if active is not None else None
        if mat is not None:
            images = list(mat.texture_paint_images)
            if image in images and mat.paint_active_slot != images.index(image):
                mat.paint_active_slot = images.index(image)
    for window in context.window_manager.windows:
        if window.screen is None:
            continue
        for area in window.screen.areas:
            if area.type in {'VIEW_3D', 'IMAGE_EDITOR', 'NODE_EDITOR'}:
                area.tag_redraw()


def uses_material_behaviour(context):
    """Object Mode always works on materials; Texture Paint follows the Texture Slots mode."""
    return context.mode == 'OBJECT' or context.scene.tool_settings.image_paint.mode == 'MATERIAL'


def current_image(context):
    """The image a pick would replace: Image Editor image, painted image, or the active image
    node of the active object's material."""
    space = _image_editor(context)
    if not picks_affect_objects(context):
        return space.image if space is not None else None
    if uses_material_behaviour(context):
        return active_material_image(_paint_obj(context))
    return context.scene.tool_settings.image_paint.canvas


def apply_image(context, image, no_material='ASK', material_name=""):
    """What picking `image` does here. Returns ('ASK', []) when objects have no material and
    no_material is 'ASK', else ('DONE', notes). Objects with no material get: 'IMAGE' Single
    Image mode, 'MATERIAL' a new material named after them, 'EXISTING' the material
    `material_name`."""
    notes = []
    space = _image_editor(context)
    if picks_affect_objects(context):
        ip = context.scene.tool_settings.image_paint
        old = current_image(context)
        if old is None and space is not None:
            old = space.image
        objs = paint_target_objects(context)
        material = uses_material_behaviour(context)
        if material:
            missing = [o for o in objs if not has_material(o)]
            if missing and no_material == 'ASK':
                return 'ASK', []
            existing = bpy.data.materials.get(material_name) if no_material == 'EXISTING' else None
            if missing and no_material == 'IMAGE':
                ip.mode = 'IMAGE'
                material = False
            elif missing and existing is not None:
                for obj in missing:            # the chosen material; the image node is added below
                    if len(obj.material_slots) == 0:
                        obj.data.materials.append(existing)
                    else:
                        obj.active_material = existing
            else:
                for obj in missing:
                    new_material_for(obj, image)
            if material:
                for obj in objs:
                    switched = ensure_active_slot(obj)
                    if switched is not None:
                        notes.append(f"{obj.name}: the active material slot was empty, "
                                     f"switched to '{switched.name}'")
        if not material:
            ip.canvas = image
        else:
            added = unwired = 0
            done, mats = set(), []
            for obj in objs:
                mat = obj.active_material
                if mat is None or mat.name in done:
                    continue
                done.add(mat.name)
                mats.append(mat)
                node, new = ensure_image_node(mat, image)
                added += new
                if not wire_to_base_color(mat, node):
                    unwired += 1
                make_active_paint_node(mat, node)
            refresh_after_pick(context, mats, objs, image)
            if added:
                notes.append(f"added an Image Texture node to {added} material(s)")
            if unwired:
                notes.append(f"{unwired} material(s) have no Principled BSDF to wire into")
        sync_image_editors(context, old, image)
    if space is not None:
        show_in_image_editor(space, image)
    if context.screen:
        for area in context.screen.areas:
            area.tag_redraw()
    return 'DONE', notes


def start_rename(context, kind, name):
    """Ctrl+click on a name: that row becomes a text field inside the list (the list redraws
    in place). WindowManager.qps_renaming holds "IMAGE:name" / "MATERIAL:name"."""
    context.window_manager.qps_renaming = f"{kind}:{name}"


class SNA_OT_Pick_Image(bpy.types.Operator):
    bl_idname = "sna.pick_image"
    bl_label = "Use Image"
    bl_description = ("Image Editor: show this image. Texture Paint: paint on it (Single Image: canvas; "
                      "Material: active Image Texture node of the selected objects, added if missing). "
                      "Ctrl+click: rename")
    bl_options = {'REGISTER', 'UNDO'}

    image_name: bpy.props.StringProperty(options={'SKIP_SAVE'})
    no_material: bpy.props.EnumProperty(
        items=[('ASK', "Ask", ""), ('IMAGE', "Single Image", ""), ('MATERIAL', "Material", ""),
               ('EXISTING', "Existing Material", "")],
        default='ASK', options={'SKIP_SAVE'})
    material_name: bpy.props.StringProperty(options={'SKIP_SAVE'})   # for 'EXISTING'

    def execute(self, context):
        self._needs_choice = False
        image = bpy.data.images.get(self.image_name)
        if image is None:
            self.report({'WARNING'}, f"Image '{self.image_name}' not found")
            return {'CANCELLED'}
        status, notes = apply_image(context, image, self.no_material, self.material_name)
        if status == 'ASK':
            self._needs_choice = True
            return {'CANCELLED'}
        remember_image(image)
        if notes:
            self.report({'INFO'}, f"'{image.name}': " + "; ".join(notes))
        return {'FINISHED'}

    def invoke(self, context, event):
        if event.ctrl and self.no_material == 'ASK':
            start_rename(context, 'IMAGE', self.image_name)
            return {'CANCELLED'}
        result = self.execute(context)
        if self.no_material != 'ASK':
            return result                       # picked in the Single Image / Material menu
        # The list stays open after a pick (closing it from an add-on isn't reliable on every OS)
        window = context.window
        if self._needs_choice and window:
            _pending_pick["image"] = self.image_name
            # the question opens at the top of the list (popups open where Blender thinks the
            # cursor is: move it there, open, move it back)
            x, y = _list_origin["xy"] or (event.mouse_x, event.mouse_y)
            try:
                window.cursor_warp(x, y)
                bpy.ops.wm.call_menu('INVOKE_DEFAULT', name=NO_MATERIAL_MENU_ID)
            finally:
                window.cursor_warp(event.mouse_x, event.mouse_y)
            return {'CANCELLED'}
        return result


class SNA_MT_No_Material_Choice(bpy.types.Menu):
    bl_idname = NO_MATERIAL_MENU_ID
    bl_label = "No Material"

    def draw(self, context):
        layout = self.layout
        name = _pending_pick["image"]
        missing = [o.name for o in paint_target_objects(context) if not has_material(o)]
        if len(missing) == 1:
            layout.label(text=f"{missing[0]}  has no material.")
        else:
            layout.label(text=f"{len(missing)} objects have no material.")
        layout.label(text=f"Paint '{name}' as:")
        op = layout.operator("sna.pick_image", text="Single Image", icon='IMAGE_DATA')
        op.image_name = name
        op.no_material = 'IMAGE'
        op = layout.operator("sna.pick_image", text="New material", icon='MATERIAL')
        op.image_name = name
        op.no_material = 'MATERIAL'
        # or one of the existing materials (the image is added there as the active node)
        mats = [m for m in bpy.data.materials if not getattr(m, "is_grease_pencil", False)]
        if mats:
            layout.separator()
            for mat in mats:
                op = layout.operator("sna.pick_image", text=mat.name, icon_value=layout.icon(mat))
                op.image_name = name
                op.no_material = 'EXISTING'
                op.material_name = mat.name


class SNA_OT_Add_Image_Node(bpy.types.Operator):
    bl_idname = "sna.add_image_node"
    bl_label = "Add as Node"
    bl_description = ("Add this image as an Image Texture node to the active object's material "
                      "(doesn't change what you paint on). Wired by its name's suffix: _c Base "
                      "Color, _n Normal (Normal Map node, Non-Color), _raom Roughness from R "
                      "and Metallic from B (Separate Color, Non-Color)")
    bl_options = {'REGISTER', 'UNDO'}

    image_name: bpy.props.StringProperty(options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return effective_material(context.active_object) is not None

    def execute(self, context):
        image = bpy.data.images.get(self.image_name)
        if image is None:
            self.report({'WARNING'}, f"Image '{self.image_name}' not found")
            return {'CANCELLED'}
        mat = effective_material(context.active_object)
        node, new = ensure_image_node(mat, image)
        wired = wire_by_suffix(mat, node, image)
        for n in mat.node_tree.nodes:
            n.select = n == node              # selected (not made active: the paint slot stays)
        for data in (mat.node_tree, mat):
            try:
                data.update_tag()
            except Exception:
                pass
        for window in context.window_manager.windows:
            if window.screen is not None:
                for area in window.screen.areas:
                    if area.type == 'NODE_EDITOR':
                        area.tag_redraw()
        if new:
            text = f"Added '{image.name}' to {mat.name}"
        else:
            text = f"'{image.name}' is already a node in {mat.name} (selected it)"
        if wired:
            text += f", wired to {wired}"
        self.report({'INFO'}, text)
        return {'FINISHED'}


class SNA_AddonPreferences(bpy.types.AddonPreferences):
    bl_idname = __name__

    delete_prompt: bpy.props.BoolProperty(
        name="Delete prompt",
        description="Ask before deleting an image or material from the Shift+Tab list. "
                    "Off: delete right away",
        default=False,
    )
    keep_brush_on_undo: bpy.props.BoolProperty(
        name="Keep brush on undo",
        description="Ctrl+Z / Shift+Ctrl+Z undo strokes without switching back to the brush you "
                    "had earlier (Blender's undo restores it along with the painting)",
        default=True,
    )

    def draw(self, context):
        self.layout.prop(self, "delete_prompt")
        self.layout.prop(self, "keep_brush_on_undo")


def addon_preferences(context):
    addon = context.preferences.addons.get(__name__)
    return addon.preferences if addon else None


def delete_prompt_enabled(context):
    prefs = addon_preferences(context)
    return False if prefs is None else prefs.delete_prompt


# ---- Keep the brush on undo: Blender's undo of a stroke also brings back the brush (and its
# tool) that was active at an earlier undo step, since brush switches aren't undo steps of their
# own. The brush in use before undo / redo is noted and activated again afterwards.
_PAINT_MODES = {'PAINT_TEXTURE': "image_paint", 'PAINT_VERTEX': "vertex_paint",
                'PAINT_WEIGHT': "weight_paint", 'SCULPT': "sculpt"}
_brush_before_undo = {}


def _active_paint(context):
    """(paint settings name, paint settings) for the paint mode in use, or (None, None)."""
    ts = getattr(context, "tool_settings", None) or getattr(context.scene, "tool_settings", None)
    if ts is None:
        return None, None
    name = _PAINT_MODES.get(getattr(context, "mode", None))
    if name is None:
        space = getattr(context, "space_data", None)
        if getattr(space, "type", None) == 'IMAGE_EDITOR' and getattr(space, "ui_mode", None) == 'PAINT':
            name = "image_paint"
    paint = getattr(ts, name, None) if name else None
    return (name, paint) if paint is not None else (None, None)


def _brush_reference(paint):
    ref = getattr(paint, "brush_asset_reference", None)
    if ref is None:
        return None
    return (ref.asset_library_type, ref.asset_library_identifier, ref.relative_asset_identifier)


def _brush_name(paint):
    brush = getattr(paint, "brush", None)
    return brush.name_full if brush is not None else None


@persistent
def _keep_brush_undo_pre(*_args):
    _brush_before_undo.clear()
    try:
        context = bpy.context
        prefs = addon_preferences(context)
        if prefs is not None and not prefs.keep_brush_on_undo:
            return
        name, paint = _active_paint(context)
        ref = _brush_reference(paint) if paint is not None else None
        if ref is not None:
            _brush_before_undo.update(paint=name, ref=ref, brush=_brush_name(paint))
    except Exception:
        pass


UNDO_WATCH_TIME = 0.5        # seconds after an undo to watch for the brush being switched back
UNDO_WATCH_STEP = 0.02
_undo_watch = {}


@persistent
def _keep_brush_undo_post(*_args):
    """Blender may switch the brush back during the undo or a moment after (when the tool
    system refreshes), so the brush is checked for a short while after the undo."""
    if not _brush_before_undo:
        return
    _undo_watch.clear()
    _undo_watch.update(_brush_before_undo, left=UNDO_WATCH_TIME)
    _brush_before_undo.clear()
    if not bpy.app.timers.is_registered(_watch_brush_after_undo):
        bpy.app.timers.register(_watch_brush_after_undo, first_interval=0.0)


def _watch_brush_after_undo():
    if not _undo_watch:
        return None
    if _restore_brush(_undo_watch):
        _undo_watch.clear()          # switched back: done
        return None
    _undo_watch["left"] -= UNDO_WATCH_STEP
    if _undo_watch["left"] <= 0:
        _undo_watch.clear()
        return None
    return UNDO_WATCH_STEP


def _paint_areas():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type in {'VIEW_3D', 'IMAGE_EDITOR'}:
                region = next((r for r in area.regions if r.type == 'WINDOW'), None)
                if region is not None:
                    yield window, area, region


def _restore_brush(before):
    """Activate the brush noted before the undo again, from an area painting in that mode.
    True once it had to (or failed to), False while the brush is still the noted one."""
    library_type, library_id, relative_id = before["ref"]
    for window, area, region in _paint_areas():
        try:
            with bpy.context.temp_override(window=window, area=area, region=region):
                name, paint = _active_paint(bpy.context)
                if paint is None or name != before["paint"]:
                    continue
                # the asset reference and the brush itself: undo may swap either
                if _brush_reference(paint) == before["ref"] and _brush_name(paint) == before["brush"]:
                    return False
                bpy.ops.brush.asset_activate(asset_library_type=library_type,
                                             asset_library_identifier=library_id,
                                             relative_asset_identifier=relative_id)
                print(f"Quick Paint Settings: undo switched the brush, kept '{relative_id.rsplit('/', 1)[-1]}'")
                return True
        except Exception as exc:
            print("Quick Paint Settings: couldn't keep the brush after undo:", exc)
            return True
    return False


_UNDO_HANDLERS = (("undo_pre", _keep_brush_undo_pre), ("undo_post", _keep_brush_undo_post),
                  ("redo_pre", _keep_brush_undo_pre), ("redo_post", _keep_brush_undo_post))


def register_keep_brush_on_undo():
    for attr, fn in _UNDO_HANDLERS:
        handlers = getattr(bpy.app.handlers, attr)
        if fn not in handlers:
            handlers.append(fn)


def unregister_keep_brush_on_undo():
    for attr, fn in _UNDO_HANDLERS:
        handlers = getattr(bpy.app.handlers, attr)
        if fn in handlers:
            handlers.remove(fn)
    _brush_before_undo.clear()
    _undo_watch.clear()
    if bpy.app.timers.is_registered(_watch_brush_after_undo):
        bpy.app.timers.unregister(_watch_brush_after_undo)


class SNA_OT_Delete_Image(bpy.types.Operator):
    bl_idname = "sna.delete_image"
    bl_label = "Delete Image"
    bl_description = ("Delete this image from the file (it's removed from every material and editor using "
                      "it). The nodes this add-on added for it are deleted too")
    bl_options = {'REGISTER', 'UNDO'}

    image_name: bpy.props.StringProperty(options={'SKIP_SAVE'})

    def invoke(self, context, event):
        image = bpy.data.images.get(self.image_name)
        if image is None:
            return {'CANCELLED'}
        if not delete_prompt_enabled(context):
            return self.execute(context)
        message = f"Delete '{image.name}'?"
        if image.is_dirty:
            message += " Its unsaved painting will be lost."
        wm = context.window_manager
        try:
            return wm.invoke_confirm(self, event, title="Delete Image", message=message,
                                     confirm_text="Delete", icon='WARNING')
        except TypeError:       # older signature without title / message
            return wm.invoke_confirm(self, event)

    def execute(self, context):
        image = bpy.data.images.get(self.image_name)
        if image is None:
            self.report({'WARNING'}, f"Image '{self.image_name}' not found")
            return {'CANCELLED'}
        name = image.name
        nodes = remove_tracked_nodes(image)   # the nodes the add-on added for it go too
        bpy.data.images.remove(image)
        if context.screen:
            for area in context.screen.areas:
                area.tag_redraw()
        self.report({'INFO'}, f"Deleted {name}" +
                    (f" and its {nodes} node{'s' if nodes != 1 else ''}" if nodes else ""))
        return {'FINISHED'}


def assign_material(context, mat):
    """Put `mat` in the active slot of the active object and every other selected mesh object
    (a slot is added when the object has none). Returns the number of objects changed."""
    objs = paint_target_objects(context)
    old = current_image(context) if picks_affect_objects(context) else None
    for obj in objs:
        if len(obj.material_slots) == 0:
            obj.data.materials.append(mat)
        else:
            obj.active_material = mat
    image = active_material_image(_paint_obj(context))
    refresh_after_pick(context, [mat], objs, image)
    if image is not None:
        sync_image_editors(context, old, image)
    return len(objs)


class SNA_OT_Pick_Material(bpy.types.Operator):
    bl_idname = "sna.pick_material"
    bl_label = "Assign Material"
    bl_description = "Assign this material to the active slot of the selected objects. Ctrl+click: rename"
    bl_options = {'REGISTER', 'UNDO'}

    material_name: bpy.props.StringProperty(options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return bool(paint_target_objects(context))

    def execute(self, context):
        mat = bpy.data.materials.get(self.material_name)
        if mat is None:
            self.report({'WARNING'}, f"Material '{self.material_name}' not found")
            return {'CANCELLED'}
        n = assign_material(context, mat)
        self.report({'INFO'}, f"{mat.name} assigned to {n} object(s)")
        return {'FINISHED'}

    def invoke(self, context, event):
        if event.ctrl:
            start_rename(context, 'MATERIAL', self.material_name)
            return {'CANCELLED'}
        return self.execute(context)          # the list stays open after a pick


# Pixel Grid = Pixeluv's TD grid checker (same code as Pixeluv.make_checker, so both add-ons
# make the identical image for a given size).
# Light squares of the TD grid checker: share of each grey level 100..139 (measured on the
# TD_GRID_128 texture: per-pixel noise, darker values rarer)
CHECKER_LIGHT_HIST = (77, 91, 22, 46, 25, 75, 85, 36, 98, 46, 104, 65, 100, 81, 145, 75, 171, 97, 208, 94,
                      208, 136, 206, 149, 364, 112, 289, 128, 295, 146, 398, 248, 421, 388, 199, 335, 171,
                      361, 971, 926)


def make_checker(W, H, seed=7):
    """TD grid checker as an H x W x 4 float array (row 0 = bottom, like Blender's pixels):
    1-pixel squares, dark (44-46, 41, 41) / light grey 100..139 with per-pixel noise. The same
    size always gives the same image."""
    import numpy as np
    rng = np.random.default_rng(seed + 1000 * W + H)
    hist = np.array(CHECKER_LIGHT_HIST, dtype=float)
    light = 100 + rng.choice(len(hist), size=(H, W), p=hist / hist.sum())
    dark_r = 44 + rng.integers(0, 3, size=(H, W))
    yy, xx = np.mgrid[0:H, 0:W]
    is_light = ((xx + yy) % 2) == 1
    out = np.empty((H, W, 4), dtype=np.float32)
    out[..., 0] = np.where(is_light, light, dark_r)
    out[..., 1] = np.where(is_light, light, 41)
    out[..., 2] = np.where(is_light, light, 41)
    out[..., :3] /= 255.0
    out[..., 3] = 1.0
    return out


def _double_or_halve(op, key):
    """Size arrows (as in Pixeluv): one step up from the last value doubles it, one step down
    halves it; any other value (typed) is kept as it is."""
    new = getattr(op, key)
    old = getattr(op, key + "_prev")
    if new == old + 1:
        val = min(16384, old * 2)
    elif new == old - 1 and old > 1:
        val = max(1, old // 2)
    else:
        val = max(1, new)
    setattr(op, key + "_prev", val)
    if val != new:
        setattr(op, key, val)        # runs this again with new == val: kept as is


def _set_size(op, key, val):
    setattr(op, key + "_prev", val)   # so that side's own update keeps it as typed
    setattr(op, key, val)


def _size_changed(op, key):
    """X or Y changed: arrows double / halve. Link XY: the other side gets the same value.
    Link Proportions: the other side is scaled by the same factor."""
    old = getattr(op, key + "_prev")
    _double_or_halve(op, key)
    other = 'height' if key == 'width' else 'width'
    val = getattr(op, key)
    if op.link_xy:
        if getattr(op, other) != val:
            _set_size(op, other, val)
    elif op.link_proportions and old > 0 and val != old:
        scaled = max(1, min(16384, round(getattr(op, other) * val / old)))
        if getattr(op, other) != scaled:
            _set_size(op, other, scaled)


def _link_xy_changed(op, context):
    if op.link_xy:
        if op.link_proportions:
            op.link_proportions = False
        if op.height != op.width:
            _set_size(op, "height", op.width)


def _link_proportions_changed(op, context):
    if op.link_proportions and op.link_xy:
        op.link_xy = False


class SNA_OT_New_Image(bpy.types.Operator):
    """Blender's New Image, plus a Pixel Grid generated type (Pixeluv's 1-pixel checker)"""
    bl_idname = "sna.new_image"
    bl_label = "New Image"
    bl_options = {'REGISTER', 'UNDO'}

    # Not SKIP_SAVE: like Blender's own New Image, the dialog remembers the last values
    name: bpy.props.StringProperty(name="Name", default="Untitled")
    width: bpy.props.IntProperty(name="Width", default=256, min=1, max=16384, subtype='PIXEL',
                                 description="Image width. The arrows halve / double it",
                                 update=lambda self, ctx: _size_changed(self, "width"))
    height: bpy.props.IntProperty(name="Height", default=256, min=1, max=16384, subtype='PIXEL',
                                  description="Image height. The arrows halve / double it",
                                  update=lambda self, ctx: _size_changed(self, "height"))
    # last value of each size, to tell an arrow step (+1 / -1) from a typed value
    link_proportions: bpy.props.BoolProperty(
        name="Link Proportions", default=False,
        description="Changing X or Y scales the other by the same factor (keeps the aspect ratio)",
        update=_link_proportions_changed)
    link_xy: bpy.props.BoolProperty(name="Link XY", default=False,
                                    description="Changing X or Y changes the other to the same value",
                                    update=_link_xy_changed)
    width_prev: bpy.props.IntProperty(default=256, options={'HIDDEN'})
    height_prev: bpy.props.IntProperty(default=256, options={'HIDDEN'})
    color: bpy.props.FloatVectorProperty(name="Color", subtype='COLOR_GAMMA', size=4, min=0.0, max=1.0,
                                         default=(0.0, 0.0, 0.0, 1.0))
    alpha: bpy.props.BoolProperty(name="Alpha", default=True)
    generated_type: bpy.props.EnumProperty(
        name="Generated Type",
        items=[('BLANK', "Blank", "Generate a blank image"),
               ('UV_GRID', "UV Grid", "Generated grid to test UV mappings"),
               ('COLOR_GRID', "Color Grid", "Generated improved UV grid to test UV mappings"),
               ('PIXEL_GRID', "Pixel Grid", "1-pixel checker for pixel art (Pixeluv's TD grid, fully "
                                            "opaque), packed into the .blend")],
        default='BLANK')
    float_buffer: bpy.props.BoolProperty(name="32-bit Float", default=False)
    assign: bpy.props.BoolProperty(
        name="Assign", default=False,
        description="OK also uses the new image like picking it in the Shift+Tab list "
                    "(selected objects' materials / canvas / this Image Editor)")

    def invoke(self, context, event):
        self.width_prev, self.height_prev = self.width, self.height   # remembered values
        # Blender's own dialog: its OK closes it reliably (an add-on can't close its own popup on
        # every OS), so "OK and Assign" is the Assign checkbox + OK. As wide as the list.
        return context.window_manager.invoke_props_dialog(self, width=IMAGE_POPUP_WIDTH)

    def draw(self, context):
        layout = self.layout
        split = layout.split(factor=0.5)
        # left: name and size (X and Y on one line)
        left = split.column(align=True)
        left.prop(self, "name", text="")
        size = left.row(align=True)
        size.prop(self, "width", text="X")
        size.prop(self, "height", text="Y")
        links = left.row()
        links.prop(self, "link_proportions")
        links.prop(self, "link_xy")
        # right: color box and generated type
        right = split.column(align=True)
        color = right.row(align=True)
        color.enabled = self.generated_type != 'PIXEL_GRID'   # the grid has its own colors
        color.prop(self, "color", text="")
        right.prop(self, "generated_type", text="")
        # below them, on the right: Alpha, then 32-bit Float
        flags = right.row()
        flags.prop(self, "alpha")
        flags.prop(self, "float_buffer")
        # bottom right, just above OK: Assign (= "OK and Assign")
        assign = layout.row()
        assign.alignment = 'RIGHT'
        assign.prop(self, "assign")

    def execute(self, context):
        img = self._make_image(context)
        if not self.assign:
            return {'FINISHED'}
        status, notes = apply_image(context, img)
        if status == 'DONE':
            remember_image(img)
            if notes:
                self.report({'INFO'}, f"'{img.name}': " + "; ".join(notes))
        elif context.window:
            # objects without material: the usual question, once the dialog has closed
            _pending_pick["image"] = img.name
            window, area, region = context.window, context.area, context.region

            def ask():
                try:
                    with bpy.context.temp_override(window=window, area=area, region=region):
                        bpy.ops.wm.call_menu('INVOKE_DEFAULT', name=NO_MATERIAL_MENU_ID)
                except Exception as exc:
                    print(str(exc) + " | Quick Paint Settings: no-material question failed")
                return None
            bpy.app.timers.register(ask, first_interval=0.05)
        return {'FINISHED'}

    def _make_image(self, context):
        pixel_grid = self.generated_type == 'PIXEL_GRID'
        img = bpy.data.images.new(self.name, self.width, self.height,
                                  alpha=self.alpha, float_buffer=self.float_buffer)
        if pixel_grid:
            img.pixels.foreach_set(make_checker(self.width, self.height).ravel())
            img.pack()          # keep the pixels in the .blend (a generated image would regenerate)
        else:
            img.generated_type = self.generated_type
            img.generated_color = self.color
        space = _image_editor(context)
        if space is not None:
            show_in_image_editor(space, img)
        pixel_grid_overlay(context)
        self.report({'INFO'}, f"New image {img.name}")
        return img


def pixel_grid_overlay(context):
    """Set once per new image (can be changed back afterwards): the UV editing grid of every
    Image Editor drawn over the image and following the image's pixels (Overlays > Grid:
    Over Image, Shape Source: Pixel; shown in mesh Edit Mode)."""
    for window in context.window_manager.windows:
        if window.screen is None:
            continue
        for area in window.screen.areas:
            if area.type != 'IMAGE_EDITOR':
                continue
            uv = getattr(getattr(area.spaces, "active", None), "uv_editor", None)
            if uv is None:
                continue
            try:
                uv.show_grid_over_image = True
                uv.grid_shape_source = 'PIXEL'
            except (AttributeError, TypeError):
                pass
            area.tag_redraw()


class SNA_OT_New_Material(bpy.types.Operator):
    bl_idname = "sna.new_material"
    bl_label = "New Material"
    bl_description = "New material, assigned to the active slot of the selected objects"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return bool(paint_target_objects(context))

    def execute(self, context):
        mat = bpy.data.materials.new(name="Material")
        if hasattr(mat, "use_nodes"):
            mat.use_nodes = True
        n = assign_material(context, mat)
        self.report({'INFO'}, f"{mat.name} created and assigned to {n} object(s)")
        return {'FINISHED'}


class SNA_OT_Delete_Material(bpy.types.Operator):
    bl_idname = "sna.delete_material"
    bl_label = "Delete Material"
    bl_description = "Delete this material from the file (it's removed from every object using it)"
    bl_options = {'REGISTER', 'UNDO'}

    material_name: bpy.props.StringProperty(options={'SKIP_SAVE'})

    def invoke(self, context, event):
        mat = bpy.data.materials.get(self.material_name)
        if mat is None:
            return {'CANCELLED'}
        if not delete_prompt_enabled(context):
            return self.execute(context)
        users = real_users(mat)
        message = f"Delete '{mat.name}'?" + (f" It's used {users} time(s)." if users else "")
        wm = context.window_manager
        try:
            return wm.invoke_confirm(self, event, title="Delete Material", message=message,
                                     confirm_text="Delete", icon='WARNING')
        except TypeError:       # older signature without title / message
            return wm.invoke_confirm(self, event)

    def execute(self, context):
        mat = bpy.data.materials.get(self.material_name)
        if mat is None:
            self.report({'WARNING'}, f"Material '{self.material_name}' not found")
            return {'CANCELLED'}
        name = mat.name
        bpy.data.materials.remove(mat)
        for window in context.window_manager.windows:
            if window.screen is not None:
                for area in window.screen.areas:
                    area.tag_redraw()
        self.report({'INFO'}, f"Deleted {name}")
        return {'FINISHED'}


def real_users(idblock):
    """Users that actually use the data (the fake user has its own button)."""
    return max(0, idblock.users - (1 if idblock.use_fake_user else 0))


def draw_user_count(row, idblock, operator, prop, selected=False):
    """Narrow user count after the name, as a button (like Blender's): click = single-user copy.
    Only clickable with 2+ users; red at 0 (Blender drops it when the file is saved)."""
    n = real_users(idblock)
    sub = row.row(align=True)
    sub.ui_units_x = 1.3
    sub.enabled = n > 1
    sub.alert = n == 0 and not idblock.use_fake_user
    op = sub.operator(operator, text=str(n), depress=selected)
    setattr(op, prop, idblock.name)


def draw_row_tail(row, idblock, kind, selected):
    """Fake user and delete buttons of a list row. Pressed when the row is the selected one, so
    the whole row shows the selection color (fake user: its icon shows the on / off state)."""
    op = row.operator("sna.toggle_fake_user", text="",
                      icon='FAKE_USER_ON' if idblock.use_fake_user else 'FAKE_USER_OFF',
                      depress=selected or idblock.use_fake_user)
    op.kind, op.name = kind, idblock.name
    if kind == 'IMAGE':
        op = row.operator("sna.delete_image", text="", icon='X', depress=selected)
        op.image_name = idblock.name
    else:
        op = row.operator("sna.delete_material", text="", icon='X', depress=selected)
        op.material_name = idblock.name


class SNA_OT_Toggle_Fake_User(bpy.types.Operator):
    bl_idname = "sna.toggle_fake_user"
    bl_label = "Fake User"
    bl_description = "Keep this data even if nothing uses it (fake user)"
    bl_options = {'REGISTER', 'UNDO'}

    kind: bpy.props.EnumProperty(items=[('IMAGE', "Image", ""), ('MATERIAL', "Material", "")],
                                 options={'SKIP_SAVE'})
    name: bpy.props.StringProperty(options={'SKIP_SAVE'})

    def execute(self, context):
        coll = bpy.data.images if self.kind == 'IMAGE' else bpy.data.materials
        data = coll.get(self.name)
        if data is None:
            return {'CANCELLED'}
        data.use_fake_user = not data.use_fake_user
        return {'FINISHED'}


def _materials_of(objs):
    """Unique materials in any slot of the objects."""
    mats = []
    for obj in objs:
        for slot in obj.material_slots:
            if slot.material is not None and slot.material not in mats:
                mats.append(slot.material)
    return mats


class SNA_OT_Single_User_Image(bpy.types.Operator):
    bl_idname = "sna.single_user_image"
    bl_label = "Single User Copy"
    bl_description = ("Make a copy of this image for what you're working on: this Image Editor, or the "
                      "selected objects' materials (their Image Texture nodes / the paint canvas)")
    bl_options = {'REGISTER', 'UNDO'}

    image_name: bpy.props.StringProperty(options={'SKIP_SAVE'})

    def execute(self, context):
        img = bpy.data.images.get(self.image_name)
        if img is None:
            self.report({'WARNING'}, f"Image '{self.image_name}' not found")
            return {'CANCELLED'}
        space = _image_editor(context)
        nodes, mats = [], []
        canvas = False
        if picks_affect_objects(context):
            for mat in _materials_of(paint_target_objects(context)):
                if getattr(mat, "node_tree", None) is None:
                    continue
                found = [n for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image == img]
                if found:
                    nodes += found
                    mats.append(mat)
            canvas = context.scene.tool_settings.image_paint.canvas == img
        in_editor = space is not None and space.image == img
        if not (nodes or canvas or in_editor):
            self.report({'INFO'}, f"Nothing here uses '{img.name}': no copy made")
            return {'CANCELLED'}
        copy = img.copy()
        for node in nodes:
            node.image = copy
        if canvas:
            context.scene.tool_settings.image_paint.canvas = copy
        if in_editor:
            show_in_image_editor(space, copy)
        refresh_after_pick(context, mats, paint_target_objects(context), copy)
        self.report({'INFO'}, f"Single-user copy '{copy.name}'")
        return {'FINISHED'}


class SNA_OT_Single_User_Material(bpy.types.Operator):
    bl_idname = "sna.single_user_material"
    bl_label = "Single User Copy"
    bl_description = "Make a copy of this material for the selected objects (in the slots using it)"
    bl_options = {'REGISTER', 'UNDO'}

    material_name: bpy.props.StringProperty(options={'SKIP_SAVE'})

    def execute(self, context):
        mat = bpy.data.materials.get(self.material_name)
        if mat is None:
            self.report({'WARNING'}, f"Material '{self.material_name}' not found")
            return {'CANCELLED'}
        objs = paint_target_objects(context)
        slots = [slot for obj in objs for slot in obj.material_slots if slot.material == mat]
        if not slots:
            self.report({'INFO'}, f"The selected objects don't use '{mat.name}': no copy made")
            return {'CANCELLED'}
        copy = mat.copy()
        for slot in slots:
            slot.material = copy
        refresh_after_pick(context, [copy], objs, active_material_image(_paint_obj(context)))
        self.report({'INFO'}, f"Single-user copy '{copy.name}'")
        return {'FINISHED'}


class SNA_OT_Image_List_Popup(bpy.types.Operator):
    """All images, with fake user / delete per image and New / Open at the top"""
    bl_idname = "sna.image_list_popup"
    bl_label = "Images"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        wm = context.window_manager
        wm.qps_renaming = ""
        rows = len(bpy.data.materials) if wm.qps_list_materials else len(browse_images())
        height = (max(rows, 1) + 2) * 21 + 16           # header + rows + footer, roughly
        top = event.mouse_y + height * _ui_px_scale(context) / 2
        if context.window:
            top = min(context.window.height - 1, top)
        _list_origin["xy"] = (event.mouse_x, int(top))     # top center of the list
        return invoke_popup_centered(self, context, event, IMAGE_POPUP_WIDTH, height)

    def execute(self, context):
        return {'FINISHED'}

    def draw(self, context):
        layout = self.layout
        try:
            wm = context.window_manager
            materials = wm.qps_list_materials
            header = layout.row()
            tabs = header.row(align=True)
            # Both buttons toggle the same property, so either one switches to the other tab
            tabs.prop(wm, "qps_list_materials", text="Images", icon='IMAGE_DATA', toggle=True,
                      invert_checkbox=True)
            tabs.prop(wm, "qps_list_materials", text="Materials", icon='MATERIAL', toggle=True)
            buttons = header.row(align=True)
            buttons.alignment = 'RIGHT'
            if materials:
                buttons.operator("sna.new_material", text="", icon='ADD')
                self.draw_materials(context, layout)
            else:
                buttons.operator("sna.new_image", text="", icon='ADD')
                buttons.operator("image.open", text="", icon='FILE_FOLDER')
                self.draw_images(context, layout)

            footer = layout.row()
            footer.label(text="" if materials else "Shift+Q: swap the last two images")
            prefs = addon_preferences(context)
            if prefs is not None:
                right = footer.row()
                right.alignment = 'RIGHT'
                right.prop(prefs, "delete_prompt", text="")
        except Exception as exc:
            print(str(exc) + " | Error in Images popup")

    def draw_images(self, context, layout):
        renaming = context.window_manager.qps_renaming
        images = browse_images()
        if not images:
            layout.label(text="No images", icon='INFO')
        else:
            space = _image_editor(context)
            current = space.image if space is not None else current_image(context)
            col = layout.column(align=True)
            for img in images:
                row = col.row(align=True)
                if renaming == f"IMAGE:{img.name}":
                    field = row.row(align=True)
                    field.activate_init = True        # typing starts right away
                    field.prop(img, "name", text="", icon_value=layout.icon(img))
                else:
                    op = row.operator("sna.pick_image", text=img.name, icon_value=layout.icon(img),
                                      depress=(img == current))
                    op.image_name = img.name
                selected = img == current
                draw_user_count(row, img, "sna.single_user_image", "image_name", selected)
                op = row.operator("sna.add_image_node", text="", icon='NODETREE', depress=selected)
                op.image_name = img.name
                draw_row_tail(row, img, 'IMAGE', selected)

    def draw_materials(self, context, layout):
        renaming = context.window_manager.qps_renaming
        mats = [m for m in bpy.data.materials if not getattr(m, "is_grease_pencil", False)]
        if not mats:
            layout.label(text="No materials", icon='INFO')
            return
        obj = _paint_obj(context)
        current = obj.active_material if obj is not None else None
        col = layout.column(align=True)
        for mat in mats:
            row = col.row(align=True)
            if renaming == f"MATERIAL:{mat.name}":
                field = row.row(align=True)
                field.activate_init = True            # typing starts right away
                field.prop(mat, "name", text="", icon_value=layout.icon(mat))
            else:
                op = row.operator("sna.pick_material", text=mat.name, icon_value=layout.icon(mat),
                                  depress=(mat == current))
                op.material_name = mat.name
            selected = mat == current
            draw_user_count(row, mat, "sna.single_user_material", "material_name", selected)
            draw_row_tail(row, mat, 'MATERIAL', selected)


class SNA_OT_Texture_List(bpy.types.Operator):
    """Shift+Tab: the image list (Image Editor in any mode, 3D View in Texture Paint or Object Mode)"""
    bl_idname = "sna.texture_list"
    bl_label = "Image List"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        space = context.space_data
        in_3d_object_mode = context.mode == 'OBJECT' and space is not None and space.type == 'VIEW_3D'
        return is_texture_paint(context) or _image_editor(context) is not None or in_3d_object_mode

    def invoke(self, context, event):
        bpy.ops.sna.image_list_popup('INVOKE_DEFAULT')
        return {'FINISHED'}


def _new_popup_item(km, typ, panel, keep_open=True, **mods):
    kmi = km.keymap_items.new("sna.call_paint_popup", type=typ, value="PRESS", **mods)
    kmi.properties.panel = panel
    kmi.properties.keep_open = keep_open
    return kmi


def register_keys_paint_textures():
    kc = bpy.context.window_manager.keyconfigs.addon
    if not kc:
        return
    brush_panel = "SNA_PT_Brush_Settings_86BC5"
    # "Image Paint" is active in 3D View Texture Paint mode and in Image Editor Paint mode,
    # and is checked before the general 3D View / Image keymaps (so Blender's own paint keys
    # can't hide ours). "Vertex Paint" likewise for vertex painting. "Image" is a fallback
    # for the Image Editor.
    for km_name, space, tag in (("Image Paint", "EMPTY", "IP"), ("Vertex Paint", "EMPTY", "VP"),
                                ("Image", "IMAGE_EDITOR", "IM")):
        km = kc.keymaps.new(name=km_name, space_type=space)
        if tag == "IP":
            addon_keymaps[f'{tag}_S'] = (km, _new_popup_item(km, "S", brush_panel))
        if tag != "VP":
            kmi = km.keymap_items.new("sna.texture_list", type="TAB", value="PRESS", shift=True)
            addon_keymaps[f'{tag}_TEXLIST'] = (km, kmi)
            kmi = km.keymap_items.new("sna.swap_paint_texture", type="Q", value="PRESS", shift=True)
            addon_keymaps[f'{tag}_TEXSWAP'] = (km, kmi)
        # Right mouse: blend mode pie (replaces Blender's paint context menu while painting)
        kmi = _new_popup_item(km, "RIGHTMOUSE", "")
        kmi.properties.pie_only = True
        addon_keymaps[f'{tag}_BLENDPIE'] = (km, kmi)
        kmi = km.keymap_items.new("sna.swap_blend_mode", type="X", value="PRESS", shift=True)
        addon_keymaps[f'{tag}_BLENDSWAP'] = (km, kmi)
        kmi = km.keymap_items.new("sna.reset_paint_colors", type="X", value="PRESS", alt=True)
        addon_keymaps[f'{tag}_RESETCOLORS'] = (km, kmi)
        if tag == "IP":
            # Alt+R: reload the painted image (3D View Texture Paint; the operator's poll lets
            # Blender's own Alt+R through in the Image Editor)
            kmi = km.keymap_items.new("sna.reload_paint_image", type="R", value="PRESS", alt=True)
            addon_keymaps[f'{tag}_RELOAD'] = (km, kmi)
    # 3D View Object Mode: Shift+Tab image list too (the owner removed Blender's snap toggle there)
    km = kc.keymaps.new(name="Object Mode", space_type="EMPTY")
    kmi = km.keymap_items.new("sna.texture_list", type="TAB", value="PRESS", shift=True)
    addon_keymaps['OB_TEXLIST'] = (km, kmi)
    kmi = km.keymap_items.new("sna.swap_paint_texture", type="Q", value="PRESS", shift=True)
    addon_keymaps['OB_TEXSWAP'] = (km, kmi)
    # UV Editor (edit mode) keymap is checked before "Image": Shift+Tab image list there too
    km = kc.keymaps.new(name="UV Editor", space_type="EMPTY")
    kmi = km.keymap_items.new("sna.texture_list", type="TAB", value="PRESS", shift=True)
    addon_keymaps['UV_TEXLIST'] = (km, kmi)


###############   REGISTER ICONS
def sn_register_icons():
    icons = []
    bpy.types.Scene.quickpaintsettingspanel_icons = bpy.utils.previews.new()
    icons_dir = os.path.join( os.path.dirname( __file__ ), "icons" )
    for icon in icons:
        bpy.types.Scene.quickpaintsettingspanel_icons.load( icon, os.path.join( icons_dir, icon + ".png" ), 'IMAGE' )

def sn_unregister_icons():
    bpy.utils.previews.remove( bpy.types.Scene.quickpaintsettingspanel_icons )


###############   REGISTER PROPERTIES
def sn_register_properties():
    bpy.types.Scene.rand_hue = bpy.props.FloatProperty(
        name='Hue',
        description='Hue Randomization',
        subtype='PERCENTAGE',
        unit='NONE',
        options={'HIDDEN'},
        precision=2,
        default=0.0,
        min=0.0,
        max=1.0,
        get=get_rand_hue,
        set=set_rand_hue
    )
    bpy.types.Scene.rand_sat = bpy.props.FloatProperty(
        name='Saturation',
        description='Saturation Randomization',
        subtype='PERCENTAGE',
        unit='NONE',
        options={'HIDDEN'},
        precision=2,
        default=0.0,
        min=0.0,
        max=1.0,
        get=get_rand_sat,
        set=set_rand_sat
    )
    bpy.types.Scene.rand_val = bpy.props.FloatProperty(
        name='Value',
        description='Value Randomization',
        subtype='PERCENTAGE',
        unit='NONE',
        options={'HIDDEN'},
        precision=2,
        default=0.0,
        min=0.0,
        max=1.0,
        get=get_rand_val,
        set=set_rand_val
    )
    bpy.types.Scene.bg_gradient = bpy.props.FloatVectorProperty(
        name='Background',
        description='Adjusts the 3D View background gradient color',
        subtype='COLOR',
        size=3,
        min=0.0,
        max=1.0,
        default=(0.05, 0.05, 0.05),
        get=get_bg_gradient,
        set=set_bg_gradient
    )
    bpy.types.WindowManager.qps_renaming = bpy.props.StringProperty(
        name="Renaming", description="Shift+Tab list row being renamed (Ctrl+click on a name)",
        default="")
    bpy.types.WindowManager.qps_list_materials = bpy.props.BoolProperty(
        name="Materials",
        description="Shift+Tab list: show materials instead of images (click either tab to switch)",
        default=False,
        update=_redraw_all,
    )


def _redraw_all(self, context):
    for window in context.window_manager.windows:
        if window.screen is not None:
            for area in window.screen.areas:
                area.tag_redraw()


def sn_unregister_properties():
    if hasattr(bpy.types.WindowManager, "qps_list_materials"):
        del bpy.types.WindowManager.qps_list_materials
    if hasattr(bpy.types.WindowManager, "qps_renaming"):
        del bpy.types.WindowManager.qps_renaming
    if hasattr(bpy.types.Scene, "rand_hue"):
        del bpy.types.Scene.rand_hue
    if hasattr(bpy.types.Scene, "rand_sat"):
        del bpy.types.Scene.rand_sat
    if hasattr(bpy.types.Scene, "rand_val"):
        del bpy.types.Scene.rand_val
    if hasattr(bpy.types.Scene, "bg_gradient"):
        del bpy.types.Scene.bg_gradient


###############   REGISTER ADDON
def register():
    bpy.utils.register_class(SNA_AddonPreferences)
    register_keep_brush_on_undo()
    sn_register_icons()
    sn_register_properties()
    bpy.utils.register_class(SNA_OT_Toggle_X_Mirror)
    bpy.utils.register_class(SNA_OT_Toggle_Y_Mirror)
    bpy.utils.register_class(SNA_OT_Toggle_Z_Mirror)
    bpy.utils.register_class(SNA_OT_Toggle_Jitter_Mode)
    bpy.utils.register_class(SNA_OT_Pixel_Curve_Preset)
    bpy.utils.register_class(SNA_OT_Reset_Background)
    bpy.utils.register_class(SNA_PT_Brush_Settings_86BC5)
    bpy.utils.register_class(SNA_OT_Multiply_Bleed)
    bpy.utils.register_class(SNA_OT_Toggle_Ui_Style)
    bpy.utils.register_class(SNA_OT_Toggle_Ui_Size)
    bpy.utils.register_class(SNA_OT_Paint_Size_Watcher)
    bpy.utils.register_class(SNA_OT_Swap_Paint_Texture)
    bpy.utils.register_class(SNA_OT_Brush_Settings_Popup)
    bpy.utils.register_class(SNA_OT_Call_Paint_Popup)
    bpy.utils.register_class(SNA_OT_Pick_Image)
    bpy.utils.register_class(SNA_OT_Add_Image_Node)
    bpy.utils.register_class(SNA_OT_Delete_Image)
    bpy.utils.register_class(SNA_OT_Pick_Material)
    bpy.utils.register_class(SNA_OT_Single_User_Image)
    bpy.utils.register_class(SNA_OT_Toggle_Fake_User)
    bpy.utils.register_class(SNA_OT_Single_User_Material)
    bpy.utils.register_class(SNA_OT_New_Image)
    bpy.utils.register_class(SNA_OT_New_Material)
    bpy.utils.register_class(SNA_OT_Delete_Material)
    bpy.utils.register_class(SNA_OT_Image_List_Popup)
    bpy.utils.register_class(SNA_MT_No_Material_Choice)
    bpy.utils.register_class(SNA_OT_Texture_List)
    bpy.utils.register_class(SNA_OT_Set_Blend_Mode)
    bpy.utils.register_class(SNA_OT_Swap_Blend_Mode)
    bpy.utils.register_class(SNA_OT_Reset_Paint_Colors)
    bpy.utils.register_class(SNA_OT_Reload_Paint_Image)
    bpy.utils.register_class(SNA_MT_Blend_Mode_Pie)
    start_size_watch()
    register_key_757AB()
    register_key_C6025()
    register_keys_paint_textures()


###############   UNREGISTER ADDON
def unregister():
    unregister_keep_brush_on_undo()
    sn_unregister_icons()
    sn_unregister_properties()
    for key in addon_keymaps:
        km, kmi = addon_keymaps[key]
        try:
            km.keymap_items.remove(kmi)
        except (RuntimeError, ReferenceError):
            pass
    addon_keymaps.clear()
    stop_size_watch()
    _pick_history.clear()
    _blend_history.clear()
    bpy.utils.unregister_class(SNA_MT_Blend_Mode_Pie)
    bpy.utils.unregister_class(SNA_OT_Reload_Paint_Image)
    bpy.utils.unregister_class(SNA_OT_Reset_Paint_Colors)
    bpy.utils.unregister_class(SNA_OT_Swap_Blend_Mode)
    bpy.utils.unregister_class(SNA_OT_Set_Blend_Mode)
    bpy.utils.unregister_class(SNA_OT_Texture_List)
    bpy.utils.unregister_class(SNA_MT_No_Material_Choice)
    bpy.utils.unregister_class(SNA_OT_Image_List_Popup)
    bpy.utils.unregister_class(SNA_OT_Delete_Material)
    bpy.utils.unregister_class(SNA_OT_New_Material)
    bpy.utils.unregister_class(SNA_OT_New_Image)
    bpy.utils.unregister_class(SNA_OT_Single_User_Material)
    bpy.utils.unregister_class(SNA_OT_Toggle_Fake_User)
    bpy.utils.unregister_class(SNA_OT_Single_User_Image)
    bpy.utils.unregister_class(SNA_OT_Pick_Material)
    bpy.utils.unregister_class(SNA_OT_Delete_Image)
    bpy.utils.unregister_class(SNA_OT_Add_Image_Node)
    bpy.utils.unregister_class(SNA_OT_Pick_Image)
    bpy.utils.unregister_class(SNA_OT_Call_Paint_Popup)
    bpy.utils.unregister_class(SNA_OT_Brush_Settings_Popup)
    bpy.utils.unregister_class(SNA_OT_Swap_Paint_Texture)
    bpy.utils.unregister_class(SNA_OT_Paint_Size_Watcher)
    bpy.utils.unregister_class(SNA_OT_Toggle_Ui_Size)
    bpy.utils.unregister_class(SNA_OT_Toggle_Ui_Style)
    bpy.utils.unregister_class(SNA_OT_Multiply_Bleed)
    bpy.utils.unregister_class(SNA_PT_Brush_Settings_86BC5)
    bpy.utils.unregister_class(SNA_OT_Reset_Background)
    bpy.utils.unregister_class(SNA_OT_Pixel_Curve_Preset)
    bpy.utils.unregister_class(SNA_OT_Toggle_Jitter_Mode)
    bpy.utils.unregister_class(SNA_OT_Toggle_Z_Mirror)
    bpy.utils.unregister_class(SNA_OT_Toggle_Y_Mirror)
    bpy.utils.unregister_class(SNA_OT_Toggle_X_Mirror)
    bpy.utils.unregister_class(SNA_AddonPreferences)


if __name__ == "__main__":
    register()
