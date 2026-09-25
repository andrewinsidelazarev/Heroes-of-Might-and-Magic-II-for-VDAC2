#!/usr/bin/env python3
"""Сквозная регрессия найма: город → армия героя → Adventure → бой."""
from __future__ import annotations

from pathlib import Path

from hmm2_ft812_snapshot import HMM2FullZ80Emulator, ROOT


TOWN_PAGE = 0xA6
BATTLE_PAGE = 0xA8


def read_equ(path: Path, name: str) -> int:
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0] == name and parts[1].upper() == "EQU":
            value = parts[2]
            return int(value[1:], 16) if value.startswith("#") else int(value)
    raise AssertionError(f"нет EQU {name} в {path.name}")


def clear_range(emu: HMM2FullZ80Emulator, addr: int, size: int) -> None:
    for offset in range(size):
        emu.set_byte(addr + offset, 0)


def main() -> int:
    emu = HMM2FullZ80Emulator(ROOT)
    emu.call(emu.sym["Platform_Init"], max_steps=12_000_000)

    emu.cpu_write(0x0413, TOWN_PAGE)
    emu.call(emu.sym["GState_Reset"], max_steps=300_000)

    army_type = emu.sym["ArmyType"]
    army_cnt = emu.sym["ArmyCnt"]
    dwell_avail = emu.sym["DwellAvail"]
    town_persist = emu.sym["TownPersist"]
    type_offset = army_type - town_persist
    count_offset = army_cnt - town_persist

    def seed_default_hero() -> None:
        clear_range(emu, army_type, 10)
        clear_range(emu, army_cnt, 20)
        emu.set_byte(army_type + 5, 1)  # Peasant
        emu.set_word(army_cnt + 10, 40)
        emu.set_byte(army_type + 6, 2)  # Archer
        emu.set_word(army_cnt + 12, 4)

    def seed_recruit(count: int = 12) -> None:
        emu.set_word(emu.sym["KingdomGold"], 7500)
        emu.set_word(dwell_avail, count)
        emu.set_byte(emu.sym["TownRecruitIdx"], 0)
        emu.set_word(emu.sym["TownRecruitCount"], count)

    failures: list[str] = []

    # Транзакция должна быть атомарной: полный гарнизон без Peasant не имеет
    # подходящего слота, поэтому золото и запас жилища нельзя списывать.
    seed_default_hero()
    for slot, unit_type in enumerate((2, 3, 4, 5, 6)):
        emu.set_byte(army_type + slot, unit_type)
        emu.set_word(army_cnt + slot * 2, 1)
    seed_recruit()
    emu.call(emu.sym["Town_Update.rec_ok"], max_steps=300_000)
    if emu.get_word(emu.sym["KingdomGold"]) != 7500:
        failures.append("полный гарнизон списал золото до проверки свободного слота")
    if emu.get_word(dwell_avail) != 12:
        failures.append("полный гарнизон уменьшил доступное число существ")

    # Любая другая неуспешная проверка тоже обязана оставлять транзакцию целой:
    # недостаток золота и count выше доступного не меняют ни один ресурс.
    seed_default_hero()
    seed_recruit()
    emu.set_word(emu.sym["KingdomGold"], 239)
    emu.call(emu.sym["Town_Update.rec_ok"], max_steps=300_000)
    if emu.get_word(emu.sym["KingdomGold"]) != 239:
        failures.append("неудачный найм при недостатке золота изменил казну")
    if emu.get_word(dwell_avail) != 12 or emu.get_word(army_cnt) != 0:
        failures.append("неудачный найм при недостатке золота изменил жилище или армию")

    seed_default_hero()
    seed_recruit()
    emu.set_word(emu.sym["TownRecruitCount"], 13)
    emu.call(emu.sym["Town_Update.rec_ok"], max_steps=300_000)
    if emu.get_word(emu.sym["KingdomGold"]) != 7500:
        failures.append("найм сверх доступного изменил казну")
    if emu.get_word(dwell_avail) != 12 or emu.get_word(army_cnt) != 0:
        failures.append("найм сверх доступного изменил жилище или армию")

    # Успешный найм: 12 Peasant попадают в гарнизон, затем штатным ArmyBar
    # объединяются с текущим Peasant×40 героя и сохраняются при выходе.
    seed_default_hero()
    seed_recruit()
    emu.call(emu.sym["Town_Update.rec_ok"], max_steps=300_000)
    if emu.get_word(emu.sym["KingdomGold"]) != 7260:
        failures.append("успешный найм не списал ровно 12×20 золота")
    if emu.get_word(dwell_avail) != 0:
        failures.append("успешный найм не уменьшил запас жилища 12→0")
    if emu.get_byte(army_type) != 1 or emu.get_word(army_cnt) != 12:
        failures.append("нанятый Peasant×12 не появился в гарнизоне")

    emu.call(emu.sym["Army_MoveSlots"], a=0, c=5, max_steps=300_000)
    if emu.get_byte(army_type) != 0 or emu.get_word(army_cnt) != 0:
        failures.append("ArmyBar не очистил перенесённый гарнизонный слот")
    if emu.get_byte(army_type + 5) != 1 or emu.get_word(army_cnt + 10) != 52:
        failures.append("ArmyBar не объединил Peasant×12 с Peasant×40 героя")

    emu.call(emu.sym["Town_SaveState"], max_steps=500_000)
    emu.call(emu.sym["GState_Fetch"], max_steps=500_000)
    state = emu.sym["TownStateBuf"]
    if emu.get_byte(state + type_offset + 5) != 1:
        failures.append("снимок города потерял тип стека героя")
    if emu.get_word(state + count_offset + 10) != 52:
        failures.append("снимок города потерял Peasant×52 героя")

    # Adventure обязан строить статусную панель из живого снимка, а не из
    # сгенерированных констант 40/4. Изменение 52→53 должно менять её DL.
    objects_inc = ROOT / "Source" / "ASM" / "generated_objects.inc"
    panel_base = read_equ(objects_inc, "RESOURCE_PANEL_RAMG")
    emu.set_byte(emu.sym["StatusState"], emu.sym["STATUS_ARMY"])
    emu.call(emu.sym["Resources_BuildPanelDL"], max_steps=2_000_000)
    panel_size = emu.get_word(emu.sym["ResourcePanelDLSize"])
    panel_52 = bytes(emu.ft.ram_g[panel_base : panel_base + panel_size])
    emu.set_word(state + count_offset + 10, 53)
    emu.call(emu.sym["Resources_BuildPanelDL"], max_steps=2_000_000)
    panel_53 = bytes(emu.ft.ram_g[panel_base : panel_base + panel_size])
    emu.set_word(state + count_offset + 10, 52)
    if panel_52 == panel_53:
        failures.append("Adventure продолжает рисовать фиксированный счётчик 40")

    # Бой должен получить тот же стек Peasant×52 из сохранённой армии.
    emu.cpu_write(0x0413, BATTLE_PAGE)
    emu.set_byte(emu.sym["EngagedMonIdx"], 0xFF)
    emu.reg.PC = emu.sym["Battle_Enter"]
    emu.run_until_pc(emu.sym["Battle_Enter.army_default"], max_steps=1_000_000)
    battle_count = emu.get_word(emu.sym["BattleUnitState"] + 3)
    if battle_count != 52:
        failures.append(f"бой получил Peasant×{battle_count} вместо Peasant×52")

    # Выход из боя обязан записать выживших обратно в тот же снимок.
    battle_state = emu.sym["BattleUnitState"]
    battle_unit_size = emu.sym["BATTLE_UNIT_STATE_SIZE"]
    emu.set_word(battle_state + 3, 47)
    emu.set_word(battle_state + battle_unit_size + 3, 3)
    emu.set_byte(emu.sym["BattleVsSorc"], 0)
    emu.set_byte(emu.sym["EngagedMonIdx"], 0xFF)
    emu.reg.SP = 0x7FFF
    emu.call(emu.sym["Battle_Update.exit"], max_steps=500_000)
    emu.call(emu.sym["GState_Fetch"], max_steps=500_000)
    if emu.get_word(state + count_offset + 10) != 47:
        failures.append("выжившие Peasant×47 не сохранились после боя")
    if emu.get_word(state + count_offset + 12) != 3:
        failures.append("выжившие Archer×3 не сохранились после боя")

    if failures:
        raise AssertionError("; ".join(failures))

    print(
        "OK: найм атомарен; 40+12=52 видны в Adventure/бою; выжившие 47/3 сохранены"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
