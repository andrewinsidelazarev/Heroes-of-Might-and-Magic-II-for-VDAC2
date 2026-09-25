#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path

from agg_tools import read_agg_index
from object_atlas import agg_entry, read_icn
from viewport_pack import compose_icons_column, decode_icn_indices, generate_vertical_scrollbar_slider


ROOT = Path(__file__).resolve().parents[2]


def fail(message: str) -> None:
    raise SystemExit(f"ОШИБКА: {message}")


def image_rows(image: bytes, width: int, first: int, count: int) -> bytes:
    return image[first * width:(first + count) * width]


def assert_blit(column: bytes, x: int, y: int, sprite: bytes, width: int, height: int) -> None:
    for row in range(height):
        actual = column[(y + row) * 72 + x:(y + row) * 72 + x + width]
        expected = sprite[row * width:(row + 1) * width]
        if actual != expected:
            fail(f"скроллбар не совпал в строке {row}")


def main() -> None:
    agg_data, entries = read_agg_index(ROOT / "Assets" / "Original" / "DATA" / "HEROES2.AGG")
    scroll = read_icn(agg_entry(agg_data, entries, "SCROLL.ICN"))
    thumb_header, thumb_encoded = scroll[4]
    source = decode_icn_indices(thumb_header, thumb_encoded)
    width = thumb_header["w"]

    thumb, height = generate_vertical_scrollbar_slider(source, width, thumb_header["h"], 90, 4, 1)
    if (width, height) != (8, 90):
        fail(f"ползунок {width}×{height}, ожидался 8×90")
    if image_rows(thumb, width, 0, 8) != image_rows(source, width, 0, 8):
        fail("верхняя 8px-кромка ползунка изменена")
    for row in range(8, 81):
        expected_source_row = 7 + (row - 8) % 8
        if image_rows(thumb, width, row, 1) != image_rows(source, width, expected_source_row, 1):
            fail(f"средняя 9-slice часть не совпала в строке {row}")
    if image_rows(thumb, width, 81, 9) != image_rows(source, width, 8, 9):
        fail("нижняя 9px-кромка ползунка изменена")

    border_header, border_encoded = read_icn(agg_entry(agg_data, entries, "ADVBORD.ICN"))[0]
    column = compose_icons_column(decode_icn_indices(border_header, border_encoded), border_header["w"], agg_data, entries)
    assert_blit(column, 60, 19, thumb, width, height)

    print("OK: Adventure hero/castle scrollbar is one faithful OpenHMM2 8x90 9-slice thumb")


if __name__ == "__main__":
    main()
