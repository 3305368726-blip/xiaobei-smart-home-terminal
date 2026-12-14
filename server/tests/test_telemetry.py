from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from app.devices import DeviceRegistry
from app.security import hash_token
from app.telemetry import TelemetryError, TelemetryStore


def registry() -> DeviceRegistry:
    return DeviceRegistry.from_records(
        home_id="home-01",
        records=[
            {
                "device_id": "living-room-01",
                "room": "客厅",
                "voice_token_hash": hash_token("living-token"),
            },
            {
                "device_id": "bedroom-01",
                "room": "卧室",
                "voice_token_hash": hash_token("bedroom-token"),
            },
        ],
    )


def payload(device_id: str = "living-room-01", *, seq: int = 1) -> bytes:
    return json.dumps(
        {
            "schema": 1,
            "home_id": "home-01",
            "device_id": device_id,
            "seq": seq,
            "uptime_ms": 123000,
            "reason": "periodic",
            "sensors": {
                "dht22": {
                    "valid": True,
                    "temperature_c": 23.4,
                    "humidity_pct": 51.2,
                    "age_ms": 800,
                    "error": None,
                },
                "cjs701": {
                    "valid": True,
                    "hcho_mg_m3": 0.012,
                    "tvoc_mg_m3": 0.135,
                    "eco2_ppm": 620,
                    "temperature_c": 24.1,
                    "humidity_pct": 48.0,
                    "aqi": 35,
                    "eco_ppm": 2.5,
                    "age_ms": 900,
                    "error": None,
                },
                "light": {
                    "valid": True,
                    "raw": 1420,
                    "millivolts": 1144,
                    "error": None,
                },
                "motion": {
                    "valid": True,
                    "detected": False,
                    "error": None,
                },
            },
        }
    ).encode()


def test_store_accepts_valid_telemetry() -> None:
    store = TelemetryStore(registry=registry(), stale_seconds=15)
    now = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)

    snapshot = store.handle_message(
        "xiaobei/v1/homes/home-01/devices/living-room-01/telemetry",
        payload(),
        now=now,
    )

    assert snapshot.device.room == "客厅"
    assert snapshot.sensors["dht22"]["temperature_c"] == 23.4
    assert snapshot.is_stale(now + timedelta(seconds=14)) is False
    assert snapshot.is_stale(now + timedelta(seconds=16)) is True


def test_store_marks_device_offline_from_availability() -> None:
    store = TelemetryStore(registry=registry(), stale_seconds=15)
    now = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
    store.handle_message(
        "xiaobei/v1/homes/home-01/devices/living-room-01/telemetry",
        payload(),
        now=now,
    )

    store.handle_message(
        "xiaobei/v1/homes/home-01/devices/living-room-01/availability",
        b"offline",
        now=now + timedelta(seconds=1),
    )

    snapshot = store.latest("living-room-01", now=now + timedelta(seconds=2))
    assert snapshot is not None
    assert snapshot.online is False
    assert snapshot.is_stale(now + timedelta(seconds=2)) is True


def test_availability_online_does_not_refresh_sensor_timestamp() -> None:
    store = TelemetryStore(registry=registry(), stale_seconds=15)
    now = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
    store.handle_message(
        "xiaobei/v1/homes/home-01/devices/living-room-01/telemetry",
        payload(),
        now=now,
    )

    store.handle_message(
        "xiaobei/v1/homes/home-01/devices/living-room-01/availability",
        b"online",
        now=now + timedelta(seconds=10),
    )

    snapshot = store.latest("living-room-01", now=now + timedelta(seconds=10))
    assert snapshot is not None
    assert snapshot.received_at == now


def test_store_keeps_multiple_rooms() -> None:
    store = TelemetryStore(registry=registry(), stale_seconds=15)
    now = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
    for device_id in ("living-room-01", "bedroom-01"):
        store.handle_message(
            f"xiaobei/v1/homes/home-01/devices/{device_id}/telemetry",
            payload(device_id),
            now=now,
        )

    assert {item.device.room for item in store.all(now=now)} == {"客厅", "卧室"}


def test_store_rejects_device_id_mismatch() -> None:
    store = TelemetryStore(registry=registry(), stale_seconds=15)

    with pytest.raises(TelemetryError, match="device_id"):
        store.handle_message(
            "xiaobei/v1/homes/home-01/devices/bedroom-01/telemetry",
            payload("living-room-01"),
        )


def test_store_rejects_unknown_topic() -> None:
    store = TelemetryStore(registry=registry(), stale_seconds=15)

    with pytest.raises(TelemetryError, match="topic"):
        store.handle_message("other/topic", payload())
