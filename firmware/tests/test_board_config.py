import re
from pathlib import Path


HEADER = Path(__file__).parents[1] / "main" / "board_config.h"
BOARD_SOURCE = Path(__file__).parents[1] / "main" / "board.c"


def defines() -> dict[str, int]:
    text = HEADER.read_text(encoding="utf-8")
    return {
        name: int(value)
        for name, value in re.findall(r"#define\s+(PIN_[A-Z0-9_]+)\s+(\d+)", text)
    }


def test_board_pin_map_is_explicit() -> None:
    assert defines() == {
        "PIN_MIC_BCLK": 4,
        "PIN_MIC_WS": 5,
        "PIN_MIC_DATA": 6,
        "PIN_AMP_BCLK": 16,
        "PIN_AMP_LRC": 15,
        "PIN_AMP_DATA": 17,
        "PIN_BUTTON": 7,
        "PIN_TFT_SCLK": 12,
        "PIN_TFT_MOSI": 11,
        "PIN_TFT_RST": 13,
        "PIN_TFT_DC": 14,
        "PIN_TFT_CS": 18,
        "PIN_PIR": 21,
        "PIN_LIGHT_AO": 1,
        "PIN_CJS_RX": 40,
        "PIN_CJS_TX": 41,
        "PIN_DHT_DATA": 2,
        "PIN_LIVING_LIGHT": 42,
        "PIN_VACUUM_SERVO": 47,
    }


def test_board_pin_map_avoids_unsafe_pins() -> None:
    used = set(defines().values())
    forbidden = {
        0,
        3,
        19,
        20,
        43,
        44,
        45,
        46,
        *range(26, 38),
    }
    assert used.isdisjoint(forbidden)


def test_board_pin_map_has_no_duplicate_functions() -> None:
    pins = list(defines().values())
    assert len(pins) == len(set(pins))


def test_button_is_active_high_with_pull_down() -> None:
    source = BOARD_SOURCE.read_text(encoding="utf-8")
    assert "gpio_get_level(PIN_BUTTON) == 1" in source
    assert ".pull_up_en = GPIO_PULLUP_DISABLE" in source
    assert ".pull_down_en = GPIO_PULLDOWN_ENABLE" in source


def test_living_light_is_an_active_high_gpio_output() -> None:
    source = (Path(__file__).parents[1] / "main" / "living_light.c").read_text(
        encoding="utf-8"
    )
    app_main = (Path(__file__).parents[1] / "main" / "app_main.c").read_text(
        encoding="utf-8"
    )

    assert ".mode = GPIO_MODE_OUTPUT" in source
    assert "gpio_set_level(PIN_LIVING_LIGHT, on ? 1 : 0)" in source
    assert "living_light_init()" in app_main


def test_vacuum_servo_uses_50hz_ledc_pwm() -> None:
    source = (Path(__file__).parents[1] / "main" / "vacuum_servo.c").read_text(
        encoding="utf-8"
    )
    app_main = (Path(__file__).parents[1] / "main" / "app_main.c").read_text(
        encoding="utf-8"
    )

    assert ".freq_hz = SERVO_FREQUENCY_HZ" in source
    assert "#define SERVO_FREQUENCY_HZ 50" in source
    assert "#define SERVO_CENTER_US 1500" in source
    assert "#define SERVO_SWEEP_MIN_US 800" in source
    assert "#define SERVO_SWEEP_MAX_US 2200" in source
    assert "LEDC_TIMER_14_BIT" in source
    assert ".gpio_num = PIN_VACUUM_SERVO" in source
    assert "vacuum_servo_init()" in app_main

