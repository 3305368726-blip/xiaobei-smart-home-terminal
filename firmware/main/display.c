#include "display.h"

#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "board_config.h"
#include "driver/i2c_master.h"
#include "esp_check.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define OLED_WIDTH 128
#define OLED_HEIGHT 64
#define OLED_PAGES (OLED_HEIGHT / 8)
#define OLED_PRIMARY_ADDRESS 0x3C
#define OLED_SECONDARY_ADDRESS 0x3D
#define PI_F 3.14159265f

static const char *TAG = "display";
static i2c_master_bus_handle_t s_bus;
static i2c_master_dev_handle_t s_device;
static volatile board_state_t s_state = BOARD_STATE_IDLE;
static uint8_t s_framebuffer[OLED_PAGES][OLED_WIDTH];

static esp_err_t write_control(uint8_t control, const uint8_t *data, size_t len)
{
    if (s_device == NULL || data == NULL || len > OLED_WIDTH) {
        return ESP_ERR_INVALID_STATE;
    }
    uint8_t buffer[OLED_WIDTH + 1];
    buffer[0] = control;
    memcpy(buffer + 1, data, len);
    return i2c_master_transmit(s_device, buffer, len + 1, 100);
}

static esp_err_t write_commands(const uint8_t *commands, size_t len)
{
    if (s_device == NULL || commands == NULL || len > OLED_WIDTH) {
        return ESP_ERR_INVALID_STATE;
    }
    uint8_t buffer[OLED_WIDTH + 1];
    buffer[0] = 0x00;
    memcpy(buffer + 1, commands, len);
    return i2c_master_transmit(s_device, buffer, len + 1, 100);
}

static esp_err_t flush_frame(void)
{
    for (uint8_t page = 0; page < OLED_PAGES; ++page) {
        const uint8_t commands[] = {0xB0U + page, 0x00, 0x10};
        ESP_RETURN_ON_ERROR(write_commands(commands, sizeof(commands)), TAG, "page command");
        ESP_RETURN_ON_ERROR(
            write_control(0x40, s_framebuffer[page], OLED_WIDTH),
            TAG,
            "page data"
        );
    }
    return ESP_OK;
}

static void set_pixel(int x, int y, bool enabled)
{
    if (x < 0 || x >= OLED_WIDTH || y < 0 || y >= OLED_HEIGHT) {
        return;
    }
    uint8_t mask = (uint8_t)(1U << (y & 7));
    if (enabled) {
        s_framebuffer[y >> 3][x] |= mask;
    } else {
        s_framebuffer[y >> 3][x] &= (uint8_t)~mask;
    }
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
            thick_line(23, 32, 53, 32, 2);
            thick_line(75, 32, 105, 32, 2);
        } else {
            int look = (int)((now_ms / 2200) % 3) - 1;
            draw_open_eye(38, 31, 17, 22, look * 2, 0);
            draw_open_eye(90, 31, 17, 22, look * 2, 0);
        }
        break;
    }
    case BOARD_STATE_RECORDING:
        draw_open_eye(38, 31, 20, 25, 0, -1);
        draw_open_eye(90, 31, 20, 25, 0, -1);
        break;
    case BOARD_STATE_THINKING:
        draw_open_eye(38, 31, 17, 22, -3, -7);
        draw_open_eye(90, 31, 17, 22, 3, -7);
        break;
    case BOARD_STATE_SPEAKING:
        draw_arc(38, 34, 20, 15, 200, 340, 3);
        draw_arc(90, 34, 20, 15, 200, 340, 3);
        break;
    case BOARD_STATE_OFFLINE:
        draw_arc(38, 31, 19, 9, 20, 160, 2);
        draw_arc(90, 31, 19, 9, 20, 160, 2);
        break;
    case BOARD_STATE_ERROR:
        thick_line(25, 20, 51, 44, 3);
        thick_line(51, 20, 25, 44, 3);
        thick_line(77, 20, 103, 44, 3);
        thick_line(103, 20, 77, 44, 3);
        break;
    }
}

static void display_task(void *argument)
{
    (void)argument;
    bool last_flush_ok = true;
    for (;;) {
        render_frame(s_state, esp_timer_get_time() / 1000);
        esp_err_t result = flush_frame();
        if (result != ESP_OK && last_flush_ok) {
            ESP_LOGW(TAG, "OLED refresh failed: %s", esp_err_to_name(result));
        } else if (result == ESP_OK && !last_flush_ok) {
            ESP_LOGI(TAG, "OLED refresh recovered");
        }
        last_flush_ok = result == ESP_OK;
        vTaskDelay(pdMS_TO_TICKS(80));
    }
}

static esp_err_t initialize_panel(void)
{
    static const uint8_t init_commands[] = {
        0xAE,
        0xD5, 0x80,
        0xA8, 0x3F,
        0xD3, 0x00,
        0x40,
        0x8D, 0x14,
        0x20, 0x00,
        0xA1,
        0xC8,
        0xDA, 0x12,
        0x81, 0xCF,
        0xD9, 0xF1,
        0xDB, 0x40,
        0xA4,
        0xA6,
        0x2E,
        0xAF,
    };
    ESP_RETURN_ON_ERROR(
        write_commands(init_commands, sizeof(init_commands)),
        TAG,
        "OLED init"
    );
    memset(s_framebuffer, 0, sizeof(s_framebuffer));
    ESP_RETURN_ON_ERROR(flush_frame(), TAG, "OLED clear");
    return ESP_OK;
}

esp_err_t display_init(void)
{
    if (s_device != NULL) {
        return ESP_OK;
    }

    i2c_master_bus_config_t bus_config = {
        .i2c_port = I2C_NUM_0,
        .sda_io_num = PIN_OLED_SDA,
        .scl_io_num = PIN_OLED_SCL,
        .clk_source = I2C_CLK_SRC_DEFAULT,
        .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = true,
    };
    ESP_RETURN_ON_ERROR(i2c_new_master_bus(&bus_config, &s_bus), TAG, "I2C bus");

    uint8_t address = 0;
    if (i2c_master_probe(s_bus, OLED_PRIMARY_ADDRESS, 50) == ESP_OK) {
        address = OLED_PRIMARY_ADDRESS;
    } else if (i2c_master_probe(s_bus, OLED_SECONDARY_ADDRESS, 50) == ESP_OK) {
        address = OLED_SECONDARY_ADDRESS;
    }
    if (address == 0) {
        ESP_LOGW(TAG, "OLED not found at 0x3C or 0x3D");
        i2c_del_master_bus(s_bus);
        s_bus = NULL;
        return ESP_ERR_NOT_FOUND;
    }

    i2c_device_config_t device_config = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = address,
        .scl_speed_hz = 400000,
    };
    esp_err_t result = i2c_master_bus_add_device(s_bus, &device_config, &s_device);
    if (result != ESP_OK) {
        i2c_del_master_bus(s_bus);
        s_bus = NULL;
        return result;
    }

    result = initialize_panel();
    if (result != ESP_OK) {
        i2c_master_bus_rm_device(s_device);
        s_device = NULL;
        i2c_del_master_bus(s_bus);
        s_bus = NULL;
        return result;
    }

    BaseType_t created = xTaskCreate(display_task, "oled", 4096, NULL, 4, NULL);
    if (created != pdPASS) {
        i2c_master_bus_rm_device(s_device);
        s_device = NULL;
        i2c_del_master_bus(s_bus);
        s_bus = NULL;
        return ESP_ERR_NO_MEM;
    }
    ESP_LOGI(TAG, "SSD1315 OLED ready at 0x%02X", address);
    return ESP_OK;
}

void display_set_state(board_state_t state)
{
    s_state = state;
}

