#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: apply-smart-home-layout.py <devices.json> <home.json>", file=sys.stderr)
        return 2
    registry_path = Path(sys.argv[1])
    layout_path = Path(sys.argv[2])
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    layout = json.loads(layout_path.read_text(encoding="utf-8"))
    if registry.get("home_id") != layout.get("home_id"):
        print("home_id mismatch between device registry and home layout", file=sys.stderr)
        return 3

    room_by_device = {
        room["device_id"]: room["name"]
        for room in layout.get("rooms", [])
        if room.get("device_id")
    }
    devices = registry.get("devices", [])
    changed: list[tuple[str, str, str]] = []
    for device in devices:
        device_id = device.get("device_id")
        target_room = room_by_device.get(device_id)
        if target_room and device.get("room") != target_room:
            changed.append((device_id, str(device.get("room", "")), target_room))
            device["room"] = target_room

    if not changed:
        print("Device room labels already match the home layout.")
        return 0

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = registry_path.with_name(f"{registry_path.name}.bak.{timestamp}")
    shutil.copy2(registry_path, backup_path)
    stat = registry_path.stat()
    temporary = registry_path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(registry, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.chmod(temporary, stat.st_mode & 0o777)
    if hasattr(os, "chown"):
        os.chown(temporary, stat.st_uid, stat.st_gid)
    temporary.replace(registry_path)
    for device_id, old_room, new_room in changed:
        print(f"updated {device_id}: {old_room!r} -> {new_room!r}")
    print(f"backup: {backup_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
