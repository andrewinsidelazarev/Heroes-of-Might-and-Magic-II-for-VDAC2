#!/usr/bin/env python3
"""Регрессия выхода idle-индекса за пределы массивов состояния юнитов."""

from __future__ import annotations

from hmm2_ft812_snapshot import HMM2FullZ80Emulator, ROOT


BATTLE_PAGE = 0xA8
UNIT_COUNT = 4
UNIT_SIZE = 5


def fail(message: str) -> None:
    raise SystemExit(f"ERROR: {message}")


def main() -> None:
    emu = HMM2FullZ80Emulator(ROOT)
    emu.call(emu.sym["Platform_Init"], max_steps=12_000_000)
    emu.cpu_write(0x0413, BATTLE_PAGE)

    state = emu.sym["BattleUnitState"]
    for unit in range(UNIT_COUNT):
        base = state + unit * UNIT_SIZE
        emu.set_byte(base + 0, 0)
        emu.set_byte(base + 1, 22 + unit)
        emu.set_byte(base + 2, 0)
        emu.set_word(base + 3, 1 if unit == 0 else 0)

    for name in (
        "BattleDeathActive",
        "BattleWinceActive",
        "BattleMoveActive",
        "BattleAtkActive",
        "BattleAutoMode",
    ):
        emu.set_byte(emu.sym[name], 0)
    emu.set_byte(emu.sym["BattleActiveUnit"], 0)

    idle_group = emu.sym["BattleIdleGrp"]
    idle_index = emu.sym["BattleIdleIdx"]
    idle_wait = emu.sym["BattleIdleWait"]
    for offset in range(UNIT_COUNT):
        emu.set_byte(idle_group + offset, 0)
        emu.set_byte(idle_index + offset, 0)
    for offset in range(UNIT_COUNT * 2):
        emu.set_byte(idle_wait + offset, 0)

    # Таймер первого живого юнита истекает на этом опросе и вызывает Battle_Rand8.
    emu.set_word(idle_wait, 1)
    frame_ticks = emu.get_byte(emu.sym["BattleIdleFrameTicks"])
    emu.set_byte(emu.sym["BattleIdlePollTick"], (frame_ticks - 1) & 0xFF)

    # LCG выдаст DE=#078B. До исправления это случайное DE ошибочно служило
    # индексом и писало idle-group/index в код по BattleIdleGrp/Idx+#078B.
    bad_offset = 0x078B
    inverse_five = pow(5, -1, 1 << 16)
    seed = ((bad_offset - 1) * inverse_five) & 0xFFFF
    emu.set_word(emu.sym["BattleVisualSeed"], seed)
    code_group = (idle_group + bad_offset) & 0xFFFF
    code_index = (idle_index + bad_offset) & 0xFFFF
    before_group = emu.get_byte(code_group)
    before_index = emu.get_byte(code_index)

    emu.call(emu.sym["Battle_AnimBgTick"], max_steps=4_000_000)

    selected_group = emu.get_byte(idle_group)
    if selected_group not in (1, 2, 3):
        fail(f"idle-вариант не выбран: {selected_group}")
    if emu.get_byte(idle_index) != 0:
        fail("индекс первого idle-кадра не равен нулю")
    if emu.get_word(emu.sym["BattleVisualSeed"]) != bad_offset:
        fail("контрольное состояние LCG не достигнуто")
    if (
        emu.get_byte(code_group) != before_group
        or emu.get_byte(code_index) != before_index
    ):
        fail(
            f"idle-состояние записано в код: "
            f"#{code_group:04X}/#{code_index:04X}"
        )

    print(
        "OK: Battle_Rand8 сохранил индекс юнита; "
        f"код #{code_group:04X}/#{code_index:04X} не изменён"
    )


if __name__ == "__main__":
    main()
