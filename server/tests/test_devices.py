from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.devices import DeviceRegistry, DeviceRegistryError
from app.security import hash_token


def write_registry(path: Path, *, enabled: bool = True) -> None:
    path.write_text(
        json.dumps(
            {
                "schema": 1,
                "home_id": "home-01",
                "devices": [
                    {
                        "device_id": "living-room-01",
                        "room": "客厅",
                        "voice_token_hash": hash_token("living-token"),
                        "enabled": enabled,
                    },
                    {
                        "device_id": "bedroom-01",
                        "room": "卧室",
                        "voice_token_hash": hash_token("bedroom-token"),
                        "enabled": True,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )


def test_registry_loads_multiple_devices(tmp_path: Path) -> None:
    path = tmp_path / "devices.json"
    write_registry(path)

    registry = DeviceRegistry.from_file(path)

    assert registry.home_id == "home-01"
    assert registry.get("living-room-01").room == "客厅"
    assert registry.get("bedroom-01").room == "卧室"
    assert len(registry.records) == 2


def test_registry_matches_voice_token_to_device(tmp_path: Path) -> None:
    path = tmp_path / "devices.json"
    write_registry(path)
    registry = DeviceRegistry.from_file(path)

    matched = registry.match_token("bedroom-token")

    assert matched is not None
    assert matched.device_id == "bedroom-01"
    assert registry.match_token("wrong-token") is None


def test_registry_does_not_match_disabled_device(tmp_path: Path) -> None:
    path = tmp_path / "devices.json"
    write_registry(path, enabled=False)
    registry = DeviceRegistry.from_file(path)

    assert registry.match_token("living-token") is None


def test_registry_legacy_factory_preserves_existing_token() -> None:
    registry = DeviceRegistry.legacy(
        home_id="home-01",
        device_id="xiaobei-01",
        token_hash=hash_token("legacy-token"),
        room="默认房间",
    )

    assert registry.match_token("legacy-token").device_id == "xiaobei-01"
    assert registry.get("xiaobei-01").room == "默认房间"


def test_registry_rejects_duplicate_device_ids(tmp_path: Path) -> None:
    path = tmp_path / "devices.json"
    path.write_text(
        json.dumps(
            {
                "schema": 1,
                "home_id": "home-01",
                "devices": [
                    {
                        "device_id": "same-id",
                        "room": "客厅",
                        "voice_token_hash": hash_token("one"),
                    },
                    {
                        "device_id": "same-id",
                        "room": "卧室",
                        "voice_token_hash": hash_token("two"),
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(DeviceRegistryError, match="duplicate"):
        DeviceRegistry.from_file(path)


def test_registry_rejects_duplicate_voice_token_hashes(tmp_path: Path) -> None:
    shared_hash = hash_token("shared-token")
    path = tmp_path / "devices.json"
    path.write_text(
        json.dumps(
            {
                "schema": 1,
                "home_id": "home-01",
                "devices": [
                    {
                        "device_id": "one",
                        "room": "客厅",
                        "voice_token_hash": shared_hash,
                    },
                    {
                        "device_id": "two",
                        "room": "卧室",
                        "voice_token_hash": shared_hash,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(DeviceRegistryError, match="token"):
        DeviceRegistry.from_file(path)


def test_registry_rejects_invalid_device_id() -> None:
    with pytest.raises(DeviceRegistryError, match="device_id"):
        DeviceRegistry.from_records(
            home_id="home-01",
            records=[
                {
                    "device_id": "Bad/ID",
                    "room": "客厅",
                    "voice_token_hash": hash_token("token"),
                }
            ],
        )
