from pathlib import Path


MAIN = Path(__file__).parents[1] / "main"


def read(name: str) -> str:
    return (MAIN / name).read_text(encoding="utf-8")


def test_auto_answer_return_timeout_and_manual_override() -> None:
    header = read("screen_mode.h")
    source = read("screen_mode.c")

    assert "SCREEN_MODE_DATA" in header
    assert "SCREEN_MODE_FACE" in header
    assert "SCREEN_MODE_ANSWER" in header
    assert "30000" in source
    assert "screen_mode_on_response" in header
    assert "screen_mode_on_activity_end" in header
    assert "screen_mode_set_manual" in header
    assert "screen_mode_on_error" in header
    assert "screen_mode_tick" in header
    assert "s_auto_answer" in source
    assert "s_return_at_ms" in source
    assert "DISPLAY_PAGE_ANSWER" in source
    assert "display_set_page" in source


def test_voice_session_parses_question_display_events() -> None:
    voice = read("voice_session.c")

    assert "answer_screen.h" in voice
    assert "mbedtls/base64.h" in voice
    assert "mbedtls_base64_decode" in voice
    assert "answer_screen_begin" in voice
    assert "answer_screen_store_page" in voice
    assert "show_as_answer" in voice
    assert 'strcmp(type->valuestring, "display_page")' in voice
    assert 'strcmp(type->valuestring, "display_action")' in voice
    assert "screen_mode_on_response" in voice
    assert "screen_mode_on_activity_end" in voice
    assert "screen_mode_set_manual" in voice
    assert "screen_mode_on_error" in voice
    assert "screen_mode_tick" in voice


def test_serial_screen_command_supports_three_modes() -> None:
    provisioning = read("provisioning.c")
    app_main = read("app_main.c")

    assert "screen_mode.h" in provisioning
    assert "screen_mode_set_manual(SCREEN_MODE_DATA)" in provisioning
    assert "screen_mode_set_manual(SCREEN_MODE_FACE)" in provisioning
    assert "screen_mode_set_manual(SCREEN_MODE_ANSWER)" in provisioning
    assert "usage: screen [data|face|answer]" in provisioning
    assert "screen_mode_init()" in app_main
