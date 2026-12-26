#!/usr/bin/env python3
"""Регресс: позиция курсора сохраняется при переходе между экранами.

Курсор один на всю игру (как SDL-курсор оригинала): меню/город/бой рисуют его
из глобальной мыши, и курсор карты при каждом Adventure_Enter обязан встать
туда же, а не в стартовую (320,224) или прежнюю точку карты.
"""
from __future__ import annotations

import sys

from hmm2_ft812_snapshot import HMM2FullZ80Emulator, ROOT

CURSOR_MAX_X = 624
CURSOR_MAX_Y = 464


def fail(msg: str) -> None:
    raise SystemExit(f"ОШИБКА: {msg}")


def main() -> int:
    emu = HMM2FullZ80Emulator(ROOT)
    emu.input.mouse_x = 0
    emu.input.mouse_y = 0
    emu.input.mouse_buttons = 0xFF
    emu.input.kempston = 0
    emu.call(emu.sym["Platform_Init"], max_steps=12_000_000)
    emu.call(emu.sym["Input.Mouse.Initialize"], max_steps=300_000)
    emu.call(emu.sym["Input_Init"], max_steps=300_000)
    emu.call(emu.sym["Game_Init"], max_steps=250_000_000)

    def set_mouse(x: int, y: int) -> None:
        emu.set_word(emu.sym["Input.Mouse.PositionX"], x)
        emu.set_word(emu.sym["Input.Mouse.PositionY"], y)

    def cursor() -> tuple[int, int]:
        return emu.get_word(emu.sym["CursorPixelX"]), emu.get_word(emu.sym["CursorPixelY"])

    def enter(reenter: bool, tag: str, want: tuple[int, int]) -> None:
        emu.set_byte(emu.sym["AdvReenter"], 1 if reenter else 0)
        emu.call(emu.sym["Adventure_Enter"], max_steps=40_000_000)
        if cursor() != want:
            fail(f"{tag}: курсор карты {cursor()}, ожидался {want}")
        for _ in range(3):  # кадры без движения мыши: курсор стоит
            emu.call(emu.sym["Input_Poll"], max_steps=400_000)
            emu.call(emu.sym["Game_Update"], max_steps=4_000_000)
        if cursor() != want:
            fail(f"{tag}: курсор сдвинулся без движения мыши: {cursor()}")
        print(f"OK: {tag}: курсор {want}")

    # Движение мыши за время загрузки сцены: 8-битные счётчики Kempston за секунды
    # без опроса переполняются (знаковая разность +-127), и после загрузки курсор
    # оказывался «где попало». Такое движение не должно применяться вовсе.
    emu.input.mouse_x = 0x10
    emu.input.mouse_y = 0x20
    emu.call(emu.sym["Input_Poll"], max_steps=400_000)   # базовые значения счётчиков
    set_mouse(300, 200)
    emu.input.mouse_x = (0x10 + 200) & 0xFF              # +200 отсчётов, пока грузится город
    emu.input.mouse_y = (0x20 - 150) & 0xFF
    emu.call(emu.sym["Town_Enter_Tramp"], max_steps=900_000_000)
    emu.call(emu.sym["Input_Poll"], max_steps=400_000)
    got = (emu.get_word(emu.sym["Input.Mouse.PositionX"]), emu.get_word(emu.sym["Input.Mouse.PositionY"]))
    if got != (300, 200):
        fail(f"после загрузки города курсор ушёл в {got} вместо (300, 200)")
    print("OK: движение мыши во время загрузки города не сбивает курсор")

    set_mouse(500, 300)            # мышь стоит на кнопке меню
    enter(False, "New Game из меню", (500, 300))
    set_mouse(100, 400)            # в городе/бою мышь ушла сюда
    enter(True, "возврат из сцены", (100, 400))
    set_mouse(639, 479)            # край экрана: клэмп как у курсора карты
    enter(True, "возврат у края", (CURSOR_MAX_X, CURSOR_MAX_Y))
    print("OK: позиция курсора сохраняется при переходах между экранами")
    return 0


if __name__ == "__main__":
    sys.exit(main())
