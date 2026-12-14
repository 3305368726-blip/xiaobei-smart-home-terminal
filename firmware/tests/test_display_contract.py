from pathlib import Path


FIRMWARE = Path(__file__).parents[1]
MAIN = FIRMWARE / "main"


def test_display_api_and_state_mapping_are_wired() -> None:
    display_h = (MAIN / "display.h").read_text(encoding="utf-8")
    display_c = (MAIN / "display.c").read_text(encoding="utf-8")
    board_c = (MAIN / "board.c").read_text(encoding="utf-8")
    app_main = (MAIN / "app_main.c").read_text(encoding="utf-8")

    assert "esp_err_t display_init(void);" in display_h
    assert "void display_set_state(board_state_t state);" in display_h
    for state in (
        "BOARD_STATE_IDLE",
        "BOARD_STATE_RECORDING",
        "BOARD_STATE_THINKING",
        "BOARD_STATE_SPEAKING",
        "BOARD_STATE_ERROR",
        "BOARD_STATE_OFFLINE",
    ):
        assert state in display_c
    assert "display_set_state(state);" in board_c
    assert "display_init()" in app_main


def test_display_driver_uses_ssd1315_i2c_addresses() -> None:
    display_c = (MAIN / "display.c").read_text(encoding="utf-8")

    assert "0x3C" in display_c
    assert "0x3D" in display_c
    assert "PIN_OLED_SDA" in display_c
    assert "PIN_OLED_SCL" in display_c
