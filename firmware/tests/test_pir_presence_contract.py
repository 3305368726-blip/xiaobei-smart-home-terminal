from pathlib import Path


MAIN = Path(__file__).parents[1] / "main"


def test_pir_driver_exposes_debounced_stable_occupancy() -> None:
    header = (MAIN / "pir_sensor.h").read_text(encoding="utf-8")
    source = (MAIN / "pir_sensor.c").read_text(encoding="utf-8")

    assert "PIR_DEBOUNCE_MS 300" in header
    assert "PIR_DISPLAY_HOLD_MS 3000" in header
    assert "PIR_DEFAULT_OFF_DELAY_MS 120000" in header
    assert "void pir_sensor_update(void);" in header
    assert "bool pir_sensor_raw_detected(void);" in header
    assert "bool pir_sensor_display_occupied(void);" in header
    assert "bool pir_sensor_occupied(void);" in header
    assert "pir_sensor_last_motion_age_ms" in header
    assert "pir_sensor_set_off_delay_ms" in header
    assert "s_high_since_us" in source
    assert "s_last_raw_high_us" in source
    assert "s_last_motion_us" in source
    assert "s_off_delay_ms" in source


def test_telemetry_publishes_raw_trigger_and_stable_occupancy() -> None:
    telemetry = (MAIN / "mqtt_telemetry.c").read_text(encoding="utf-8")

    assert "pir_sensor_update();" in telemetry
    assert "pir_sensor_get_snapshot" in telemetry
    for field in (
        '"raw_detected"',
        '"detected"',
        '"occupied"',
        '"last_motion_age_ms"',
        '"off_delay_ms"',
    ):
        assert field in telemetry


def test_display_uses_raw_pir_while_cloud_keeps_stable_occupancy() -> None:
    display = (MAIN / "display.c").read_text(encoding="utf-8")
    telemetry = (MAIN / "mqtt_telemetry.c").read_text(encoding="utf-8")
    provisioning = (MAIN / "provisioning.c").read_text(encoding="utf-8")

    assert "bool occupied = pir_sensor_display_occupied();" in display
    assert 'occupied ? "YES" : "NO"' in display
    assert "pir_sensor_occupied" not in display
    assert 'cJSON_GetObjectItemCaseSensitive(root, "presence")' in telemetry
    assert 'cJSON_GetObjectItemCaseSensitive(presence, "off_delay_seconds")' in telemetry
    assert "pir_sensor_set_off_delay_ms" in telemetry
    assert "pir_sensor_get_snapshot" in provisioning
    assert "occupied=" in provisioning
    assert "display=" in provisioning
