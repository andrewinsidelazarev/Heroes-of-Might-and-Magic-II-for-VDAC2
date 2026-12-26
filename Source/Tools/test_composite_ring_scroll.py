#!/usr/bin/env python3
"""Регресс кольцевого кэша фона adventure-карты (COMPOSITE_RING).

Прогоняет реальный Z80-код (Render_Frame) по последовательности origin:
±X, ±Y, диагонали, прыжки и края карты. На каждом шаге проверяет:

1. каждый тайл окна 15x15 лежит в своём слоте (x mod RING_W, y mod RING_H)
   и совпадает байт-в-байт с атласом-источником;
2. таблица MAP_TERRAIN_CELLS (handle/cell, из которых строится DL) указывает
   на тот же слот;
3. при сдвиге на 1 тайл заливка НЕ пишет в слоты, которые читает показанный
   (предыдущий) кадр, — иначе на экране был бы разрыв;
4. объём заливки: полоса 15 тайлов (диагональ — 30), а не всё окно.

Это проверка логики в эмуляторе. Тайминг и отсутствие разрывов на реальном
FT812 этим тестом не доказываются — требуется проверка на железе.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from hmm2_ft812_snapshot import HMM2FullZ80Emulator, ROOT, attach_hmm2_shadow

ASM = ROOT / "Source" / "ASM"
PAGE = 0x4000


def equ(path: Path, name: str) -> int:
    rx = re.compile(rf"^\s*{re.escape(name)}\s+EQU\s+(.+?)\s*$", re.I)
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = rx.match(line)
        if m:
            v = m.group(1).split(";")[0].strip()
            return int(v[1:], 16) if v.startswith("#") else int(v, 0)
    raise SystemExit(f"ОШИБКА: нет EQU {name} в {path.name}")


def read_chunks(folder: Path, pattern: str, size: int) -> bytes:
    def idx(p: Path) -> int:
        return int(re.search(r"_p(\d+)\.bin$", p.name, re.I).group(1))
    out = bytearray()
    for p in sorted(folder.glob(pattern), key=idx):
        out.extend(p.read_bytes())
    return bytes(out[:size])


def main() -> int:
    terrain_inc = ASM / "generated_terrain.inc"
    runtime_inc = ASM / "generated_runtime_map.inc"
    if not equ(terrain_inc, "COMPOSITE_RING"):
        print("SKIP: COMPOSITE_RING=0 (двухбанковый режим)")
        return 0
    ring_w = equ(runtime_inc, "COMPOSITE_RING_W")
    ring_h = equ(runtime_inc, "COMPOSITE_RING_H")
    view_w = equ(runtime_inc, "RUNTIME_VIEW_W")
    view_h = equ(runtime_inc, "RUNTIME_VIEW_H")
    tile_bytes = equ(runtime_inc, "COMPOSITE_TILE_BYTES")
    tile_base = equ(runtime_inc, "COMPOSITE_BG_TILE_BASE")
    cells_page = equ(runtime_inc, "MAP_TERRAIN_CELLS_PAGE")
    map_w = equ(ASM / "generated_map.inc", "MAP0_W")
    map_h = equ(ASM / "generated_map.inc", "MAP0_H")
    max_ox = equ(terrain_inc, "VIEWPORT_ORIGIN_MAX_X")
    max_oy = equ(terrain_inc, "VIEWPORT_ORIGIN_MAX_Y")
    atlas = read_chunks(ROOT / "Assets" / "Converted" / "Terrain", "SKIRMISH_GROUND32_p*.bin",
                        equ(terrain_inc, "TERRAIN_ATLAS_PAGE_COUNT") * PAGE)
    slots_end = tile_base + ring_w * ring_h * tile_bytes

    emu = HMM2FullZ80Emulator(ROOT)
    regs = attach_hmm2_shadow(emu)
    emu.call(emu.sym["Platform_Init"], max_steps=4_000_000)
    emu.call(emu.sym["Game_Init"], max_steps=250_000_000)
    emu.ft.ram_g[:] = b"\x00" * len(emu.ft.ram_g)
    emu.call(emu.sym["Adventure_Enter"], max_steps=12_000_000)

    written: set[int] = set()
    orig_write = emu._write_ft_addr

    def spy(addr: int, value: int) -> None:
        a = addr & 0x3FFFFF
        if tile_base <= a < slots_end:
            written.add((a - tile_base) // tile_bytes)
        orig_write(addr, value)

    emu._write_ft_addr = spy

    def window(ox: int, oy: int):
        return [(x, y) for y in range(oy, oy + view_h) for x in range(ox, ox + view_w)]

    def slot_of(x: int, y: int) -> int:
        return (y % ring_h) * ring_w + (x % ring_w)

    def render(ox: int, oy: int) -> None:
        emu.set_byte(emu.sym["ViewportOriginX"], ox)
        emu.set_byte(emu.sym["ViewportOriginY"], oy)
        emu.set_word(emu.sym["ViewportPixelX"], ox * 32 + (0 if ox >= max_ox else 7))
        emu.set_word(emu.sym["ViewportPixelY"], oy * 32 + (0 if oy >= max_oy else 5))
        regs.tick_frame(emu.ft.ram_dl)
        emu.call(emu.sym["Render_Frame"], max_steps=40_000_000)

    errors: list[str] = []

    def check_window(tag: str, ox: int, oy: int) -> None:
        for x, y in window(ox, oy):
            sx, sy = min(x, map_w - 1), min(y, map_h - 1)
            src = tile_base + (sy * map_w + sx) * tile_bytes
            dst = tile_base + slot_of(x, y) * tile_bytes
            if bytes(emu.ft.ram_g[dst:dst + tile_bytes]) != atlas[src:src + tile_bytes]:
                errors.append(f"{tag}: тайл ({x},{y}) в слоте {slot_of(x, y)} не совпадает с атласом")
                return
            off = cells_page * PAGE + (y * (map_w + 1) + x) * 6
            low, high = emu.mem.physical[off], emu.mem.physical[off + 1]
            cell_slot = ((high << 1) | (low >> 7)) * 128 + (low & 0x7F)
            if cell_slot != slot_of(x, y):
                errors.append(f"{tag}: MAP_TERRAIN_CELLS ({x},{y}) -> слот {cell_slot}, ожидался {slot_of(x, y)}")
                return

    # (origin, ожидаемый вид шага)
    steps = [
        ((5, 5), "full"),
        ((6, 5), "strip"), ((7, 5), "strip"), ((6, 5), "strip"),
        ((6, 6), "strip"), ((6, 5), "strip"),
        ((7, 6), "diag"), ((6, 5), "diag"), ((7, 4), "diag"), ((6, 5), "diag"),
        ((11, 5), "jump"), ((max_ox - 1, max_oy - 1), "jump"),
        ((max_ox, max_oy - 1), "strip"), ((max_ox, max_oy), "strip"),
        ((max_ox - 1, max_oy), "strip"), ((max_ox - 1, max_oy - 1), "strip"),
        ((0, 0), "jump"), ((1, 0), "strip"), ((1, 1), "strip"), ((0, 0), "diag"),
    ]
    emu.set_byte(emu.sym["RuntimeLastOriginX"], 0xFF)
    emu.set_byte(emu.sym["RuntimeLastOriginY"], 0xFF)
    prev = None
    for (ox, oy), kind in steps:
        written.clear()
        render(ox, oy)
        tag = f"origin {prev}->{(ox, oy)} [{kind}]"
        check_window(tag, ox, oy)
        n = len(written)
        if kind in ("strip", "diag"):
            shown = {slot_of(x, y) for x, y in window(*prev)}
            clash = written & shown
            if clash:
                errors.append(f"{tag}: запись в {len(clash)} слот(ов), которые читает показанный кадр")
            limit = view_h if kind == "strip" else view_w + view_h
            if n > limit:
                errors.append(f"{tag}: залито {n} тайлов, ожидалось <= {limit}")
        print(f"{tag}: залито тайлов {n} ({n * tile_bytes // 1024} КБ)")
        prev = (ox, oy)
        if errors:
            break

    if emu.errors:
        errors.extend(f"эмулятор: {e}" for e in emu.errors[:5])
    if errors:
        for e in errors:
            print("ОШИБКА:", e)
        return 1
    print(f"OK: кольцевой кэш {ring_w}x{ring_h}, {len(steps)} шагов скролла без записи в показанные слоты")
    return 0


if __name__ == "__main__":
    sys.exit(main())
