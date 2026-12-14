from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.devices import DeviceRecord, DeviceRegistry

TOPIC_PATTERN = re.compile(
    r"^xiaobei/v1/homes/(?P<home_id>[^/]+)/devices/"
    r"(?P<device_id>[^/]+)/(?P<kind>telemetry|availability)$"
)
REQUIRED_SENSORS = {"dht22", "cjs701", "light", "motion"}


class TelemetryError(ValueError):
    pass


@dataclass(frozen=True)
class DeviceTelemetry:
    device: DeviceRecord
    seq: int
    uptime_ms: int
    reason: str
    sensors: dict[str, Any]
    received_at: datetime
    online: bool = True

    def age_seconds(self, now: datetime) -> float:
        return max(0.0, (now - self.received_at).total_seconds())

    def is_stale(self, now: datetime, *, stale_seconds: float = 15) -> bool:
        return not self.online or self.age_seconds(now) > stale_seconds


class TelemetryStore:
    def __init__(self, *, registry: DeviceRegistry, stale_seconds: int = 15) -> None:
        self.registry = registry
        self.stale_seconds = stale_seconds
        self._latest: dict[str, DeviceTelemetry] = {}

    def handle_message(
        self,
        topic: str,
        raw_payload: str | bytes,
        *,
        now: datetime | None = None,
    ) -> DeviceTelemetry:
        home_id, device_id, kind = _parse_topic(topic)
        if home_id != self.registry.home_id:
            raise TelemetryError("home_id does not match registry")
        device = self.registry.get(device_id)
        if device is None or not device.enabled:
            raise TelemetryError("device is not registered")
        current_time = now or datetime.now(UTC)
        if kind == "availability":
            return self._handle_availability(device, raw_payload, current_time)
        return self._handle_telemetry(device, raw_payload, current_time)

    def latest(
        self,
        device_id: str,
        *,
        now: datetime | None = None,
    ) -> DeviceTelemetry | None:
        del now
        return self._latest.get(device_id)

    def all(self, *, now: datetime | None = None) -> list[DeviceTelemetry]:
        del now
        return [
            self._latest[record.device_id]
            for record in self.registry.records
            if record.device_id in self._latest
        ]

    def _handle_telemetry(
        self,
        device: DeviceRecord,
        raw_payload: str | bytes,
        now: datetime,
    ) -> DeviceTelemetry:
        try:
            payload = json.loads(raw_payload)
        except (TypeError, json.JSONDecodeError) as exc:
            raise TelemetryError("invalid telemetry JSON") from exc
        if not isinstance(payload, dict):
            raise TelemetryError("telemetry must be an object")
        if payload.get("schema") != 1:
            raise TelemetryError("unsupported telemetry schema")
        if payload.get("home_id") != self.registry.home_id:
            raise TelemetryError("home_id mismatch")
        if payload.get("device_id") != device.device_id:
            raise TelemetryError("device_id mismatch")
        sensors = payload.get("sensors")
        if not isinstance(sensors, dict) or set(sensors) != REQUIRED_SENSORS:
            raise TelemetryError("sensors payload is incomplete")
        seq = payload.get("seq")
        uptime_ms = payload.get("uptime_ms")
        reason = payload.get("reason")
        if not isinstance(seq, int) or seq < 0:
            raise TelemetryError("seq must be a non-negative integer")
        if not isinstance(uptime_ms, int) or uptime_ms < 0:
            raise TelemetryError("uptime_ms must be a non-negative integer")
        if not isinstance(reason, str) or not reason:
            raise TelemetryError("reason is required")

        snapshot = DeviceTelemetry(
            device=device,
            seq=seq,
            uptime_ms=uptime_ms,
            reason=reason,
            sensors=sensors,
            received_at=now,
            online=True,
        )
        self._latest[device.device_id] = snapshot
        return snapshot

    def _handle_availability(
        self,
        device: DeviceRecord,
        raw_payload: str | bytes,
        now: datetime,
    ) -> DeviceTelemetry:
        payload = (
            raw_payload.decode("utf-8")
            if isinstance(raw_payload, bytes)
            else raw_payload
        ).strip()
        if payload not in {"online", "offline"}:
            raise TelemetryError("availability must be online or offline")
        previous = self._latest.get(device.device_id)
        snapshot = DeviceTelemetry(
            device=device,
            seq=previous.seq if previous else 0,
            uptime_ms=previous.uptime_ms if previous else 0,
            reason=previous.reason if previous else "availability",
            sensors=previous.sensors if previous else {},
            received_at=previous.received_at if previous else now,
            online=payload == "online",
        )
        self._latest[device.device_id] = snapshot
        return snapshot


def _parse_topic(topic: str) -> tuple[str, str, str]:
    match = TOPIC_PATTERN.fullmatch(topic)
    if match is None:
        raise TelemetryError("topic does not match telemetry contract")
    return match.group("home_id"), match.group("device_id"), match.group("kind")
