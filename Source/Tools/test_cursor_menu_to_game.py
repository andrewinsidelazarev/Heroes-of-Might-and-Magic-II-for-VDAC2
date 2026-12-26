#!/usr/bin/env python3
"""Регресс: курсор сохраняет позицию на пути «главное меню → New Game → Standard →
Okay (экран сценария) → карта». Весь путь идёт через главный цикл (Input_Poll,
Game_Update, Render_Frame) с нажатиями мыши, как в игре.

Использование: test_cursor_menu_to_game.py [SD-образ с актуальными PAK]
"""
from __future__ import annotations

import sys
from pathlib import Path

from hmm2_ft812_snapshot import HMM2FullZ80Emulator, ROOT, attach_hmm2_shadow

RELEASED = 0xFF          # #FADF active-low: кнопки не нажаты
LMB = 0xFE


def fail(msg: str) -> None:
    raise SystemExit(f"ОШИБКА: {msg}")


def main() -> int:
    emu = HMM2FullZ80Emulator(ROOT)
    if len(sys.argv) > 1:
        emu.load_sd_image(Path(sys.argv[1]))
    regs = attach_hmm2_shadow(emu)
    emu.input.mouse_x = 0x40
    emu.input.mouse_y = 0x40
    emu.input.mouse_buttons = RELEASED
    for name, steps in (("Platform_Init", 12_000_000), ("Input.Mouse.Initialize", 300_000),
                        ("Input_Init", 300_000), ("Game_Init", 600_000_000)):
        emu.call(emu.sym[name], max_steps=steps)

    def mouse() -> tuple[int, int]:
        return emu.get_word(emu.sym["Input.Mouse.PositionX"]), emu.get_word(emu.sym["Input.Mouse.PositionY"])

    def cursor() -> tuple[int, int]:
        return emu.get_word(emu.sym["CursorPixelX"]), emu.get_word(emu.sym["CursorPixelY"])

    def loop(n: int = 1) -> None:
        for _ in range(n):
            emu.call(emu.sym["Input_Poll"], max_steps=2_000_000)
            emu.call(emu.sym["Game_Update"], max_steps=900_000_000)
            regs.tick_frame(emu.ft.ram_dl)
            emu.call(emu.sym["Render_Frame"], max_steps=900_000_000)

    def move(x: int, y: int) -> None:
        emu.set_word(emu.sym["Input.Mouse.PositionX"], x)
        emu.set_word(emu.sym["Input.Mouse.PositionY"], y)

    def click(x: int, y: int, tag: str) -> None:
        move(x, y)
        loop(2)
        emu.input.mouse_buttons = LMB
        loop(2)
        emu.input.mouse_buttons = RELEASED
        loop(3)
        print(f"  клик {tag} в ({x},{y}): мышь {mouse()}, GameMode={emu.get_byte(emu.sym['GameMode'])}")

    loop(3)
    click(522, 232, "New Game")
    click(523, 77, "Standard")
    click(188, 418, "Okay")
    loop(3)
    if emu.get_byte(emu.sym["GameMode"]) != emu.sym["GAME_MODE_ADVENTURE"]:
        fail(f"не вошли в игру: GameMode={emu.get_byte(emu.sym['GameMode'])}")
    if mouse() != (188, 418):
        fail(f"глобальная мышь сместилась при входе в игру: {mouse()} вместо (188, 418)")
    if cursor() != (188, 418):
        fail(f"курсор карты {cursor()}, а мышь {mouse()} — позиция из меню не сохранилась")
    print(f"OK: из меню в игру курсор остался в (188, 418)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
