#!/usr/bin/env python3
"""Профиль бюджета кадра adventure на физической модели (Z80 14 МГц, DMA 2.14 МБ/с).

Раскладывает такты Z80 одной итерации главного цикла (Input_Poll + Game_Update +
Render_Frame) по ближайшим предшествующим глобальным меткам. Ожидание vsync и
DMA видно как такты в соответствующих циклах ожидания. Кадр 59 Гц ~ 237 тыс.
тактов: если итерация дольше, главный цикл пропускает vsync и карта
обновляется с частотой 29.5 Гц.

Модель без учёта wait-состояний памяти; итог подтверждается только на железе.
"""
from __future__ import annotations

import argparse
import bisect
import sys
from collections import Counter

from phys_ft812_sim import PhysFT812Machine, ROOT


class ProfMachine(PhysFT812Machine):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.prof: Counter | None = None
        # Глобальные метки и функции модулей (FT.WriteMem, Input.*); локальные
        # метки вида Parent.local пропускаем — у них родитель сам является меткой.
        names = {n for n, a in self.sym.items() if isinstance(a, int)}

        def is_code_label(name: str) -> bool:
            if name.isupper():
                return False
            parent = name.split(".", 1)[0]
            return "." not in name or parent not in names

        labels = sorted((addr & 0xFFFF, name) for name, addr in self.sym.items()
                        if isinstance(addr, int) and is_code_label(name)
                        and 0x4000 <= (addr & 0xFFFF) < 0xB000)
        self._addrs = [a for a, _ in labels]
        self._names = [n for _, n in labels]

    def label_of(self, pc: int) -> str:
        if pc >= 0xC000:
            return f"slot3 page #{self.mem.pages[3]:02X}"
        i = bisect.bisect_right(self._addrs, pc) - 1
        return self._names[i] if i >= 0 else f"#{pc:04X}"

    def step(self) -> int:
        pc = self.reg.PC
        t = super().step()
        if self.prof is not None:
            self.prof[self.label_of(pc)] += t
        return t


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--iters", type=int, default=3)
    ap.add_argument("--top", type=int, default=30)
    args = ap.parse_args()

    emu = ProfMachine(ROOT)
    emu.call(emu.sym["Platform_Init"], max_steps=12_000_000)
    emu.call(emu.sym["Input.Mouse.Initialize"], max_steps=200_000)
    emu.call(emu.sym["Input_Init"], max_steps=200_000)
    emu.call(emu.sym["Game_Init"], max_steps=12_000_000)
    emu.call(emu.sym["Adventure_Enter"], max_steps=12_000_000)
    emu.input.kempston = 0

    def iteration():
        emu.call(emu.sym["Input_Poll"], max_steps=400_000)
        emu.call(emu.sym["Game_Update"], max_steps=4_000_000)
        emu.call(emu.sym["Render_Frame"], max_steps=40_000_000)

    for _ in range(2):  # прогрев
        iteration()
    frame_t = emu.frame_seconds() * emu.z80_hz
    emu.prof = Counter()
    t0 = emu.clock
    for _ in range(args.iters):
        iteration()
    total = sum(emu.prof.values()) / args.iters
    print(f"итерация: {total:,.0f} тактов = {total / frame_t:.2f} кадра 59 Гц "
          f"({(emu.clock - t0) / args.iters * 1e3:.2f} мс), кадр = {frame_t:,.0f} тактов")
    for name, t in emu.prof.most_common(args.top):
        print(f"  {t / args.iters:>10,.0f}  {t / args.iters / frame_t * 100:5.1f}%  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
