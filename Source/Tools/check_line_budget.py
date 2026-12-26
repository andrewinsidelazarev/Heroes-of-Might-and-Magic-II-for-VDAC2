#!/usr/bin/env python3
"""Построчный бюджет FT812 по кадровому RAM_DL (уточнённая модель).

Модель из Zuma VDAC2 (Lina TSL, проверена на железе 1024x768, 2026-05-23;
учебник, гл. 24):
- движок FT812 заново проходит ВЕСЬ display list на КАЖДОЙ строке: каждая
  команда до DISPLAY стоит 1 такт на каждой строке (NOP/состояние/вершина);
- CLEAR цвета заливает ширину scissor со скоростью 16 px/такт;
- битмап добавляет ceil(ширина_на_строке / rate) на каждой строке, которую
  он покрывает: rate = 16 для не-палитровых NEAREST, PAL_RATE для PALETTED*
  (точная скорость на нашем клоке не измерена), 2 для BILINEAR;
- примитивы (POINTS/RECTS/LINES) заливаются по 16 px/такт.

Бюджет строки по указанию пользователя: 1250 тактов (строка 21 мкс).

Калибровка: кадры v022 дают по этой модели ~1400-1565 команд DL (обход уже
больше 1250), но на железе строки не рвутся (пользователь, 2026-09-26). Значит,
для HMM2 модель завышает абсолютное значение; пользоваться ею как
СРАВНЕНИЕМ с v022: правка не должна поднимать худшую строку выше эталона,
а добавляемая заливка — укладываться в 1250.

Это оценка, а не эмуляция чипа: перекрытия считаются дважды, scissor
учитывается по прямоугольнику. Итоговое подтверждение — только на железе.

Использование:
  python check_line_budget.py                 # adventure: несколько origin
  python check_line_budget.py --dump FILE     # файл с кадрами RAM_DL по 8192 байт
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

LINE_BUDGET = 1250
VSIZE = 768
HSIZE = 1024
PALETTED_FORMATS = (8, 14, 15, 16)
PRIM_RATE = 16


def _s(value: int, bits: int) -> int:
    return value - (1 << bits) if value & (1 << (bits - 1)) else value


def ceil_div(a: int, b: int) -> int:
    return (a + b - 1) // b if a > 0 else 0


def line_costs(dl: bytes, pal_rate: int = 8, vsize: int = VSIZE, hsize: int = HSIZE):
    """Вернуть (число команд до DISPLAY, список тактов по строкам, вклады)."""
    words = []
    for off in range(0, len(dl) - 3, 4):
        (w,) = struct.unpack_from("<I", dl, off)
        words.append(w)
        if w == 0:  # DISPLAY
            break
    n_cmds = len(words)
    line = [n_cmds] * vsize
    contrib: dict[str, float] = {}

    handles: dict[int, dict] = {}
    cur = 0
    frac = 4
    tx = ty = 0
    sc = [0, 0, hsize, vsize]
    prim = None
    point_r = 16
    line_w = 16
    pending: list[tuple[float, float]] = []

    def add_rows(y0: float, y1: float, x0: float, x1: float, rate: int, tag: str) -> None:
        ya = max(int(y0), sc[1], 0)
        yb = min(int(y1 + 0.999), sc[1] + sc[3], vsize)
        xa = max(x0, sc[0])
        xb = min(x1, sc[0] + sc[2])
        if yb <= ya or xb <= xa:
            return
        per = ceil_div(int(xb - xa + 0.999), rate)
        for y in range(ya, yb):
            line[y] += per
        contrib[tag] = contrib.get(tag, 0) + per * (yb - ya)

    for w in words:
        op = w >> 24
        if (w >> 30) == 1:  # VERTEX2F
            scale = 1 << frac
            x = (_s((w >> 15) & 0x7FFF, 15) + tx / 16 * scale) / scale
            y = (_s(w & 0x7FFF, 15) + ty / 16 * scale) / scale
            vertex = (x, y, cur, 0)
        elif (w >> 30) == 2:  # VERTEX2II
            x = ((w >> 21) & 0x1FF) + tx / 16
            y = ((w >> 12) & 0x1FF) + ty / 16
            vertex = (x, y, (w >> 7) & 0x1F, w & 0x7F)
        else:
            vertex = None
        if vertex is not None:
            x, y, hdl, _cell = vertex
            if prim == 1:
                h = handles.get(hdl, {})
                bw, bh = h.get("w", 0), h.get("h", 0)
                fmt, flt = h.get("fmt", 0), h.get("filter", 0)
                rate = 2 if flt == 1 else (pal_rate if fmt in PALETTED_FORMATS else 16)
                add_rows(y, y + bh, x, x + bw, rate, f"bitmap {'PAL' if fmt in PALETTED_FORMATS else 'fmt' + str(fmt)}")
            elif prim == 2:
                r = point_r / 16
                add_rows(y - r, y + r, x - r, x + r, PRIM_RATE, "points")
            elif prim == 9:
                pending.append((x, y))
                if len(pending) == 2:
                    (ax, ay), (bx, by) = pending
                    lw = line_w / 16
                    add_rows(min(ay, by) - lw, max(ay, by) + lw, min(ax, bx) - lw, max(ax, bx) + lw, PRIM_RATE, "rects")
                    pending = []
            elif prim in (3, 4):
                pending.append((x, y))
                if len(pending) == 2:
                    (ax, ay), (bx, by) = pending
                    lw = line_w / 16
                    add_rows(min(ay, by) - lw, max(ay, by) + lw, min(ax, bx) - lw, max(ax, bx) + lw, PRIM_RATE, "lines")
                    pending = [] if prim == 3 else [(bx, by)]
            continue
        if op == 0x05:
            cur = w & 0x1F
        elif op == 0x07:
            h = handles.setdefault(cur, {})
            h["fmt"] = (w >> 19) & 0x1F
        elif op == 0x08:
            h = handles.setdefault(cur, {})
            h["filter"] = (w >> 20) & 1
            wl, hl = (w >> 9) & 0x1FF, w & 0x1FF
            h["w"] = (h.get("w_hi", 0) << 9) | wl
            h["h"] = (h.get("h_hi", 0) << 9) | hl
            if h["w"] == 0:
                h["w"] = 2048
            if h["h"] == 0:
                h["h"] = 2048
        elif op == 0x29:
            h = handles.setdefault(cur, {})
            h["w_hi"], h["h_hi"] = (w >> 2) & 3, w & 3
        elif op == 0x1B:
            sc[0], sc[1] = (w >> 11) & 0x7FF, w & 0x7FF
        elif op == 0x1C:
            sc[2], sc[3] = (w >> 12) & 0xFFF, w & 0xFFF
        elif op == 0x1F:
            prim = w & 0xF
            pending = []
        elif op == 0x21:
            prim = None
            pending = []
        elif op == 0x0D:
            point_r = w & 0x1FFF
        elif op == 0x0E:
            line_w = w & 0xFFF
        elif op == 0x27:
            frac = w & 7
        elif op == 0x2B:
            tx = _s(w & 0x1FFFF, 17)
        elif op == 0x2C:
            ty = _s(w & 0x1FFFF, 17)
        elif op == 0x26 and (w & 4):
            add_rows(sc[1], sc[1] + sc[3], sc[0], sc[0] + sc[2], 16, "clear")
        elif op == 0x23:  # RESTORE_CONTEXT — грубо: scissor на весь экран
            pass
    return n_cmds, line, contrib


def report(tag: str, dl: bytes, pal_rate: int, budget: int) -> int:
    n, line, contrib = line_costs(dl, pal_rate)
    worst = max(range(len(line)), key=lambda y: line[y])
    over = sum(1 for c in line if c > budget)
    flag = "OK" if line[worst] <= budget else "ПРЕВЫШЕНИЕ"
    print(f"{tag}: команд DL={n} (обход {n} такт/строку), худшая строка y={worst}: "
          f"{line[worst]} тактов ({line[worst] * 100 // budget}% от {budget}), строк сверх бюджета: {over} -> {flag}")
    return line[worst]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump", type=Path, help="файл с кадрами RAM_DL по 8192 байт")
    ap.add_argument("--pal-rate", type=int, default=8, help="px/такт для PALETTED* (не измерено; по умолчанию 8)")
    ap.add_argument("--budget", type=int, default=LINE_BUDGET)
    args = ap.parse_args()
    worst = 0
    if args.dump:
        data = args.dump.read_bytes()
        for i in range(0, len(data), 0x2000):
            worst = max(worst, report(f"кадр {i // 0x2000}", data[i:i + 0x2000], args.pal_rate, args.budget))
    else:
        from hmm2_ft812_snapshot import HMM2FullZ80Emulator, ROOT, attach_hmm2_shadow
        emu = HMM2FullZ80Emulator(ROOT)
        regs = attach_hmm2_shadow(emu)
        emu.call(emu.sym["Platform_Init"], max_steps=4_000_000)
        emu.call(emu.sym["Game_Init"], max_steps=250_000_000)
        emu.ft.ram_g[:] = b"\x00" * len(emu.ft.ram_g)
        emu.call(emu.sym["Adventure_Enter"], max_steps=12_000_000)
        for ox, oy in ((16, 5), (14, 9), (0, 0), (22, 22), (8, 16)):
            emu.set_byte(emu.sym["ViewportOriginX"], ox)
            emu.set_byte(emu.sym["ViewportOriginY"], oy)
            emu.set_word(emu.sym["ViewportPixelX"], ox * 32)
            emu.set_word(emu.sym["ViewportPixelY"], oy * 32)
            for _ in range(2):
                regs.tick_frame(emu.ft.ram_dl)
                emu.call(emu.sym["Render_Frame"], max_steps=40_000_000)
            worst = max(worst, report(f"adventure origin {ox},{oy}", bytes(emu.ft.ram_dl[:0x2000]), args.pal_rate, args.budget))
    print(f"ИТОГО худшая строка: {worst} тактов при бюджете {args.budget}")
    return 0 if worst <= args.budget else 1


if __name__ == "__main__":
    sys.exit(main())
