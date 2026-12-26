#!/usr/bin/env python3
"""Регресс Adventure_LoadMap: с SD читаются только грязные страницы карты.

Исполняется собранный Z80-код (резидентный трамплин + оверлей #90) с моделью
SD-карты; на разреженном томе FAT32 лежат текущие Build/HMM2MAP.PAK и
Build/HMM2BATL.PAK. Проверяется:
1. первый вход: страницы уже загружены SPG, пробы совпали -> 0 чтений SD;
2. кэш итога боя помечает грязными ровно занятые кадрами страницы #20..;
3. следующий вход перечитывает только их, байт-в-байт как в HMM2MAP.PAK;
4. испорченная проба при первом входе -> полная загрузка всех страниц;
5. ошибка чтения SD оставляет диапазон грязным, повтор успешен.
"""
from __future__ import annotations

import math
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Source/ThirdParty/FAT32/tests"))
from tsconf_ft812_sim import SDCardModel, TSConfFT812Machine  # noqa: E402  (подключает модуль z80)
from harness import Disk  # noqa: E402

PAGE = 0x4000
SPC = 8
OVL_PAGE = 0x90


class SparseImage:
    def __init__(self, disk):
        self.disk = disk

    def __getitem__(self, key):
        return self.disk.read(key.start // 512)


def entry(name: str, cluster: int, size: int = 0, directory: bool = False) -> bytes:
    b = bytearray(32)
    stem, _, ext = name.partition(".")
    b[:11] = stem.upper().ljust(8).encode() + ext.upper().ljust(3).encode()
    b[11] = 0x10 if directory else 0x20
    struct.pack_into("<H", b, 20, cluster >> 16)
    struct.pack_into("<HI", b, 26, cluster & 0xFFFF, size)
    return bytes(b)


def make_disk(files: dict[str, bytes]) -> Disk:
    disk = Disk(partition=2048, spc=SPC, clusters=262144)

    def put_dir(cluster: int, entries: list[bytes]) -> None:
        disk.set_fat(cluster, 0x0FFFFFFF)
        disk.write(disk.data_start + (cluster - 2) * SPC, b"".join(entries).ljust(512, b"\0"))

    put_dir(2, [entry("GAMES", 10, directory=True)])
    put_dir(10, [entry("HMM2", 11, directory=True)])
    next_cluster = 100
    dir_entries = []
    for name, data in files.items():
        count = math.ceil(len(data) / (512 * SPC))
        chain = list(range(next_cluster, next_cluster + count))
        next_cluster += count + 3
        for n, cl in enumerate(chain):
            disk.set_fat(cl, chain[n + 1] if n + 1 < len(chain) else 0x0FFFFFFF)
            for s in range(SPC):
                off = (n * SPC + s) * 512
                if off < len(data):
                    disk.write(disk.data_start + (cl - 2) * SPC + s, data[off:off + 512].ljust(512, b"\0"))
        dir_entries.append(entry(name, chain[0], len(data)))
    put_dir(11, dir_entries)
    return disk


def stream_table():
    text = (ROOT / "Source/ASM/generated_map_stream.inc").read_text(encoding="utf-8")
    body = int(re.search(r"MAP_BODY_SECTOR\s+EQU\s+(\d+)", text).group(1))
    table = [(int(p, 16), int(n)) for p, n in re.findall(r"DEFB #([0-9A-F]{2}), (\d+)", text)]
    return body, table


def fail(msg: str) -> None:
    raise SystemExit(f"ОШИБКА: {msg}")


def main() -> int:
    body, table = stream_table()
    map_pak = (ROOT / "Build/HMM2MAP.PAK").read_bytes()
    disk = make_disk({"HMM2MAP.PAK": map_pak, "HMM2BATL.PAK": (ROOT / "Build/HMM2BATL.PAK").read_bytes()})

    # Ожидаемое содержимое страниц — из самого PAK (как читает загрузчик).
    expected = {}
    pos = body
    for page, sectors in table:
        expected[page] = map_pak[pos * 512:(pos + sectors) * 512]
        pos += sectors

    m = TSConfFT812Machine(ROOT, load_spg=True, spgbld_path=ROOT / "spgbld_vdac2.ini",
                           sym_path=ROOT / "Build/hmm2.sym", initial_pages=[0, 5, 6, 0xA7])
    m.fmaddr_enabled = True
    for n, page in enumerate(m.mem.pages):
        m.set_byte(0x410 + n, page)
    m.sd = SDCardModel(SparseImage(disk), "sdhc")
    m.reg.SP = 0x4EFF
    sym = m.sym

    def page_bytes(page: int, size: int) -> bytes:
        return bytes(m.mem.physical[page * PAGE:page * PAGE + size])

    def ovl_byte(name: str) -> int:
        return m.mem.physical[OVL_PAGE * PAGE + (sym[name] & (PAGE - 1))]

    def set_ovl_byte(name: str, value: int) -> None:
        m.mem.write_physical(OVL_PAGE, sym[name] & (PAGE - 1), bytes((value,)))

    def load_map(tag: str) -> int:
        reads = m.sd.reads
        m.call(sym["Adventure_LoadMap"], max_steps=400_000_000)
        if m.mem.pages != [0, 5, 6, 0xA7] or m.reg.SP != 0x4EFF:
            fail(f"{tag}: не восстановлены страницы/стек: {m.mem.pages} SP=#{m.reg.SP:04X}")
        return m.sd.reads - reads

    def check_pages(tag: str) -> None:
        for page, sectors in table:
            want = expected[page]
            got = page_bytes(page, len(want))
            # Хвост последнего сектора в PAK дополнен нулями; SPG кладёт только файл.
            data_len = len(want.rstrip(b"\0"))
            if got[:data_len] != want[:data_len]:
                fail(f"{tag}: страница #{page:02X} не совпадает с HMM2MAP.PAK")

    # 1. Первый вход: SPG уже загрузил карту.
    n = load_map("первый вход")
    if n != 0:
        fail(f"первый вход прочитал {n} секторов, ожидалось 0 (страницы уже в ОЗУ из SPG)")
    if ovl_byte("MapState") != 1:
        fail("MapState не стал 1 после проверки проб")
    check_pages("первый вход")
    print("OK: первый вход — пробы совпали, 0 чтений SD")

    # 2. Кэш итога боя: победная последовательность, принудительная загрузка.
    saved3 = m.mem.pages[3]
    m.cpu_write(0x0413, OVL_PAGE)
    m.call(sym["BattleResultCache_StreamFrame"], max_steps=400_000_000, d=0x80, e=0)
    m.cpu_write(0x0413, saved3)
    lo, hi = ovl_byte("MapDirtyLo"), ovl_byte("MapDirtyHi")
    win_sectors = sym["BattleResultAnimWinFrameCount"] * sym["BATTLE_RESULT_ANIM_SECTORS"]
    want_hi = 0x20 + math.ceil(win_sectors / 32) - 1
    if (lo, hi) != (0x20, want_hi):
        fail(f"кэш итога пометил #{lo:02X}..#{hi:02X}, ожидалось #20..#{want_hi:02X}")
    if page_bytes(0x20, 512) == expected[0x20][:512]:
        fail("кэш итога не записал кадры в #20 — проверка перезагрузки была бы пустой")
    print(f"OK: кэш итога ({win_sectors} секторов) пометил #20..#{want_hi:02X}")

    # 3. Возврат на карту: только грязные страницы.
    dirty_sectors = sum(s for p, s in table if 0x20 <= p <= want_hi)
    n_back = load_map("возврат из боя")
    # + чтения FAT: драйвер читает сектор FAT на каждый кластер (здесь 8 секторов).
    if not dirty_sectors <= n_back <= dirty_sectors + math.ceil(dirty_sectors / SPC) + 16:
        fail(f"возврат из боя: прочитано {n_back} секторов, ожидалось ~{dirty_sectors}")
    if (ovl_byte("MapDirtyLo"), ovl_byte("MapDirtyHi")) != (0xFF, 0x00):
        fail("после загрузки диапазон не очищен")
    check_pages("возврат из боя")
    n = load_map("повторный вход")
    if n != 0:
        fail(f"повторный вход без изменений прочитал {n} секторов")
    print(f"OK: возврат из боя перечитал {n_back} секторов вместо {sum(s for _, s in table)}; повторный вход — 0")

    # 5. Ошибка чтения: диапазон остаётся грязным, повтор успешен.
    set_ovl_byte("MapDirtyLo", 0x30)
    set_ovl_byte("MapDirtyHi", 0x31)
    m.mem.write_physical(0x30, 0, bytes(512))
    first_30 = body + sum(s for p, s in table[:[p for p, _ in table].index(0x30)])
    lba = None
    # LBA первого сектора записи #30 внутри файла HMM2MAP.PAK (кластеры подряд с 100).
    lba = disk.data_start + (100 - 2) * SPC + first_30
    m.sd.fail_lba = lba
    load_map("ошибка чтения")
    m.sd.fail_lba = None
    if (ovl_byte("MapDirtyLo"), ovl_byte("MapDirtyHi")) != (0x30, 0x31):
        fail("после ошибки чтения грязный диапазон потерян")
    load_map("повтор после ошибки")
    if (ovl_byte("MapDirtyLo"), ovl_byte("MapDirtyHi")) != (0xFF, 0x00):
        fail("повтор после ошибки не очистил диапазон")
    check_pages("повтор после ошибки")
    print("OK: ошибка чтения сохраняет диапазон, повтор восстанавливает страницы")

    # 4. SPG без карты: проба не совпала -> полная загрузка.
    set_ovl_byte("MapState", 0)
    m.mem.write_physical(0x40, 0, bytes(PAGE))
    total = sum(s for _, s in table)
    n = load_map("SPG без карты")
    if not total <= n <= total + math.ceil(total / SPC) + 64:
        fail(f"полная загрузка прочитала {n} секторов, ожидалось ~{total}")
    check_pages("SPG без карты")
    print(f"OK: несовпавшая проба -> полная загрузка ({n} секторов)")
    if m.errors:
        fail(f"эмулятор: {m.errors[:3]}")
    print("OK: Adventure_LoadMap читает с SD только отсутствующие страницы")
    return 0


if __name__ == "__main__":
    sys.exit(main())
