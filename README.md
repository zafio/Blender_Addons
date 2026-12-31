####RENAME TOOLS (coded by Luca Scheller)
Adds a modal operator to rename objects, and automatically renames object suffixes (based on Unity3D LOD naming) when duplicating an object: HI > LOD0 > LOD1 > LOD2... renaming also the mesh data name.

- CTRL+ALT+R = runs the rename tool (CTRL+ALT+R again deletes the whole name)
- Enter & LMB = Accept
- Esc & RMB = Cancel

####FRAME HOTKEYS
Adds hotkeys to improve control over animation playback. At Timeline, Graph or Dopesheet Editors:

- Q = Toggles preview range (turned on when an Action Editor is open at start or when a file opens, and whenever an area is switched to the Action Editor)
- W = Previous frame (loops within start & end frames; also in the 3D Viewport in Pose Mode, instead of cycling the selection tools)
- E = Next frame (loops within start & end frames; also in the 3D Viewport in Pose Mode)
- ALT+W / ALT+E = Previous / next keyframe of the row (Dope Sheet, Timeline) or curve (Graph Editor) under the cursor; over nothing, the summary's previous / next keyframe
- CTRL+ALT+W = Previous Action (loops within action list, auto-sets preview range for each one, back to frame 0)
- CTRL+ALT+E = Next Action (loops within action list, auto-sets preview range for each one, back to frame 0)
- 2 = Decreases Framerate by 5
- 3 = Increases Framerate by 5
- Timeline header: FPS field right after the playback buttons (shows the real rate, e.g. 29.97, when the base isn't 1)
- 3D Viewport: red dot and "Auto Key On" at the top centre while auto keying is on
- 3D Viewport: orange dot and "Auto Preview Range On (Q)" at the bottom centre while the preview range is on
- 3D Viewport: an orange-red dot marks each bone with a key on the current frame (at the centre of its custom shape when it has one, else halfway along the bone; on/off with Ctrl+Alt+D in Pose / Object Mode, in Viewport Overlays > Bones, or the add-on preferences; colour there too)

####PROJECT PAINT TOGGLE
Alt+S (Texture Paint mode) toggles "Occlude, Cull and Normal" at once; Alt+D toggles Bleed between 0 and its previous value.
Cursor: green = paint through, red = bleed on, blue = both, white = neither.
Paint through and Bleed are turned off whenever Blender starts or a file opens (a bleed that was on is kept for Alt+D).
https://www.youtube.com/watch?v=rL1v3YSVyCg

####EASY PIXEL INTERPOL
Makes pixel-art texturing quicker: no more trips to the Shader Editor to set Image Texture nodes to "Closest".

- New Image Texture nodes default to Closest (toggle and default mode in the add-on preferences; existing nodes are left untouched)
- CTRL+ALT+L = Toggles Closest / Linear for the active image (Image Editor, Texture Paint mode, or the active Image Texture node in the Shader Editor)
- Interpolation dropdown in the Image Editor header and the Texture Slots panel

####UV VERTEX PIVOT TRANSFORM
Rotates, mirrors and scales the UV selection using the closest vertex below the cursor as pivot (UV Editor). Works like Blender's own transforms: type a value, hold Ctrl to snap the angle, Alt to snap to 90º, Shift for precision.

Scale (<): press T while scaling and type a texel density (px/unit) to scale the selection to exactly that density (with X / Y: along that axis). The header shows the live texel density while scaling. The texture size comes from the UV Editor's image (or Pixeluv's custom size).

- CTRL+R = Rotate around the nearest vertex
- CTRL+X = Mirror around the nearest vertex (X again switches to Y axis, again turns mirror off)
- < = Scale from the nearest vertex (X / Y to constrain the axis, Ctrl snaps in whole texture pixels, or 0.1 steps without a texture)
- With Pixeluv's Preserve Texture on, 90º rotations and mirrors carry the painted pixels along (and Ctrl+Z undoes them)
- Enter & LMB = Accept
- Esc & RMB = Cancel


####UV OVERLAP SELECT
Selects overlapped (stacked / mirrored) UV elements together (UV Editor). Press the key of the select mode you are already in to toggle overlap selection; while it is active, the UV selection turns red whenever it actually contains overlapped elements.

- 1 / 2 / 3 / 4 again (on the active Vertex / Edge / Face / Island mode) = Toggles overlap selection
- Selecting an element also selects everything sitting at the same UV position; deselecting it deselects the overlapped partners too
- Works with UV Sync Selection on or off (Island mode only without sync)
- SHIFT+1 / 2 / 3 / 4 or SHIFT+W = Toggles a wire display: stacked faces pale green, overlapping faces mauve (colors and line width in the panel)
- N panel > Overlap tab: on/off button, tolerance, and "Keep On When Changing Mode"

####PIXELUV
Lays UV islands out on the texture's pixel grid for low poly / pixel art characters (UV Editor or 3D View in Edit Mode > Sidebar > Pixeluv, also in the UV menus). Works on the selected faces (all faces if none are selected) of every object in Edit Mode, packed together.

- Auto Unwrap = Auto Seams + unwrap + Character Density Preset + Pixel Perfect, in one click
- The Pixel Perfect buttons act on the selection: in the UV Editor with sync off the UV-selected islands, elsewhere the mesh-selected faces (nothing selected: everything shown). When only part of the layout is selected, Pixel Perfect gives it the density of the other UVs and Pack fits it in at its size, both into the free space round the rest - nothing else moves or gets overlapped. Only UVs the UV Editor shows count as the rest (with sync off, faces that aren't mesh-selected are left out); if there's no room, the message says how much of the texture the rest takes. Pack with Preserve Texture still packs everything
- All / Selection / UV Selection (under Auto Unwrap, also used by the Pixel Perfect, Straighten, Snap, Pack and Stack Mirrored buttons. On All, Auto Unwrap redoes everything, and the buttons act on the UV-selected islands when only some are selected, else on everything): Selection redoes only the mesh-selected faces, UV Selection only the UV-selected islands (UV sync off; with sync on both are the same) - from any editor, the 3D Viewport included, of every object in Edit Mode: seams only inside the selection, parts judged on the whole character, the density of the other UVs, packed into the free space round them (nothing else moves). If the texture is full it fits them at a little less density and says how much
- Seams: Mine Only (default) = Auto Unwrap uses only the seams you marked: no Auto Seams, straight to unwrap, density and Pixel Perfect
- Auto Seams: marks seams like a hand unwrap. Learned from hand-unwrapped characters (a small model predicts which edges an artist would cut), then every island is made a flat piece (tubes opened, closed parts cut on the most hidden side) and everything is mirrored left / right. The face is kept in one piece (forehead, mouth, chin; the nose too unless it comes apart cleanly) and never cut down the middle, so it is never split and stacked. Per object Seam Type: Auto, Organic (body), Hard Surface (props: cut the creases) or Tube (rope, cable). "Keep My Seams" builds around seams you marked. Rules mode uses crease angles instead of the model
- Pixel Perfect = Straighten + Density + Snap + Pack in one click (or run Straighten / Snap / Pack on their own)
- Orient Up: islands are turned so the model's up points up in the UV (straight grids in 90º steps, free-form islands by the exact angle, islands crossing the centre line with it exactly vertical); islands lying flat (top of the head, soles) get the front pointing up
- Snap: Bounds (default: only the island's outer edges go on pixel lines, the inside keeps its shape) or All Vertices
- Straighten: quad-grid islands (limbs, torso strips...) become perfect rectangles, sized from the real 3D edge lengths. Only applied when the stretch stays under "Max Distortion %" (default 25%); other islands keep their unwrap and are just rotated to sit straight. Islands mixing quads and triangles / n-gons (hands, caps...) and quad islands with a pole get their clean grid part straightened and pinned, and Blender's unwrap fits the rest around it (idea from noio's [Pixel-Unwrapper](https://github.com/noio/Pixel-Unwrapper))
- Fold Mirrored: folds the selected islands down the character's centre line, the -X half stacked on the +X half (works on the face, which Stack Mirrored leaves whole). Faces without an exact mirror twin stay as they are
- Symmetrize: makes the selected islands mirror-symmetric - the centre line on a pixel border, the -X half the mirror image of the +X half - so you can paint with a mirror brush and still make the sides differ
- Ctrl+F in the UV Editor: folds the island under the cursor, or unfolds a folded one across the vertical line through the UV vertex under the cursor (put it on a centre-line vertex). Pack afterwards if the unfolded half lands on other islands
- Group Islands (packing, on by default): each object's islands are packed together, and inside it each body part's (head, hands, body, legs...). If they don't fit grouped they pack as usual; with Fit Texture grouping may cost up to 5% of the density (the message says so)
- Density: Fit Texture (biggest density that fits), Fixed px/unit (eyedropper reads it from the selection) or Current Average
- Stack Mirrored L/R: islands that mirror each other across the object's X axis share the same pixels (the +X side is laid out, the -X one is stacked on it). Also as its own button. Islands folded onto themselves (left half over the right) are kept as they are
- Character Density Preset: head x2.4 (ends up about x2 the body, like the sample unwraps), hands x1.3, legs x0.8 by height / distance from the centre, hard-surface props x1.5; values in the Auto Unwrap box. Each island takes the multiplier of the part covering most of it, and islands that are the front and back of the same neck, arm or leg share one (Same Front and Back, on by default), so the density matches all round
- Checker (Texture box): switches the edited objects to a TD_GRID checker material at the texture size (1-pixel squares, dark / noisy light grey like the TD_GRID textures, Closest filtering, packed into the .blend), and back to their own materials with the same button. Their materials are kept (fake user) while the checker is on. See it with Solid > Texture or Material Preview. While it's on, changing Width / Height regenerates it at the new size; old sizes and, once switched off, the TD_GRID material and image are deleted (no leftover data)
- Show Texel Density (Density box, on by default): live readout at the top left of the UV Editor of the selected UVs' px/unit, overall and along X / Y; it follows a scale while you drag
- Panel sections (Auto Unwrap, Texture, Texel Density, Shape, Packing) fold with the arrow on their header; Auto Unwrap and the Pixel Perfect buttons stay visible
- Texel Density holds everything about px/unit in order of use: base density (mode, px/unit, live readout), character parts (multipliers with their px/unit, Get from Mesh, Apply, Select / Assign Part, Show Parts), selected islands (own multiplier / fixed px/unit), and Preserve Texel Density for snapping / packing
- The multipliers show their absolute px/unit (Fixed: the typed density; otherwise the last Pixel Perfect run's)
- Get from Mesh: reads the Head / Hands / Legs / Props multipliers from a character you unwrapped by hand (each part's px/unit divided by the body's)
- Show Parts: colours the faces by body part in the 3D Viewport and the UV Editor (head red, hands yellow, body blue, legs green, props violet, smaller / misc pink); the same colour sits left of each part in the panel
- Smaller / Misc part (pink, x0.5 by default): for faces that need less detail (insides, soles, hidden or minor pieces); only faces you assign to it with its + button
- Character Parts rows: the colour swatch selects that part's faces, the + next to it assigns the selected faces to it (multiplier applied right away); Selected Back to Automatic undoes it. An island still takes the multiplier covering most of its area
- Packing fills the texture from the top left corner; islands stay upright (straightened islands whose grid runs across the body are turned upright too)
- Single Pixel Fill: maps the selected faces onto one free pixel; with Preserve Texture it keeps their average colour
- Island Density: give the selected faces' islands their own fixed px/unit or a multiplier (e.g. x2 for the face). Stored on the mesh, so it's kept every time you re-run
- Straight rows and columns always snap to whole pixels and never collapse below 1 px
- Preserve Texel Density (+ tolerance, default 5%): snapping may not change an island's size by more than the tolerance; tiny pieces and thin strips that would are only moved onto the pixel grid, keeping their exact density
- Pack: whole-pixel packing with pixel padding, optional 90º rotation. Pack Shapes (default) packs the islands' real pixel shapes, so small islands fill the gaps of big ones (about 70-75% of the texture used instead of ~58% with boxes). Stacked / mirrored islands that share pixels stay together
- Preserve Texture (Pack button): the painted pixels move with their islands, so you can repack after painting. Packs every face of the edited objects
- Resize Texture: Canvas (more / less room, the painting stays where it is; choose the anchor, e.g. Top keeps the painting at the top and adds the space below) or Upscale (every pixel becomes N x N for finer painting)
- ALT+G (UV Editor) = Move Islands & Pixels: moves the selected islands in whole pixels and the painted pixels follow live (needs Preserve Texture on), together with a margin as wide as Padding. Mouse / Arrows (Shift = 8 px) move, R / Shift+R turn 90º, X / Y lock an axis, Enter & LMB accept, Esc & RMB cancel. The header warns when it overlaps another island or leaves the texture
- Copy Pixels / Fill (under Move Islands & Pixels; C while moving cycles them): Copy pastes the pixels and leaves the originals - for copies or variations (Shift+D the faces, then Alt+G); only the selected islands move, not islands stacked with them. In every mode islands that only intersect the selection stay where they are and keep their pixels; Cut and Fill bring along islands stacked exactly on it (mirrored pairs). Fill leaves black where the pixels were cut instead of transparent. Both also apply to UV Vertex Pivot Transform's Ctrl+R / Ctrl+X (with Preserve Texture on)
- Faces Only (next to Copy Pixels / Fill): Alt+G moves only the selected faces and their pixels, tearing them off the rest of their island, instead of the whole islands they belong to
- Ctrl+Z / Ctrl+Shift+Z undo and redo the texture changes too (Pack, Move, Fill, Resize, Pivot Rotate / Mirror). Restore Texture is still there as a manual fallback. Remember to save the image
- With UV Vertex Pivot Transform installed: its Ctrl+R (at 90º steps, e.g. holding Alt) and Ctrl+X carry the painted pixels too while Preserve Texture is on; the pivot snaps to the nearest pixel corner / centre so the pixels map exactly
- Texture size comes from the image in the UV Editor (or the material's image texture), or a custom size

####TRI LOOP SELECT
Edge loop and edge ring selection in Edit Mode that carries on through triangles. Pairs of triangles that make a quad (as Tris to Quads would join them) are walked as that quad, so loops and rings no longer stop at triangulated parts.

- ALT+click = Edge loop, SHIFT+ALT+click = add to / remove from the selection
- CTRL+ALT+click = Edge ring, SHIFT+CTRL+ALT+click = add to / remove from the selection
- When the loop or ring meets no triangles, Blender's own selection runs as usual; in Face select mode too
- Where it would stop (poles, n-gons, lone triangles), it carries on along the edge that clearly continues the direction it was going: for loops the straightest next edge (measured along the surface, so loops round low-poly tubes count as straight; where two loops share a stretch, it stays on the one that closes back on the clicked edge), for rings the edge across the face most parallel to the last one. It still stops when no edge is within the Max Bend angle (40° by default) or two are about equally good. Preferences: Follow Direction Where It Stops, Max Bend

####CAVITY BAKE
Bakes the Solid viewport's Cavity effect (World, Screen or Both) into a texture, with the viewport's own settings: tune it live, then bake (3D View > Sidebar > Cavity Bake). The viewport's cavity changes with the view; the bake computes every texel as if you were looking straight at it.

- Bake Cavity = Bakes the selected objects (active UV map, modifiers and pose included) into `<object>_cavity`; baking again updates the same image
- Output: Overlay (50% grey = no change; exact viewport look = color x texture x 2), Multiply (valleys only, on white) or Masks (ridges in red, valleys in green)
- Line Width: thickness of the Screen lines, in texels
- Samples: rays per texel for World (more = less noise, slower)
- Anti-Aliasing: Off for crisp pixel art lines
- One Image for All: several selected objects that share a texture
- Other Objects Count: nearby visible objects also make World cavities, as in the viewport
- Stacked / mirrored UVs: only one of the overlapping parts ends up in the texture


####WEIGHT PAINT EDGE FLIP
Fixes the triangulation while weight painting, without going to Edit Mode. Works on the posed mesh, also with Mirror, Subdivision and other modifiers on.

- CTRL+ALT+F over a triangle = Flips its edge closest to the cursor (between two triangles). Press again without moving the mouse to flip it back
- CTRL+ALT+F over a quad or n-gon = Triangulates that face (a quad gets the diagonal Blender was already drawing; press again to flip it)
- Weights, UVs, shape keys and custom normals are kept. It won't flip an edge that is a UV seam or separates two materials, or where the two triangles don't make a convex quad
- With a Mirror modifier, use it on the original half
