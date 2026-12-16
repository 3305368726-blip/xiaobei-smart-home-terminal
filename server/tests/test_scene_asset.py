from __future__ import annotations

import json
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GLB_PATH = ROOT / "web" / "public" / "models" / "xiaobei_apartment.glb"

REQUIRED_APPLIANCES = {
    "living_light",
    "living_ac",
    "master_light",
    "master_ac",
    "second_light",
    "robot_vacuum",
    "air_purifier",
}
REQUIRED_NODES = {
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


def load_glb_json() -> dict:
    data = GLB_PATH.read_bytes()
    assert data[:4] == b"glTF"
    version, total_length = struct.unpack_from("<II", data, 4)
    assert version == 2
    assert total_length == len(data)
    chunk_length, chunk_type = struct.unpack_from("<II", data, 12)
    assert chunk_type == 0x4E4F534A
    return json.loads(data[20 : 20 + chunk_length].decode("utf-8"))


def test_blender_glb_contains_required_scene_contract() -> None:
    assert GLB_PATH.exists()
    assert GLB_PATH.stat().st_size > 20_000
    payload = load_glb_json()
    nodes = payload["nodes"]
    names = {node.get("name") for node in nodes}

    assert REQUIRED_NODES <= names
    appliance_extras = {
        node.get("extras", {}).get("appliance_id")
        for node in nodes
        if node.get("name", "").startswith("appliance_")
    }
    assert REQUIRED_APPLIANCES <= appliance_extras
    assert payload.get("materials")
