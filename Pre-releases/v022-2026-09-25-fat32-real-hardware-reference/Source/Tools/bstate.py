#!/usr/bin/env python3
"""Чтение состояния боя ПРЯМО ИЗ ОЗУ эмулятора (быстро, надёжно — без чтения пикселей).
dump.req="A8" → instrumented Unreal пишет физ.страницу #A8 (battle-оверлей) в statedump.bin.
Адреса берём ДИНАМИЧЕСКИ из Build/hmm2.sym (иначе устаревают при сдвиге переменных!)."""
import re, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UDIR = Path(r"C:/Users/Администратор/Desktop/unreal_x64")
SD = UDIR / "statedump.bin"
DREQ = UDIR / "dump.req"
BASE = 0xC000
TYPES = {0: "Peasant", 1: "Archer", 2: "Sprite", 3: "Dwarf"}


def load_sym():
    sym = {}
    for line in (ROOT / "Build" / "hmm2.sym").read_text(errors="ignore").splitlines():
        m = re.match(r"\s*([A-Za-z_]\w*):\s*EQU\s*(0x[0-9A-Fa-f]+|\d+)", line)
        if m:
            sym[m.group(1)] = int(m.group(2), 0)
    return sym


SYM = load_sym()


def addr(name):
    return SYM[name] - BASE


def dump_a8():
    if SD.exists():
        SD.unlink()
    DREQ.write_bytes(b"A8")
    for _ in range(60):
        time.sleep(0.05)
        if SD.exists():
            break
    time.sleep(0.08)
    return SD.read_bytes()


def battle_instruction_bytes():
    """Вернуть адреса всех байтов исполняемых инструкций боевого оверлея."""
    lines = (ROOT / "Build/hmm2.lst").read_text(
        encoding="utf-8", errors="ignore"
    ).splitlines()
    start = next(i for i, line in enumerate(lines) if "BattleOvl_Start:" in line)
    end = next(
        i for i, line in enumerate(lines[start:], start)
        if "BattleOvl_End:" in line
    )
    line_pattern = re.compile(
        r"^\s*\d+\+\s+([C-F][0-9A-F]{3})\s+"
        r"((?:[0-9A-F]{2}\s+){0,3}[0-9A-F]{2})\s+(.*)$"
    )
    mnemonic = re.compile(
        r"(?:^|:\s*)(?:ADC|ADD|AND|BIT|CALL|CCF|CP|CPD|CPDR|CPI|CPIR|CPL|"
        r"DAA|DEC|DI|DJNZ|EI|EX|EXX|HALT|IM|IN|INC|IND|INDR|INI|INIR|"
        r"JP|JR|LD|LDD|LDDR|LDI|LDIR|NEG|NOP|OR|OTDR|OTIR|OUT|OUTD|OUTI|"
        r"POP|PUSH|RES|RET|RETI|RETN|RL|RLA|RLC|RLCA|RLD|RR|RRA|RRC|RRCA|"
        r"RRD|RST|SBC|SCF|SET|SLA|SLL|SRA|SRL|SUB|XOR)\b"
    )
    addresses = set()
    for line in lines[start:end]:
        match = line_pattern.match(line)
        if not match or not mnemonic.search(match.group(3)):
            continue
        address = int(match.group(1), 16)
        size = len(match.group(2).split())
        addresses.update(range(address, address + size))
    if not addresses:
        raise RuntimeError("не удалось разобрать инструкции боя из hmm2.lst")
    return addresses


def assert_battle_code_unchanged(stage):
    """Сравнить живые байты инструкций #A8 с собранным battle_ovl.bin."""
    page = dump_a8()
    built = (ROOT / "Build/battle_ovl.bin").read_bytes()
    changed = []
    for address in sorted(battle_instruction_bytes()):
        offset = address - BASE
        if offset < len(built) and page[offset] != built[offset]:
            changed.append(
                f"{address:04X}:{built[offset]:02X}->{page[offset]:02X}"
            )
    if changed:
        raise RuntimeError(
            f"код боя изменён ({stage}): " + ", ".join(changed[:32])
        )
    return page


def bstate():
    d = dump_a8()
    st = addr("BattleUnitState")
    units = []
    for i in range(4):
        o = st + i * 5
        units.append({"type": d[o], "cell": d[o + 1], "side": d[o + 2],
                      "count": d[o + 3] | (d[o + 4] << 8)})
    active = d[addr("BattleActiveUnit")]
    return active, units


def battle_result():
    return dump_a8()[addr("BattleResult")]


def show():
    active, units = bstate()
    active_name = TYPES.get(units[active]["type"], "?") if active < len(units) else "?"
    print(f"АКТИВНЫЙ: idx{active} = {active_name}")
    for i, u in enumerate(units):
        alive = "ЖИВ" if u["count"] > 0 else "МЁРТВ"
        mark = " <== ХОД" if i == active else ""
        print(f"  idx{i} {TYPES.get(u['type'], '?'):8} side{u['side']} "
              f"cell={u['cell']:3} count={u['count']:3} {alive}{mark}")
    return active, units


if __name__ == "__main__":
    show()
