from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

import bpy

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
