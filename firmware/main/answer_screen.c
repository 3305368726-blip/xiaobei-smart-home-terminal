#include "answer_screen.h"

#include <string.h>

#include "esp_heap_caps.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

#define ANSWER_SCREEN_BANKS 2
#define ANSWER_SCREEN_BANK_BYTES (ANSWER_SCREEN_MAX_PAGES * ANSWER_SCREEN_BYTES)

static const char *TAG = "answer_screen";

static SemaphoreHandle_t s_lock;
static uint8_t *s_pages;
static uint8_t s_display_bank;
static uint8_t s_page_count;
static uint8_t s_visible_mask;
static char s_turn_id[ANSWER_SCREEN_TURN_ID_MAX];
static bool s_has_turn;
static uint32_t s_generation;

static uint8_t *page_pointer(uint8_t bank, uint8_t page_index)
{
    size_t offset =
        ((size_t)bank * ANSWER_SCREEN_MAX_PAGES + page_index) * ANSWER_SCREEN_BYTES;
    return s_pages + offset;
}

esp_err_t answer_screen_init(void)
{
    if (s_pages != NULL) {
        return ESP_OK;
    }

    s_lock = xSemaphoreCreateMutex();
    if (s_lock == NULL) {
        return ESP_ERR_NO_MEM;
    }
    s_pages = heap_caps_malloc(
        ANSWER_SCREEN_BANKS * ANSWER_SCREEN_BANK_BYTES,
        MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT
    );
    if (s_pages == NULL) {
        vSemaphoreDelete(s_lock);
        s_lock = NULL;
        ESP_LOGE(TAG, "unable to allocate answer bitmap buffers in PSRAM");
        return ESP_ERR_NO_MEM;
    }

    memset(s_pages, 0, ANSWER_SCREEN_BANKS * ANSWER_SCREEN_BANK_BYTES);
    s_turn_id[0] = '\0';
    s_display_bank = 0;
    s_page_count = 0;
    s_visible_mask = 0;
    s_has_turn = false;
    s_generation = 0;
    ESP_LOGI(TAG, "answer bitmap storage ready (%u bytes)", (unsigned)ANSWER_SCREEN_BANK_BYTES);
    return ESP_OK;
}

esp_err_t answer_screen_begin(const char *turn_id)
{
    if (s_pages == NULL || s_lock == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    if (turn_id == NULL || turn_id[0] == '\0') {
        return ESP_ERR_INVALID_ARG;
    }
    size_t turn_id_length = strlen(turn_id);
    if (turn_id_length >= sizeof(s_turn_id)) {
        return ESP_ERR_INVALID_SIZE;
    }

    if (xSemaphoreTake(s_lock, portMAX_DELAY) != pdTRUE) {
        return ESP_ERR_TIMEOUT;
    }
    s_display_bank ^= 1U;
    s_page_count = 0;
    s_visible_mask = 0;
    memcpy(s_turn_id, turn_id, turn_id_length + 1);
    s_has_turn = true;
    ++s_generation;
    xSemaphoreGive(s_lock);
    return ESP_OK;
}

esp_err_t answer_screen_store_page(
    const char *turn_id,
    uint8_t page_index,
    uint8_t page_count,
    const uint8_t *pixels,
    size_t length
)
{
    if (s_pages == NULL || s_lock == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    if (turn_id == NULL || pixels == NULL ||
        page_count == 0 || page_count > ANSWER_SCREEN_MAX_PAGES ||
        page_index >= page_count || length != ANSWER_SCREEN_BYTES) {
        return ESP_ERR_INVALID_ARG;
    }

    if (xSemaphoreTake(s_lock, portMAX_DELAY) != pdTRUE) {
        return ESP_ERR_TIMEOUT;
    }
    esp_err_t result = ESP_OK;
    if (!s_has_turn || strcmp(s_turn_id, turn_id) != 0) {
        result = ESP_ERR_INVALID_STATE;
    } else if (s_page_count == 0) {
        s_page_count = page_count;
    } else if (s_page_count != page_count) {
        result = ESP_ERR_INVALID_ARG;
    }
    if (result == ESP_OK) {
        memcpy(page_pointer(s_display_bank, page_index), pixels, length);
        s_visible_mask |= (uint8_t)(1U << page_index);
    }
    xSemaphoreGive(s_lock);
    return result;
}

const uint8_t *answer_screen_get_page(uint8_t index, uint8_t *page_count)
{
    if (s_pages == NULL || s_lock == NULL) {
        if (page_count != NULL) {
            *page_count = 0;
        }
        return NULL;
    }

    if (xSemaphoreTake(s_lock, portMAX_DELAY) != pdTRUE) {
        if (page_count != NULL) {
            *page_count = 0;
        }
        return NULL;
    }
    uint8_t count = s_page_count;
    const uint8_t *result = NULL;
    if (index < count && (s_visible_mask & (uint8_t)(1U << index)) != 0) {
        result = page_pointer(s_display_bank, index);
    }
    xSemaphoreGive(s_lock);

    if (page_count != NULL) {
        *page_count = count;
    }
    return result;
}

bool answer_screen_pages_ready(uint8_t *page_count)
{
    if (s_pages == NULL || s_lock == NULL) {
        if (page_count != NULL) {
            *page_count = 0;
        }
        return false;
    }

    if (xSemaphoreTake(s_lock, portMAX_DELAY) != pdTRUE) {
        if (page_count != NULL) {
            *page_count = 0;
        }
        return false;
    }
    uint8_t count = s_page_count;
    uint8_t expected_mask =
        count == 0 ? 0 : (uint8_t)((1U << count) - 1U);
    bool ready =
        s_has_turn && count > 0 && (s_visible_mask & expected_mask) == expected_mask;
    xSemaphoreGive(s_lock);

    if (page_count != NULL) {
        *page_count = count;
    }
    return ready;
}

uint32_t answer_screen_generation(void)
{
    if (s_pages == NULL || s_lock == NULL ||
        xSemaphoreTake(s_lock, portMAX_DELAY) != pdTRUE) {
        return 0;
    }
    uint32_t generation = s_generation;
    xSemaphoreGive(s_lock);
    return generation;
}

void answer_screen_clear(void)
{
    if (s_pages == NULL || s_lock == NULL ||
        xSemaphoreTake(s_lock, portMAX_DELAY) != pdTRUE) {
        return;
    }
    s_page_count = 0;
    s_visible_mask = 0;
    s_has_turn = false;
    s_turn_id[0] = '\0';
    ++s_generation;
    xSemaphoreGive(s_lock);
}
