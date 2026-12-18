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
