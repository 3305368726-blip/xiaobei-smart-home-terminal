from pathlib import Path


MAIN = Path(__file__).parents[1] / "main"


def test_mqtt_telemetry_component_is_in_build() -> None:
    cmake = (MAIN / "CMakeLists.txt").read_text(encoding="utf-8")
    app_main = (MAIN / "app_main.c").read_text(encoding="utf-8")

    assert '"mqtt_telemetry.c"' in cmake
    assert '"living_light.c"' in cmake
    assert '"vacuum_servo.c"' in cmake
    assert "mqtt" in cmake.split("REQUIRES", maxsplit=1)[1]
    assert '#include "mqtt_telemetry.h"' in app_main
    assert "mqtt_telemetry_start()" in app_main


def test_mqtt_topics_lwt_and_retain_contract() -> None:
    source = (MAIN / "mqtt_telemetry.c").read_text(encoding="utf-8")

    assert "xiaobei/v1/homes/%s/devices/%s/telemetry" in source
    assert "xiaobei/v1/homes/%s/devices/%s/availability" in source
    assert "set_retain" not in source or "lwt_retain = true" in source
    assert "last_will" in source
    assert '"offline"' in source
    assert "qos = 1" in source or ".qos = 1" in source
    assert "5000" in source


def test_mqtt_living_light_command_contract() -> None:
    source = (MAIN / "mqtt_telemetry.c").read_text(encoding="utf-8")
    provisioning = (MAIN / "provisioning.c").read_text(encoding="utf-8")

    assert "xiaobei/v1/homes/%s/devices/%s/commands" in source
    assert "esp_mqtt_client_subscribe(s_client, s_command_topic, 1)" in source
    assert "cJSON_ParseWithLength" in source
    assert 'strcmp(appliance->valuestring, "living_light") != 0' in source
    assert "living_light_set(enabled)" in source
    assert "schema->valueint != 2" in source
    assert 'cJSON_GetObjectItemCaseSensitive(outputs, "vacuum_servo")' in source
    assert 'cJSON_GetObjectItemCaseSensitive(outputs, "vacuum_motor")' in source
    assert "vacuum_servo_set(" in source
    assert 'cJSON_GetObjectItemCaseSensitive(root, "appliances")' in source
    assert "mqtt_telemetry_get_appliance_states" in source
    for appliance in (
        "living_light",
        "living_ac",
        "master_light",
        "master_ac",
        "second_light",
        "robot_vacuum",
        "air_purifier",
    ):
        assert f'"{appliance}"' in source
    assert 'strcmp(command, "bulb")' in provisioning
    assert 'strcmp(command, "servo")' in provisioning


def test_telemetry_payload_contains_all_required_sensors() -> None:
    source = (MAIN / "mqtt_telemetry.c").read_text(encoding="utf-8")

    for key in ("schema", "home_id", "device_id", "seq", "uptime_ms", "reason"):
        assert f'"{key}"' in source
    for sensor in ("dht22", "cjs701", "light", "motion"):
        assert f'"{sensor}"' in source


def test_serial_provisioning_supports_home_and_mqtt() -> None:
    provisioning = (MAIN / "provisioning.c").read_text(encoding="utf-8")

    assert 'strcmp(command, "home")' in provisioning
    assert 'strcmp(command, "mqtt")' in provisioning
    assert "home_id=" in provisioning
    assert "mqtt_password=(set)" in provisioning
    assert "valid_identifier(device_id)" in provisioning
    assert "valid_identifier(home_id)" in provisioning


def test_cjs701_provisioning_exposes_uart_diagnostics() -> None:
    provisioning = (MAIN / "provisioning.c").read_text(encoding="utf-8")
    driver = (MAIN / "cjs701.c").read_text(encoding="utf-8")

    assert 'strcmp(command, "airdiag")' in provisioning
    assert "cjs701_get_diagnostics" in provisioning
    assert "cjs701_parse_frame_preview" in provisioning
    assert "s_rx_bytes" in driver
    assert "s_checksum_errors" in driver


def test_mothership_is_not_part_of_active_firmware() -> None:
    cmake = (MAIN / "CMakeLists.txt").read_text(encoding="utf-8")
    app_main = (MAIN / "app_main.c").read_text(encoding="utf-8")
    provisioning = (MAIN / "provisioning.c").read_text(encoding="utf-8")

    for source in (cmake, app_main, provisioning):
        assert "mothership" not in source.lower()
        assert "door_control" not in source
        assert "espnow" not in source.lower()
        assert "door" not in source.lower()
