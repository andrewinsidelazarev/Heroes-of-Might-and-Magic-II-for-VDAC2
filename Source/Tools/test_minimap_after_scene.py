#!/usr/bin/env python3
"""Регресс мини-карты: разведанное не пропадает с радара после смены экрана.

Objects_Upload на каждом входе на карту перезаливает текстуру радара «под
туманом»; Adventure_Enter обязан перерисовать все разведанные клетки
(Minimap_RepaintExplored). Проверяется: New Game, возврат из города, новая игра
заново (туман сброшен). Каждая разведанная клетка = блок 4x4 пикселя радара.
"""
from __future__ import annotations

import sys

from hmm2_ft812_snapshot import HMM2FullZ80Emulator, ROOT, attach_hmm2_shadow

RADAR_W = 144
TILE_PX = 4


def fail(msg: str) -> None:
    raise SystemExit(f"ОШИБКА: {msg}")


def main() -> int:
    emu = HMM2FullZ80Emulator(ROOT)
    regs = attach_hmm2_shadow(emu)
    emu.input.mouse_buttons = 0xFF
    for name, steps in (("Platform_Init", 12_000_000), ("Input.Mouse.Initialize", 300_000),
                        ("Input_Init", 300_000), ("Game_Init", 600_000_000)):
        emu.call(emu.sym[name], max_steps=steps)
    radar = emu.sym["UI_RADAR_RAMG"]
    fog = emu.sym["FogExplored"]
    fog_len = (36 * 36 + 7) // 8

    def frames(n: int) -> None:
        for _ in range(n):
            regs.tick_frame(emu.ft.ram_dl)
            emu.call(emu.sym["Render_Frame"], max_steps=90_000_000)

    def check(tag: str) -> int:
        painted = sum(1 for b in emu.ft.ram_g[radar:radar + RADAR_W * RADAR_W] if b != 0)
        explored = sum(bin(emu.mem.read(fog + i)).count("1") for i in range(fog_len))
        if explored == 0:
            fail(f"{tag}: ничего не разведано")
        if painted != explored * TILE_PX * TILE_PX:
            fail(f"{tag}: на радаре {painted} пикселей, а разведано {explored} клеток "
                 f"(ожидалось {explored * TILE_PX * TILE_PX})")
        print(f"OK: {tag}: разведано {explored} клеток, радар {painted} пикселей")
        return explored

    emu.call(emu.sym["Adventure_Enter"], max_steps=900_000_000)
    frames(2)
    first = check("New Game")
    emu.call(emu.sym["Town_Enter_Tramp"], max_steps=900_000_000)
    emu.set_byte(emu.sym["AdvReenter"], 1)
    emu.set_word(emu.sym["RuntimeLastOriginX"], 0xFFFF)
    emu.call(emu.sym["Adventure_Enter"], max_steps=900_000_000)
    frames(2)
    check("возврат из города")
    # герой ушёл и разведал новое, затем новая игра — туман должен начаться заново
    emu.set_byte(emu.sym["HeroTileX"], 8)
    emu.set_byte(emu.sym["HeroTileY"], 20)
    frames(2)
    if check("после разведки") <= first:
        fail("разведка не добавила клеток")
    emu.set_byte(emu.sym["AdvReenter"], 0)
    emu.set_word(emu.sym["RuntimeLastOriginX"], 0xFFFF)
    emu.call(emu.sym["Adventure_Enter"], max_steps=900_000_000)
    frames(2)
    if check("новая игра заново") != first:
        fail("новая игра не сбросила туман прошлой партии")
    print("OK: мини-карта сохраняет разведанное при смене экранов")
    return 0


if __name__ == "__main__":
    sys.exit(main())
