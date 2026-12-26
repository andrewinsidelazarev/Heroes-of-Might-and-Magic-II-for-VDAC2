#!/usr/bin/env python3
"""Регресс затемнений экрана по OpenHMM2 (ui_tool.cpp fadeDisplay).

fadeOutDisplay: 5 кадров сцены с яркостью 213,170,128,85,43 и чёрный кадр;
fadeInDisplay: 5 кадров с яркостью 42,85,127,170,212 и обычный кадр.
Оверлей — чёрный RECTS c COLOR_A = 255 - яркость и LINE_WIDTH 16 между сценой
и курсором, обёрнутый SAVE/RESTORE_CONTEXT. Переходы: появление карты (New Game), вход и
выход города, вход и выход боя.

Проверяется поток кадров (RAM_DL на каждом DLSWAP). Нагрузка на строку в
кадрах затемнения и отсутствие разрывов — только на железе.
"""
from __future__ import annotations

import struct
import sys

from hmm2_ft812_snapshot import HMM2FullZ80Emulator, ROOT, attach_hmm2_shadow

REG_DLSWAP = 0x302054
FADE_OUT = [255 - a for a in (213, 170, 128, 85, 43)]   # COLOR_A оверлея
FADE_IN = [255 - a for a in (42, 85, 127, 170, 212)]
BATTLE_PAGE = 0xA8


def fail(msg: str) -> None:
    raise SystemExit(f"ОШИБКА: {msg}")


def dl_words(dl: bytes) -> list[int]:
    out = []
    for off in range(0, len(dl) - 3, 4):
        (w,) = struct.unpack_from("<I", dl, off)
        out.append(w)
        if w == 0:
            break
    return out


def overlay_alpha(words: list[int]) -> int | None:
    """COLOR_A оверлея, если кадр содержит блок затемнения; иначе None."""
    for i, w in enumerate(words):
        if w == 0x22000000 and i + 13 < len(words) and words[i + 13] == 0x23000000:
            block = words[i:i + 14]
            if block[8] != 0x0E000010:
                fail("в блоке затемнения нет LINE_WIDTH 16 (иначе покрытие RECTS 13/16)")
            if block[9] != 0x1F000009 or block[12] != 0x21000000:
                fail(f"блок затемнения искажён: {[hex(x) for x in block]}")
            if block[6] >> 24 != 0x10:
                fail("в блоке затемнения нет COLOR_A на месте")
            tail = words[i + 14:]
            if not tail or tail[-1] != 0 or 0x1F000001 not in tail:
                fail("после затемнения должен идти курсор (BEGIN BITMAPS ... DISPLAY)")
            return block[6] & 0xFF
    return None


def main() -> int:
    emu = HMM2FullZ80Emulator(ROOT)
    regs = attach_hmm2_shadow(emu)
    frames: list[int | None] = []
    orig = emu._write_ft_addr

    def spy(addr: int, value: int) -> None:
        orig(addr, value)
        if (addr & 0x3FFFFF) == REG_DLSWAP and value:
            frames.append(overlay_alpha(dl_words(bytes(emu.ft.ram_dl[:0x2000]))))

    emu._write_ft_addr = spy
    emu.input.mouse_x = 0
    emu.input.mouse_y = 0
    emu.input.mouse_buttons = 0xFF
    emu.call(emu.sym["Platform_Init"], max_steps=12_000_000)
    emu.call(emu.sym["Input.Mouse.Initialize"], max_steps=300_000)
    emu.call(emu.sym["Input_Init"], max_steps=300_000)
    emu.call(emu.sym["Game_Init"], max_steps=250_000_000)

    def run(tag: str, name: str, expect: list[list[int]], **regs_in) -> None:
        frames.clear()
        emu.call(emu.sym[name], max_steps=900_000_000, **regs_in)
        seq = [f for f in frames if f is not None]
        want = [a for part in expect for a in part]
        if seq != want:
            fail(f"{tag}: альфы затемнения {seq}, ожидались {want} (все кадры: {frames})")
        print(f"OK: {tag}: {len(frames)} кадров, затемнение {seq}")

    def normal_frame(tag: str) -> None:
        frames.clear()
        regs.tick_frame(emu.ft.ram_dl)
        emu.call(emu.sym["Render_Frame"], max_steps=60_000_000)
        if frames and frames[-1] is not None:
            fail(f"{tag}: обычный кадр после затемнения всё ещё затемнён")

    run("New Game: появление карты", "Adventure_Enter", [FADE_IN])
    normal_frame("карта")
    run("вход в город", "Town_Enter_Tramp", [FADE_OUT, FADE_IN])
    normal_frame("город")
    # выход из города: Town_Update_Tramp с запросом выхода = затемнение города + появление карты
    emu.set_byte(emu.sym["AdvReenter"], 1)
    emu.set_word(emu.sym["RuntimeLastOriginX"], 0xFFFF)
    frames.clear()
    emu.call(emu.sym["Fade_OutScene"], max_steps=200_000_000)
    emu.call(emu.sym["Adventure_Enter"], max_steps=900_000_000)
    seq = [f for f in frames if f is not None]
    if seq != FADE_OUT + FADE_IN:
        fail(f"выход из города: {seq}")
    print(f"OK: выход из города: затемнение {seq}")
    normal_frame("карта после города")
    emu.set_byte(emu.sym["EngagedMonIdx"], 2)
    run("вход в бой", "Battle_Enter_Tramp", [FADE_OUT, FADE_IN])
    normal_frame("бой")
    if emu.errors:
        fail(f"эмулятор: {emu.errors[:3]}")
    print("OK: затемнения переходов по OpenHMM2 (fadeOutDisplay/fadeInDisplay)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
