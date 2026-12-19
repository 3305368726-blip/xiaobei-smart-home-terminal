from __future__ import annotations

import base64
import json
import os
from pathlib import Path

import pytest

from app.display_render import (
    DISPLAY_HEIGHT,
    DISPLAY_WIDTH,
    DisplayPage,
    render_answer_pages,
)


def _font_path() -> Path:
    configured = os.environ.get("XIAOBEI_DISPLAY_FONT_PATH", "").strip()
    candidates = [
        Path(configured) if configured else None,
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        Path(r"C:\Windows\Fonts\msyh.ttc"),
        Path(r"C:\Windows\Fonts\simhei.ttf"),
    ]
    for candidate in candidates:
        if candidate is not None and candidate.is_file():
            return candidate
    pytest.fail("no Chinese font found for display renderer tests")


def test_render_answer_pages_uses_fixed_bitmap_size() -> None:
    pages = render_answer_pages("无锡今天多云。", font_path=_font_path())

    assert pages
    assert pages[0].width == DISPLAY_WIDTH
    assert pages[0].height == DISPLAY_HEIGHT
    assert len(pages[0].pixels) == DISPLAY_WIDTH * DISPLAY_HEIGHT // 8
    assert pages[0].count == len(pages)
    assert [page.index for page in pages] == list(range(len(pages)))


def test_render_answer_pages_paginates_long_chinese() -> None:
    pages = render_answer_pages(
        "这是用于验证自动分页的长回答。" * 12,
        font_path=_font_path(),
    )

    assert 1 < len(pages) <= 4
    assert all(isinstance(page, DisplayPage) for page in pages)
    assert all(len(page.pixels) == 2176 for page in pages)
    assert all(page.count == len(pages) for page in pages)


def test_render_answer_pages_packs_rows_msb_first() -> None:
    pages = render_answer_pages("一", font_path=_font_path())

    assert pages
    assert any(pages[0].pixels)
    assert any(byte & 0x80 for byte in pages[0].pixels)


def test_encoded_page_fits_websocket_text_buffer() -> None:
    page = render_answer_pages("图书馆周末开放到晚上十点。", font_path=_font_path())[0]
    event = {
        "type": "display_page",
        "turn_id": "00000000-0000-0000-0000-000000000001",
        "page_index": page.index,
        "page_count": page.count,
        "width": page.width,
        "height": page.height,
        "format": "mono1",
        "data": base64.b64encode(page.pixels).decode("ascii"),
    }

    assert len(json.dumps(event, ensure_ascii=False, separators=(",", ":"))) < 3900


def test_render_answer_pages_rejects_missing_font() -> None:
    with pytest.raises(OSError):
        render_answer_pages(
            "你好",
            font_path=Path(__file__).with_name("missing-display-font.ttc"),
        )
