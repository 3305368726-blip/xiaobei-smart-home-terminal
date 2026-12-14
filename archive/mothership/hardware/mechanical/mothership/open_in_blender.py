"""Open a GLB in an interactive Blender window for visual inspection."""

import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def imported_objects():
    return [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]


def world_bounds(objects):
    points = [
        obj.matrix_world @ Vector(corner)
        for obj in objects
        for corner in obj.bound_box
    ]
    low = Vector(
        (
            min(point.x for point in points),
            min(point.y for point in points),
            min(point.z for point in points),
        )
    )
    high = Vector(
        (
            max(point.x for point in points),
            max(point.y for point in points),
            max(point.z for point in points),
        )
    )
    return low, high


def main():
    source = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(source))
    objects = imported_objects()
    if not objects:
        raise RuntimeError("GLB contained no mesh objects")

    low, high = world_bounds(objects)
    center = (low + high) * 0.5
    size = max(high - low)

    bpy.ops.object.camera_add(
        location=center + Vector((size * 1.35, -size * 1.55, size * 1.15))
    )
    camera = bpy.context.object
    direction = center - camera.location
    camera.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    camera.data.lens = 58
    bpy.context.scene.camera = camera

    bpy.ops.object.light_add(type="AREA", location=center + Vector((0, -size, size)))
    key = bpy.context.object
    key.data.energy = 900
    key.data.shape = "DISK"
    key.data.size = size * 1.2
    key.rotation_euler = (math.radians(28), 0, 0)

    bpy.ops.object.light_add(type="AREA", location=center + Vector((size, size * 0.3, size)))
    fill = bpy.context.object
    fill.data.energy = 550
    fill.data.size = size

    world = bpy.context.scene.world
    world.color = (0.015, 0.03, 0.055)

    for area in bpy.context.screen.areas:
        if area.type != "VIEW_3D":
            continue
        area.spaces.active.region_3d.view_perspective = "CAMERA"
        area.spaces.active.shading.type = "MATERIAL"

    bpy.context.scene.render.engine = "BLENDER_EEVEE_NEXT"
    bpy.context.scene.render.resolution_x = 1400
    bpy.context.scene.render.resolution_y = 1000
    bpy.context.scene.camera.data.lens = 58


if __name__ == "__main__":
    main()
