"""Регрессия настоящих Loader_* + FAT32 + SDZC в Z80-модели TS-Conf.

Файловые ожидания задаются независимо от драйвера. Подменяются только карта
и периферия, исполняются собранные инструкции, включая переключение банков.
"""
from pathlib import Path
import math
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'Source/ThirdParty/FAT32/tests'))
from tsconf_ft812_sim import SDCardModel, TSConfFT812Machine
from harness import Disk


class SparseImage:
    def __init__(self, disk):
        self.disk = disk

    def __getitem__(self, key):
        assert isinstance(key, slice) and key.start % 512 == 0 and key.stop-key.start == 512
        return self.disk.read(key.start // 512)


def entry(name, cluster, size=0, directory=False):
    b = bytearray(32)
    stem, _, ext = name.partition('.')
    b[:11] = stem.upper().ljust(8).encode() + ext.upper().ljust(3).encode()
    b[11] = 0x10 if directory else 0x20
    struct.pack_into('<H', b, 20, cluster >> 16)
    struct.pack_into('<HI', b, 26, cluster & 65535, size)
    return b


def fixture(partition, spc, standard=True, **kwargs):
    disk = Disk(partition=partition, spc=spc, **kwargs)
    payload = bytes((sector*13+i) % 251 for sector in range(500) for i in range(512))
    for cluster in (10, 11):
        disk.set_fat(cluster, 0x0FFFFFFF)
    def directory(cluster, entries):
        disk.write(disk.data_start+(cluster-2)*spc, b''.join(entries).ljust(512,b'\0'))
    directory(2, [entry('GAMES' if standard else 'ARCHIVE',10,directory=True)])
    directory(10, [entry('HMM2' if standard else 'OTHER',11,directory=True)])
    directory(11, [entry('TEST.PAK',100,len(payload))])
    chain = [100+2*i for i in range(math.ceil(len(payload)/(512*spc)))]
    for n, cluster in enumerate(chain):
        disk.set_fat(cluster, chain[n+1] if n+1<len(chain) else 0x0FFFFFFF)
        for s in range(spc):
            offset = (n*spc+s)*512
            disk.write(disk.data_start+(cluster-2)*spc+s, payload[offset:offset+512].ljust(512,b'\0'))
    return disk, payload


class LoaderTests(unittest.TestCase):
    def machine(self, disk, kind):
        m = TSConfFT812Machine(ROOT, load_spg=True, spgbld_path=ROOT/'spgbld_vdac2.ini',
                             sym_path=ROOT/'Build/hmm2.sym', initial_pages=[0,5,6,0xA7])
        m.fmaddr_enabled = True
        for n, page in enumerate(m.mem.pages):
            m.set_byte(0x410+n, page)
        m.sd = SDCardModel(SparseImage(disk),kind)
        m.reg.SP = 0x4EFF
        return m

    def call(self, m, name, success=True, **regs):
        pages, sp = m.mem.pages[:],m.reg.SP
        m.call(m.sym[name], max_steps=8_000_000, **regs)
        self.assertEqual(m.mem.pages,pages,name)
        self.assertEqual(m.reg.SP,sp,name)
        self.assertTrue(m.fmaddr_enabled,name)
        self.assertEqual(bool(m.reg.F&1),success,name)
        self.assertFalse(any(cmd in (24,25) for cmd,arg in m.sd.commands))

    def open(self, m, name='TEST.PAK', success=True):
        # Имя намеренно в slot2: адаптер обязан скопировать его до замены банка.
        for i,b in enumerate(name.encode()+b'\0'):
            m.set_byte(0xB000+i,b)
        self.call(m,'Loader_OpenFile',h=0xB0,l=0,success=success)

    def seek(self, m, sector):
        # Seek исторически не определяет CF; проверяем только банки и стек.
        m.call(m.sym['Loader_SeekSector'],h=sector>>8,l=sector&255)
        self.assertEqual(m.mem.pages,[0,5,6,0xA7])
        self.assertEqual(m.reg.SP,0x4EFF)

    def read(self, m, payload, sector, count=1, offset=0):
        self.seek(m,sector)
        self.call(m,'Loader_ReadSectors',success=False,c=0xA1,b=count,h=offset>>8,l=offset&255)
        start=0xA1*0x4000+offset
        self.assertEqual(bytes(m.mem.physical[start:start+count*512]),payload[sector*512:(sector+count)*512])

    def test_card_layouts_fragmentation_seek_and_banks(self):
        for kind in ('sdhc','sdsc','sdsc_v2','mmc'):
            for partition in (0,2048):
                with self.subTest(kind=kind,partition=partition):
                    # Один прогон — 500 фрагментов; остальные проверяют также
                    # многосекторные кластеры и границы внутри кластера.
                    disk,data=fixture(partition,1 if kind=='sdhc' and partition==0 else 8)
                    m=self.machine(disk,kind)
                    before=dict(disk.blocks)
                    self.call(m,'Loader_Init')
                    self.call(m,'Loader_Mount')
                    self.open(m)
                    self.read(m,data,0,3,0x3E00)  # переход A1 -> A2
                    self.read(m,data,400,2)      # пропуск >255 секторов
                    self.read(m,data,3,2)        # обратный seek
                    self.read(m,data,499)        # последний сектор и EOF
                    self.seek(m,499)
                    reads=m.sd.reads
                    self.call(m,'Loader_ReadSectors',c=0xA1,b=2,h=0,l=0)
                    self.assertEqual(m.sd.reads,reads)
                    self.open(m,'MISSING.PAK',success=False)
                    self.call(m,'Loader_ReadSectors',c=0xA1,b=1,h=0,l=0)
                    self.assertEqual(disk.blocks,before)
                    cmds=[cmd for cmd,arg in m.sd.commands]
                    self.assertIn(0,cmds)
                    self.assertIn(58 if kind in ('sdhc','sdsc_v2') else 16,cmds)
                    print(f'  OK {kind}, partition={partition}',flush=True)

    def test_fallback_search_active_fat_and_read_failure(self):
        disk,data=fixture(2048,8,standard=False,ext_flags=0x81)
        # Неактивная FAT намеренно неверна. Драйвер обязан использовать FAT1.
        lba=disk.start+disk.reserved
        disk.blocks[lba]=bytes(512)
        m=self.machine(disk,'sdhc')
        self.call(m,'Loader_Init')
        self.call(m,'Loader_Mount')
        self.open(m)
        self.read(m,data,497,3)
        self.open(m)
        m.sd.fail_lba=disk.data_start+(100-2)*disk.spc
        self.call(m,'Loader_ReadSectors',c=0xA1,b=1,h=0,l=0)
        m.sd.fail_lba=None
        self.call(m,'Loader_ReadSectors',c=0xA1,b=1,h=0,l=0)
        self.open(m)
        self.read(m,data,0)

    def test_repeat_load_reuses_card_and_directory(self):
        # Каждая смена сцены вызывает Init/Mount/Open. Повторная загрузка не должна
        # заново инициализировать карту и искать /Games/HMM2 с корня.
        disk,data=fixture(2048,8)
        m=self.machine(disk,'sdhc')
        self.call(m,'Loader_Init')
        self.call(m,'Loader_Mount')
        n0=len(m.sd.commands)
        self.open(m)
        first_open=len(m.sd.commands)-n0
        self.read(m,data,5,2)
        n1=len(m.sd.commands)
        self.call(m,'Loader_Init')
        self.call(m,'Loader_Mount')
        self.assertEqual(len(m.sd.commands),n1,'повторные Init/Mount не должны обращаться к карте')
        self.open(m)
        second_open=len(m.sd.commands)-n1
        self.assertLess(second_open,first_open,'открытие по кэшу каталога')
        self.read(m,data,7,3)
        # Ошибка обмена: следующий Init обязан заново инициализировать карту.
        self.seek(m,0)
        m.sd.fail_lba=disk.data_start+(100-2)*disk.spc
        self.call(m,'Loader_ReadSectors',c=0xA1,b=1,h=0,l=0)
        m.sd.fail_lba=None
        n2=len(m.sd.commands)
        self.call(m,'Loader_Init')
        self.assertIn(0,[cmd for cmd,arg in m.sd.commands[n2:]],'после ошибки нужен CMD0')
        self.call(m,'Loader_Mount')
        self.open(m)
        self.read(m,data,0,2)
        print(f'  OK повторная загрузка: open {first_open} -> {second_open} SD-команд, Init/Mount без обращений',flush=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
