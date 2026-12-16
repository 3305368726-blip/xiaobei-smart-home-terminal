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


def test_display_driver_uses_st7735_spi() -> None:
    display_c = (MAIN / "display.c").read_text(encoding="utf-8")
    cmake = (MAIN / "CMakeLists.txt").read_text(encoding="utf-8")

    assert "driver/spi_master.h" in display_c
    assert "SPI2_HOST" in display_c
    assert "ST7735S" in display_c
    assert "TFT_WIDTH 128" in display_c
    assert "TFT_HEIGHT 160" in display_c
    for pin in (
        "PIN_TFT_SCLK",
        "PIN_TFT_MOSI",
        "PIN_TFT_RST",
        "PIN_TFT_DC",
        "PIN_TFT_CS",
    ):
        assert pin in display_c
    assert "i2c_master" not in display_c
    assert "i2c_new_master_bus" not in display_c
    assert "OLED_PRIMARY_ADDRESS" not in display_c
    assert "OLED_SECONDARY_ADDRESS" not in display_c
    assert "esp_driver_spi" in cmake
    assert "esp_driver_i2c" not in cmake
