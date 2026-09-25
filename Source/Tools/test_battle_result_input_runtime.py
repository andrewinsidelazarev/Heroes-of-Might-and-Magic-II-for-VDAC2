#!/usr/bin/env python3
"""Регрессия ввода во время потоковой анимации победы/поражения."""
from __future__ import annotations

from hmm2_ft812_snapshot import HMM2FullZ80Emulator, ROOT


BATTLE_PAGE = 0xA8
KEMPSTON_RIGHT = 0x01


def main() -> int:
    emu = HMM2FullZ80Emulator(ROOT)
    try:
        emu.input.mouse_x = 0
        emu.input.mouse_y = 0
        emu.input.mouse_buttons = 0xFF
        emu.input.kempston = 0

        emu.call(emu.sym["Platform_Init"], max_steps=12_000_000)
        emu.call(emu.sym["Input.Mouse.Initialize"], max_steps=300_000)
        emu.call(emu.sym["Input_Init"], max_steps=300_000)
        emu.cpu_write(0x0413, BATTLE_PAGE)

        cursor_x = emu.sym["Input.Mouse.PositionX"]
        emu.set_word(cursor_x, 320)
        emu.input.kempston = KEMPSTON_RIGHT
        total_steps = 0
        cases = (
            ("Victory", "BATTLE_RESULT_VICTORY_BASE", "Input_KEnter", 0, 325),
            ("Defeat", "BATTLE_RESULT_LOSS_BASE", "Input_KEsc", 1, 330),
        )
        for title, frame_symbol, key_symbol, buffer_index, expected_x in cases:
            emu.set_byte(emu.sym["Input_KEnter"], 0)
            emu.set_byte(emu.sym["Input_KEsc"], 0)
            emu.set_byte(emu.sym["BattleResultAnimBuf"], buffer_index)
            emu.set_byte(emu.sym[key_symbol], 1)
            total_steps += emu.call(
                emu.sym["Battle_ResultStreamFrame"],
                a=emu.sym[frame_symbol],
                max_steps=100_000_000,
            )

            key_state = emu.get_byte(emu.sym[key_symbol])
            x_after = emu.get_word(cursor_x)
            if key_state != 1:
                raise AssertionError(
                    f"{title}: потоковый кадр сбросил {key_symbol}: "
                    f"ожидалось 1, получено {key_state}"
                )
            if x_after != expected_x:
                raise AssertionError(
                    f"{title}: Kempston-Right не был опрошен после потокового кадра: "
                    f"ожидалось x={expected_x}, получено x={x_after}"
                )

        # Проверяем горячие клавиши именно в том обновлении результата, которое
        # успевает загрузить новый кадр перед чтением Enter/Esc.
        modal_cases = (
            ("Victory", 1, "BATTLE_RESULT_VICTORY_BASE", "Input_KEnter"),
            ("Defeat", 2, "BATTLE_RESULT_LOSS_BASE", "Input_KEsc"),
        )
        for title, result, frame_symbol, key_symbol in modal_cases:
            emu.set_byte(emu.sym["Input_KEnter"], 0)
            emu.set_byte(emu.sym["Input_KEsc"], 0)
            emu.set_byte(emu.sym[key_symbol], 1)
            emu.set_byte(emu.sym["BattleResult"], result)
            emu.set_byte(emu.sym["BattleResultFadeTick"], 0)
            emu.set_byte(emu.sym["BattleResultAnimTickC"], 1)
            emu.set_byte(emu.sym["BattleResultAnimPhase"], 0)
            emu.set_byte(emu.sym["BattleResultAnimFrame"], emu.sym[frame_symbol])
            emu.set_byte(emu.sym["BattleResultAnimBuf"], 0)
            emu.set_byte(emu.sym["BattleResultInput"], 1)
            emu.set_byte(emu.sym["BattleHelpShow"], 0xFF)
            emu.set_byte(emu.sym["BattleVsSorc"], 0)
            emu.set_byte(emu.sym["EngagedMonIdx"], 0xFF)
            total_steps += emu.call(emu.sym["Battle_Update"], max_steps=100_000_000)
            if emu.reg.A != 1:
                raise AssertionError(
                    f"{title}: {key_symbol} потерян между стримом кадра и закрытием окна"
                )

        # Kempston-Fire должен пройти обычный press/release-захват кнопки Okay.
        emu.set_byte(emu.sym["Input_KEnter"], 0)
        emu.set_byte(emu.sym["Input_KEsc"], 0)
        emu.set_word(emu.sym["Input.Mouse.PositionX"], 320)
        emu.set_word(emu.sym["Input.Mouse.PositionY"], 430)
        emu.set_byte(emu.sym["BattleResult"], 1)
        emu.set_byte(emu.sym["BattleResultFadeTick"], 0)
        emu.set_byte(emu.sym["BattleResultAnimTickC"], 1)
        emu.set_byte(emu.sym["BattleResultAnimPhase"], 0)
        emu.set_byte(
            emu.sym["BattleResultAnimFrame"],
            emu.sym["BATTLE_RESULT_VICTORY_BASE"],
        )
        emu.set_byte(emu.sym["BattleResultAnimBuf"], 0)
        emu.set_byte(emu.sym["BattleResultInput"], 1)
        emu.set_byte(emu.sym["BattleHelpShow"], 0xFF)
        emu.input.kempston = 0x10
        total_steps += emu.call(emu.sym["Battle_Update"], max_steps=100_000_000)
        if emu.reg.A != 0 or emu.get_byte(emu.sym["BattleResultInput"]) != 2:
            raise AssertionError("Kempston-Fire не захватил кнопку Okay при нажатии")
        emu.input.kempston = 0
        emu.set_byte(emu.sym["BattleResultAnimTickC"], 10)
        total_steps += emu.call(emu.sym["Battle_Update"], max_steps=10_000_000)
        if emu.reg.A != 1:
            raise AssertionError("Kempston-Fire не закрыл окно Okay при отпускании")

        # Массовая загрузка сцены должна сохранить прежнюю защиту от
        # переполненного PS/2 FIFO и сбросить накопленные клавишные латчи.
        emu.set_byte(emu.sym["Input_KEnter"], 1)
        emu.call(emu.sym["Loader_StreamToRamG"], b=0, c=0, max_steps=300_000)
        if emu.get_byte(emu.sym["Input_KEnter"]) != 0:
            raise AssertionError("массовый стрим перестал очищать старое состояние PS/2")

        print(
            "OK: Victory/Defeat сохранили клавиши и сдвинули Kempston-курсор "
            f"320→{x_after}; обычный стрим сохранил защитный сброс; "
            f"{total_steps} инструкций"
        )
        return 0
    finally:
        close = getattr(emu, "close", None)
        if close is not None:
            close()


if __name__ == "__main__":
    raise SystemExit(main())
