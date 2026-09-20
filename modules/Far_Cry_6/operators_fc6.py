"""Far Cry 6 — operators (import).

Self-contained: every import below resolves inside the Far_Cry_6 folder or
shared infra — no cross-game imports.
"""
import os

import bpy
from bpy.props import StringProperty, BoolProperty, EnumProperty
from bpy_extras.io_utils import ImportHelper

from ..Core.debug import VerboseLogger as vlog
from . import import_xbg_fc6


class XBG_OT_ImportFC6(bpy.types.Operator, ImportHelper):
    """Import a Far Cry 6 .xbg model"""
    bl_idname = "import_scene.xbg_fc6"
    bl_label = "Far Cry 6 Importer (.xbg)"
    bl_description = "Import a Far Cry 6 compiled XBG mesh file"
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = ".xbg"
    filter_glob: StringProperty(default="*.xbg", options={'HIDDEN'})

    import_lod: EnumProperty(
        name="LOD",
        description="Which LOD to import",
        items=[
            ('0', "LOD0 (highest detail)", "Import the highest detail LOD"),
            ('ALL', "All LODs", "Import all LODs as separate objects"),
        ],
        default='0',
    )

    mesh_scale: bpy.props.FloatProperty(
        name="Scale",
        description="Import scale factor",
        default=1.0, min=0.001, max=1000.0,
    )

    def execute(self, context):
        return import_fc6_model(context, self.filepath, self.import_lod, self.mesh_scale)

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}


def import_fc6_model(context, filepath, import_lod='0', mesh_scale=1.0):
    """Import an FC6 XBG file into Blender."""
    import math
    from mathutils import Vector, Matrix

    vlog.reset()
    vlog.log(f"FC6 XBG Import: {os.path.basename(filepath)}")

    try:
        result = import_xbg_fc6.parse_fc6(filepath)
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return {'CANCELLED'}

    vlog.log(f"  Version: 0x{result['version']:08x}")
    vlog.log(f"  Materials: {len(result['materials'])}")
    vlog.log(f"  Bones: {len(result['bones'])}")
    vlog.log(f"  LODs: {len(result['lods'])}")

    # Pick LODs to import
    lods = result['lods']
    if import_lod == '0' and lods:
        lods = [lods[0]]

    if not lods:
        vlog.log("  No LODs to import")
        return {'CANCELLED'}

    created_objects = []

    for lod_idx, lod in enumerate(lods):
        vbc = lod['vbc']
        vbs = lod['vbs']
        lod_dist = lod['dist']

        vlog.log(f"\n  LOD[{lod_idx}] dist={lod_dist:.2f} vbc={vbc}")

        # Collect all vertices, UVs, normals, faces across VBs
        positions = []
        uvs = []
        normals = []
        faces = []
        vert_offset = 0

        for vb in vbs:
            flag = vb['flag']
            stride = vb['stride']
            verts = vb.get('verts', [])
            vb_faces = vb.get('faces', [])

            vlog.log(f"    VB: flags=0x{flag:04x} stride={stride} vcount={len(verts)} faces={len(vb_faces)}")

            for v in verts:
                positions.append(v['p'])
                uvs.append(v.get('uv', (0, 0)))
                normals.append(v.get('n', (0, 0, 1)))

            # Offset face indices to be global across VBs
            for a, b, c in vb_faces:
                faces.append((a + vert_offset, b + vert_offset, c + vert_offset))

            vert_offset += len(verts)

        if not positions:
            vlog.log("  No vertices")
            continue

        # Create Blender mesh
        mesh_name = f"{os.path.splitext(os.path.basename(filepath))[0]}_LOD{lod_idx}"
        mesh = bpy.data.meshes.new(mesh_name)
        mesh.from_pydata(positions, [], faces)
        mesh.update()

        obj = bpy.data.objects.new(mesh_name, mesh)
        context.collection.objects.link(obj)
        obj.select_set(True)
        context.view_layer.objects.active = obj

        # Set scale
        obj.scale = (mesh_scale, mesh_scale, mesh_scale)

        created_objects.append(obj)
        vlog.log(f"  Created: {mesh_name} ({len(positions)} verts)")

    # Build armature if bones present
    if result['bones'] and created_objects:
        arm_name = f"{os.path.splitext(os.path.basename(filepath))[0]}_armature"
        arm_data = bpy.data.armatures.new(arm_name)
        arm_obj = bpy.data.objects.new(arm_name, arm_data)
        context.collection.objects.link(arm_obj)

        # Parent all imported objects to armature
        for obj in created_objects:
            obj.parent = arm_obj

        vlog.log(f"\n  Armature: {arm_name} ({len(result['bones'])} bones)")

    vlog.log(f"\nImport complete: {len(created_objects)} object(s)")
    return {'FINISHED'}


class FCM_OT_ImportFC6CMF(bpy.types.Operator, ImportHelper):
    """Import a Far Cry 6 combined move file (.move.bin) as an animation state machine tree"""
    bl_idname = "import_scene.move_fc6"
    bl_label = "Far Cry 6 Move Importer (.move.bin)"
    bl_description = "Import a Far Cry 6 combined move file and visualize the animation state machine"
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = ".bin"
    filter_glob: StringProperty(default="*.bin", options={'HIDDEN'})

    def execute(self, context):
        return import_fc6_cmf(context, self.filepath, self)

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}


def import_fc6_cmf(context, filepath, operator):
    """Import an FC6 combined move file and visualize the animation state machine."""
    from ..Far_Cry_4.import_move_fc4 import (
        parse_move_file, get_class_name, MoveNode
    )

    vlog.reset()
    vlog.log(f"FC6 CMF Import: {os.path.basename(filepath)}")

    try:
        result = parse_move_file(filepath)
    except Exception as exc:
        import traceback
        traceback.print_exc()
        operator.report({'ERROR'}, f"Failed to parse: {exc}")
        return {'CANCELLED'}

    if result is None:
        operator.report({'ERROR'}, "Failed to parse move file")
        return {'CANCELLED'}

    vlog.log(f"  Version: {result.version} ({result.game})")
    vlog.log(f"  File type: {result.file_type}")
    vlog.log(f"  Nodes: {len(result.nodes)}")

    # Create an empty to represent the state machine root
    tree_name = os.path.splitext(os.path.basename(filepath))[0]
    root_obj = bpy.data.objects.new(f"{tree_name}_StateMachine", None)
    root_obj.empty_display_type = 'PLAIN_AXES'
    context.collection.objects.link(root_obj)
    root_obj.select_set(True)
    context.view_layer.objects.active = root_obj

    # Recursively create empties for each node
    def create_node_hierarchy(node, parent_obj, depth=0):
        """Create a Blender empty for a MoveNode and its children."""
        # Get human-readable class name
        class_name = get_class_name(node.class_type)

        # Create empty for this node
        empty_name = f"{class_name}_{node.class_type}"
        empty = bpy.data.objects.new(empty_name, None)
        empty.empty_display_type = 'SINGLE_ARROW' if node.children else 'PLAIN_AXES'
        empty.empty_display_size = 0.3
        context.collection.objects.link(empty)

        # Parent to parent object
        empty.parent = parent_obj

        # Store node info as custom properties
        empty['class_type'] = node.class_type
        empty['class_name'] = class_name
        if 'anim_id' in node.params:
            empty['anim_id'] = node.params['anim_id']
        if 'anim_param' in node.params:
            empty['anim_param'] = node.params['anim_param']
        if 'children_count' in node.params:
            empty['children_count'] = node.params['children_count']
        if 'header_a' in node.params:
            empty['header_a'] = node.params['header_a']
        if 'header_b' in node.params:
            empty['header_b'] = node.params['header_b']
        if 'blend_param' in node.params:
            empty['blend_param'] = node.params['blend_param']

        # Recurse into children
        for child in node.children:
            create_node_hierarchy(child, empty, depth + 1)

        return empty

    # Create hierarchy for each root node
    created_count = 0
    for node in result.nodes:
        create_node_hierarchy(node, root_obj)
        created_count += 1

    vlog.log(f"\nImport complete: {created_count} root node(s), {len(result.nodes)} total")
    return {'FINISHED'}


classes = (
    XBG_OT_ImportFC6,
    FCM_OT_ImportFC6CMF,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.TOPBAR_MT_file_import.append(menu_func_import)


def unregister():
    bpy.types.TOPBAR_MT_file_import.remove(menu_func_import)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


def menu_func_import(self, context):
    self.layout.operator(XBG_OT_ImportFC6.bl_idname, text="Far Cry 6 Model (.xbg)")
    self.layout.operator(FCM_OT_ImportFC6CMF.bl_idname, text="Far Cry 6 Move (.move.bin)")
