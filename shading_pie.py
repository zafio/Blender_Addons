# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful, but
# WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU
# General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <http://www.gnu.org/licenses/>.

bl_info = {
    "name": "ShadingPieZ",
    "author": "Zafio",
    "description": "Custom Shading Pie",
    "blender": (4, 5, 0),
    "version": (2, 6, 0),
    "location": "Z key",
    "warning": "",
    "doc_url": "",
    "tracker_url": "",
    "category": "3D View",
}


import bpy
import bpy.utils.previews


# (keymap, keymap_item) pairs created by this add-on.
addon_keymaps = []

PIE_MENU_ID = "SNA_MT_E8F7C"


def _apply_wire_color(context):
    """Copy the swatch color for the active wire mode into the theme's Wire color.

    Blender has one wire color (3D Viewport theme "Wire") shared by Wireframe
    shading and the wireframe overlay, so the two swatches are stored by this
    add-on and swapped into the theme depending on which mode is showing.
    """
    space = context.space_data
    if space is None or space.type != 'VIEW_3D':
        return
    wm = context.window_manager
    if space.shading.type == 'WIREFRAME':
        color = wm.sna_wire_color
    elif space.shading.type == 'SOLID' and space.overlay.show_wireframes:
        color = wm.sna_wiresolid_color
    else:
        return
    try:
        context.preferences.themes[0].view_3d.wire = color
    except (AttributeError, IndexError):
        pass


def _on_wire_color_update(self, context):
    _apply_wire_color(context)


def _hex_to_linear(hex_color):
    """'#RRGGBB' -> linear RGB floats, so the picker shows the same hex."""
    hex_color = hex_color.lstrip('#')
    out = []
    for i in (0, 2, 4):
        c = int(hex_color[i:i + 2], 16) / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return tuple(out)


def _on_solid_color_update(self, context):
    """Picking a Solid color turns on the viewport's Single color mode."""
    space = context.space_data
    if space is None or space.type != 'VIEW_3D':
        return
    space.shading.type = 'SOLID'
    space.shading.color_type = 'SINGLE'
    space.shading.single_color = self.sna_solid_color
    space.overlay.show_wireframes = False  # leave WireSolid


def _on_bg_color_update(self, context):
    """Picking a background color turns on the viewport's Custom background."""
    space = context.space_data
    if space is None or space.type != 'VIEW_3D':
        return
    space.shading.background_type = 'VIEWPORT'
    space.shading.background_color = self.sna_bg_color


def _on_obj_wire_color_update(self, context):
    """Picking an object wire color colors the selected objects (their viewport display
    color, which Object wire coloring uses) and switches the wire coloring to Object."""
    space = context.space_data
    if space is None or space.type != 'VIEW_3D':
        return
    objs = list(getattr(context, "selected_objects", None) or [])
    active = getattr(context, "active_object", None)
    if active is not None and active not in objs:
        objs.append(active)
    r, g, b = self.sna_obj_wire_color
    for obj in objs:
        obj.color = (r, g, b, obj.color[3])
    space.shading.wireframe_color_type = 'OBJECT'


# ---- Matcap box: the current matcap, click = grid of every matcap
DEFAULT_MATCAP = 'clay_brown.exr'
_matcap = {"name": DEFAULT_MATCAP}   # matcap shown in the box / used by Matcap outside matcap mode
_matcap_items = []                   # Blender needs the enum items kept alive
_matcap_previews = None              # previews of the matcap files (StudioLight has no icon)


def _matcaps():
    try:
        lights = bpy.context.preferences.studio_lights
    except AttributeError:
        return []
    return [sl for sl in lights if sl.type == 'MATCAP']


def _matcap_icon(sl):
    """Preview icon of a matcap, loaded from its image file the first time."""
    global _matcap_previews
    try:
        if _matcap_previews is None:
            _matcap_previews = bpy.utils.previews.new()
        key = sl.path
        if key not in _matcap_previews:
            _matcap_previews.load(key, key, 'IMAGE')
        return _matcap_previews[key].icon_id
    except Exception as exc:   # never break the pie because of a preview
        print("ShadingPieZ: matcap preview failed:", exc)
        return 0


def _matcap_enum_items(self, context):
    _matcap_items.clear()
    for i, sl in enumerate(_matcaps()):
        label = sl.name.rsplit('.', 1)[0].replace('_', ' ')
        _matcap_items.append((sl.name, label, sl.name, _matcap_icon(sl), i))
    if not _matcap_items:
        _matcap_items.append(('NONE', "No matcaps", "", 0, 0))
    return _matcap_items


def _current_matcap(space):
    """The viewport's matcap when it shows one, else the last one picked here."""
    shading = getattr(space, "shading", None)
    if shading is not None and shading.light == 'MATCAP':
        _matcap["name"] = shading.studio_light
    return _matcap["name"]


def _get_matcap(self):
    name = _current_matcap(bpy.context.space_data)
    for i, sl in enumerate(_matcaps()):
        if sl.name == name:
            return i
    return 0


def _set_matcap(self, value):
    lights = _matcaps()
    if not 0 <= value < len(lights):
        return
    _matcap["name"] = lights[value].name
    space = bpy.context.space_data
    if space is not None and space.type == 'VIEW_3D':
        _use_matcap(space)


def _use_matcap(space):
    space.shading.type = 'SOLID'
    space.shading.light = 'MATCAP'
    space.shading.color_type = 'MATERIAL'
    space.overlay.show_wireframes = False  # leave WireSolid
    try:
        space.shading.studio_light = _matcap["name"]
    except TypeError:
        pass  # matcap not available in this install: keep the current one


class _ShadingOperator(bpy.types.Operator):
    """Base class: only runs inside a 3D Viewport."""
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.space_data is not None and context.space_data.type == 'VIEW_3D'

    def apply(self, space):
        raise NotImplementedError

    def execute(self, context):
        self.apply(context.space_data)
        _apply_wire_color(context)
        return {"FINISHED"}


class SNA_OT_Toggle_Overlays_519F3(_ShadingOperator):
    bl_idname = "sna.toggle_overlays_519f3"
    bl_label = "Toggle Overlays"
    bl_description = "Toggle Overlays"

    def apply(self, space):
        space.overlay.show_overlays = not space.overlay.show_overlays


class SNA_OT_Set_Mat_Shad_E3C82(_ShadingOperator):
    bl_idname = "sna.set_mat_shad_e3c82"
    bl_label = "Material Preview"
    bl_description = "Set Material Preview shading"

    def apply(self, space):
        space.shading.type = 'MATERIAL'


class SNA_OT_Set_Render_Shad_02048(_ShadingOperator):
    bl_idname = "sna.set_render_shad_02048"
    bl_label = "Rendered"
    bl_description = "Set Rendered shading"

    def apply(self, space):
        space.shading.type = 'RENDERED'


class SNA_OT_Toggle_Backfacecull_8E93F(_ShadingOperator):
    bl_idname = "sna.toggle_backfacecull_8e93f"
    bl_label = "Toggle Backface Culling"
    bl_description = "Toggle Backface Culling"

    def apply(self, space):
        space.shading.show_backface_culling = not space.shading.show_backface_culling


class SNA_OT_Toggle_Faceorient_Def8B(_ShadingOperator):
    bl_idname = "sna.toggle_faceorient_def8b"
    bl_label = "Toggle Face Orientation"
    bl_description = "Toggle Face Orientation overlay"

    def apply(self, space):
        space.overlay.show_face_orientation = not space.overlay.show_face_orientation


class SNA_OT_Toggle_Seams(_ShadingOperator):
    bl_idname = "sna.toggle_seams"
    bl_label = "Toggle Seams"
    bl_description = "Toggle the UV seams overlay (Edit Mode)"

    def apply(self, space):
        space.overlay.show_edge_seams = not space.overlay.show_edge_seams


class SNA_OT_Toggle_Sharp(_ShadingOperator):
    bl_idname = "sna.toggle_sharp"
    bl_label = "Toggle Sharp"
    bl_description = "Toggle the sharp edges overlay (Edit Mode)"

    def apply(self, space):
        space.overlay.show_edge_sharp = not space.overlay.show_edge_sharp


class SNA_OT_Set_Vertex_Color_50C8A(_ShadingOperator):
    bl_idname = "sna.set_vertex_color_50c8a"
    bl_label = "Flat Vertex Color"
    bl_description = "Flat lighting with vertex color"

    def apply(self, space):
        space.shading.type = 'SOLID'
        space.shading.light = 'FLAT'
        space.shading.color_type = 'VERTEX'


class SNA_OT_Set_Flat_Shad_0E168(_ShadingOperator):
    bl_idname = "sna.set_flat_shad_0e168"
    bl_label = "Flat Texture"
    bl_description = "Flat lighting with texture color"

    def apply(self, space):
        space.shading.type = 'SOLID'
        space.shading.light = 'FLAT'
        space.shading.color_type = 'TEXTURE'


class SNA_OT_Set_Matcap_94Fb0(_ShadingOperator):
    bl_idname = "sna.set_matcap_94fb0"
    bl_label = "Matcap"
    bl_description = "Set Matcap lighting"

    def apply(self, space):
        _use_matcap(space)   # the matcap shown in the box (clay brown until one is picked)


class SNA_OT_Set_Wireframe_Shad_5Cd18(_ShadingOperator):
    bl_idname = "sna.set_wireframe_shad_5cd18"
    bl_label = "Wireframe"
    bl_description = "Set Wireframe shading, wire colored by the theme (the swatch's color)"

    def apply(self, space):
        space.shading.type = 'WIREFRAME'
        space.shading.wireframe_color_type = 'THEME'


class SNA_OT_Set_Wiresolid(_ShadingOperator):
    bl_idname = "sna.set_wiresolid"
    bl_label = "WireSolid"
    bl_description = "Solid shading with the wireframe overlay on top (toggle)"

    def apply(self, space):
        active = space.shading.type == 'SOLID' and space.overlay.show_wireframes
        if active:
            space.overlay.show_wireframes = False
        else:
            space.shading.type = 'SOLID'
            space.overlay.show_wireframes = True


class SNA_OT_Set_Solid_Shad_A809D(_ShadingOperator):
    bl_idname = "sna.set_solid_shad_a809d"
    bl_label = "Solid"
    bl_description = "Set Solid shading, colored by each object's viewport display color"

    def apply(self, space):
        space.shading.type = 'SOLID'
        space.shading.light = 'STUDIO'
        space.shading.color_type = 'OBJECT'
        space.overlay.show_wireframes = False  # leave WireSolid


class SNA_OT_Solid_Color_Material(_ShadingOperator):
    bl_idname = "sna.solid_color_material"
    bl_label = "Material Color"
    bl_description = "Solid shading colored by the materials' viewport display color"

    def apply(self, space):
        space.shading.type = 'SOLID'
        space.shading.color_type = 'MATERIAL'
        space.overlay.show_wireframes = False  # leave WireSolid


class SNA_OT_Solid_Color_Random(_ShadingOperator):
    bl_idname = "sna.solid_color_random"
    bl_label = "Random Color"
    bl_description = "Solid shading in a random color per object"

    def apply(self, space):
        space.shading.type = 'SOLID'
        space.shading.color_type = 'RANDOM'
        space.overlay.show_wireframes = False  # leave WireSolid


class SNA_OT_Set_Solid_Vcol_75D4A(_ShadingOperator):
    bl_idname = "sna.set_solid_vcol_75d4a"
    bl_label = "Solid Vertex Color"
    bl_description = "Studio lighting with vertex color"

    def apply(self, space):
        space.shading.type = 'SOLID'
        space.shading.light = 'STUDIO'
        space.shading.color_type = 'VERTEX'


class SNA_OT_Set_Bg_Theme(_ShadingOperator):
    bl_idname = "sna.set_bg_theme"
    bl_label = "Theme Background"
    bl_description = "Viewport background from the theme"

    def apply(self, space):
        space.shading.background_type = 'THEME'


class SNA_OT_Set_Bg_Custom(_ShadingOperator):
    bl_idname = "sna.set_bg_custom"
    bl_label = "Custom Background"
    bl_description = "Viewport background in the swatch's color (this viewport only)"

    def execute(self, context):
        space = context.space_data
        space.shading.background_type = 'VIEWPORT'
        space.shading.background_color = context.window_manager.sna_bg_color
        return {"FINISHED"}


class SNA_OT_Wire_Color_Object(_ShadingOperator):
    bl_idname = "sna.wire_color_object"
    bl_label = "Object Wire Color"
    bl_description = "Wireframe color from each object's viewport display color"

    def apply(self, space):
        space.shading.wireframe_color_type = 'OBJECT'


class SNA_OT_Wire_Color_Random(_ShadingOperator):
    bl_idname = "sna.wire_color_random"
    bl_label = "Random Wire Color"
    bl_description = "Wireframe in a random color per object"

    def apply(self, space):
        space.shading.wireframe_color_type = 'RANDOM'


class SNA_MT_E8F7C(bpy.types.Menu):
    bl_idname = PIE_MENU_ID
    bl_label = "Shading"

    def draw(self, context):
        space = context.space_data
        wm = context.window_manager
        pie = self.layout.menu_pie()

        # West
        row = pie.row(align=True)
        row.scale_y = 1.5
        # Square swatch: wire color used in WireSolid mode only
        swatch = row.row(align=True)
        swatch.ui_units_x = 1.5
        swatch.prop(wm, "sna_wiresolid_color", text="")
        row.operator('sna.set_wiresolid', text='WireSolid')

        # Wireframe, and below it the wire coloring: OBJ (with the objects' color) and RND
        col = row.column(align=True)
        line = col.row(align=True)
        # Square swatch: wire color used in Wireframe mode only
        swatch = line.row(align=True)
        swatch.ui_units_x = 1.5
        swatch.prop(wm, "sna_wire_color", text="")
        # Fixed widths on both lines: the pie stretches rows to the slot width proportionally,
        # so the same proportions keep the two swatches the same width.
        btn = line.row(align=True)
        btn.ui_units_x = 4.0
        btn.operator('sna.set_wireframe_shad_5cd18', text='Wireframe')
        line = col.row(align=True)
        line.scale_y = 0.7
        swatch = line.row(align=True)
        swatch.ui_units_x = 1.5
        swatch.prop(wm, "sna_obj_wire_color", text="")
        btn = line.row(align=True)
        btn.ui_units_x = 2.0
        btn.operator('sna.wire_color_object', text='OBJ',
                     depress=space.shading.wireframe_color_type == 'OBJECT')
        btn = line.row(align=True)
        btn.ui_units_x = 2.0
        btn.operator('sna.wire_color_random', text='RND',
                     depress=space.shading.wireframe_color_type == 'RANDOM')

        # East
        row = pie.row(align=True)
        row.scale_x = 0.95
        row.scale_y = 1.5
        # Square swatch: picking a color switches Solid to a custom Single color
        swatch = row.row(align=True)
        swatch.ui_units_x = 1.5
        swatch.prop(wm, "sna_solid_color", text="")
        # Solid, and below it MAT / RND (solid color type)
        col = row.column(align=True)
        col.operator('sna.set_solid_shad_a809d', text='Solid')
        line = col.row(align=True)
        line.scale_y = 0.7
        color_type = space.shading.color_type if space.shading.type == 'SOLID' else None
        line.operator('sna.solid_color_material', text='MAT', depress=color_type == 'MATERIAL')
        line.operator('sna.solid_color_random', text='RND', depress=color_type == 'RANDOM')
        row.operator('sna.set_solid_vcol_75d4a', text='SVcol')
        row.operator('sna.set_matcap_94fb0', text='Matcap')
        # Box with the current matcap, joined to Matcap; click: list of every matcap.
        # A dropdown, not template_icon_view: that one draws in its own block and can't join.
        row.prop(wm, "sna_matcap", text="", icon_only=True)

        # South: background, theme on top, custom (with its color) below
        col = pie.column(align=True)
        col.scale_y = 1.25
        col.operator('sna.set_bg_theme', text='BG Theme')
        row = col.row(align=True)
        row.operator('sna.set_bg_custom', text='BG Custom')
        swatch = row.row(align=True)          # color box on the right
        swatch.ui_units_x = 1.5
        swatch.prop(wm, "sna_bg_color", text="")

        # North
        pie.operator('sna.toggle_overlays_519f3', text='Overlays', icon='OVERLAY')

        # North-west
        pie.operator('sna.set_mat_shad_e3c82', text='Material', icon='MATERIAL')

        # North-east
        pie.operator('sna.set_render_shad_02048', text='Render', icon='SHADING_RENDERED')

        # South-west
        # Seams / Sharp overlays on the left of BackFaceCull / FaceOrient
        col = pie.column(align=True)
        col.scale_y = 1.25
        line = col.row(align=True)
        line.operator('sna.toggle_seams', text='Seams', depress=space.overlay.show_edge_seams)
        line.operator('sna.toggle_backfacecull_8e93f', text='BackFaceCull',
                      depress=space.shading.show_backface_culling)
        line = col.row(align=True)
        line.operator('sna.toggle_sharp', text='Sharp', depress=space.overlay.show_edge_sharp)
        line.operator('sna.toggle_faceorient_def8b', text='FaceOrient',
                      depress=space.overlay.show_face_orientation)

        # South-east
        row = pie.row(align=True)
        row.scale_y = 1.5
        row.operator('sna.set_flat_shad_0e168', text='Flat')
        row.operator('sna.set_vertex_color_50c8a', text='Vcol')


classes = (
    SNA_OT_Toggle_Overlays_519F3,
    SNA_OT_Set_Mat_Shad_E3C82,
    SNA_OT_Set_Render_Shad_02048,
    SNA_OT_Toggle_Backfacecull_8E93F,
    SNA_OT_Toggle_Faceorient_Def8B,
    SNA_MT_E8F7C,
    SNA_OT_Set_Vertex_Color_50C8A,
    SNA_OT_Set_Flat_Shad_0E168,
    SNA_OT_Set_Matcap_94Fb0,
    SNA_OT_Set_Wireframe_Shad_5Cd18,
    SNA_OT_Set_Wiresolid,
    SNA_OT_Set_Solid_Shad_A809D,
    SNA_OT_Set_Solid_Vcol_75D4A,
    SNA_OT_Set_Bg_Theme,
    SNA_OT_Set_Bg_Custom,
    SNA_OT_Wire_Color_Object,
    SNA_OT_Wire_Color_Random,
    SNA_OT_Solid_Color_Material,
    SNA_OT_Solid_Color_Random,
    SNA_OT_Toggle_Seams,
    SNA_OT_Toggle_Sharp,
)


def _remove_keymaps():
    for km, kmi in addon_keymaps:
        try:
            km.keymap_items.remove(kmi)
        except (RuntimeError, ReferenceError):
            pass
    addon_keymaps.clear()


def register():
    for cls in classes:
        bpy.utils.register_class(cls)

    bpy.types.WindowManager.sna_wire_color = bpy.props.FloatVectorProperty(
        name="Wire Color", description="Wire color used in Wireframe mode",
        subtype='COLOR', size=3, min=0.0, max=1.0, default=_hex_to_linear('#A1D08B'),
        update=_on_wire_color_update)
    bpy.types.WindowManager.sna_wiresolid_color = bpy.props.FloatVectorProperty(
        name="WireSolid Color", description="Wire color used in WireSolid mode",
        subtype='COLOR', size=3, min=0.0, max=1.0, default=(0.0, 0.0, 0.0),
        update=_on_wire_color_update)

    bpy.types.WindowManager.sna_solid_color = bpy.props.FloatVectorProperty(
        name="Solid Color", description="Custom Single color for Solid mode",
        subtype='COLOR', size=3, min=0.0, max=1.0, default=_hex_to_linear('#81898E'),
        update=_on_solid_color_update)
    bpy.types.WindowManager.sna_bg_color = bpy.props.FloatVectorProperty(
        name="Background Color", description="Custom viewport background color",
        subtype='COLOR', size=3, min=0.0, max=1.0, default=(0.0, 0.0, 0.0),
        update=_on_bg_color_update)
    bpy.types.WindowManager.sna_matcap = bpy.props.EnumProperty(
        name="Matcap", description="Matcap (click to pick another)",
        items=_matcap_enum_items, get=_get_matcap, set=_set_matcap)
    bpy.types.WindowManager.sna_obj_wire_color = bpy.props.FloatVectorProperty(
        name="Object Wire Color", description="Viewport display color of the selected objects "
        "(their wire color with Object wire coloring)",
        subtype='COLOR', size=3, min=0.0, max=1.0, default=(1.0, 1.0, 1.0),
        update=_on_obj_wire_color_update)

    _remove_keymaps()

    wm = bpy.context.window_manager
    kc = wm.keyconfigs.addon if wm else None
    if kc:
        km = kc.keymaps.new(name='3D View', space_type='VIEW_3D')
        kmi = km.keymap_items.new('wm.call_menu_pie', 'Z', 'PRESS',
                                  ctrl=False, alt=False, shift=False, repeat=False)
        kmi.properties.name = PIE_MENU_ID
        addon_keymaps.append((km, kmi))

        # Ctrl + Alt + W: toggle WireSolid
        kmi = km.keymap_items.new('sna.set_wiresolid', 'W', 'PRESS',
                                  ctrl=True, alt=True, shift=False)
        addon_keymaps.append((km, kmi))


def unregister():
    _remove_keymaps()

    del bpy.types.WindowManager.sna_wire_color
    del bpy.types.WindowManager.sna_wiresolid_color
    del bpy.types.WindowManager.sna_solid_color
    del bpy.types.WindowManager.sna_bg_color
    del bpy.types.WindowManager.sna_obj_wire_color
    del bpy.types.WindowManager.sna_matcap
    global _matcap_previews
    if _matcap_previews is not None:
        bpy.utils.previews.remove(_matcap_previews)
        _matcap_previews = None
    _matcap_items.clear()

    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
