from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

DISPLAY_WIDTH = 128
DISPLAY_HEIGHT = 136
DISPLAY_BITMAP_BYTES = DISPLAY_WIDTH * DISPLAY_HEIGHT // 8
DISPLAY_MAX_PAGES = 4

_FONT_SIZE = 12
_MARGIN_X = 4
_MARGIN_Y = 2
_LINE_GAP = 2


@dataclass(frozen=True, slots=True)
class DisplayPage:
    index: int
    count: int
    width: int
    height: int
    pixels: bytes


def render_answer_pages(
    text: str,
    *,
    font_path: Path,
    max_pages: int = DISPLAY_MAX_PAGES,
) -> list[DisplayPage]:
    if not 1 <= max_pages <= DISPLAY_MAX_PAGES:
        raise ValueError(f"max_pages must be between 1 and {DISPLAY_MAX_PAGES}")

    font = ImageFont.truetype(str(font_path), _FONT_SIZE)
    content_width = DISPLAY_WIDTH - 2 * _MARGIN_X
    ascent, descent = font.getmetrics()
    line_height = ascent + descent + _LINE_GAP
    lines_per_page = max(1, (DISPLAY_HEIGHT - _MARGIN_Y) // line_height)
    max_lines = lines_per_page * max_pages

    normalized = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        normalized = "暂无回答"

    lines = _wrap_lines(normalized, font=font, max_width=content_width)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = _fit_with_ellipsis(
            lines[-1],
            font=font,
            max_width=content_width,
        )

    chunks = [
        lines[start : start + lines_per_page]
        for start in range(0, len(lines), lines_per_page)
    ][:max_pages]
    page_count = len(chunks)
    pages: list[DisplayPage] = []
    for page_index, chunk in enumerate(chunks):
        image = Image.new("1", (DISPLAY_WIDTH, DISPLAY_HEIGHT), 0)
        draw = ImageDraw.Draw(image)
        for row, line in enumerate(chunk):
            draw.text(
                (_MARGIN_X, _MARGIN_Y + row * line_height),
                line,
                font=font,
                fill=1,
            )
        pixels = image.tobytes()
        if len(pixels) != DISPLAY_BITMAP_BYTES:
            raise RuntimeError(
                f"unexpected display bitmap length: {len(pixels)} != {DISPLAY_BITMAP_BYTES}"
            )
        pages.append(
            DisplayPage(
                index=page_index,
                count=page_count,
                width=DISPLAY_WIDTH,
                height=DISPLAY_HEIGHT,
                pixels=pixels,
            )
        )
    return pages


def _wrap_lines(text: str, *, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    lines: list[str] = []
    for paragraph in text.split("\n"):
        if not paragraph:
            lines.append("")
            continue
        current = ""
        current_width = 0.0
        for character in paragraph:
            character_width = font.getlength(character)
            if current and current_width + character_width > max_width:
                lines.append(current.rstrip())
                current = character
                current_width = character_width
            else:
                current += character
                current_width += character_width
        lines.append(current.rstrip())
    while len(lines) > 1 and not lines[-1]:
        lines.pop()
    return lines


def _fit_with_ellipsis(
    line: str,
    *,
    font: ImageFont.FreeTypeFont,
    max_width: int,
) -> str:
    candidate = line.rstrip()
    while candidate and font.getlength(candidate + "…") > max_width:
        candidate = candidate[:-1]
    return candidate + "…"
