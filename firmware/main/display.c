#include "display.h"

#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "answer_screen.h"
#include "board_config.h"
#include "cjs701.h"
#include "dht22.h"
#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "esp_attr.h"
#include "esp_check.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "font5x7.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "light_sensor.h"
#include "mqtt_telemetry.h"
#include "pir_sensor.h"
#include "wifi_manager.h"

#define TFT_WIDTH 128
#define TFT_HEIGHT 160
#define TFT_PIXEL_BYTES 2
#define TFT_FRAME_BYTES (TFT_WIDTH * TFT_HEIGHT * TFT_PIXEL_BYTES)
#define TFT_CENTER_Y (TFT_HEIGHT / 2)

#define TFT_SPI_HOST SPI2_HOST
#define TFT_SPI_CLOCK_HZ (20 * 1000 * 1000)
#define TFT_SPI_MAX_TRANSFER_BYTES 4096
#define PI_F 3.14159265f
#define SENSOR_STALE_MS 15000ULL

#define COLOR_WHITE 0xFFFF
#define COLOR_GRAY 0x8410
#define COLOR_MUTED 0x52AA
#define COLOR_CYAN 0x07FF
#define COLOR_GREEN 0x07E0
#define COLOR_YELLOW 0xFFE0
#define COLOR_RED 0xF800

typedef struct {
    uint8_t command;
    uint8_t data_length;
    uint8_t data[16];
} tft_init_command_t;

static const char *TAG = "display";
static spi_device_handle_t s_device;
static volatile board_state_t s_state = BOARD_STATE_IDLE;
static volatile display_page_t s_page = DISPLAY_PAGE_DATA;
static uint32_t s_answer_generation;
static uint8_t s_answer_page;
static int64_t s_answer_page_since_ms;
DMA_ATTR static uint8_t s_framebuffer[TFT_FRAME_BYTES];

static esp_err_t transmit_raw(const uint8_t *data, size_t length, bool is_data)
{
    if (s_device == NULL || data == NULL || length == 0 ||
        length > TFT_SPI_MAX_TRANSFER_BYTES) {
        return ESP_ERR_INVALID_ARG;
    }

    gpio_set_level(PIN_TFT_DC, is_data ? 1 : 0);
    spi_transaction_t transaction = {
        .length = length * 8U,
        .tx_buffer = data,
    };
    return spi_device_transmit(s_device, &transaction);
}

static esp_err_t send_command_data(uint8_t command, const uint8_t *data, size_t data_length)
{
    gpio_set_level(PIN_TFT_CS, 0);
    esp_err_t result = transmit_raw(&command, 1, false);
    if (result == ESP_OK && data_length > 0) {
        result = transmit_raw(data, data_length, true);
    }
    gpio_set_level(PIN_TFT_CS, 1);
    return result;
}

static esp_err_t send_command(uint8_t command)
{
    return send_command_data(command, NULL, 0);
}

static esp_err_t set_address_window(uint16_t x0, uint16_t y0, uint16_t x1, uint16_t y1)
{
    const uint8_t x_range[] = {
        (uint8_t)(x0 >> 8),
        (uint8_t)(x0 & 0xFFU),
        (uint8_t)(x1 >> 8),
        (uint8_t)(x1 & 0xFFU),
    };
    const uint8_t y_range[] = {
        (uint8_t)(y0 >> 8),
        (uint8_t)(y0 & 0xFFU),
        (uint8_t)(y1 >> 8),
        (uint8_t)(y1 & 0xFFU),
    };

    ESP_RETURN_ON_ERROR(
        send_command_data(0x2A, x_range, sizeof(x_range)),
        TAG,
        "column range"
    );
    return send_command_data(0x2B, y_range, sizeof(y_range));
}

static esp_err_t flush_frame(void)
{
    ESP_RETURN_ON_ERROR(
        set_address_window(0, 0, TFT_WIDTH - 1, TFT_HEIGHT - 1),
        TAG,
        "address window"
    );

    static const uint8_t ram_write = 0x2C;
    gpio_set_level(PIN_TFT_CS, 0);
    esp_err_t result = transmit_raw(&ram_write, 1, false);

    size_t offset = 0;
    while (result == ESP_OK && offset < sizeof(s_framebuffer)) {
        size_t chunk_length = sizeof(s_framebuffer) - offset;
        if (chunk_length > TFT_SPI_MAX_TRANSFER_BYTES) {
            chunk_length = TFT_SPI_MAX_TRANSFER_BYTES;
        }
        result = transmit_raw(s_framebuffer + offset, chunk_length, true);
        offset += chunk_length;
    }

    gpio_set_level(PIN_TFT_CS, 1);
    return result;
}

static void set_pixel(int x, int y, bool enabled)
{
    if (x < 0 || x >= TFT_WIDTH || y < 0 || y >= TFT_HEIGHT) {
        return;
    }

    size_t index = ((size_t)y * TFT_WIDTH + (size_t)x) * TFT_PIXEL_BYTES;
    uint8_t value = enabled ? 0xFFU : 0x00U;
    s_framebuffer[index] = value;
    s_framebuffer[index + 1] = value;
}

static void set_pixel_color(int x, int y, uint16_t color)
{
    if (x < 0 || x >= TFT_WIDTH || y < 0 || y >= TFT_HEIGHT) {
        return;
    }
    size_t index = ((size_t)y * TFT_WIDTH + (size_t)x) * TFT_PIXEL_BYTES;
    s_framebuffer[index] = (uint8_t)(color >> 8);
    s_framebuffer[index + 1] = (uint8_t)(color & 0xFFU);
}

static void draw_hline(int y, uint16_t color)
{
    if (y < 0 || y >= TFT_HEIGHT) {
        return;
    }
    for (int x = 0; x < TFT_WIDTH; ++x) {
        set_pixel_color(x, y, color);
    }
}

static void draw_char(int x, int y, char value, uint16_t color)
{
    const uint8_t *glyph = font5x7_glyph(value);
    for (int column = 0; column < 5; ++column) {
        uint8_t bits = glyph[column];
        for (int row = 0; row < 7; ++row) {
            if ((bits & (1U << row)) != 0) {
                set_pixel_color(x + column, y + row, color);
            }
        }
    }
}

static int draw_text(int x, int y, const char *text, uint16_t color)
{
    if (text == NULL) {
        return x;
    }
    while (*text != '\0') {
        draw_char(x, y, *text, color);
        x += 6;
        ++text;
    }
    return x;
}

static int text_width(const char *text)
{
    return text == NULL ? 0 : (int)strlen(text) * 6;
}

static int draw_appliance_value(
    int x,
    int y,
    const char *label,
    bool ready,
    bool on
)
{
    x = draw_text(x, y, label, COLOR_GRAY);
    x += 2;
    const char *value = ready ? (on ? "ON" : "OFF") : "--";
    uint16_t color = !ready
        ? COLOR_MUTED
        : (on ? COLOR_GREEN : COLOR_RED);
    return draw_text(x, y, value, color);
}

static void fill_ellipse(int cx, int cy, int rx, int ry, bool enabled)
{
    int rx2 = rx * rx;
    int ry2 = ry * ry;
    int limit = rx2 * ry2;
    for (int dy = -ry; dy <= ry; ++dy) {
        for (int dx = -rx; dx <= rx; ++dx) {
            if (dx * dx * ry2 + dy * dy * rx2 <= limit) {
                set_pixel(cx + dx, cy + dy, enabled);
            }
        }
    }
}

static void fill_circle(int cx, int cy, int radius, bool enabled)
{
    fill_ellipse(cx, cy, radius, radius, enabled);
}

static void thick_line(int x0, int y0, int x1, int y1, int radius)
{
    int dx = abs(x1 - x0);
    int sx = x0 < x1 ? 1 : -1;
    int dy = -abs(y1 - y0);
    int sy = y0 < y1 ? 1 : -1;
    int error = dx + dy;
    for (;;) {
        fill_circle(x0, y0, radius, true);
        if (x0 == x1 && y0 == y1) {
            break;
        }
        int twice_error = 2 * error;
        if (twice_error >= dy) {
            error += dy;
            x0 += sx;
        }
        if (twice_error <= dx) {
            error += dx;
            y0 += sy;
        }
    }
}

static void draw_arc(
    int cx,
    int cy,
    int rx,
    int ry,
    float start_degrees,
    float end_degrees,
    int thickness
)
{
    float start = start_degrees * PI_F / 180.0f;
    float end = end_degrees * PI_F / 180.0f;
    int steps = 48;
    for (int step = 0; step <= steps; ++step) {
        float angle = start + (end - start) * ((float)step / (float)steps);
        int x = cx + (int)lroundf((float)rx * cosf(angle));
        int y = cy + (int)lroundf((float)ry * sinf(angle));
        fill_circle(x, y, thickness, true);
    }
}

static void draw_open_eye(int cx, int cy, int rx, int ry, int pupil_dx, int pupil_dy)
{
    fill_ellipse(cx, cy, rx, ry, true);
    fill_ellipse(cx + pupil_dx, cy + pupil_dy, 6, 7, false);
}

static void render_frame(board_state_t state, int64_t now_ms)
{
    memset(s_framebuffer, 0, sizeof(s_framebuffer));

    switch (state) {
    case BOARD_STATE_IDLE: {
        bool blinking = (now_ms % 5000) >= 4750;
        if (blinking) {
            thick_line(23, TFT_CENTER_Y + 1, 53, TFT_CENTER_Y + 1, 2);
            thick_line(75, TFT_CENTER_Y + 1, 105, TFT_CENTER_Y + 1, 2);
        } else {
            int look = (int)((now_ms / 2200) % 3) - 1;
            draw_open_eye(38, TFT_CENTER_Y, 17, 22, look * 2, 0);
            draw_open_eye(90, TFT_CENTER_Y, 17, 22, look * 2, 0);
        }
        break;
    }
    case BOARD_STATE_RECORDING:
        draw_open_eye(38, TFT_CENTER_Y, 20, 25, 0, -1);
        draw_open_eye(90, TFT_CENTER_Y, 20, 25, 0, -1);
        break;
    case BOARD_STATE_THINKING:
        draw_open_eye(38, TFT_CENTER_Y, 17, 22, -3, -7);
        draw_open_eye(90, TFT_CENTER_Y, 17, 22, 3, -7);
        break;
    case BOARD_STATE_SPEAKING:
        draw_arc(38, TFT_CENTER_Y + 3, 20, 15, 200, 340, 3);
        draw_arc(90, TFT_CENTER_Y + 3, 20, 15, 200, 340, 3);
        break;
    case BOARD_STATE_MUSIC:
        draw_open_eye(38, TFT_CENTER_Y, 20, 25, 0, 0);
        draw_open_eye(90, TFT_CENTER_Y, 20, 25, 0, 0);
        break;
    case BOARD_STATE_OFFLINE:
        draw_arc(38, TFT_CENTER_Y, 19, 9, 20, 160, 2);
        draw_arc(90, TFT_CENTER_Y, 19, 9, 20, 160, 2);
        break;
    case BOARD_STATE_ERROR:
        thick_line(25, TFT_CENTER_Y - 11, 51, TFT_CENTER_Y + 13, 3);
        thick_line(51, TFT_CENTER_Y - 11, 25, TFT_CENTER_Y + 13, 3);
        thick_line(77, TFT_CENTER_Y - 11, 103, TFT_CENTER_Y + 13, 3);
        thick_line(103, TFT_CENTER_Y - 11, 77, TFT_CENTER_Y + 13, 3);
        break;
    }
}

static const char *board_state_text(board_state_t state)
{
    switch (state) {
    case BOARD_STATE_IDLE:
        return "READY";
    case BOARD_STATE_RECORDING:
        return "REC";
    case BOARD_STATE_THINKING:
        return "THINK";
    case BOARD_STATE_SPEAKING:
        return "TALK";
    case BOARD_STATE_MUSIC:
        return "MUSIC";
    case BOARD_STATE_ERROR:
        return "ERROR";
    case BOARD_STATE_OFFLINE:
        return "OFF";
    }
    return "READY";
}

static uint16_t board_state_color(board_state_t state)
{
    switch (state) {
    case BOARD_STATE_IDLE:
    case BOARD_STATE_SPEAKING:
        return COLOR_GREEN;
    case BOARD_STATE_MUSIC:
        return COLOR_CYAN;
    case BOARD_STATE_RECORDING:
    case BOARD_STATE_ERROR:
        return COLOR_RED;
    case BOARD_STATE_THINKING:
        return COLOR_YELLOW;
    case BOARD_STATE_OFFLINE:
        return COLOR_GRAY;
    }
    return COLOR_WHITE;
}

static void render_data_frame(board_state_t state)
{
    memset(s_framebuffer, 0, sizeof(s_framebuffer));

    draw_text(2, 4, "XIAOYU", COLOR_CYAN);
    const char *state_text = board_state_text(state);
    draw_text(
        TFT_WIDTH - text_width(state_text) - 2,
        4,
        state_text,
        board_state_color(state)
    );
    draw_hline(12, COLOR_MUTED);

    cjs701_reading_t cjs = {0};
    bool cjs_ok =
        cjs701_get_latest(&cjs) == ESP_OK && cjs.age_ms <= SENSOR_STALE_MS;
    dht22_reading_t dht = {0};
    bool dht_ok =
        dht22_get_latest(&dht) == ESP_OK && dht.age_ms <= SENSOR_STALE_MS;
    light_sensor_reading_t light = {0};
    bool light_ok = light_sensor_read(&light) == ESP_OK;
    bool raw_detected = pir_sensor_raw_detected();

    char line[32];
    if (cjs_ok) {
        snprintf(
            line,
            sizeof(line),
            "T %.1fC  H %.1f%%",
            cjs.temp_c,
            cjs.humidity_pct
        );
        draw_text(0, 17, line, COLOR_WHITE);
    } else {
        draw_text(0, 17, "T --  H --", COLOR_MUTED);
    }

    if (dht_ok) {
        snprintf(
            line,
            sizeof(line),
            "DHT %.1fC  %.1f%%",
            dht.temperature_c,
            dht.humidity_pct
        );
        draw_text(0, 29, line, COLOR_WHITE);
    } else {
        draw_text(0, 29, "DHT NO DATA", COLOR_MUTED);
    }

    if (cjs_ok) {
        snprintf(line, sizeof(line), "AQI %u  ECO2 %u", cjs.aqi, cjs.eco2_ppm);
        draw_text(0, 41, line, COLOR_WHITE);
        snprintf(
            line,
            sizeof(line),
            "HCHO %.3f TVOC %.3f",
            cjs.hcho_mg_m3,
            cjs.tvoc_mg_m3
        );
        draw_text(0, 53, line, COLOR_WHITE);
    } else {
        draw_text(0, 41, "AQI --  ECO2 --", COLOR_MUTED);
        draw_text(0, 53, "HCHO -- TVOC --", COLOR_MUTED);
    }

    if (light_ok) {
        snprintf(line, sizeof(line), "LGT %dmV", light.millivolts);
        draw_text(0, 65, line, COLOR_WHITE);
    } else {
        draw_text(0, 65, "LGT --mV", COLOR_MUTED);
    }
    draw_text(84, 65, "PIR", COLOR_GRAY);
    draw_text(
        104,
        65,
        raw_detected ? "YES" : "NO",
        raw_detected ? COLOR_GREEN : COLOR_WHITE
    );
    draw_hline(76, COLOR_MUTED);

    bool mqtt_connected = mqtt_telemetry_is_connected();
    mqtt_appliance_states_t appliances = {0};
    bool snapshot_valid = mqtt_telemetry_get_appliance_states(&appliances);
    bool states_ready = mqtt_connected && snapshot_valid;

    draw_text(0, 81, "LIV", COLOR_CYAN);
    int x = draw_appliance_value(
        22,
        81,
        "L:",
        states_ready,
        appliances.living_light
    );
    draw_appliance_value(
        x + 4,
        81,
        "AC:",
        states_ready,
        appliances.living_ac
    );

    draw_text(0, 93, "MST", COLOR_CYAN);
    x = draw_appliance_value(
        22,
        93,
        "L:",
        states_ready,
        appliances.master_light
    );
    draw_appliance_value(
        x + 4,
        93,
        "AC:",
        states_ready,
        appliances.master_ac
    );

    draw_text(0, 105, "2ND", COLOR_CYAN);
    draw_appliance_value(
        22,
        105,
        "L:",
        states_ready,
        appliances.second_light
    );

    draw_text(0, 117, "AIR", COLOR_CYAN);
    x = draw_appliance_value(
        22,
        117,
        "PUR:",
        states_ready,
        appliances.air_purifier
    );
    draw_appliance_value(
        x + 4,
        117,
        "VAC:",
        states_ready,
        appliances.robot_vacuum
    );

    draw_hline(127, COLOR_MUTED);
    bool wifi_ok = wifi_manager_is_connected();
    draw_text(0, 133, "WIFI", COLOR_GRAY);
    draw_text(28, 133, wifi_ok ? "OK" : "DOWN", wifi_ok ? COLOR_GREEN : COLOR_RED);
    draw_text(64, 133, "MQTT", COLOR_GRAY);
    draw_text(
        92,
        133,
        mqtt_connected ? "OK" : "DOWN",
        mqtt_connected ? COLOR_GREEN : COLOR_RED
    );

    if (states_ready) {
        draw_text(0, 145, "CLOUD STATES SYNCED", COLOR_GREEN);
    } else if (!mqtt_connected) {
        draw_text(0, 145, "WAIT CLOUD MQTT:8883", COLOR_YELLOW);
    } else {
        draw_text(0, 145, "WAIT CLOUD SNAPSHOT", COLOR_YELLOW);
    }
}

static void render_answer_frame(
    board_state_t state,
    uint8_t page_index,
    uint8_t page_count,
    const uint8_t *bitmap
)
{
    memset(s_framebuffer, 0, sizeof(s_framebuffer));

    draw_text(2, 2, "XIAOYU ANSWER", COLOR_CYAN);
    const char *state_text = board_state_text(state);
    draw_text(
        TFT_WIDTH - text_width(state_text) - 2,
        2,
        state_text,
        board_state_color(state)
    );
    draw_hline(12, COLOR_MUTED);

    if (bitmap != NULL) {
        for (int y = 0; y < ANSWER_SCREEN_HEIGHT; ++y) {
            size_t row_offset = (size_t)y * (ANSWER_SCREEN_WIDTH / 8);
            for (int x = 0; x < ANSWER_SCREEN_WIDTH; ++x) {
                uint8_t value = bitmap[row_offset + (size_t)(x / 8)];
                if ((value & (uint8_t)(0x80U >> (x % 8))) != 0) {
                    set_pixel_color(x, 15 + y, COLOR_WHITE);
                }
            }
        }
    } else {
        draw_text(
            (TFT_WIDTH - text_width("NO TEXT BITMAP")) / 2,
            76,
            "NO TEXT BITMAP",
            COLOR_MUTED
        );
    }

    draw_hline(151, COLOR_MUTED);
    char page_text[16];
    if (page_count > 0) {
        snprintf(
            page_text,
            sizeof(page_text),
            "%u/%u",
            (unsigned)(page_index + 1U),
            (unsigned)page_count
        );
    } else {
        snprintf(page_text, sizeof(page_text), "--/--");
    }
    draw_text(
        (TFT_WIDTH - text_width(page_text)) / 2,
        153,
        page_text,
        COLOR_GRAY
    );
}

static void display_task(void *argument)
{
    (void)argument;
    bool last_flush_ok = true;
    for (;;) {
        int64_t now_ms = esp_timer_get_time() / 1000;
        display_page_t page = s_page;
        if (page == DISPLAY_PAGE_FACE) {
            render_frame(s_state, now_ms);
        } else if (page == DISPLAY_PAGE_ANSWER) {
            uint32_t generation = answer_screen_generation();
            if (generation != s_answer_generation) {
                s_answer_generation = generation;
                s_answer_page = 0;
                s_answer_page_since_ms = now_ms;
            }
            uint8_t page_count = 0;
            const uint8_t *bitmap =
                answer_screen_get_page(s_answer_page, &page_count);
            if (page_count > 0 && s_answer_page >= page_count) {
                s_answer_page = 0;
                s_answer_page_since_ms = now_ms;
                bitmap = answer_screen_get_page(s_answer_page, &page_count);
            }
            if (page_count > 1 &&
                now_ms - s_answer_page_since_ms >= 4000 &&
                answer_screen_pages_ready(NULL)) {
                s_answer_page = (uint8_t)((s_answer_page + 1U) % page_count);
                s_answer_page_since_ms = now_ms;
                bitmap = answer_screen_get_page(s_answer_page, &page_count);
            }
            render_answer_frame(
                s_state,
                s_answer_page,
                page_count,
                bitmap
            );
        } else {
            render_data_frame(s_state);
        }
        esp_err_t result = flush_frame();
        if (result != ESP_OK && last_flush_ok) {
            ESP_LOGW(TAG, "ST7735S refresh failed: %s", esp_err_to_name(result));
        } else if (result == ESP_OK && !last_flush_ok) {
            ESP_LOGI(TAG, "ST7735S refresh recovered");
        }
        last_flush_ok = result == ESP_OK;
        vTaskDelay(pdMS_TO_TICKS(
            page == DISPLAY_PAGE_FACE
                ? 80
                : (page == DISPLAY_PAGE_ANSWER ? 150 : 200)
        ));
    }
}

static esp_err_t initialize_panel(void)
{
    static const tft_init_command_t init_commands[] = {
        {0xB1, 3, {0x05, 0x3C, 0x3C}},
        {0xB2, 3, {0x05, 0x3C, 0x3C}},
        {0xB3, 6, {0x05, 0x3C, 0x3C, 0x05, 0x3C, 0x3C}},
        {0xB4, 1, {0x03}},
        {0xC0, 3, {0x28, 0x08, 0x04}},
        {0xC1, 1, {0xC0}},
        {0xC2, 2, {0x0D, 0x00}},
        {0xC3, 2, {0x8D, 0x2A}},
        {0xC4, 2, {0x8D, 0xEE}},
        {0xC5, 1, {0x1A}},
        {0x36, 1, {0xC0}},
        {
            0xE0,
            16,
            {
                0x04, 0x22, 0x07, 0x0A, 0x2E, 0x30, 0x25, 0x2A,
                0x28, 0x26, 0x2E, 0x3A, 0x00, 0x01, 0x03, 0x13,
            },
        },
        {
            0xE1,
            16,
            {
                0x04, 0x16, 0x06, 0x0D, 0x2D, 0x26, 0x23, 0x27,
                0x27, 0x25, 0x2D, 0x3B, 0x00, 0x01, 0x04, 0x13,
            },
        },
        {0x3A, 1, {0x05}},
    };

    gpio_set_level(PIN_TFT_RST, 0);
    vTaskDelay(pdMS_TO_TICKS(20));
    gpio_set_level(PIN_TFT_RST, 1);
    vTaskDelay(pdMS_TO_TICKS(120));

    ESP_RETURN_ON_ERROR(send_command(0x11), TAG, "sleep out");
    vTaskDelay(pdMS_TO_TICKS(120));

    for (size_t index = 0; index < sizeof(init_commands) / sizeof(init_commands[0]); ++index) {
        const tft_init_command_t *command = &init_commands[index];
        ESP_RETURN_ON_ERROR(
            send_command_data(command->command, command->data, command->data_length),
            TAG,
            "init command"
        );
    }

    ESP_RETURN_ON_ERROR(send_command(0x29), TAG, "display on");
    memset(s_framebuffer, 0, sizeof(s_framebuffer));
    return flush_frame();
}

static void release_spi_bus(void)
{
    if (s_device != NULL) {
        spi_bus_remove_device(s_device);
        s_device = NULL;
    }
    spi_bus_free(TFT_SPI_HOST);
}

esp_err_t display_init(void)
{
    if (s_device != NULL) {
        return ESP_OK;
    }

    gpio_config_t io_config = {
        .pin_bit_mask =
            (1ULL << PIN_TFT_RST) | (1ULL << PIN_TFT_DC) | (1ULL << PIN_TFT_CS),
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_RETURN_ON_ERROR(gpio_config(&io_config), TAG, "TFT GPIO");
    gpio_set_level(PIN_TFT_CS, 1);
    gpio_set_level(PIN_TFT_DC, 0);
    gpio_set_level(PIN_TFT_RST, 1);

    spi_bus_config_t bus_config = {
        .mosi_io_num = PIN_TFT_MOSI,
        .miso_io_num = -1,
        .sclk_io_num = PIN_TFT_SCLK,
        .quadwp_io_num = -1,
        .quadhd_io_num = -1,
        .max_transfer_sz = TFT_SPI_MAX_TRANSFER_BYTES,
    };
    ESP_RETURN_ON_ERROR(
        spi_bus_initialize(TFT_SPI_HOST, &bus_config, SPI_DMA_CH_AUTO),
        TAG,
        "SPI bus"
    );

    spi_device_interface_config_t device_config = {
        .clock_speed_hz = TFT_SPI_CLOCK_HZ,
        .mode = 0,
        .spics_io_num = -1,
        .queue_size = 1,
    };
    esp_err_t result = spi_bus_add_device(TFT_SPI_HOST, &device_config, &s_device);
    if (result != ESP_OK) {
        spi_bus_free(TFT_SPI_HOST);
        return result;
    }

    result = initialize_panel();
    if (result != ESP_OK) {
        release_spi_bus();
        return result;
    }
    esp_err_t answer_result = answer_screen_init();
    if (answer_result != ESP_OK) {
        ESP_LOGW(
            TAG,
            "answer display unavailable: %s",
            esp_err_to_name(answer_result)
        );
    }

    BaseType_t created = xTaskCreate(display_task, "tft", 4096, NULL, 4, NULL);
    if (created != pdPASS) {
        release_spi_bus();
        return ESP_ERR_NO_MEM;
    }

    ESP_LOGI(TAG, "ST7735S TFT ready (128x160, 20 MHz SPI)");
    return ESP_OK;
}

void display_set_state(board_state_t state)
{
    s_state = state;
}

void display_set_page(display_page_t page)
{
    s_page = page;
}

display_page_t display_get_page(void)
{
    return s_page;
}
