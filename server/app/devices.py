from __future__ import annotations

import hmac
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.security import hash_token


class DeviceRegistryError(ValueError):
    pass


_IDENTIFIER = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
_SHA256_HEX = re.compile(r"^[0-9a-fA-F]{64}$")


@dataclass(frozen=True)
class DeviceRecord:
    device_id: str
    room: str
    voice_token_hash: str
    enabled: bool = True


@dataclass(frozen=True)
class DeviceRegistry:
    home_id: str
    records: tuple[DeviceRecord, ...]

    @classmethod
    def from_file(cls, path: str | Path) -> DeviceRegistry:
        source = Path(path)
        try:
            payload = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise DeviceRegistryError(f"cannot load device registry: {source}") from exc
        if not isinstance(payload, dict):
            raise DeviceRegistryError("device registry must be an object")
        if payload.get("schema") != 1:
            raise DeviceRegistryError("unsupported device registry schema")
        home_id = payload.get("home_id")
        devices = payload.get("devices")
        if not isinstance(home_id, str) or not home_id.strip():
            raise DeviceRegistryError("home_id is required")
        if not isinstance(devices, list):
            raise DeviceRegistryError("devices must be a list")
        return cls.from_records(home_id=home_id.strip(), records=devices)

    @classmethod
    def from_records(
        cls,
        *,
        home_id: str,
        records: Iterable[DeviceRecord | dict[str, Any]],
    ) -> DeviceRegistry:
        if not _IDENTIFIER.fullmatch(home_id):
            raise DeviceRegistryError("home_id must use lowercase letters, digits and hyphens")
        normalized: list[DeviceRecord] = []
        ids: set[str] = set()
        token_hashes: set[str] = set()
        for value in records:
            record = value if isinstance(value, DeviceRecord) else _record_from_dict(value)
            if record.device_id in ids:
                raise DeviceRegistryError(f"duplicate device_id: {record.device_id}")
            if record.voice_token_hash in token_hashes:
                raise DeviceRegistryError(
                    f"duplicate voice token hash for {record.device_id}"
                )
            ids.add(record.device_id)
            token_hashes.add(record.voice_token_hash)
            normalized.append(record)
        if not normalized:
            raise DeviceRegistryError("device registry must contain at least one device")
        return cls(home_id=home_id, records=tuple(normalized))

    @classmethod
    def legacy(
        cls,
        *,
        home_id: str,
        device_id: str,
        token_hash: str,
        room: str = "默认房间",
    ) -> DeviceRegistry:
        return cls.from_records(
            home_id=home_id,
            records=[
                {
                    "device_id": device_id,
                    "room": room,
                    "voice_token_hash": token_hash,
                }
            ],
        )

    def get(self, device_id: str) -> DeviceRecord | None:
        return next(
            (record for record in self.records if record.device_id == device_id),
            None,
        )

    def match_token(self, token: str) -> DeviceRecord | None:
        supplied_hash = hash_token(token)
        for record in self.records:
            if record.enabled and hmac.compare_digest(
                record.voice_token_hash.lower(), supplied_hash.lower()
            ):
                return record
        return None

    def rooms(self) -> tuple[str, ...]:
        return tuple(record.room for record in self.records)


def _record_from_dict(value: Any) -> DeviceRecord:
    if not isinstance(value, dict):
        raise DeviceRegistryError("device entry must be an object")
    device_id = value.get("device_id")
    room = value.get("room")
    token_hash = value.get("voice_token_hash")
    enabled = value.get("enabled", True)
    if not isinstance(device_id, str) or not _IDENTIFIER.fullmatch(device_id):
        raise DeviceRegistryError("device_id is required")
    if not isinstance(room, str) or not room.strip():
        raise DeviceRegistryError(f"room is required for {device_id}")
    if not isinstance(token_hash, str) or not _SHA256_HEX.fullmatch(token_hash):
        raise DeviceRegistryError(f"invalid voice_token_hash for {device_id}")
    if not isinstance(enabled, bool):
        raise DeviceRegistryError(f"enabled must be boolean for {device_id}")
    return DeviceRecord(
        device_id=device_id.strip(),
        room=room.strip(),
        voice_token_hash=token_hash.lower(),
        enabled=enabled,
    )
