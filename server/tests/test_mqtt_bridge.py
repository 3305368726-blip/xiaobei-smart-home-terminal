from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from app.devices import DeviceRegistry
from app.home import HomeController, HomeLayout
from app.mqtt_bridge import device_command
from app.security import hash_token
from app.telemetry import TelemetryStore

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)


def make_home() -> HomeController:
    registry = DeviceRegistry.from_records(
        home_id="home-01",
        records=[
            {
                "device_id": "living-room-01",
                "room": "客厅",
                "voice_token_hash": hash_token("living-token"),
            }
        ],
    )
    telemetry = TelemetryStore(registry=registry)
    layout = HomeLayout.default(home_id="home-01", registry=registry)
    return HomeController(layout=layout, telemetry=telemetry)


def test_device_command_targets_the_living_room_device() -> None:
    home = make_home()

    command = device_command(home)

    assert command is not None
    topic, payload = command
    assert topic == (
        "xiaobei/v1/homes/home-01/devices/living-room-01/commands"
    )
    assert json.loads(payload) == {
        "schema": 2,
        "outputs": {
            "living_light": False,
            "vacuum_servo": False,
        },
        "appliances": {
            "living_light": False,
            "living_ac": False,
            "master_light": False,
            "master_ac": False,
            "second_light": False,
            "robot_vacuum": False,
            "air_purifier": False,
        },
        "presence": {
            "off_delay_seconds": 120,
        },
    }


def test_device_command_tracks_living_light_state_immediately() -> None:
    home = make_home()
    home.set_appliance_state("living_light", True, source="dashboard", now=NOW)

    command = device_command(home)

    assert command is not None
    _, payload = command
    assert json.loads(payload)["outputs"]["living_light"] is True


def test_device_command_tracks_vacuum_servo_state_immediately() -> None:
    home = make_home()
    home.set_appliance_state("robot_vacuum", True, source="voice", now=NOW)

    command = device_command(home)

    assert command is not None
    _, payload = command
    outputs = json.loads(payload)["outputs"]
    assert outputs["vacuum_servo"] is True
    assert outputs["living_light"] is False


def test_device_command_includes_all_room_appliance_states() -> None:
    home = make_home()
    home.set_appliance_state("master_light", True, source="dashboard", now=NOW)
    home.set_appliance_state("second_light", True, source="voice", now=NOW)
    home.set_appliance_state("air_purifier", True, source="automation", now=NOW)

    command = device_command(home)

    assert command is not None
    _, payload = command
    appliances = json.loads(payload)["appliances"]
    assert appliances["master_light"] is True
    assert appliances["second_light"] is True
    assert appliances["air_purifier"] is True
    assert appliances["master_ac"] is False
    assert appliances["living_ac"] is False


def test_device_command_publishes_updated_presence_delay() -> None:
    home = make_home()
    home.update_automation(
        occupancy_off_delay_seconds=180,
        now=NOW,
    )

    command = device_command(home)

    assert command is not None
    _, payload = command
    assert json.loads(payload)["presence"] == {"off_delay_seconds": 180}


def test_mqtt_acl_allows_only_gateway_command_publish_and_device_subscribe() -> None:
    for script in ("install-mqtt.sh", "add-device.sh"):
        source = (ROOT / "deploy" / script).read_text(encoding="utf-8")
        assert "topic read xiaobei/v1/homes/{home_id}/devices/{device_id}/commands" in source
        assert "topic write xiaobei/v1/homes/{home_id}/devices/+/commands" in source
