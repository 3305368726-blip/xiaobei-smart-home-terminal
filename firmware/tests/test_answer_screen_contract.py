from pathlib import Path


MAIN = Path(__file__).parents[1] / "main"


def read(name: str) -> str:
    return (MAIN / name).read_text(encoding="utf-8")


def test_answer_screen_storage_is_psram_backed_and_bounded() -> None:
    header = read("answer_screen.h")
    source = read("answer_screen.c")

    assert "#define ANSWER_SCREEN_WIDTH 128" in header
    assert "#define ANSWER_SCREEN_HEIGHT 136" in header
    assert "ANSWER_SCREEN_MAX_PAGES 4" in header
    assert "answer_screen_init" in header
    assert "answer_screen_begin" in header
    assert "answer_screen_store_page" in header
    assert "answer_screen_get_page" in header
    assert "const char *turn_id" in header
    assert "MALLOC_CAP_SPIRAM" in source
    assert "ANSWER_SCREEN_BYTES" in source
    assert "page_count" in source
    assert "page_index" in source
    assert "turn_id" in source


def test_display_contract_keeps_legacy_face_and_adds_answer_page() -> None:
    display_h = read("display.h")
    display_c = read("display.c")
    cmake = read("CMakeLists.txt")

    assert "DISPLAY_PAGE_DATA" in display_h
    assert "DISPLAY_PAGE_FACE" in display_h
    assert "DISPLAY_PAGE_ANSWER" in display_h
    assert "render_answer_frame" in display_c
    assert "answer_screen_get_page" in display_c
    assert "NO TEXT BITMAP" in display_c
    assert "TFT_WIDTH" in display_c
    assert "TFT_HEIGHT" in display_c
    assert "static void render_frame(board_state_t state, int64_t now_ms)" in display_c
    assert "static void draw_open_eye" in display_c
    assert "static void draw_arc" in display_c
    assert '"answer_screen.c"' in cmake
