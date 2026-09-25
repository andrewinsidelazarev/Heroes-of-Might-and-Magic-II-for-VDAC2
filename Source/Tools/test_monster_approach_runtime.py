#!/usr/bin/env python3
"""Регрессия: перед боем герой должен видимо завершить шаг к соседней клетке."""

from __future__ import annotations

import argparse

from hmm2_ft812_snapshot import HMM2FullZ80Emulator, ROOT


ENCOUNTERS = {
    "archer-right": {
        "target": (27, 10),
        "predecessor": (27, 11),
        "engaged": 2,
    },
    "peasant-left": {
        "target": (20, 13),
        "predecessor": (21, 14),
        "engaged": 3,
    },
}
GAME_MODE_ADVENTURE = 0
GAME_MODE_COMBAT = 2


def fail(message: str) -> None:
    raise SystemExit(f"ERROR: {message}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--encounter",
        choices=tuple(ENCOUNTERS),
        default="archer-right",
    )
    args = parser.parse_args()
    case = ENCOUNTERS[args.encounter]
    target = case["target"]
    predecessor = case["predecessor"]
    predecessor_pixel = tuple(coordinate * 32 for coordinate in predecessor)

    emu = HMM2FullZ80Emulator(ROOT)
    emu.input.mouse_x = 0
    emu.input.mouse_y = 0
    emu.input.mouse_buttons = 0xFF
    emu.call(emu.sym["Platform_Init"], max_steps=12_000_000)
    emu.call(emu.sym["Input.Mouse.Initialize"], max_steps=200_000)
    emu.call(emu.sym["Input_Init"], max_steps=200_000)
    emu.call(emu.sym["Game_Init"], max_steps=12_000_000)
    emu.call(emu.sym["Adventure_Enter"], max_steps=20_000_000)

    # Только в тестовой машине заменяем загрузчик сцены наблюдаемым переходом.
    # Маршрут подхода, обновление карты и рендер остаются боевым кодом Z80.
    trampoline = emu.sym["Battle_Enter_Tramp"]
    transition = (
        0x3E,
        GAME_MODE_COMBAT,  # LD A,GAME_MODE_COMBAT
        0x32,
        emu.sym["GameMode"] & 0xFF,
        emu.sym["GameMode"] >> 8,  # LD (GameMode),A
        0xC9,  # RET
    )
    for offset, value in enumerate(transition):
        emu.set_byte(trampoline + offset, value)

    emu.reg.B, emu.reg.C = target
    emu.call(emu.sym["Hero_SetTargetIfPassable"], max_steps=4_000_000)
    for _ in range(2_000):
        emu.call(emu.sym["Hero_PathSearchUpdate"], max_steps=1_000_000)
        if emu.get_byte(emu.sym["PathState"]) == 0:
            break
    else:
        fail("path search did not finish")
    if emu.get_byte(emu.sym["HeroPathLen"]) == 0:
        fail(f"path to {args.encounter} was not built")

    emu.set_byte(emu.sym["HeroWalkActive"], 1)
    for _ in range(256):
        emu.call(emu.sym["Game_Update"], max_steps=3_000_000)
        engaged = emu.get_byte(emu.sym["EngagedMonIdx"])
        game_mode = emu.get_byte(emu.sym["GameMode"])
        if engaged != 0xFF and game_mode == GAME_MODE_ADVENTURE:
            break
        if game_mode != GAME_MODE_ADVENTURE:
            fail("battle transition ran in the same update that finished the approach")
    else:
        fail(f"{args.encounter} was not armed")

    tile = (
        emu.get_byte(emu.sym["HeroTileX"]),
        emu.get_byte(emu.sym["HeroTileY"]),
    )
    pixel = (
        emu.get_word(emu.sym["HeroPixelX"]),
        emu.get_word(emu.sym["HeroPixelY"]),
    )
    if tile != predecessor or pixel != predecessor_pixel:
        fail(f"encounter armed at tile={tile}, pixel={pixel}")
    if emu.get_byte(emu.sym["EngagedMonIdx"]) != case["engaged"]:
        fail(
            f"wrong monster armed: "
            f"{emu.get_byte(emu.sym['EngagedMonIdx'])}"
        )
    if emu.get_byte(emu.sym["HeroWalkActive"]) != 0:
        fail("hero still has the walking state at the completed predecessor tile")

    # Этот кадр карты раньше пропускался из-за немедленного чёрного кадра.
    emu.call(emu.sym["Render_Frame"], max_steps=20_000_000)
    if (
        emu.get_byte(emu.sym["HeroAnimFrame"]) != 0
        or emu.get_byte(emu.sym["HeroAnimDiv"]) != 0
    ):
        fail("completed predecessor frame did not render the standing pose")

    emu.call(emu.sym["Game_Update"], max_steps=3_000_000)
    if emu.get_byte(emu.sym["GameMode"]) != GAME_MODE_COMBAT:
        fail("armed encounter did not enter battle on the following update")

    print(
        f"OK: {args.encounter} approach renders standing predecessor "
        f"{predecessor} before battle transition"
    )


if __name__ == "__main__":
    main()
