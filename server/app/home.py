from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from app.devices import DeviceRegistry
from app.telemetry import DeviceTelemetry, TelemetryStore

LOGGER = logging.getLogger("xiaobei.home")

_IDENTIFIER = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
_LOCAL_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{1,62}$")
_APPLIANCE_KINDS = {"light", "ac", "vacuum", "purifier"}
_DISPLAY_OCCUPANCY_HOLD_SECONDS = 3.0


class HomeError(ValueError):
    pass


class HomeNotFoundError(HomeError):
    pass


@dataclass(frozen=True)
class RoomConfig:
    room_id: str
    name: str
    device_id: str | None
    simulated: bool
    aliases: tuple[str, ...] = ()
    simulated_temperature_c: float | None = None
    simulated_humidity_pct: float | None = None
    simulated_aqi: int = 30
    simulated_eco2_ppm: int = 600
    simulated_tvoc_mg_m3: float = 0.08
    simulated_hcho_mg_m3: float = 0.006


@dataclass(frozen=True)
class ApplianceConfig:
    appliance_id: str
    name: str
    room_id: str
    kind: str
    control: str = "virtual"


@dataclass(frozen=True)
class HomeLayout:
    home_id: str
    rooms: tuple[RoomConfig, ...]
    appliances: tuple[ApplianceConfig, ...]

    @classmethod
    def from_file(cls, path: str | Path) -> HomeLayout:
        source = Path(path)
        try:
            payload = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise HomeError(f"cannot load home layout: {source}") from exc
        if not isinstance(payload, dict) or payload.get("schema") != 1:
            raise HomeError("home layout schema must be 1")
        home_id = payload.get("home_id")
        rooms = payload.get("rooms")
        appliances = payload.get("appliances")
        if not isinstance(home_id, str) or not _IDENTIFIER.fullmatch(home_id):
            raise HomeError("home_id is required")
        if not isinstance(rooms, list) or not rooms:
            raise HomeError("rooms must be a non-empty list")
        if not isinstance(appliances, list) or not appliances:
            raise HomeError("appliances must be a non-empty list")

        parsed_rooms = tuple(_room_from_dict(item) for item in rooms)
        parsed_appliances = tuple(_appliance_from_dict(item) for item in appliances)
        layout = cls(
            home_id=home_id,
            rooms=parsed_rooms,
            appliances=parsed_appliances,
        )
        layout.validate()
        return layout

    @classmethod
    def default(cls, *, home_id: str, registry: DeviceRegistry) -> HomeLayout:
        devices = list(registry.records)
        living_device = next(
            (
                record.device_id
                for record in devices
                if record.enabled and record.room in {"客厅", "默认房间"}
            ),
            devices[0].device_id if devices else None,
        )
        layout = cls(
            home_id=home_id,
            rooms=(
                RoomConfig(
                    room_id="living_room",
                    name="客厅",
                    device_id=living_device,
                    simulated=living_device is None,
                    aliases=("客厅", "起居室"),
                ),
                RoomConfig(
                    room_id="master_bedroom",
                    name="主卧",
                    device_id=None,
                    simulated=True,
                    aliases=("主卧", "主卧室"),
                    simulated_temperature_c=24.0,
                    simulated_humidity_pct=52.0,
                    simulated_aqi=32,
                    simulated_eco2_ppm=620,
                    simulated_tvoc_mg_m3=0.08,
                    simulated_hcho_mg_m3=0.008,
                ),
                RoomConfig(
                    room_id="second_bedroom",
                    name="次卧",
                    device_id=None,
                    simulated=True,
                    aliases=("次卧", "次卧室"),
                    simulated_temperature_c=23.5,
                    simulated_humidity_pct=50.0,
                    simulated_aqi=28,
                    simulated_eco2_ppm=560,
                    simulated_tvoc_mg_m3=0.06,
                    simulated_hcho_mg_m3=0.006,
                ),
            ),
            appliances=(
                ApplianceConfig("living_light", "客厅灯", "living_room", "light"),
                ApplianceConfig("living_ac", "客厅空调", "living_room", "ac"),
                ApplianceConfig("master_light", "主卧灯", "master_bedroom", "light"),
                ApplianceConfig("master_ac", "主卧空调", "master_bedroom", "ac"),
                ApplianceConfig("second_light", "次卧灯", "second_bedroom", "light"),
                ApplianceConfig("robot_vacuum", "扫地机器人", "living_room", "vacuum"),
                ApplianceConfig("air_purifier", "空气净化器", "living_room", "purifier"),
            ),
        )
        layout.validate()
        return layout

    def validate(self, registry: DeviceRegistry | None = None) -> None:
        if not _IDENTIFIER.fullmatch(self.home_id):
            raise HomeError("home_id must use lowercase letters, digits and hyphens")
        room_ids: set[str] = set()
        device_ids: set[str] = set()
        for room in self.rooms:
            if room.room_id in room_ids:
                raise HomeError(f"duplicate room_id: {room.room_id}")
            room_ids.add(room.room_id)
            if not room.name.strip():
                raise HomeError(f"room name is required for {room.room_id}")
            if room.simulated and room.device_id is not None:
                raise HomeError(f"simulated room cannot have device_id: {room.room_id}")
            if not room.simulated and room.device_id is None:
                raise HomeError(f"sensor room requires device_id: {room.room_id}")
            if room.device_id is not None:
                if room.device_id in device_ids:
                    raise HomeError(f"device mapped more than once: {room.device_id}")
                device_ids.add(room.device_id)
        appliance_ids: set[str] = set()
        light_rooms: set[str] = set()
        for appliance in self.appliances:
            if appliance.appliance_id in appliance_ids:
                raise HomeError(f"duplicate appliance_id: {appliance.appliance_id}")
            appliance_ids.add(appliance.appliance_id)
            if appliance.room_id not in room_ids:
                raise HomeError(
                    f"unknown room for appliance {appliance.appliance_id}: {appliance.room_id}"
                )
            if appliance.kind not in _APPLIANCE_KINDS:
                raise HomeError(f"unsupported appliance kind: {appliance.kind}")
            if appliance.control != "virtual":
                raise HomeError(f"unsupported appliance control: {appliance.control}")
            if appliance.kind == "light":
                if appliance.room_id in light_rooms:
                    raise HomeError(f"duplicate light in room: {appliance.room_id}")
                light_rooms.add(appliance.room_id)
        if registry is not None:
            if registry.home_id != self.home_id:
                raise HomeError("home layout home_id does not match device registry")
            known_devices = {record.device_id for record in registry.records if record.enabled}
            for room in self.rooms:
                if room.device_id is not None and room.device_id not in known_devices:
                    raise HomeError(
                        f"room {room.room_id} references unknown device {room.device_id}"
                    )

    def room(self, room_id: str) -> RoomConfig:
        for room in self.rooms:
            if room.room_id == room_id:
                return room
        raise HomeNotFoundError(f"unknown room: {room_id}")

    def appliance(self, appliance_id: str) -> ApplianceConfig:
        for appliance in self.appliances:
            if appliance.appliance_id == appliance_id:
                return appliance
        raise HomeNotFoundError(f"unknown appliance: {appliance_id}")

    def room_for_device(self, device_id: str) -> RoomConfig | None:
        return next((room for room in self.rooms if room.device_id == device_id), None)


@dataclass(frozen=True)
class AutomationSettings:
    auto_light_enabled: bool = True
    auto_vacuum_enabled: bool = True
    auto_purifier_enabled: bool = True
    purifier_aqi_threshold: int = 100
    dark_threshold_raw: int = 1500
    dark_when: str = "above"
    occupancy_off_delay_seconds: int = 120

    def validate(self) -> None:
        if not 0 <= self.dark_threshold_raw <= 4095:
            raise HomeError("dark_threshold_raw must be between 0 and 4095")
        if self.dark_when not in {"below", "above"}:
            raise HomeError("dark_when must be below or above")
        if not 5 <= self.occupancy_off_delay_seconds <= 3600:
            raise HomeError("occupancy_off_delay_seconds must be between 5 and 3600")
        if not 0 <= self.purifier_aqi_threshold <= 500:
            raise HomeError("purifier_aqi_threshold must be between 0 and 500")

    def to_dict(self) -> dict[str, Any]:
        return {
            "auto_light_enabled": self.auto_light_enabled,
            "auto_vacuum_enabled": self.auto_vacuum_enabled,
            "auto_purifier_enabled": self.auto_purifier_enabled,
            "purifier_aqi_threshold": self.purifier_aqi_threshold,
            "dark_threshold_raw": self.dark_threshold_raw,
            "dark_when": self.dark_when,
            "occupancy_off_delay_seconds": self.occupancy_off_delay_seconds,
        }

    @classmethod
    def from_dict(cls, value: Any) -> AutomationSettings:
        if not isinstance(value, dict):
            return cls()
        defaults = cls()
        try:
            settings = cls(
                auto_light_enabled=bool(
                    value.get("auto_light_enabled", defaults.auto_light_enabled)
                ),
                auto_vacuum_enabled=bool(
                    value.get("auto_vacuum_enabled", defaults.auto_vacuum_enabled)
                ),
                auto_purifier_enabled=bool(
                    value.get("auto_purifier_enabled", defaults.auto_purifier_enabled)
                ),
                purifier_aqi_threshold=int(
                    value.get(
                        "purifier_aqi_threshold",
                        defaults.purifier_aqi_threshold,
                    )
                ),
                dark_threshold_raw=int(
                    value.get("dark_threshold_raw", defaults.dark_threshold_raw)
                ),
                dark_when=str(value.get("dark_when", defaults.dark_when)),
                occupancy_off_delay_seconds=int(
                    value.get(
                        "occupancy_off_delay_seconds",
                        defaults.occupancy_off_delay_seconds,
                    )
                ),
            )
            settings.validate()
            return settings
        except (TypeError, ValueError, HomeError):
            return defaults


@dataclass
class _RoomRuntime:
    occupied: bool = False
    present_occupied: bool = False
    present_last_signal_at: datetime | None = None
    occupied_available: bool = False
    last_motion_at: datetime | None = None
    dark: bool | None = None
    dark_available: bool = False
    manual_override: bool = False
    last_state_key: tuple[bool, bool] | None = None
    sim_occupied: bool = False
    sim_dark: bool = True
    occupancy_source: str = "sensor"


@dataclass(frozen=True)
class ApplianceState:
    appliance: ApplianceConfig
    on: bool
    updated_at: str | None


class HomeController:
    def __init__(
        self,
        *,
        layout: HomeLayout,
        telemetry: TelemetryStore,
        state_path: str | Path | None = None,
    ) -> None:
        self.layout = layout
        self.telemetry = telemetry
        self._state_path = Path(state_path) if state_path else None
        self._lock = threading.RLock()
        self._automation = AutomationSettings()
        self._appliance_on = {item.appliance_id: False for item in layout.appliances}
        self._appliance_updated_at: dict[str, str | None] = {
            item.appliance_id: None for item in layout.appliances
        }
        self._rooms = {
            room.room_id: _RoomRuntime(
                sim_dark=True,
                occupancy_source="sensor" if not room.simulated else "simulation",
            )
            for room in layout.rooms
        }
        self._vacuum_manual_override = False
        self._vacuum_last_state_key: tuple[bool, bool] | None = None
        self._purifier_manual_override = False
        self._purifier_last_state_key: tuple[bool, bool] | None = None
        self._revision = 0
        self._load_state()

    @property
    def revision(self) -> int:
        return self._revision

    def rooms(self) -> tuple[RoomConfig, ...]:
        return self.layout.rooms

    def appliances(self) -> tuple[ApplianceConfig, ...]:
        return self.layout.appliances

    def room_for_device(self, device_id: str) -> RoomConfig | None:
        return self.layout.room_for_device(device_id)

    def appliance(self, appliance_id: str) -> ApplianceConfig:
        return self.layout.appliance(appliance_id)

    def room(self, room_id: str) -> RoomConfig:
        return self.layout.room(room_id)

    def appliance_states(self) -> list[ApplianceState]:
        with self._lock:
            return [
                ApplianceState(
                    appliance=item,
                    on=self._appliance_on[item.appliance_id],
                    updated_at=self._appliance_updated_at[item.appliance_id],
                )
                for item in self.layout.appliances
            ]

    def find_room(self, text: str) -> RoomConfig | None:
        matches: list[tuple[int, RoomConfig]] = []
        for room in self.layout.rooms:
            names = {room.name, *room.aliases}
            for name in names:
                if name and name in text:
                    matches.append((len(name), room))
        if not matches:
            return None
        matches.sort(key=lambda item: item[0], reverse=True)
        return matches[0][1]

    def appliance_for(self, *, room_id: str, kind: str) -> ApplianceConfig | None:
        return next(
            (
                item
                for item in self.layout.appliances
                if item.room_id == room_id and item.kind == kind
            ),
            None,
        )

    def appliance_by_kind(self, kind: str) -> ApplianceConfig | None:
        return next(
            (item for item in self.layout.appliances if item.kind == kind),
            None,
        )

    def set_appliance_state(
        self,
        appliance_id: str,
        on: bool,
        *,
        source: str,
        now: datetime | None = None,
    ) -> ApplianceState:
        current_time = _ensure_aware(now)
        with self._lock:
            appliance = self.layout.appliance(appliance_id)
            self._evaluate_room_unlocked(appliance.room_id, current_time)
            changed = self._set_appliance_unlocked(
                appliance_id,
                bool(on),
                current_time,
                source=source,
            )
            if appliance.kind == "light":
                self._rooms[appliance.room_id].manual_override = True
            elif appliance.kind == "vacuum":
                self._vacuum_manual_override = True
            elif appliance.kind == "purifier":
                self._purifier_manual_override = True
            if changed:
                self._revision += 1
                self._persist()
            return ApplianceState(
                appliance=appliance,
                on=self._appliance_on[appliance_id],
                updated_at=self._appliance_updated_at[appliance_id],
            )

    def set_simulation(
        self,
        room_id: str,
        *,
        occupied: bool,
        dark: bool,
        now: datetime | None = None,
    ) -> None:
        current_time = _ensure_aware(now)
        with self._lock:
            room = self.layout.room(room_id)
            if not room.simulated:
                raise HomeError(f"room is using real sensors: {room_id}")
            runtime = self._rooms[room_id]
            changed = runtime.sim_occupied != occupied or runtime.sim_dark != dark
            runtime.sim_occupied = bool(occupied)
            runtime.sim_dark = bool(dark)
            self._evaluate_room_unlocked(room_id, current_time)
            if changed:
                self._revision += 1

    def update_automation(
        self,
        *,
        auto_light_enabled: bool | None = None,
        auto_vacuum_enabled: bool | None = None,
        auto_purifier_enabled: bool | None = None,
        purifier_aqi_threshold: int | None = None,
        dark_threshold_raw: int | None = None,
        dark_when: str | None = None,
        occupancy_off_delay_seconds: int | None = None,
        now: datetime | None = None,
    ) -> AutomationSettings:
        current_time = _ensure_aware(now)
        with self._lock:
            updated = replace(
                self._automation,
                **{
                    key: value
                    for key, value in {
                        "auto_light_enabled": auto_light_enabled,
                        "auto_vacuum_enabled": auto_vacuum_enabled,
                        "auto_purifier_enabled": auto_purifier_enabled,
                        "purifier_aqi_threshold": purifier_aqi_threshold,
                        "dark_threshold_raw": dark_threshold_raw,
                        "dark_when": dark_when,
                        "occupancy_off_delay_seconds": occupancy_off_delay_seconds,
                    }.items()
                    if value is not None
                },
            )
            updated.validate()
            changed = updated != self._automation
            self._automation = updated
            if changed:
                for runtime in self._rooms.values():
                    runtime.manual_override = False
                    runtime.last_state_key = None
                self._vacuum_manual_override = False
                self._vacuum_last_state_key = None
                self._purifier_manual_override = False
                self._purifier_last_state_key = None
                for room in self.layout.rooms:
                    self._evaluate_room_unlocked(room.room_id, current_time)
                self._revision += 1
                self._persist()
            return self._automation

    def snapshot(self, *, now: datetime | None = None) -> dict[str, Any]:
        current_time = _ensure_aware(now)
        with self._lock:
            for room in self.layout.rooms:
                self._evaluate_room_unlocked(room.room_id, current_time)
            self._evaluate_vacuum_unlocked(current_time)
            self._evaluate_purifier_unlocked(current_time)

            appliances_by_room: dict[str, list[dict[str, Any]]] = {}
            for item in self.layout.appliances:
                appliances_by_room.setdefault(item.room_id, []).append(
                    {
                        "appliance_id": item.appliance_id,
                        "name": item.name,
                        "kind": item.kind,
                        "control": item.control,
                        "on": self._appliance_on[item.appliance_id],
                        "updated_at": self._appliance_updated_at[item.appliance_id],
                    }
                )

            rooms = [
                self._room_snapshot_unlocked(room, current_time, appliances_by_room)
                for room in self.layout.rooms
            ]
            return {
                "schema": 1,
                "home_id": self.layout.home_id,
                "revision": self._revision,
                "server_time": current_time.isoformat(),
                "automation": self._automation.to_dict(),
                "rooms": rooms,
                "appliances": [
                    {
                        "appliance_id": item.appliance_id,
                        "name": item.name,
                        "room_id": item.room_id,
                        "kind": item.kind,
                        "control": item.control,
                        "on": self._appliance_on[item.appliance_id],
                        "updated_at": self._appliance_updated_at[item.appliance_id],
                    }
                    for item in self.layout.appliances
                ],
            }

    def appliance_context(self, *, now: datetime | None = None) -> str:
        snapshot = self.snapshot(now=now)
        lines = []
        for item in snapshot["appliances"]:
            state = "打开" if item["on"] else "关闭"
            lines.append(f"{item['name']}（虚拟设备）：{state}")
        return "；".join(lines) if lines else "暂无电器状态。"

    def _room_snapshot_unlocked(
        self,
        room: RoomConfig,
        now: datetime,
        appliances_by_room: dict[str, list[dict[str, Any]]],
    ) -> dict[str, Any]:
        runtime = self._rooms[room.room_id]
        snapshot = self._device_snapshot(room)
        online = snapshot.online if snapshot is not None else False
        stale = snapshot is None or snapshot.is_stale(
            now,
            stale_seconds=self.telemetry.stale_seconds,
        )
        sensors = snapshot.sensors if snapshot is not None and not stale else {}
        air = sensors.get("cjs701") if isinstance(sensors.get("cjs701"), dict) else {}
        if room.simulated:
            temperature = room.simulated_temperature_c
            humidity = room.simulated_humidity_pct
            light_raw = 2800 if runtime.sim_dark else 700
            light_millivolts = _adc_to_millivolts(light_raw)
            aqi = room.simulated_aqi
            eco2_ppm = room.simulated_eco2_ppm
            tvoc_mg_m3 = room.simulated_tvoc_mg_m3
            hcho_mg_m3 = room.simulated_hcho_mg_m3
        else:
            temperature = _valid_sensor_value(air, "temperature_c")
            humidity = _valid_sensor_value(air, "humidity_pct")
            light_raw = _valid_sensor_value(sensors.get("light"), "raw")
            light_millivolts = _valid_sensor_value(sensors.get("light"), "millivolts")
            aqi = _valid_sensor_value(air, "aqi")
            eco2_ppm = _valid_sensor_value(air, "eco2_ppm")
            tvoc_mg_m3 = _valid_sensor_value(air, "tvoc_mg_m3")
            hcho_mg_m3 = _valid_sensor_value(air, "hcho_mg_m3")
        return {
            "room_id": room.room_id,
            "name": room.name,
            "source": "simulation" if room.simulated else "sensor",
            "device_id": room.device_id,
            "online": None if room.simulated else online,
            "stale": False if room.simulated else stale,
            "occupancy": {
                "available": runtime.occupied_available,
                "present": runtime.present_occupied,
                "source": runtime.occupancy_source,
                "last_motion_at": (
                    runtime.last_motion_at.isoformat() if runtime.last_motion_at else None
                ),
            },
            "dark": {
                "available": runtime.dark_available,
                "is_dark": runtime.dark,
            },
            "light": {
                "valid": light_raw is not None,
                "raw": light_raw,
                "millivolts": light_millivolts,
            },
            "temperature_c": temperature,
            "humidity_pct": humidity,
            "aqi": aqi,
            "eco2_ppm": eco2_ppm,
            "tvoc_mg_m3": tvoc_mg_m3,
            "hcho_mg_m3": hcho_mg_m3,
            "simulation": (
                {
                    "occupied": runtime.sim_occupied,
                    "dark": runtime.sim_dark,
                }
                if room.simulated
                else None
            ),
            "appliances": appliances_by_room.get(room.room_id, []),
        }

    def _evaluate_room_unlocked(self, room_id: str, now: datetime) -> None:
        room = self.layout.room(room_id)
        runtime = self._rooms[room_id]
        snapshot = self._device_snapshot(room)

        if room.simulated:
            runtime.occupied_available = True
            runtime.occupancy_source = "simulation"
            runtime.occupied = runtime.sim_occupied
            runtime.present_occupied = runtime.sim_occupied
            runtime.last_motion_at = now if runtime.occupied else None
            runtime.dark_available = True
            runtime.dark = runtime.sim_dark
        else:
            self._update_real_occupancy(runtime, snapshot, now)
            self._update_real_darkness(runtime, snapshot, now)

        if not runtime.occupied_available or not runtime.dark_available:
            return
        state_key = (runtime.occupied, bool(runtime.dark))
        if state_key != runtime.last_state_key:
            runtime.last_state_key = state_key
            runtime.manual_override = False

        if not self._automation.auto_light_enabled or runtime.manual_override:
            return
        light = self.appliance_for(room_id=room_id, kind="light")
        if light is None:
            return
        if (
            runtime.occupied
            and runtime.dark
            and not self._appliance_on[light.appliance_id]
        ):
            if self._set_appliance_unlocked(
                light.appliance_id,
                True,
                now,
                source="automation",
            ):
                self._revision += 1
                self._persist()
        elif (
            not runtime.occupied
            and self._appliance_on[light.appliance_id]
            and self._set_appliance_unlocked(
                light.appliance_id,
                False,
                now,
                source="automation",
            )
        ):
            self._revision += 1
            self._persist()

    def _update_real_occupancy(
        self,
        runtime: _RoomRuntime,
        snapshot: DeviceTelemetry | None,
        now: datetime,
    ) -> None:
        runtime.occupancy_source = "sensor"
        if snapshot is None or snapshot.is_stale(
            now,
            stale_seconds=self.telemetry.stale_seconds,
        ):
            runtime.occupied_available = False
            return
        motion = snapshot.sensors.get("motion")
        if not isinstance(motion, dict) or not motion.get("valid"):
            runtime.occupied_available = False
            return
        detected = motion.get("detected")
        if not isinstance(detected, bool):
            runtime.occupied_available = False
            return
        runtime.occupied_available = True
        raw_detected = motion.get("raw_detected")
        present_signal = raw_detected if isinstance(raw_detected, bool) else detected
        if present_signal:
            runtime.present_occupied = True
            runtime.present_last_signal_at = now
        elif (
            runtime.present_last_signal_at is not None
            and (now - runtime.present_last_signal_at).total_seconds()
            < _DISPLAY_OCCUPANCY_HOLD_SECONDS
        ):
            runtime.present_occupied = True
        else:
            runtime.present_occupied = False
            runtime.present_last_signal_at = None
        occupied = motion.get("occupied")
        if isinstance(occupied, bool):
            if not occupied:
                runtime.occupied = False
                runtime.last_motion_at = None
                return
            runtime.occupied = True
            age_ms = motion.get("last_motion_age_ms")
            if (
                isinstance(age_ms, int)
                and not isinstance(age_ms, bool)
                and age_ms >= 0
            ):
                runtime.last_motion_at = now - timedelta(milliseconds=age_ms)
            else:
                runtime.last_motion_at = now
            return
        if detected:
            runtime.occupied = True
            runtime.last_motion_at = now
            return
        if runtime.occupied:
            last_motion = runtime.last_motion_at or now
            elapsed = (now - last_motion).total_seconds()
            if elapsed >= self._automation.occupancy_off_delay_seconds:
                runtime.occupied = False
                runtime.last_motion_at = None

    def _update_real_darkness(
        self,
        runtime: _RoomRuntime,
        snapshot: DeviceTelemetry | None,
        now: datetime,
    ) -> None:
        if snapshot is None or snapshot.is_stale(
            now,
            stale_seconds=self.telemetry.stale_seconds,
        ):
            runtime.dark_available = False
            return
        light = snapshot.sensors.get("light")
        if not isinstance(light, dict) or not light.get("valid"):
            runtime.dark_available = False
            return
        raw = light.get("raw")
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            runtime.dark_available = False
            return
        threshold = self._automation.dark_threshold_raw
        raw_value = float(raw)
        if self._automation.dark_when == "below":
            runtime.dark = raw_value < threshold
        else:
            runtime.dark = raw_value > threshold
        runtime.dark_available = True

    def _evaluate_vacuum_unlocked(self, now: datetime) -> None:
        vacuum = self.appliance_by_kind("vacuum")
        if vacuum is None:
            return
        all_available = all(
            self._rooms[room.room_id].occupied_available for room in self.layout.rooms
        )
        home_empty = all_available and not any(
            self._rooms[room.room_id].occupied for room in self.layout.rooms
        )
        state_key = (all_available, home_empty)
        if state_key != self._vacuum_last_state_key:
            self._vacuum_last_state_key = state_key
            self._vacuum_manual_override = False
        if (
            not self._automation.auto_vacuum_enabled
            or not all_available
            or self._vacuum_manual_override
        ):
            return
        desired = home_empty
        if (
            self._appliance_on[vacuum.appliance_id] != desired
            and self._set_appliance_unlocked(
                vacuum.appliance_id,
                desired,
                now,
                source="automation",
            )
        ):
            self._revision += 1
            self._persist()

    def _evaluate_purifier_unlocked(self, now: datetime) -> None:
        purifier = self.appliance_by_kind("purifier")
        if purifier is None:
            return
        aqi_values: list[float] = []
        for room in self.layout.rooms:
            if room.simulated:
                continue
            snapshot = self._device_snapshot(room)
            if snapshot is None or snapshot.is_stale(
                now,
                stale_seconds=self.telemetry.stale_seconds,
            ):
                continue
            air = snapshot.sensors.get("cjs701")
            aqi = _valid_sensor_value(air, "aqi")
            if aqi is not None:
                aqi_values.append(float(aqi))
        available = bool(aqi_values)
        air_bad = (
            available
            and max(aqi_values) >= self._automation.purifier_aqi_threshold
        )
        state_key = (available, air_bad)
        if state_key != self._purifier_last_state_key:
            self._purifier_last_state_key = state_key
            self._purifier_manual_override = False
        if (
            not self._automation.auto_purifier_enabled
            or not available
            or self._purifier_manual_override
        ):
            return
        desired = air_bad
        if (
            self._appliance_on[purifier.appliance_id] != desired
            and self._set_appliance_unlocked(
                purifier.appliance_id,
                desired,
                now,
                source="automation",
            )
        ):
            self._revision += 1
            self._persist()

    def _set_appliance_unlocked(
        self,
        appliance_id: str,
        on: bool,
        now: datetime,
        *,
        source: str,
    ) -> bool:
        changed = self._appliance_on[appliance_id] != on
        self._appliance_on[appliance_id] = on
        if changed:
            self._appliance_updated_at[appliance_id] = now.isoformat()
            LOGGER.info(
                "appliance_changed appliance_id=%s on=%s source=%s",
                appliance_id,
                str(on).lower(),
                source,
            )
        return changed

    def _device_snapshot(self, room: RoomConfig) -> DeviceTelemetry | None:
        if room.device_id is None:
            return None
        return self.telemetry.latest(room.device_id)

    def _load_state(self) -> None:
        if self._state_path is None or not self._state_path.exists():
            return
        try:
            payload = json.loads(self._state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            LOGGER.warning("ignoring unreadable home state file")
            return
        if not isinstance(payload, dict) or payload.get("schema") != 1:
            return
        appliances = payload.get("appliances")
        if isinstance(appliances, dict):
            for appliance_id in self._appliance_on:
                value = appliances.get(appliance_id)
                if isinstance(value, dict) and isinstance(value.get("on"), bool):
                    self._appliance_on[appliance_id] = value["on"]
                    updated = value.get("updated_at")
                    if isinstance(updated, str):
                        self._appliance_updated_at[appliance_id] = updated
        self._automation = AutomationSettings.from_dict(payload.get("automation"))
        self._automation.validate()

    def _persist(self) -> None:
        if self._state_path is None:
            return
        payload = {
            "schema": 1,
            "appliances": {
                appliance_id: {
                    "on": self._appliance_on[appliance_id],
                    "updated_at": self._appliance_updated_at[appliance_id],
                }
                for appliance_id in self._appliance_on
            },
            "automation": self._automation.to_dict(),
        }
        temporary_name: str | None = None
        try:
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self._state_path.parent,
                prefix="home-state-",
                suffix=".tmp",
                delete=False,
            ) as temporary:
                temporary_name = temporary.name
                json.dump(payload, temporary, ensure_ascii=False, indent=2)
                temporary.write("\n")
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temporary_name, self._state_path)
        except OSError:
            LOGGER.warning("failed to persist home state")
            if temporary_name:
                try:
                    Path(temporary_name).unlink(missing_ok=True)
                except OSError:
                    pass


def _ensure_aware(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(UTC)
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    return now


def _valid_sensor_value(sensor: Any, key: str) -> int | float | None:
    if not isinstance(sensor, dict) or not sensor.get("valid"):
        return None
    value = sensor.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def _adc_to_millivolts(raw: int) -> int:
    return round(raw * 3300 / 4095)


def _room_from_dict(value: Any) -> RoomConfig:
    if not isinstance(value, dict):
        raise HomeError("room entry must be an object")
    room_id = value.get("room_id")
    name = value.get("name")
    device_id = value.get("device_id")
    simulated = value.get("simulated")
    aliases = value.get("aliases", [])
    simulated_temperature_c = _optional_number(
        value.get("simulated_temperature_c"),
        "simulated_temperature_c",
    )
    simulated_humidity_pct = _optional_number(
        value.get("simulated_humidity_pct"),
        "simulated_humidity_pct",
    )
    simulated_aqi = _optional_int(
        value.get("simulated_aqi"),
        "simulated_aqi",
        default=30,
    )
    simulated_eco2_ppm = _optional_int(
        value.get("simulated_eco2_ppm"),
        "simulated_eco2_ppm",
        default=600,
    )
    simulated_tvoc_mg_m3 = _optional_number(
        value.get("simulated_tvoc_mg_m3"),
        "simulated_tvoc_mg_m3",
    )
    simulated_hcho_mg_m3 = _optional_number(
        value.get("simulated_hcho_mg_m3"),
        "simulated_hcho_mg_m3",
    )
    if not isinstance(room_id, str) or not _LOCAL_ID.fullmatch(room_id):
        raise HomeError("room_id is required")
    if not isinstance(name, str) or not name.strip():
        raise HomeError(f"room name is required for {room_id}")
    if device_id is not None and (
        not isinstance(device_id, str) or not _IDENTIFIER.fullmatch(device_id)
    ):
        raise HomeError(f"invalid device_id for {room_id}")
    if not isinstance(simulated, bool):
        raise HomeError(f"simulated must be boolean for {room_id}")
    if not isinstance(aliases, list) or not all(isinstance(item, str) for item in aliases):
        raise HomeError(f"aliases must be a string list for {room_id}")
    return RoomConfig(
        room_id=room_id,
        name=name.strip(),
        device_id=device_id,
        simulated=simulated,
        aliases=tuple(item.strip() for item in aliases if item.strip()),
        simulated_temperature_c=simulated_temperature_c,
        simulated_humidity_pct=simulated_humidity_pct,
        simulated_aqi=simulated_aqi,
        simulated_eco2_ppm=simulated_eco2_ppm,
        simulated_tvoc_mg_m3=(
            0.08 if simulated_tvoc_mg_m3 is None else simulated_tvoc_mg_m3
        ),
        simulated_hcho_mg_m3=(
            0.006 if simulated_hcho_mg_m3 is None else simulated_hcho_mg_m3
        ),
    )


def _appliance_from_dict(value: Any) -> ApplianceConfig:
    if not isinstance(value, dict):
        raise HomeError("appliance entry must be an object")
    appliance_id = value.get("appliance_id")
    name = value.get("name")
    room_id = value.get("room_id")
    kind = value.get("kind")
    control = value.get("control", "virtual")
    if not isinstance(appliance_id, str) or not _LOCAL_ID.fullmatch(appliance_id):
        raise HomeError("appliance_id is required")
    if not isinstance(name, str) or not name.strip():
        raise HomeError(f"appliance name is required for {appliance_id}")
    if not isinstance(room_id, str) or not _LOCAL_ID.fullmatch(room_id):
        raise HomeError(f"room_id is required for {appliance_id}")
    if not isinstance(kind, str) or kind not in _APPLIANCE_KINDS:
        raise HomeError(f"invalid kind for {appliance_id}")
    if not isinstance(control, str) or control not in {"virtual"}:
        raise HomeError(f"invalid control for {appliance_id}")
    return ApplianceConfig(
        appliance_id=appliance_id,
        name=name.strip(),
        room_id=room_id,
        kind=kind,
        control=control,
    )


def _optional_number(value: Any, field: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise HomeError(f"{field} must be a number")
    return float(value)


def _optional_int(value: Any, field: str, *, default: int) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise HomeError(f"{field} must be a non-negative integer")
    return value
