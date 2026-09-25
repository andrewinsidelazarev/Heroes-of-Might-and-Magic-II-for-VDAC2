#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path

from hmm2_ft812_snapshot import HMM2FullZ80Emulator, ROOT


KEMPSTON_RIGHT = 0x01


def read_equ(path: Path, name: str) -> int:
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0] == name and parts[1].upper() == "EQU":
            return int(parts[2].lstrip("#"), 16) if parts[2].startswith("#") else int(parts[2])
    raise SystemExit(f"ОШИБКА: нет EQU {name} в {path.name}")


def fail(message: str) -> None:
    raise SystemExit(f"ОШИБКА: {message}")


def main() -> None:
    asm_dir = ROOT / "Source" / "ASM"
    terrain_inc = asm_dir / "generated_terrain.inc"
    game_state_asm = asm_dir / "game_state.asm"
    if read_equ(terrain_inc, "VIEWPORT_PIXEL_MAX_X") == 0:
        print("OK: compact viewport mode, scroll disabled to avoid oversized SPG hang")
        return

    emu = HMM2FullZ80Emulator(ROOT)
    emu.input.mouse_x = 0
    emu.input.mouse_y = 0
    emu.input.mouse_buttons = 0xFF
    emu.call(emu.sym["Platform_Init"], max_steps=12_000_000)
    emu.call(emu.sym["Input.Mouse.Initialize"], max_steps=200_000)
    emu.call(emu.sym["Input_Init"], max_steps=200_000)

    map_right = read_equ(terrain_inc, "GAME_VIEW_CURSOR_MAX_X")
    screen_edge_right = read_equ(game_state_asm, "CURSOR_MAX_X")
    viewport_start = 200

    def seed_cursor(x: int) -> None:
        emu.set_word(emu.sym["ViewportPixelX"], viewport_start)
        emu.set_word(emu.sym["ViewportPixelY"], 200)
        emu.set_word(emu.sym["CursorPixelX"], x)
        emu.set_word(emu.sym["CursorPixelY"], 224)
        emu.set_word(emu.sym["CursorLastMouseX"], x)
        emu.set_word(emu.sym["CursorLastMouseY"], 224)
        emu.set_word(emu.sym["Input.Mouse.PositionX"], x)
        emu.set_word(emu.sym["Input.Mouse.PositionY"], 224)

    # Клава и Kempston сначала двигают единый виртуальный курсор. При переходе
    # x=458→463→468 он входит в правую панель, а карта должна оставаться неподвижной.
    for source in ("клавиатура", "Kempston"):
        seed_cursor(map_right - 5)
        emu.set_byte(emu.sym["Input_KRight"], int(source == "клавиатура"))
        emu.input.kempston = KEMPSTON_RIGHT if source == "Kempston" else 0
        for frame, expected_cursor_x in enumerate(
            (map_right, map_right + 5, map_right + 10),
            start=1,
        ):
            emu.call(emu.sym["Input_Poll"], max_steps=300_000)
            emu.call(emu.sym["Cursor_Update"], max_steps=300_000)
            emu.call(emu.sym["Viewport_UpdateScroll"], max_steps=300_000)
            cursor_x = emu.get_word(emu.sym["CursorPixelX"])
            viewport_x = emu.get_word(emu.sym["ViewportPixelX"])
            if cursor_x != expected_cursor_x:
                fail(
                    f"{source}, кадр {frame}: курсор X={cursor_x} "
                    f"вместо {expected_cursor_x}"
                )
            if viewport_x != viewport_start:
                fail(
                    f"{source}, кадр {frame}: вход курсора в панель "
                    f"сдвинул карту {viewport_start}→{viewport_x}"
                )

    # Штатный edge-scroll мышью у внешней правой рамки экрана не относится
    # к панели и должен по-прежнему давать ровно один шаг в 5 пикселей.
    emu.set_byte(emu.sym["Input_KRight"], 0)
    emu.input.kempston = 0
    seed_cursor(screen_edge_right)
    emu.set_byte(emu.sym["InputState"], 0)
    emu.call(emu.sym["Viewport_UpdateScroll"], max_steps=300_000)
    viewport_x = emu.get_word(emu.sym["ViewportPixelX"])
    if viewport_x != viewport_start + 5:
        fail(
            "edge-scroll у внешней рамки потерян: "
            f"X={viewport_x} вместо {viewport_start + 5}"
        )

    print(
        "OK: клавиатура/Kempston входят в правую панель без скролла; "
        "mouse edge-scroll у внешней рамки сохранён"
    )


if __name__ == "__main__":
    main()
