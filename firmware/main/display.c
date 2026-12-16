#include "display.h"

#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "board_config.h"
#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "esp_attr.h"
#include "esp_check.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define TFT_WIDTH 128
#define TFT_HEIGHT 160
#define TFT_PIXEL_BYTES 2
#define TFT_FRAME_BYTES (TFT_WIDTH * TFT_HEIGHT * TFT_PIXEL_BYTES)
#define TFT_CENTER_Y (TFT_HEIGHT / 2)

#define TFT_SPI_HOST SPI2_HOST
#define TFT_SPI_CLOCK_HZ (20 * 1000 * 1000)
#define TFT_SPI_MAX_TRANSFER_BYTES 4096
#define PI_F 3.14159265f

typedef struct {
    uint8_t command;
    uint8_t data_length;
    uint8_t data[16];
} tft_init_command_t;

static const char *TAG = "display";
static spi_device_handle_t s_device;
static volatile board_state_t s_state = BOARD_STATE_IDLE;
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

static void display_task(void *argument)
{
    (void)argument;
    bool last_flush_ok = true;
    for (;;) {
        render_frame(s_state, esp_timer_get_time() / 1000);
        esp_err_t result = flush_frame();
        if (result != ESP_OK && last_flush_ok) {
            ESP_LOGW(TAG, "ST7735S refresh failed: %s", esp_err_to_name(result));
        } else if (result == ESP_OK && !last_flush_ok) {
            ESP_LOGI(TAG, "ST7735S refresh recovered");
        }
        last_flush_ok = result == ESP_OK;
        vTaskDelay(pdMS_TO_TICKS(80));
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
