from pathlib import Path


SOURCE = Path(__file__).parents[1] / "main" / "wifi_manager.c"


def test_wifi_reconnect_consumes_disconnect_event_and_checks_connection() -> None:
    source = SOURCE.read_text(encoding="utf-8")
    reconnect_block = source.split("static void reconnect_task", maxsplit=1)[1].split(
        "esp_err_t wifi_manager_init",
        maxsplit=1,
    )[0]

    assert "pdTRUE" in reconnect_block
    assert "if (!wifi_manager_is_connected())" in reconnect_block
    assert "esp_wifi_connect();" in reconnect_block
    assert "pdFALSE" not in reconnect_block


def test_wifi_disables_power_save_for_low_latency_tls_streams() -> None:
    source = SOURCE.read_text(encoding="utf-8")
    start_block = source.split("esp_err_t wifi_manager_start", maxsplit=1)[1]

    assert start_block.index("esp_wifi_start()") < start_block.index(
        "esp_wifi_set_ps(WIFI_PS_NONE)"
    )
    assert start_block.index("esp_wifi_set_ps(WIFI_PS_NONE)") < start_block.index(
        "esp_wifi_connect()"
    )
