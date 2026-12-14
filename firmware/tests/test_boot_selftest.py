from pathlib import Path


MAIN = Path(__file__).parents[1] / "main"


def test_boot_selftest_runs_before_network_startup() -> None:
    app_main = (MAIN / "app_main.c").read_text(encoding="utf-8")
    selftest_c = (MAIN / "boot_selftest.c").read_text(encoding="utf-8")

    assert "boot_selftest_run(" in app_main
    assert app_main.index("boot_selftest_run(") < app_main.index("wifi_manager_start()")
    assert "audio_microphone_test(" in selftest_c
    assert "selftest" in selftest_c


def test_device_requests_boot_greeting_once_after_server_ready() -> None:
    voice_c = (MAIN / "voice_session.c").read_text(encoding="utf-8")

    assert "s_greeting_requested" in voice_c
    assert "greeting_request" in voice_c
    ready_block = voice_c[voice_c.index('strcmp(type->valuestring, "ready")') :]
    assert "request_boot_greeting()" in ready_block


def test_mqtt_telemetry_starts_after_wifi() -> None:
    app_main = (MAIN / "app_main.c").read_text(encoding="utf-8")

    assert app_main.index("wifi_manager_start()") < app_main.index(
        "mqtt_telemetry_start()"
    )


def test_finish_turn_blocks_trailing_microphone_packets_before_stopping_audio() -> None:
    voice_c = (MAIN / "voice_session.c").read_text(encoding="utf-8")
    finish_turn = voice_c[
        voice_c.index("static void finish_turn(void)") : voice_c.index(
            "static void cancel_turn(void)"
        )
    ]

    assert finish_turn.index("set_state(VOICE_THINKING);") < finish_turn.index(
        "audio_mic_stop();"
    )
