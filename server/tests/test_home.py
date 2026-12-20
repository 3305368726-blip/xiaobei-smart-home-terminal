from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.devices import DeviceRegistry
from app.home import AutomationSettings, HomeController, HomeLayout
from app.security import hash_token
from app.telemetry import TelemetryStore


def fixed_now() -> datetime:
    return datetime(2026, 12, 16, 10, 0, tzinfo=UTC)


def registry() -> DeviceRegistry:
    return DeviceRegistry.from_records(
        home_id="home-01",
        records=[
            {
                "device_id": "living-room-01",
                "room": "客厅",
                "voice_token_hash": hash_token("living-token"),
            }
        ],
    )


def layout() -> HomeLayout:
    return HomeLayout.default(home_id="home-01", registry=registry())


def telemetry_payload(
    *,
    detected: bool,
    raw_detected: bool | None = None,
    occupied: bool | None = None,
    last_motion_age_ms: int | None = None,
    light_raw: int = 500,
    aqi: int = 30,
    seq: int = 1,
) -> bytes:
    motion: dict[str, object] = {
        "valid": True,
        "detected": detected,
        "error": None,
    }
    if raw_detected is not None:
        motion["raw_detected"] = raw_detected
    if occupied is not None:
        motion["occupied"] = occupied
    if last_motion_age_ms is not None:
        motion["last_motion_age_ms"] = last_motion_age_ms
    return json.dumps(
        {
            "schema": 1,
            "home_id": "home-01",
            "device_id": "living-room-01",
            "seq": seq,
            "uptime_ms": 100000,
            "reason": "periodic",
            "sensors": {
                "dht22": {
                    "valid": True,
                    "temperature_c": 23.4,
                    "humidity_pct": 51.2,
                    "age_ms": 500,
                    "error": None,
                },
                "cjs701": {
                    "valid": True,
                    "hcho_mg_m3": 0.01,
                    "tvoc_mg_m3": 0.12,
                    "eco2_ppm": 600,
                    "temperature_c": 23.8,
                    "humidity_pct": 50.0,
                    "aqi": aqi,
                    "eco_ppm": 2.0,
                    "age_ms": 500,
                    "error": None,
                },
                "light": {
                    "valid": True,
                    "raw": light_raw,
                    "millivolts": 1000,
                    "error": None,
                },
                "motion": motion,
            },
        }
    ).encode()


def store() -> TelemetryStore:
    return TelemetryStore(registry=registry(), stale_seconds=15)


def send_telemetry(
    target: TelemetryStore,
    *,
    now: datetime,
    detected: bool,
    raw_detected: bool | None = None,
    occupied: bool | None = None,
    last_motion_age_ms: int | None = None,
    light_raw: int = 500,
    aqi: int = 30,
    seq: int = 1,
) -> None:
    target.handle_message(
        "xiaobei/v1/homes/home-01/devices/living-room-01/telemetry",
        telemetry_payload(
            detected=detected,
            raw_detected=raw_detected,
            occupied=occupied,
            last_motion_age_ms=last_motion_age_ms,
            light_raw=light_raw,
            aqi=aqi,
            seq=seq,
        ),
        now=now,
    )


def appliance_state(controller: HomeController, appliance_id: str, *, now: datetime) -> bool:
    snapshot = controller.snapshot(now=now)
    return bool(
        next(
            item["on"]
            for item in snapshot["appliances"]
            if item["appliance_id"] == appliance_id
        )
    )


def test_default_layout_has_three_rooms_and_seven_appliances() -> None:
    current = layout()

    assert [room.name for room in current.rooms] == ["客厅", "主卧", "次卧"]
    assert len(current.appliances) == 7
    assert {item.kind for item in current.appliances} == {
        "light",
        "ac",
        "vacuum",
        "purifier",
    }


def test_example_home_layout_loads_and_validates() -> None:
    project_root = Path(__file__).resolve().parents[2]
    layout_path = project_root / "deploy" / "home.example.json"
    deployed = HomeLayout.from_file(layout_path)
    devices = DeviceRegistry.from_records(
        home_id="home-01",
        records=[
            {
                "device_id": "xiaobei-01",
                "room": "客厅",
                "voice_token_hash": hash_token("xiaobei-token"),
            }
        ],
    )

    deployed.validate(devices)

    assert [room.name for room in deployed.rooms] == ["客厅", "主卧", "次卧"]
    assert [item.appliance_id for item in deployed.appliances] == [
        "living_light",
        "living_ac",
        "master_light",
        "master_ac",
        "second_light",
        "robot_vacuum",
        "air_purifier",
    ]
    assert deployed.rooms[1].simulated_aqi == 32
    assert deployed.rooms[1].simulated_eco2_ppm == 620
    assert deployed.rooms[1].simulated_tvoc_mg_m3 == 0.08
    assert deployed.rooms[1].simulated_hcho_mg_m3 == 0.008


def test_real_pir_auto_light_turns_on_and_off_after_delay() -> None:
    telemetry_store = store()
    controller = HomeController(layout=layout(), telemetry=telemetry_store)
    now = fixed_now()
    send_telemetry(telemetry_store, now=now, detected=True, light_raw=3000, seq=1)

    first = controller.snapshot(now=now)
    living = next(room for room in first["rooms"] if room["room_id"] == "living_room")
    assert living["occupancy"]["present"] is True
    assert living["dark"]["is_dark"] is True
    assert appliance_state(controller, "living_light", now=now) is True

    during_hold = now + timedelta(seconds=60)
    send_telemetry(
        telemetry_store,
        now=during_hold,
        detected=False,
        light_raw=3000,
        seq=2,
    )
    assert appliance_state(controller, "living_light", now=during_hold) is True

    after_delay = now + timedelta(seconds=121)
    send_telemetry(
        telemetry_store,
        now=after_delay,
        detected=False,
        light_raw=3000,
        seq=3,
    )
    snapshot = controller.snapshot(now=after_delay)
    living = next(room for room in snapshot["rooms"] if room["room_id"] == "living_room")
    assert living["occupancy"]["present"] is False
    assert appliance_state(controller, "living_light", now=after_delay) is False


def test_device_stable_occupancy_is_not_held_twice() -> None:
    telemetry_store = store()
    controller = HomeController(layout=layout(), telemetry=telemetry_store)
    now = fixed_now()
    send_telemetry(
        telemetry_store,
        now=now,
        detected=False,
        raw_detected=True,
        occupied=True,
        last_motion_age_ms=1000,
        light_raw=3000,
        seq=1,
    )

    occupied = controller.snapshot(now=now)
    living = next(
        room for room in occupied["rooms"] if room["room_id"] == "living_room"
    )
    assert living["occupancy"]["present"] is True
    assert living["occupancy"]["last_motion_at"] == "2026-12-16T09:59:59+00:00"

    cleared = now + timedelta(seconds=5)
    send_telemetry(
        telemetry_store,
        now=cleared,
        detected=False,
        occupied=False,
        last_motion_age_ms=121000,
        light_raw=3000,
        seq=2,
    )
    snapshot = controller.snapshot(now=cleared)
    living = next(room for room in snapshot["rooms"] if room["room_id"] == "living_room")
    assert living["occupancy"]["present"] is False
    assert living["occupancy"]["last_motion_at"] is None


def test_cloud_presence_tracks_raw_pir_while_vacuum_waits_for_stable_clear() -> None:
    telemetry_store = store()
    controller = HomeController(layout=layout(), telemetry=telemetry_store)
    now = fixed_now()
    send_telemetry(
        telemetry_store,
        now=now,
        detected=False,
        raw_detected=False,
        occupied=True,
        last_motion_age_ms=1000,
        light_raw=900,
        seq=1,
    )

    holding = controller.snapshot(now=now)
    living = next(
        room for room in holding["rooms"] if room["room_id"] == "living_room"
    )
    states = {item["appliance_id"]: item["on"] for item in holding["appliances"]}
    assert living["occupancy"]["available"] is True
    assert living["occupancy"]["present"] is False
    assert states["robot_vacuum"] is False

    cleared = now + timedelta(seconds=5)
    send_telemetry(
        telemetry_store,
        now=cleared,
        detected=False,
        raw_detected=False,
        occupied=False,
        last_motion_age_ms=121000,
        light_raw=900,
        seq=2,
    )
    released = controller.snapshot(now=cleared)
    states = {item["appliance_id"]: item["on"] for item in released["appliances"]}
    assert states["robot_vacuum"] is True


def test_cloud_presence_holds_three_seconds_after_raw_signal() -> None:
    telemetry_store = store()
    controller = HomeController(layout=layout(), telemetry=telemetry_store)
    now = fixed_now()
    send_telemetry(
        telemetry_store,
        now=now,
        detected=True,
        raw_detected=True,
        occupied=True,
        last_motion_age_ms=0,
        light_raw=900,
        seq=1,
    )

    assert controller.snapshot(now=now)["rooms"][0]["occupancy"]["present"] is True

    raw_released = now + timedelta(seconds=1)
    send_telemetry(
        telemetry_store,
        now=raw_released,
        detected=False,
        raw_detected=False,
        occupied=True,
        last_motion_age_ms=1000,
        light_raw=900,
        seq=2,
    )

    held = controller.snapshot(now=now + timedelta(seconds=2.9))
    assert held["rooms"][0]["occupancy"]["present"] is True
    states = {item["appliance_id"]: item["on"] for item in held["appliances"]}
    assert states["robot_vacuum"] is False

    expired = controller.snapshot(now=now + timedelta(seconds=3.1))
    assert expired["rooms"][0]["occupancy"]["present"] is False
    states = {item["appliance_id"]: item["on"] for item in expired["appliances"]}
    assert states["robot_vacuum"] is False


def test_bright_room_does_not_auto_turn_on_light() -> None:
    telemetry_store = store()
    controller = HomeController(layout=layout(), telemetry=telemetry_store)
    now = fixed_now()
    send_telemetry(telemetry_store, now=now, detected=True, light_raw=500)

    snapshot = controller.snapshot(now=now)
    living = next(room for room in snapshot["rooms"] if room["room_id"] == "living_room")
    assert living["dark"]["is_dark"] is False
    assert appliance_state(controller, "living_light", now=now) is False


def test_manual_override_holds_until_occupancy_or_darkness_changes() -> None:
    telemetry_store = store()
    controller = HomeController(layout=layout(), telemetry=telemetry_store)
    now = fixed_now()
    send_telemetry(telemetry_store, now=now, detected=True, light_raw=3000, seq=1)
    assert appliance_state(controller, "living_light", now=now) is True

    controller.set_appliance_state(
        "living_light",
        False,
        source="voice",
        now=now + timedelta(seconds=5),
    )
    still_occupied = now + timedelta(seconds=10)
    send_telemetry(
        telemetry_store,
        now=still_occupied,
        detected=True,
        light_raw=3000,
        seq=2,
    )
    assert appliance_state(controller, "living_light", now=still_occupied) is False

    bright = now + timedelta(seconds=15)
    send_telemetry(
        telemetry_store,
        now=bright,
        detected=True,
        light_raw=500,
        seq=3,
    )
    assert appliance_state(controller, "living_light", now=bright) is False

    dark_again = now + timedelta(seconds=20)
    send_telemetry(
        telemetry_store,
        now=dark_again,
        detected=True,
        light_raw=3000,
        seq=4,
    )
    assert appliance_state(controller, "living_light", now=dark_again) is True


def test_simulated_bedroom_changes_immediately_and_applies_auto_rules() -> None:
    controller = HomeController(layout=layout(), telemetry=store())
    now = fixed_now()
    controller.set_simulation(
        "master_bedroom",
        occupied=True,
        dark=True,
        now=now,
    )
    assert controller.snapshot(now=now)["rooms"][1]["occupancy"]["present"] is True
    assert appliance_state(controller, "master_light", now=now) is True

    controller.set_simulation(
        "master_bedroom",
        occupied=False,
        dark=True,
        now=now + timedelta(seconds=10),
    )
    snapshot = controller.snapshot(now=now + timedelta(seconds=10))
    assert snapshot["rooms"][1]["occupancy"]["present"] is False
    assert appliance_state(controller, "master_light", now=now + timedelta(seconds=10)) is False


def test_stale_sensor_data_is_marked_unavailable_without_reversing_state() -> None:
    telemetry_store = store()
    controller = HomeController(layout=layout(), telemetry=telemetry_store)
    now = fixed_now()
    send_telemetry(telemetry_store, now=now, detected=True, light_raw=3000)
    assert appliance_state(controller, "living_light", now=now) is True

    stale = controller.snapshot(now=now + timedelta(seconds=30))
    living = next(room for room in stale["rooms"] if room["room_id"] == "living_room")
    assert living["stale"] is True
    assert living["occupancy"]["available"] is False
    assert appliance_state(controller, "living_light", now=now + timedelta(seconds=30)) is True


def test_offline_device_does_not_expose_stale_sensor_readings() -> None:
    telemetry_store = store()
    controller = HomeController(layout=layout(), telemetry=telemetry_store)
    now = fixed_now()
    send_telemetry(telemetry_store, now=now, detected=True, light_raw=1081, aqi=13)
    telemetry_store.handle_message(
        "xiaobei/v1/homes/home-01/devices/living-room-01/availability",
        b"offline",
        now=now + timedelta(seconds=1),
    )

    snapshot = controller.snapshot(now=now + timedelta(seconds=2))
    living = next(room for room in snapshot["rooms"] if room["room_id"] == "living_room")

    assert living["online"] is False
    assert living["stale"] is True
    assert living["temperature_c"] is None
    assert living["humidity_pct"] is None
    assert living["aqi"] is None
    assert living["eco2_ppm"] is None
    assert living["tvoc_mg_m3"] is None
    assert living["hcho_mg_m3"] is None
    assert living["light"] == {"valid": False, "raw": None, "millivolts": None}


def test_vacuum_starts_when_home_empty_and_stops_when_someone_arrives() -> None:
    telemetry_store = store()
    controller = HomeController(layout=layout(), telemetry=telemetry_store)
    now = fixed_now()
    send_telemetry(telemetry_store, now=now, detected=False, light_raw=900, seq=1)

    assert appliance_state(controller, "robot_vacuum", now=now) is True

    later = now + timedelta(seconds=5)
    send_telemetry(telemetry_store, now=later, detected=True, light_raw=900, seq=2)
    assert appliance_state(controller, "robot_vacuum", now=later) is False


def test_vacuum_does_not_start_when_any_room_occupancy_is_unavailable() -> None:
    controller = HomeController(layout=layout(), telemetry=store())
    now = fixed_now()

    snapshot = controller.snapshot(now=now)
    states = {item["appliance_id"]: item["on"] for item in snapshot["appliances"]}

    assert states["robot_vacuum"] is False


def test_manual_vacuum_control_overrides_until_presence_state_changes() -> None:
    telemetry_store = store()
    controller = HomeController(layout=layout(), telemetry=telemetry_store)
    now = fixed_now()
    send_telemetry(telemetry_store, now=now, detected=False, light_raw=900, seq=1)
    assert appliance_state(controller, "robot_vacuum", now=now) is True

    controller.set_appliance_state(
        "robot_vacuum",
        False,
        source="voice",
        now=now + timedelta(seconds=5),
    )
    assert appliance_state(controller, "robot_vacuum", now=now + timedelta(seconds=6)) is False

    controller.set_simulation(
        "master_bedroom",
        occupied=True,
        dark=True,
        now=now + timedelta(seconds=10),
    )
    assert appliance_state(controller, "robot_vacuum", now=now + timedelta(seconds=10)) is False

    controller.set_simulation(
        "master_bedroom",
        occupied=False,
        dark=True,
        now=now + timedelta(seconds=20),
    )
    final_time = now + timedelta(seconds=150)
    send_telemetry(telemetry_store, now=final_time, detected=False, light_raw=900, seq=2)
    assert appliance_state(controller, "robot_vacuum", now=final_time) is True


def test_purifier_turns_on_for_bad_air_and_off_when_aqi_recovers() -> None:
    telemetry_store = store()
    controller = HomeController(layout=layout(), telemetry=telemetry_store)
    now = fixed_now()
    send_telemetry(telemetry_store, now=now, detected=False, aqi=150, seq=1)

    assert appliance_state(controller, "air_purifier", now=now) is True

    recovered = now + timedelta(seconds=5)
    send_telemetry(telemetry_store, now=recovered, detected=False, aqi=40, seq=2)
    assert appliance_state(controller, "air_purifier", now=recovered) is False


def test_purifier_does_not_start_when_air_quality_is_unavailable() -> None:
    controller = HomeController(layout=layout(), telemetry=store())
    now = fixed_now()

    snapshot = controller.snapshot(now=now)
    states = {item["appliance_id"]: item["on"] for item in snapshot["appliances"]}

    assert states["air_purifier"] is False


def test_living_room_uses_cjs701_temperature_and_bedrooms_use_simulation() -> None:
    telemetry_store = store()
    controller = HomeController(layout=layout(), telemetry=telemetry_store)
    now = fixed_now()
    send_telemetry(telemetry_store, now=now, detected=False, light_raw=900)

    snapshot = controller.snapshot(now=now)
    rooms = {room["room_id"]: room for room in snapshot["rooms"]}

    assert rooms["living_room"]["temperature_c"] == 23.8
    assert rooms["living_room"]["humidity_pct"] == 50.0
    assert rooms["master_bedroom"]["temperature_c"] == 24.0
    assert rooms["master_bedroom"]["humidity_pct"] == 52.0
    assert rooms["second_bedroom"]["temperature_c"] == 23.5
    assert rooms["second_bedroom"]["humidity_pct"] == 50.0


def test_simulated_rooms_expose_readings_instead_of_missing_values() -> None:
    controller = HomeController(layout=layout(), telemetry=store())
    now = fixed_now()

    snapshot = controller.snapshot(now=now)
    rooms = {room["room_id"]: room for room in snapshot["rooms"]}
    master = rooms["master_bedroom"]
    second = rooms["second_bedroom"]

    assert master["light"] == {"valid": True, "raw": 2800, "millivolts": 2256}
    assert master["aqi"] == 32
    assert master["eco2_ppm"] == 620
    assert master["tvoc_mg_m3"] == 0.08
    assert master["hcho_mg_m3"] == 0.008
    assert second["light"] == {"valid": True, "raw": 2800, "millivolts": 2256}
    assert second["aqi"] == 28
    assert second["eco2_ppm"] == 560
    assert second["tvoc_mg_m3"] == 0.06
    assert second["hcho_mg_m3"] == 0.006

    controller.set_simulation(
        "master_bedroom",
        occupied=False,
        dark=False,
        now=now + timedelta(seconds=1),
    )
    bright = controller.snapshot(now=now + timedelta(seconds=1))
    bright_master = next(
        room for room in bright["rooms"] if room["room_id"] == "master_bedroom"
    )
    assert bright_master["light"] == {
        "valid": True,
        "raw": 700,
        "millivolts": 564,
    }


def test_state_and_automation_survive_controller_restart(tmp_path) -> None:
    state_path = tmp_path / "home-state.json"
    telemetry_store = store()
    controller = HomeController(
        layout=layout(),
        telemetry=telemetry_store,
        state_path=state_path,
    )
    now = fixed_now()
    controller.set_appliance_state("living_light", True, source="dashboard", now=now)
    controller.set_appliance_state("living_ac", True, source="voice", now=now)
    controller.update_automation(
        auto_light_enabled=False,
        dark_threshold_raw=1800,
        dark_when="above",
        occupancy_off_delay_seconds=180,
        now=now,
    )

    reloaded = HomeController(
        layout=layout(),
        telemetry=telemetry_store,
        state_path=state_path,
    )
    snapshot = reloaded.snapshot(now=now)
    assert snapshot["automation"] == AutomationSettings(
        auto_light_enabled=False,
        dark_threshold_raw=1800,
        dark_when="above",
        occupancy_off_delay_seconds=180,
    ).to_dict()
    states = {item["appliance_id"]: item["on"] for item in snapshot["appliances"]}
    assert states["living_light"] is True
    assert states["living_ac"] is True
