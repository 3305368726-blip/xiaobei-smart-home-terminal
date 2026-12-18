from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

import bpy
from mathutils import Vector

WEB_ROOT = Path(__file__).resolve().parents[1]
BLEND_PATH = WEB_ROOT / "blender" / "xiaobei_apartment.blend"
GLB_PATH = WEB_ROOT / "public" / "models" / "xiaobei_apartment.glb"

REQUIRED_OBJECTS = {
    "appliance_living_light",
    "appliance_living_ac",
    "appliance_master_light",
    "appliance_master_ac",
    "appliance_second_light",
    "appliance_robot_vacuum",
    "appliance_air_purifier",
    "light_living_glow",
    "light_master_glow",
    "light_second_glow",
    "ac_living_fan",
    "ac_master_fan",
    "vacuum_robot_led",
    "purifier_air_led",
    "purifier_air_fan",
    "occupancy_living_marker",
    "occupancy_master_marker",
    "occupancy_second_marker",
    "label_living",
    "label_master",
    "label_second",
}
REQUIRED_APPLIANCES = {
    "living_light",
    "living_ac",
    "master_light",
    "master_ac",
    "second_light",
    "robot_vacuum",
    "air_purifier",
}


def world_bounds(obj) -> tuple[Vector, Vector]:
    corners = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    minimum = Vector(
        (
            min(point.x for point in corners),
            min(point.y for point in corners),
            min(point.z for point in corners),
        )
    )
    maximum = Vector(
        (
            max(point.x for point in corners),
            max(point.y for point in corners),
            max(point.z for point in corners),
        )
    )
    return minimum, maximum


def combined_bounds(objects) -> tuple[Vector, Vector]:
    bounds = [world_bounds(obj) for obj in objects]
    minimum = Vector(
        (
            min(item[0].x for item in bounds),
            min(item[0].y for item in bounds),
            min(item[0].z for item in bounds),
        )
    )
    maximum = Vector(
        (
            max(item[1].x for item in bounds),
            max(item[1].y for item in bounds),
            max(item[1].z for item in bounds),
        )
    )
    return minimum, maximum


def boxes_overlap(
    first: tuple[Vector, Vector],
    second: tuple[Vector, Vector],
    *,
    epsilon: float = 0.001,
) -> bool:
    return all(
        first[0][axis] < second[1][axis] - epsilon
        and second[0][axis] < first[1][axis] - epsilon
        for axis in range(3)
    )


def validate_ac_fan_clearance() -> None:
    objects = bpy.data.objects
    for name in ("living", "master"):
        unit = objects[f"ac_{name}_unit"]
        vent = objects[f"ac_{name}_vent"]
        fan = objects[f"ac_{name}_fan"]
        fan_children = [
            obj
            for obj in objects
            if obj.parent is fan and obj.type == "MESH"
        ]
        unit_min, unit_max = world_bounds(unit)
        vent_min, _ = world_bounds(vent)
        fan_origin = fan.matrix_world.translation

        max_radius = 0.0
        for child in fan_children:
            for vertex in child.data.vertices:
                world = child.matrix_world @ vertex.co
                max_radius = max(
                    max_radius,
                    ((world.x - fan_origin.x) ** 2 + (world.z - fan_origin.z) ** 2)
                    ** 0.5,
                )

        sweep_margin = min(
            fan_origin.x - unit_min.x,
            unit_max.x - fan_origin.x,
            fan_origin.z - unit_min.z,
            unit_max.z - fan_origin.z,
        )
        if max_radius > sweep_margin + 0.0001:
            raise SystemExit(
                f"ac_{name}_fan sweep radius {max_radius:.3f} exceeds "
                f"unit clearance {sweep_margin:.3f}"
            )

        _, fan_max = combined_bounds(fan_children)
        if fan_max.y >= vent_min.y:
            raise SystemExit(
                f"ac_{name}_fan intersects the front vent/body "
                f"({fan_max.y:.3f} >= {vent_min.y:.3f})"
            )


def validate_occupancy_clearance() -> None:
    objects = bpy.data.objects
    meshes = [obj for obj in objects if obj.type == "MESH"]
    for room_id in ("living", "master", "second"):
        marker_parts = [
            obj
            for obj in meshes
            if obj.name.startswith(f"occupancy_{room_id}_")
        ]
        if not marker_parts:
            raise SystemExit(f"missing occupancy marker geometry: {room_id}")
        marker_bounds = combined_bounds(marker_parts)
        for obj in meshes:
            if obj.name.startswith("occupancy_"):
                continue
            if boxes_overlap(marker_bounds, world_bounds(obj)):
                raise SystemExit(
                    f"occupancy_{room_id} marker intersects {obj.name}"
                )


def validate_blend() -> None:
    if not BLEND_PATH.exists():
        raise SystemExit(f"missing blend file: {BLEND_PATH}")
    bpy.ops.wm.open_mainfile(filepath=str(BLEND_PATH))
    objects = bpy.data.objects
    missing = sorted(name for name in REQUIRED_OBJECTS if name not in objects)
    if missing:
        raise SystemExit(f"missing required Blender objects: {missing}")
    found_appliances = {
        objects[name].get("appliance_id")
        for name in {
            "appliance_living_light",
            "appliance_living_ac",
            "appliance_master_light",
            "appliance_master_ac",
            "appliance_second_light",
            "appliance_robot_vacuum",
            "appliance_air_purifier",
        }
    }
    if found_appliances != REQUIRED_APPLIANCES:
        raise SystemExit(f"unexpected appliance ids: {sorted(found_appliances)}")
    validate_ac_fan_clearance()
    validate_occupancy_clearance()


def read_glb_json(path: Path) -> dict:
    data = path.read_bytes()
    if len(data) < 20 or data[:4] != b"glTF":
        raise SystemExit("exported file is not a binary glTF")
    version, total_length = struct.unpack_from("<II", data, 4)
    if version != 2 or total_length != len(data):
        raise SystemExit("invalid GLB header")
    chunk_length, chunk_type = struct.unpack_from("<II", data, 12)
    if chunk_type != 0x4E4F534A:
        raise SystemExit("first GLB chunk is not JSON")
    return json.loads(data[20 : 20 + chunk_length].decode("utf-8"))


def validate_glb() -> None:
    if not GLB_PATH.exists() or GLB_PATH.stat().st_size < 20_000:
        raise SystemExit(f"missing or too small GLB: {GLB_PATH}")
    payload = read_glb_json(GLB_PATH)
    names = {node.get("name") for node in payload.get("nodes", [])}
    missing = sorted(name for name in REQUIRED_OBJECTS if name not in names)
    if missing:
        raise SystemExit(f"missing required GLB nodes: {missing}")
    for node in payload.get("nodes", []):
        if node.get("name") in {
            "appliance_living_light",
            "appliance_living_ac",
            "appliance_master_light",
            "appliance_master_ac",
            "appliance_second_light",
            "appliance_robot_vacuum",
            "appliance_air_purifier",
        }:
            appliance_id = node.get("extras", {}).get("appliance_id")
            if not appliance_id:
                raise SystemExit(f"missing appliance_id on {node.get('name')}")


def main() -> int:
    validate_blend()
    validate_glb()
    print("Blender scene validation passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
